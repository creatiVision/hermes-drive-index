"""Unit tests for SystemConceptService, Dumpzone exclusion, Cross-Drive routing & 2-Stage Cascade (WP-B)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from hermes_auto_organizer.application.use_cases.organizer_session import OrganizerSessionService
from hermes_auto_organizer.application.use_cases.sync_mirror_service import SyncMirrorService
from hermes_auto_organizer.application.use_cases.system_concept_service import SystemConceptService


def _setup_synthetic_pc(tmp_path: Path):
    """Build a 100% synthetic multi-drive PC in tmp_path (proves zero hardcoded paths)."""
    inbox = tmp_path / "drop_downloads"
    alpha = tmp_path / "drive_alpha"
    beta = tmp_path / "drive_beta"

    (inbox / "local_sub").mkdir(parents=True)
    (inbox / "local_sub" / "dummy.txt").write_text("temp", encoding="utf-8")

    # Alpha drive: business / accounting
    (alpha / "01_Accounting" / "2026_Invoices").mkdir(parents=True)
    (alpha / "01_Accounting" / "2026_Invoices" / "inv_jan.txt").write_text("invoice", encoding="utf-8")
    (alpha / "02_Clients" / "acme_corp").mkdir(parents=True)
    (alpha / "02_Clients" / "acme_corp" / "brief.txt").write_text("acme", encoding="utf-8")

    # Beta drive: private / health & taxes
    (beta / "10_Health" / "Dental").mkdir(parents=True)
    (beta / "10_Health" / "Dental" / "checkup.txt").write_text("dental", encoding="utf-8")
    (beta / "20_Taxes" / "2026").mkdir(parents=True)

    def _roots():
        return [
            {"host_path": str(inbox), "container_path": str(inbox), "label": "Drop Downloads", "is_writable": True, "accessible": True, "xdg_key": "XDG_DOWNLOAD_DIR"},
            {"host_path": str(alpha), "container_path": str(alpha), "label": "Drive Alpha", "is_writable": True, "accessible": True},
            {"host_path": str(beta), "container_path": str(beta), "label": "Drive Beta", "is_writable": True, "accessible": True},
        ]

    fake_scanner = MagicMock()
    fake_scanner.get_syncthing_folders.return_value = []
    fake_scanner.get_devices.return_value = []
    mirror = SyncMirrorService(db_path=tmp_path / "m.db", drive_index_db_path=tmp_path / "no.db", syncthing_scanner=fake_scanner)
    concept = SystemConceptService(db_path=tmp_path / "s.db", sync_mirror_service=mirror, roots_provider=_roots, node_id="test-pc")
    org = OrganizerSessionService(
        db_path=tmp_path / "s.db",
        sync_mirror_service=mirror,
        system_concept_service=concept,
        enforce_container_mounts=False,
    )
    return inbox, alpha, beta, concept, org


def test_dumpzone_routes_out_to_target_drives_and_supports_coarse_vs_fine_stages(tmp_path: Path):
    inbox, alpha, beta, concept, org = _setup_synthetic_pc(tmp_path)

    # Put files in Dumpzone that match Alpha Level-2 and Beta Level-2
    f_inv = inbox / "acme_corp_proposal.txt"
    f_inv.write_text("Proposal for acme corp project", encoding="utf-8")
    f_health = inbox / "Dental_invoice_2026.txt"
    f_health.write_text("Dental checkup report", encoding="utf-8")

    # Stage 1 (Coarse): routes strictly to Level-1 folders on target drives, NEVER inside inbox!
    res_coarse = org.evaluate_folder(str(inbox), granularity="stage_1_coarse")
    assert res_coarse["ok"] is True
    assert res_coarse["manifest"]["tree_mode"] == "DUMPZONE_CROSS_DRIVE"
    planned_coarse = {a["file_name"]: a for g in res_coarse["manifest"]["groups"] for a in g["actions"]}
    assert "acme_corp_proposal.txt" in planned_coarse
    assert planned_coarse["acme_corp_proposal.txt"]["target_host_path"] == str(alpha / "02_Clients" / "acme_corp_proposal.txt")
    assert not planned_coarse["acme_corp_proposal.txt"]["target_host_path"].startswith(str(inbox))

    # Stage 2 (Fine): routes directly into Level-2 subfolder!
    res_fine = org.evaluate_folder(str(inbox), granularity="stage_2_fine")
    planned_fine = {a["file_name"]: a for g in res_fine["manifest"]["groups"] for a in g["actions"]}
    assert planned_fine["acme_corp_proposal.txt"]["target_host_path"] == str(alpha / "02_Clients" / "acme_corp" / "acme_corp_proposal.txt")
    assert any("Cross-Drive" in b for b in planned_fine["acme_corp_proposal.txt"]["badges"])


def test_cross_drive_outlier_inside_target_drive_routes_to_other_drive(tmp_path: Path):
    inbox, alpha, beta, concept, org = _setup_synthetic_pc(tmp_path)

    # Misplaced Dental file sitting inside Drive Alpha (business) -> should route CROSS-DRIVE to Drive Beta!
    misplaced = alpha / "Dental_xray_report.txt"
    misplaced.write_text("Dental clinic report", encoding="utf-8")

    res = org.evaluate_folder(str(alpha), granularity="stage_2_fine")
    planned = {a["file_name"]: a for g in res["manifest"]["groups"] for a in g["actions"]}
    assert "Dental_xray_report.txt" in planned
    assert planned["Dental_xray_report.txt"]["target_host_path"].startswith(str(beta / "10_Health"))
    assert any("Cross-Drive" in b for b in planned["Dental_xray_report.txt"]["badges"])


def test_dropped_folder_in_dumpzone_executes_move_dir_and_rollback(tmp_path: Path):
    inbox, alpha, beta, concept, org = _setup_synthetic_pc(tmp_path)

    dropped_dir = inbox / "acme_corp_assets"
    dropped_dir.mkdir()
    inner_file = dropped_dir / "logo.txt"
    inner_file.write_text("acme logo vector", encoding="utf-8")

    res = org.evaluate_folder(str(inbox), granularity="stage_2_fine")
    planned = {a["file_name"]: a for g in res["manifest"]["groups"] for a in g["actions"]}
    key = "📁 acme_corp_assets/"
    assert key in planned
    assert planned[key]["action_type"] == "MOVE_DIR"

    ex = org.execute_manifest(res["manifest"]["manifest_id"], [planned[key]["action_id"]])
    assert ex["ok"] is True
    assert ex["executed_count"] == 1
    moved_logo = Path(planned[key]["target_host_path"]) / "logo.txt"
    assert moved_logo.exists()
    assert moved_logo.read_text(encoding="utf-8") == "acme logo vector"

    # Rollback restores the moved file cleanly
    rb = org.rollback_batch(ex["batch_id"])
    assert rb["ok"] is True
    assert inner_file.exists()
    assert inner_file.read_text(encoding="utf-8") == "acme logo vector"
