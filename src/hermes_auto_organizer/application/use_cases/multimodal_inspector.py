"""
Multimodal Media Content Inspector (Video, Image, Audio & Cryptic Documents).

3-Stage KISS Pipeline with persistent SQLite SHA-256 Cache:
- Stage A: Filename/metadata check (handled by OrganizerSessionService)
- Stage B: Zero-cost local CLI/tag inspection (mutagen ID3 tags + ffprobe container tags)
- Stage C: On-demand delegation of compact ffmpeg-extracted keyframes / audio snippets
           to the Vision / Audio / Triage models defined in the active Hermes profile,
           with the full Global SystemOrganizationMap in context.

Always cleans up /tmp preview artifacts in a finally block and caches results by SHA-256
so no file is ever inspected twice.

Copyright (c) 2026 creatiVision
Licensed under the Apache License, Version 2.0 (the "License").
See LICENSE in the repository root for license information.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
from typing import Any

from hermes_auto_organizer.domain.system_map import (
    SystemOrganizationMap,
    format_global_map_for_llm,
)
from hermes_auto_organizer.infrastructure.ai.hermes_profile_models import HermesProfileModelClient
from hermes_auto_organizer.infrastructure.storage.hashing import compute_full_sha256

logger = logging.getLogger("hermes_auto_organizer.use_cases.multimodal_inspector")

IMAGE_EXTS = frozenset({".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif", ".gif"})
VIDEO_EXTS = frozenset({".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"})
AUDIO_EXTS = frozenset({".mp3", ".m4a", ".wav", ".ogg", ".flac", ".aac", ".opus"})
DOC_EXTS = frozenset({".pdf", ".docx", ".txt", ".md", ".csv"})


def _default_cache_db() -> Path:
    base = Path(os.getenv("HERMES_ORGANIZER_STATE_DIR", str(Path.home() / ".hermes")))
    base.mkdir(parents=True, exist_ok=True)
    return base / "auto_organizer_state.db"


class MultimodalMediaInspector:
    """Extracts media clues via ffprobe/ffmpeg/mutagen and delegates deep analysis to Hermes profile models."""

    def __init__(
        self,
        *,
        db_path: Path | str | None = None,
        model_client: HermesProfileModelClient | None = None,
        ffmpeg_bin: str | None = None,
        ffprobe_bin: str | None = None,
    ) -> None:
        self._db_path = Path(db_path) if db_path else _default_cache_db()
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._client = model_client or HermesProfileModelClient()
        self._ffmpeg = ffmpeg_bin if ffmpeg_bin is not None else shutil.which("ffmpeg")
        self._ffprobe = ffprobe_bin if ffprobe_bin is not None else shutil.which("ffprobe")
        self._cached_hashes: set[str] = set()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self._db_path))
        con.row_factory = sqlite3.Row
        return con

    def _init_schema(self) -> None:
        con = self._connect()
        try:
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS multimodal_extractions (
                    content_sha256 TEXT PRIMARY KEY,
                    media_kind TEXT NOT NULL,
                    model_used TEXT NOT NULL,
                    summary_de TEXT NOT NULL,
                    detected_text TEXT NOT NULL DEFAULT '',
                    keywords_json TEXT NOT NULL DEFAULT '[]',
                    suggested_target_host_path TEXT NOT NULL DEFAULT '',
                    confidence REAL NOT NULL DEFAULT 0.0,
                    created_at TEXT NOT NULL
                );
                """
            )
            con.commit()
            rows = con.execute("SELECT content_sha256 FROM multimodal_extractions;").fetchall()
            self._cached_hashes = {str(r["content_sha256"]) for r in rows}
        finally:
            con.close()

    def describe_active_models(self) -> dict[str, Any]:
        return {
            "slots": self._client.describe_slots(),
            "cli_tools": {
                "ffmpeg": bool(self._ffmpeg),
                "ffprobe": bool(self._ffprobe),
            },
        }

    def get_cached_by_hash(self, sha256: str) -> dict[str, Any] | None:
        con = self._connect()
        try:
            row = con.execute(
                "SELECT * FROM multimodal_extractions WHERE content_sha256 = ?;",
                (sha256,),
            ).fetchone()
            if not row:
                return None
            return {
                "content_sha256": row["content_sha256"],
                "media_kind": row["media_kind"],
                "model_used": row["model_used"],
                "summary_de": row["summary_de"],
                "detected_text": row["detected_text"],
                "keywords": json.loads(row["keywords_json"] or "[]"),
                "suggested_target_host_path": row["suggested_target_host_path"],
                "confidence": float(row["confidence"] or 0.0),
                "cached": True,
            }
        finally:
            con.close()

    def get_cached_for_file(self, path: Path) -> dict[str, Any] | None:
        """Fast cache lookup (zero disk I/O if cache table is empty; skips hashing >50MB files)."""
        if not self._cached_hashes:
            return None
        try:
            if not path.exists() or not path.is_file() or path.stat().st_size > 50 * 1024 * 1024:
                return None
            sha = compute_full_sha256(path)
            if sha not in self._cached_hashes:
                return None
            return self.get_cached_by_hash(sha)
        except OSError:
            return None

    def _save_cache(self, sha256: str, media_kind: str, result: dict[str, Any]) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        keywords = result.get("keywords") if isinstance(result.get("keywords"), list) else []
        record = {
            "content_sha256": sha256,
            "media_kind": media_kind,
            "model_used": str(result.get("model_used") or "local_cli"),
            "summary_de": str(result.get("summary_de") or ""),
            "detected_text": str(result.get("detected_text") or ""),
            "keywords": [str(k) for k in keywords[:8]],
            "suggested_target_host_path": str(result.get("suggested_target_host_path") or ""),
            "confidence": float(result.get("confidence") or 0.0),
            "cached": False,
        }
        con = self._connect()
        try:
            con.execute(
                """
                INSERT OR REPLACE INTO multimodal_extractions (
                    content_sha256, media_kind, model_used, summary_de, detected_text,
                    keywords_json, suggested_target_host_path, confidence, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    sha256,
                    media_kind,
                    record["model_used"],
                    record["summary_de"],
                    record["detected_text"],
                    json.dumps(record["keywords"]),
                    record["suggested_target_host_path"],
                    record["confidence"],
                    now,
                ),
            )
            con.commit()
            self._cached_hashes.add(sha256)
        finally:
            con.close()
        return record

    def _probe_media_metadata(self, path: Path) -> dict[str, Any]:
        """Stage B: Free local metadata extraction via ffprobe (and mutagen if available)."""
        meta: dict[str, Any] = {"duration_sec": 0.0, "has_audio": False, "tags": {}}

        if self._ffprobe:
            try:
                proc = subprocess.run(
                    [
                        self._ffprobe,
                        "-v",
                        "quiet",
                        "-print_format",
                        "json",
                        "-show_format",
                        "-show_streams",
                        "--",
                        str(path),
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    timeout=8,
                    check=False,
                )
                if proc.returncode == 0 and proc.stdout:
                    data = json.loads(proc.stdout)
                    fmt = data.get("format") or {}
                    meta["duration_sec"] = float(fmt.get("duration") or 0.0)
                    raw_tags = fmt.get("tags") or {}
                    meta["tags"] = {str(k).lower(): str(v) for k, v in raw_tags.items() if v}
                    streams = data.get("streams") or []
                    meta["has_audio"] = any(s.get("codec_type") == "audio" for s in streams)
            except Exception as exc:
                logger.debug("ffprobe failed for %s: %s", path.name, exc)

        return meta

    def _extract_image_preview(self, src: Path, tmp_dir: Path) -> Path:
        out_jpg = tmp_dir / "preview.jpg"
        if self._ffmpeg:
            proc = subprocess.run(
                [
                    self._ffmpeg,
                    "-y",
                    "-v",
                    "error",
                    "-i",
                    str(src),
                    "-vf",
                    "scale='min(1024,iw)':-2",
                    "-q:v",
                    "4",
                    str(out_jpg),
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=15,
                check=False,
            )
            if proc.returncode == 0 and out_jpg.exists() and out_jpg.stat().st_size > 0:
                return out_jpg
        return src

    def _extract_video_keyframes(self, src: Path, duration_sec: float, tmp_dir: Path) -> list[Path]:
        if not self._ffmpeg:
            return []
        dur = max(duration_sec, 3.0)
        timestamps = [round(dur * frac, 2) for frac in (0.12, 0.48, 0.82)]
        frames: list[Path] = []
        for idx, ts in enumerate(timestamps, 1):
            out_img = tmp_dir / f"frame_{idx}.jpg"
            proc = subprocess.run(
                [
                    self._ffmpeg,
                    "-y",
                    "-v",
                    "error",
                    "-ss",
                    str(ts),
                    "-i",
                    str(src),
                    "-frames:v",
                    "1",
                    "-vf",
                    "scale='min(640,iw)':-2",
                    "-q:v",
                    "5",
                    str(out_img),
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=15,
                check=False,
            )
            if proc.returncode == 0 and out_img.exists() and out_img.stat().st_size > 0:
                frames.append(out_img)
        return frames

    def _extract_audio_snippet(self, src: Path, tmp_dir: Path, max_seconds: int = 35) -> Path | None:
        if not self._ffmpeg:
            return None
        out_mp3 = tmp_dir / "snippet.mp3"
        proc = subprocess.run(
            [
                self._ffmpeg,
                "-y",
                "-v",
                "error",
                "-i",
                str(src),
                "-t",
                str(max_seconds),
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-b:a",
                "48k",
                str(out_mp3),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=20,
            check=False,
        )
        if proc.returncode == 0 and out_mp3.exists() and out_mp3.stat().st_size > 0:
            return out_mp3
        return None

    def inspect_file(
        self,
        path: Path,
        system_map: SystemOrganizationMap,
        *,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        """Inspect a cryptic image, video, audio, or document file and cache result by SHA-256."""
        if not path.exists() or not path.is_file():
            return {"ok": False, "error": f"Datei nicht gefunden: {path}"}

        sha = compute_full_sha256(path)
        if not force_refresh:
            cached = self.get_cached_by_hash(sha)
            if cached:
                return {"ok": True, **cached}

        ext = path.suffix.lower()
        map_text = format_global_map_for_llm(system_map)
        tmp_dir = Path(tempfile.mkdtemp(prefix="hermes_mm_"))

        try:
            # 1. Image -> scaled preview -> Hermes Vision slot
            if ext in IMAGE_EXTS:
                preview = self._extract_image_preview(path, tmp_dir)
                res = self._client.analyze_images_vision(
                    [preview],
                    system_map_text=map_text,
                    filename_hint=path.name,
                )
                if not res.get("ok"):
                    return res
                saved = self._save_cache(sha, "image", res)
                return {"ok": True, **saved}

            # 2. Video -> ffprobe + 3 keyframes -> Vision (+ audio snippet if low confidence & has audio)
            if ext in VIDEO_EXTS:
                meta = self._probe_media_metadata(path)
                frames = self._extract_video_keyframes(path, meta["duration_sec"], tmp_dir)
                if not frames:
                    return {"ok": False, "error": "Konnte keine Video-Keyframes extrahieren (ffmpeg fehlt oder Datei defekt)."}
                res = self._client.analyze_images_vision(
                    frames,
                    system_map_text=map_text,
                    filename_hint=f"{path.name} (Dauer: {int(meta['duration_sec'])}s, Tags: {meta['tags']})",
                )
                if res.get("ok") and float(res.get("confidence", 0.0)) < 0.70 and meta.get("has_audio"):
                    audio_snip = self._extract_audio_snippet(path, tmp_dir, max_seconds=25)
                    if audio_snip:
                        audio_res = self._client.analyze_audio_clip(
                            audio_snip,
                            system_map_text=map_text,
                            filename_hint=path.name,
                        )
                        if audio_res.get("ok") and float(audio_res.get("confidence", 0.0)) > float(res.get("confidence", 0.0)):
                            res = audio_res
                if not res.get("ok"):
                    return res
                saved = self._save_cache(sha, "video", res)
                return {"ok": True, **saved}

            # 3. Audio -> check embedded tags first -> 45s snippet -> Hermes Audio/STT slot
            if ext in AUDIO_EXTS:
                meta = self._probe_media_metadata(path)
                tags = meta.get("tags") or {}
                tag_text = " ".join(
                    f"{k}={v}" for k, v in tags.items() if k in {"title", "artist", "album", "genre", "comment"}
                ).strip()
                if tag_text:
                    res = self._client.classify_text_to_map(
                        f"Audio-Metadaten ({int(meta['duration_sec'])}s): {tag_text}",
                        system_map_text=map_text,
                        filename_hint=path.name,
                    )
                    if res.get("ok") and float(res.get("confidence", 0.0)) >= 0.75:
                        saved = self._save_cache(sha, "audio", res)
                        return {"ok": True, **saved}

                snip = self._extract_audio_snippet(path, tmp_dir, max_seconds=45)
                if not snip:
                    return {"ok": False, "error": "Konnte keinen Audio-Ausschnitt extrahieren (ffmpeg fehlt)."}
                res = self._client.analyze_audio_clip(
                    snip,
                    system_map_text=map_text,
                    filename_hint=path.name,
                )
                if not res.get("ok"):
                    return res
                saved = self._save_cache(sha, "audio", res)
                return {"ok": True, **saved}

            # 4. Text / PDF / DOCX fallback via Hermes Triage slot
            if ext in DOC_EXTS:
                from hermes_auto_organizer.application.use_cases.organizer_session import _read_light_text_excerpt

                excerpt = _read_light_text_excerpt(path, max_bytes=3000)
                if not excerpt.strip():
                    return {"ok": False, "error": f"Kein Textlayer in '{path.name}' lesbar."}
                res = self._client.classify_text_to_map(
                    excerpt,
                    system_map_text=map_text,
                    filename_hint=path.name,
                )
                if not res.get("ok"):
                    return res
                saved = self._save_cache(sha, "document", res)
                return {"ok": True, **saved}

            return {"ok": False, "error": f"Dateityp '{ext}' wird von der KI-Inhaltsprüfung nicht unterstützt."}
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
