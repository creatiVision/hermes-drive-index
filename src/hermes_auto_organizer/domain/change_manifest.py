"""
Pure Domain Models for Transparent File Organization Plans (ChangeManifest)
and Human-Readable Per-Drive Live Sorting Concepts (DriveConceptSummary).

Zero I/O, zero framework imports.

Copyright (c) 2026 creatiVision
Licensed under the Apache License, Version 2.0 (the "License").
See LICENSE in the repository root for license information.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4

from hermes_auto_organizer.domain.structure_logic import StructureLogicIssue


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class ConfidenceTier(str, Enum):
    """Human-readable certainty bucket for a planned file action."""

    HIGH = "high"        # >= 0.90
    REVIEW = "review"    # 0.60 .. 0.89
    UNCLEAR = "unclear"  # < 0.60

    @classmethod
    def from_score(cls, confidence: float) -> ConfidenceTier:
        if confidence >= 0.90:
            return cls.HIGH
        if confidence >= 0.60:
            return cls.REVIEW
        return cls.UNCLEAR


@dataclass(frozen=True, slots=True)
class PlannedFileAction:
    """Single transparent file action with full host paths and selection state."""

    action_id: str
    action_type: str  # "MOVE" | "RENAME" | "FLATTEN_DIR" | "TRASH_EMPTY_DIR" | "LEAVE_UNCLEAR"
    file_name: str
    source_host_path: str
    target_host_path: str
    source_container_path: str
    target_container_path: str
    size_bytes: int
    confidence: float
    tier: ConfidenceTier
    reason_de: str
    badges: tuple[str, ...] = ()
    selected_by_default: bool = True
    is_pinned: bool = False
    is_structure_fix: bool = False
    dossier: dict[str, Any] | None = None

    def to_public_dict(self) -> dict[str, Any]:
        """Serialize for UI/API using full host-system paths only (never container paths)."""
        out: dict[str, Any] = {
            "action_id": self.action_id,
            "action_type": self.action_type,
            "file_name": self.file_name,
            "source_host_path": self.source_host_path,
            "target_host_path": self.target_host_path,
            "size_bytes": self.size_bytes,
            "confidence": round(self.confidence, 3),
            "tier": self.tier.value,
            "reason_de": self.reason_de,
            "badges": list(self.badges),
            "selected_by_default": self.selected_by_default,
            "is_pinned": self.is_pinned,
            "is_structure_fix": self.is_structure_fix,
        }
        if self.dossier is not None:
            out["dossier"] = self.dossier
        return out


@dataclass(frozen=True, slots=True)
class TargetFolderGroup:
    """Expandable group of planned file actions targeting one host directory."""

    group_id: str
    target_host_dir: str
    actions: tuple[PlannedFileAction, ...]

    @property
    def total_files(self) -> int:
        return len(self.actions)

    @property
    def default_selected_count(self) -> int:
        return sum(1 for a in self.actions if a.selected_by_default)

    @property
    def total_bytes(self) -> int:
        return sum(a.size_bytes for a in self.actions)

    def to_dict(self) -> dict[str, Any]:
        return {
            "group_id": self.group_id,
            "target_host_dir": self.target_host_dir,
            "total_files": self.total_files,
            "default_selected_count": self.default_selected_count,
            "total_bytes": self.total_bytes,
            "actions": [a.to_public_dict() for a in self.actions],
        }


@dataclass(frozen=True, slots=True)
class DriveConceptSummary:
    """Human-readable summary of the live sorting concept detected for a specific drive/root."""

    drive_host_path: str
    headline_de: str
    detected_structure_de: str
    active_sorting_rules_de: tuple[str, ...]
    sync_and_health_summary_de: str
    max_depth_detected: int = 0
    top_level_folders: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "drive_host_path": self.drive_host_path,
            "headline_de": self.headline_de,
            "detected_structure_de": self.detected_structure_de,
            "active_sorting_rules_de": list(self.active_sorting_rules_de),
            "sync_and_health_summary_de": self.sync_and_health_summary_de,
            "max_depth_detected": self.max_depth_detected,
            "top_level_folders": list(self.top_level_folders),
        }


@dataclass(frozen=True, slots=True)
class ChangeManifest:
    """Complete, inspectable, user-approvable plan for one folder/drive evaluation."""

    root_host_path: str
    tree_mode: str  # "EXISTING_TREE_INBOX" | "FLAT_DUMPZONE"
    concept_summary: DriveConceptSummary
    profile_summary: dict[str, Any]
    logic_issues: tuple[StructureLogicIssue, ...] = ()
    groups: tuple[TargetFolderGroup, ...] = ()
    unclear_actions: tuple[PlannedFileAction, ...] = ()
    pinned_paths: tuple[str, ...] = ()
    available_target_dirs: tuple[str, ...] = ()
    manifest_id: str = field(default_factory=lambda: str(uuid4()))
    created_at: str = field(default_factory=_utc_iso)

    def all_actions(self) -> list[PlannedFileAction]:
        items: list[PlannedFileAction] = []
        for g in self.groups:
            items.extend(g.actions)
        items.extend(self.unclear_actions)
        return items

    def summary_counts(self) -> dict[str, int]:
        planned = [a for g in self.groups for a in g.actions]
        high = sum(1 for a in planned if a.tier == ConfidenceTier.HIGH)
        review = sum(1 for a in planned if a.tier == ConfidenceTier.REVIEW)
        default_selected = sum(1 for a in planned if a.selected_by_default)
        return {
            "total_planned_actions": len(planned),
            "default_selected_count": default_selected,
            "high_confidence_count": high,
            "review_confidence_count": review,
            "unclear_count": len(self.unclear_actions),
            "pinned_count": len(self.pinned_paths),
            "logic_issues_count": len(self.logic_issues),
            "groups_count": len(self.groups),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "manifest_id": self.manifest_id,
            "created_at": self.created_at,
            "root_host_path": self.root_host_path,
            "tree_mode": self.tree_mode,
            "concept_summary": self.concept_summary.to_dict(),
            "profile_summary": dict(self.profile_summary),
            "counts": self.summary_counts(),
            "logic_issues": [i.to_dict() for i in self.logic_issues],
            "groups": [g.to_dict() for g in self.groups],
            "unclear_actions": [a.to_public_dict() for a in self.unclear_actions],
            "pinned_paths": list(self.pinned_paths),
            "available_target_dirs": list(self.available_target_dirs),
        }

    def to_markdown(self) -> str:
        """Render a complete, human-readable Markdown plan with full host paths."""
        counts = self.summary_counts()
        lines: list[str] = [
            f"# Sortierplan für `{self.root_host_path}`",
            "",
            f"**Modus:** `{self.tree_mode}` | **Manifest-ID:** `{self.manifest_id}`",
            f"**Zusammenfassung:** {counts['default_selected_count']} vorausgewählt · "
            f"{counts['high_confidence_count']} sicher (≥90%) · "
            f"{counts['review_confidence_count']} prüfen · "
            f"{counts['unclear_count']} unklar (unberührt) · "
            f"{counts['logic_issues_count']} KISS-Logik-Hinweise",
            "",
            "## Live-Sortierkonzept dieses Laufwerks",
            f"- **{self.concept_summary.headline_de}**",
            f"- {self.concept_summary.detected_structure_de}",
        ]
        for rule_line in self.concept_summary.active_sorting_rules_de:
            lines.append(f"  - {rule_line}")
        lines.append(f"- {self.concept_summary.sync_and_health_summary_de}")

        if self.logic_issues:
            lines.extend(["", "## Vorab-Logik-Check (KISS)"])
            for issue in self.logic_issues:
                lines.append(f"- **{issue.title_de}**: {issue.explanation_de}")
                for p in issue.affected_host_paths:
                    lines.append(f"  - Pfad: `{p}`")
                lines.append(f"  - Empfehlung: {issue.kiss_advice_de}")

        lines.extend(["", "## Geplante Datei-Aktionen (komplette Host-Pfade)"])
        if not self.groups:
            lines.append("- Keine Verschiebungen vorgeschlagen.")
        for group in self.groups:
            lines.append("")
            lines.append(f"### Zielordner: `{group.target_host_dir}` ({group.total_files} Dateien)")
            for act in group.actions:
                mark = "x" if act.selected_by_default else " "
                pct = int(round(act.confidence * 100))
                badges_str = f" [{' · '.join(act.badges)}]" if act.badges else ""
                lines.append(
                    f"- [{mark}] **{act.file_name}** ({pct}% · {act.action_type}){badges_str}"
                )
                lines.append(f"  - Von: `{act.source_host_path}`")
                lines.append(f"  - Nach: `{act.target_host_path}`")
                lines.append(f"  - Grund: {act.reason_de}")

        if self.unclear_actions:
            lines.extend(["", "## Unklare Dateien (bleiben unberührt)"])
            for act in self.unclear_actions:
                lines.append(f"- [ ] `{act.source_host_path}` — {act.reason_de}")

        return "\n".join(lines)
