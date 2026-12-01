"""
Continuous Learning Service (SQLite-backed Rules, Negative Constraints & Few-Shot Ledger).

When the user marks a suggestion or label as wrong ("👎 Falsch / Korrigieren"):
1. Persists a transparent FeedbackEvent (used for Few-Shot LLM prompting & audit log).
2. Optionally creates a hard "🚫 Nie-wieder" Negative Block Rule preventing that DocumentKind /
   Entity / Pattern from ever targeting the wrong folder or wrong media/domain drive again.
3. Optionally creates a deterministic Positive Routing Rule for matching files.
4. Optionally updates the file's cached FileDossier labels (GTD / Sphere / DocKind) + learned label rule.

All rules are human-readable, hit-counted, and 1-click deletable in the UI.

Copyright (c) 2026 creatiVision
Licensed under the Apache License, Version 2.0 (the "License").
See LICENSE in the repository root for license information.
"""

from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Sequence
from uuid import uuid4

from hermes_auto_organizer.domain.file_dossier import FileDossier
from hermes_auto_organizer.domain.learning_models import (
    FeedbackEvent,
    LearnedRule,
    select_relevant_few_shot_feedback,
)
from hermes_auto_organizer.infrastructure.storage.docker_mounts import docker_mount_service


def _default_state_db() -> Path:
    base = Path(os.getenv("HERMES_ORGANIZER_STATE_DIR", str(Path.home() / ".hermes")))
    base.mkdir(parents=True, exist_ok=True)
    return base / "auto_organizer_state.db"


def _derive_filename_prefix_glob(file_name: str) -> str:
    """Derive a clean reusable prefix glob (e.g. 'openrouter_activity_2026-07-16.csv' -> 'openrouter_activity*')."""
    stem = Path(file_name).stem
    # Strip trailing dates, numbers, and UUIDs
    cleaned = re.sub(r"[-_\s]*(20\d{2}[-_\d]*|\d{3,}|\(\d+\))$", "", stem).strip(" -_")
    if len(cleaned) >= 5 and cleaned.lower() not in {"image", "video", "audio", "dokument", "rechnung", "scan", "screenshot"}:
        return f"{cleaned}*"
    return ""


