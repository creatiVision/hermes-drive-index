"""
Throttled Background File Intelligence & GTD Pre-Labeling Service.

Continuously (and pauseably) inspects files in Dumpzones / prioritized folders in the
background, constructs content-grounded FileDossiers (GTD + LifeSphere + DocumentKind +
EntityTag), caches them permanently by SHA-256 in SQLite (+ fast stat index), and
optionally mirrors tags losslessly into Linux extended attributes (`xattr`).

Never renames, moves, unpacks, or modifies file bytes.

Copyright (c) 2026 creatiVision
Licensed under the Apache License, Version 2.0 (the "License").
See LICENSE in the repository root for license information.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any, Callable, Sequence

from hermes_auto_organizer.application.use_cases.multimodal_inspector import MultimodalMediaInspector
from hermes_auto_organizer.domain.file_dossier import (
    DocumentKind,
    FileDossier,
    GtdState,
    LifeSphere,
    parse_enum_safe,
)
from hermes_auto_organizer.domain.structure_logic import _is_system_folder
from hermes_auto_organizer.domain.system_map import (
    SystemOrganizationMap,
    format_global_map_for_llm,
)
from hermes_auto_organizer.infrastructure.ai.hermes_profile_models import HermesProfileModelClient
from hermes_auto_organizer.infrastructure.parsers.deep_content_extractor import (
    RawExtractedContent,
    build_deterministic_local_dossier,
    extract_raw_content,
    is_sensitive_path,
)
from hermes_auto_organizer.infrastructure.storage.docker_mounts import docker_mount_service
from hermes_auto_organizer.infrastructure.storage.hashing import compute_full_sha256
from hermes_auto_organizer.infrastructure.storage.xattr_tagger import write_dossier_xattrs

logger = logging.getLogger("hermes_auto_organizer.use_cases.background_file_analyzer")


def _default_state_db() -> Path:
    base = Path(os.getenv("HERMES_ORGANIZER_STATE_DIR", str(Path.home() / ".hermes")))
    base.mkdir(parents=True, exist_ok=True)
    return base / "auto_organizer_state.db"


class BackgroundFileAnalyzer:
    """Managed, throttled background worker building SHA-256 cached FileDossiers with GTD pre-labels."""

    def __init__(
        self,
        *,
        db_path: Path | str | None = None,
        model_client: HermesProfileModelClient | None = None,
        multimodal_inspector: MultimodalMediaInspector | None = None,
        system_map_provider: Callable[[], SystemOrganizationMap] | None = None,
        few_shot_provider: Callable[[], str] | None = None,
        batch_pause_sec: float = 0.45,
        write_xattr_by_default: bool = False,
    ) -> None:
        self._db_path = Path(db_path) if db_path else _default_state_db()
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._client = model_client or HermesProfileModelClient()
        self._mm_inspector = multimodal_inspector or MultimodalMediaInspector(
            db_path=self._db_path,
            model_client=self._client,
        )
        self._system_map_provider = system_map_provider
        self._few_shot_provider = few_shot_provider
        self._batch_pause_sec = batch_pause_sec
        self._write_xattr = write_xattr_by_default

        self._lock = threading.Lock()
        self._running = False
        self._paused = False
        self._prioritized_host_paths: list[str] = []
        self._current_file: str = ""
        self._analyzed_in_session = 0
        self._errors_in_session = 0
        self._last_activity_at: str = ""
        self._worker_thread: threading.Thread | None = None

        self._known_hashes: set[str] = set()
        self._stat_index: dict[str, tuple[int, int, str]] = {}  # host_path -> (mtime_ns, size, sha256)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self._db_path), timeout=15.0)
        con.row_factory = sqlite3.Row
        return con

    def _init_schema(self) -> None:
        con = self._connect()
        try:
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS file_dossiers (
                    content_sha256 TEXT PRIMARY KEY,
                    dossier_json TEXT NOT NULL,
                    gtd_state TEXT NOT NULL,
                    sphere TEXT NOT NULL,
                    doc_kind TEXT NOT NULL,
                    understood INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS file_stat_cache (
                    host_path TEXT PRIMARY KEY,
                    mtime_ns INTEGER NOT NULL,
                    file_size INTEGER NOT NULL,
                    content_sha256 TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS analyzer_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            con.commit()
            rows = con.execute("SELECT content_sha256 FROM file_dossiers;").fetchall()
            self._known_hashes = {str(r["content_sha256"]) for r in rows}
            srows = con.execute("SELECT host_path, mtime_ns, file_size, content_sha256 FROM file_stat_cache;").fetchall()
            for sr in srows:
                self._stat_index[str(sr["host_path"])] = (
                    int(sr["mtime_ns"]),
                    int(sr["file_size"]),
                    str(sr["content_sha256"]),
                )
            xrow = con.execute("SELECT value FROM analyzer_settings WHERE key = 'write_xattr';").fetchone()
            if xrow is not None:
                self._write_xattr = str(xrow["value"]).lower() == "true"
        finally:
            con.close()

    def _to_host_path(self, raw_path: str) -> str:
        translated = docker_mount_service.translate_to_host_path(raw_path)
        return translated or raw_path

    def _to_active_path(self, host_path: str) -> Path:
        if docker_mount_service.is_in_container():
            cpath = docker_mount_service.translate_to_container_path(host_path)
            if cpath:
                return Path(cpath)
        return Path(host_path).expanduser().resolve()

    def set_write_xattr(self, enabled: bool) -> None:
        self._write_xattr = bool(enabled)
        con = self._connect()
        try:
            con.execute(
                "INSERT OR REPLACE INTO analyzer_settings (key, value) VALUES ('write_xattr', ?);",
                ("true" if self._write_xattr else "false",),
            )
            con.commit()
        finally:
            con.close()

    # ── Fast O(1) Cache Lookups ───────────────────────────────────────────────

    def get_dossier_by_hash(self, sha256: str) -> FileDossier | None:
        if sha256 not in self._known_hashes:
            return None
        con = self._connect()
        try:
            row = con.execute(
                "SELECT dossier_json FROM file_dossiers WHERE content_sha256 = ?;",
                (sha256,),
            ).fetchone()
            if not row:
                return None
            return FileDossier.from_dict(json.loads(row["dossier_json"]))
        finally:
            con.close()

    def get_cached_dossier_for_path(self, active_path: Path, host_path: str | None = None) -> FileDossier | None:
        """
        Zero-read lookup when file (host_path, mtime_ns, size) matches stat cache;
        otherwise computes SHA-256 only if _known_hashes is non-empty and size <= 50 MB.
        """
        if not self._known_hashes:
            return None
        try:
            st = active_path.stat()
        except OSError:
            return None

        hp = host_path or self._to_host_path(str(active_path))
        cached_stat = self._stat_index.get(hp)
        if cached_stat and cached_stat[0] == st.st_mtime_ns and cached_stat[1] == st.st_size:
            return self.get_dossier_by_hash(cached_stat[2])

        if st.st_size > 50 * 1024 * 1024 or not active_path.is_file():
            return None

        try:
            sha = compute_full_sha256(active_path)
        except OSError:
            return None

        self._record_stat(hp, st.st_mtime_ns, st.st_size, sha)
        return self.get_dossier_by_hash(sha)

    def _record_stat(self, host_path: str, mtime_ns: int, file_size: int, sha256: str) -> None:
        self._stat_index[host_path] = (mtime_ns, file_size, sha256)
        con = self._connect()
        try:
            con.execute(
                """
                INSERT OR REPLACE INTO file_stat_cache (host_path, mtime_ns, file_size, content_sha256)
                VALUES (?, ?, ?, ?);
                """,
                (host_path, mtime_ns, file_size, sha256),
            )
            con.commit()
        finally:
            con.close()

    def save_dossier(self, dossier: FileDossier, *, active_path: Path | None = None, host_path: str | None = None) -> None:
        now = datetime.now(timezone.utc).isoformat()
        con = self._connect()
        try:
            con.execute(
                """
                INSERT OR REPLACE INTO file_dossiers (
                    content_sha256, dossier_json, gtd_state, sphere, doc_kind, understood, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    dossier.content_sha256,
                    json.dumps(dossier.to_dict(), ensure_ascii=False),
                    dossier.gtd_state.value,
                    dossier.sphere.value,
                    dossier.doc_kind.value,
                    1 if dossier.understood else 0,
                    now,
                ),
            )
            con.commit()
            self._known_hashes.add(dossier.content_sha256)
        finally:
            con.close()

        if active_path is not None and active_path.exists():
            try:
                st = active_path.stat()
                hp = host_path or self._to_host_path(str(active_path))
                self._record_stat(hp, st.st_mtime_ns, st.st_size, dossier.content_sha256)
            except OSError:
                pass
            if self._write_xattr and dossier.understood:
                write_dossier_xattrs(active_path, dossier)

    # ── Core Batch & Single File Analysis ────────────────────────────────────

    def analyze_files_sync(
        self,
        paths: Sequence[Path],
        *,
        system_map: SystemOrganizationMap | None = None,
        few_shot_text: str = "",
        force_refresh: bool = False,
        include_media: bool = True,
    ) -> list[FileDossier]:
        """
        Synchronously analyze a sequence of files (used both by the background worker loop
        and by explicit batch/test calls). Text/CSV/PDF/ZIP files run in 8-file Triage batches!
        """
        smap = system_map or (self._system_map_provider() if self._system_map_provider else None)
        map_text = format_global_map_for_llm(smap) if smap is not None else ""
        fs_text = few_shot_text or (self._few_shot_provider() if self._few_shot_provider else "")

        results_by_sha: dict[str, FileDossier] = {}
        ordered_shas: list[tuple[Path, str]] = []
        text_batch: list[tuple[Path, str, RawExtractedContent]] = []
        media_queue: list[tuple[Path, str, RawExtractedContent]] = []

        for p in paths:
            if not p.exists() or not p.is_file() or p.is_symlink() or is_sensitive_path(p):
                continue
            hp = self._to_host_path(str(p))
            if not force_refresh:
                cached = self.get_cached_dossier_for_path(p, hp)
                if cached is not None:
                    results_by_sha[cached.content_sha256] = cached
                    ordered_shas.append((p, cached.content_sha256))
                    continue

            try:
                if p.stat().st_size > 50 * 1024 * 1024:
                    continue
                sha = compute_full_sha256(p)
            except OSError:
                continue

            ordered_shas.append((p, sha))
            if not force_refresh:
                existing = self.get_dossier_by_hash(sha)
                if existing is not None:
                    st = p.stat()
                    self._record_stat(hp, st.st_mtime_ns, st.st_size, sha)
                    results_by_sha[sha] = existing
                    continue

            raw = extract_raw_content(p)
            if raw.media_category in {"image", "video", "audio"} and p.suffix.lower() != ".svg":
                if include_media:
                    media_queue.append((p, sha, raw))
                else:
                    unready = FileDossier(
                        content_sha256=sha,
                        file_size=p.stat().st_size,
                        extension=p.suffix.lower(),
                        understood=False,
                        analysis_source="pending_media",
                        summary_de="Mediendatei wartet auf Hintergrund-Vision/Audio-Analyse.",
                        gtd_state=GtdState.UNANALYZED,
                    )
                    results_by_sha[sha] = unready
            elif not raw.readable or raw.media_category == "installer":
                det = build_deterministic_local_dossier(path=p, sha256=sha, raw=raw)
                self.save_dossier(det, active_path=p, host_path=hp)
                results_by_sha[sha] = det
            else:
                text_batch.append((p, sha, raw))

        # 1. Process text/document/spreadsheet/archive files in fast 8-file Triage batches
        for idx in range(0, len(text_batch), 8):
            chunk = text_batch[idx : idx + 8]
            payload_items = [
                {
                    "sha256": sha,
                    "file_name": p.name,
                    "media_category": raw.media_category,
                    "excerpt_text": raw.excerpt_text,
                }
                for p, sha, raw in chunk
            ]
            batch_res = self._client.classify_file_dossiers_batch(
                payload_items,
                system_map_text=map_text,
                few_shot_text=fs_text,
            )
            llm_map = batch_res.get("results", {}) if batch_res.get("ok") else {}
            model_used = str(batch_res.get("model_used") or "")

            for p, sha, raw in chunk:
                hp = self._to_host_path(str(p))
                llm_entry = llm_map.get(sha)
                if isinstance(llm_entry, dict) and llm_entry.get("summary_de"):
                    dossier = FileDossier(
                        content_sha256=sha,
                        file_size=p.stat().st_size,
                        extension=p.suffix.lower(),
                        understood=True,
                        analysis_source="triage_llm",
                        summary_de=str(llm_entry.get("summary_de", ""))[:220],
                        gtd_state=parse_enum_safe(GtdState, llm_entry.get("gtd_state"), GtdState.REFERENCE),
                        sphere=parse_enum_safe(LifeSphere, llm_entry.get("sphere"), LifeSphere.UNKNOWN),
                        doc_kind=parse_enum_safe(DocumentKind, llm_entry.get("doc_kind"), DocumentKind.DOCUMENT_NOTES),
                        entity_tag=str(llm_entry.get("entity_tag") or "").strip(),
                        detected_date=str(llm_entry.get("detected_date") or raw.detected_date).strip(),
                        keywords=tuple(str(k) for k in (llm_entry.get("keywords") or ())[:8] if k),
                        archive_members_preview=raw.archive_members[:10],
                        suggested_target_host_path=str(llm_entry.get("suggested_target_host_path") or ""),
                        confidence=float(llm_entry.get("confidence") or 0.85),
                        model_used=model_used,
                    )
                else:
                    # Graceful deterministic content-grounded fallback (never guesses unreadable files!)
                    dossier = build_deterministic_local_dossier(path=p, sha256=sha, raw=raw)
                self.save_dossier(dossier, active_path=p, host_path=hp)
                results_by_sha[sha] = dossier
                self._analyzed_in_session += 1

        # 2. Process media files (images, videos, audio, scanned PDFs) via MultimodalMediaInspector
        if include_media and smap is not None:
            for p, sha, raw in media_queue:
                hp = self._to_host_path(str(p))
                mm_res = self._mm_inspector.inspect_file(p, smap, force_refresh=force_refresh)
                if mm_res.get("ok"):
                    default_kind = (
                        DocumentKind.VIDEO_MEDIA
                        if raw.media_category == "video"
                        else (DocumentKind.AUDIO_VOICE if raw.media_category == "audio" else DocumentKind.PHOTO_GRAPHIC)
                    )
                    dossier = FileDossier(
                        content_sha256=sha,
                        file_size=p.stat().st_size,
                        extension=p.suffix.lower(),
                        understood=True,
                        analysis_source=f"{raw.media_category}_llm",
                        summary_de=str(mm_res.get("summary_de") or "")[:220],
                        gtd_state=parse_enum_safe(GtdState, mm_res.get("gtd_state"), GtdState.REFERENCE),
                        sphere=parse_enum_safe(LifeSphere, mm_res.get("sphere"), LifeSphere.MEDIA),
                        doc_kind=parse_enum_safe(DocumentKind, mm_res.get("doc_kind"), default_kind),
                        entity_tag=str(mm_res.get("entity_tag") or "").strip(),
                        detected_date=raw.detected_date,
                        keywords=tuple(str(k) for k in (mm_res.get("keywords") or ())[:8] if k),
                        suggested_target_host_path=str(mm_res.get("suggested_target_host_path") or ""),
                        confidence=float(mm_res.get("confidence") or 0.85),
                        model_used=str(mm_res.get("model_used") or ""),
                    )
                    self.save_dossier(dossier, active_path=p, host_path=hp)
                    results_by_sha[sha] = dossier
                    self._analyzed_in_session += 1
                else:
                    self._errors_in_session += 1

        return [results_by_sha[sha] for _, sha in ordered_shas if sha in results_by_sha]

    # ── Background Worker Controls & Progress Status ─────────────────────────

    def start(self) -> dict[str, Any]:
        with self._lock:
            self._paused = False
            if self._worker_thread is not None and self._worker_thread.is_alive():
                return self.get_status()
            self._running = True
            self._worker_thread = threading.Thread(
                target=self._background_loop,
                name="hermes-bg-file-analyzer",
                daemon=True,
            )
            self._worker_thread.start()
        return self.get_status()

    def pause(self) -> dict[str, Any]:
        with self._lock:
            self._paused = True
        return self.get_status()

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self._running = False
            self._paused = False
        return self.get_status()

    def prioritize_folder(self, host_path: str) -> dict[str, Any]:
        clean = self._to_host_path(host_path.strip())
        with self._lock:
            if clean in self._prioritized_host_paths:
                self._prioritized_host_paths.remove(clean)
            self._prioritized_host_paths.insert(0, clean)
        return self.start()

    def _collect_pending_files(self) -> list[Path]:
        candidates_roots: list[str] = []
        with self._lock:
            candidates_roots.extend(self._prioritized_host_paths)

        if self._system_map_provider is not None:
            try:
                smap = self._system_map_provider()
                for dz in smap.dumpzones():
                    if dz.host_path not in candidates_roots:
                        candidates_roots.append(dz.host_path)
            except Exception:
                pass

        pending: list[Path] = []
        for root_hp in candidates_roots:
            act_dir = self._to_active_path(root_hp)
            if not act_dir.exists() or not act_dir.is_dir():
                continue
            try:
                for entry in sorted(act_dir.iterdir(), key=lambda e: e.name.lower()):
                    if entry.is_symlink() or not entry.is_file() or entry.name.startswith("."):
                        continue
                    if is_sensitive_path(entry):
                        continue
                    hp = self._to_host_path(str(entry))
                    if self.get_cached_dossier_for_path(entry, hp) is None:
                        pending.append(entry)
                        if len(pending) >= 40:
                            return pending
            except OSError:
                continue
        return pending

    def _background_loop(self) -> None:
        while True:
            with self._lock:
                if not self._running:
                    break
                is_paused = self._paused

            if is_paused:
                time.sleep(1.0)
                continue

            pending = self._collect_pending_files()
            if not pending:
                self._current_file = ""
                time.sleep(4.0)
                continue

            batch = pending[:4]
            self._current_file = self._to_host_path(str(batch[0]))
            try:
                self.analyze_files_sync(batch, include_media=True)
                self._last_activity_at = datetime.now(timezone.utc).isoformat()
            except Exception as exc:
                logger.debug("Background analyzer step error: %s", exc)
                self._errors_in_session += 1
            finally:
                self._current_file = ""

            time.sleep(self._batch_pause_sec)

    def get_folder_dossier_summary(self, host_path: str) -> dict[str, Any]:
        """Return exact analyzed vs pending counts and GTD breakdown for a folder."""
        act_dir = self._to_active_path(host_path)
        total = 0
        analyzed = 0
        gtd_counts: Counter[str] = Counter()
        sphere_counts: Counter[str] = Counter()

        if act_dir.exists() and act_dir.is_dir():
            try:
                for entry in act_dir.iterdir():
                    if entry.is_symlink() or not entry.is_file() or entry.name.startswith(".") or _is_system_folder(entry.name):
                        continue
                    total += 1
                    hp = self._to_host_path(str(entry))
                    dos = self.get_cached_dossier_for_path(entry, hp)
                    if dos is not None and dos.understood:
                        analyzed += 1
                        gtd_counts[dos.gtd_state.value] += 1
                        sphere_counts[dos.sphere.value] += 1
                    else:
                        gtd_counts[GtdState.UNANALYZED.value] += 1
            except OSError:
                pass

        return {
            "host_path": self._to_host_path(str(act_dir)),
            "total_files": total,
            "analyzed_files": analyzed,
            "pending_files": max(0, total - analyzed),
            "gtd_counts": dict(gtd_counts),
            "sphere_counts": dict(sphere_counts),
        }

    def get_status(self, folder_host_path: str | None = None) -> dict[str, Any]:
        alive = bool(self._worker_thread is not None and self._worker_thread.is_alive() and self._running)
        state = "paused" if (alive and self._paused) else ("running" if alive else "idle")
        out: dict[str, Any] = {
            "state": state,
            "write_xattr": self._write_xattr,
            "total_cached_dossiers": len(self._known_hashes),
            "analyzed_in_session": self._analyzed_in_session,
            "errors_in_session": self._errors_in_session,
            "current_file": self._current_file,
            "prioritized_folders": list(self._prioritized_host_paths[:5]),
            "last_activity_at": self._last_activity_at,
        }
        if folder_host_path:
            out["folder_summary"] = self.get_folder_dossier_summary(folder_host_path)
        return out
