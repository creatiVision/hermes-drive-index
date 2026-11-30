"""Unit tests for the pure-domain KISS StructureLogicChecker (WP-1)."""

from __future__ import annotations

from hermes_auto_organizer.domain.profiler_models import FolderProfile
from hermes_auto_organizer.domain.structure_logic import (
    LogicIssueType,
    StructureLogicChecker,
)


def _node(
    path: str,
    name: str,
    *,
    depth: int = 0,
    direct_files: int = 0,
    subfolders: list[FolderProfile] | None = None,
) -> FolderProfile:
    subs = subfolders or []
    total_files = direct_files + sum(s.total_files_count for s in subs)
    total_subdirs = len(subs) + sum(s.total_subdirs_count for s in subs)
    return FolderProfile(
        path=path,
        name=name,
        depth=depth,
        direct_files_count=direct_files,
        total_files_count=total_files,
        direct_subdirs_count=len(subs),
        total_subdirs_count=total_subdirs,
        subfolders=subs,
    )


def test_detects_redundant_synonym_and_token_siblings():
    root = _node(
        "/media/work-data",
        "work-data",
        depth=0,
        subfolders=[
            _node("/media/work-data/Rechnungen", "Rechnungen", depth=1, direct_files=12),
            _node("/media/work-data/Invoices", "Invoices", depth=1, direct_files=3),
            _node("/media/work-data/2025_Steuern", "2025_Steuern", depth=1, direct_files=4),
            _node("/media/work-data/Steuern_2025", "Steuern_2025", depth=1, direct_files=2),
        ],
    )

    issues = StructureLogicChecker.analyze(root)
    redundant = [i for i in issues if i.issue_type == LogicIssueType.REDUNDANT_SIBLINGS]
    assert len(redundant) == 2

    rec = next(i for i in redundant if "/media/work-data/Rechnungen" in i.affected_host_paths)
    assert rec.suggested_fix is not None
    assert rec.suggested_fix.fix_type == "merge_folders"
    assert rec.suggested_fix.source_host_path == "/media/work-data/Invoices"
    assert rec.suggested_fix.target_host_path == "/media/work-data/Rechnungen"


def test_detects_single_child_russian_doll_chain_and_name_repetition():
    leaf = _node("/media/privat/Steuern/Steuern_2025", "Steuern_2025", depth=2, direct_files=5)
    mid = _node("/media/privat/Steuern", "Steuern", depth=1, direct_files=0, subfolders=[leaf])
    root = _node("/media/privat", "privat", depth=0, subfolders=[mid])

    issues = StructureLogicChecker.analyze(root)
    chains = [i for i in issues if i.issue_type == LogicIssueType.SINGLE_CHILD_CHAIN]
    assert len(chains) == 1
    assert chains[0].suggested_fix is not None
    assert chains[0].suggested_fix.fix_type == "flatten_chain"
    assert chains[0].suggested_fix.source_host_path == "/media/privat/Steuern/Steuern_2025"
    assert chains[0].suggested_fix.target_host_path == "/media/privat/Steuern"


def test_detects_excessive_depth_above_4_without_spam():
    d6 = _node("/root/a/b/c/d/e/f", "f", depth=6, direct_files=2)
    d5 = _node("/root/a/b/c/d/e", "e", depth=5, direct_files=1, subfolders=[d6])
    d4 = _node("/root/a/b/c/d", "d", depth=4, direct_files=1, subfolders=[d5])
    d3 = _node("/root/a/b/c", "c", depth=3, direct_files=1, subfolders=[d4])
    d2 = _node("/root/a/b", "b", depth=2, direct_files=1, subfolders=[d3])
    d1 = _node("/root/a", "a", depth=1, direct_files=1, subfolders=[d2])
    root = _node("/root", "root", depth=0, subfolders=[d1])

    issues = StructureLogicChecker.analyze(root, max_recommended_depth=4)
    depth_issues = [i for i in issues if i.issue_type == LogicIssueType.EXCESSIVE_DEPTH]
    # Reported once at the topmost breaching subtree (depth=5), not repeated for depth=6
    assert len(depth_issues) == 1
    assert depth_issues[0].affected_host_paths == ("/root/a/b/c/d/e",)


def test_detects_mixed_sort_axes_years_topics_and_types():
    root = _node(
        "/media/privat-data/10_PrivatBüro",
        "10_PrivatBüro",
        depth=0,
        subfolders=[
            _node("/media/privat-data/10_PrivatBüro/2025", "2025", depth=1, direct_files=10),
            _node("/media/privat-data/10_PrivatBüro/Steuern", "Steuern", depth=1, direct_files=8),
            _node("/media/privat-data/10_PrivatBüro/PDFs", "PDFs", depth=1, direct_files=14),
        ],
    )

    issues = StructureLogicChecker.analyze(root)
    axes = [i for i in issues if i.issue_type == LogicIssueType.MIXED_SORT_AXES]
    assert len(axes) == 1
    assert "PDFs" in axes[0].kiss_advice_de


def test_detects_empty_and_micro_folders_and_respects_ignored_keys():
    root = _node(
        "/media/work-data/Projekte",
        "Projekte",
        depth=0,
        subfolders=[
            _node("/media/work-data/Projekte/Leer", "Leer", depth=1, direct_files=0),
            _node("/media/work-data/Projekte/p1", "p1", depth=1, direct_files=1),
            _node("/media/work-data/Projekte/p2", "p2", depth=1, direct_files=1),
            _node("/media/work-data/Projekte/p3", "p3", depth=1, direct_files=1),
            _node("/media/work-data/Projekte/p4", "p4", depth=1, direct_files=1),
            _node("/media/work-data/Projekte/.stfolder", ".stfolder", depth=1, direct_files=0),
        ],
    )

    issues = StructureLogicChecker.analyze(root)
    types = [i.issue_type for i in issues]
    assert types.count(LogicIssueType.EMPTY_OR_MICRO_FOLDERS) == 2

    # Ignoring all keys suppresses every issue cleanly
    all_keys = {i.issue_key for i in issues}
    assert StructureLogicChecker.analyze(root, ignored_keys=all_keys) == []
