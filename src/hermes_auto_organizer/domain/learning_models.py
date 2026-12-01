"""
Pure Domain Models & Deterministic Evaluator for Continuous Learning (Zero I/O).

Captures user corrections ("👎 Falsch / Korrigieren") in three transparent layers:
1. Positive Routing Rules  — deterministic target folder assignment for matching dossiers/patterns
2. Negative Block Rules    — "🚫 Nie wieder" hard blocks preventing specific kinds/spheres/patterns
                             from ever being proposed for a target drive or subtree
3. Label Override Rules    — learned corrections to GTD state / LifeSphere / DocumentKind
4. Few-Shot Feedback Ledger — concrete historical examples injected into LLM triage prompts

Copyright (c) 2026 creatiVision
Licensed under the Apache License, Version 2.0 (the "License").
See LICENSE in the repository root for license information.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
import fnmatch
from typing import Any, Sequence

from hermes_auto_organizer.domain.file_dossier import (
    DocumentKind,
    FileDossier,
    GtdState,
    LifeSphere,
    parse_enum_safe,
)
from hermes_auto_organizer.domain.folder_intent import FilingConstitution


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True, slots=True)
class LearnedRule:
    """User-taught deterministic rule (positive route, negative block, or label override)."""

    rule_id: str
    rule_kind: str  # "positive_route" | "negative_block" | "label_override"
    match_doc_kind: str = ""        # optional DocumentKind value
    match_sphere: str = ""          # optional LifeSphere value
    match_entity_tag: str = ""      # optional @Entity substring
    match_filename_glob: str = ""   # optional glob, e.g. "openrouter_activity*"
    match_keyword: str = ""         # optional content keyword
    target_host_path: str = ""      # destination folder (for positive_route) or blocked prefix (for negative_block)
    override_gtd_state: str = ""
    override_sphere: str = ""
    override_doc_kind: str = ""
    reason_de: str = ""
    hit_count: int = 0
    active: bool = True
    created_at: str = field(default_factory=_utc_iso)

    def matches_file(self, dossier: FileDossier, file_name: str) -> bool:
        if not self.active:
            return False

        has_any_criterion = bool(
            self.match_doc_kind
            or self.match_sphere
            or self.match_entity_tag
            or self.match_filename_glob
            or self.match_keyword
        )
        if not has_any_criterion:
            return False

        if self.match_doc_kind and dossier.doc_kind.value != self.match_doc_kind:
            return False
        if self.match_sphere and dossier.sphere.value != self.match_sphere:
            return False
        if self.match_entity_tag:
            needle = self.match_entity_tag.lstrip("@").strip().lower()
            hay = f"{dossier.entity_tag} {dossier.summary_de} {file_name}".lower()
            if needle and needle not in hay:
                return False
        if self.match_filename_glob:
            pat = self.match_filename_glob.strip().lower()
            if not fnmatch.fnmatch(file_name.lower(), pat):
                return False
        if self.match_keyword:
            kw = self.match_keyword.strip().lower()
            hay = f"{file_name} {dossier.summary_de} {' '.join(dossier.keywords)}".lower()
            if kw and kw not in hay:
                return False
        return True

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "rule_kind": self.rule_kind,
            "match_doc_kind": self.match_doc_kind,
            "match_sphere": self.match_sphere,
            "match_entity_tag": self.match_entity_tag,
            "match_filename_glob": self.match_filename_glob,
            "match_keyword": self.match_keyword,
            "target_host_path": self.target_host_path,
            "override_gtd_state": self.override_gtd_state,
            "override_sphere": self.override_sphere,
            "override_doc_kind": self.override_doc_kind,
            "reason_de": self.reason_de,
            "hit_count": self.hit_count,
            "active": self.active,
            "created_at": self.created_at,
        }


@dataclass(frozen=True, slots=True)
class FeedbackEvent:
    """Recorded user correction used for auditability and Few-Shot LLM context."""

    feedback_id: str
    file_name: str
    content_sha256: str
    dossier_summary_de: str
    doc_kind: str
    sphere: str
    entity_tag: str
    wrong_target_host_path: str
    correct_target_host_path: str  # "" or "LEAVE_IN_PLACE" if file should stay untouched
    user_reason_de: str
    created_at: str = field(default_factory=_utc_iso)

    def to_dict(self) -> dict[str, Any]:
        return {
            "feedback_id": self.feedback_id,
            "file_name": self.file_name,
            "content_sha256": self.content_sha256,
            "dossier_summary_de": self.dossier_summary_de,
            "doc_kind": self.doc_kind,
            "sphere": self.sphere,
            "entity_tag": self.entity_tag,
            "wrong_target_host_path": self.wrong_target_host_path,
            "correct_target_host_path": self.correct_target_host_path,
            "user_reason_de": self.user_reason_de,
            "created_at": self.created_at,
        }


def apply_learned_label_overrides(
    dossier: FileDossier,
    file_name: str,
    rules: Sequence[LearnedRule],
) -> tuple[FileDossier, list[str]]:
    """Apply any user-learned GTD / Sphere / DocKind overrides before routing."""
    updated = dossier
    matched_ids: list[str] = []
    for r in rules:
        if r.rule_kind != "label_override" or not r.matches_file(updated, file_name):
            continue
        matched_ids.append(r.rule_id)
        new_gtd = parse_enum_safe(GtdState, r.override_gtd_state, updated.gtd_state) if r.override_gtd_state else updated.gtd_state
        new_sph = parse_enum_safe(LifeSphere, r.override_sphere, updated.sphere) if r.override_sphere else updated.sphere
        new_knd = parse_enum_safe(DocumentKind, r.override_doc_kind, updated.doc_kind) if r.override_doc_kind else updated.doc_kind
        updated = replace(updated, gtd_state=new_gtd, sphere=new_sph, doc_kind=new_knd, understood=True)
    return updated, matched_ids


def evaluate_learned_routing_rules(
    dossier: FileDossier,
    file_name: str,
    rules: Sequence[LearnedRule],
) -> tuple[LearnedRule | None, list[str], list[str]]:
    """
    Evaluate deterministic routing rules in strict order:
    Returns (winning_positive_rule | None, blocked_path_prefixes, matched_rule_ids).
    Negative blocks ALWAYS win over positive rules if they block the same destination prefix!
    """
    blocked_prefixes: list[str] = []
    matched_ids: list[str] = []

    for r in rules:
        if r.rule_kind == "negative_block" and r.target_host_path and r.matches_file(dossier, file_name):
            blocked_prefixes.append(r.target_host_path.rstrip("/"))
            matched_ids.append(r.rule_id)

    winning_pos: LearnedRule | None = None
    for r in rules:
        if r.rule_kind == "positive_route" and r.target_host_path and r.matches_file(dossier, file_name):
            cand = r.target_host_path.rstrip("/")
            if any(cand == bp or cand.startswith(bp + "/") for bp in blocked_prefixes):
                continue
            winning_pos = r
            matched_ids.append(r.rule_id)
            break

    return winning_pos, blocked_prefixes, matched_ids


def is_target_blocked_by_prefix(target_host_path: str, blocked_prefixes: Sequence[str]) -> bool:
    clean = target_host_path.rstrip("/")
    return any(clean == bp or clean.startswith(bp + "/") for bp in blocked_prefixes if bp)


def select_relevant_few_shot_feedback(
    dossier: FileDossier,
    file_name: str,
    events: Sequence[FeedbackEvent],
    *,
    limit: int = 5,
) -> list[FeedbackEvent]:
    """Select the top-K most relevant past user corrections for LLM Few-Shot prompting."""
    file_tokens = FilingConstitution.extract_semantic_tokens(
        [file_name, dossier.summary_de, dossier.entity_tag, *dossier.keywords]
    )
    scored: list[tuple[float, FeedbackEvent]] = []
    for ev in events:
        score = 0.0
        if ev.doc_kind and ev.doc_kind == dossier.doc_kind.value:
            score += 2.0
        if ev.sphere and ev.sphere == dossier.sphere.value:
            score += 1.5
        if ev.entity_tag and dossier.entity_tag and ev.entity_tag.lower() == dossier.entity_tag.lower():
            score += 3.0
        ev_tokens = FilingConstitution.extract_semantic_tokens(
            [ev.file_name, ev.dossier_summary_de, ev.entity_tag, ev.user_reason_de]
        )
        overlap = len(file_tokens & ev_tokens)
        score += min(3.0, overlap * 0.8)
        if score > 0:
            scored.append((score, ev))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [ev for _, ev in scored[:limit]]
