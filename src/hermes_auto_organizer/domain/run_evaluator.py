"""
Pure Domain Governance for Workflow Acceptance & Post-Run Re-Evaluation.

Implements the KISS 2-mode trust model:
- MANUAL_REVIEW (mandatory default until >= 1 real run is accepted by the user)
- AUTO_SORT     (enabled only after >= 1 accepted run and stable evaluation)

After EVERY run, evaluate_post_run() inspects errors, rollbacks, unclear ratios,
and tree drift; any anomaly automatically downgrades the workflow back to
MANUAL_REVIEW.

Zero I/O, zero framework imports.

Copyright (c) 2026 creatiVision
Licensed under the Apache License, Version 2.0 (the "License").
See LICENSE in the repository root for license information.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Sequence


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class WorkflowMode(str, Enum):
    """Simplified 2-mode KISS control switch."""

    MANUAL_REVIEW = "manual_review"
    AUTO_SORT = "auto_sort"


@dataclass(frozen=True, slots=True)
class WorkflowTrustRecord:
    """Persistent trust & preference state for one drive / root folder."""

    root_host_path: str
    mode: WorkflowMode = WorkflowMode.MANUAL_REVIEW
    accepted_runs_count: int = 0
    known_subfolder_names: tuple[str, ...] = ()
    pinned_host_paths: tuple[str, ...] = ()
    ignored_logic_keys: tuple[str, ...] = ()
    concept_confirmed: bool = False
    last_verdict: str = "awaiting_first_acceptance"
    last_reason_de: str = "Noch kein Lauf akzeptiert — erster Lauf muss manuell geprüft werden."
    updated_at: str = field(default_factory=_utc_iso)

    def to_dict(self) -> dict[str, Any]:
        can_auto, auto_block_reason = can_enable_auto_sort(self)
        return {
            "root_host_path": self.root_host_path,
            "mode": self.mode.value,
            "accepted_runs_count": self.accepted_runs_count,
            "known_subfolder_names": list(self.known_subfolder_names),
            "pinned_host_paths": list(self.pinned_host_paths),
            "ignored_logic_keys": list(self.ignored_logic_keys),
            "concept_confirmed": self.concept_confirmed,
            "last_verdict": self.last_verdict,
            "last_reason_de": self.last_reason_de,
            "can_enable_auto_sort": can_auto,
            "auto_sort_lock_reason_de": auto_block_reason,
            "updated_at": self.updated_at,
        }


@dataclass(frozen=True, slots=True)
class RunEvaluation:
    """Result of automatic post-run evaluation."""

    verdict: str  # "stable" | "drift_review_required" | "paused_after_error_or_rollback"
    reason_de: str
    downgraded_to_manual: bool
    can_enable_auto_sort: bool
    detected_drift_folders: tuple[str, ...] = ()
    unclear_ratio: float = 0.0
    trust_record: WorkflowTrustRecord | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "reason_de": self.reason_de,
            "downgraded_to_manual": self.downgraded_to_manual,
            "can_enable_auto_sort": self.can_enable_auto_sort,
            "detected_drift_folders": list(self.detected_drift_folders),
            "unclear_ratio": round(self.unclear_ratio, 3),
            "trust_record": self.trust_record.to_dict() if self.trust_record else None,
        }


def can_enable_auto_sort(record: WorkflowTrustRecord) -> tuple[bool, str]:
    """Check whether AUTO_SORT may be enabled for this workflow."""
    if record.accepted_runs_count < 1:
        return (
            False,
            "Gesperrt: Mindestens 1 Lauf muss zuerst manuell geprüft und akzeptiert werden.",
        )
    if record.last_verdict == "paused_after_error_or_rollback":
        return (
            False,
            "Gesperrt nach Fehler oder Rollback: Bitte nächsten Lauf erneut manuell prüfen.",
        )
    if record.last_verdict == "drift_review_required":
        return (
            False,
            "Gesperrt wegen Struktur-Drift oder hoher Unklar-Quote: Bitte erst erneut manuell prüfen.",
        )
    return (True, "")


def evaluate_post_run(
    record: WorkflowTrustRecord,
    *,
    executed_count: int,
    failed_count: int,
    unclear_count: int,
    rollback_triggered: bool,
    current_subfolder_names: Sequence[str],
    new_logic_issues_count: int = 0,
    unclear_threshold: float = 0.25,
) -> RunEvaluation:
    """
    Re-evaluate a workflow after EVERY run (or rollback).

    Enforces:
    - Any error or rollback -> immediate downgrade to MANUAL_REVIEW.
    - Tree drift (added/removed subfolders), new KISS logic issues, or high unclear ratio ->
      downgrade to MANUAL_REVIEW for re-verification.
    - Clean run -> increments accepted_runs_count and marks workflow STABLE.
    """
    current_sorted = tuple(sorted(set(current_subfolder_names)))
    prev_set = set(record.known_subfolder_names)
    curr_set = set(current_sorted)
    drift_folders = tuple(sorted(prev_set ^ curr_set)) if record.accepted_runs_count >= 1 and prev_set else ()

    total_considered = executed_count + unclear_count
    unclear_ratio = (unclear_count / total_considered) if total_considered > 0 else 0.0

    # Case 1: Rollback or execution errors -> hard pause / downgrade
    if rollback_triggered or failed_count > 0:
        reason = (
            "Rollback wurde ausgelöst — Workflow sicherheitshalber auf 'Manuell prüfen' zurückgesetzt."
            if rollback_triggered
            else f"{failed_count} Fehler bei der Ausführung — Workflow auf 'Manuell prüfen' zurückgesetzt."
        )
        updated = WorkflowTrustRecord(
            root_host_path=record.root_host_path,
            mode=WorkflowMode.MANUAL_REVIEW,
            accepted_runs_count=record.accepted_runs_count,
            known_subfolder_names=current_sorted or record.known_subfolder_names,
            pinned_host_paths=record.pinned_host_paths,
            ignored_logic_keys=record.ignored_logic_keys,
            concept_confirmed=record.concept_confirmed,
            last_verdict="paused_after_error_or_rollback",
            last_reason_de=reason,
        )
        return RunEvaluation(
            verdict=updated.last_verdict,
            reason_de=reason,
            downgraded_to_manual=record.mode == WorkflowMode.AUTO_SORT,
            can_enable_auto_sort=False,
            detected_drift_folders=drift_folders,
            unclear_ratio=unclear_ratio,
            trust_record=updated,
        )

    # Case 2: Drift, new structural logic issues, or high unclear ratio -> review required
    drift_reasons: list[str] = []
    if drift_folders:
        drift_reasons.append(f"Ordnerstruktur verändert ({', '.join(drift_folders[:4])})")
    if new_logic_issues_count > 0:
        drift_reasons.append(f"{new_logic_issues_count} offene(r) KISS-Logik-Hinweis(e)")
    if total_considered >= 4 and unclear_ratio >= unclear_threshold:
        drift_reasons.append(f"Hoher Anteil unklarer Dateien ({int(round(unclear_ratio * 100))}%)")

    if drift_reasons:
        reason = "Neu-Evaluierung nötig (" + "; ".join(drift_reasons) + ") — Modus auf 'Manuell prüfen' gesetzt."
        updated = WorkflowTrustRecord(
            root_host_path=record.root_host_path,
            mode=WorkflowMode.MANUAL_REVIEW,
            accepted_runs_count=record.accepted_runs_count + (1 if executed_count > 0 else 0),
            known_subfolder_names=current_sorted,
            pinned_host_paths=record.pinned_host_paths,
            ignored_logic_keys=record.ignored_logic_keys,
            concept_confirmed=record.concept_confirmed,
            last_verdict="drift_review_required",
            last_reason_de=reason,
        )
        return RunEvaluation(
            verdict=updated.last_verdict,
            reason_de=reason,
            downgraded_to_manual=record.mode == WorkflowMode.AUTO_SORT,
            can_enable_auto_sort=False,
            detected_drift_folders=drift_folders,
            unclear_ratio=unclear_ratio,
            trust_record=updated,
        )

    # Case 3: Clean, stable run
    new_accepted = record.accepted_runs_count + (1 if executed_count > 0 else 0)
    if new_accepted >= 1:
        reason = (
            f"Lauf #{new_accepted} stabil abgeschlossen ({executed_count} Dateien verifiziert). "
            "Auto-Sort (≥90%) ist freigeschaltet."
        )
        verdict = "stable"
    else:
        reason = "Keine Dateien verschoben — mindestens 1 akzeptierter Lauf für Auto-Sort erforderlich."
        verdict = record.last_verdict

    updated = WorkflowTrustRecord(
        root_host_path=record.root_host_path,
        mode=record.mode,
        accepted_runs_count=new_accepted,
        known_subfolder_names=current_sorted,
        pinned_host_paths=record.pinned_host_paths,
        ignored_logic_keys=record.ignored_logic_keys,
        concept_confirmed=record.concept_confirmed or new_accepted >= 1,
        last_verdict=verdict,
        last_reason_de=reason,
    )
    can_auto, _ = can_enable_auto_sort(updated)
    return RunEvaluation(
        verdict=verdict,
        reason_de=reason,
        downgraded_to_manual=False,
        can_enable_auto_sort=can_auto,
        detected_drift_folders=(),
        unclear_ratio=unclear_ratio,
        trust_record=updated,
    )
