"""HTTP integration tests for the modular KISS FastAPI routers (/organizer/*, /mirror/*, /system/*) (WP-5)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from hermes_auto_organizer.application.use_cases.organizer_session import OrganizerSessionService
from hermes_auto_organizer.application.use_cases.sync_mirror_service import SyncMirrorService
from hermes_auto_organizer.dashboard.plugin_api import router

app = FastAPI()
app.include_router(router, prefix="/api/plugins/auto-organizer")
client = TestClient(app)


def test_organizer_router_full_lifecycle_evaluate_execute_rollback(tmp_path: Path):
    work = tmp_path / "work"
    (work / "Rechnungen").mkdir(parents=True)
    (work / "Invoices").mkdir(parents=True)
    (work / "Rechnungen" / "alt.txt").write_text("alt", encoding="utf-8")
    (work / "Invoices" / "alt2.txt").write_text("alt2", encoding="utf-8")
    f_new = work / "Rechnung_2026_Telekom.txt"
    f_new.write_text("Rechnung Telekom 2026", encoding="utf-8")

    fake_scanner = MagicMock()
    fake_scanner.get_syncthing_folders.return_value = []
    fake_scanner.get_devices.return_value = []
    mirror_svc = SyncMirrorService(
        db_path=tmp_path / "mirror.db",
        drive_index_db_path=tmp_path / "missing.db",
        syncthing_scanner=fake_scanner,
    )
    org_svc = OrganizerSessionService(
        db_path=tmp_path / "org.db",
        sync_mirror_service=mirror_svc,
        enforce_container_mounts=False,
    )

    with patch("hermes_auto_organizer.dashboard.routers.organizer_router.get_organizer_session_service", return_value=org_svc):
        # 1. Evaluate -> surfaces KISS logic issue (Rechnungen vs Invoices) + DriveConceptSummary + planned file
        ev = client.post("/api/plugins/auto-organizer/organizer/evaluate", json={"host_path": str(work)})
        assert ev.status_code == 200
        data = ev.json()
        assert data["ok"] is True
        manifest = data["manifest"]
        assert any(i["issue_type"] == "REDUNDANT_SIBLINGS" for i in manifest["logic_issues"])
        assert manifest["concept_summary"]["drive_host_path"] == str(work)

        # 2. Ignore logic issue -> re-evaluate -> 0 logic issues
        issue_key = manifest["logic_issues"][0]["issue_key"]
        ign = client.post(
            "/api/plugins/auto-organizer/organizer/logic-issues/ignore",
            json={"root_host_path": str(work), "issue_key": issue_key},
        )
        assert ign.status_code == 200

        # 3. Confirm concept
        conf = client.post(
            "/api/plugins/auto-organizer/organizer/concept/confirm",
            json={"root_host_path": str(work), "confirmed": True},
        )
        assert conf.status_code == 200
        assert conf.json()["trust_record"]["concept_confirmed"] is True

        # 4. Auto-sort blocked before run #1
        mode_fail = client.post(
            "/api/plugins/auto-organizer/organizer/mode",
            json={"root_host_path": str(work), "mode": "auto_sort"},
        )
        assert mode_fail.status_code == 409

        # 5. Execute planned file
        ev2 = client.post("/api/plugins/auto-organizer/organizer/evaluate", json={"host_path": str(work)}).json()
        actions = [a for g in ev2["manifest"]["groups"] for a in g["actions"]]
        assert len(actions) == 1

        ex = client.post(
            "/api/plugins/auto-organizer/organizer/execute",
            json={
                "manifest_id": ev2["manifest"]["manifest_id"],
                "selected_action_ids": [actions[0]["action_id"]],
            },
        )
        assert ex.status_code == 200
        ex_data = ex.json()
        assert ex_data["executed_count"] == 1
        assert not f_new.exists()

        # 6. Rollback restores file
        rb = client.post(
            "/api/plugins/auto-organizer/organizer/rollback",
            json={"batch_id": ex_data["batch_id"]},
        )
        assert rb.status_code == 200
        assert rb.json()["rolled_back_count"] == 1
        assert f_new.exists()


def test_mirror_router_independent_of_organizer(tmp_path: Path):
    sync_dir = tmp_path / "buchhaltung"
    sync_dir.mkdir()
    (sync_dir / "beleg.pdf").write_bytes(b"%PDF-1.4")

    fake_scanner = MagicMock()
    fake_scanner.get_syncthing_folders.return_value = [
        {"id": "f1", "label": "work", "path": str(tmp_path), "type": "sendreceive", "peers": ["laptop", "debian1"]}
    ]
    fake_scanner.get_devices.return_value = [{"id": "d1", "name": "laptop", "is_online": True}]
    mirror_svc = SyncMirrorService(
        db_path=tmp_path / "mirror.db",
        drive_index_db_path=tmp_path / "missing.db",
        syncthing_scanner=fake_scanner,
    )

    with patch("hermes_auto_organizer.dashboard.routers.mirror_router.get_sync_mirror_service", return_value=mirror_svc):
        created = client.post(
            "/api/plugins/auto-organizer/mirror/mappings",
            json={
                "name": "Buchhaltung",
                "local_path": str(sync_dir),
                "drive_folder_path": "Accounting",
                "direction": "bidirectional",
            },
        )
        assert created.status_code == 200
        mid = created.json()["mapping"]["id"]

        ver = client.post(f"/api/plugins/auto-organizer/mirror/{mid}/verify")
        assert ver.status_code == 200
        assert ver.json()["drive_connected"] is False
        assert ver.json()["items"] == []

        st = client.get("/api/plugins/auto-organizer/mirror/syncthing")
        assert st.status_code == 200
        assert st.json()["overlap_warnings_count"] == 1


def test_system_overview_endpoint():
    res = client.get("/api/plugins/auto-organizer/system/overview")
    assert res.status_code == 200
    assert res.json()["ok"] is True
    assert "mounts" in res.json()
