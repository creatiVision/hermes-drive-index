"""Hermetic unit tests for DeepContentExtractor, xattr_tagger, and BackgroundFileAnalyzer (WP-2)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock
import zipfile

from hermes_auto_organizer.application.use_cases.background_file_analyzer import BackgroundFileAnalyzer
from hermes_auto_organizer.domain.file_dossier import DocumentKind, GtdState, LifeSphere
from hermes_auto_organizer.infrastructure.parsers.deep_content_extractor import (
    extract_raw_content,
    is_sensitive_path,
)
from hermes_auto_organizer.infrastructure.storage.hashing import compute_full_sha256
from hermes_auto_organizer.infrastructure.storage.xattr_tagger import (
    read_dossier_xattrs,
    write_dossier_xattrs,
)


def test_zip_archive_toc_and_inner_content_inspected_without_unpacking(tmp_path: Path):
    """Regression test: Furniture Giulia.pdf.zip inspects archive members & inner text without extracting."""
    zpath = tmp_path / "Furniture Giulia.pdf.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("Katalog_Moebel_Giulia_2026.txt", "Angebot Wohnzimmer Möbel Giulia Innenarchitektur Ibiza")

    raw = extract_raw_content(zpath)
    assert raw.readable is True
    assert raw.media_category == "archive"
    assert "Katalog_Moebel_Giulia_2026.txt" in raw.archive_members
    assert "Innenarchitektur" in raw.excerpt_text
    # Ensure nothing was unpacked next to the zip
    assert list(tmp_path.iterdir()) == [zpath]


def test_csv_and_sensitive_path_guard(tmp_path: Path):
    csv_file = tmp_path / "openrouter_activity_2026-07-16.csv"
    csv_file.write_text(
        "generation_id,model,cost_usd,created_at\ngen_1,google/gemini-4-argon,0.042,2026-07-16\n",
        encoding="utf-8",
    )
    raw_csv = extract_raw_content(csv_file)
    assert raw_csv.readable is True
    assert raw_csv.media_category == "spreadsheet"
    assert "cost_usd" in raw_csv.excerpt_text
    assert raw_csv.detected_date == "2026-07-16"

    env_file = tmp_path / ".env"
    env_file.write_text("OPENROUTER_API_KEY=sk-secret", encoding="utf-8")
    assert is_sensitive_path(env_file) is True
    raw_env = extract_raw_content(env_file)
    assert raw_env.readable is False
    assert raw_env.media_category == "sensitive"
    assert raw_env.excerpt_text == ""


def test_background_file_analyzer_batches_triage_caches_stat_and_preserves_sha256(tmp_path: Path):
    inbox = tmp_path / "Downloads"
    inbox.mkdir()
    f1 = inbox / "Rechnung_Telekom_2026-11.txt"
    f1.write_text("Rechnung Telekom GmbH Rechnungsnummer 9912 Zahlbar bis 15.12.2026 Betrag 59,90 EUR", encoding="utf-8")
    f2 = inbox / "openrouter_activity_2026-07-16.csv"
    f2.write_text("id,model,cost_usd\n1,glm-5,0.12\n", encoding="utf-8")

    sha1 = compute_full_sha256(f1)
    sha2 = compute_full_sha256(f2)

    fake_client = MagicMock()
    fake_client.classify_file_dossiers_batch.return_value = {
        "ok": True,
        "model_used": "test/triage-fast",
        "results": {
            sha1: {
                "summary_de": "Offene Telekom-Rechnung November 2026 über 59,90 EUR",
                "gtd_state": "actionable",
                "sphere": "business",
                "doc_kind": "invoice_receipt",
                "entity_tag": "@Telekom",
                "detected_date": "2026-11",
                "keywords": ["telekom", "rechnung"],
                "confidence": 0.94,
            },
            sha2: {
                "summary_de": "OpenRouter API-Kostenexport Juli 2026",
                "gtd_state": "reference",
                "sphere": "business",
                "doc_kind": "data_export_csv",
                "entity_tag": "@OpenRouter",
                "detected_date": "2026-07-16",
                "keywords": ["openrouter", "billing", "api"],
                "confidence": 0.96,
            },
        },
    }

    analyzer = BackgroundFileAnalyzer(
        db_path=tmp_path / "state.db",
        model_client=fake_client,
        write_xattr_by_default=True,
    )
    dossiers = analyzer.analyze_files_sync([f1, f2], include_media=False)
    assert len(dossiers) == 2
    assert fake_client.classify_file_dossiers_batch.call_count == 1  # Single batched call!
    assert dossiers[0].gtd_state == GtdState.ACTIONABLE
    assert dossiers[0].entity_tag == "@Telekom"
    assert dossiers[1].doc_kind == DocumentKind.DATA_EXPORT_CSV
    assert dossiers[1].sphere == LifeSphere.BUSINESS

    # Verify SHA-256 of files is 100% unchanged even with xattr enabled
    assert compute_full_sha256(f1) == sha1
    xattrs = read_dossier_xattrs(f1)
    if write_dossier_xattrs(f1, dossiers[0]):
        assert xattrs.get("user.hermes.gtd") == "actionable"

    # Second call hits fast stat cache -> zero extra LLM calls!
    dossiers_cached = analyzer.analyze_files_sync([f1, f2], include_media=False)
    assert len(dossiers_cached) == 2
    assert fake_client.classify_file_dossiers_batch.call_count == 1

    summary = analyzer.get_folder_dossier_summary(str(inbox))
    assert summary["total_files"] == 2
    assert summary["analyzed_files"] == 2
    assert summary["gtd_counts"]["actionable"] == 1
    assert summary["gtd_counts"]["reference"] == 1
