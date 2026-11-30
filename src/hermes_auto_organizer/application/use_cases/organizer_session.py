"""
Unified Organizer Session Service (Tree-First, KISS Logic Check, Atomic Execution & Rollback).

Single application service shared by the Dashboard API, CLI, and Hermes Agent tools.
Eliminates split-brain behavior and guarantees:
- Tree-First profiling (respects existing subfolders; treats loose top-folder files as an inbox)
- Mandatory Pre-Sort KISS Structure Logic Check before every sorting evaluation
- Human-readable per-drive DriveConceptSummary for direct user review
- Exclusively full host-system paths in every public payload
- Atomic SHA-256 verified execution via AtomicExecutionRunner + LIFO 1-click rollback
- Mandatory First-Run Acceptance Gate + automatic Post-Run Re-Evaluation

Copyright (c) 2026 creatiVision
Licensed under the Apache License, Version 2.0 (the "License").
See LICENSE in the repository root for license information.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import re
import shutil
import sqlite3
import time
from typing import Any, Sequence
from uuid import UUID, uuid4

from hermes_auto_organizer.application.use_cases.sync_mirror_service import SyncMirrorService
from hermes_auto_organizer.domain.change_manifest import (
    ChangeManifest,
    ConfidenceTier,
    DriveConceptSummary,
    PlannedFileAction,
    TargetFolderGroup,
)
from hermes_auto_organizer.domain.models import (
    ExecutionRecord,
    MoveIntent,
    OperationType,
    RollbackState,
)
from hermes_auto_organizer.domain.policies import (
    CollisionPolicy,
    DiskCleaningPolicy,
    PolicyViolationError,
)
from hermes_auto_organizer.domain.profiler_models import FolderProfile
from hermes_auto_organizer.domain.run_evaluator import (
    WorkflowMode,
    WorkflowTrustRecord,
    can_enable_auto_sort,
    evaluate_post_run,
)
from hermes_auto_organizer.domain.structure_logic import (
    StructureLogicChecker,
    StructureLogicIssue,
    _is_system_folder,
    _normalize_tokens,
)
from hermes_auto_organizer.infrastructure.storage.atomic_runner import (
    AtomicExecutionRunner,
    ExecutionError,
)
from hermes_auto_organizer.infrastructure.storage.docker_mounts import docker_mount_service
from hermes_auto_organizer.infrastructure.storage.hashing import compute_full_sha256
from hermes_auto_organizer.infrastructure.storage.recursive_profiler import RecursiveSubtreeProfiler

try:
    from send2trash import send2trash
except ImportError:
    send2trash = None

logger = logging.getLogger("hermes_auto_organizer.use_cases.organizer_session")

_RE_YEAR = re.compile(r"\b(20\d{2})\b")
_RE_PROTECTED_TOP_FILES = re.compile(r"^(readme|license|changelog|agents|claude|makefile)", re.IGNORECASE)
_TEXT_READ_EXTS = {".txt", ".md", ".csv", ".json", ".yaml", ".yml", ".log", ".xml", ".html"}

_FLAT_CATEGORY_MAP: dict[str, tuple[str, str, float]] = {
    ".pdf": ("Dokumente", "PDF-Dokument erkannt", 0.91),
    ".docx": ("Dokumente", "Word-Dokument erkannt", 0.91),
    ".doc": ("Dokumente", "Dokument erkannt", 0.90),
    ".odt": ("Dokumente", "OpenDocument-Text erkannt", 0.90),
    ".txt": ("Dokumente", "Textdatei erkannt", 0.82),
    ".md": ("Dokumente", "Markdown-Notiz erkannt", 0.85),
    ".xlsx": ("Tabellen_Daten", "Tabellenkalkulation erkannt", 0.91),
    ".xls": ("Tabellen_Daten", "Tabellenkalkulation erkannt", 0.90),
    ".csv": ("Tabellen_Daten", "CSV-Datendatei erkannt", 0.90),
    ".ods": ("Tabellen_Daten", "OpenDocument-Tabelle erkannt", 0.90),
    ".jpg": ("Bilder_Medien", "Bilddatei erkannt", 0.92),
    ".jpeg": ("Bilder_Medien", "Bilddatei erkannt", 0.92),
    ".png": ("Bilder_Medien", "Bilddatei erkannt", 0.92),
    ".webp": ("Bilder_Medien", "Bilddatei erkannt", 0.92),
    ".svg": ("Bilder_Medien", "Vektorgrafik erkannt", 0.90),
    ".mp4": ("Bilder_Medien", "Videodatei erkannt", 0.92),
    ".mov": ("Bilder_Medien", "Videodatei erkannt", 0.92),
    ".mp3": ("Bilder_Medien", "Audiodatei erkannt", 0.91),
    ".zip": ("Archive_Installer", "Archivdatei erkannt", 0.90),
    ".tar": ("Archive_Installer", "Archivdatei erkannt", 0.90),
    ".gz": ("Archive_Installer", "Archivdatei erkannt", 0.90),
    ".7z": ("Archive_Installer", "Archivdatei erkannt", 0.90),
    ".deb": ("Archive_Installer", "Installationspaket erkannt", 0.93),
    ".appimage": ("Archive_Installer", "Installationspaket erkannt", 0.93),
    ".dmg": ("Archive_Installer", "Installationspaket erkannt", 0.93),
    ".py": ("Projekte_Code", "Quellcode-Datei erkannt", 0.90),
    ".js": ("Projekte_Code", "Quellcode-Datei erkannt", 0.90),
    ".ts": ("Projekte_Code", "Quellcode-Datei erkannt", 0.90),
}

_STOP_TOKENS = frozenset({"der", "die", "das", "und", "mit", "fuer", "von", "pdf", "doc", "docx", "txt", "file", "new", "copy"})


def _default_organizer_db() -> Path:
    base = Path(os.getenv("HERMES_ORGANIZER_STATE_DIR", str(Path.home() / ".hermes")))
    base.mkdir(parents=True, exist_ok=True)
    return base / "auto_organizer_state.db"


def _read_light_text_excerpt(path: Path, max_bytes: int = 2048, max_pdf_bytes: int = 2 * 1024 * 1024) -> str:
    """Fast, bounded content preview so classification checks contents without stalling interactive scans."""
    ext = path.suffix.lower()
    try:
        if ext in _TEXT_READ_EXTS:
            with path.open("rb") as fh:
                return fh.read(max_bytes).decode("utf-8", errors="ignore")
        if ext == ".pdf":
            if path.stat().st_size > max_pdf_bytes:
                return ""
            logging.getLogger("pypdf").setLevel(logging.ERROR)
            from pypdf import PdfReader

            reader = PdfReader(str(path), strict=False)
            if not reader.pages:
                return ""
            txt = reader.pages[0].extract_text() or ""
            return txt[:max_bytes]
        if ext == ".docx":
            if path.stat().st_size > max_pdf_bytes:
                return ""
            from docx import Document

            doc = Document(str(path))
            chunks = [p.text for p in doc.paragraphs[:15] if p.text]
            return " ".join(chunks)[:max_bytes]
    except Exception:
        return ""
    return ""


def _flatten_target_folders(profile: FolderProfile) -> list[FolderProfile]:
    """Collect all valid existing subdirectories in a tree (excluding root & system folders)."""
    out: list[FolderProfile] = []

    def _visit(node: FolderProfile) -> None:
        for child in node.subfolders:
            if _is_system_folder(child.name):
                continue
            out.append(child)
            _visit(child)

    _visit(profile)
    return out


def _max_profile_depth(profile: FolderProfile) -> int:
    valid = [c for c in profile.subfolders if not _is_system_folder(c.name)]
    if not valid:
        return profile.depth
    return max(_max_profile_depth(c) for c in valid)


class OrganizerSessionService:
    """Orchestrates Tree-First evaluation, KISS logic checks, transparent manifests, and atomic execution."""

    def __init__(
        self,
        *,
        db_path: Path | str | None = None,
        sync_mirror_service: SyncMirrorService | None = None,
        profiler: RecursiveSubtreeProfiler | None = None,
        enforce_container_mounts: bool | None = None,
    ) -> None:
        self._db_path = Path(db_path) if db_path else _default_organizer_db()
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._sync_mirror = sync_mirror_service or SyncMirrorService()
        self._profiler = profiler or RecursiveSubtreeProfiler()
        self._enforce_mounts = (
            enforce_container_mounts
            if enforce_container_mounts is not None
            else docker_mount_service.is_in_container()
        )
        self._manifest_cache: dict[str, ChangeManifest] = {}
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
                CREATE TABLE IF NOT EXISTS workflow_trust (
                    root_host_path TEXT PRIMARY KEY,
                    mode TEXT NOT NULL DEFAULT 'manual_review',
                    accepted_runs_count INTEGER NOT NULL DEFAULT 0,
                    known_subfolder_names TEXT NOT NULL DEFAULT '[]',
                    pinned_host_paths TEXT NOT NULL DEFAULT '[]',
                    ignored_logic_keys TEXT NOT NULL DEFAULT '[]',
                    concept_confirmed INTEGER NOT NULL DEFAULT 0,
                    last_verdict TEXT NOT NULL DEFAULT 'awaiting_first_acceptance',
                    last_reason_de TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS execution_batches (
                    batch_id TEXT PRIMARY KEY,
                    manifest_id TEXT NOT NULL,
                    root_host_path TEXT NOT NULL,
                    executed_count INTEGER NOT NULL DEFAULT 0,
                    failed_count INTEGER NOT NULL DEFAULT 0,
                    rollback_state TEXT NOT NULL DEFAULT 'EXECUTED',
                    evaluation_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS execution_records (
                    id TEXT PRIMARY KEY,
                    batch_id TEXT NOT NULL,
                    seq_order INTEGER NOT NULL,
                    action_type TEXT NOT NULL,
                    source_host_path TEXT NOT NULL,
                    destination_host_path TEXT NOT NULL,
                    source_container_path TEXT NOT NULL,
                    destination_container_path TEXT NOT NULL,
                    source_sha256 TEXT NOT NULL,
                    rollback_state TEXT NOT NULL DEFAULT 'EXECUTED',
                    executed_at TEXT NOT NULL
                );
                """
            )
            con.commit()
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

    def get_trust_record(self, root_host_path: str) -> WorkflowTrustRecord:
        con = self._connect()
        try:
            row = con.execute(
                "SELECT * FROM workflow_trust WHERE root_host_path = ?;",
                (root_host_path,),
            ).fetchone()
            if not row:
                return WorkflowTrustRecord(root_host_path=root_host_path)
            return WorkflowTrustRecord(
                root_host_path=row["root_host_path"],
                mode=WorkflowMode(row["mode"]),
                accepted_runs_count=int(row["accepted_runs_count"] or 0),
                known_subfolder_names=tuple(json.loads(row["known_subfolder_names"] or "[]")),
                pinned_host_paths=tuple(json.loads(row["pinned_host_paths"] or "[]")),
                ignored_logic_keys=tuple(json.loads(row["ignored_logic_keys"] or "[]")),
                concept_confirmed=bool(row["concept_confirmed"]),
                last_verdict=row["last_verdict"],
                last_reason_de=row["last_reason_de"],
                updated_at=row["updated_at"],
            )
        finally:
            con.close()

    def _save_trust_record(self, rec: WorkflowTrustRecord) -> None:
        con = self._connect()
        try:
            con.execute(
                """
                INSERT INTO workflow_trust (
                    root_host_path, mode, accepted_runs_count, known_subfolder_names,
                    pinned_host_paths, ignored_logic_keys, concept_confirmed,
                    last_verdict, last_reason_de, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(root_host_path) DO UPDATE SET
                    mode = excluded.mode,
                    accepted_runs_count = excluded.accepted_runs_count,
                    known_subfolder_names = excluded.known_subfolder_names,
                    pinned_host_paths = excluded.pinned_host_paths,
                    ignored_logic_keys = excluded.ignored_logic_keys,
                    concept_confirmed = excluded.concept_confirmed,
                    last_verdict = excluded.last_verdict,
                    last_reason_de = excluded.last_reason_de,
                    updated_at = excluded.updated_at;
                """,
                (
                    rec.root_host_path,
                    rec.mode.value,
                    rec.accepted_runs_count,
                    json.dumps(list(rec.known_subfolder_names)),
                    json.dumps(list(rec.pinned_host_paths)),
                    json.dumps(list(rec.ignored_logic_keys)),
                    1 if rec.concept_confirmed else 0,
                    rec.last_verdict,
                    rec.last_reason_de,
                    rec.updated_at,
                ),
            )
            con.commit()
        finally:
            con.close()

    def set_pin(self, root_host_path: str, target_host_path: str, pinned: bool = True) -> dict[str, Any]:
        canonical_root = self._to_host_path(root_host_path)
        canonical_target = self._to_host_path(target_host_path)
        rec = self.get_trust_record(canonical_root)
        pins = set(rec.pinned_host_paths)
        if pinned:
            pins.add(canonical_target)
        else:
            pins.discard(canonical_target)
        updated = WorkflowTrustRecord(
            root_host_path=rec.root_host_path,
            mode=rec.mode,
            accepted_runs_count=rec.accepted_runs_count,
            known_subfolder_names=rec.known_subfolder_names,
            pinned_host_paths=tuple(sorted(pins)),
            ignored_logic_keys=rec.ignored_logic_keys,
            concept_confirmed=rec.concept_confirmed,
            last_verdict=rec.last_verdict,
            last_reason_de=rec.last_reason_de,
        )
        self._save_trust_record(updated)
        return {"ok": True, "trust_record": updated.to_dict()}

    def ignore_logic_issue(self, root_host_path: str, issue_key: str) -> dict[str, Any]:
        canonical_root = self._to_host_path(root_host_path)
        rec = self.get_trust_record(canonical_root)
        ignored = tuple(sorted(set(rec.ignored_logic_keys) | {issue_key}))
        updated = WorkflowTrustRecord(
            root_host_path=rec.root_host_path,
            mode=rec.mode,
            accepted_runs_count=rec.accepted_runs_count,
            known_subfolder_names=rec.known_subfolder_names,
            pinned_host_paths=rec.pinned_host_paths,
            ignored_logic_keys=ignored,
            concept_confirmed=rec.concept_confirmed,
            last_verdict=rec.last_verdict,
            last_reason_de=rec.last_reason_de,
        )
        self._save_trust_record(updated)
        return {"ok": True, "trust_record": updated.to_dict()}

    def confirm_concept(self, root_host_path: str, confirmed: bool = True) -> dict[str, Any]:
        canonical_root = self._to_host_path(root_host_path)
        rec = self.get_trust_record(canonical_root)
        updated = WorkflowTrustRecord(
            root_host_path=rec.root_host_path,
            mode=rec.mode,
            accepted_runs_count=rec.accepted_runs_count,
            known_subfolder_names=rec.known_subfolder_names,
            pinned_host_paths=rec.pinned_host_paths,
            ignored_logic_keys=rec.ignored_logic_keys,
            concept_confirmed=confirmed,
            last_verdict=rec.last_verdict,
            last_reason_de=rec.last_reason_de,
        )
        self._save_trust_record(updated)
        return {"ok": True, "trust_record": updated.to_dict()}

    def set_workflow_mode(self, root_host_path: str, mode: str) -> dict[str, Any]:
        canonical_root = self._to_host_path(root_host_path)
        rec = self.get_trust_record(canonical_root)
        target_mode = WorkflowMode(mode)

        if target_mode == WorkflowMode.AUTO_SORT:
            allowed, reason = can_enable_auto_sort(rec)
            if not allowed:
                return {"ok": False, "error": reason, "trust_record": rec.to_dict()}

        updated = WorkflowTrustRecord(
            root_host_path=rec.root_host_path,
            mode=target_mode,
            accepted_runs_count=rec.accepted_runs_count,
            known_subfolder_names=rec.known_subfolder_names,
            pinned_host_paths=rec.pinned_host_paths,
            ignored_logic_keys=rec.ignored_logic_keys,
            concept_confirmed=rec.concept_confirmed,
            last_verdict=rec.last_verdict,
            last_reason_de=rec.last_reason_de,
        )
        self._save_trust_record(updated)
        return {"ok": True, "trust_record": updated.to_dict()}

    def evaluate_folder(
        self,
        host_path: str,
        *,
        apply_logic_fixes: Sequence[str] | None = None,
    ) -> dict[str, Any]:
        """Step 1+2: Profile existing tree, run KISS Pre-Sort Logic Check, and build transparent ChangeManifest."""
        if not host_path or not host_path.strip():
            return {"ok": False, "error": "Bitte einen gültigen Host-Ordnerpfad angeben."}

        active_path = self._to_active_path(host_path.strip())
        canonical_host = self._to_host_path(str(active_path))
        if canonical_host == str(active_path) and not host_path.strip().startswith("/opt/data"):
            canonical_host = str(Path(host_path.strip()).expanduser().resolve())

        if not active_path.exists() or not active_path.is_dir():
            return {
                "ok": False,
                "root_host_path": canonical_host,
                "error": f"Ordner existiert nicht oder ist nicht erreichbar: {canonical_host}",
            }

        trust = self.get_trust_record(canonical_host)
        profile = self._profiler.profile_directory(
            active_path,
            max_depth=5,
            include_hidden=False,
            stop_at_project_roots=True,
        )
        logic_issues = StructureLogicChecker.analyze(
            profile,
            ignored_keys=trust.ignored_logic_keys,
            max_recommended_depth=4,
            path_mapper=self._to_host_path,
        )

        all_subdirs = _flatten_target_folders(profile)
        valid_top_subdirs = [c for c in profile.subfolders if not _is_system_folder(c.name)]
        tree_mode = "EXISTING_TREE_INBOX" if valid_top_subdirs else "FLAT_DUMPZONE"

        pinned_set = set(trust.pinned_host_paths)
        grouped_actions: dict[str, list[PlannedFileAction]] = defaultdict(list)
        unclear_actions: list[PlannedFileAction] = []
        root_sync_badges = self._sync_mirror.get_sync_badges_for_path(canonical_host)

        # 1. Optional user-selected KISS structure fixes (explicit opt-in only)
        fix_keys = set(apply_logic_fixes or ())
        if fix_keys:
            self._append_structure_fix_actions(
                logic_issues=logic_issues,
                selected_keys=fix_keys,
                grouped_actions=grouped_actions,
                root_sync_badges=root_sync_badges,
            )

        # 2. Classify loose files sitting directly in the top folder (Inbox / Drop-Zone)
        loose_files = sorted(
            [
                p
                for p in active_path.iterdir()
                if p.is_file() and not p.name.startswith(".") and not _RE_PROTECTED_TOP_FILES.match(p.name)
            ],
            key=lambda p: p.name.lower(),
        )

        planned_targets_in_batch: set[str] = set()
        content_deadline = time.monotonic() + 1.5  # Strict interactive budget so 200+ PDFs never stall UI
        for src_path in loose_files:
            src_host = self._to_host_path(str(src_path))
            if src_host in pinned_set:
                continue

            size_bytes = src_path.stat().st_size
            file_badges = list(root_sync_badges)

            if tree_mode == "EXISTING_TREE_INBOX":
                target_dir_active, confidence, reason = self._match_file_to_existing_tree(
                    src_path=src_path,
                    candidate_folders=all_subdirs,
                    allow_content_read=time.monotonic() < content_deadline,
                )
            else:
                target_dir_active, confidence, reason = self._match_file_in_flat_dumpzone(
                    src_path=src_path,
                    root_active=active_path,
                )

            tier = ConfidenceTier.from_score(confidence)
            if target_dir_active is None or tier == ConfidenceTier.UNCLEAR:
                unclear_actions.append(
                    PlannedFileAction(
                        action_id=str(uuid4()),
                        action_type="LEAVE_UNCLEAR",
                        file_name=src_path.name,
                        source_host_path=src_host,
                        target_host_path=src_host,
                        source_container_path=str(src_path),
                        target_container_path=str(src_path),
                        size_bytes=size_bytes,
                        confidence=confidence,
                        tier=ConfidenceTier.UNCLEAR,
                        reason_de=reason,
                        badges=tuple(file_badges),
                        selected_by_default=False,
                    )
                )
                continue

            dst_active = target_dir_active / src_path.name
            if dst_active.exists() or str(dst_active) in planned_targets_in_batch:
                dst_active = CollisionPolicy.resolve_collision_path(dst_active)
                file_badges.append("⚠️ Kollision → umbenannt")
            planned_targets_in_batch.add(str(dst_active))

            dst_host = self._to_host_path(str(dst_active))
            dst_dir_host = self._to_host_path(str(dst_active.parent))

            grouped_actions[dst_dir_host].append(
                PlannedFileAction(
                    action_id=str(uuid4()),
                    action_type="MOVE",
                    file_name=src_path.name,
                    source_host_path=src_host,
                    target_host_path=dst_host,
                    source_container_path=str(src_path),
                    target_container_path=str(dst_active),
                    size_bytes=size_bytes,
                    confidence=confidence,
                    tier=tier,
                    reason_de=reason,
                    badges=tuple(dict.fromkeys(file_badges)),
                    selected_by_default=True,
                )
            )

        groups = tuple(
            TargetFolderGroup(
                group_id=f"grp_{idx}",
                target_host_dir=target_dir,
                actions=tuple(acts),
            )
            for idx, (target_dir, acts) in enumerate(sorted(grouped_actions.items(), key=lambda kv: kv[0].lower()), 1)
        )

        available_targets = tuple(sorted({self._to_host_path(f.path) for f in all_subdirs}))
        max_depth = _max_profile_depth(profile) - profile.depth

        concept_summary = self._build_drive_concept_summary(
            root_host_path=canonical_host,
            tree_mode=tree_mode,
            profile=profile,
            valid_top_subdirs=valid_top_subdirs,
            groups=groups,
            unclear_count=len(unclear_actions),
            pinned_count=len(pinned_set),
            sync_badges=root_sync_badges,
            logic_issues=logic_issues,
            max_depth=max_depth,
        )

        manifest = ChangeManifest(
            root_host_path=canonical_host,
            tree_mode=tree_mode,
            concept_summary=concept_summary,
            profile_summary={
                "subdirs_count": len(all_subdirs),
                "top_subdirs_count": len(valid_top_subdirs),
                "loose_root_files_count": len(loose_files),
                "total_files_count": profile.total_files_count,
                "total_bytes": profile.total_bytes,
                "max_depth": max_depth,
            },
            logic_issues=tuple(logic_issues),
            groups=groups,
            unclear_actions=tuple(unclear_actions),
            pinned_paths=tuple(sorted(pinned_set)),
            available_target_dirs=available_targets,
        )
        self._manifest_cache[manifest.manifest_id] = manifest

        return {
            "ok": True,
            "manifest": manifest.to_dict(),
            "markdown": manifest.to_markdown(),
            "trust_record": trust.to_dict(),
        }

    def _append_structure_fix_actions(
        self,
        *,
        logic_issues: Sequence[StructureLogicIssue],
        selected_keys: set[str],
        grouped_actions: dict[str, list[PlannedFileAction]],
        root_sync_badges: Sequence[str],
    ) -> None:
        for issue in logic_issues:
            if issue.issue_key not in selected_keys or not issue.suggested_fix:
                continue
            fix = issue.suggested_fix
            src_active = self._to_active_path(fix.source_host_path)
            if not src_active.exists():
                continue

            if fix.fix_type in {"merge_folders", "flatten_chain"} and fix.target_host_path:
                dst_dir_active = self._to_active_path(fix.target_host_path)
                dst_dir_host = self._to_host_path(str(dst_dir_active))
                for child in sorted(src_active.iterdir(), key=lambda p: p.name.lower()):
                    if child.is_file():
                        dst_file = dst_dir_active / child.name
                        if dst_file.exists():
                            dst_file = CollisionPolicy.resolve_collision_path(dst_file)
                        grouped_actions[dst_dir_host].append(
                            PlannedFileAction(
                                action_id=str(uuid4()),
                                action_type="FLATTEN_DIR" if fix.fix_type == "flatten_chain" else "MOVE",
                                file_name=child.name,
                                source_host_path=self._to_host_path(str(child)),
                                target_host_path=self._to_host_path(str(dst_file)),
                                source_container_path=str(child),
                                target_container_path=str(dst_file),
                                size_bytes=child.stat().st_size,
                                confidence=0.95,
                                tier=ConfidenceTier.HIGH,
                                reason_de=f"KISS-Strukturbereinigung: {issue.title_de}",
                                badges=tuple(["🧭 KISS-Struktur-Fix", *root_sync_badges]),
                                selected_by_default=True,
                                is_structure_fix=True,
                            )
                        )
            elif fix.fix_type == "remove_empty" and src_active.is_dir():
                if not any(src_active.iterdir()):
                    grouped_actions["🗑️ Papierkorb (send2trash)"].append(
                        PlannedFileAction(
                            action_id=str(uuid4()),
                            action_type="TRASH_EMPTY_DIR",
                            file_name=src_active.name,
                            source_host_path=self._to_host_path(str(src_active)),
                            target_host_path="trash://send2trash",
                            source_container_path=str(src_active),
                            target_container_path="trash://send2trash",
                            size_bytes=0,
                            confidence=0.95,
                            tier=ConfidenceTier.HIGH,
                            reason_de=f"Leeren Ordner entfernen: {issue.title_de}",
                            badges=("🧭 KISS-Struktur-Fix", "🗑️ Papierkorb"),
                            selected_by_default=True,
                            is_structure_fix=True,
                        )
                    )

    def _match_file_to_existing_tree(
        self,
        *,
        src_path: Path,
        candidate_folders: Sequence[FolderProfile],
        allow_content_read: bool = True,
    ) -> tuple[Path | None, float, str]:
        """Two-stage match: fast filename/metadata pass first, bounded content preview only if ambiguous."""
        stem_tokens = set(_normalize_tokens(src_path.stem)) - _STOP_TOKENS
        years_in_name = set(_RE_YEAR.findall(src_path.stem))
        file_ext = src_path.suffix.lower()

        def _score_against_candidates(
            file_tokens: set[str], file_years: set[str]
        ) -> tuple[FolderProfile | None, float, list[str]]:
            best_f: FolderProfile | None = None
            best_s = 0.0
            best_r: list[str] = []

            for folder in candidate_folders:
                rel_parts = Path(folder.path).parts[-2:]
                folder_tokens: set[str] = set()
                for part in rel_parts:
                    folder_tokens.update(set(_normalize_tokens(part)) - _STOP_TOKENS)

                folder_years = set(_RE_YEAR.findall(" ".join(rel_parts)))
                matched_tokens = sorted(file_tokens & folder_tokens)
                matched_non_year = [t for t in matched_tokens if not _RE_YEAR.match(t)]

                if not matched_non_year:
                    continue

                score = 0.62
                reasons: list[str] = []

                own_tokens = set(_normalize_tokens(folder.name)) - _STOP_TOKENS
                if file_tokens & own_tokens:
                    score += 0.16
                    reasons.append(f"passt zum Ordner '{folder.name}'")
                else:
                    reasons.append(f"passt zum Teilbaum '{'/'.join(rel_parts)}'")

                if len(matched_non_year) >= 2:
                    score += 0.08

                if folder_years:
                    if file_years & folder_years:
                        score += 0.12
                        reasons.append(f"Jahr {sorted(file_years & folder_years)[0]} stimmt überein")
                    elif file_years:
                        score -= 0.25

                if file_ext and folder.extension_counts.get(file_ext, 0) > 0:
                    score += 0.07
                    reasons.append(f"Dateityp {file_ext} dort bereits vorhanden")

                if not folder.subfolders:
                    score += 0.03

                score = min(0.98, max(0.0, score))
                if score > best_s:
                    best_s = score
                    best_f = folder
                    best_r = reasons

            return best_f, best_s, best_r

        # Stage 1: Instant filename + extension + year matching
        best_folder, best_score, best_reasons = _score_against_candidates(stem_tokens, years_in_name)
        used_excerpt = False

        # Stage 2: Only read light file content if Stage 1 was uncertain and within time budget
        if best_score < 0.78 and allow_content_read:
            excerpt = _read_light_text_excerpt(src_path)
            if excerpt:
                used_excerpt = True
                excerpt_tokens = set(_normalize_tokens(excerpt[:1500])) - _STOP_TOKENS
                file_tokens = stem_tokens | excerpt_tokens
                file_years = years_in_name or set(_RE_YEAR.findall(excerpt[:1500]))
                cand_f, cand_s, cand_r = _score_against_candidates(file_tokens, file_years)
                if cand_s > best_score:
                    best_folder, best_score, best_reasons = cand_f, cand_s, cand_r

        if best_folder is None or best_score < 0.60:
            return (
                None,
                round(best_score, 3),
                "Kein eindeutiger Zielordner im bestehenden Baum erkannt — bleibt sicher im Top-Ordner liegen.",
            )

        source_hint = "Dateiname & Inhalt" if used_excerpt else "Dateiname"
        reason_de = f"{source_hint}: " + ", ".join(best_reasons)
        return Path(best_folder.path), best_score, reason_de

    def _match_file_in_flat_dumpzone(
        self,
        *,
        src_path: Path,
        root_active: Path,
    ) -> tuple[Path | None, float, str]:
        """Fallback for completely flat dumpzones (0 existing subfolders) with max 5 KISS folders."""
        ext = src_path.suffix.lower()
        if not ext or ext not in _FLAT_CATEGORY_MAP:
            return (
                None,
                0.35,
                "Unbekannter oder mehrdeutiger Dateityp — bleibt als 'Unklar' unberührt.",
            )
        folder_name, desc, conf = _FLAT_CATEGORY_MAP[ext]
        return root_active / folder_name, conf, f"Flache Ablage (Dumpzone): {desc} → {folder_name}/"

    def _build_drive_concept_summary(
        self,
        *,
        root_host_path: str,
        tree_mode: str,
        profile: FolderProfile,
        valid_top_subdirs: Sequence[FolderProfile],
        groups: Sequence[TargetFolderGroup],
        unclear_count: int,
        pinned_count: int,
        sync_badges: Sequence[str],
        logic_issues: Sequence[StructureLogicIssue],
        max_depth: int,
    ) -> DriveConceptSummary:
        top_names = tuple(sorted(c.name for c in valid_top_subdirs))
        if tree_mode == "EXISTING_TREE_INBOX":
            headline = f"Gewachsener Baum (max. {max_depth} Ebenen) — Top-Ordner dient als Eingangskorb"
            preview_names = ", ".join(top_names[:6]) + (" …" if len(top_names) > 6 else "")
            detected = (
                f"Auf '{root_host_path}' wurden {len(valid_top_subdirs)} bestehende Hauptordner erkannt "
                f"({preview_names}). Vorhandene Unterordner bleiben unangetastet."
            )
            rules: list[str] = [
                "Bestehende Unterordner werden respektiert und nicht pauschal umgebaut.",
                "Lose Dateien direkt im Stammordner werden anhand von Dateiname & Inhalt in passende bestehende Zielordner einsortiert.",
            ]
        else:
            headline = "Flache Ablage (Dumpzone) ohne bestehende Unterordner"
            detected = (
                f"In '{root_host_path}' existieren aktuell keine Fach-Unterordner. "
                "Vorgeschlagen wird eine kompakte KISS-Gliederung (max. 5 Hauptordner)."
            )
            rules = [
                "Eindeutige Dokumente, Tabellen, Medien, Archive und Code werden in maximal 5 klare Hauptordner getrennt.",
            ]

        for grp in groups[:4]:
            rules.append(
                f"Ziel '{grp.target_host_dir}': {grp.total_files} Datei(en) eingeplant."
            )
        rules.append(
            f"Schutz: {pinned_count} gepinnte Datei(en) und {unclear_count} unklare Datei(en) (<60% Sicherheit) bleiben unberührt liegen."
        )

        sync_parts: list[str] = list(sync_badges) if sync_badges else ["Kein aktiver Cloud-/LAN-Sync auf diesem Stammordner"]
        kiss_part = (
            f"🧭 KISS-Logik-Check: {len(logic_issues)} Hinweis(e) offen"
            if logic_issues
            else "🧭 KISS-Logik-Check: Ordnerstruktur sauber & flach"
        )
        sync_health = " · ".join(sync_parts) + f" · {kiss_part}."

        return DriveConceptSummary(
            drive_host_path=root_host_path,
            headline_de=headline,
            detected_structure_de=detected,
            active_sorting_rules_de=tuple(rules),
            sync_and_health_summary_de=sync_health,
            max_depth_detected=max_depth,
            top_level_folders=top_names,
        )

    def execute_manifest(
        self,
        manifest_id: str,
        selected_action_ids: Sequence[str],
        *,
        custom_targets: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Step 3: Execute ONLY user-checked actions via AtomicExecutionRunner + automatic Post-Run Evaluation."""
        manifest = self._manifest_cache.get(manifest_id)
        if not manifest:
            return {"ok": False, "error": f"Sortierplan '{manifest_id}' abgelaufen oder nicht gefunden. Bitte neu evaluieren."}

        selected_set = set(selected_action_ids)
        custom_map = custom_targets or {}
        actions_by_id = {a.action_id: a for a in manifest.all_actions()}

        batch_uuid = uuid4()
        executed_records: list[tuple[PlannedFileAction, ExecutionRecord]] = []
        failed_items: list[dict[str, Any]] = []

        for seq, action_id in enumerate(selected_action_ids, 1):
            act = actions_by_id.get(action_id)
            if not act:
                continue

            if act.action_type == "TRASH_EMPTY_DIR":
                src = Path(act.source_container_path)
                try:
                    DiskCleaningPolicy.assert_cleanup_safe(str(src))
                    if src.exists() and src.is_dir() and not any(src.iterdir()):
                        if send2trash:
                            send2trash(str(src))
                        else:
                            trash_dir = src.parent / ".hermes_trash"
                            trash_dir.mkdir(exist_ok=True)
                            shutil.move(str(src), str(trash_dir / src.name))
                except (PolicyViolationError, OSError) as exc:
                    failed_items.append({"action_id": action_id, "source": act.source_host_path, "error": str(exc)})
                continue

            # Resolve target path (support manual override for previously UNCLEAR files)
            override_host_dir = custom_map.get(action_id)
            if act.action_type == "LEAVE_UNCLEAR" and not override_host_dir:
                continue

            if override_host_dir:
                dst_dir_active = self._to_active_path(override_host_dir)
                dst_active = dst_dir_active / act.file_name
                if dst_active.exists():
                    dst_active = CollisionPolicy.resolve_collision_path(dst_active)
                dst_host = self._to_host_path(str(dst_active))
            else:
                dst_active = Path(act.target_container_path)
                dst_host = act.target_host_path

            src_active = Path(act.source_container_path)

            if self._enforce_mounts:
                m_check = docker_mount_service.validate_destination_path(str(dst_active))
                if not m_check["valid"]:
                    failed_items.append(
                        {"action_id": action_id, "source": act.source_host_path, "error": m_check["message"]}
                    )
                    continue

            try:
                DiskCleaningPolicy.assert_cleanup_safe(str(src_active))
                DiskCleaningPolicy.assert_cleanup_safe(str(dst_active))
                same_dev = src_active.parent.exists() and (
                    dst_active.parent.exists() and os.stat(src_active.parent).st_dev == os.stat(dst_active.parent).st_dev
                )
                pre_sha256 = compute_full_sha256(src_active)
                intent = MoveIntent(
                    file_id=uuid4(),
                    source_path=str(src_active),
                    destination_path=str(dst_active),
                    source_sha256=pre_sha256,
                    operation_type=OperationType.LOCAL_MOVE if same_dev else OperationType.CROSS_FS_COPY_DELETE,
                    is_cross_device=not same_dev,
                )
                rec = AtomicExecutionRunner.execute_move(intent, batch_uuid)
                executed_records.append(
                    (
                        PlannedFileAction(
                            action_id=act.action_id,
                            action_type=act.action_type,
                            file_name=act.file_name,
                            source_host_path=act.source_host_path,
                            target_host_path=dst_host,
                            source_container_path=str(src_active),
                            target_container_path=str(dst_active),
                            size_bytes=act.size_bytes,
                            confidence=act.confidence,
                            tier=act.tier,
                            reason_de=act.reason_de,
                            badges=act.badges,
                            selected_by_default=True,
                        ),
                        rec,
                    )
                )
            except (PolicyViolationError, ExecutionError, OSError) as exc:
                logger.warning("Execution failed for %s: %s", act.source_host_path, exc)
                failed_items.append({"action_id": action_id, "source": act.source_host_path, "error": str(exc)})

        # Post-Run Re-Evaluation against real updated folder tree
        active_root = self._to_active_path(manifest.root_host_path)
        trust = self.get_trust_record(manifest.root_host_path)
        current_subdirs = (
            [p.name for p in active_root.iterdir() if p.is_dir() and not _is_system_folder(p.name)]
            if active_root.exists()
            else []
        )
        post_issues_count = 0
        if active_root.exists():
            post_profile = self._profiler.profile_directory(active_root, max_depth=6, include_hidden=False)
            post_issues = StructureLogicChecker.analyze(
                post_profile,
                ignored_keys=trust.ignored_logic_keys,
                max_recommended_depth=4,
                path_mapper=self._to_host_path,
            )
            post_issues_count = sum(1 for i in post_issues if i.severity == "warning")
        unclear_remaining = sum(1 for u in manifest.unclear_actions if u.action_id not in selected_set)
        evaluation = evaluate_post_run(
            trust,
            executed_count=len(executed_records),
            failed_count=len(failed_items),
            unclear_count=unclear_remaining,
            rollback_triggered=False,
            current_subfolder_names=current_subdirs,
            new_logic_issues_count=post_issues_count,
        )
        if evaluation.trust_record:
            self._save_trust_record(evaluation.trust_record)

        # Persist batch & records with real SHA-256 hashes
        now_iso = datetime.now(timezone.utc).isoformat()
        con = self._connect()
        try:
            con.execute(
                """
                INSERT INTO execution_batches (
                    batch_id, manifest_id, root_host_path, executed_count,
                    failed_count, rollback_state, evaluation_json, created_at
                ) VALUES (?, ?, ?, ?, ?, 'EXECUTED', ?, ?);
                """,
                (
                    str(batch_uuid),
                    manifest_id,
                    manifest.root_host_path,
                    len(executed_records),
                    len(failed_items),
                    json.dumps(evaluation.to_dict()),
                    now_iso,
                ),
            )
            for seq, (act_obj, rec) in enumerate(executed_records, 1):
                con.execute(
                    """
                    INSERT INTO execution_records (
                        id, batch_id, seq_order, action_type, source_host_path,
                        destination_host_path, source_container_path, destination_container_path,
                        source_sha256, rollback_state, executed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'EXECUTED', ?);
                    """,
                    (
                        str(rec.id),
                        str(batch_uuid),
                        seq,
                        act_obj.action_type,
                        act_obj.source_host_path,
                        act_obj.target_host_path,
                        rec.source_path,
                        rec.destination_path,
                        rec.source_sha256,
                        now_iso,
                    ),
                )
            con.commit()
        finally:
            con.close()

        self._manifest_cache.pop(manifest_id, None)

        return {
            "ok": len(failed_items) == 0,
            "batch_id": str(batch_uuid),
            "root_host_path": manifest.root_host_path,
            "executed_count": len(executed_records),
            "failed_count": len(failed_items),
            "failed_items": failed_items,
            "rollback_available": len(executed_records) > 0,
            "evaluation": evaluation.to_dict(),
        }

    def rollback_batch(self, batch_id: str) -> dict[str, Any]:
        """LIFO SHA-256 verified rollback via AtomicExecutionRunner + automatic downgrade to MANUAL_REVIEW."""
        con = self._connect()
        try:
            batch_row = con.execute(
                "SELECT * FROM execution_batches WHERE batch_id = ?;",
                (batch_id,),
            ).fetchone()
            if not batch_row:
                return {"ok": False, "error": f"Batch '{batch_id}' nicht gefunden."}

            rows = con.execute(
                """
                SELECT * FROM execution_records
                WHERE batch_id = ? AND rollback_state = 'EXECUTED'
                ORDER BY seq_order DESC;
                """,
                (batch_id,),
            ).fetchall()

            rolled_back = 0
            failed = 0
            for r in rows:
                exec_rec = ExecutionRecord(
                    id=UUID(r["id"]),
                    batch_id=UUID(r["batch_id"]),
                    file_id=uuid4(),
                    source_path=r["source_container_path"],
                    destination_path=r["destination_container_path"],
                    source_sha256=r["source_sha256"],
                    operation_type=OperationType.LOCAL_MOVE,
                    rollback_state=RollbackState.EXECUTED,
                )
                if AtomicExecutionRunner.rollback_move(exec_rec):
                    con.execute(
                        "UPDATE execution_records SET rollback_state = 'ROLLED_BACK' WHERE id = ?;",
                        (r["id"],),
                    )
                    rolled_back += 1
                else:
                    failed += 1

            new_state = "ROLLED_BACK" if failed == 0 and rolled_back > 0 else "PARTIAL_ROLLBACK"
            con.execute(
                "UPDATE execution_batches SET rollback_state = ? WHERE batch_id = ?;",
                (new_state, batch_id),
            )
            con.commit()
        finally:
            con.close()

        # Trigger mandatory post-rollback evaluation -> forces MANUAL_REVIEW
        root_host = batch_row["root_host_path"]
        trust = self.get_trust_record(root_host)
        active_root = self._to_active_path(root_host)
        current_subdirs = (
            [p.name for p in active_root.iterdir() if p.is_dir() and not _is_system_folder(p.name)]
            if active_root.exists()
            else []
        )
        evaluation = evaluate_post_run(
            trust,
            executed_count=0,
            failed_count=failed,
            unclear_count=0,
            rollback_triggered=True,
            current_subfolder_names=current_subdirs,
        )
        if evaluation.trust_record:
            self._save_trust_record(evaluation.trust_record)

        return {
            "ok": failed == 0,
            "batch_id": batch_id,
            "rolled_back_count": rolled_back,
            "failed_count": failed,
            "rollback_state": new_state,
            "evaluation": evaluation.to_dict(),
        }

    def list_batches(self, root_host_path: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        con = self._connect()
        try:
            if root_host_path:
                rows = con.execute(
                    "SELECT * FROM execution_batches WHERE root_host_path = ? ORDER BY created_at DESC LIMIT ?;",
                    (self._to_host_path(root_host_path), limit),
                ).fetchall()
            else:
                rows = con.execute(
                    "SELECT * FROM execution_batches ORDER BY created_at DESC LIMIT ?;",
                    (limit,),
                ).fetchall()

            result: list[dict[str, Any]] = []
            for b in rows:
                recs = con.execute(
                    """
                    SELECT source_host_path, destination_host_path, source_sha256, rollback_state, action_type
                    FROM execution_records
                    WHERE batch_id = ?
                    ORDER BY seq_order ASC;
                    """,
                    (b["batch_id"],),
                ).fetchall()
                result.append(
                    {
                        "batch_id": b["batch_id"],
                        "manifest_id": b["manifest_id"],
                        "root_host_path": b["root_host_path"],
                        "executed_count": b["executed_count"],
                        "failed_count": b["failed_count"],
                        "rollback_state": b["rollback_state"],
                        "can_rollback": b["rollback_state"] == "EXECUTED" and b["executed_count"] > 0,
                        "evaluation": json.loads(b["evaluation_json"] or "{}"),
                        "created_at": b["created_at"],
                        "files": [dict(r) for r in recs],
                    }
                )
            return result
        finally:
            con.close()
