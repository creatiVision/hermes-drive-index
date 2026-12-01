"""
Pure Domain Models for Folder Intent, Structure Audit Questions & Filing Constitution (Zero I/O).

Enforces:
1. Step 1 Hard Gate — Clarify ambiguous/conflicting folder intents BEFORE sorting starts.
2. Filing Constitution — Strict semantic & domain guardrails:
   - Never route an unanalyzed/ununderstood file (no blind filename guessing!)
   - Never put spreadsheets/invoices/code into photo/video media folders (and vice versa)
   - Respect Business vs. Private domain separation
   - Never route by date/year overlap alone!

Copyright (c) 2026 creatiVision
Licensed under the Apache License, Version 2.0 (the "License").
See LICENSE in the repository root for license information.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import re
from typing import Any, Sequence

from hermes_auto_organizer.domain.file_dossier import (
    DOC_KIND_LABELS_DE,
    SPHERE_LABELS_DE,
    DocumentKind,
    FileDossier,
    LifeSphere,
    parse_enum_safe,
)
from hermes_auto_organizer.domain.structure_logic import _normalize_tokens

_RE_YEAR_OR_DATE = re.compile(r"^\d{2,4}([-_]\d{1,2})?([-_]\d{1,2})?$")
_STOP_WORDS = frozenset(
    {"der", "die", "das", "und", "mit", "fuer", "von", "aus", "neu", "alt", "copy", "kopie", "final", "export", "data"}
)

NON_MEDIA_DOC_KINDS: frozenset[DocumentKind] = frozenset(
    {
        DocumentKind.INVOICE_RECEIPT,
        DocumentKind.DATA_EXPORT_CSV,
        DocumentKind.CONTRACT_LEGAL,
        DocumentKind.TAX_AUTHORITY,
        DocumentKind.CODE_CONFIG,
        DocumentKind.INSTALLER_BINARY,
    }
)

PURE_MEDIA_DOC_KINDS: frozenset[DocumentKind] = frozenset(
    {
        DocumentKind.PHOTO_GRAPHIC,
        DocumentKind.VIDEO_MEDIA,
        DocumentKind.AUDIO_VOICE,
    }
)


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True, slots=True)
class FolderIntent:
    """Semantic purpose and filing rules of a target drive or Level-1/2 folder."""

    host_path: str
    drive_host_path: str
    name: str
    level: int  # 0 = drive root, 1 = Level 1, 2 = Level 2
    purpose_de: str
    sphere: LifeSphere
    allowed_doc_kinds: tuple[DocumentKind, ...] = ()  # empty = all non-forbidden kinds allowed
    forbidden_doc_kinds: tuple[DocumentKind, ...] = ()
    topic_tokens: tuple[str, ...] = ()
    is_confirmed: bool = False
    is_deprecated_target: bool = False  # True if user marked folder as legacy/do-not-fill
    redirect_to_host_path: str = ""     # If deprecated/duplicate, preferred canonical folder
    source: str = "inferred"            # "inferred" | "user_confirmed" | "learned"
    updated_at: str = field(default_factory=_utc_iso)

    def to_dict(self) -> dict[str, Any]:
        return {
            "host_path": self.host_path,
            "drive_host_path": self.drive_host_path,
            "name": self.name,
            "level": self.level,
            "purpose_de": self.purpose_de,
            "sphere": self.sphere.value,
            "sphere_label_de": SPHERE_LABELS_DE.get(self.sphere, self.sphere.value),
            "allowed_doc_kinds": [k.value for k in self.allowed_doc_kinds],
            "allowed_labels_de": [DOC_KIND_LABELS_DE.get(k, k.value) for k in self.allowed_doc_kinds],
            "forbidden_doc_kinds": [k.value for k in self.forbidden_doc_kinds],
            "forbidden_labels_de": [DOC_KIND_LABELS_DE.get(k, k.value) for k in self.forbidden_doc_kinds],
            "topic_tokens": list(self.topic_tokens),
            "is_confirmed": self.is_confirmed,
            "is_deprecated_target": self.is_deprecated_target,
            "redirect_to_host_path": self.redirect_to_host_path,
            "source": self.source,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FolderIntent:
        allowed = tuple(
            parse_enum_safe(DocumentKind, k, DocumentKind.UNKNOWN)
            for k in (data.get("allowed_doc_kinds") or ())
            if k and k != "unknown"
        )
        forbidden = tuple(
            parse_enum_safe(DocumentKind, k, DocumentKind.UNKNOWN)
            for k in (data.get("forbidden_doc_kinds") or ())
            if k and k != "unknown"
        )
        return cls(
            host_path=str(data["host_path"]),
            drive_host_path=str(data.get("drive_host_path") or data["host_path"]),
            name=str(data.get("name") or ""),
            level=int(data.get("level") or 1),
            purpose_de=str(data.get("purpose_de") or ""),
            sphere=parse_enum_safe(LifeSphere, data.get("sphere"), LifeSphere.UNKNOWN),
            allowed_doc_kinds=allowed,
            forbidden_doc_kinds=forbidden,
            topic_tokens=tuple(str(t) for t in (data.get("topic_tokens") or ()) if t),
            is_confirmed=bool(data.get("is_confirmed", False)),
            is_deprecated_target=bool(data.get("is_deprecated_target", False)),
            redirect_to_host_path=str(data.get("redirect_to_host_path") or ""),
            source=str(data.get("source") or "inferred"),
            updated_at=str(data.get("updated_at") or _utc_iso()),
        )


@dataclass(frozen=True, slots=True)
class IntentQuestionOption:
    """1-click selectable resolution for a structure/intent question."""

    option_id: str
    label_de: str
    sphere: str = ""
    purpose_de: str = ""
    allowed_doc_kinds: tuple[str, ...] = ()
    forbidden_doc_kinds: tuple[str, ...] = ()
    is_deprecated_target: bool = False
    redirect_to_host_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "option_id": self.option_id,
            "label_de": self.label_de,
            "sphere": self.sphere,
            "purpose_de": self.purpose_de,
            "allowed_doc_kinds": list(self.allowed_doc_kinds),
            "forbidden_doc_kinds": list(self.forbidden_doc_kinds),
            "is_deprecated_target": self.is_deprecated_target,
            "redirect_to_host_path": self.redirect_to_host_path,
        }


@dataclass(frozen=True, slots=True)
class IntentQuestion:
    """Targeted clarification question raised by Gate 1 before sorting starts."""

    question_id: str
    host_path: str
    related_host_paths: tuple[str, ...]
    question_type: str  # "AMBIGUOUS_DRIVE_SPHERE" | "CROSS_DRIVE_DUPLICATE" | "MIXED_FOLDER"
    blocking: bool
    title_de: str
    explanation_de: str
    options: tuple[IntentQuestionOption, ...]
    resolved: bool = False
    chosen_option_id: str = ""
    user_note_de: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "question_id": self.question_id,
            "host_path": self.host_path,
            "related_host_paths": list(self.related_host_paths),
            "question_type": self.question_type,
            "blocking": self.blocking,
            "title_de": self.title_de,
            "explanation_de": self.explanation_de,
            "options": [o.to_dict() for o in self.options],
            "resolved": self.resolved,
            "chosen_option_id": self.chosen_option_id,
            "user_note_de": self.user_note_de,
        }


class FilingConstitution:
    """
    Deterministic filing & hierarchy constitution.
    Guarantees domain separation, content-type coherence, and forbids date-only or blind matches.
    """

    @staticmethod
    def check_compatibility(dossier: FileDossier, intent: FolderIntent) -> tuple[bool, str]:
        """Return (is_compatible, rejection_reason_de)."""
        if not dossier.understood:
            return False, "Dateiinhalt noch nicht verlässlich verstanden (kein Raten erlaubt)."

        if intent.is_deprecated_target:
            return False, f"Ordner '{intent.host_path}' ist als geschlossen/Altlast markiert."

        # 1. Explicit forbidden document kinds
        if dossier.doc_kind != DocumentKind.UNKNOWN and dossier.doc_kind in intent.forbidden_doc_kinds:
            return (
                False,
                f"Dokumenttyp '{DOC_KIND_LABELS_DE[dossier.doc_kind]}' ist in '{intent.name}' ausgeschlossen.",
            )

        # 2. Explicit whitelist of allowed document kinds (e.g., pure Photo/Video folders)
        if (
            intent.allowed_doc_kinds
            and dossier.doc_kind != DocumentKind.UNKNOWN
            and dossier.doc_kind not in intent.allowed_doc_kinds
        ):
            # Allow ARCHIVE_BUNDLE into a media-only folder ONLY if the archive actually contains media files!
            allow_media_archive = False
            if dossier.doc_kind == DocumentKind.ARCHIVE_BUNDLE and dossier.archive_members_preview:
                media_exts = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic", ".raw", ".mp4", ".mov", ".mkv", ".mp3", ".wav")
                real_members = [m for m in dossier.archive_members_preview if not m.startswith("__MACOSX/") and not m.split("/")[-1].startswith("._")]
                if real_members and all(m.lower().endswith(media_exts) for m in real_members):
                    allow_media_archive = True
            if not allow_media_archive:
                return (
                    False,
                    f"Ordner '{intent.name}' akzeptiert nur {', '.join(DOC_KIND_LABELS_DE[k] for k in intent.allowed_doc_kinds)}.",
                )

        # 3. Universal Media-Purity Guard: NEVER put CSVs, invoices, contracts, tax, code, installers, or doc-ZIPs into MEDIA folders
        if intent.sphere == LifeSphere.MEDIA:
            if dossier.doc_kind in NON_MEDIA_DOC_KINDS:
                return (
                    False,
                    f"Harte Konstitutions-Regel: '{DOC_KIND_LABELS_DE[dossier.doc_kind]}' darf niemals in einen Medien-/Bilder-Ordner.",
                )
            if dossier.doc_kind == DocumentKind.ARCHIVE_BUNDLE:
                media_exts = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic", ".raw", ".mp4", ".mov", ".mkv", ".mp3", ".wav")
                real_members = [m for m in dossier.archive_members_preview if not m.startswith("__MACOSX/") and not m.split("/")[-1].startswith("._")]
                if not real_members or not all(m.lower().endswith(media_exts) for m in real_members):
                    return (
                        False,
                        "Harte Konstitutions-Regel: Archiv enthält keine reinen Mediendateien (z. B. PDF/Dokumente) → nicht in Medien-/Bilder-Ordner.",
                    )

        # 4. Business vs Private Sphere Separation (when both file and folder have explicit opposing spheres)
        if dossier.sphere == LifeSphere.BUSINESS and intent.sphere == LifeSphere.PRIVATE:
            return False, "Geschäftliche Datei darf nicht in einen rein privaten Ordner sortiert werden."
        if dossier.sphere == LifeSphere.PRIVATE and intent.sphere == LifeSphere.BUSINESS:
            return False, "Private Datei darf nicht in einen rein geschäftlichen Ordner sortiert werden."

        return True, ""

    @staticmethod
    def extract_semantic_tokens(texts: Sequence[str]) -> set[str]:
        """Extract non-date, non-stopword semantic tokens so years/dates NEVER count as topic overlap."""
        out: set[str] = set()
        for txt in texts:
            for tok in _normalize_tokens(txt):
                if len(tok) < 3 or tok in _STOP_WORDS or _RE_YEAR_OR_DATE.match(tok) or tok.isdigit():
                    continue
                out.add(tok)
        return out

    @classmethod
    def score_dossier_against_intent(
        cls,
        dossier: FileDossier,
        intent: FolderIntent,
        *,
        file_name: str = "",
        parent_folder_name: str = "",
    ) -> tuple[float, str]:
        """
        Score a content-understood FileDossier against a compatible FolderIntent.
        Requires genuine semantic/entity/kind alignment — date overlap alone ALWAYS scores 0.0!
        """
        ok, reject_reason = cls.check_compatibility(dossier, intent)
        if not ok:
            return 0.0, reject_reason

        file_sem = cls.extract_semantic_tokens(
            [
                dossier.entity_tag,
                dossier.summary_de,
                *dossier.keywords,
                *dossier.archive_members_preview[:5],
                file_name.rsplit(".", 1)[0] if "." in file_name else file_name,
            ]
        )
        folder_own = cls.extract_semantic_tokens([intent.name])
        folder_all = set(folder_own) | cls.extract_semantic_tokens(
            [parent_folder_name, intent.purpose_de, *intent.topic_tokens]
        )

        overlap_own = sorted(file_sem & folder_own)
        overlap_all = sorted(file_sem & folder_all)

        # Entity tag direct hit (strongest semantic signal!)
        entity_clean = cls.extract_semantic_tokens([dossier.entity_tag])
        entity_hit = bool(entity_clean and (entity_clean & folder_all))

        # Kind specialization hit (e.g. folder explicitly meant for invoices and file IS an invoice)
        kind_specialized_hit = bool(
            intent.allowed_doc_kinds
            and len(intent.allowed_doc_kinds) <= 3
            and dossier.doc_kind in intent.allowed_doc_kinds
        )

        # Without ANY semantic, entity, or specialized-kind overlap -> 0.0 (prevents date-only accidents!)
        if not overlap_all and not entity_hit and not kind_specialized_hit:
            return 0.0, "Keine inhaltliche Themen-Übereinstimmung."

        score = 0.56
        reasons: list[str] = []

        if entity_hit:
            score += 0.22
            reasons.append(f"Entität '{dossier.entity_tag}' passt zu '{intent.name}'")
        elif overlap_own:
            score += 0.19
            reasons.append(f"Thema ({', '.join(overlap_own[:2])}) passt direkt zu '{intent.name}'")
        elif overlap_all:
            score += 0.09
            reasons.append(f"Inhalt ({', '.join(overlap_all[:2])}) passt zum Bereich '{intent.name}'")

        if len(overlap_all) >= 2:
            score += 0.07

        if dossier.sphere != LifeSphere.UNKNOWN and dossier.sphere == intent.sphere:
            score += 0.08
            reasons.append(f"Bereich {SPHERE_LABELS_DE[dossier.sphere]} stimmt überein")

        if kind_specialized_hit:
            score += 0.08
            reasons.append(f"Dokumenttyp {DOC_KIND_LABELS_DE[dossier.doc_kind]} passt zum Ordnerzweck")

        # Year bonus ONLY AFTER semantic topic already matched!
        if dossier.detected_date and len(dossier.detected_date) >= 4:
            yr = dossier.detected_date[:4]
            if yr in intent.name or yr in parent_folder_name:
                score += 0.06
                reasons.append(f"Zeitraum {yr} passt")

        if intent.is_confirmed:
            score += 0.03

        final_score = min(0.98, round(score, 3))
        return final_score, " · ".join(reasons)
