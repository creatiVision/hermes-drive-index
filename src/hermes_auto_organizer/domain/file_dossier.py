"""
Pure Domain Models for File Understanding & GTD Pre-Labeling (Zero I/O).

Every file is understood by its real content FIRST (keyed by content_sha256)
before any routing decision is attempted.

Labels combine Getting Things Done (GTD) actionability with 3 semantic facets:
1. gtd_state   — Actionable / Project Support / Reference / Someday / Trash Candidate
2. sphere      — Business / Private / IT_System / Media
3. doc_kind    — Invoice / Data_Export / Contract / Tax / Photo / Video / Audio / Archive / ...
4. entity_tag  — @Sender / @Project / @Client

Copyright (c) 2026 creatiVision
Licensed under the Apache License, Version 2.0 (the "License").
See LICENSE in the repository root for license information.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class GtdState(str, Enum):
    """Getting Things Done (GTD) pre-classification before folder routing."""

    ACTIONABLE = "actionable"          # ⚡ Zu erledigen (Rechnung zahlen, unterschreiben, beantworten)
    PROJECT_SUPPORT = "project_support"  # 📂 Projektmaterial (aktive Arbeitsdatei zu einem Projekt)
    REFERENCE = "reference"            # 📚 Referenz / Ablage (fertiger Beleg, Handbuch, Export, Foto)
    SOMEDAY = "someday"                # ⏳ Irgendwann / Ideen (Inspiration, später lesen)
    TRASH_CANDIDATE = "trash_candidate"  # 🗑️ Müll-Kandidat (alter Installer, Temp-Export — nur Vorschlag!)
    UNANALYZED = "unanalyzed"          # ⏳ Noch in Hintergrund-Analyse


class LifeSphere(str, Enum):
    """Top-level life/work domain separation."""

    BUSINESS = "business"      # 💼 Geschäftlich / Arbeit
    PRIVATE = "private"        # 🏠 Privat / Familie / Haushalt
    IT_SYSTEM = "it_system"    # 🛠️ IT / Software / AI / System
    MEDIA = "media"            # 🎬 Medien / Kreativ / Fotos / Videos / Audio
    SHARED = "shared"          # 🤝 Übergreifend / Austausch
    UNKNOWN = "unknown"        # ❓ Nicht eindeutig bestimmbar


class DocumentKind(str, Enum):
    """Concrete semantic content class (independent of file extension)."""

    INVOICE_RECEIPT = "invoice_receipt"    # 🧾 Rechnung / Beleg / Quittung
    DATA_EXPORT_CSV = "data_export_csv"    # 📊 Tabelle / CSV / API-Datenexport
    CONTRACT_LEGAL = "contract_legal"      # 📑 Vertrag / Recht / Versicherung
    TAX_AUTHORITY = "tax_authority"        # 🏛️ Steuer / Finanzamt / Behörde
    DOCUMENT_NOTES = "document_notes"      # 📄 Fachtext / Notiz / Handbuch / Bericht
    PHOTO_GRAPHIC = "photo_graphic"        # 🖼️ Foto / Grafik / Screenshot / Design
    VIDEO_MEDIA = "video_media"            # 🎥 Video / Aufnahme / Render
    AUDIO_VOICE = "audio_voice"            # 🎙️ Audio / Musik / Sprachnotiz
    ARCHIVE_BUNDLE = "archive_bundle"      # 📦 Archiv-Container (.zip/.tar — nach Inhalt bewertet)
    INSTALLER_BINARY = "installer_binary"  # 💿 Installer / Image (.deb/.dmg/.appimage/.iso)
    CODE_CONFIG = "code_config"            # 💻 Quellcode / Skript / Konfigurationsdatei
    UNKNOWN = "unknown"                    # ❓ Unbekannt / nicht lesbar


GTD_LABELS_DE: dict[GtdState, str] = {
    GtdState.ACTIONABLE: "⚡ Zu erledigen",
    GtdState.PROJECT_SUPPORT: "📂 Projektmaterial",
    GtdState.REFERENCE: "📚 Referenz / Ablage",
    GtdState.SOMEDAY: "⏳ Irgendwann",
    GtdState.TRASH_CANDIDATE: "🗑️ Müll-Kandidat",
    GtdState.UNANALYZED: "⏳ Noch nicht analysiert",
}

SPHERE_LABELS_DE: dict[LifeSphere, str] = {
    LifeSphere.BUSINESS: "💼 Business",
    LifeSphere.PRIVATE: "🏠 Privat",
    LifeSphere.IT_SYSTEM: "🛠️ IT / System",
    LifeSphere.MEDIA: "🎬 Medien",
    LifeSphere.SHARED: "🤝 Austausch",
    LifeSphere.UNKNOWN: "❓ Bereich offen",
}

DOC_KIND_LABELS_DE: dict[DocumentKind, str] = {
    DocumentKind.INVOICE_RECEIPT: "🧾 Rechnung/Beleg",
    DocumentKind.DATA_EXPORT_CSV: "📊 Daten/Export",
    DocumentKind.CONTRACT_LEGAL: "📑 Vertrag/Recht",
    DocumentKind.TAX_AUTHORITY: "🏛️ Steuer/Behörde",
    DocumentKind.DOCUMENT_NOTES: "📄 Dokument/Notiz",
    DocumentKind.PHOTO_GRAPHIC: "🖼️ Foto/Grafik",
    DocumentKind.VIDEO_MEDIA: "🎥 Video",
    DocumentKind.AUDIO_VOICE: "🎙️ Audio/Sprache",
    DocumentKind.ARCHIVE_BUNDLE: "📦 Archiv",
    DocumentKind.INSTALLER_BINARY: "💿 Installer",
    DocumentKind.CODE_CONFIG: "💻 Code/Config",
    DocumentKind.UNKNOWN: "❓ Unbekannt",
}


def parse_enum_safe(enum_cls: Any, raw: Any, default: Any) -> Any:
    if isinstance(raw, enum_cls):
        return raw
    if isinstance(raw, str):
        clean = raw.strip().lower()
        for member in enum_cls:
            if member.value == clean:
                return member
    return default


@dataclass(frozen=True, slots=True)
class FileDossier:
    """Content-verified understanding of a single file (keyed by content_sha256)."""

    content_sha256: str
    file_size: int
    extension: str
    understood: bool
    analysis_source: str  # "triage_llm" | "vision_llm" | "audio_llm" | "local_deep" | "unreadable"
    summary_de: str
    gtd_state: GtdState = GtdState.UNANALYZED
    sphere: LifeSphere = LifeSphere.UNKNOWN
    doc_kind: DocumentKind = DocumentKind.UNKNOWN
    entity_tag: str = ""
    detected_date: str = ""
    keywords: tuple[str, ...] = ()
    archive_members_preview: tuple[str, ...] = ()
    suggested_target_host_path: str = ""
    confidence: float = 0.0
    model_used: str = ""
    created_at: str = field(default_factory=_utc_iso)

    def format_badges_de(self) -> tuple[str, ...]:
        """Human-readable GTD + 3-Facet label badges for UI & Markdown."""
        badges: list[str] = [GTD_LABELS_DE.get(self.gtd_state, "⏳ Analyse")]
        if self.sphere != LifeSphere.UNKNOWN:
            badges.append(SPHERE_LABELS_DE[self.sphere])
        if self.doc_kind != DocumentKind.UNKNOWN:
            badges.append(DOC_KIND_LABELS_DE[self.doc_kind])
        if self.entity_tag:
            tag = self.entity_tag if self.entity_tag.startswith("@") else f"@{self.entity_tag}"
            badges.append(tag)
        return tuple(badges)

    def xattr_payload(self) -> dict[str, str]:
        """Compact UTF-8 tag map suitable for lossless Linux extended attributes."""
        tags = [self.gtd_state.value, self.sphere.value, self.doc_kind.value]
        if self.entity_tag:
            tags.append(self.entity_tag.lstrip("@"))
        return {
            "user.hermes.gtd": self.gtd_state.value,
            "user.hermes.sphere": self.sphere.value,
            "user.hermes.kind": self.doc_kind.value,
            "user.xdg.tags": ",".join(t for t in tags if t and t != "unknown"),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "content_sha256": self.content_sha256,
            "file_size": self.file_size,
            "extension": self.extension,
            "understood": self.understood,
            "analysis_source": self.analysis_source,
            "summary_de": self.summary_de,
            "gtd_state": self.gtd_state.value,
            "gtd_label_de": GTD_LABELS_DE.get(self.gtd_state, self.gtd_state.value),
            "sphere": self.sphere.value,
            "sphere_label_de": SPHERE_LABELS_DE.get(self.sphere, self.sphere.value),
            "doc_kind": self.doc_kind.value,
            "doc_kind_label_de": DOC_KIND_LABELS_DE.get(self.doc_kind, self.doc_kind.value),
            "entity_tag": self.entity_tag,
            "detected_date": self.detected_date,
            "keywords": list(self.keywords),
            "archive_members_preview": list(self.archive_members_preview),
            "suggested_target_host_path": self.suggested_target_host_path,
            "confidence": round(self.confidence, 3),
            "model_used": self.model_used,
            "badges_de": list(self.format_badges_de()),
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FileDossier:
        return cls(
            content_sha256=str(data.get("content_sha256") or ""),
            file_size=int(data.get("file_size") or 0),
            extension=str(data.get("extension") or ""),
            understood=bool(data.get("understood", False)),
            analysis_source=str(data.get("analysis_source") or "local_deep"),
            summary_de=str(data.get("summary_de") or ""),
            gtd_state=parse_enum_safe(GtdState, data.get("gtd_state"), GtdState.UNANALYZED),
            sphere=parse_enum_safe(LifeSphere, data.get("sphere"), LifeSphere.UNKNOWN),
            doc_kind=parse_enum_safe(DocumentKind, data.get("doc_kind"), DocumentKind.UNKNOWN),
            entity_tag=str(data.get("entity_tag") or "").strip(),
            detected_date=str(data.get("detected_date") or "").strip(),
            keywords=tuple(str(k) for k in (data.get("keywords") or ()) if k),
            archive_members_preview=tuple(str(m) for m in (data.get("archive_members_preview") or ()) if m),
            suggested_target_host_path=str(data.get("suggested_target_host_path") or ""),
            confidence=float(data.get("confidence") or 0.0),
            model_used=str(data.get("model_used") or ""),
            created_at=str(data.get("created_at") or _utc_iso()),
        )
