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


def test_organizer_v2_system_concept_drive_role_granularity_and_inspect_media(tmp_path: Path):
    from hermes_auto_organizer.application.use_cases.multimodal_inspector import MultimodalMediaInspector
    from hermes_auto_organizer.application.use_cases.system_concept_service import SystemConceptService

    dl = tmp_path / "Downloads"
    work = tmp_path / "work-data"
    (dl).mkdir()
    (work / "Finanzen" / "Steuer_2026").mkdir(parents=True)
    (work / "Finanzen" / "Steuer_2026" / "bescheid.pdf").write_bytes(b"%PDF-1.4")

    # Cryptic image in Downloads that cannot be matched by filename alone
    cryptic_img = dl / "IMG_20261130_9911.jpg"
    cryptic_img.write_bytes(b"\xff\xd8\xff\xe0fake-jpeg-data")

    fake_scanner = MagicMock()
    fake_scanner.get_syncthing_folders.return_value = []
    fake_scanner.get_devices.return_value = []
    mirror_svc = SyncMirrorService(
        db_path=tmp_path / "mirror.db",
        drive_index_db_path=tmp_path / "missing.db",
        syncthing_scanner=fake_scanner,
    )

    roots_fixture = [
        {"host_path": str(dl), "container_path": str(dl), "label": "Downloads", "writable": True, "source": "test"},
        {"host_path": str(work), "container_path": str(work), "label": "Work", "writable": True, "source": "test"},
    ]
    concept_svc = SystemConceptService(
        db_path=tmp_path / "org.db",
        sync_mirror_service=mirror_svc,
        roots_provider=lambda: roots_fixture,
    )

    fake_model_client = MagicMock()
    fake_model_client.describe_slots.return_value = {
        "vision": {"slot": "vision", "provider": "openrouter", "model": "test/vision-model", "configured": True},
        "audio": {"slot": "audio", "provider": "openrouter", "model": "test/audio-model", "configured": True},
        "triage": {"slot": "triage", "provider": "nvidia", "model": "test/triage-model", "configured": True},
    }
    fake_model_client.analyze_images_vision.return_value = {
        "ok": True,
        "model_used": "test/vision-model",
        "summary_de": "Steuerbeleg 2026 abfotografiert",
        "detected_text": "Finanzamt Steuer 2026",
        "keywords": ["Steuer", "Finanzen", "2026"],
        "suggested_target_host_path": str(work / "Finanzen" / "Steuer_2026"),
        "confidence": 0.93,
    }
    mm_inspector = MultimodalMediaInspector(
        db_path=tmp_path / "org.db",
        model_client=fake_model_client,
        ffmpeg_bin="",
        ffprobe_bin="",
    )

    org_svc = OrganizerSessionService(
        db_path=tmp_path / "org.db",
        sync_mirror_service=mirror_svc,
        system_concept_service=concept_svc,
        multimodal_inspector=mm_inspector,
        enforce_container_mounts=False,
    )

    with patch(
        "hermes_auto_organizer.dashboard.routers.organizer_router.get_organizer_session_service",
        return_value=org_svc,
    ):
        # 1. GET /organizer/system-concept
        sc = client.get("/api/plugins/auto-organizer/organizer/system-concept")
        assert sc.status_code == 200
        smap = sc.json()["system_map"]
        assert len(smap["drives"]) == 2
        assert smap["active_hermes_models"]["slots"]["vision"]["model"] == "test/vision-model"

        # 2. POST /organizer/drive-role -> override & validate 400 on bad role
        bad_role = client.post(
            "/api/plugins/auto-organizer/organizer/drive-role",
            json={"host_path": str(dl), "role": "invalid"},
        )
        assert bad_role.status_code == 400

        role_ok = client.post(
            "/api/plugins/auto-organizer/organizer/drive-role",
            json={"host_path": str(dl), "role": "dumpzone"},
        )
        assert role_ok.status_code == 200
        assert role_ok.json()["role"] == "dumpzone"

        # 3. Evaluate Downloads (stage_2_fine) -> cryptic image starts UNCLEAR
        ev = client.post(
            "/api/plugins/auto-organizer/organizer/evaluate",
            json={"host_path": str(dl), "granularity": "stage_2_fine"},
        )
        assert ev.status_code == 200
        manifest = ev.json()["manifest"]
        assert manifest["tree_mode"] == "DUMPZONE_CROSS_DRIVE"
        assert len(manifest["unclear_actions"]) == 1
        unclear_id = manifest["unclear_actions"][0]["action_id"]

        # 4. POST /organizer/inspect-media -> Hermes vision recognizes image & moves it into target group!
        insp = client.post(
            "/api/plugins/auto-organizer/organizer/inspect-media",
            json={"manifest_id": manifest["manifest_id"], "action_ids": [unclear_id]},
        )
        assert insp.status_code == 200
        insp_data = insp.json()
        assert insp_data["inspected_count"] == 1
        refreshed_manifest = insp_data["manifest"]
        assert len(refreshed_manifest["unclear_actions"]) == 0
        all_planned = [a for g in refreshed_manifest["groups"] for a in g["actions"]]
        assert len(all_planned) == 1
        assert all_planned[0]["target_host_path"] == str(work / "Finanzen" / "Steuer_2026" / cryptic_img.name)
        assert any("KI-geprüft" in b for b in all_planned[0]["badges"])
        assert any("Cross-Drive" in b for b in all_planned[0]["badges"])

        # 5. Re-evaluate in Stage 1 Coarse -> snaps AI target cleanly to Level 1 (/work-data/Finanzen)
        ev_coarse = client.post(
            "/api/plugins/auto-organizer/organizer/evaluate",
            json={"host_path": str(dl), "granularity": "stage_1_coarse"},
        )
        assert ev_coarse.status_code == 200
        coarse_actions = [a for g in ev_coarse.json()["manifest"]["groups"] for a in g["actions"]]
        assert len(coarse_actions) == 1
        assert coarse_actions[0]["target_host_path"] == str(work / "Finanzen" / cryptic_img.name)
