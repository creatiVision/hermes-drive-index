"""
Gate 1 — Structure & User-Intent Audit Service.

Questions the existing folder hierarchy across drives BEFORE file sorting begins:
1. Infers semantic FolderIntents (purpose, LifeSphere, allowed/forbidden DocumentKinds)
   for every discovered Target Drive and Level-1/2 folder dynamically.
2. Raises targeted IntentQuestions ONLY where genuine ambiguity exists:
   - Ambiguous drive domain (e.g. generic 'Dokumente' or 'scripts' alongside Business/Private drives)
   - Cross-drive duplicate folder names (asks which drive is canonical vs legacy/redirect)
   - Suspicious folder names (e.g. raw XML/archive filenames accidentally created as folders)
3. Enforces the Readiness Gate (`is_ready_for_sorting`): sorting unlocks once blocking
   questions are answered (1-click option or custom user note) or explicitly confirmed.

Copyright (c) 2026 creatiVision
Licensed under the Apache License, Version 2.0 (the "License").
See LICENSE in the repository root for license information.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Sequence

from hermes_auto_organizer.domain.file_dossier import (
    DocumentKind,
    LifeSphere,
    parse_enum_safe,
)
from hermes_auto_organizer.domain.folder_intent import (
    NON_MEDIA_DOC_KINDS,
    FolderIntent,
    IntentQuestion,
    IntentQuestionOption,
)
from hermes_auto_organizer.domain.system_map import (
    DiscoveredDrive,
    FolderSignature,
    StorageRole,
    SystemOrganizationMap,
)
from hermes_auto_organizer.infrastructure.storage.docker_mounts import docker_mount_service

_SUSPICIOUS_FOLDER_NAME_RE = re.compile(r"(\.(xml|csv|zip|pdf|tar|gz)$|\(\d+\)$|!\d{6,})", re.IGNORECASE)


def _default_state_db() -> Path:
    base = Path(os.getenv("HERMES_ORGANIZER_STATE_DIR", str(Path.home() / ".hermes")))
    base.mkdir(parents=True, exist_ok=True)
    return base / "auto_organizer_state.db"


def _stable_qid(kind: str, path: str) -> str:
    digest = hashlib.sha1(f"{kind}:{path}".encode("utf-8")).hexdigest()[:12]
    return f"iq_{digest}"


class StructureIntentService:
    """Infers, audits, and persists user intent behind drives and target folders (Gate 1)."""

    def __init__(self, *, db_path: Path | str | None = None) -> None:
        self._db_path = Path(db_path) if db_path else _default_state_db()
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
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
                CREATE TABLE IF NOT EXISTS folder_intents (
                    host_path TEXT PRIMARY KEY,
                    intent_json TEXT NOT NULL,
                    is_confirmed INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS intent_question_answers (
                    question_id TEXT PRIMARY KEY,
                    host_path TEXT NOT NULL,
                    chosen_option_id TEXT NOT NULL,
                    user_note_de TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS intent_gate_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            con.commit()
        finally:
            con.close()

    def _to_host_path(self, raw_path: str) -> str:
        translated = docker_mount_service.translate_to_host_path(raw_path)
        return translated or raw_path

    def _load_saved_intents(self) -> dict[str, FolderIntent]:
        con = self._connect()
        try:
            rows = con.execute("SELECT host_path, intent_json FROM folder_intents;").fetchall()
            out: dict[str, FolderIntent] = {}
            for r in rows:
                try:
                    out[str(r["host_path"])] = FolderIntent.from_dict(json.loads(r["intent_json"]))
                except Exception:
                    continue
            return out
        finally:
            con.close()

    def _load_answers(self) -> dict[str, dict[str, str]]:
        con = self._connect()
        try:
            rows = con.execute("SELECT * FROM intent_question_answers;").fetchall()
            return {
                str(r["question_id"]): {
                    "host_path": str(r["host_path"]),
                    "chosen_option_id": str(r["chosen_option_id"]),
                    "user_note_de": str(r["user_note_de"] or ""),
                }
                for r in rows
            }
        finally:
            con.close()

    def is_gate_unlocked_globally(self) -> bool:
        con = self._connect()
        try:
            row = con.execute("SELECT value FROM intent_gate_meta WHERE key = 'gate_unlocked';").fetchone()
            return bool(row and str(row["value"]).lower() == "true")
        finally:
            con.close()

    def set_gate_unlocked(self, unlocked: bool = True) -> dict[str, Any]:
        con = self._connect()
        try:
            con.execute(
                "INSERT OR REPLACE INTO intent_gate_meta (key, value) VALUES ('gate_unlocked', ?);",
                ("true" if unlocked else "false",),
            )
            con.commit()
        finally:
            con.close()
        return {"ok": True, "gate_unlocked": unlocked}

    def save_folder_intent(self, intent: FolderIntent) -> FolderIntent:
        now = datetime.now(timezone.utc).isoformat()
        con = self._connect()
        try:
            con.execute(
                """
                INSERT OR REPLACE INTO folder_intents (host_path, intent_json, is_confirmed, updated_at)
                VALUES (?, ?, ?, ?);
                """,
                (
                    intent.host_path,
                    json.dumps(intent.to_dict(), ensure_ascii=False),
                    1 if intent.is_confirmed else 0,
                    now,
                ),
            )
            con.commit()
        finally:
            con.close()
        return intent

    # ── Dynamic Inference of Drive & Folder Intents (Zero Hardcoded Paths) ───

    def _infer_drive_sphere(self, drv: DiscoveredDrive) -> tuple[LifeSphere, bool]:
        """Return (inferred_sphere, is_unambiguous) from drive label, path tokens & file mix."""
        hay = f"{drv.label} {Path(drv.host_path).name}".lower()
        if any(k in hay for k in ("bild", "foto", "picture", "photo", "image", "video", "movie", "musik", "music", "media")):
            return LifeSphere.MEDIA, True
        if any(k in hay for k in ("work", "arbeit", "business", "firma", "office", "beruf", "client", "kunde")):
            return LifeSphere.BUSINESS, True
        if any(k in hay for k in ("privat", "private", "home_data", "familie", "family", "persoenlich")):
            return LifeSphere.PRIVATE, True
        if any(k in hay for k in ("xchg", "share", "sync", "austausch", "public")):
            return LifeSphere.SHARED, True
        if any(k in hay for k in ("script", "skript", "code", "dev", "tool", "agent")):
            return LifeSphere.IT_SYSTEM, False
        # Generic names like "Dokumente" / "Documents" alongside other drives are ambiguous!
        return LifeSphere.UNKNOWN, False

    def _infer_folder_intent(
        self,
        sig: FolderSignature,
        drive_sphere: LifeSphere,
    ) -> FolderIntent:
        hay = f"{sig.name} {sig.parent_name} {' '.join(sig.tokens[:8])}".lower()
        exts = set(sig.dominant_extensions)

        sphere = drive_sphere
        allowed: list[DocumentKind] = []
        forbidden: list[DocumentKind] = []
        purpose = f"Themenordner '{sig.name}'"

        # Pure media detection
        is_image_heavy = bool(exts) and exts.issubset({".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg", ".heic", ".raw", ".bmp", ".tiff"})
        is_video_heavy = bool(exts) and exts.issubset({".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"})

        if drive_sphere == LifeSphere.MEDIA or is_image_heavy or any(k in hay for k in ("bilder", "fotos", "pics", "kamera", "portraits", "kokon")):
            sphere = LifeSphere.MEDIA
            if is_video_heavy or "video" in hay:
                allowed = [DocumentKind.VIDEO_MEDIA]
                purpose = f"Video-Ablage '{sig.name}' (keine Dokumente/CSVs)"
            else:
                allowed = [DocumentKind.PHOTO_GRAPHIC, DocumentKind.VIDEO_MEDIA]
                purpose = f"Bild-/Medien-Ordner '{sig.name}' (keine Dokumente/Tabellen/Rechnungen)"
            forbidden = list(NON_MEDIA_DOC_KINDS)
        elif any(k in hay for k in ("bookaccount", "buchhaltung", "rechnung", "invoice", "beleg", "finanzen", "fibu")):
            sphere = LifeSphere.BUSINESS if drive_sphere in {LifeSphere.UNKNOWN, LifeSphere.BUSINESS} else drive_sphere
            allowed = [DocumentKind.INVOICE_RECEIPT, DocumentKind.DATA_EXPORT_CSV, DocumentKind.TAX_AUTHORITY, DocumentKind.DOCUMENT_NOTES]
            forbidden = [DocumentKind.PHOTO_GRAPHIC, DocumentKind.VIDEO_MEDIA, DocumentKind.INSTALLER_BINARY]
            purpose = f"Buchhaltung & Abrechnungsbelege ('{sig.name}')"
        elif any(k in hay for k in ("stbar", "steuer", "finanzamt", "datev", "tax", "elster")):
            sphere = LifeSphere.BUSINESS if drive_sphere == LifeSphere.UNKNOWN else drive_sphere
            allowed = [DocumentKind.TAX_AUTHORITY, DocumentKind.INVOICE_RECEIPT, DocumentKind.DATA_EXPORT_CSV, DocumentKind.DOCUMENT_NOTES]
            forbidden = [DocumentKind.VIDEO_MEDIA, DocumentKind.INSTALLER_BINARY]
            purpose = f"Steuerunterlagen & Steuerberatung ('{sig.name}')"
        elif any(k in hay for k in ("vertrag", "contract", "recht", "versicherung", "legal")):
            allowed = [DocumentKind.CONTRACT_LEGAL, DocumentKind.DOCUMENT_NOTES, DocumentKind.INVOICE_RECEIPT]
            purpose = f"Verträge & Rechtliches ('{sig.name}')"
        elif any(k in hay for k in ("skript", "script", "code", "git", "mcp", "ai", "ssl", "cert", "gpg", "api")):
            sphere = LifeSphere.IT_SYSTEM if drive_sphere in {LifeSphere.UNKNOWN, LifeSphere.SHARED} else drive_sphere
            purpose = f"IT / Technik / Entwicklung ('{sig.name}')"
        elif sig.is_project_repo:
            sphere = LifeSphere.IT_SYSTEM if sphere == LifeSphere.UNKNOWN else sphere
            purpose = f"Software-/Projekt-Repository '{sig.name}' (geschütztes Repo)"

        return FolderIntent(
            host_path=sig.host_path,
            drive_host_path=sig.drive_host_path,
            name=sig.name,
            level=sig.level,
            purpose_de=purpose,
            sphere=sphere,
            allowed_doc_kinds=tuple(allowed),
            forbidden_doc_kinds=tuple(forbidden),
            topic_tokens=sig.tokens,
            is_confirmed=False,
            is_deprecated_target=bool(sig.is_project_repo),  # Never dump loose inbox files into a Git repo!
            source="inferred",
        )

    # ── Build Complete Intent Map + Targeted Clarification Questions ─────────

    def build_intent_audit(self, system_map: SystemOrganizationMap) -> dict[str, Any]:
        saved_intents = self._load_saved_intents()
        answers = self._load_answers()
        globally_unlocked = self.is_gate_unlocked_globally()

        intents_by_path: dict[str, FolderIntent] = {}
        questions: list[IntentQuestion] = []

        has_dedicated_biz_and_priv = (
            any(self._infer_drive_sphere(d)[0] == LifeSphere.BUSINESS for d in system_map.target_drives())
            and any(self._infer_drive_sphere(d)[0] == LifeSphere.PRIVATE for d in system_map.target_drives())
        )

        # 1. Inspect every Target Drive and its Level-1 / Level-2 folders
        for drv in system_map.target_drives():
            drv_saved = saved_intents.get(drv.host_path)
            drv_sphere, unambiguous = self._infer_drive_sphere(drv)
            if drv_saved is not None:
                drv_sphere = drv_saved.sphere
                intents_by_path[drv.host_path] = drv_saved
            else:
                intents_by_path[drv.host_path] = FolderIntent(
                    host_path=drv.host_path,
                    drive_host_path=drv.host_path,
                    name=drv.label,
                    level=0,
                    purpose_de=f"Ziel-Laufwerk '{drv.label}'",
                    sphere=drv_sphere,
                    is_confirmed=unambiguous,
                )

            # Targeted Question Type 1: Ambiguous target drive alongside dedicated work & private drives
            if not unambiguous and has_dedicated_biz_and_priv:
                qid = _stable_qid("drive_sphere", drv.host_path)
                ans = answers.get(qid)
                questions.append(
                    IntentQuestion(
                        question_id=qid,
                        host_path=drv.host_path,
                        related_host_paths=(),
                        question_type="AMBIGUOUS_DRIVE_SPHERE",
                        blocking=True,
                        title_de=f"Welchen Zweck hat '{drv.host_path}' ({drv.label})?",
                        explanation_de=(
                            f"Du hast bereits getrennte Business- und Privat-Laufwerke, aber '{drv.host_path}' "
                            f"({drv.level1_count} Unterordner, {drv.loose_root_files_count} lose Dateien) ist als Ziel-Drive aktiv. "
                            "Was soll hier künftig einsortiert werden?"
                        ),
                        options=(
                            IntentQuestionOption(
                                option_id="opt_private_docs",
                                label_de="🏠 Rein private Dokumente & Nachweise",
                                sphere="private",
                                purpose_de="Private Dokumente & Korrespondenz",
                            ),
                            IntentQuestionOption(
                                option_id="opt_business_docs",
                                label_de="💼 Geschäftliche Dokumente / Arbeitsablage",
                                sphere="business",
                                purpose_de="Geschäftliche Dokumente",
                            ),
                            IntentQuestionOption(
                                option_id="opt_it_system",
                                label_de="🛠️ Nur IT / Skripte / Technische Referenz",
                                sphere="it_system",
                                purpose_de="IT, Skripte & Zertifikate",
                            ),
                            IntentQuestionOption(
                                option_id="opt_dumpzone_inbox",
                                label_de="📥 Nicht als Ziel nutzen (ist eher Zwischenablage/Altbestand)",
                                is_deprecated_target=True,
                                purpose_de="Geschlossen für neue Einsortierungen",
                            ),
                        ),
                        resolved=ans is not None,
                        chosen_option_id=ans["chosen_option_id"] if ans else "",
                        user_note_de=ans["user_note_de"] if ans else "",
                    )
                )

            # Build Level-1 & Level-2 FolderIntents
            for sig in (*drv.level1_signatures, *drv.level2_signatures):
                if sig.host_path in saved_intents:
                    intents_by_path[sig.host_path] = saved_intents[sig.host_path]
                else:
                    intents_by_path[sig.host_path] = self._infer_folder_intent(sig, drv_sphere)

                # Targeted Question Type 3: Folder name looks like an accidental unpacked file / export dump
                if sig.level == 1 and _SUSPICIOUS_FOLDER_NAME_RE.search(sig.name):
                    qid = _stable_qid("suspicious_dir", sig.host_path)
                    ans = answers.get(qid)
                    questions.append(
                        IntentQuestion(
                            question_id=qid,
                            host_path=sig.host_path,
                            related_host_paths=(),
                            question_type="SUSPICIOUS_FOLDER_NAME",
                            blocking=False,
                            title_de=f"Ist '{sig.name}' ein echter Zielordner oder ein entpackter Einzel-Export?",
                            explanation_de=(
                                f"Der Ordner '{sig.host_path}' sieht vom Namen her wie ein einmaliger Datenexport "
                                "oder Duplikat-Ordner aus. Soll er für neue Dateien gesperrt werden?"
                            ),
                            options=(
                                IntentQuestionOption(
                                    option_id="opt_deprecate_export",
                                    label_de="🚫 Sperren (Einmal-Export — nichts Neues hinein sortieren)",
                                    is_deprecated_target=True,
                                    purpose_de="Einmaliger Export-Ordner (gesperrt)",
                                ),
                                IntentQuestionOption(
                                    option_id="opt_keep_active",
                                    label_de="✅ Als aktiven Zielordner behalten",
                                    is_deprecated_target=False,
                                    purpose_de=f"Aktiver Fachordner '{sig.name}'",
                                ),
                            ),
                            resolved=ans is not None,
                            chosen_option_id=ans["chosen_option_id"] if ans else "",
                            user_note_de=ans["user_note_de"] if ans else "",
                        )
                    )

        # 2. Targeted Question Type 2: Cross-Drive Duplicate Folders (which drive is canonical?)
        for iss in system_map.cross_drive_issues:
            if iss.issue_type != "CROSS_DRIVE_DUPLICATE_FOLDER" or len(iss.affected_host_paths) < 2:
                continue
            primary_cand = iss.affected_host_paths[0]
            qid = _stable_qid("dup_folder", "|".join(sorted(iss.affected_host_paths)))
            ans = answers.get(qid)
            opts: list[IntentQuestionOption] = []
            for ap in iss.affected_host_paths[:3]:
                opts.append(
                    IntentQuestionOption(
                        option_id=f"canonical:{ap}",
                        label_de=f"🎯 Nur '{ap}' als Hauptziel nutzen (andere Kopien sperren)",
                        redirect_to_host_path=ap,
                    )
                )
            opts.append(
                IntentQuestionOption(
                    option_id="keep_both_separate",
                    label_de="↔️ Beide bewusst getrennt lassen (z. B. Arbeit vs. Backup/Archiv)",
                )
            )
            questions.append(
                IntentQuestion(
                    question_id=qid,
                    host_path=primary_cand,
                    related_host_paths=iss.affected_host_paths,
                    question_type="CROSS_DRIVE_DUPLICATE",
                    blocking=True,
                    title_de=iss.title_de,
                    explanation_de=iss.explanation_de,
                    options=tuple(opts),
                    resolved=ans is not None,
                    chosen_option_id=ans["chosen_option_id"] if ans else "",
                    user_note_de=ans["user_note_de"] if ans else "",
                )
            )

        open_blocking = [q for q in questions if q.blocking and not q.resolved]
        open_optional = [q for q in questions if not q.blocking and not q.resolved]
        resolved_qs = [q for q in questions if q.resolved]
        is_ready = globally_unlocked or (len(open_blocking) == 0)

        return {
            "is_ready_for_sorting": is_ready,
            "gate_unlocked_override": globally_unlocked,
            "blocking_open_count": len(open_blocking),
            "optional_open_count": len(open_optional),
            "resolved_count": len(resolved_qs),
            "open_questions": [q.to_dict() for q in (*open_blocking, *open_optional)],
            "resolved_questions": [q.to_dict() for q in resolved_qs],
            "folder_intents": {hp: fi.to_dict() for hp, fi in intents_by_path.items()},
            "intents_objects": intents_by_path,
        }

    def answer_question(
        self,
        *,
        system_map: SystemOrganizationMap,
        question_id: str,
        chosen_option_id: str,
        user_note_de: str = "",
    ) -> dict[str, Any]:
        """Persist user answer to a Gate-1 question and update affected FolderIntent(s) immediately."""
        audit = self.build_intent_audit(system_map)
        all_qs = [*audit["open_questions"], *audit["resolved_questions"]]
        q_dict = next((q for q in all_qs if q["question_id"] == question_id), None)
        if q_dict is None:
            return {"ok": False, "error": f"Frage '{question_id}' nicht gefunden."}

        now = datetime.now(timezone.utc).isoformat()
        con = self._connect()
        try:
            con.execute(
                """
                INSERT OR REPLACE INTO intent_question_answers (question_id, host_path, chosen_option_id, user_note_de, updated_at)
                VALUES (?, ?, ?, ?, ?);
                """,
                (question_id, q_dict["host_path"], chosen_option_id, user_note_de.strip(), now),
            )
            con.commit()
        finally:
            con.close()

        intents_objs: dict[str, FolderIntent] = audit["intents_objects"]
        chosen_opt = next((o for o in q_dict["options"] if o["option_id"] == chosen_option_id), None)

        # Apply answer semantics directly onto FolderIntent records
        if q_dict["question_type"] == "CROSS_DRIVE_DUPLICATE" and chosen_option_id.startswith("canonical:"):
            canonical_hp = chosen_option_id.split("canonical:", 1)[1]
            for ap in q_dict.get("related_host_paths") or ():
                existing = intents_objs.get(ap)
                if existing is None:
                    continue
                if ap == canonical_hp:
                    self.save_folder_intent(
                        replace(
                            existing,
                            is_confirmed=True,
                            is_deprecated_target=False,
                            redirect_to_host_path="",
                            source="user_confirmed",
                        )
                    )
                else:
                    self.save_folder_intent(
                        replace(
                            existing,
                            is_confirmed=True,
                            is_deprecated_target=True,
                            redirect_to_host_path=canonical_hp,
                            purpose_de=user_note_de.strip() or f"Gesperrt zugunsten von '{canonical_hp}'",
                            source="user_confirmed",
                        )
                    )
        elif chosen_opt is not None:
            hp = q_dict["host_path"]
            existing = intents_objs.get(hp)
            base_sphere = (
                parse_enum_safe(LifeSphere, chosen_opt["sphere"], existing.sphere if existing else LifeSphere.UNKNOWN)
                if chosen_opt.get("sphere")
                else (existing.sphere if existing else LifeSphere.UNKNOWN)
            )
            purpose = user_note_de.strip() or chosen_opt.get("purpose_de") or (existing.purpose_de if existing else hp)
            deprecated = bool(chosen_opt.get("is_deprecated_target", False))
            self.save_folder_intent(
                FolderIntent(
                    host_path=hp,
                    drive_host_path=existing.drive_host_path if existing else hp,
                    name=existing.name if existing else Path(hp).name,
                    level=existing.level if existing else 1,
                    purpose_de=purpose,
                    sphere=base_sphere,
                    allowed_doc_kinds=existing.allowed_doc_kinds if existing else (),
                    forbidden_doc_kinds=existing.forbidden_doc_kinds if existing else (),
                    topic_tokens=existing.topic_tokens if existing else (),
                    is_confirmed=True,
                    is_deprecated_target=deprecated,
                    source="user_confirmed",
                )
            )
            # Propagate sphere update to unconfirmed children of that drive if it was a drive-level question
            if q_dict["question_type"] == "AMBIGUOUS_DRIVE_SPHERE":
                for child_hp, child_fi in intents_objs.items():
                    if child_hp != hp and child_fi.drive_host_path == hp and not child_fi.is_confirmed:
                        self.save_folder_intent(
                            FolderIntent(
                                host_path=child_fi.host_path,
                                drive_host_path=child_fi.drive_host_path,
                                name=child_fi.name,
                                level=child_fi.level,
                                purpose_de=child_fi.purpose_de,
                                sphere=base_sphere if child_fi.sphere == LifeSphere.UNKNOWN else child_fi.sphere,
                                allowed_doc_kinds=child_fi.allowed_doc_kinds,
                                forbidden_doc_kinds=child_fi.forbidden_doc_kinds,
                                topic_tokens=child_fi.topic_tokens,
                                is_confirmed=False,
                                is_deprecated_target=deprecated or child_fi.is_deprecated_target,
                                source="inferred",
                            )
                        )

        refreshed = self.build_intent_audit(system_map)
        refreshed.pop("intents_objects", None)
        return {"ok": True, "intent_audit": refreshed}

    def update_folder_intent_manual(
        self,
        *,
        host_path: str,
        sphere: str,
        purpose_de: str,
        allowed_doc_kinds: Sequence[str] = (),
        forbidden_doc_kinds: Sequence[str] = (),
        is_deprecated_target: bool = False,
    ) -> FolderIntent:
        clean_hp = self._to_host_path(host_path.strip())
        saved = self._load_saved_intents().get(clean_hp)
        intent = FolderIntent(
            host_path=clean_hp,
            drive_host_path=saved.drive_host_path if saved else clean_hp,
            name=saved.name if saved else Path(clean_hp).name,
            level=saved.level if saved else 1,
            purpose_de=purpose_de.strip() or (saved.purpose_de if saved else clean_hp),
            sphere=parse_enum_safe(LifeSphere, sphere, LifeSphere.UNKNOWN),
            allowed_doc_kinds=tuple(
                parse_enum_safe(DocumentKind, k, DocumentKind.UNKNOWN)
                for k in allowed_doc_kinds
                if k and k != "unknown"
            ),
            forbidden_doc_kinds=tuple(
                parse_enum_safe(DocumentKind, k, DocumentKind.UNKNOWN)
                for k in forbidden_doc_kinds
                if k and k != "unknown"
            ),
            topic_tokens=saved.topic_tokens if saved else (),
            is_confirmed=True,
            is_deprecated_target=is_deprecated_target,
            source="user_confirmed",
        )
        return self.save_folder_intent(intent)
