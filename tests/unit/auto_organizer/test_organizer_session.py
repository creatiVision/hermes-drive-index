"""Unit tests for OrganizerSessionService (WP-4): Tree-First inbox, KISS logic, atomic execution & rollback."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from hermes_auto_organizer.application.use_cases.organizer_session import OrganizerSessionService
from hermes_auto_organizer.application.use_cases.sync_mirror_service import SyncMirrorService


def _make_service(tmp_path: Path) -> OrganizerSessionService:
    fake_scanner = MagicMock()
    fake_scanner.get_syncthing_folders.return_value = []
    fake_scanner.get_devices.return_value = []
    sync_svc = SyncMirrorService(
        db_path=tmp_path / "mirror.db",
        drive_index_db_path=tmp_path / "no_drive.db",
        syncthing_scanner=fake_scanner,
    )
    return OrganizerSessionService(
        db_path=tmp_path / "organizer.db",
        sync_mirror_service=sync_svc,
        enforce_container_mounts=False,
    )


def test_top_folder_inbox_respects_existing_tree_and_generates_drive_concept(tmp_path: Path):
    work = tmp_path / "work-data"
    inv_dir = work / "001_cv-bookaccount" / "2026" / "Eingangsrechnungen"
    proj_dir = work / "002_cv-projects" / "stulz"
    inv_dir.mkdir(parents=True)
    proj_dir.mkdir(parents=True)

    # Already organized file inside subfolder (must stay untouched!)
    existing = inv_dir / "old_invoice.txt"
    existing.write_text("Alte Eingangsrechnung 2026", encoding="utf-8")

    # Loose files dumped into top folder
    loose_inv = work / "RE_2026_Hetzner.txt"
    loose_inv.write_text("Eingangsrechnung Hetzner 2026 Betrag 19 EUR", encoding="utf-8")
    loose_proj = work / "stulz_angebot.txt"
    loose_proj.write_text("Angebot fuer Kunde stulz Projekt", encoding="utf-8")
    loose_unclear = work / "xyz_9941.bin"
    loose_unclear.write_bytes(b"\x00\x01\x02")
    readme = work / "README.md"
    readme.write_text("Top folder documentation", encoding="utf-8")

    svc = _make_service(tmp_path)
    res = svc.evaluate_folder(str(work))
    assert res["ok"] is True

    manifest = res["manifest"]
    assert manifest["tree_mode"] == "EXISTING_TREE_INBOX"
    assert "Gewachsener Baum" in manifest["concept_summary"]["headline_de"]
    assert len(manifest["concept_summary"]["active_sorting_rules_de"]) >= 2

    # Unclear file is separated & unchecked by default; README is protected automatically
    unclear_names = [a["file_name"] for a in manifest["unclear_actions"]]
    assert "xyz_9941.bin" in unclear_names
    assert manifest["unclear_actions"][0]["selected_by_default"] is False

    planned = [a for g in manifest["groups"] for a in g["actions"]]
    planned_by_name = {a["file_name"]: a for a in planned}
    assert "RE_2026_Hetzner.txt" in planned_by_name
    assert "Eingangsrechnungen" in planned_by_name["RE_2026_Hetzner.txt"]["target_host_path"]
    assert "stulz_angebot.txt" in planned_by_name
    assert "stulz" in planned_by_name["stulz_angebot.txt"]["target_host_path"]
    assert "old_invoice.txt" not in planned_by_name
    assert "README.md" not in planned_by_name


def test_selective_execution_sha256_rollback_and_auto_sort_downgrade(tmp_path: Path):
    work = tmp_path / "work-data"
    target_dir = work / "Rechnungen"
    target_dir.mkdir(parents=True)
    f1 = work / "Rechnung_A.txt"
    f2 = work / "Rechnung_B.txt"
    f1.write_text("Rechnung A Inhalt", encoding="utf-8")
    f2.write_text("Rechnung B Inhalt", encoding="utf-8")

    svc = _make_service(tmp_path)

    # Auto-sort blocked before run #1
    blocked = svc.set_workflow_mode(str(work), "auto_sort")
    assert blocked["ok"] is False

    ev = svc.evaluate_folder(str(work))
    manifest = ev["manifest"]
    planned = [a for g in manifest["groups"] for a in g["actions"]]
    assert len(planned) == 2

    # User unchecks f2, executes ONLY f1
    act_f1 = next(a for a in planned if a["file_name"] == "Rechnung_A.txt")
    exec_res = svc.execute_manifest(manifest["manifest_id"], [act_f1["action_id"]])
    assert exec_res["ok"] is True
    assert exec_res["executed_count"] == 1
    assert not f1.exists()
    assert (target_dir / "Rechnung_A.txt").exists()
    assert f2.exists()  # Unchecked file was NOT touched!

    # Check real SHA-256 recorded (never 'unknown')
    batches = svc.list_batches(str(work))
    assert len(batches) == 1
    sha = batches[0]["files"][0]["source_sha256"]
    assert len(sha) == 64 and sha != "unknown"

    # After 1 clean accepted run, AUTO_SORT can now be enabled!
    enabled = svc.set_workflow_mode(str(work), "auto_sort")
    assert enabled["ok"] is True
    assert enabled["trust_record"]["mode"] == "auto_sort"

    # 1-Click Rollback restores f1 byte-for-byte AND automatically downgrades back to MANUAL_REVIEW!
    rb = svc.rollback_batch(exec_res["batch_id"])
    assert rb["ok"] is True
    assert rb["rolled_back_count"] == 1
    assert f1.exists()
    assert f1.read_text(encoding="utf-8") == "Rechnung A Inhalt"
    assert not (target_dir / "Rechnung_A.txt").exists()
    assert rb["evaluation"]["trust_record"]["mode"] == "manual_review"
    assert rb["evaluation"]["downgraded_to_manual"] is True


def test_pinning_protects_top_folder_file(tmp_path: Path):
    work = tmp_path / "privat"
    (work / "Steuern").mkdir(parents=True)
    pinned_file = work / "Steuern_Notiz.txt"
    pinned_file.write_text("Wichtige Top-Ordner Notiz zu Steuern", encoding="utf-8")

    svc = _make_service(tmp_path)
    svc.set_pin(str(work), str(pinned_file), pinned=True)

    res = svc.evaluate_folder(str(work))
    planned_names = [a["file_name"] for g in res["manifest"]["groups"] for a in g["actions"]]
    assert "Steuern_Notiz.txt" not in planned_names
    assert str(pinned_file) in res["manifest"]["pinned_paths"]
