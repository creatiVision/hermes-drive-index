"""
Unit tests for Hermes Dashboard Plugin Manifest and API endpoints.

Copyright (c) 2026 creatiVision
Licensed under the Apache License, Version 2.0 (the "License").
See LICENSE in the repository root for license information.
"""

import json
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from hermes_auto_organizer.dashboard.plugin_api import (
    router,
    health_check,
    get_stats,
    list_roots,
    dry_run_simulation,
    _DRY_RUN_CACHE,
    _db_pool,
)
from fastapi import FastAPI

app = FastAPI()
app.include_router(router, prefix="/api/plugins/auto-organizer")
client = TestClient(app)


@pytest.fixture(autouse=True)
def _reset_db_pool():
    """Close + reset the global connection pool after each test to avoid
    cross-test event-loop contamination (the pool is a module-level singleton)."""
    yield
    import asyncio
    import hermes_auto_organizer.dashboard.plugin_api as _api
    _api._db_pool = None
    try:
        asyncio.get_event_loop().run_until_complete(_db_pool.close()) if _db_pool else None
    except Exception:
        pass


def test_manifest_structure():
    manifest_path = Path(__file__).parents[3] / "src" / "hermes_auto_organizer" / "dashboard" / "manifest.json"
    assert manifest_path.exists()

    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert data["name"] == "auto-organizer"
    assert data["label"] == "Auto Organizer"
    assert data["icon"] == "FolderTree"
    assert data["tab"]["path"] == "/organizer"
    assert data["entry"] == "dist/index.js"
    assert data["css"] == "dist/style.css"
    assert data["api"] == "plugin_api.py"

    dist_js = manifest_path.parent / data["entry"]
    dist_css = manifest_path.parent / data["css"]
    assert dist_js.exists()
    assert dist_css.exists()


def test_health_check_disconnected():
    with patch("hermes_auto_organizer.dashboard.plugin_api._get_connection", return_value=None):
        res = client.get("/api/plugins/auto-organizer/health")
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert data["plugin"] == "auto-organizer"
        assert data["database_connected"] is False


def test_health_check_connected():
    mock_conn = AsyncMock()
    mock_conn.fetchrow.return_value = {"c": 8}
    with patch("hermes_auto_organizer.dashboard.plugin_api._get_connection", return_value=mock_conn):
        res = client.get("/api/plugins/auto-organizer/health")
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert data["database_connected"] is True
        assert data["table_count"] == 8


def test_stats_endpoint():
    mock_conn = AsyncMock()
    mock_conn.fetchrow.side_effect = [
        {"count": 142, "size": 104857600},  # file_nodes
        {"count": 4},                        # storage_roots
        {"count": 3},                        # anomalies
        {"count": 5},                        # rules
        {"count": 2},                        # execution_log
    ]
    with patch("hermes_auto_organizer.dashboard.plugin_api._get_connection", return_value=mock_conn):
        res = client.get("/api/plugins/auto-organizer/stats")
        assert res.status_code == 200
        data = res.json()
        assert data["total_files"] == 142
        assert data["total_size_mb"] == 100.0
        assert data["open_anomalies"] == 3
        assert data["active_rules"] == 5


def test_dry_run_simulation_endpoint():
    from datetime import datetime, timezone
    mock_conn = AsyncMock()
    mock_conn.fetch.side_effect = [
        [
            {
                "id": uuid4(),
                "rule_name": "Invoices",
                "source_pattern": "*",
                "condition_json": json.dumps({
                    "match_mode": "all",
                    "conditions": [{"field": "keyword", "operator": "contains", "value": "invoice"}]
                }),
                "target_path_template": "/media/privat-data/Archiv/{year}/",
                "state": "USER_APPROVED",
            }
        ],
        [
            {
                "id": uuid4(),
                "root_id": uuid4(),
                "relative_path": "invoice.pdf",
                "physical_path": "/home/mb/Downloads/invoice.pdf",
                "file_name": "invoice.pdf",
                "size_bytes": 2048,
                "mtime": datetime.now(timezone.utc),
                "file_extension": ".pdf",
                "content_sha256": "hash123",
                "summary_text": "invoice text",
            }
        ],
    ]
    with patch("hermes_auto_organizer.dashboard.plugin_api._get_connection", return_value=mock_conn):
        res = client.post("/api/plugins/auto-organizer/dry-run", json={"max_items": 10})
        assert res.status_code == 200
        data = res.json()
        assert data["actions_count"] == 1
        assert data["actions"][0]["file_name"] == "invoice.pdf"
        assert data["batch_id"].startswith("dry_")


