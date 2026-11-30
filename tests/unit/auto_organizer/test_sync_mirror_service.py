"""Unit tests for SyncMirrorService, 3-way sync, update-in-place, and Syncthing overlap (WP-3)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from hermes_auto_organizer.application.use_cases.sync_mirror_service import SyncMirrorService
from hermes_drive_index.core.local_scanner import LocalFile, scan_local_directory
from hermes_drive_index.core.models import DriveFile
from hermes_drive_index.core.sync import SyncMapping, apply_selective_sync, plan_selective_sync
from hermes_drive_index.core.sync_state import FileSyncRecord


def test_3way_sync_detects_deletions_and_integrity_mismatch(tmp_path: Path):
    mapping = SyncMapping(
        name="buchhaltung",
        local_path=tmp_path,
        drive_folder_path="Accounting",
        direction="bidirectional",
    )

    local_files = [
        LocalFile("l1", "remote_gone.pdf", "application/pdf", str(tmp_path / "remote_gone.pdf"), 100, "2026-01-01T10:00:00Z", md5_checksum="m1", sha256_checksum="s1", relative_path="remote_gone.pdf"),
        LocalFile("l2", "corrupt.pdf", "application/pdf", str(tmp_path / "corrupt.pdf"), 200, "2026-01-01T10:00:00Z", md5_checksum="aaa", sha256_checksum="s2", relative_path="corrupt.pdf"),
    ]
    drive_files = [
        DriveFile("d1", "local_gone.pdf", "application/pdf", "Accounting/local_gone.pdf", 120, "2026-01-01T10:00:00Z", "m_cloud", None),
        DriveFile("d2", "corrupt.pdf", "application/pdf", "Accounting/corrupt.pdf", 200, "2026-01-01T10:00:00Z", "bbb", None),
    ]
    records = {
        "remote_gone.pdf": FileSyncRecord("buchhaltung", "remote_gone.pdf", "2026-01-01T10:00:00Z", "s1", 100, "d_old", "2026-01-01T10:00:00Z", "m1", 100, "in_sync", "2026-01-01T10:01:00Z"),
        "local_gone.pdf": FileSyncRecord("buchhaltung", "local_gone.pdf", "2026-01-01T10:00:00Z", "s_loc", 120, "d1", "2026-01-01T10:00:00Z", "m_cloud", 120, "in_sync", "2026-01-01T10:01:00Z"),
    }

    plan = plan_selective_sync(mapping, local_files, drive_files, sync_records=records)
    assert len(plan.remote_deleted) == 1
    assert plan.remote_deleted[0].relative_path == "remote_gone.pdf"
    assert len(plan.local_deleted) == 1
    assert plan.local_deleted[0].relative_path == "local_gone.pdf"
    assert len(plan.integrity_mismatches) == 1
    assert plan.integrity_mismatches[0].relative_path == "corrupt.pdf"


def test_apply_selective_sync_updates_existing_drive_file_in_place(tmp_path: Path):
    f = tmp_path / "report.txt"
    f.write_text("updated content", encoding="utf-8")

    local_files = scan_local_directory(tmp_path, recursive=True, compute_hashes=True)
    # Force local mtime newer than drive
    local_files[0].modified_time = "2026-11-30T12:00:00+00:00"
    drive_files = [
        DriveFile("existing-drive-id-42", "report.txt", "text/plain", "Work/report.txt", 5, "2026-11-01T10:00:00Z", "oldmd5", None)
    ]

    mapping = SyncMapping(name="work", local_path=tmp_path, drive_folder_path="Work", direction="bidirectional")
    plan = plan_selective_sync(mapping, local_files, drive_files)
    assert len(plan.to_upload) == 1

    mock_service = MagicMock()
    mock_service.files.return_value.update.return_value.execute.return_value = {
        "id": "existing-drive-id-42",
        "md5Checksum": local_files[0].md5_checksum,
        "modifiedTime": "2026-11-30T12:00:05Z",
        "size": str(len("updated content")),
    }

    res = apply_selective_sync(mock_service, "root_id", "Root", mapping, plan, dry_run=False)
    assert res["success"] is True
    assert res["uploaded"] == 1
    assert res["updated_in_place"] == 1
    mock_service.files.return_value.update.assert_called_once()
    mock_service.files.return_value.create.assert_not_called()


def test_sync_mirror_service_detects_syncthing_overlap_and_disconnected_honesty(tmp_path: Path):
    mirror_dir = tmp_path / "work-data" / "001_cv-bookaccount"
    mirror_dir.mkdir(parents=True)
    (mirror_dir / "invoice.pdf").write_bytes(b"%PDF-1.4 sample")

    fake_scanner = MagicMock()
    fake_scanner.get_syncthing_folders.return_value = [
        {"id": "st1", "label": "work-data", "path": str(tmp_path / "work-data"), "type": "sendreceive", "peers": ["laptop", "debian1"]}
    ]
    fake_scanner.get_devices.return_value = [{"id": "d1", "name": "laptop", "is_online": True}]

    svc = SyncMirrorService(
        db_path=tmp_path / "mirror.db",
        drive_index_db_path=tmp_path / "nonexistent_drive.db",
        syncthing_scanner=fake_scanner,
    )
    created = svc.upsert_mapping(
        name="Buchhaltung",
        local_path=str(mirror_dir),
        drive_folder_path="Accounting",
        direction="bidirectional",
    )
    assert created["has_syncthing_overlap"] is True

    # Honest disconnected response (ZERO fake items!)
    verify_res = svc.verify_and_plan(created["id"])
    assert verify_res["ok"] is True
    assert verify_res["drive_connected"] is False
    assert verify_res["items"] == []

    # SyncGuard badges for Organizer
    badges = svc.get_sync_badges_for_path(str(mirror_dir / "invoice.pdf"))
    assert any("GDrive-Mirror: Buchhaltung" in b for b in badges)
    assert any("Syncthing: debian1" in b for b in badges)

    # Syncthing overview flags overlap
    st_overview = svc.get_syncthing_overview()
    assert st_overview["overlap_warnings_count"] == 1
    assert st_overview["folders"][0]["overlapping_gdrive_mirrors"] == ["Buchhaltung"]
