"""End-to-end hermetic tests for Gate 1 (StructureIntentService), Understand-First Routing & Continuous Learning (WP-3)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from hermes_auto_organizer.application.use_cases.background_file_analyzer import BackgroundFileAnalyzer
from hermes_auto_organizer.application.use_cases.learning_service import LearningService
from hermes_auto_organizer.application.use_cases.organizer_session import OrganizerSessionService
from hermes_auto_organizer.application.use_cases.structure_intent_service import StructureIntentService
from hermes_auto_organizer.application.use_cases.sync_mirror_service import SyncMirrorService
from hermes_auto_organizer.application.use_cases.system_concept_service import SystemConceptService


def _make_v3_stack(tmp_path: Path, roots_fixture: list[dict], fake_model_client: MagicMock):
    fake_scanner = MagicMock()
    fake_scanner.get_syncthing_folders.return_value = []
    fake_scanner.get_devices.return_value = []
    mirror_svc = SyncMirrorService(
        db_path=tmp_path / "mirror.db",
        drive_index_db_path=tmp_path / "missing.db",
        syncthing_scanner=fake_scanner,
    )
    db_file = tmp_path / "state.db"
    concept_svc = SystemConceptService(
        db_path=db_file,
        sync_mirror_service=mirror_svc,
        roots_provider=lambda: roots_fixture,
    )
    intent_svc = StructureIntentService(db_path=db_file)
    learn_svc = LearningService(db_path=db_file)
    bg_analyzer = BackgroundFileAnalyzer(
        db_path=db_file,
        model_client=fake_model_client,
        system_map_provider=lambda: concept_svc.build_global_map(),
        few_shot_provider=lambda: learn_svc.format_few_shot_summary(),
    )
    session_svc = OrganizerSessionService(
        db_path=db_file,
        sync_mirror_service=mirror_svc,
        system_concept_service=concept_svc,
        structure_intent_service=intent_svc,
        background_analyzer=bg_analyzer,
        learning_service=learn_svc,
        enforce_container_mounts=False,
    )
    return session_svc, bg_analyzer, intent_svc, learn_svc


def test_gate_1_blocks_ambiguous_structure_until_answered_then_routes_safely_and_learns(tmp_path: Path):
    dl = tmp_path / "Downloads"
    work = tmp_path / "work-data"
    priv = tmp_path / "privat-data"
    docs = tmp_path / "Dokumente"  # Ambiguous drive alongside work & privat!
    pics = tmp_path / "Bilder"

    dl.mkdir()
    (work / "001_cv-bookaccount").mkdir(parents=True)
    (work / "001_cv-bookaccount" / "beleg_2025.pdf").write_bytes(b"%PDF-1.4")
    (work / "Projekte_Allgemein").mkdir(parents=True)
    (work / "Projekte_Allgemein" / "info.txt").write_text("info", encoding="utf-8")
    (priv / "Haushalt").mkdir(parents=True)
    (priv / "Haushalt" / "miete.txt").write_text("miete", encoding="utf-8")
    (docs / "Archiv").mkdir(parents=True)
    (docs / "Archiv" / "notiz.txt").write_text("notiz", encoding="utf-8")
    (docs / "001_cv-bookaccount").mkdir(parents=True)  # Duplicate folder across drives!
    (docs / "001_cv-bookaccount" / "kopie.pdf").write_bytes(b"%PDF-1.4")
    (pics / "Kokon" / "2026-11-16").mkdir(parents=True)
    (pics / "Kokon" / "2026-11-16" / "render.jpg").write_bytes(b"\xff\xd8\xff\xe0img")

    # Real problem file from live run: CSV billing file with 2026 date
    f_csv = dl / "openrouter_activity_2026-07-16.csv"
    f_csv.write_text("id,model,cost_usd\n1,gemini-4,0.25\n", encoding="utf-8")

    roots = [
        {"host_path": str(dl), "container_path": str(dl), "label": "Downloads", "is_writable": True, "xdg_key": "XDG_DOWNLOAD_DIR"},
        {"host_path": str(work), "container_path": str(work), "label": "Work Data", "is_writable": True},
        {"host_path": str(priv), "container_path": str(priv), "label": "Privat Data", "is_writable": True},
        {"host_path": str(docs), "container_path": str(docs), "label": "Dokumente", "is_writable": True},
        {"host_path": str(pics), "container_path": str(pics), "label": "Bilder", "is_writable": True},
    ]

    # Even if a faulty LLM suggested Bilder/Kokon/2026-11-16, FilingConstitution MUST block it!
    fake_client = MagicMock()
    def _fake_batch(items, **_kwargs):
        out = {}
        for it in items:
            out[it["sha256"]] = {
                "summary_de": "OpenRouter API Abrechnungsexport",
                "gtd_state": "reference",
                "sphere": "business",
                "doc_kind": "data_export_csv",
                "entity_tag": "@OpenRouter",
                "detected_date": "2026-07-16",
                "keywords": ["openrouter", "api", "abrechnung"],
                "suggested_target_host_path": str(pics / "Kokon" / "2026-11-16"),  # Deliberately wrong!
                "confidence": 0.91,
            }
        return {"ok": True, "model_used": "test/triage", "results": out}

    fake_client.classify_file_dossiers_batch.side_effect = _fake_batch

    svc, bg, _, _ = _make_v3_stack(tmp_path, roots, fake_client)

    # 1. With require_intent_gate=True, sorting is BLOCKED because 'Dokumente' is ambiguous!
    ev_blocked = svc.evaluate_folder(str(dl), require_intent_gate=True)
    assert ev_blocked["ok"] is True
    assert ev_blocked["gate_blocked"] is True
    assert ev_blocked["manifest"] is None
    open_qs = ev_blocked["intent_audit"]["open_questions"]
    assert len(open_qs) >= 1
    bg.stop()  # Stop background daemon thread in hermetic test

    # 2. User answers the Gate-1 question (marks 'Dokumente' as private)
    for q in open_qs:
        if q["blocking"]:
            ans_res = svc.answer_intent_question(q["question_id"], q["options"][0]["option_id"], "Nur für Privates")
            assert ans_res["ok"] is True
    assert svc.get_intent_audit()["intent_audit"]["is_ready_for_sorting"] is True

    # 3. Now Gate 1 is open! Evaluate Downloads -> FilingConstitution BLOCKS Bilder/Kokon/2026-11-16!
    ev_open = svc.evaluate_folder(str(dl), require_intent_gate=True)
    assert ev_open["gate_blocked"] is False
    manifest = ev_open["manifest"]
    all_actions = [a for g in manifest["groups"] for a in g["actions"]] + manifest["unclear_actions"]
    csv_act = next(a for a in all_actions if a["file_name"] == "openrouter_activity_2026-07-16.csv")
    assert not csv_act["target_host_path"].startswith(str(pics)), f"Constitution failed: {csv_act}"
    assert csv_act["dossier"]["doc_kind"] == "data_export_csv"
    assert "📊 Daten/Export" in csv_act["badges"]

    # 4. Continuous Learning ("👎 Falsch / Korrigieren"): teach exact folder + negative block
    fb = svc.submit_feedback(
        manifest_id=manifest["manifest_id"],
        action_id=csv_act["action_id"],
        wrong_target_host_path=str(pics),
        correct_target_host_path=str(work / "001_cv-bookaccount"),
        user_reason_de="OpenRouter-CSVs gehören immer in 001_cv-bookaccount, niemals in Bilder!",
        learn_positive_rule=True,
        learn_negative_block=True,
    )
    assert fb["ok"] is True
    refreshed_groups = fb["manifest"]["groups"]
    moved_acts = [a for g in refreshed_groups for a in g["actions"] if a["file_name"] == f_csv.name]
    assert len(moved_acts) == 1
    assert moved_acts[0]["target_host_path"] == str(work / "001_cv-bookaccount" / f_csv.name)
    assert "🧠 Gelernte Regel" in moved_acts[0]["badges"]

    # 5. Drop a brand-new August OpenRouter CSV -> automatically routed by learned rule!
    f_csv_aug = dl / "openrouter_activity_2026-08-01.csv"
    f_csv_aug.write_text("id,model,cost_usd\n2,gemini-4,0.50\n", encoding="utf-8")
    ev_aug = svc.evaluate_folder(str(dl), require_intent_gate=True)
    aug_acts = [a for g in ev_aug["manifest"]["groups"] for a in g["actions"] if a["file_name"] == f_csv_aug.name]
    assert len(aug_acts) == 1
    assert aug_acts[0]["target_host_path"] == str(work / "001_cv-bookaccount" / f_csv_aug.name)
    bg.stop()