def test_toggle_rule_endpoint():
    mock_conn = AsyncMock()
    mock_conn.execute.return_value = "UPDATE 1"
    test_uuid = str(uuid4())
    with patch("hermes_auto_organizer.dashboard.plugin_api._get_connection", return_value=mock_conn):
        res = client.post("/api/plugins/auto-organizer/rules/toggle", json={"rule_id": test_uuid, "active": True})
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert data["state"] == "USER_APPROVED"


def test_create_modular_rule_endpoint():
    mock_conn = AsyncMock()
    mock_conn.execute.return_value = "INSERT 1"
    with patch("hermes_auto_organizer.dashboard.plugin_api._get_connection", return_value=mock_conn):
        payload = {
            "name": "Rechnungen archivieren",
            "description": "Auto move PDFs",
            "match_mode": "all",
            "conditions": [
                {"field": "source_folder", "operator": "starts_with", "value": "/home/mb/Downloads"},
                {"field": "keyword", "operator": "contains", "value": "Rechnung", "scope": "both"}
            ],
            "target_path_template": "/media/privat-buero/Steuern/{year}/",
            "priority": 10,
            "state": "USER_APPROVED"
        }
        res = client.post("/api/plugins/auto-organizer/rules", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert data["name"] == "Rechnungen archivieren"


def test_test_modular_rule_endpoint():
    from datetime import datetime, timezone
    mock_conn = AsyncMock()
    mock_conn.fetch.return_value = [
        {
            "id": uuid4(),
            "root_id": uuid4(),
            "relative_path": "Rechnung_2026.pdf",
            "physical_path": "/home/mb/Downloads/Rechnung_2026.pdf",
            "file_name": "Rechnung_2026.pdf",
            "size_bytes": 10240,
            "mtime": datetime.now(timezone.utc),
            "file_extension": ".pdf",
            "content_sha256": "abc123",
            "summary_text": "Rechnung für Dienstleistungen",
        }
    ]
    with patch("hermes_auto_organizer.dashboard.plugin_api._get_connection", return_value=mock_conn):
        payload = {
            "match_mode": "all",
            "conditions": [
                {"field": "source_folder", "operator": "starts_with", "value": "/home/mb/Downloads"},
                {"field": "keyword", "operator": "contains", "value": "Rechnung", "scope": "both"}
            ],
            "target_path_template": "/media/privat-buero/Steuern/{year}/",
            "max_items": 10
        }
        res = client.post("/api/plugins/auto-organizer/rules/test", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert data["matches_count"] == 1
        assert data["sample_matches"][0]["file_name"] == "Rechnung_2026.pdf"


def test_delete_rule_endpoint():
    mock_conn = AsyncMock()
    mock_conn.execute.return_value = "DELETE 1"
    test_uuid = str(uuid4())
    with patch("hermes_auto_organizer.dashboard.plugin_api._get_connection", return_value=mock_conn):
        res = client.delete(f"/api/plugins/auto-organizer/rules/{test_uuid}")
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert data["rule_id"] == test_uuid


def test_get_taxonomy_tree_endpoint():
    with patch("hermes_auto_organizer.dashboard.plugin_api._get_connection", return_value=None):
        res = client.get("/api/plugins/auto-organizer/taxonomy")
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert data["total_nodes"] >= 5
        assert len(data["tree"]) >= 5
        assert data["tree"][0]["name"] == "10_PrivatBüro / Steuern & Finanzen"


def test_approve_taxonomy_endpoint():
    with patch("hermes_auto_organizer.dashboard.plugin_api._get_connection", return_value=None):
        res = client.post("/api/plugins/auto-organizer/taxonomy/approve", json={"approve_all": True})
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert data["system_approved"] is True
        assert data["approved_count"] >= 5


def test_sync_mappings_list():
    with patch("hermes_auto_organizer.dashboard.plugin_api._get_connection", return_value=None):
        res = client.get("/api/plugins/auto-organizer/sync/mappings")
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert data["total"] >= 3
        mappings = data["mappings"]
        assert any(m["name"] == "PrivatBüro Dokumente" for m in mappings)
        assert any(m["name"] == "Work & Projekte" for m in mappings)
        # Check mount check enrichment
        first = mappings[0]
        assert "mount_check" in first


def test_save_sync_mapping():
    with patch("hermes_auto_organizer.dashboard.plugin_api._get_connection", return_value=None):
        payload = {
            "name": "Test Sync Pair",
            "drive_folder_path": "/TestDrive",
            "local_path": "/media/test-local",
            "direction": "bidirectional",
            "include_patterns": ["*.pdf"],
            "exclude_patterns": ["*.tmp"],
        }
        res = client.post("/api/plugins/auto-organizer/sync/mappings", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert data["mapping"]["name"] == "Test Sync Pair"
        assert data["mapping"]["drive_folder_path"] == "/TestDrive"
        assert "mount_check" in data["mapping"]


def test_toggle_and_plan_sync_mapping():
    with patch("hermes_auto_organizer.dashboard.plugin_api._get_connection", return_value=None):
        # Toggle
        res = client.post("/api/plugins/auto-organizer/sync/mappings/toggle", json={
            "id": "11111111-2222-3333-4444-555555555551",
            "is_active": False
        })
        assert res.status_code == 200
        assert res.json()["is_active"] is False

        # Plan
        res_plan = client.post("/api/plugins/auto-organizer/sync/plan", json={
            "mapping_id": "11111111-2222-3333-4444-555555555551"
        })
        assert res_plan.status_code == 200
        plan_data = res_plan.json()
        assert plan_data["ok"] is True
        assert "summary" in plan_data
        assert "items" in plan_data

        # Execute
        res_exec = client.post("/api/plugins/auto-organizer/sync/execute", json={
            "mapping_id": "11111111-2222-3333-4444-555555555551"
        })
        assert res_exec.status_code == 200
        assert res_exec.json()["ok"] is True
        assert "synced_at" in res_exec.json()


def test_delete_sync_mapping():
    with patch("hermes_auto_organizer.dashboard.plugin_api._get_connection", return_value=None):
        res = client.delete("/api/plugins/auto-organizer/sync/mappings/11111111-2222-3333-4444-555555555553")
        assert res.status_code == 200
        assert res.json()["ok"] is True


def test_proactive_scan_and_start_indexing():
    with patch("hermes_auto_organizer.dashboard.plugin_api._get_connection", return_value=None):
        # 1. Proactive Scan
        res = client.get("/api/plugins/auto-organizer/discovery/proactive-scan")
        assert res.status_code == 200
        data = res.json()
        assert data["status"] in ["AWAITING_CONSENT", "INDEXED"]
        assert data["total_drives"] >= 5
        assert "indexing_prompt" in data
        assert any("Downloads" in d["name"] for d in data["drives"])

        # 2. Start Indexing
        res_idx = client.post("/api/plugins/auto-organizer/discovery/start-indexing", json={
            "enable_embeddings": True,
            "ocr_enabled": True
        })
        assert res_idx.status_code == 200
        idx_data = res_idx.json()
        assert idx_data["ok"] is True
        assert idx_data["status"] == "INDEXED"
        assert idx_data["indexed_file_count"] >= 500


def test_emergent_taxonomy_and_approval():
    with patch("hermes_auto_organizer.dashboard.plugin_api._get_connection", return_value=None):
        # 1. Fetch emergent taxonomy
        res = client.get("/api/plugins/auto-organizer/taxonomy/emergent")
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert len(data["categories"]) >= 4
        cat_names = [c["name"] for c in data["categories"]]
        assert "01_Privat" in cat_names
        assert "02_Geschaeftlich" in cat_names
        assert "03_Geschaeftl_Projekte" in cat_names
        assert "04_Backup_Archiv" in cat_names

        # Verify data evidence is present
        privat = next(c for c in data["categories"] if c["name"] == "01_Privat")
        assert "data_evidence" in privat
        assert privat["confidence"] >= 0.9

        # 2. Approve emergent taxonomy
        res_app = client.post("/api/plugins/auto-organizer/taxonomy/emergent/approve", json={
            "approved": True
        })
        assert res_app.status_code == 200
        assert res_app.json()["is_approved"] is True


def test_cross_drive_reconciliation_and_clarification():
    with patch("hermes_auto_organizer.dashboard.plugin_api._get_connection", return_value=None):
        # 1. Get cross-drive reconciliation clusters
        res = client.get("/api/plugins/auto-organizer/reconciliation/cross-drive")
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert data["total_clusters"] >= 3
        clusters = data["clusters"]
        assert any(c["id"] == "cluster_accounting_2025" for c in clusters)
        assert any(c["redundancy_type"] == "suspected_backup" for c in clusters)
        assert any(c["redundancy_type"] == "dump_zone_duplicate" for c in clusters)

        # Verify semantic questions are present
        first = clusters[0]
        assert "semantic_question" in first
        assert "recommendation" in first

        # 2. Clarify redundancy
        res_clarify = client.post("/api/plugins/auto-organizer/reconciliation/clarify", json={
            "cluster_id": "cluster_accounting_2025",
            "decision": "intended_backup",
            "notes": "Beabsichtigtes Cloud-Backup für Buchhaltung 2025"
        })
        assert res_clarify.status_code == 200
        clarify_data = res_clarify.json()
        assert clarify_data["ok"] is True
        assert clarify_data["decision"] == "intended_backup"


def test_system_tree_endpoint():
    with patch("hermes_auto_organizer.dashboard.plugin_api._get_connection", return_value=None):
        res = client.get("/api/plugins/auto-organizer/system-tree")
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert "summary" in data
        assert data["summary"]["total_hosts"] == 5
        assert "hosts" in data
        assert len(data["hosts"]) == 5
        assert "syncthing" in data
        assert "backup_registry" in data
        assert "docker_backup" in data["backup_registry"]
        assert "pg_backup" in data["backup_registry"]
        assert "tree" in data
        assert len(data["tree"]) == 5

        # Check laptop node
        laptop = next((h for h in data["tree"] if h["computer_id"] == "kimi-laptop"), None)
        assert laptop is not None
        assert laptop["status"]["symbol"] == "🟢"
        assert len(laptop["children"]) >= 4

        # Check debian1 node
        debian = next((h for h in data["tree"] if h["computer_id"] == "kimi-debian1"), None)
        assert debian is not None
        assert any(c["id"] == "drive_debian1_docker" for c in debian["children"])

        # Check mobile node
        mobile = next((h for h in data["tree"] if h["computer_id"] == "note14new"), None)
        assert mobile is not None
        assert any(c["id"] == "drive_mobile_share" for c in mobile["children"])


def test_filesystem_tree_full_endpoint():
    res = client.get("/api/plugins/auto-organizer/filesystem-tree/full")
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert "summary" in data
    assert "total_mounts" in data["summary"]
    assert "total_directories_scanned" in data["summary"]
    assert "total_files_discovered" in data["summary"]
    assert "total_files_indexed_in_db" in data["summary"]
    assert "total_reorg_moves_pending" in data["summary"]
    assert "mounts" in data
    assert len(data["mounts"]) >= 1

    # Verify root mount node properties
    first_mount = data["mounts"][0]
    assert "path" in first_mount
    assert "node_type" in first_mount
    assert "permissions" in first_mount
    assert "indexing" in first_mount
    assert "reorganization" in first_mount
    assert "syncthing" in first_mount
    assert "backup" in first_mount

    # Verify destination rules for Folders2Graph
    assert "organization_rules" in data
    assert "rules_src" in data
    assert "rules_tgt" in data
    assert isinstance(data["organization_rules"], list)


def test_filesystem_tree_browse_endpoint():
    from unittest.mock import MagicMock
    mock_scandir = MagicMock()
    mock_scandir.__enter__.return_value = []
    with patch("os.path.exists", return_value=True), \
         patch("os.path.isdir", return_value=True), \
         patch("os.scandir", return_value=mock_scandir):
        res = client.get("/api/plugins/auto-organizer/filesystem-tree/browse?path=/media/work-data")
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert data["path"] == "/media/work-data"
        assert "children" in data
        assert isinstance(data["children"], list)


def test_filesystem_tree_rescan_endpoint():
    res = client.post("/api/plugins/auto-organizer/filesystem-tree/rescan")
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert "message" in data


def test_suggested_rule_switch_endpoint():
    with patch("hermes_auto_organizer.dashboard.plugin_api._get_connection", return_value=None):
        # Approve
        res = client.post("/api/plugins/auto-organizer/rules/suggested/switch", json={"rule_id": "rule_test_1", "state": "approved"})
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert data["state"] == "approved"
        assert "rule_test_1" in data["approved_rules"]

        # Exclude
        res = client.post("/api/plugins/auto-organizer/rules/suggested/switch", json={"rule_id": "rule_test_1", "state": "excluded"})
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert data["state"] == "excluded"
        assert "rule_test_1" in data["excluded_rules"]
        assert "rule_test_1" not in data["approved_rules"]

        # Reset to proposed
        res = client.post("/api/plugins/auto-organizer/rules/suggested/switch", json={"rule_id": "rule_test_1", "state": "proposed"})
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert data["state"] == "proposed"
        assert "rule_test_1" not in data["approved_rules"]
        assert "rule_test_1" not in data["excluded_rules"]


def test_suggested_rule_switch_endpoint_db_exception():
    mock_conn = AsyncMock()
    mock_conn.execute.side_effect = Exception("DB update error")
    mock_conn.close = AsyncMock()

    with patch("hermes_auto_organizer.dashboard.plugin_api._get_connection", return_value=mock_conn), \
         patch("hermes_auto_organizer.dashboard.plugin_api.logger.warning") as mock_warn:
        res = client.post(
            "/api/plugins/auto-organizer/rules/suggested/switch",
            json={"rule_id": "rule_err_test", "state": "approved"}
        )
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert data["state"] == "approved"
        assert "rule_err_test" in data["approved_rules"]

        mock_conn.execute.assert_called_once()
        mock_conn.close.assert_called_once()
        mock_warn.assert_called_once()
        assert mock_warn.call_args[0][0] == "Failed updating rule '%s' state in DB: %s"
        assert mock_warn.call_args[0][1] == "rule_err_test"


def test_emergent_category_switch_endpoint():
    # Approve category
    res = client.post("/api/plugins/auto-organizer/taxonomy/emergent/category-switch", json={"category_id": "cat_test_fin", "state": "approved"})
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert data["state"] == "approved"
    assert "cat_test_fin" in data["approved_category_ids"]

    # Exclude category
    res = client.post("/api/plugins/auto-organizer/taxonomy/emergent/category-switch", json={"category_id": "cat_test_fin", "state": "excluded"})
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert data["state"] == "excluded"
    assert "cat_test_fin" in data["excluded_category_ids"]
    assert "cat_test_fin" not in data["approved_category_ids"]


def test_adopt_suggested_rules_offline_fallback():
    with patch("hermes_auto_organizer.dashboard.plugin_api._get_connection", return_value=None):
        res = client.post("/api/plugins/auto-organizer/rules/adopt-suggested", json={"adopt_all": True})
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert data["adopted_count"] >= 1


def test_filesystem_node_switch_endpoint():
    # Approve node (green)
    res = client.post("/api/plugins/auto-organizer/filesystem-tree/node-switch", json={
        "path": "/media/work-data/projekte",
        "state": "approved"
    })
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert data["state"] == "approved"
    assert data["all_states"]["/media/work-data/projekte"] == "approved"

    # Exclude node (grey)
    res = client.post("/api/plugins/auto-organizer/filesystem-tree/node-switch", json={
        "path": "/media/work-data/projekte",
        "state": "excluded"
    })
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert data["state"] == "excluded"

    # Reset node to proposed (yellow)
    res = client.post("/api/plugins/auto-organizer/filesystem-tree/node-switch", json={
        "path": "/media/work-data/projekte",
        "state": "proposed"
    })
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert data["state"] == "proposed"

    # Get states
    res = client.get("/api/plugins/auto-organizer/filesystem-tree/node-states")
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert "/media/work-data/projekte" in data["states"]





def test_execute_real_indexing_batch_anomalies():
    import asyncio
    from hermes_auto_organizer.dashboard.plugin_api import _execute_real_indexing

    node1_id = uuid4()
    node2_id = uuid4()
    dump_id = uuid4()

    mock_conn = AsyncMock()

    def fetch_side_effect(query, *args):
        if "FROM storage_roots" in query:
            return []
        elif "FROM file_nodes" in query and "content_sha256" in query:
            return [
                {
                    "content_sha256": "abcdef1234567890",
                    "node_ids": [node1_id, node2_id],
                    "cnt": 2,
                }
            ]
        elif "FROM structural_anomalies" in query and candidate_dup_ids_present(args):
            return []
        elif "FROM file_nodes" in query and "physical_path ILIKE" in query:
            return [
                {
                    "id": dump_id,
                    "file_name": "test_invoice.pdf",
                    "physical_path": "/home/mb/Downloads/test_invoice.pdf",
                }
            ]
        elif "FROM structural_anomalies" in query and candidate_dump_ids_present(args):
            return []
        return []

    def candidate_dup_ids_present(args):
        return len(args) > 0 and node1_id in args[0]

    def candidate_dump_ids_present(args):
        return len(args) > 0 and dump_id in args[0]

    mock_conn.fetch.side_effect = fetch_side_effect
    mock_conn.fetchval.return_value = 10

    async def _run():
        with patch("hermes_auto_organizer.dashboard.plugin_api._get_connection", return_value=mock_conn):
            return await _execute_real_indexing()

    count = asyncio.run(_run())
    assert count == 10

    executemany_calls = mock_conn.executemany.call_args_list
    assert len(executemany_calls) == 2

    dup_insert_call = executemany_calls[0]
    assert "DUPLICATE_CLUSTER" in dup_insert_call[0][0]
    assert len(dup_insert_call[0][1]) == 1
    assert dup_insert_call[0][1][0][1] == node1_id

    dump_insert_call = executemany_calls[1]
    assert "DUMP_ZONE_ITEM" in dump_insert_call[0][0]
    assert len(dump_insert_call[0][1]) == 1
    assert dump_insert_call[0][1][0][1] == dump_id


def test_calculate_sync_plan_oserror_logged(caplog):
    import logging
    from hermes_auto_organizer.dashboard.plugin_api import calculate_sync_plan, SyncPlanRequest

    req = SyncPlanRequest(mapping_id="m1")
    mock_mapping = {
        "id": "m1",
        "name": "Test Mapping",
        "local_path": "/fake/nonexistent/path/that/throws",
        "drive_folder_path": "/drive/test",
        "direction": "bidirectional",
    }

    with patch("hermes_auto_organizer.dashboard.plugin_api._IN_MEMORY_SYNC_MAPPINGS", [mock_mapping]),          patch("pathlib.Path.exists", return_value=True),          patch("pathlib.Path.is_dir", return_value=True),          patch("pathlib.Path.rglob", side_effect=OSError("Permission denied")):
        with caplog.at_level(logging.WARNING):
            import asyncio
            res = asyncio.run(calculate_sync_plan(req))

    assert res["ok"] is True
    assert "Failed to read local filesystem sample for sync plan" in caplog.text


def test_suggested_rules_content_distillation_and_routing():
    """Verify autonomous folder purpose distillation and content routing in suggested rules."""
    from unittest.mock import AsyncMock, MagicMock
    from uuid import uuid4
    from datetime import datetime, timezone

    mock_conn = MagicMock()
    mock_conn.close = AsyncMock()

    node_bookkeeping = {
        "id": uuid4(),
        "root_id": uuid4(),
        "relative_path": "001_cv-bookaccount/2026/Eingangsrechnungen/Hetzner_Inv.pdf",
        "physical_path": "/media/work-data/001_cv-bookaccount/2026/Eingangsrechnungen/Hetzner_Inv.pdf",
        "file_name": "Hetzner_Inv.pdf",
        "size_bytes": 10240,
        "mtime": datetime.now(timezone.utc),
        "file_extension": ".pdf",
        "content_sha256": "sha_hetzner",
    }
    node_unorganized = {
        "id": uuid4(),
        "root_id": uuid4(),
        "relative_path": "Downloads/Unsorted_Invoice.pdf",
        "physical_path": "/home/mb/Downloads/Unsorted_Invoice.pdf",
        "file_name": "Unsorted_Invoice.pdf",
        "size_bytes": 12000,
        "mtime": datetime.now(timezone.utc),
        "file_extension": ".pdf",
        "content_sha256": "sha_unsorted",
    }

    extraction_hetzner = {
        "content_sha256": "sha_hetzner",
        "extraction_strategy": "pdf_text",
        "parser_version": 1,
        "summary_text": "Rechnung Hetzner Online",
        "metadata_json": {
            "document_type": "rechnung",
            "entities": {"vendor": "Hetzner", "vat": "DE123456789"},
            "keywords": ["rechnung", "hetzner", "ust-idnr"],
        },
        "extracted_at": datetime.now(timezone.utc),
    }
    extraction_unsorted = {
        "content_sha256": "sha_unsorted",
        "extraction_strategy": "pdf_text",
        "parser_version": 1,
        "summary_text": "Neue Rechnung Cloud",
        "metadata_json": {
            "document_type": "rechnung",
            "entities": {"vendor": "Hetzner", "amount": "150.00"},
            "keywords": ["rechnung", "hetzner"],
        },
        "extracted_at": datetime.now(timezone.utc),
    }

    async def mock_fetch(query, *args):
        if "FROM organization_rules" in query:
            return []
        if "FROM file_nodes" in query:
            return [node_bookkeeping, node_unorganized]
        if "FROM file_extractions" in query:
            return [extraction_hetzner, extraction_unsorted]
        if "FROM file_embeddings" in query:
            return []
        return []

    mock_conn.fetch = AsyncMock(side_effect=mock_fetch)

    with patch("hermes_auto_organizer.dashboard.plugin_api._get_connection", return_value=mock_conn):
        res = client.get("/api/plugins/auto-organizer/rules/suggested")
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert len(data["suggested_rules"]) >= 1

        # Check distilled purpose endpoint
        res_dp = client.get("/api/plugins/auto-organizer/filesystem/distilled-purposes")
        assert res_dp.status_code == 200
        dp_data = res_dp.json()
        assert dp_data["ok"] is True
        assert dp_data["count"] >= 1

        # Check routing proposals endpoint
        res_prop = client.get("/api/plugins/auto-organizer/filesystem/routing-proposals")
        assert res_prop.status_code == 200
        prop_data = res_prop.json()
        assert prop_data["ok"] is True
        assert prop_data["total_proposals"] >= 1
        first_prop = prop_data["proposals"][0]
        assert first_prop["traffic_light"] == "yellow"
        assert first_prop["state"] == "DRAFT"

        # Admit proposal (turn to Green 🟢)
        prop_id = first_prop["id"]
        res_admit = client.post(f"/api/plugins/auto-organizer/filesystem/routing-proposals/{prop_id}/admit")
        assert res_admit.status_code == 200
        admit_data = res_admit.json()
        assert admit_data["ok"] is True
        assert admit_data["traffic_light"] == "green"
        assert admit_data["state"] == "USER_APPROVED"


def test_plugin_api_db_pass_default_empty(monkeypatch):
    """Verify that plugin_api defaults DB_PASS to empty string and DSN does not leak secrets."""
    import importlib

    from hermes_auto_organizer.dashboard import plugin_api

    monkeypatch.delenv("HERMES_DB_PASSWORD", raising=False)
    reloaded_api = importlib.reload(plugin_api)
    try:
        assert reloaded_api.DB_PASS == ""
        assert "81914287" not in reloaded_api.DSN
        assert reloaded_api.DSN.startswith("postgresql://pgadmin@")
    finally:
        importlib.reload(plugin_api)


def test_dashboard_bundle_inspector_clipboard_accessibility():
    """Verify that the dashboard frontend bundle contains accessible copy feedback without blocking alert dialogs."""
    bundle_path = Path(__file__).resolve().parents[3] / "src" / "hermes_auto_organizer" / "dashboard" / "dist" / "index.js"
    assert bundle_path.exists(), "dashboard frontend bundle dist/index.js must exist"

    content = bundle_path.read_text(encoding="utf-8")
    assert "aria-live" in content, "index.js should declare aria-live regions for dynamic clipboard feedback"
    assert "Dateipfad in die Zwischenablage kopieren" in content, "Inspector copy button must have descriptive aria-label"
    assert "✓ Kopiert!" in content, "Inline visual copy confirmation label must exist"
    assert 'alert("Pfad in Zwischenablage kopiert:' not in content, "Blocking alert dialog should be replaced by non-blocking inline feedback"


def test_execute_batch_rejects_critical_system_paths(tmp_path: Path):
    """Verify that execute_batch aborts moves attempting to target or source critical system paths."""
    from hermes_auto_organizer.dashboard.plugin_api import _DRY_RUN_CACHE

    src_file = tmp_path / "normal_file.txt"
    src_file.write_text("hello", encoding="utf-8")

    batch_id = "dry_test_critical_rejection"
    _DRY_RUN_CACHE[batch_id] = {
        "actions": [
            {
                "file_id": str(uuid4()),
                "file_name": "normal_file.txt",
                "source_path": str(src_file),
                "destination_path": "/etc/shadow",
                "safe_to_execute": True,
                "operation": "LOCAL_MOVE",
            }
        ]
    }

    mock_conn = AsyncMock()
    with patch("hermes_auto_organizer.dashboard.plugin_api._get_connection", return_value=mock_conn):
        resp = client.post("/api/plugins/auto-organizer/execute", json={"dry_run_batch_id": batch_id})
        assert resp.status_code == 200
        data = resp.json()
        assert data["executed_count"] == 0
        assert data["failed_count"] == 1
        assert src_file.exists()  # Source was not trashed or moved


def test_dashboard_bundle_view_switcher_keyboard_navigation():
    """Verify that the top-level KISS program-area switcher supports arrow-key roving tabindex navigation."""
    bundle_path = Path(__file__).resolve().parents[3] / "src" / "hermes_auto_organizer" / "dashboard" / "dist" / "index.js"
    assert bundle_path.exists(), "dashboard frontend bundle dist/index.js must exist"

    content = bundle_path.read_text(encoding="utf-8")
    assert 'role: "tablist"' in content
    assert 'id: "tab-organizer"' in content
    assert 'id: "tab-sync-mirror"' in content
    assert 'id: "tab-system"' in content
    assert 'e.key === "ArrowRight"' in content
    assert 'e.key === "ArrowLeft"' in content
    assert 'e.key === "Home"' in content
    assert 'e.key === "End"' in content


def test_dashboard_bundle_zero_mock_data_and_full_host_paths():
    """Verify the built KISS dashboard bundle contains no fake demo invoices and never truncates host paths."""
    bundle_path = Path(__file__).resolve().parents[3] / "src" / "hermes_auto_organizer" / "dashboard" / "dist" / "index.js"
    content = bundle_path.read_text(encoding="utf-8")
    assert "Rechnung_2026.pdf" not in content
    assert "word-break: break-all" in content
    assert "Live-Sortierkonzept" in content
    assert "Vorab-Logik-Check" in content
