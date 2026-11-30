"""Unit tests for ChangeManifest, DriveConceptSummary, and RunEvaluator (WP-2)."""

from __future__ import annotations

from hermes_auto_organizer.domain.change_manifest import (
    ChangeManifest,
    ConfidenceTier,
    DriveConceptSummary,
    PlannedFileAction,
    TargetFolderGroup,
)
from hermes_auto_organizer.domain.run_evaluator import (
    WorkflowMode,
    WorkflowTrustRecord,
    can_enable_auto_sort,
    evaluate_post_run,
)


def test_change_manifest_public_dict_and_markdown_use_only_host_paths():
    act = PlannedFileAction(
        action_id="a1",
        action_type="MOVE",
        file_name="RE_2026_Hetzner.pdf",
        source_host_path="/media/work-data/RE_2026_Hetzner.pdf",
        target_host_path="/media/work-data/001_cv-bookaccount/2026/RE_2026_Hetzner.pdf",
        source_container_path="/opt/data/work-data/RE_2026_Hetzner.pdf",
        target_container_path="/opt/data/work-data/001_cv-bookaccount/2026/RE_2026_Hetzner.pdf",
        size_bytes=2048,
        confidence=0.95,
        tier=ConfidenceTier.HIGH,
        reason_de="Rechnung 2026 erkannt",
        badges=("☁️ GDrive-Mirror: Buchhaltung",),
        selected_by_default=True,
    )
    unclear = PlannedFileAction(
        action_id="u1",
        action_type="LEAVE_UNCLEAR",
        file_name="scan_001.pdf",
        source_host_path="/media/work-data/scan_001.pdf",
        target_host_path="/media/work-data/scan_001.pdf",
        source_container_path="/opt/data/work-data/scan_001.pdf",
        target_container_path="/opt/data/work-data/scan_001.pdf",
        size_bytes=512,
        confidence=0.2,
        tier=ConfidenceTier.UNCLEAR,
        reason_de="Kein eindeutiger Inhalt",
        selected_by_default=False,
    )
    concept = DriveConceptSummary(
        drive_host_path="/media/work-data",
        headline_de="Gewachsener Arbeitsbaum mit Top-Ordner als Eingangskorb",
        detected_structure_de="Ebene 1 gliedert nach Bereichen (001_cv-bookaccount, 002_cv-projects).",
        active_sorting_rules_de=("Bestehende Unterordner bleiben unberührt.",),
        sync_and_health_summary_de="Syncthing aktiv (debian1).",
    )
    manifest = ChangeManifest(
        root_host_path="/media/work-data",
        tree_mode="EXISTING_TREE_INBOX",
        concept_summary=concept,
        profile_summary={"subdirs_count": 2, "loose_root_files_count": 2},
        groups=(
            TargetFolderGroup(
                group_id="g1",
                target_host_dir="/media/work-data/001_cv-bookaccount/2026",
                actions=(act,),
            ),
        ),
        unclear_actions=(unclear,),
    )

    payload = manifest.to_dict()
    assert "source_container_path" not in payload["groups"][0]["actions"][0]
    assert payload["counts"]["high_confidence_count"] == 1
    assert payload["counts"]["unclear_count"] == 1
    assert payload["concept_summary"]["headline_de"].startswith("Gewachsener")

    md = manifest.to_markdown()
    assert "/media/work-data/RE_2026_Hetzner.pdf" in md
    assert "/media/work-data/001_cv-bookaccount/2026/RE_2026_Hetzner.pdf" in md
    assert "/opt/data" not in md
    assert "Live-Sortierkonzept dieses Laufwerks" in md


def test_first_run_gate_and_post_run_reevaluation_lifecycle():
    rec = WorkflowTrustRecord(root_host_path="/media/work-data")

    # 1. Blocked before first accepted run
    allowed, reason = can_enable_auto_sort(rec)
    assert allowed is False
    assert "Mindestens 1 Lauf" in reason

    # 2. Clean first run unlocks AUTO_SORT
    ev1 = evaluate_post_run(
        rec,
        executed_count=5,
        failed_count=0,
        unclear_count=0,
        rollback_triggered=False,
        current_subfolder_names=["001_cv-bookaccount", "002_cv-projects"],
    )
    assert ev1.verdict == "stable"
    assert ev1.can_enable_auto_sort is True
    assert ev1.trust_record is not None
    assert ev1.trust_record.accepted_runs_count == 1

    # User switches to AUTO_SORT
    auto_rec = WorkflowTrustRecord(
        root_host_path=ev1.trust_record.root_host_path,
        mode=WorkflowMode.AUTO_SORT,
        accepted_runs_count=ev1.trust_record.accepted_runs_count,
        known_subfolder_names=ev1.trust_record.known_subfolder_names,
        last_verdict="stable",
    )

    # 3. Structural drift (new subfolder added) automatically downgrades back to MANUAL_REVIEW
    ev_drift = evaluate_post_run(
        auto_rec,
        executed_count=3,
        failed_count=0,
        unclear_count=0,
        rollback_triggered=False,
        current_subfolder_names=["001_cv-bookaccount", "002_cv-projects", "003_neu"],
    )
    assert ev_drift.verdict == "drift_review_required"
    assert ev_drift.downgraded_to_manual is True
    assert ev_drift.can_enable_auto_sort is False
    assert ev_drift.trust_record is not None
    assert ev_drift.trust_record.mode == WorkflowMode.MANUAL_REVIEW
    assert "003_neu" in ev_drift.detected_drift_folders

    # 4. Rollback immediately pauses and downgrades to MANUAL_REVIEW
    ev_rb = evaluate_post_run(
        auto_rec,
        executed_count=0,
        failed_count=0,
        unclear_count=0,
        rollback_triggered=True,
        current_subfolder_names=["001_cv-bookaccount", "002_cv-projects"],
    )
    assert ev_rb.verdict == "paused_after_error_or_rollback"
    assert ev_rb.downgraded_to_manual is True
    assert ev_rb.trust_record is not None
    assert ev_rb.trust_record.mode == WorkflowMode.MANUAL_REVIEW
