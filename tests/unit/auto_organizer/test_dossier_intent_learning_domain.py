"""Unit tests for pure domain models: FileDossier, FolderIntent, FilingConstitution, and LearningModels."""

from __future__ import annotations

from hermes_auto_organizer.domain.file_dossier import (
    DocumentKind,
    FileDossier,
    GtdState,
    LifeSphere,
)
from hermes_auto_organizer.domain.folder_intent import (
    FilingConstitution,
    FolderIntent,
)
from hermes_auto_organizer.domain.learning_models import (
    FeedbackEvent,
    LearnedRule,
    apply_learned_label_overrides,
    evaluate_learned_routing_rules,
    select_relevant_few_shot_feedback,
)


def test_filing_constitution_blocks_csv_in_media_photo_folder_even_with_same_year():
    """Regression test: openrouter_activity_2026-07-16.csv MUST NEVER match /home/mb/Bilder/Kokon/2026-11-16."""
    csv_dossier = FileDossier(
        content_sha256="a" * 64,
        file_size=114000,
        extension=".csv",
        understood=True,
        analysis_source="triage_llm",
        summary_de="OpenRouter API Nutzungs- und Kostenabrechnung Juli 2026",
        gtd_state=GtdState.REFERENCE,
        sphere=LifeSphere.BUSINESS,
        doc_kind=DocumentKind.DATA_EXPORT_CSV,
        entity_tag="@OpenRouter",
        detected_date="2026-07-16",
        keywords=("openrouter", "billing", "api", "2026"),
        confidence=0.95,
    )
    photo_folder = FolderIntent(
        host_path="/home/mb/Bilder/Kokon/2026-11-16",
        drive_host_path="/home/mb/Bilder",
        name="2026-11-16",
        level=2,
        purpose_de="KI-generierte Bilder aus Kokon vom 16.11.2026",
        sphere=LifeSphere.MEDIA,
        allowed_doc_kinds=(DocumentKind.PHOTO_GRAPHIC,),
    )
    score, reason = FilingConstitution.score_dossier_against_intent(
        csv_dossier,
        photo_folder,
        file_name="openrouter_activity_2026-07-16.csv",
        parent_folder_name="Kokon",
    )
    assert score == 0.0
    assert "akzeptiert nur" in reason or "Medien" in reason


def test_filing_constitution_blocks_pdf_zip_archive_from_media_folder():
    """Regression test: Furniture Giulia.pdf.zip (containing a PDF, not photos) MUST NOT enter Bilder/*."""
    pdf_zip = FileDossier(
        content_sha256="f" * 64,
        file_size=1871142,
        extension=".zip",
        understood=True,
        analysis_source="local_deep",
        summary_de="ZIP-Archiv (2 Einträge): Furniture Giulia.pdf, __MACOSX/._Furniture Giulia.pdf",
        gtd_state=GtdState.REFERENCE,
        sphere=LifeSphere.UNKNOWN,
        doc_kind=DocumentKind.ARCHIVE_BUNDLE,
        entity_tag="@Furniture",
        archive_members_preview=("Furniture Giulia.pdf", "__MACOSX/._Furniture Giulia.pdf"),
        confidence=0.78,
    )
    photo_folder = FolderIntent(
        host_path="/home/mb/Bilder/bomczig-bilder",
        drive_host_path="/home/mb/Bilder",
        name="bomczig-bilder",
        level=1,
        purpose_de="Bild-/Medien-Ordner 'bomczig-bilder'",
        sphere=LifeSphere.MEDIA,
        allowed_doc_kinds=(DocumentKind.PHOTO_GRAPHIC, DocumentKind.VIDEO_MEDIA),
        topic_tokens=("furniture", "bilder"),
    )
    score, reason = FilingConstitution.score_dossier_against_intent(
        pdf_zip, photo_folder, file_name="Furniture Giulia.pdf.zip"
    )
    assert score == 0.0
    assert "akzeptiert nur" in reason or "Medien" in reason


def test_filing_constitution_blocks_unanalyzed_file_no_guessing():
    unanalyzed = FileDossier(
        content_sha256="b" * 64,
        file_size=5000,
        extension=".bin",
        understood=False,
        analysis_source="unreadable",
        summary_de="Unlesbare Datei",
    )
    folder = FolderIntent(
        host_path="/media/work-data/Finanzen",
        drive_host_path="/media/work-data",
        name="Finanzen",
        level=1,
        purpose_de="Geschäftliche Buchhaltung",
        sphere=LifeSphere.BUSINESS,
    )
    score, reason = FilingConstitution.score_dossier_against_intent(unanalyzed, folder, file_name="Finanzen_2026.bin")
    assert score == 0.0
    assert "kein Raten" in reason