class LearningService:
    """Manages user feedback events, deterministic positive/negative rules, and Few-Shot examples."""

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
                CREATE TABLE IF NOT EXISTS learned_rules (
                    rule_id TEXT PRIMARY KEY,
                    rule_kind TEXT NOT NULL,
                    match_doc_kind TEXT NOT NULL DEFAULT '',
                    match_sphere TEXT NOT NULL DEFAULT '',
                    match_entity_tag TEXT NOT NULL DEFAULT '',
                    match_filename_glob TEXT NOT NULL DEFAULT '',
                    match_keyword TEXT NOT NULL DEFAULT '',
                    target_host_path TEXT NOT NULL DEFAULT '',
                    override_gtd_state TEXT NOT NULL DEFAULT '',
                    override_sphere TEXT NOT NULL DEFAULT '',
                    override_doc_kind TEXT NOT NULL DEFAULT '',
                    reason_de TEXT NOT NULL DEFAULT '',
                    hit_count INTEGER NOT NULL DEFAULT 0,
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS feedback_events (
                    feedback_id TEXT PRIMARY KEY,
                    file_name TEXT NOT NULL,
                    content_sha256 TEXT NOT NULL,
                    dossier_summary_de TEXT NOT NULL DEFAULT '',
                    doc_kind TEXT NOT NULL DEFAULT '',
                    sphere TEXT NOT NULL DEFAULT '',
                    entity_tag TEXT NOT NULL DEFAULT '',
                    wrong_target_host_path TEXT NOT NULL DEFAULT '',
                    correct_target_host_path TEXT NOT NULL DEFAULT '',
                    user_reason_de TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                """
            )
            con.commit()
        finally:
            con.close()

    def _to_host_path(self, raw_path: str) -> str:
        if not raw_path or raw_path == "LEAVE_IN_PLACE":
            return raw_path
        translated = docker_mount_service.translate_to_host_path(raw_path)
        return translated or raw_path

    def list_rules(self, *, active_only: bool = True) -> list[LearnedRule]:
        con = self._connect()
        try:
            sql = "SELECT * FROM learned_rules" + (" WHERE active = 1" if active_only else "") + " ORDER BY created_at DESC;"
            rows = con.execute(sql).fetchall()
            return [
                LearnedRule(
                    rule_id=str(r["rule_id"]),
                    rule_kind=str(r["rule_kind"]),
                    match_doc_kind=str(r["match_doc_kind"] or ""),
                    match_sphere=str(r["match_sphere"] or ""),
                    match_entity_tag=str(r["match_entity_tag"] or ""),
                    match_filename_glob=str(r["match_filename_glob"] or ""),
                    match_keyword=str(r["match_keyword"] or ""),
                    target_host_path=str(r["target_host_path"] or ""),
                    override_gtd_state=str(r["override_gtd_state"] or ""),
                    override_sphere=str(r["override_sphere"] or ""),
                    override_doc_kind=str(r["override_doc_kind"] or ""),
                    reason_de=str(r["reason_de"] or ""),
                    hit_count=int(r["hit_count"] or 0),
                    active=bool(r["active"]),
                    created_at=str(r["created_at"]),
                )
                for r in rows
            ]
        finally:
            con.close()

    def list_feedback_events(self, *, limit: int = 100) -> list[FeedbackEvent]:
        con = self._connect()
        try:
            rows = con.execute("SELECT * FROM feedback_events ORDER BY created_at DESC LIMIT ?;", (limit,)).fetchall()
            return [
                FeedbackEvent(
                    feedback_id=str(r["feedback_id"]),
                    file_name=str(r["file_name"]),
                    content_sha256=str(r["content_sha256"]),
                    dossier_summary_de=str(r["dossier_summary_de"] or ""),
                    doc_kind=str(r["doc_kind"] or ""),
                    sphere=str(r["sphere"] or ""),
                    entity_tag=str(r["entity_tag"] or ""),
                    wrong_target_host_path=str(r["wrong_target_host_path"] or ""),
                    correct_target_host_path=str(r["correct_target_host_path"] or ""),
                    user_reason_de=str(r["user_reason_de"] or ""),
                    created_at=str(r["created_at"]),
                )
                for r in rows
            ]
        finally:
            con.close()

    def increment_rule_hits(self, rule_ids: Sequence[str]) -> None:
        if not rule_ids:
            return
        con = self._connect()
        try:
            con.executemany(
                "UPDATE learned_rules SET hit_count = hit_count + 1 WHERE rule_id = ?;",
                [(rid,) for rid in set(rule_ids)],
            )
            con.commit()
        finally:
            con.close()

    def save_rule(self, rule: LearnedRule) -> LearnedRule:
        con = self._connect()
        try:
            con.execute(
                """
                INSERT OR REPLACE INTO learned_rules (
                    rule_id, rule_kind, match_doc_kind, match_sphere, match_entity_tag,
                    match_filename_glob, match_keyword, target_host_path,
                    override_gtd_state, override_sphere, override_doc_kind,
                    reason_de, hit_count, active, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    rule.rule_id,
                    rule.rule_kind,
                    rule.match_doc_kind,
                    rule.match_sphere,
                    rule.match_entity_tag,
                    rule.match_filename_glob,
                    rule.match_keyword,
                    rule.target_host_path,
                    rule.override_gtd_state,
                    rule.override_sphere,
                    rule.override_doc_kind,
                    rule.reason_de,
                    rule.hit_count,
                    1 if rule.active else 0,
                    rule.created_at,
                ),
            )
            con.commit()
        finally:
            con.close()
        return rule

    def record_correction(
        self,
        *,
        file_name: str,
        dossier: FileDossier,
        wrong_target_host_path: str,
        correct_target_host_path: str,
        user_reason_de: str = "",
        learn_positive_rule: bool = True,
        learn_negative_block: bool = True,
        corrected_gtd_state: str = "",
        corrected_sphere: str = "",
        corrected_doc_kind: str = "",
        block_scope_host_path: str = "",
    ) -> dict[str, Any]:
        """
        Record a user correction ("👎 Falsch / Korrigieren") and synthesize requested rules.
        """
        now = datetime.now(timezone.utc).isoformat()
        wrong_hp = self._to_host_path(wrong_target_host_path.strip())
        correct_hp = self._to_host_path(correct_target_host_path.strip())
        eff_sphere = corrected_sphere or dossier.sphere.value
        eff_kind = corrected_doc_kind or dossier.doc_kind.value
        eff_gtd = corrected_gtd_state or dossier.gtd_state.value

        ev = FeedbackEvent(
            feedback_id=f"fb_{uuid4().hex[:10]}",
            file_name=file_name,
            content_sha256=dossier.content_sha256,
            dossier_summary_de=dossier.summary_de,
            doc_kind=eff_kind,
            sphere=eff_sphere,
            entity_tag=dossier.entity_tag,
            wrong_target_host_path=wrong_hp,
            correct_target_host_path=correct_hp,
            user_reason_de=user_reason_de.strip(),
            created_at=now,
        )

        con = self._connect()
        try:
            con.execute(
                """
                INSERT INTO feedback_events (
                    feedback_id, file_name, content_sha256, dossier_summary_de,
                    doc_kind, sphere, entity_tag, wrong_target_host_path,
                    correct_target_host_path, user_reason_de, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    ev.feedback_id,
                    ev.file_name,
                    ev.content_sha256,
                    ev.dossier_summary_de,
                    ev.doc_kind,
                    ev.sphere,
                    ev.entity_tag,
                    ev.wrong_target_host_path,
                    ev.correct_target_host_path,
                    ev.user_reason_de,
                    ev.created_at,
                ),
            )
            con.commit()
        finally:
            con.close()

        created_rules: list[LearnedRule] = []
        glob_pat = _derive_filename_prefix_glob(file_name)
        entity_clean = dossier.entity_tag.lstrip("@").strip()

        # 1. Optional Label Override Rule (when user corrected GTD, Sphere, or DocKind)
        if any([corrected_gtd_state, corrected_sphere, corrected_doc_kind]) and (entity_clean or glob_pat):
            lbl_rule = self.save_rule(
                LearnedRule(
                    rule_id=f"lr_lbl_{uuid4().hex[:8]}",
                    rule_kind="label_override",
                    match_entity_tag=entity_clean,
                    match_filename_glob="" if entity_clean else glob_pat,
                    override_gtd_state=corrected_gtd_state,
                    override_sphere=corrected_sphere,
                    override_doc_kind=corrected_doc_kind,
                    reason_de=user_reason_de.strip() or f"Label-Korrektur aus '{file_name}'",
                    created_at=now,
                )
            )
            created_rules.append(lbl_rule)

        # 2. Optional Negative Block Rule ("🚫 Nie wieder")
        if learn_negative_block and wrong_hp and wrong_hp != correct_hp:
            target_prefix = self._to_host_path(block_scope_host_path.strip()) if block_scope_host_path else wrong_hp
            neg_rule = self.save_rule(
                LearnedRule(
                    rule_id=f"lr_neg_{uuid4().hex[:8]}",
                    rule_kind="negative_block",
                    match_doc_kind=eff_kind if eff_kind != "unknown" else "",
                    match_entity_tag="" if eff_kind != "unknown" else entity_clean,
                    match_filename_glob="" if (eff_kind != "unknown" or entity_clean) else (glob_pat or file_name),
                    target_host_path=target_prefix,
                    reason_de=user_reason_de.strip() or f"Nie wieder '{eff_kind or file_name}' nach '{target_prefix}'",
                    created_at=now,
                )
            )
            created_rules.append(neg_rule)

        # 3. Optional Positive Routing Rule
        if learn_positive_rule and correct_hp and correct_hp != "LEAVE_IN_PLACE":
            pos_rule = self.save_rule(
                LearnedRule(
                    rule_id=f"lr_pos_{uuid4().hex[:8]}",
                    rule_kind="positive_route",
                    match_doc_kind=eff_kind if eff_kind != "unknown" else "",
                    match_sphere=eff_sphere if eff_sphere != "unknown" else "",
                    match_entity_tag=entity_clean,
                    match_filename_glob="" if entity_clean else (glob_pat or file_name),
                    target_host_path=correct_hp,
                    reason_de=user_reason_de.strip() or f"Gelernt aus Korrektur von '{file_name}' → '{correct_hp}'",
                    created_at=now,
                )
            )
            created_rules.append(pos_rule)

        return {
            "ok": True,
            "feedback": ev.to_dict(),
            "created_rules": [r.to_dict() for r in created_rules],
        }

    def delete_rule(self, rule_id: str) -> dict[str, Any]:
        con = self._connect()
        try:
            cur = con.execute("DELETE FROM learned_rules WHERE rule_id = ?;", (rule_id,))
            con.commit()
            return {"ok": True, "deleted": cur.rowcount > 0, "rule_id": rule_id}
        finally:
            con.close()

    def delete_feedback(self, feedback_id: str) -> dict[str, Any]:
        con = self._connect()
        try:
            cur = con.execute("DELETE FROM feedback_events WHERE feedback_id = ?;", (feedback_id,))
            con.commit()
            return {"ok": True, "deleted": cur.rowcount > 0, "feedback_id": feedback_id}
        finally:
            con.close()

    def format_few_shot_summary(self, *, limit: int = 8) -> str:
        events = self.list_feedback_events(limit=limit)
        if not events:
            return ""
        lines = []
        for ev in events:
            dest = ev.correct_target_host_path or "Unberührt lassen"
            lines.append(
                f"- '{ev.file_name}' ({ev.doc_kind}, {ev.sphere}): FALSCH war '{ev.wrong_target_host_path}' -> "
                f"RICHTIG ist '{dest}'. Grund: {ev.user_reason_de or 'Benutzer-Korrektur'}"
            )
        return "\n".join(lines)

    def get_relevant_few_shot_for_file(self, dossier: FileDossier, file_name: str, *, limit: int = 4) -> list[FeedbackEvent]:
        events = self.list_feedback_events(limit=80)
        return select_relevant_few_shot_feedback(dossier, file_name, events, limit=limit)

    def get_learning_overview(self) -> dict[str, Any]:
        rules = self.list_rules(active_only=False)
        events = self.list_feedback_events(limit=50)
        return {
            "ok": True,
            "counts": {
                "total_rules": len(rules),
                "positive_rules": sum(1 for r in rules if r.rule_kind == "positive_route" and r.active),
                "negative_blocks": sum(1 for r in rules if r.rule_kind == "negative_block" and r.active),
                "label_overrides": sum(1 for r in rules if r.rule_kind == "label_override" and r.active),
                "feedback_events": len(events),
            },
            "rules": [r.to_dict() for r in rules],
            "feedback_events": [e.to_dict() for e in events],
        }
