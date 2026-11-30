"""Unit tests for zero-hardcoding dynamic SystemOrganizationMap & cross-drive KISS logic check (WP-A)."""

from __future__ import annotations

from hermes_auto_organizer.domain.structure_logic import LogicIssueType, StructureLogicChecker
from hermes_auto_organizer.domain.system_map import (
    DiscoveredDrive,
    FolderSignature,
    StorageRole,
    SystemOrganizationMap,
    infer_storage_role,
)


def test_infer_storage_role_is_generic_without_hardcoded_paths():
    # XDG download dir -> DUMPZONE regardless of localized folder name
    role, src, _ = infer_storage_role(
        host_path="/home/alice/Telechargements",
        label="Telechargements",
        is_writable=True,
        xdg_key="XDG_DOWNLOAD_DIR",
        loose_root_files_count=4,
        level1_count=0,
        level2_count=0,
        mime_entropy=0.4,
        has_runtime_or_repo_markers=False,
    )
    assert role == StorageRole.DUMPZONE
    assert src == "auto_heuristic"

    # Chaotic folder without XDG hint -> DUMPZONE via structural entropy heuristic
    role2, _, _ = infer_storage_role(
        host_path="/mnt/scratch/unsorted_pile",
        label="unsorted_pile",
        is_writable=True,
        xdg_key=None,
        loose_root_files_count=45,
        level1_count=1,
        level2_count=0,
        mime_entropy=0.85,
        has_runtime_or_repo_markers=False,
    )
    assert role2 == StorageRole.DUMPZONE

    # Structured drive -> TARGET_DRIVE
    role3, _, _ = infer_storage_role(
        host_path="/mnt/alpha_storage",
        label="alpha_storage",
        is_writable=True,
        xdg_key=None,
        loose_root_files_count=5,
        level1_count=6,
        level2_count=14,
        mime_entropy=0.5,
        has_runtime_or_repo_markers=False,
    )
    assert role3 == StorageRole.TARGET_DRIVE

    # Runtime/code marker -> PROTECTED
    role4, _, _ = infer_storage_role(
        host_path="/mnt/alpha_storage/my_repo",
        label="my_repo",
        is_writable=True,
        xdg_key=None,
        loose_root_files_count=2,
        level1_count=4,
        level2_count=8,
        mime_entropy=0.3,
        has_runtime_or_repo_markers=True,
    )
    assert role4 == StorageRole.PROTECTED


def test_global_logic_check_detects_cross_drive_duplicates_empty_twins_and_symlinks():
    inbox = DiscoveredDrive(
        node_id="host1",
        host_path="/home/alice/drop_box",
        label="drop_box",
        role=StorageRole.DUMPZONE,
        role_source="auto_heuristic",
        role_reason_de="Inbox",
        is_writable=True,
        free_gb=50.0,
        total_gb=100.0,
        loose_root_files_count=20,
        level1_count=1,
        level2_count=0,
        mime_entropy=0.8,
        symlink_entries=("/home/alice/drop_box/link_to_archive",),
        level1_signatures=(
            FolderSignature(
                host_path="/home/alice/drop_box/01_Accounting",
                drive_host_path="/home/alice/drop_box",
                level=1,
                name="01_Accounting",
                parent_name="drop_box",
                tokens=("accounting",),
                dominant_extensions=(".pdf",),
                years=(),
                file_count=3,
                direct_files_count=3,
            ),
        ),
    )

    alpha = DiscoveredDrive(
        node_id="host1",
        host_path="/mnt/alpha",
        label="alpha",
        role=StorageRole.TARGET_DRIVE,
        role_source="auto_heuristic",
        role_reason_de="Target",
        is_writable=True,
        free_gb=200.0,
        total_gb=500.0,
        loose_root_files_count=2,
        level1_count=3,
        level2_count=6,
        mime_entropy=0.4,
        level1_signatures=(
            FolderSignature(
                host_path="/mnt/alpha/10_Accounting",
                drive_host_path="/mnt/alpha",
                level=1,
                name="10_Accounting",
                parent_name="alpha",
                tokens=("accounting",),
                dominant_extensions=(".pdf",),
                years=("2026",),
                file_count=50,
                direct_files_count=10,
            ),
            FolderSignature(
                host_path="/mnt/alpha/6_HomeOffice",
                drive_host_path="/mnt/alpha",
                level=1,
                name="6_HomeOffice",
                parent_name="alpha",
                tokens=("homeoffice",),
                dominant_extensions=(".pdf",),
                years=(),
                file_count=24,
                direct_files_count=4,
            ),
            FolderSignature(
                host_path="/mnt/alpha/10_HomeOffice",
                drive_host_path="/mnt/alpha",
                level=1,
                name="10_HomeOffice",
                parent_name="alpha",
                tokens=("homeoffice",),
                dominant_extensions=(),
                years=(),
                file_count=0,
                direct_files_count=0,
                is_empty=True,
            ),
        ),
    )

    issues = StructureLogicChecker.analyze_global_map([inbox, alpha])
    types = {i.issue_type for i in issues}
    assert LogicIssueType.CROSS_DRIVE_DUPLICATE_FOLDER in types
    assert LogicIssueType.REDUNDANT_SIBLINGS in types
    assert LogicIssueType.SYMLINK_SHORTCUT in types

    empty_twin = next(i for i in issues if i.issue_type == LogicIssueType.REDUNDANT_SIBLINGS)
    assert empty_twin.suggested_fix is not None
    assert empty_twin.suggested_fix.fix_type == "remove_empty"
    assert empty_twin.suggested_fix.source_host_path == "/mnt/alpha/10_HomeOffice"

    smap = SystemOrganizationMap(node_id="host1", drives=(inbox, alpha), cross_drive_issues=tuple(issues))
    assert len(smap.target_drives()) == 1
    assert len(smap.dumpzones()) == 1
    assert smap.find_drive_for_path("/mnt/alpha/10_Accounting/file.pdf") == alpha
