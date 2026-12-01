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
from dataclasses import replace
from typing import Any, Sequence
from uuid import UUID, uuid4

from hermes_auto_organizer.application.use_cases.background_file_analyzer import BackgroundFileAnalyzer
from hermes_auto_organizer.application.use_cases.learning_service import LearningService
from hermes_auto_organizer.application.use_cases.structure_intent_service import StructureIntentService
from hermes_auto_organizer.application.use_cases.sync_mirror_service import SyncMirrorService
from hermes_auto_organizer.application.use_cases.system_concept_service import SystemConceptService
from hermes_auto_organizer.domain.change_manifest import (
    ChangeManifest,
    ConfidenceTier,
    DriveConceptSummary,
    PlannedFileAction,
    TargetFolderGroup,
)
from hermes_auto_organizer.domain.file_dossier import (
    DocumentKind,
    FileDossier,
    GtdState,
    LifeSphere,
    parse_enum_safe,
)
from hermes_auto_organizer.domain.folder_intent import (
    FilingConstitution,
    FolderIntent,
)
from hermes_auto_organizer.domain.learning_models import (
    LearnedRule,
    apply_learned_label_overrides,
    evaluate_learned_routing_rules,
    is_target_blocked_by_prefix,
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
from hermes_auto_organizer.domain.system_map import (
    DiscoveredDrive,
    FolderSignature,
    GranularityStage,
    StorageRole,
    SystemOrganizationMap,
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
        system_concept_service: SystemConceptService | None = None,
        multimodal_inspector: Any | None = None,
        structure_intent_service: StructureIntentService | None = None,
        background_analyzer: BackgroundFileAnalyzer | None = None,
        learning_service: LearningService | None = None,
        profiler: RecursiveSubtreeProfiler | None = None,
        enforce_container_mounts: bool | None = None,
    ) -> None:
        self._db_path = Path(db_path) if db_path else _default_organizer_db()
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._sync_mirror = sync_mirror_service or SyncMirrorService()
        self._system_concept = system_concept_service
        self._multimodal_inspector = multimodal_inspector
        self._structure_intent = structure_intent_service
        self._background_analyzer = background_analyzer
        self._learning = learning_service
        self._profiler = profiler or RecursiveSubtreeProfiler()
        self._enforce_mounts = (
            enforce_container_mounts
            if enforce_container_mounts is not None
            else docker_mount_service.is_in_container()
        )
        self._manifest_cache: dict[str, ChangeManifest] = {}
        self._manifest_granularity: dict[str, str] = {}
        self._init_schema()

    @property
    def system_concept_service(self) -> SystemConceptService | None:
        return self._system_concept

    @property
    def multimodal_inspector(self) -> Any | None:
        return self._multimodal_inspector

    @property
    def structure_intent_service(self) -> StructureIntentService:
        return self._ensure_structure_intent()

    @property
    def background_analyzer(self) -> BackgroundFileAnalyzer | None:
        return self._background_analyzer

    @property
    def learning_service(self) -> LearningService:
        return self._ensure_learning()

    def _ensure_system_concept(self) -> SystemConceptService:
        if self._system_concept is None:
            self._system_concept = SystemConceptService(
                db_path=self._db_path,
                sync_mirror_service=self._sync_mirror,
            )
        return self._system_concept

    def _ensure_structure_intent(self) -> StructureIntentService:
        if self._structure_intent is None:
            self._structure_intent = StructureIntentService(db_path=self._db_path)
        return self._structure_intent

    def _ensure_learning(self) -> LearningService:
        if self._learning is None:
            self._learning = LearningService(db_path=self._db_path)
        return self._learning

    def _ensure_background_analyzer(self) -> BackgroundFileAnalyzer:
        if self._background_analyzer is None:
            sc = self._ensure_system_concept()
            ls = self._ensure_learning()
            self._background_analyzer = BackgroundFileAnalyzer(
                db_path=self._db_path,
                multimodal_inspector=self._multimodal_inspector,
                system_map_provider=lambda: sc.build_global_map(),
                few_shot_provider=lambda: ls.format_few_shot_summary(limit=8),
            )
        return self._background_analyzer

    # ── KISS v3: Gate 1 (Structure & User-Intent), Background Analyzer & Learning ──

    def get_intent_audit(self) -> dict[str, Any]:
        """Return Gate-1 folder intents and open clarification questions before sorting."""
        sc = self._ensure_system_concept()
        models_info = (
            self._multimodal_inspector.describe_active_models()
            if self._multimodal_inspector is not None
            else {}
        )
        smap = sc.build_global_map(active_hermes_models=models_info)
        audit = self._ensure_structure_intent().build_intent_audit(smap)
        audit.pop("intents_objects", None)
        return {"ok": True, "intent_audit": audit, "system_map": smap.to_dict()}

    def answer_intent_question(
        self,
        question_id: str,
        chosen_option_id: str,
        user_note_de: str = "",
    ) -> dict[str, Any]:
        sc = self._ensure_system_concept()
        smap = sc.build_global_map()
        return self._ensure_structure_intent().answer_question(
            system_map=smap,
            question_id=question_id,
            chosen_option_id=chosen_option_id,
            user_note_de=user_note_de,
        )

    def update_folder_intent(
        self,
        *,
        host_path: str,
        sphere: str,
        purpose_de: str,
        allowed_doc_kinds: Sequence[str] = (),
        forbidden_doc_kinds: Sequence[str] = (),
        is_deprecated_target: bool = False,
    ) -> dict[str, Any]:
        updated = self._ensure_structure_intent().update_folder_intent_manual(
            host_path=host_path,
            sphere=sphere,
            purpose_de=purpose_de,
            allowed_doc_kinds=allowed_doc_kinds,
            forbidden_doc_kinds=forbidden_doc_kinds,
            is_deprecated_target=is_deprecated_target,
        )
        return {"ok": True, "folder_intent": updated.to_dict()}

    def set_intent_gate_unlocked(self, unlocked: bool = True) -> dict[str, Any]:
        res = self._ensure_structure_intent().set_gate_unlocked(unlocked=unlocked)
        audit_res = self.get_intent_audit()
        return {**res, "intent_audit": audit_res["intent_audit"]}

    def get_analyzer_status(self, folder_host_path: str | None = None) -> dict[str, Any]:
        bg = self._ensure_background_analyzer()
        return {"ok": True, "analyzer": bg.get_status(folder_host_path=folder_host_path)}

    def control_analyzer(
        self,
        action: str,
        *,
        host_path: str | None = None,
        write_xattr: bool | None = None,
        max_sync_files: int = 16,
    ) -> dict[str, Any]:
        bg = self._ensure_background_analyzer()
        if write_xattr is not None:
            bg.set_write_xattr(write_xattr)
        if action == "start":
            status = bg.start()
        elif action == "pause":
            status = bg.pause()
        elif action == "stop":
            status = bg.stop()
        elif action == "prioritize" and host_path:
            status = bg.prioritize_folder(host_path)
        elif action == "analyze_now" and host_path:
            act_dir = self._to_active_path(host_path)
            files = (
                sorted(
                    [p for p in act_dir.iterdir() if not p.is_symlink() and p.is_file() and not p.name.startswith(".")],
                    key=lambda p: p.name.lower(),
                )[: max(1, min(max_sync_files, 32))]
                if act_dir.exists() and act_dir.is_dir()
                else []
            )
            smap = self._ensure_system_concept().build_global_map()
            fs_txt = self._ensure_learning().format_few_shot_summary(limit=8)
            bg.analyze_files_sync(files, system_map=smap, few_shot_text=fs_txt, include_media=True)
            status = bg.get_status(folder_host_path=host_path)
        else:
            status = bg.get_status(folder_host_path=host_path)
        return {"ok": True, "analyzer": status}

    def submit_feedback(
        self,
        *,
        manifest_id: str | None = None,
        action_id: str | None = None,
        source_host_path: str | None = None,
        wrong_target_host_path: str = "",
        correct_target_host_path: str = "",
        user_reason_de: str = "",
        learn_positive_rule: bool = True,
        learn_negative_block: bool = True,
        corrected_gtd_state: str = "",
        corrected_sphere: str = "",
        corrected_doc_kind: str = "",
        block_scope_host_path: str = "",
    ) -> dict[str, Any]:
        """
        Handle '👎 Falsch / Korrigieren': update cached FileDossier labels if corrected,
        persist learned positive/negative rules + Few-Shot event, and refresh the manifest!
        """
        manifest = self._manifest_cache.get(manifest_id) if manifest_id else None
        act_obj: PlannedFileAction | None = None
        if manifest and action_id:
            act_obj = next((a for a in manifest.all_actions() if a.action_id == action_id), None)

        src_hp = source_host_path or (act_obj.source_host_path if act_obj else "")
        if not src_hp:
            return {"ok": False, "error": "Keine Quelldatei für das Feedback angegeben."}

        src_active = self._to_active_path(src_hp)
        file_name = act_obj.file_name if act_obj else Path(src_hp).name
        if act_obj and not wrong_target_host_path and act_obj.action_type != "LEAVE_UNCLEAR":
            wrong_target_host_path = str(Path(act_obj.target_host_path).parent)

        bg = self._ensure_background_analyzer()
        dossier = bg.get_cached_dossier_for_path(src_active, src_hp) if src_active.exists() else None
        if dossier is None and act_obj and act_obj.dossier:
            dossier = FileDossier.from_dict(act_obj.dossier)
        if dossier is None:
            sha = compute_full_sha256(src_active) if src_active.exists() and src_active.is_file() else "0" * 64
            dossier = FileDossier(
                content_sha256=sha,
                file_size=src_active.stat().st_size if src_active.exists() and src_active.is_file() else 0,
                extension=Path(file_name).suffix.lower(),
                understood=True,
                analysis_source="user_feedback",
                summary_de=user_reason_de.strip() or file_name,
            )

        # Immediately update the file's cached FileDossier if user corrected any label or target
        if any([corrected_gtd_state, corrected_sphere, corrected_doc_kind]):
            dossier = replace(
                dossier,
                understood=True,
                gtd_state=parse_enum_safe(GtdState, corrected_gtd_state, dossier.gtd_state) if corrected_gtd_state else dossier.gtd_state,
                sphere=parse_enum_safe(LifeSphere, corrected_sphere, dossier.sphere) if corrected_sphere else dossier.sphere,
                doc_kind=parse_enum_safe(DocumentKind, corrected_doc_kind, dossier.doc_kind) if corrected_doc_kind else dossier.doc_kind,
            )
            bg.save_dossier(dossier, active_path=src_active if src_active.exists() else None, host_path=src_hp)

        learn_res = self._ensure_learning().record_correction(
            file_name=file_name,
            dossier=dossier,
            wrong_target_host_path=wrong_target_host_path,
            correct_target_host_path=correct_target_host_path,
            user_reason_de=user_reason_de,
            learn_positive_rule=learn_positive_rule,
            learn_negative_block=learn_negative_block,
            corrected_gtd_state=corrected_gtd_state,
            corrected_sphere=corrected_sphere,
            corrected_doc_kind=corrected_doc_kind,
            block_scope_host_path=block_scope_host_path,
        )

        refreshed: dict[str, Any] = {}
        if manifest is not None:
            gran = self._manifest_granularity.get(manifest.manifest_id, GranularityStage.STAGE_2_FINE_SUBTREE.value)
            refreshed = self.evaluate_folder(manifest.root_host_path, granularity=gran)

        return {
            **learn_res,
            "manifest": refreshed.get("manifest"),
            "markdown": refreshed.get("markdown"),
            "learning_overview": self._ensure_learning().get_learning_overview(),
        }

    def get_learning_overview(self) -> dict[str, Any]:
        return self._ensure_learning().get_learning_overview()

    def delete_learned_rule(self, rule_id: str) -> dict[str, Any]:
        res = self._ensure_learning().delete_rule(rule_id)
        return {**res, "learning_overview": self._ensure_learning().get_learning_overview()}

    def delete_feedback_event(self, feedback_id: str) -> dict[str, Any]:
        res = self._ensure_learning().delete_feedback(feedback_id)
        return {**res, "learning_overview": self._ensure_learning().get_learning_overview()}

    def get_system_concept(self) -> dict[str, Any]:
        """Return the dynamically discovered holistic multi-drive map + active Hermes models."""
        svc = self._ensure_system_concept()
        models_info = (
            self._multimodal_inspector.describe_active_models()
            if self._multimodal_inspector is not None
            else {}
        )
        smap = svc.build_global_map(active_hermes_models=models_info)
        return {"ok": True, "system_map": smap.to_dict()}

    def set_drive_role(self, host_path: str, role: str) -> dict[str, Any]:
        """Override a discovered drive's role (dumpzone | target_drive | protected) and return updated map."""
        svc = self._ensure_system_concept()
        res = svc.set_drive_role(host_path, role)
        updated = self.get_system_concept()
        return {**res, "system_map": updated["system_map"]}

    def ignore_global_logic_issue(self, issue_key: str) -> dict[str, Any]:
        """Mark a cross-drive global KISS logic issue as intentional and return updated map."""
        svc = self._ensure_system_concept()
        res = svc.ignore_global_issue(issue_key)
        updated = self.get_system_concept()
        return {**res, "system_map": updated["system_map"]}

    def inspect_manifest_media(
        self,
        manifest_id: str,
        *,
        action_ids: Sequence[str] | None = None,
        max_files: int = 10,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        """
        Inspect unclear media/document files from an evaluated manifest using the active
        Hermes profile models (Vision, Audio/STT, Triage), cache results by SHA-256,
        and re-evaluate the folder so newly recognized files move into concrete target groups.
        """
        if self._multimodal_inspector is None:
            return {
                "ok": False,
                "error": "Multimodal-Inspektor ist in dieser Session nicht konfiguriert.",
            }
        manifest = self._manifest_cache.get(manifest_id)
        if manifest is None:
            return {
                "ok": False,
                "error": f"Sortierplan '{manifest_id}' abgelaufen oder nicht gefunden. Bitte neu evaluieren.",
            }

        svc = self._ensure_system_concept()
        models_info = self._multimodal_inspector.describe_active_models()
        system_map = svc.build_global_map(active_hermes_models=models_info)

        requested = set(action_ids) if action_ids else None
        candidates = []
        for act in manifest.unclear_actions:
            if requested is not None and act.action_id not in requested:
                continue
            src = Path(act.source_container_path)
            if src.exists() and src.is_file():
                candidates.append(act)

        # Also allow explicitly inspecting specific non-unclear files if requested by action_id
        if requested is not None and len(candidates) < len(requested):
            seen_ids = {c.action_id for c in candidates}
            for act in manifest.all_actions():
                if act.action_id in requested and act.action_id not in seen_ids:
                    src = Path(act.source_container_path)
                    if src.exists() and src.is_file():
                        candidates.append(act)

        capped = candidates[: max(1, min(int(max_files), 25))]
        inspected = 0
        cached_hits = 0
        errors: list[dict[str, str]] = []
        details: list[dict[str, Any]] = []

        for act in capped:
            res = self._multimodal_inspector.inspect_file(
                Path(act.source_container_path),
                system_map,
                force_refresh=force_refresh,
            )
            if res.get("ok"):
                inspected += 1
                if res.get("cached"):
                    cached_hits += 1
                details.append(
                    {
                        "action_id": act.action_id,
                        "file_name": act.file_name,
                        "source_host_path": act.source_host_path,
                        "media_kind": res.get("media_kind", ""),
                        "model_used": res.get("model_used", ""),
                        "summary_de": res.get("summary_de", ""),
                        "keywords": res.get("keywords", []),
                        "suggested_target_host_path": res.get("suggested_target_host_path", ""),
                        "confidence": res.get("confidence", 0.0),
                        "cached": bool(res.get("cached", False)),
                    }
                )
            else:
                errors.append(
                    {
                        "action_id": act.action_id,
                        "file_name": act.file_name,
                        "error": str(res.get("error", "Unbekannter Fehler")),
                    }
                )

        # Re-evaluate folder with the same granularity so newly cached AI classifications appear immediately
        granularity = self._manifest_granularity.get(manifest_id, GranularityStage.STAGE_2_FINE_SUBTREE.value)
        refreshed = self.evaluate_folder(manifest.root_host_path, granularity=granularity)

        return {
            "ok": True,
            "inspected_count": inspected,
            "cached_count": cached_hits,
            "error_count": len(errors),
            "errors": errors,
            "inspections": details,
            "manifest": refreshed.get("manifest"),
            "markdown": refreshed.get("markdown"),
            "trust_record": refreshed.get("trust_record"),
            "system_map": refreshed.get("system_map"),
        }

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

    def _route_file_via_dossier_and_constitution(
        self,
        *,
        src_path: Path,
        dossier: FileDossier,
        intents_by_host: dict[str, FolderIntent],
        local_folders: Sequence[FolderProfile],
        source_drive_host: str,
        drive_labels: dict[str, str],
        is_dumpzone: bool,
        granularity: GranularityStage,
        learned_rules: Sequence[LearnedRule],
        system_map: SystemOrganizationMap | None,
    ) -> tuple[FileDossier, str | None, Path | None, float, str, bool, str, list[str]]:
        """
        Ansatz A — Guarded Understand-First Routing Pipeline:
        1. Apply learned label overrides
        2. Evaluate learned negative blocks + positive routing rules
        3. Validate AI-suggested target against FilingConstitution & blocks
        4. Score FileDossier against compatible FolderIntents (zero date-only or blind matches!)
        """
        extra_badges: list[str] = []
        eff_dossier, lbl_rule_ids = apply_learned_label_overrides(dossier, src_path.name, learned_rules)
        win_pos, blocked_prefixes, route_rule_ids = evaluate_learned_routing_rules(
            eff_dossier, src_path.name, learned_rules
        )
        all_hit_ids = lbl_rule_ids + route_rule_ids
        if all_hit_ids and self._learning is not None:
            self._learning.increment_rule_hits(all_hit_ids)

        if not eff_dossier.understood:
            return eff_dossier, None, None, 0.0, eff_dossier.summary_de, False, "", extra_badges

        src_drive_norm = source_drive_host.rstrip("/")

        def _snap_coarse(cand_hp: str) -> str:
            if granularity == GranularityStage.STAGE_1_COARSE_TOP and system_map is not None:
                drv = system_map.find_drive_for_path(cand_hp)
                if drv is not None:
                    rel = cand_hp.rstrip("/")[len(drv.host_path.rstrip("/")) :].lstrip("/")
                    seg = rel.split("/", 1)[0] if rel else ""
                    if seg:
                        return f"{drv.host_path.rstrip('/')}/{seg}"
            return cand_hp

        # Layer 1: Deterministic Learned Positive Rule
        if win_pos is not None and win_pos.target_host_path:
            pos_hp = _snap_coarse(win_pos.target_host_path)
            pos_act = self._to_active_path(pos_hp)
            if pos_act.exists() and pos_act.is_dir():
                canon_pos = self._to_host_path(str(pos_act))
                is_cross = is_dumpzone or not canon_pos.startswith(src_drive_norm + "/")
                tgt_drv = system_map.find_drive_for_path(canon_pos) if system_map else None
                drv_lbl = tgt_drv.label if tgt_drv else Path(canon_pos).name
                extra_badges.append("🧠 Gelernte Regel")
                return (
                    eff_dossier,
                    canon_pos,
                    pos_act,
                    0.96,
                    f"🧠 Gelernte Regel: {win_pos.reason_de or canon_pos}",
                    is_cross,
                    drv_lbl,
                    extra_badges,
                )

        # Layer 2: LLM-suggested target (ONLY if not blocked AND passes FilingConstitution!)
        if eff_dossier.suggested_target_host_path:
            sug_hp = _snap_coarse(eff_dossier.suggested_target_host_path)
            if not is_target_blocked_by_prefix(sug_hp, blocked_prefixes):
                if not (is_dumpzone and sug_hp.rstrip("/").startswith(src_drive_norm + "/")):
                    sug_intent = intents_by_host.get(sug_hp)
                    if sug_intent and sug_intent.redirect_to_host_path:
                        sug_hp = _snap_coarse(sug_intent.redirect_to_host_path)
                        sug_intent = intents_by_host.get(sug_hp)
                    compat_ok = True
                    if sug_intent is not None:
                        compat_ok, _ = FilingConstitution.check_compatibility(eff_dossier, sug_intent)
                    if compat_ok:
                        sug_act = self._to_active_path(sug_hp)
                        if sug_act.exists() and sug_act.is_dir():
                            canon_sug = self._to_host_path(str(sug_act))
                            is_cross = is_dumpzone or not canon_sug.startswith(src_drive_norm + "/")
                            tgt_drv = system_map.find_drive_for_path(canon_sug) if system_map else None
                            drv_lbl = tgt_drv.label if tgt_drv else Path(canon_sug).name
                            mdl = eff_dossier.model_used or eff_dossier.analysis_source
                            extra_badges.append(f"🤖 KI-geprüft ({mdl})")
                            return (
                                eff_dossier,
                                canon_sug,
                                sug_act,
                                max(0.75, eff_dossier.confidence),
                                f"Inhalt verstanden ({mdl}): {eff_dossier.summary_de}",
                                is_cross,
                                drv_lbl,
                                extra_badges,
                            )

        # Layer 3: Score FileDossier against all eligible FolderIntents under FilingConstitution
        candidate_intents: list[tuple[FolderIntent, str]] = []
        seen_paths: set[str] = set()

        for hp, fi in intents_by_host.items():
            if fi.level == 0:
                continue
            if granularity == GranularityStage.STAGE_1_COARSE_TOP and fi.level != 1:
                continue
            eff_hp = fi.redirect_to_host_path if (fi.is_deprecated_target and fi.redirect_to_host_path) else hp
            eff_fi = intents_by_host.get(eff_hp, fi)
            if eff_fi.is_deprecated_target or eff_hp in seen_paths:
                continue
            if is_dumpzone and eff_hp.rstrip("/").startswith(src_drive_norm + "/"):
                continue
            if is_target_blocked_by_prefix(eff_hp, blocked_prefixes):
                continue
            seen_paths.add(eff_hp)
            parent_name = Path(eff_hp).parent.name
            candidate_intents.append((eff_fi, parent_name))

        if not is_dumpzone:
            for lf in local_folders:
                lhp = self._to_host_path(lf.path)
                if lhp in seen_paths or is_target_blocked_by_prefix(lhp, blocked_prefixes):
                    continue
                seen_paths.add(lhp)
                local_fi = FolderIntent(
                    host_path=lhp,
                    drive_host_path=src_drive_norm,
                    name=lf.name,
                    level=max(1, lf.depth),
                    purpose_de=f"Lokaler Unterordner '{lf.name}'",
                    sphere=eff_dossier.sphere,
                )
                candidate_intents.append((local_fi, Path(lf.path).parent.name))

        best_fi: FolderIntent | None = None
        best_score = 0.0
        best_reason = ""
        for fi, parent_nm in candidate_intents:
            sc, rsn = FilingConstitution.score_dossier_against_intent(
                eff_dossier,
                fi,
                file_name=src_path.name,
                parent_folder_name=parent_nm,
            )
            if sc > 0 and not is_dumpzone and fi.drive_host_path.rstrip("/") == src_drive_norm:
                sc = min(0.98, round(sc + 0.05, 3))
            if sc > best_score:
                best_score = sc
                best_fi = fi
                best_reason = rsn

        if best_fi is None or best_score < 0.62:
            msg = f"Inhalt verstanden ({eff_dossier.summary_de}), aber kein passender regelkonformer Zielordner (≥62%) gefunden."
            return eff_dossier, None, None, best_score, msg, False, "", extra_badges

        act_target = self._to_active_path(best_fi.host_path)
        if not act_target.exists() or not act_target.is_dir():
            return eff_dossier, None, None, 0.0, "Zielordner existiert physisch nicht.", False, "", extra_badges

        is_cross = is_dumpzone or (best_fi.drive_host_path.rstrip("/") != src_drive_norm)
        drv_lbl = drive_labels.get(best_fi.drive_host_path, Path(best_fi.drive_host_path).name)
        if eff_dossier.model_used:
            extra_badges.append(f"🤖 KI-Dossier ({eff_dossier.model_used})")
        reason_out = f"Inhalts-Dossier: {eff_dossier.summary_de} → {best_reason}"
        return eff_dossier, best_fi.host_path, act_target, best_score, reason_out, is_cross, drv_lbl, extra_badges

    def evaluate_folder(
        self,
        host_path: str,
        *,
        granularity: str = GranularityStage.STAGE_2_FINE_SUBTREE.value,
        apply_logic_fixes: Sequence[str] | None = None,
        require_intent_gate: bool = False,
        gtd_filter: str | None = None,
    ) -> dict[str, Any]:
        """Step 1+2: Enforce Gate 1 if requested, understand file dossiers, and build guarded ChangeManifest."""
        if not host_path or not host_path.strip():
            return {"ok": False, "error": "Bitte einen gültigen Host-Ordnerpfad angeben."}

        stage = (
            GranularityStage.STAGE_1_COARSE_TOP
            if granularity == GranularityStage.STAGE_1_COARSE_TOP.value
            else GranularityStage.STAGE_2_FINE_SUBTREE
        )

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

        # Load Global Multi-Drive Organization Map when configured (always in context!)
        system_map: SystemOrganizationMap | None = None
        source_drive: DiscoveredDrive | None = None
        intent_audit_public: dict[str, Any] | None = None
        intents_by_host: dict[str, FolderIntent] = {}

        if self._system_concept is not None:
            models_info = (
                self._multimodal_inspector.describe_active_models()
                if self._multimodal_inspector is not None
                else {}
            )
            system_map = self._system_concept.build_global_map(active_hermes_models=models_info)
            source_drive = system_map.find_drive_for_path(canonical_host)

            audit_full = self._ensure_structure_intent().build_intent_audit(system_map)
            intents_by_host = audit_full.pop("intents_objects", {})
            intent_audit_public = audit_full

            # HARD GATE 1: Block sorting until ambiguous folder intents are clarified (while starting BG analysis!)
            if require_intent_gate and not audit_full["is_ready_for_sorting"]:
                if self._background_analyzer is not None:
                    self._background_analyzer.prioritize_folder(canonical_host)
                return {
                    "ok": True,
                    "gate_blocked": True,
                    "root_host_path": canonical_host,
                    "intent_audit": intent_audit_public,
                    "analyzer_status": (
                        self._background_analyzer.get_status(folder_host_path=canonical_host)
                        if self._background_analyzer is not None
                        else None
                    ),
                    "system_map": system_map.to_dict(),
                    "manifest": None,
                }

        is_dumpzone = bool(source_drive and source_drive.role == StorageRole.DUMPZONE)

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

        # Build global target signature pool across ALL TARGET_DRIVEs
        global_sigs: list[FolderSignature] = []
        drive_labels_by_host: dict[str, str] = {}
        if system_map is not None:
            max_lvl = 1 if stage == GranularityStage.STAGE_1_COARSE_TOP else 2
            global_sigs = system_map.all_target_signatures(max_level=max_lvl)
            drive_labels_by_host = {d.host_path: d.label for d in system_map.drives}

        if is_dumpzone and global_sigs:
            tree_mode = "DUMPZONE_CROSS_DRIVE"
        elif valid_top_subdirs:
            tree_mode = "EXISTING_TREE_INBOX"
        elif global_sigs:
            tree_mode = "DUMPZONE_CROSS_DRIVE"
        else:
            tree_mode = "FLAT_DUMPZONE"

        pinned_set = set(trust.pinned_host_paths)
        grouped_actions: dict[str, list[PlannedFileAction]] = defaultdict(list)
        unclear_actions: list[PlannedFileAction] = []
        root_sync_badges = self._sync_mirror.get_sync_badges_for_path(canonical_host)

        # 1. Optional user-selected KISS structure fixes (explicit opt-in only)
        fix_keys = set(apply_logic_fixes or ())
        if fix_keys:
            all_fix_candidates = list(logic_issues) + (list(system_map.cross_drive_issues) if system_map else [])
            self._append_structure_fix_actions(
                logic_issues=all_fix_candidates,
                selected_keys=fix_keys,
                grouped_actions=grouped_actions,
                root_sync_badges=root_sync_badges,
            )

        # 2. Classify loose files sitting directly in the top folder
        loose_files = sorted(
            [
                p
                for p in active_path.iterdir()
                if not p.is_symlink() and p.is_file() and not p.name.startswith(".") and not _RE_PROTECTED_TOP_FILES.match(p.name)
            ],
            key=lambda p: p.name.lower(),
        )

        planned_targets_in_batch: set[str] = set()
        content_deadline = time.monotonic() + 1.5

        # Precompute candidate folder tokens/paths ONCE per evaluation (avoid O(N*M) mount & regex overhead!)
        precomputed_global_candidates: list[Any] | None = None
        if global_sigs:
            local_pool_once = [] if is_dumpzone else all_subdirs
            if stage == GranularityStage.STAGE_1_COARSE_TOP and local_pool_once:
                local_pool_once = [f for f in local_pool_once if (f.depth - profile.depth) == 1]
            precomputed_global_candidates = self._build_global_candidates(
                local_folders=local_pool_once,
                global_sigs=global_sigs,
                source_drive_host=source_drive.host_path if source_drive else canonical_host,
                is_dumpzone=is_dumpzone,
                granularity=stage,
            )

        # KISS v3: Pre-warm fast non-media FileDossiers & load active learned rules when analyzer is configured
        use_dossier_mode = self._background_analyzer is not None
        learned_rules: list[LearnedRule] = (
            self._ensure_learning().list_rules(active_only=True) if (use_dossier_mode or self._learning is not None) else []
        )
        if use_dossier_mode and self._background_analyzer is not None:
            uncached_files = [
                p
                for p in loose_files
                if self._to_host_path(str(p)) not in pinned_set
                and self._background_analyzer.get_cached_dossier_for_path(p, self._to_host_path(str(p))) is None
            ]
            if uncached_files:
                fs_txt = self._ensure_learning().format_few_shot_summary(limit=8)
                self._background_analyzer.analyze_files_sync(
                    uncached_files[:16],
                    system_map=system_map,
                    few_shot_text=fs_txt,
                    include_media=False,
                )
                # If heavy media or >16 files remain unanalyzed, enqueue folder in throttled BG worker!
                still_pending = any(
                    self._background_analyzer.get_cached_dossier_for_path(p, self._to_host_path(str(p))) is None
                    for p in uncached_files
                )
                if still_pending:
                    self._background_analyzer.prioritize_folder(canonical_host)

        for src_path in loose_files:
            src_host = self._to_host_path(str(src_path))
            if src_host in pinned_set:
                continue

            size_bytes = src_path.stat().st_size
            file_badges = list(root_sync_badges)
            dossier_dict_out: dict[str, Any] | None = None

            target_dir_host: str | None = None
            target_dir_active: Path | None = None
            confidence = 0.0
            reason = ""
            is_cross_drive = False
            cross_drive_label = ""

            if use_dossier_mode and self._background_analyzer is not None:
                raw_dossier = self._background_analyzer.get_cached_dossier_for_path(src_path, src_host)
                if raw_dossier is None:
                    # Also bridge cached MultimodalMediaInspector entries if already inspected
                    cached_mm_bridge = (
                        self._multimodal_inspector.get_cached_for_file(src_path)
                        if self._multimodal_inspector is not None
                        else None
                    )
                    if cached_mm_bridge and cached_mm_bridge.get("summary_de"):
                        raw_dossier = FileDossier(
                            content_sha256=str(cached_mm_bridge.get("content_sha256") or ""),
                            file_size=size_bytes,
                            extension=src_path.suffix.lower(),
                            understood=True,
                            analysis_source="multimodal_cache",
                            summary_de=str(cached_mm_bridge.get("summary_de", "")),
                            gtd_state=GtdState.REFERENCE,
                            sphere=LifeSphere.MEDIA if cached_mm_bridge.get("media_kind") in {"image", "video", "audio"} else LifeSphere.UNKNOWN,
                            doc_kind=(
                                DocumentKind.PHOTO_GRAPHIC
                                if cached_mm_bridge.get("media_kind") == "image"
                                else (
                                    DocumentKind.VIDEO_MEDIA
                                    if cached_mm_bridge.get("media_kind") == "video"
                                    else DocumentKind.DOCUMENT_NOTES
                                )
                            ),
                            keywords=tuple(str(k) for k in (cached_mm_bridge.get("keywords") or ())),
                            suggested_target_host_path=str(cached_mm_bridge.get("suggested_target_host_path") or ""),
                            confidence=float(cached_mm_bridge.get("confidence") or 0.85),
                            model_used=str(cached_mm_bridge.get("model_used") or ""),
                        )
                    else:
                        raw_dossier = FileDossier(
                            content_sha256="",
                            file_size=size_bytes,
                            extension=src_path.suffix.lower(),
                            understood=False,
                            analysis_source="pending_background",
                            summary_de="Wartet auf Inhaltsanalyse im Hintergrund-Prozess (kein Dateinamen-Raten).",
                            gtd_state=GtdState.UNANALYZED,
                        )

                local_pool_for_dossier = [] if is_dumpzone else all_subdirs
                if stage == GranularityStage.STAGE_1_COARSE_TOP and local_pool_for_dossier:
                    local_pool_for_dossier = [f for f in local_pool_for_dossier if (f.depth - profile.depth) == 1]

                (
                    eff_dossier,
                    target_dir_host,
                    target_dir_active,
                    confidence,
                    reason,
                    is_cross_drive,
                    cross_drive_label,
                    extra_dos_badges,
                ) = self._route_file_via_dossier_and_constitution(
                    src_path=src_path,
                    dossier=raw_dossier,
                    intents_by_host=intents_by_host,
                    local_folders=local_pool_for_dossier,
                    source_drive_host=source_drive.host_path if source_drive else canonical_host,
                    drive_labels=drive_labels_by_host,
                    is_dumpzone=is_dumpzone,
                    granularity=stage,
                    learned_rules=learned_rules,
                    system_map=system_map,
                )

                if gtd_filter and gtd_filter != "all" and eff_dossier.gtd_state.value != gtd_filter:
                    continue

                dossier_dict_out = eff_dossier.to_dict()
                file_badges = [*eff_dossier.format_badges_de(), *extra_dos_badges, *file_badges]
            else:
                # Legacy / fallback mode when BackgroundFileAnalyzer is not configured
                cached_mm = (
                    self._multimodal_inspector.get_cached_for_file(src_path)
                    if self._multimodal_inspector is not None
                    else None
                )

                if cached_mm and cached_mm.get("suggested_target_host_path"):
                    cand_host = cached_mm["suggested_target_host_path"]
                    if stage == GranularityStage.STAGE_1_COARSE_TOP and system_map is not None:
                        tgt_drv = system_map.find_drive_for_path(cand_host)
                        if tgt_drv is not None:
                            rel_cand = cand_host.rstrip("/")[len(tgt_drv.host_path.rstrip("/")) :].lstrip("/")
                            first_seg = rel_cand.split("/", 1)[0] if rel_cand else ""
                            if first_seg:
                                cand_host = f"{tgt_drv.host_path.rstrip('/')}/{first_seg}"
                    cand_active = self._to_active_path(cand_host)
                    if cand_active.exists() and cand_active.is_dir():
                        target_dir_host = self._to_host_path(str(cand_active))
                        target_dir_active = cand_active
                        confidence = float(cached_mm.get("confidence", 0.88))
                        model_tag = cached_mm.get("model_used", "Hermes-KI")
                        reason = f"🤖 KI-Inhaltsprüfung ({model_tag}): {cached_mm.get('summary_de', 'Inhalt erkannt')}"
                        file_badges.append(f"🤖 KI-geprüft ({model_tag})")
                        if source_drive and not target_dir_host.startswith(source_drive.host_path.rstrip("/") + "/"):
                            is_cross_drive = True
                            tgt_drv = system_map.find_drive_for_path(target_dir_host) if system_map else None
                            cross_drive_label = tgt_drv.label if tgt_drv else target_dir_host
                elif cached_mm and (cached_mm.get("summary_de") or cached_mm.get("keywords")):
                    model_tag = cached_mm.get("model_used", "Hermes-KI")
                    file_badges.append(f"🤖 KI-geprüft ({model_tag})")

                if target_dir_active is None:
                    if global_sigs:
                        target_dir_host, target_dir_active, confidence, reason, is_cross_drive, cross_drive_label = (
                            self._match_with_global_context(
                                src_path=src_path,
                                local_folders=(),
                                global_sigs=global_sigs,
                                source_drive_host=source_drive.host_path if source_drive else canonical_host,
                                drive_labels=drive_labels_by_host,
                                is_dumpzone=is_dumpzone,
                                granularity=stage,
                                allow_content_read=time.monotonic() < content_deadline,
                                extra_keywords=cached_mm.get("keywords", ()) if cached_mm else (),
                                extra_summary=cached_mm.get("summary_de", "") if cached_mm else "",
                                precomputed_candidates=precomputed_global_candidates,
                            )
                        )
                    elif tree_mode == "EXISTING_TREE_INBOX":
                        local_pool = (
                            [f for f in all_subdirs if (f.depth - profile.depth) == 1]
                            if stage == GranularityStage.STAGE_1_COARSE_TOP
                            else all_subdirs
                        )
                        target_dir_active, confidence, reason = self._match_file_to_existing_tree(
                            src_path=src_path,
                            candidate_folders=local_pool,
                            allow_content_read=time.monotonic() < content_deadline,
                        )
                        if target_dir_active is not None:
                            target_dir_host = self._to_host_path(str(target_dir_active))
                    else:
                        target_dir_active, confidence, reason = self._match_file_in_flat_dumpzone(
                            src_path=src_path,
                            root_active=active_path,
                        )
                        if target_dir_active is not None:
                            target_dir_host = self._to_host_path(str(target_dir_active))

            if is_cross_drive and cross_drive_label:
                file_badges.append(f"🔀 Cross-Drive → {cross_drive_label}")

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
                        badges=tuple(dict.fromkeys(file_badges)),
                        selected_by_default=False,
                        dossier=dossier_dict_out,
                    )
                )
                continue

            dst_active = target_dir_active / src_path.name
            if dst_active.exists() or str(dst_active) in planned_targets_in_batch:
                dst_active = CollisionPolicy.resolve_collision_path(dst_active)
                file_badges.append("⚠️ Kollision → umbenannt")
            planned_targets_in_batch.add(str(dst_active))

            dst_host = self._to_host_path(str(dst_active))
            dst_dir_host = target_dir_host or self._to_host_path(str(dst_active.parent))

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
                    dossier=dossier_dict_out,
                )
            )

        # 3. In DUMPZONEs, also route dropped top-level subfolders OUT to matching TARGET_DRIVEs (MOVE_DIR)
        if is_dumpzone and global_sigs:
            dropped_dirs = sorted(
                [
                    p
                    for p in active_path.iterdir()
                    if not p.is_symlink() and p.is_dir() and not p.name.startswith(".") and not _is_system_folder(p.name)
                ],
                key=lambda p: p.name.lower(),
            )
            for dpath in dropped_dirs:
                d_host = self._to_host_path(str(dpath))
                if d_host in pinned_set:
                    continue
                t_host, t_active, d_conf, d_reason, _, d_label = self._match_dir_to_global_targets(
                    dir_path=dpath,
                    global_sigs=global_sigs,
                    drive_labels=drive_labels_by_host,
                )
                d_size = sum(f.stat().st_size for f in dpath.rglob("*") if f.is_file() and not f.is_symlink())
                d_tier = ConfidenceTier.from_score(d_conf)
                if t_active is None or d_tier == ConfidenceTier.UNCLEAR:
                    unclear_actions.append(
                        PlannedFileAction(
                            action_id=str(uuid4()),
                            action_type="LEAVE_UNCLEAR",
                            file_name=f"📁 {dpath.name}/",
                            source_host_path=d_host,
                            target_host_path=d_host,
                            source_container_path=str(dpath),
                            target_container_path=str(dpath),
                            size_bytes=d_size,
                            confidence=d_conf,
                            tier=ConfidenceTier.UNCLEAR,
                            reason_de=d_reason,
                            badges=("📁 Gedumpter Ordner",),
                            selected_by_default=False,
                        )
                    )
                    continue

                dst_dir_active = t_active / dpath.name
                dst_dir_host_full = self._to_host_path(str(dst_dir_active))
                grouped_actions[t_host or self._to_host_path(str(t_active))].append(
                    PlannedFileAction(
                        action_id=str(uuid4()),
                        action_type="MOVE_DIR",
                        file_name=f"📁 {dpath.name}/",
                        source_host_path=d_host,
                        target_host_path=dst_dir_host_full,
                        source_container_path=str(dpath),
                        target_container_path=str(dst_dir_active),
                        size_bytes=d_size,
                        confidence=d_conf,
                        tier=d_tier,
                        reason_de=d_reason,
                        badges=tuple(dict.fromkeys(["📁 Ganzer Ordner", f"🔀 Cross-Drive → {d_label}"])),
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

        # Available targets for manual assignment = ALL Target Drive Level-1/2 dirs (+ local subdirs if not dumpzone)
        target_dir_set: set[str] = set()
        if not is_dumpzone:
            target_dir_set.update(self._to_host_path(f.path) for f in all_subdirs)
        if system_map is not None:
            for sig in system_map.all_target_signatures(max_level=2):
                target_dir_set.add(sig.host_path)
            for td in system_map.target_drives():
                target_dir_set.add(td.host_path)
        available_targets = tuple(sorted(target_dir_set))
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
            granularity=stage,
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
                "granularity": stage.value,
                "source_role": source_drive.role.value if source_drive else ("dumpzone" if is_dumpzone else "target_drive"),
            },
            logic_issues=tuple(logic_issues),
            groups=groups,
            unclear_actions=tuple(unclear_actions),
            pinned_paths=tuple(sorted(pinned_set)),
            available_target_dirs=available_targets,
        )
        self._manifest_cache[manifest.manifest_id] = manifest
        self._manifest_granularity[manifest.manifest_id] = stage.value

        return {
            "ok": True,
            "gate_blocked": False,
            "manifest": manifest.to_dict(),
            "markdown": manifest.to_markdown(),
            "trust_record": trust.to_dict(),
            "system_map": system_map.to_dict() if system_map else None,
            "intent_audit": intent_audit_public,
            "analyzer_status": (
                self._background_analyzer.get_status(folder_host_path=canonical_host)
                if self._background_analyzer is not None
                else None
            ),
            "learning_overview": (
                self._learning.get_learning_overview()
                if (use_dossier_mode or self._learning is not None)
                else None
            ),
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

    def _build_global_candidates(
        self,
        *,
        local_folders: Sequence[FolderProfile],
        global_sigs: Sequence[FolderSignature],
        source_drive_host: str,
        is_dumpzone: bool,
        granularity: GranularityStage,
    ) -> list[tuple[str, Path, str, str, str, int, set[str], set[str], set[str], set[str]]]:
        """Precompute candidate tokens, own_tokens, and container paths ONCE per evaluate_folder()."""
        src_drive_norm = source_drive_host.rstrip("/")
        candidates: list[tuple[str, Path, str, str, str, int, set[str], set[str], set[str], set[str]]] = []
        seen_hosts: set[str] = set()

        for sig in global_sigs:
            if sig.host_path in seen_hosts:
                continue
            if granularity == GranularityStage.STAGE_1_COARSE_TOP and sig.level != 1:
                continue
            seen_hosts.add(sig.host_path)
            cand_active = self._to_active_path(sig.host_path)
            own_tokens = {t for t in _normalize_tokens(sig.name) if t not in _STOP_TOKENS and not _RE_YEAR.match(t)}
            parent_tokens = set(_normalize_tokens(sig.parent_name)) - _STOP_TOKENS
            sig_tokens = {
                t
                for t in (set(sig.tokens) | own_tokens | parent_tokens)
                if t not in _STOP_TOKENS and not _RE_YEAR.match(t)
            }
            candidates.append(
                (
                    sig.host_path,
                    cand_active,
                    sig.drive_host_path.rstrip("/"),
                    sig.name,
                    sig.parent_name,
                    sig.level,
                    own_tokens,
                    sig_tokens,
                    set(sig.dominant_extensions),
                    set(sig.years),
                )
            )

        if not is_dumpzone:
            for folder in local_folders:
                h_path = self._to_host_path(folder.path)
                if h_path in seen_hosts:
                    continue
                seen_hosts.add(h_path)
                rel_parts = Path(folder.path).parts[-2:]
                own_tokens = {
                    t for t in _normalize_tokens(folder.name) if t not in _STOP_TOKENS and not _RE_YEAR.match(t)
                }
                ftokens: set[str] = set(own_tokens)
                for part in rel_parts:
                    for t in _normalize_tokens(part):
                        if t not in _STOP_TOKENS and not _RE_YEAR.match(t):
                            ftokens.add(t)
                candidates.append(
                    (
                        h_path,
                        Path(folder.path),
                        src_drive_norm,
                        folder.name,
                        Path(folder.path).parent.name,
                        max(1, folder.depth),
                        own_tokens,
                        ftokens,
                        set(folder.extension_counts.keys()),
                        set(_RE_YEAR.findall(" ".join(rel_parts))),
                    )
                )

        return candidates

    def _match_with_global_context(
        self,
        *,
        src_path: Path,
        local_folders: Sequence[FolderProfile],
        global_sigs: Sequence[FolderSignature],
        source_drive_host: str,
        drive_labels: dict[str, str],
        is_dumpzone: bool,
        granularity: GranularityStage,
        allow_content_read: bool = True,
        extra_keywords: Sequence[str] = (),
        extra_summary: str = "",
        precomputed_candidates: list[Any] | None = None,
    ) -> tuple[str | None, Path | None, float, str, bool, str]:
        """
        Match a file against the ENTIRE multi-drive target catalog (Level 1 & 2 across ALL drives).
        - If source is a DUMPZONE, local subfolders are NEVER eligible targets.
        - If source is a TARGET_DRIVE, local subfolders get a gentle home affinity (+0.08),
          while stronger matches on another drive trigger transparent Cross-Drive routing.
        """
        stem_tokens = set(_normalize_tokens(src_path.stem)) - _STOP_TOKENS
        for kw in extra_keywords:
            stem_tokens.update(set(_normalize_tokens(kw)) - _STOP_TOKENS)
        if extra_summary:
            stem_tokens.update(set(_normalize_tokens(extra_summary)) - _STOP_TOKENS)

        years_in_name = set(_RE_YEAR.findall(src_path.stem))
        file_ext = src_path.suffix.lower()
        src_drive_norm = source_drive_host.rstrip("/")

        candidates = (
            precomputed_candidates
            if precomputed_candidates is not None
            else self._build_global_candidates(
                local_folders=local_folders,
                global_sigs=global_sigs,
                source_drive_host=source_drive_host,
                is_dumpzone=is_dumpzone,
                granularity=granularity,
            )
        )

        def _score_all(file_tokens: set[str], file_years: set[str]) -> tuple[tuple[str, Path, str, str, int] | None, float, list[str]]:
            best_c = None
            best_s = 0.0
            best_r: list[str] = []

            for host_dir, active_dir, drv_host, name, parent_name, level, own_tokens, ftokens, exts, fyears in candidates:
                matched_any = file_tokens & ftokens
                if not matched_any:
                    continue
                matched_own = file_tokens & own_tokens

                score = 0.58
                reasons: list[str] = []

                if matched_own:
                    score += 0.18
                    reasons.append(f"passt direkt zu '{name}'")
                    if len(matched_own) >= 2:
                        score += 0.08
                else:
                    score += 0.06
                    reasons.append(f"passt zum Bereich '{parent_name}/{name}'")
                    if len(matched_any) >= 2:
                        score += 0.07

                if fyears:
                    if file_years & fyears:
                        score += 0.10
                        reasons.append(f"Jahr {sorted(file_years & fyears)[0]} passt")
                    elif file_years:
                        score -= 0.20

                if file_ext and file_ext in exts:
                    score += 0.06
                    reasons.append(f"Dateityp {file_ext} typisch für Ordner")

                # Fine mode prefers specific Level-2 over generic Level-1 on ties
                if granularity == GranularityStage.STAGE_2_FINE_SUBTREE and level >= 2 and matched_own:
                    score += 0.04

                # Gentle home-drive affinity for TARGET_DRIVE sources (only when local folder fits!)
                is_same_drive = drv_host == src_drive_norm
                if not is_dumpzone and is_same_drive:
                    score += 0.08

                score = min(0.98, max(0.0, score))
                if score > best_s:
                    best_s = score
                    best_c = (host_dir, active_dir, drv_host, name, level)
                    best_r = reasons

            return best_c, best_s, best_r

        # Stage 1: Fast filename + cached keywords pass
        best_cand, best_score, best_reasons = _score_all(stem_tokens, years_in_name)
        used_excerpt = False

        # Stage 2: Bounded content excerpt only when uncertain
        if best_score < 0.78 and allow_content_read:
            excerpt = _read_light_text_excerpt(src_path)
            if excerpt:
                used_excerpt = True
                excerpt_tokens = set(_normalize_tokens(excerpt[:1500])) - _STOP_TOKENS
                ftoks = stem_tokens | excerpt_tokens
                fyrs = years_in_name or set(_RE_YEAR.findall(excerpt[:1500]))
                cand2, score2, reasons2 = _score_all(ftoks, fyrs)
                if score2 > best_score:
                    best_cand, best_score, best_reasons = cand2, score2, reasons2

        if best_cand is None or best_score < 0.60:
            msg = (
                "Kein eindeutiger Zielordner auf den Ziel-Laufwerken erkannt — bleibt unberührt (optional per KI-Medienprüfung analysieren)."
                if is_dumpzone
                else "Kein eindeutiger Zielordner erkannt — bleibt sicher im Top-Ordner liegen."
            )
            return None, None, round(best_score, 3), msg, False, ""

        host_dir, active_dir, drv_host, _, level = best_cand
        is_cross = is_dumpzone or (drv_host != src_drive_norm)
        drv_label = drive_labels.get(drv_host, Path(drv_host).name or drv_host)
        stage_tag = "Stufe 1 (Ebene 1)" if granularity == GranularityStage.STAGE_1_COARSE_TOP else f"Ebene {level}"
        source_hint = "Dateiname & Inhalt" if used_excerpt else "Dateiname"
        reason_de = f"{source_hint} [{stage_tag}]: " + ", ".join(best_reasons)
        return host_dir, active_dir, best_score, reason_de, is_cross, drv_label

    def _match_dir_to_global_targets(
        self,
        *,
        dir_path: Path,
        global_sigs: Sequence[FolderSignature],
        drive_labels: dict[str, str],
    ) -> tuple[str | None, Path | None, float, str, bool, str]:
        """Match a whole dropped subfolder inside a Dumpzone to the best Target Drive folder."""
        dir_tokens = set(_normalize_tokens(dir_path.name)) - _STOP_TOKENS
        # Also sample top 10 filenames inside the dropped directory
        try:
            for child in list(dir_path.iterdir())[:10]:
                if not child.is_symlink() and not child.name.startswith("."):
                    dir_tokens.update(set(_normalize_tokens(child.stem)) - _STOP_TOKENS)
        except OSError:
            pass

        best_sig: FolderSignature | None = None
        best_score = 0.0
        for sig in global_sigs:
            sig_own = set(_normalize_tokens(sig.name)) - _STOP_TOKENS
            sig_all = (set(sig.tokens) | sig_own) - _STOP_TOKENS
            overlap_own = [t for t in (dir_tokens & sig_own) if not _RE_YEAR.match(t)]
            overlap_any = [t for t in (dir_tokens & sig_all) if not _RE_YEAR.match(t)]
            if not overlap_any:
                continue
            score = 0.62 + (0.20 if overlap_own else 0.05) + (0.08 if len(overlap_any) >= 2 else 0.0)
            score = min(0.95, score)
            if score > best_score:
                best_score = score
                best_sig = sig

        if best_sig is None or best_score < 0.65:
            return (
                None,
                None,
                round(best_score, 3),
                "Gedumpter Ordner konnte keinem Ziel-Laufwerk eindeutig zugeordnet werden — bleibt unberührt.",
                False,
                "",
            )

        drv_label = drive_labels.get(best_sig.drive_host_path, Path(best_sig.drive_host_path).name)
        return (
            best_sig.host_path,
            self._to_active_path(best_sig.host_path),
            best_score,
            f"Gedumpter Ordner passt thematisch zu '{best_sig.name}' auf '{drv_label}'",
            True,
            drv_label,
        )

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
        granularity: GranularityStage = GranularityStage.STAGE_2_FINE_SUBTREE,
    ) -> DriveConceptSummary:
        top_names = tuple(sorted(c.name for c in valid_top_subdirs))
        stage_desc = (
            "Stufe 1 (Erst grob in Ziel-Drive / Ebene-1-Hauptordner)"
            if granularity == GranularityStage.STAGE_1_COARSE_TOP
            else "Stufe 2 (Fein bis Unterordner, Fallback auf Ebene 1)"
        )
        if tree_mode == "DUMPZONE_CROSS_DRIVE":
            headline = f"Eingangs-Dumpzone → Cross-Drive-Verteilung ({stage_desc})"
            detected = (
                f"'{root_host_path}' ist als reine Durchlauf-Dumpzone eingestuft. "
                "Dateien und abgelegte Ordner werden NICHT lokal unterhalb dieses Ordners gespeichert, "
                "sondern gegen alle aktiven Ziel-Laufwerke des Systems gematcht."
            )
            rules: list[str] = [
                "Lokale Unterordner dieser Dumpzone sind als Ziel gesperrt.",
                f"Aktive Sortier-Tiefe: {stage_desc}.",
                "Alle erkannten Ziel-Laufwerke (Ebene 1 & 2) stehen gleichzeitig als Zielraum im Kontext.",
            ]
        elif tree_mode == "EXISTING_TREE_INBOX":
            headline = f"Gewachsener Baum (max. {max_depth} Ebenen) — Top-Ordner dient als Eingangskorb"
            preview_names = ", ".join(top_names[:6]) + (" …" if len(top_names) > 6 else "")
            detected = (
                f"Auf '{root_host_path}' wurden {len(valid_top_subdirs)} bestehende Hauptordner erkannt "
                f"({preview_names}). Vorhandene Unterordner bleiben unangetastet; Irrläufer können bei Bedarf laufwerksübergreifend geroutet werden."
            )
            rules = [
                "Bestehende Unterordner werden respektiert und nicht pauschal umgebaut.",
                f"Aktive Sortier-Tiefe: {stage_desc} — bei stärkerem Treffer auf einem anderen Ziel-Drive erfolgt ein Cross-Drive-Hinweis.",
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

            if act.action_type == "MOVE_DIR":
                src_dir = Path(act.source_container_path)
                dst_dir = Path(act.target_container_path)
                try:
                    DiskCleaningPolicy.assert_cleanup_safe(str(src_dir))
                    DiskCleaningPolicy.assert_cleanup_safe(str(dst_dir))
                    if self._enforce_mounts:
                        m_check = docker_mount_service.validate_destination_path(str(dst_dir))
                        if not m_check["valid"]:
                            raise PolicyViolationError(m_check["message"])
                    if src_dir.exists() and src_dir.is_dir() and not src_dir.is_symlink():
                        dst_dir.mkdir(parents=True, exist_ok=True)
                        for subfile in sorted(src_dir.rglob("*")):
                            if subfile.is_symlink() or not subfile.is_file():
                                continue
                            rel_p = subfile.relative_to(src_dir)
                            target_sub = dst_dir / rel_p
                            if target_sub.exists():
                                target_sub = CollisionPolicy.resolve_collision_path(target_sub)
                            target_sub.parent.mkdir(parents=True, exist_ok=True)
                            same_dev = os.stat(subfile.parent).st_dev == os.stat(target_sub.parent).st_dev
                            pre_sha = compute_full_sha256(subfile)
                            intent = MoveIntent(
                                file_id=uuid4(),
                                source_path=str(subfile),
                                destination_path=str(target_sub),
                                source_sha256=pre_sha,
                                operation_type=OperationType.LOCAL_MOVE if same_dev else OperationType.CROSS_FS_COPY_DELETE,
                                is_cross_device=not same_dev,
                            )
                            rec = AtomicExecutionRunner.execute_move(intent, batch_uuid)
                            executed_records.append(
                                (
                                    PlannedFileAction(
                                        action_id=act.action_id,
                                        action_type="MOVE_DIR",
                                        file_name=subfile.name,
                                        source_host_path=self._to_host_path(str(subfile)),
                                        target_host_path=self._to_host_path(str(target_sub)),
                                        source_container_path=str(subfile),
                                        target_container_path=str(target_sub),
                                        size_bytes=target_sub.stat().st_size,
                                        confidence=act.confidence,
                                        tier=act.tier,
                                        reason_de=act.reason_de,
                                        badges=act.badges,
                                        selected_by_default=True,
                                    ),
                                    rec,
                                )
                            )
                        # Safely trash the now-empty source directory (never permanent rm!)
                        trashed = False
                        if send2trash:
                            try:
                                send2trash(str(src_dir))
                                trashed = True
                            except Exception:
                                trashed = False
                        if not trashed and src_dir.exists():
                            trash_dir = src_dir.parent / ".hermes_trash"
                            trash_dir.mkdir(exist_ok=True)
                            trash_dst = trash_dir / src_dir.name
                            if trash_dst.exists():
                                trash_dst = trash_dir / f"{src_dir.name}_{uuid4().hex[:6]}"
                            shutil.move(str(src_dir), str(trash_dst))
                except (PolicyViolationError, ExecutionError, OSError) as exc:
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