def test_filing_constitution_rejects_date_only_overlap_without_topic():
    doc = FileDossier(
        content_sha256="c" * 64,
        file_size=12000,
        extension=".pdf",
        understood=True,
        analysis_source="triage_llm",
        summary_de="Mietvertrag Garage München 2026",
        gtd_state=GtdState.REFERENCE,
        sphere=LifeSphere.PRIVATE,
        doc_kind=DocumentKind.CONTRACT_LEGAL,
        entity_tag="@Garage",
        detected_date="2026-03-01",
        keywords=("mietvertrag", "garage"),
        confidence=0.9,
    )
    unrelated_2026_folder = FolderIntent(
        host_path="/media/privat-data/Urlaub_2026",
        drive_host_path="/media/privat-data",
        name="Urlaub_2026",
        level=1,
        purpose_de="Urlaubsplanung 2026",
        sphere=LifeSphere.PRIVATE,
        topic_tokens=("urlaub", "reise", "hotel"),
    )
    score, _ = FilingConstitution.score_dossier_against_intent(doc, unrelated_2026_folder, file_name="2026_dokument.pdf")
    assert score == 0.0


def test_learned_rules_negative_block_overrides_positive_and_label_override_works():
    raw_dossier = FileDossier(
        content_sha256="d" * 64,
        file_size=2048,
        extension=".csv",
        understood=True,
        analysis_source="local_deep",
        summary_de="OpenRouter Kostenübersicht",
        gtd_state=GtdState.REFERENCE,
        sphere=LifeSphere.PRIVATE,
        doc_kind=DocumentKind.DATA_EXPORT_CSV,
        entity_tag="@OpenRouter",
        confidence=0.85,
    )
    rules = [
        LearnedRule(
            rule_id="r_lbl",
            rule_kind="label_override",
            match_entity_tag="OpenRouter",
            override_sphere="business",
            override_gtd_state="actionable",
            reason_de="OpenRouter ist immer geschäftliche Buchhaltung",
        ),
        LearnedRule(
            rule_id="r_neg",
            rule_kind="negative_block",
            match_doc_kind="data_export_csv",
            target_host_path="/home/mb/Bilder",
            reason_de="Nie CSVs nach Bilder",
        ),
        LearnedRule(
            rule_id="r_pos_blocked",
            rule_kind="positive_route",
            match_entity_tag="OpenRouter",
            target_host_path="/home/mb/Bilder/Kokon",
            reason_de="Fehlregel wird vom Block abgefangen",
        ),
        LearnedRule(
            rule_id="r_pos_valid",
            rule_kind="positive_route",
            match_entity_tag="OpenRouter",
            target_host_path="/media/work-data/001_cv-bookaccount",
            reason_de="OpenRouter gehört in cv-bookaccount",
        ),
    ]

    overridden, lbl_ids = apply_learned_label_overrides(raw_dossier, "openrouter_activity_2026.csv", rules)
    assert lbl_ids == ["r_lbl"]
    assert overridden.sphere == LifeSphere.BUSINESS
    assert overridden.gtd_state == GtdState.ACTIONABLE

    win_pos, blocked, r_ids = evaluate_learned_routing_rules(overridden, "openrouter_activity_2026.csv", rules)
    assert "/home/mb/Bilder" in blocked
    assert win_pos is not None
    assert win_pos.target_host_path == "/media/work-data/001_cv-bookaccount"
    assert "r_pos_valid" in r_ids


def test_few_shot_selection_ranks_matching_entity_and_kind_first():
    target_dossier = FileDossier(
        content_sha256="e" * 64,
        file_size=4096,
        extension=".pdf",
        understood=True,
        analysis_source="triage_llm",
        summary_de="Steuerbescheid Umsatzsteuer 2026",
        gtd_state=GtdState.ACTIONABLE,
        sphere=LifeSphere.BUSINESS,
        doc_kind=DocumentKind.TAX_AUTHORITY,
        entity_tag="@Finanzamt",
    )
    events = [
        FeedbackEvent(
            feedback_id="f1",
            file_name="urlaub.jpg",
            content_sha256="1" * 64,
            dossier_summary_de="Strandfoto Ibiza",
            doc_kind="photo_graphic",
            sphere="media",
            entity_tag="@Ibiza",
            wrong_target_host_path="/media/work-data",
            correct_target_host_path="/home/mb/Bilder/Ibiza",
            user_reason_de="Privatfoto",
        ),
        FeedbackEvent(
            feedback_id="f2",
            file_name="ust_voranmeldung.pdf",
            content_sha256="2" * 64,
            dossier_summary_de="Finanzamt Vorauszahlung",
            doc_kind="tax_authority",
            sphere="business",
            entity_tag="@Finanzamt",
            wrong_target_host_path="/home/mb/Dokumente",
            correct_target_host_path="/media/work-data/001_cv-bookaccount/Steuer",
            user_reason_de="Geschäftliche Steuer gehört auf work-data",
        ),
    ]
    top = select_relevant_few_shot_feedback(target_dossier, "bescheid_2026.pdf", events, limit=1)
    assert len(top) == 1
    assert top[0].feedback_id == "f2"
