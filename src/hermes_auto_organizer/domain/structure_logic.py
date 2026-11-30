"""
Pre-Sort KISS Structure Logic Checker (Pure Domain).

Inspects a profiled directory tree (FolderProfile) BEFORE files are routed into it
and detects anti-KISS structural issues:
1. REDUNDANT_SIBLINGS      - Synonym/duplicate sibling folders (e.g. Rechnungen vs Invoices)
2. SINGLE_CHILD_CHAIN      - Empty wrapper folders ("Russian doll" chains or A/A repetition)
3. EXCESSIVE_DEPTH         - Nesting deeper than recommended KISS limit (default: > 4)
4. MIXED_SORT_AXES         - Orthogonal sort axes mixed at one level (years + topics + file types)
5. EMPTY_OR_MICRO_FOLDERS  - Empty subfolders or excessive 1-file micro-folder fragmentation

Zero I/O, zero framework imports.

Copyright (c) 2026 creatiVision
Licensed under the Apache License, Version 2.0 (the "License").
See LICENSE in the repository root for license information.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from enum import Enum
import re
from typing import Any, Callable, Iterable, Sequence

from hermes_auto_organizer.domain.profiler_models import FolderProfile

_SYSTEM_SKIP_FOLDERS: frozenset[str] = frozenset(
    {
        ".git",
        ".stfolder",
        ".stversions",
        ".hermes_trash",
        ".trash",
        "lost+found",
        "$recycle.bin",
        "system volume information",
        "node_modules",
        "__pycache__",
        ".venv",
        "venv",
    }
)

_SYNONYM_GROUPS: tuple[frozenset[str], ...] = (
    frozenset({"rechnung", "rechnungen", "invoice", "invoices", "beleg", "belege", "faktura"}),
    frozenset({"steuer", "steuern", "tax", "taxes", "finanzamt"}),
    frozenset({"vertrag", "vertraege", "contract", "contracts", "police", "policen"}),
    frozenset({"archiv", "archive", "alt", "old", "backup", "backups", "sicherung", "sicherungen"}),
    frozenset({"projekt", "projekte", "project", "projects"}),
    frozenset({"bild", "bilder", "foto", "fotos", "photo", "photos", "image", "images"}),
    frozenset({"dokument", "dokumente", "document", "documents", "doc", "docs", "unterlagen"}),
    frozenset({"eingangsrechnung", "eingangsrechnungen", "incoming", "eingang"}),
    frozenset({"ausgangsrechnung", "ausgangsrechnungen", "outgoing", "ausgang"}),
)

_CANONICAL_SYNONYM: dict[str, str] = {}
for _idx, _group in enumerate(_SYNONYM_GROUPS):
    _anchor = sorted(_group)[0]
    for _word in _group:
        _CANONICAL_SYNONYM[_word] = f"syn_{_idx}_{_anchor}"

_TYPE_FOLDER_TOKENS: frozenset[str] = frozenset(
    {
        "pdf",
        "pdfs",
        "doc",
        "docs",
        "docx",
        "xls",
        "xlsx",
        "csv",
        "scan",
        "scans",
        "jpg",
        "jpeg",
        "png",
        "svg",
        "mp4",
        "mp3",
        "zip",
        "tar",
        "bilder",
        "fotos",
        "videos",
        "audio",
        "musik",
        "music",
        "images",
        "photos",
        "spreadsheets",
        "presentations",
        "archives",
        "installers",
    }
)

_RE_YEAR_ONLY = re.compile(r"^(19\d{2}|20\d{2})$")
_RE_LEADING_INDEX = re.compile(r"^\d{1,3}[_\-\s.]+")
_RE_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_RE_SUFFIX_NOISE = re.compile(r"(?:^|[_\-\s])(neu|new|alt|old|v\d+|final|copy|kopie|bak)$", re.IGNORECASE)


def _fold_umlauts(text: str) -> str:
    return (
        text.lower()
        .replace("ä", "ae")
        .replace("ö", "oe")
        .replace("ü", "ue")
        .replace("ß", "ss")
    )


def _normalize_tokens(folder_name: str) -> tuple[str, ...]:
    folded = _fold_umlauts(folder_name.strip())
    folded = _RE_LEADING_INDEX.sub("", folded)
    folded = _RE_SUFFIX_NOISE.sub("", folded)
    raw_tokens = [t for t in _RE_NON_ALNUM.split(folded) if t]
    canonical: list[str] = []
    for tok in raw_tokens:
        canonical.append(_CANONICAL_SYNONYM.get(tok, tok))
    return tuple(sorted(set(canonical)))


def _canonical_name_key(folder_name: str) -> str:
    tokens = _normalize_tokens(folder_name)
    return "|".join(tokens)


def _is_system_folder(name: str) -> bool:
    low = name.strip().lower()
    return low in _SYSTEM_SKIP_FOLDERS or low.startswith(".")


class LogicIssueType(str, Enum):
    """Anti-KISS structural patterns detected before file sorting."""

    REDUNDANT_SIBLINGS = "REDUNDANT_SIBLINGS"
    SINGLE_CHILD_CHAIN = "SINGLE_CHILD_CHAIN"
    EXCESSIVE_DEPTH = "EXCESSIVE_DEPTH"
    MIXED_SORT_AXES = "MIXED_SORT_AXES"
    EMPTY_OR_MICRO_FOLDERS = "EMPTY_OR_MICRO_FOLDERS"
    CROSS_DRIVE_DUPLICATE_FOLDER = "CROSS_DRIVE_DUPLICATE_FOLDER"
    SYMLINK_SHORTCUT = "SYMLINK_SHORTCUT"
    SYNC_POLICY_MISMATCH = "SYNC_POLICY_MISMATCH"


@dataclass(frozen=True, slots=True)
class SuggestedStructureFix:
    """Optional, non-destructive KISS fix a user may opt to include in the plan."""

    fix_type: str  # "merge_folders" | "flatten_chain" | "remove_empty" | "manual_review"
    source_host_path: str
    target_host_path: str | None
    label_de: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "fix_type": self.fix_type,
            "source_host_path": self.source_host_path,
            "target_host_path": self.target_host_path,
            "label_de": self.label_de,
        }


@dataclass(frozen=True, slots=True)
class StructureLogicIssue:
    """Single structural logic warning surfaced before sorting."""

    issue_key: str
    issue_type: LogicIssueType
    severity: str  # "warning" | "info"
    affected_host_paths: tuple[str, ...]
    title_de: str
    explanation_de: str
    kiss_advice_de: str
    suggested_fix: SuggestedStructureFix | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "issue_key": self.issue_key,
            "issue_type": self.issue_type.value,
            "severity": self.severity,
            "affected_host_paths": list(self.affected_host_paths),
            "title_de": self.title_de,
            "explanation_de": self.explanation_de,
            "kiss_advice_de": self.kiss_advice_de,
            "suggested_fix": self.suggested_fix.to_dict() if self.suggested_fix else None,
        }


class StructureLogicChecker:
    """Evaluates a FolderProfile against 5 KISS structural sanity rules."""

    @classmethod
    def analyze(
        cls,
        profile: FolderProfile,
        *,
        ignored_keys: Iterable[str] = (),
        max_recommended_depth: int = 4,
        max_issues: int = 30,
        path_mapper: Callable[[str], str] | None = None,
    ) -> list[StructureLogicIssue]:
        """Return all active (non-ignored) KISS logic issues for a profiled tree (warnings prioritized)."""
        ignored = set(ignored_keys)
        to_host = path_mapper or (lambda p: p)
        raw_issues: list[StructureLogicIssue] = []

        cls._walk(
            node=profile,
            root_depth=profile.depth,
            max_recommended_depth=max_recommended_depth,
            to_host=to_host,
            issues=raw_issues,
            depth_reported_under=False,
        )

        # Deduplicate by issue_key, drop user-ignored issues, prioritize warnings over info
        seen: set[str] = set()
        result: list[StructureLogicIssue] = []
        for issue in raw_issues:
            if issue.issue_key in ignored or issue.issue_key in seen:
                continue
            seen.add(issue.issue_key)
            result.append(issue)

        severity_order = {"warning": 0, "info": 1}
        result.sort(key=lambda i: (severity_order.get(i.severity, 9), i.issue_type.value))
        return result[:max_issues] if max_issues > 0 else result

    @classmethod
    def analyze_global_map(
        cls,
        drives: Sequence[Any],
        *,
        ignored_keys: Iterable[str] = (),
        max_issues: int = 30,
    ) -> list[StructureLogicIssue]:
        """
        Generic Cross-Drive & Level-1/Level-2 KISS logic audit across ALL discovered drives.
        Zero hardcoded folder names: compares normalized semantic tokens across drives.
        """
        ignored = set(ignored_keys)
        raw_issues: list[StructureLogicIssue] = []

        # 1. Collect Level-1 (and empty-twin) folders across all non-protected drives
        by_canonical_key: dict[str, list[tuple[Any, Any]]] = defaultdict(list)
        for drv in drives:
            if getattr(drv, "role", None) and getattr(drv.role, "value", "") == "protected":
                continue

            # Surface symlinks found at drive root (never follow recursively)
            for sym_path in getattr(drv, "symlink_entries", ()) or ():
                issue_key = f"{LogicIssueType.SYMLINK_SHORTCUT.value}:{sym_path}"
                raw_issues.append(
                    StructureLogicIssue(
                        issue_key=issue_key,
                        issue_type=LogicIssueType.SYMLINK_SHORTCUT,
                        severity="info",
                        affected_host_paths=(sym_path,),
                        title_de=f"Symlink / Verknüpfung erkannt: {sym_path.rsplit('/', 1)[-1]}",
                        explanation_de=(
                            f"'{sym_path}' ist ein symbolischer Link (Verknüpfung). "
                            "Er wird beim Sortieren strikt nicht rekursiv verfolgt, um Schleifen zu vermeiden."
                        ),
                        kiss_advice_de="Prüfen, ob diese Verknüpfung noch benötigt wird oder auf einen echten Zielordner konsolidiert werden kann.",
                    )
                )

            # Level-1 same-drive empty/filled twin detection (independent of numeric prefixes like 6_ vs 10_)
            l1_sigs = [s for s in getattr(drv, "level1_signatures", ()) if not s.is_symlink and not _is_system_folder(s.name)]
            same_drive_buckets: dict[str, list[Any]] = defaultdict(list)
            for sig in l1_sigs:
                key = _canonical_name_key(sig.name)
                if not key or len(key) < 3:
                    continue
                same_drive_buckets[key].append(sig)
                by_canonical_key[key].append((drv, sig))

            for key, grp in same_drive_buckets.items():
                if len(grp) < 2:
                    continue
                ordered = sorted(grp, key=lambda s: (-s.file_count, s.name.lower()))
                primary, secondary = ordered[0], ordered[1]
                paths = tuple(s.host_path for s in ordered)
                issue_key = f"{LogicIssueType.REDUNDANT_SIBLINGS.value}:{'||'.join(sorted(paths))}"
                empty_note = " (der zweite Ordner ist komplett leer!)" if secondary.is_empty else ""
                raw_issues.append(
                    StructureLogicIssue(
                        issue_key=issue_key,
                        issue_type=LogicIssueType.REDUNDANT_SIBLINGS,
                        severity="warning",
                        affected_host_paths=paths,
                        title_de=f"Doppelter Ebene-1-Ordner auf '{drv.label}': '{primary.name}' ↔ '{secondary.name}'",
                        explanation_de=(
                            f"Auf demselben Laufwerk existieren konkurrierende Ordner für dasselbe Thema{empty_note}."
                        ),
                        kiss_advice_de=(
                            f"Leeren Zwilling '{secondary.host_path}' entfernen"
                            if secondary.is_empty
                            else f"'{secondary.host_path}' mit '{primary.host_path}' zusammenführen."
                        ),
                        suggested_fix=SuggestedStructureFix(
                            fix_type="remove_empty" if secondary.is_empty else "merge_folders",
                            source_host_path=secondary.host_path,
                            target_host_path=None if secondary.is_empty else primary.host_path,
                            label_de=(
                                f"Leeren Ordner '{secondary.name}' entfernen"
                                if secondary.is_empty
                                else f"'{secondary.name}' nach '{primary.name}' zusammenführen"
                            ),
                        ),
                    )
                )

        # 2. Cross-Drive duplicate folders (same normalized topic on >= 2 different drives!)
        for key, pairs in by_canonical_key.items():
            unique_drives = {drv.host_path for drv, _ in pairs}
            if len(unique_drives) < 2:
                continue
            # Prefer TARGET_DRIVE with highest file count as canonical primary
            ordered_pairs = sorted(
                pairs,
                key=lambda item: (
                    0 if getattr(item[0].role, "value", "") == "target_drive" else 1,
                    -item[1].file_count,
                    item[1].host_path,
                ),
            )
            primary_drv, primary_sig = ordered_pairs[0]
            secondary_drv, secondary_sig = ordered_pairs[1]
            paths = tuple(sig.host_path for _, sig in ordered_pairs)
            issue_key = f"{LogicIssueType.CROSS_DRIVE_DUPLICATE_FOLDER.value}:{'||'.join(sorted(paths))}"
            raw_issues.append(
                StructureLogicIssue(
                    issue_key=issue_key,
                    issue_type=LogicIssueType.CROSS_DRIVE_DUPLICATE_FOLDER,
                    severity="warning",
                    affected_host_paths=paths,
                    title_de=f"Laufwerksübergreifende Dopplung: '{primary_sig.name}' auf {len(unique_drives)} Laufwerken",
                    explanation_de=(
                        f"Dasselbe Thema existiert sowohl auf '{primary_drv.label}' ({primary_sig.host_path}) "
                        f"als auch auf '{secondary_drv.label}' ({secondary_sig.host_path})."
                    ),
                    kiss_advice_de=(
                        f"Bestand aus '{secondary_sig.host_path}' auf das Hauptziel '{primary_sig.host_path}' konsolidieren."
                    ),
                    suggested_fix=SuggestedStructureFix(
                        fix_type="merge_folders",
                        source_host_path=secondary_sig.host_path,
                        target_host_path=primary_sig.host_path,
                        label_de=f"'{secondary_sig.name}' nach '{primary_drv.label}' konsolidieren",
                    ),
                )
            )

        seen: set[str] = set()
        result: list[StructureLogicIssue] = []
        for issue in raw_issues:
            if issue.issue_key in ignored or issue.issue_key in seen:
                continue
            seen.add(issue.issue_key)
            result.append(issue)

        severity_order = {"warning": 0, "info": 1}
        result.sort(key=lambda i: (severity_order.get(i.severity, 9), i.issue_type.value))
        return result[:max_issues] if max_issues > 0 else result

    @classmethod
    def _walk(
        cls,
        *,
        node: FolderProfile,
        root_depth: int,
        max_recommended_depth: int,
        to_host: Callable[[str], str],
        issues: list[StructureLogicIssue],
        depth_reported_under: bool,
    ) -> None:
        if node.depth > root_depth and _is_system_folder(node.name):
            return

        rel_depth = node.depth - root_depth
        valid_children = [c for c in node.subfolders if not _is_system_folder(c.name)]

        # 3. EXCESSIVE_DEPTH: report once at the topmost breaching subtree to prevent noise
        now_depth_reported = depth_reported_under
        if rel_depth > max_recommended_depth and not depth_reported_under:
            host_path = to_host(node.path)
            deepest = cls._max_subtree_depth(node) - root_depth
            issue_key = f"{LogicIssueType.EXCESSIVE_DEPTH.value}:{host_path}"
            issues.append(
                StructureLogicIssue(
                    issue_key=issue_key,
                    issue_type=LogicIssueType.EXCESSIVE_DEPTH,
                    severity="warning",
                    affected_host_paths=(host_path,),
                    title_de=f"Zu tiefe Verschachtelung ({deepest} Ebenen > KISS-Limit {max_recommended_depth})",
                    explanation_de=(
                        f"Der Teilbaum ab '{host_path}' liegt {rel_depth} Ebenen tief "
                        f"(bis Ebene {deepest}). Tiefe Hierarchien machen Dateien schwer auffindbar."
                    ),
                    kiss_advice_de=(
                        f"Nach dem KISS-Prinzip möglichst maximal {max_recommended_depth} Ebenen "
                        "verwenden und unnötige Zwischenordner abflachen."
                    ),
                    suggested_fix=SuggestedStructureFix(
                        fix_type="manual_review",
                        source_host_path=host_path,
                        target_host_path=None,
                        label_de="Struktur prüfen & abflachen",
                    ),
                )
            )
            now_depth_reported = True

        # 2. SINGLE_CHILD_CHAIN ("Russian Doll" / A -> A repetition)
        if rel_depth >= 1 and node.direct_files_count == 0 and len(valid_children) == 1:
            only_child = valid_children[0]
            chain_tail, chain_len = cls._follow_single_child_chain(node)
            repeats_name = cls._names_overlap(node.name, only_child.name)
            if chain_len >= 2 or repeats_name:
                host_node = to_host(node.path)
                host_tail = to_host(chain_tail.path)
                issue_key = f"{LogicIssueType.SINGLE_CHILD_CHAIN.value}:{host_node}"
                reason_extra = (
                    f"und wiederholt den Ordnernamen ('{node.name}' → '{only_child.name}')"
                    if repeats_name
                    else f"mit {chain_len} verschachtelten Einzelkind-Ebenen ohne eigene Dateien"
                )
                issues.append(
                    StructureLogicIssue(
                        issue_key=issue_key,
                        issue_type=LogicIssueType.SINGLE_CHILD_CHAIN,
                        severity="warning",
                        affected_host_paths=(host_node, host_tail),
                        title_de=f"Unnötige Zwischenstufe („Russian Doll“): {node.name}",
                        explanation_de=(
                            f"'{host_node}' enthält 0 direkte Dateien {reason_extra}."
                        ),
                        kiss_advice_de=(
                            f"Inhalt aus '{host_tail}' direkt eine Ebene höher nach '{host_node}' "
                            "ziehen und leere Zwischenstufe entfernen."
                        ),
                        suggested_fix=SuggestedStructureFix(
                            fix_type="flatten_chain",
                            source_host_path=host_tail,
                            target_host_path=host_node,
                            label_de="Zwischenstufe abflachen in Plan aufnehmen",
                        ),
                    )
                )

        # Sibling-level checks on valid_children
        if valid_children:
            cls._check_redundant_siblings(valid_children, to_host, issues)
            cls._check_mixed_sort_axes(node, valid_children, to_host, issues)
            cls._check_empty_and_micro_folders(node, valid_children, to_host, issues)

        for child in valid_children:
            cls._walk(
                node=child,
                root_depth=root_depth,
                max_recommended_depth=max_recommended_depth,
                to_host=to_host,
                issues=issues,
                depth_reported_under=now_depth_reported,
            )

    @classmethod
    def _check_redundant_siblings(
        cls,
        siblings: Sequence[FolderProfile],
        to_host: Callable[[str], str],
        issues: list[StructureLogicIssue],
    ) -> None:
        buckets: dict[str, list[FolderProfile]] = defaultdict(list)
        for child in siblings:
            key = _canonical_name_key(child.name)
            if key:
                buckets[key].append(child)

        for key, group in buckets.items():
            if len(group) < 2:
                continue
            ordered = sorted(group, key=lambda c: (-c.total_files_count, c.name.lower()))
            primary = ordered[0]
            secondary = ordered[1]
            host_paths = tuple(to_host(c.path) for c in ordered)
            issue_key = f"{LogicIssueType.REDUNDANT_SIBLINGS.value}:{'||'.join(sorted(host_paths))}"
            names_display = " ↔ ".join(f"'{c.name}'" for c in ordered)
            issues.append(
                StructureLogicIssue(
                    issue_key=issue_key,
                    issue_type=LogicIssueType.REDUNDANT_SIBLINGS,
                    severity="warning",
                    affected_host_paths=host_paths,
                    title_de=f"Redundante Parallel-Ordner: {names_display}",
                    explanation_de=(
                        f"Auf derselben Ebene existieren inhaltlich doppelte Ordner ({names_display}). "
                        "Dadurch entstehen zwei konkurrierende Ziele beim Einsortieren."
                    ),
                    kiss_advice_de=(
                        f"Dateien aus '{to_host(secondary.path)}' ({secondary.total_files_count} Dateien) "
                        f"in den Hauptordner '{to_host(primary.path)}' ({primary.total_files_count} Dateien) "
                        "zusammenführen."
                    ),
                    suggested_fix=SuggestedStructureFix(
                        fix_type="merge_folders",
                        source_host_path=to_host(secondary.path),
                        target_host_path=to_host(primary.path),
                        label_de=f"'{secondary.name}' nach '{primary.name}' zusammenführen",
                    ),
                )
            )

    @classmethod
    def _check_mixed_sort_axes(
        cls,
        parent: FolderProfile,
        siblings: Sequence[FolderProfile],
        to_host: Callable[[str], str],
        issues: list[StructureLogicIssue],
    ) -> None:
        if len(siblings) < 3:
            return

        year_folders: list[FolderProfile] = []
        type_folders: list[FolderProfile] = []
        topic_folders: list[FolderProfile] = []

        for child in siblings:
            folded = _fold_umlauts(child.name.strip())
            stripped = _RE_LEADING_INDEX.sub("", folded)
            if _RE_YEAR_ONLY.match(stripped):
                year_folders.append(child)
            elif stripped in _TYPE_FOLDER_TOKENS:
                type_folders.append(child)
            else:
                topic_folders.append(child)

        active_axes = sum(1 for grp in (year_folders, type_folders, topic_folders) if grp)
        # Flag when all 3 axes collide OR when generic file-type folders collide with years/topics
        has_axis_clash = active_axes == 3 or (bool(type_folders) and (bool(year_folders) or len(topic_folders) >= 2))
        if not has_axis_clash:
            return

        host_parent = to_host(parent.path)
        axis_parts: list[str] = []
        affected: list[str] = [host_parent]
        if year_folders:
            axis_parts.append(f"Jahre ({', '.join(c.name for c in year_folders[:3])})")
            affected.extend(to_host(c.path) for c in year_folders[:2])
        if topic_folders:
            axis_parts.append(f"Themen ({', '.join(c.name for c in topic_folders[:3])})")
            affected.extend(to_host(c.path) for c in topic_folders[:2])
        if type_folders:
            axis_parts.append(f"Dateitypen ({', '.join(c.name for c in type_folders[:3])})")
            affected.extend(to_host(c.path) for c in type_folders[:2])

        issue_key = f"{LogicIssueType.MIXED_SORT_AXES.value}:{host_parent}"
        issues.append(
            StructureLogicIssue(
                issue_key=issue_key,
                issue_type=LogicIssueType.MIXED_SORT_AXES,
                severity="warning",
                affected_host_paths=tuple(affected),
                title_de=f"Gemischte Sortier-Logik auf einer Ebene ({parent.name})",
                explanation_de=(
                    f"In '{host_parent}' liegen unterschiedliche Ordnungsprinzipien nebeneinander: "
                    + " + ".join(axis_parts)
                    + ". Eine einzelne Datei passt dadurch oft in mehrere Ordner gleichzeitig."
                ),
                kiss_advice_de=(
                    "KISS-Empfehlung: Pro Ebene genau eine Haupt-Achse wählen "
                    "(z. B. erst Thema/Projekt, darunter Jahr) und reine Dateityp-Ordner wie "
                    f"'{type_folders[0].name}' auflösen."
                ),
                suggested_fix=SuggestedStructureFix(
                    fix_type="manual_review",
                    source_host_path=host_parent,
                    target_host_path=None,
                    label_de="Haupt-Ordnungsachse festlegen",
                ),
            )
        )

    @classmethod
    def _check_empty_and_micro_folders(
        cls,
        parent: FolderProfile,
        siblings: Sequence[FolderProfile],
        to_host: Callable[[str], str],
        issues: list[StructureLogicIssue],
    ) -> None:
        empty_dirs = [c for c in siblings if c.total_files_count == 0 and c.total_subdirs_count == 0]
        if empty_dirs:
            host_parent = to_host(parent.path)
            empty_hosts = tuple(to_host(c.path) for c in empty_dirs)
            issue_key = f"{LogicIssueType.EMPTY_OR_MICRO_FOLDERS.value}:empty:{host_parent}"
            issues.append(
                StructureLogicIssue(
                    issue_key=issue_key,
                    issue_type=LogicIssueType.EMPTY_OR_MICRO_FOLDERS,
                    severity="info",
                    affected_host_paths=empty_hosts,
                    title_de=f"{len(empty_dirs)} leere(r) Unterordner in '{parent.name}'",
                    explanation_de=(
                        f"Unter '{host_parent}' liegen {len(empty_dirs)} komplett leere Ordner "
                        f"({', '.join(c.name for c in empty_dirs[:4])})."
                    ),
                    kiss_advice_de="Leere Ordner sicher über Papierkorb entfernen, um den Baum schlank zu halten.",
                    suggested_fix=SuggestedStructureFix(
                        fix_type="remove_empty",
                        source_host_path=empty_hosts[0],
                        target_host_path=None,
                        label_de=f"Leeren Ordner '{empty_dirs[0].name}' in Papierkorb verschieben",
                    ),
                )
            )

        micro_dirs = [c for c in siblings if c.total_files_count == 1 and c.total_subdirs_count == 0]
        if len(micro_dirs) >= 4:
            host_parent = to_host(parent.path)
            micro_hosts = tuple(to_host(c.path) for c in micro_dirs)
            issue_key = f"{LogicIssueType.EMPTY_OR_MICRO_FOLDERS.value}:micro:{host_parent}"
            issues.append(
                StructureLogicIssue(
                    issue_key=issue_key,
                    issue_type=LogicIssueType.EMPTY_OR_MICRO_FOLDERS,
                    severity="info",
                    affected_host_paths=micro_hosts,
                    title_de=f"Über-Fragmentierung: {len(micro_dirs)} Einzeldatei-Ordner in '{parent.name}'",
                    explanation_de=(
                        f"Unter '{host_parent}' enthalten {len(micro_dirs)} Unterordner jeweils genau 1 Datei. "
                        "Viele 1-Datei-Ordner erzeugen unnötige Klicktiefe."
                    ),
                    kiss_advice_de="Verwandte Einzeldateien in einen gemeinsamen Oberordner konsolidieren.",
                    suggested_fix=SuggestedStructureFix(
                        fix_type="manual_review",
                        source_host_path=host_parent,
                        target_host_path=None,
                        label_de="1-Datei-Ordner zusammenfassen",
                    ),
                )
            )

    @classmethod
    def _follow_single_child_chain(cls, node: FolderProfile) -> tuple[FolderProfile, int]:
        current = node
        steps = 0
        while current.direct_files_count == 0:
            valid = [c for c in current.subfolders if not _is_system_folder(c.name)]
            if len(valid) != 1:
                break
            current = valid[0]
            steps += 1
        return current, steps

    @classmethod
    def _max_subtree_depth(cls, node: FolderProfile) -> int:
        valid = [c for c in node.subfolders if not _is_system_folder(c.name)]
        if not valid:
            return node.depth
        return max(cls._max_subtree_depth(c) for c in valid)

    @staticmethod
    def _names_overlap(parent_name: str, child_name: str) -> bool:
        p_tokens = set(_normalize_tokens(parent_name))
        c_tokens = set(_normalize_tokens(child_name))
        return bool(p_tokens and c_tokens and (p_tokens & c_tokens))
