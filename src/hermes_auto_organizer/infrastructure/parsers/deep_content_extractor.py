"""
Deep Local Content Extractor for FileDossier Construction (Documents, Tables, Archives, Code).

Reads real internal content safely in memory (zero extraction to disk, zero modification):
- PDF (first 2 pages + PDF metadata via pypdf)
- DOCX (paragraphs + table headers/rows via python-docx)
- CSV / TSV (column headers + sample data rows)
- ZIP / TAR / TGZ (archive table of contents + in-memory preview of inner PDF/text!)
- EML / XML / JSON / TXT / MD / Code
- Strict security skip-list (.env, *secret*, *token*, .ssh, .gnupg, credentials*)

Copyright (c) 2026 creatiVision
Licensed under the Apache License, Version 2.0 (the "License").
See LICENSE in the repository root for license information.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
import email
import io
import logging
from pathlib import Path
import re
import tarfile
import zipfile

from hermes_auto_organizer.domain.file_dossier import (
    DocumentKind,
    FileDossier,
    GtdState,
    LifeSphere,
)

logger = logging.getLogger("hermes_auto_organizer.parsers.deep_content_extractor")

_SENSITIVE_NAME_RE = re.compile(
    r"(^\.env(\..+)?$|secret|token|credential|id_rsa|id_ed25519|\.pem$|\.key$|\.kdbx$)",
    re.IGNORECASE,
)
_RE_ISO_DATE = re.compile(r"\b(20\d{2}[-_](?:0[1-9]|1[0-2])(?:[-_](?:0[1-9]|[12]\d|3[01]))?)\b")
_RE_DE_DATE = re.compile(r"\b([0-3]?\d\.[01]?\d\.(20\d{2}))\b")
_RE_YEAR = re.compile(r"\b(20\d{2})\b")

INSTALLER_EXTS = frozenset({".deb", ".rpm", ".appimage", ".dmg", ".pkg", ".msi", ".exe", ".iso", ".apk"})
CODE_EXTS = frozenset({".py", ".js", ".jsx", ".ts", ".tsx", ".sh", ".sql", ".go", ".rs", ".java", ".c", ".cpp", ".css", ".html"})
ARCHIVE_EXTS = frozenset({".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz"})
TEXT_EXTS = frozenset({".txt", ".md", ".rst", ".json", ".yaml", ".yml", ".xml", ".log", ".ini", ".toml"})
SPREADSHEET_EXTS = frozenset({".csv", ".tsv"})
IMAGE_EXTS = frozenset({".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif", ".gif", ".svg"})
VIDEO_EXTS = frozenset({".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"})
AUDIO_EXTS = frozenset({".mp3", ".m4a", ".wav", ".ogg", ".flac", ".aac", ".opus"})


@dataclass(frozen=True, slots=True)
class RawExtractedContent:
    """Structured in-memory content probe ready for LLM triage or deterministic fallback."""

    readable: bool
    media_category: str  # "document" | "spreadsheet" | "archive" | "installer" | "code" | "image" | "video" | "audio" | "sensitive" | "unknown"
    excerpt_text: str
    archive_members: tuple[str, ...] = ()
    detected_date: str = ""
    skip_reason: str = ""


def is_sensitive_path(path: Path) -> bool:
    parts_lower = {p.lower() for p in path.parts}
    if {".ssh", ".gnupg", "päswörds"} & parts_lower:
        return True
    return bool(_SENSITIVE_NAME_RE.search(path.name))


def _extract_date_hint(*texts: str) -> str:
    for t in texts:
        if not t:
            continue
        m_iso = _RE_ISO_DATE.search(t)
        if m_iso:
            return m_iso.group(1).replace("_", "-")
        m_de = _RE_DE_DATE.search(t)
        if m_de:
            return m_de.group(2)
    for t in texts:
        if not t:
            continue
        m_yr = _RE_YEAR.search(t)
        if m_yr:
            return m_yr.group(1)
    return ""


def _read_pdf_bytes(raw_bytes: bytes, max_chars: int = 3000) -> str:
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(raw_bytes), strict=False)
    meta_parts: list[str] = []
    if reader.metadata:
        for k in ("/Title", "/Subject", "/Author"):
            val = reader.metadata.get(k)
            if val:
                meta_parts.append(f"{k.lstrip('/')}: {val}")
    page_texts: list[str] = []
    for page in reader.pages[:2]:
        txt = (page.extract_text() or "").strip()
        if txt:
            page_texts.append(txt)
    combined = ("\n".join(meta_parts) + "\n" + "\n".join(page_texts)).strip()
    return combined[:max_chars]


def extract_raw_content(path: Path, *, max_chars: int = 3000) -> RawExtractedContent:
    """Safely inspect real file content without modifying or unpacking anything on disk."""
    if is_sensitive_path(path):
        return RawExtractedContent(
            readable=False,
            media_category="sensitive",
            excerpt_text="",
            skip_reason="Sensibler Sicherheits-/Schlüsselpfad (geschützt).",
        )

    if not path.exists() or not path.is_file():
        return RawExtractedContent(readable=False, media_category="unknown", excerpt_text="", skip_reason="Datei fehlt.")

    name_lower = path.name.lower()
    ext = path.suffix.lower()
    if name_lower.endswith((".tar.gz", ".tar.bz2", ".tar.xz")):
        ext = ".tar.gz"

    try:
        size = path.stat().st_size
    except OSError as exc:
        return RawExtractedContent(readable=False, media_category="unknown", excerpt_text="", skip_reason=str(exc))

    if size == 0:
        return RawExtractedContent(readable=False, media_category="unknown", excerpt_text="", skip_reason="Leere Datei (0 Bytes).")

    # Media categories delegated to MultimodalMediaInspector (except SVG which is XML text!)
    if ext in IMAGE_EXTS and ext != ".svg":
        return RawExtractedContent(
            readable=True,
            media_category="image",
            excerpt_text="",
            detected_date=_extract_date_hint(path.name),
        )
    if ext in VIDEO_EXTS:
        return RawExtractedContent(
            readable=True,
            media_category="video",
            excerpt_text="",
            detected_date=_extract_date_hint(path.name),
        )
    if ext in AUDIO_EXTS:
        return RawExtractedContent(
            readable=True,
            media_category="audio",
            excerpt_text="",
            detected_date=_extract_date_hint(path.name),
        )

    # Installers / OS images
    if ext in INSTALLER_EXTS:
        return RawExtractedContent(
            readable=True,
            media_category="installer",
            excerpt_text=f"Installationspaket / System-Image: {path.name} ({size} Bytes)",
            detected_date=_extract_date_hint(path.name),
        )

    # ZIP / TAR archives -> inspect table of contents + inner small document in memory!
    if ext == ".zip" or zipfile.is_zipfile(path):
        try:
            with zipfile.ZipFile(path, "r") as zf:
                infos = zf.infolist()
                members = tuple(i.filename for i in infos if not i.is_dir())[:30]
                inner_snippets: list[str] = []
                for info in infos[:5]:
                    if info.is_dir() or info.flag_bits & 0x1:  # encrypted entry
                        continue
                    if info.file_size > 3 * 1024 * 1024:
                        continue
                    inner_ext = Path(info.filename).suffix.lower()
                    if inner_ext in TEXT_EXTS or inner_ext in SPREADSHEET_EXTS:
                        raw = zf.read(info.filename)[:2048].decode("utf-8", errors="ignore").strip()
                        if raw:
                            inner_snippets.append(f"[{info.filename}]: {raw[:600]}")
                    elif inner_ext == ".pdf":
                        try:
                            pdf_txt = _read_pdf_bytes(zf.read(info.filename), max_chars=900)
                            if pdf_txt:
                                inner_snippets.append(f"[{info.filename}]: {pdf_txt}")
                        except Exception:
                            pass
                toc_str = f"ZIP-Archiv ({len(infos)} Einträge): " + ", ".join(members[:15])
                if inner_snippets:
                    toc_str += "\nInhaltsvorschau aus Archiv:\n" + "\n".join(inner_snippets)
                return RawExtractedContent(
                    readable=bool(members),
                    media_category="archive",
                    excerpt_text=toc_str[:max_chars],
                    archive_members=members,
                    detected_date=_extract_date_hint(path.name, toc_str),
                )
        except Exception as exc:
            return RawExtractedContent(
                readable=False,
                media_category="archive",
                excerpt_text="",
                skip_reason=f"Archiv nicht lesbar: {exc}",
            )

    if ext in {".tar", ".tar.gz", ".tgz"} or name_lower.endswith((".tar.gz", ".tgz")):
        try:
            with tarfile.open(path, "r:*") as tf:
                names = tuple(m.name for m in tf.getmembers()[:30] if m.isfile())
                toc_str = f"TAR-Archiv: {', '.join(names[:15])}"
                return RawExtractedContent(
                    readable=bool(names),
                    media_category="archive",
                    excerpt_text=toc_str[:max_chars],
                    archive_members=names,
                    detected_date=_extract_date_hint(path.name, toc_str),
                )
        except Exception as exc:
            return RawExtractedContent(readable=False, media_category="archive", excerpt_text="", skip_reason=str(exc))

    # PDF documents
    if ext == ".pdf":
        if size > 25 * 1024 * 1024:
            return RawExtractedContent(
                readable=False,
                media_category="document",
                excerpt_text="",
                skip_reason="PDF > 25 MB (Scan/Bild-Prüfung erforderlich).",
            )
        try:
            raw_pdf = path.read_bytes()
            txt = _read_pdf_bytes(raw_pdf, max_chars=max_chars)
            if len(txt.strip()) < 15:
                return RawExtractedContent(
                    readable=False,
                    media_category="image",  # Scanned PDF without text layer -> Vision candidate!
                    excerpt_text="",
                    detected_date=_extract_date_hint(path.name),
                    skip_reason="Gescanntes PDF ohne eingebettete Textebene.",
                )
            return RawExtractedContent(
                readable=True,
                media_category="document",
                excerpt_text=txt,
                detected_date=_extract_date_hint(path.name, txt[:800]),
            )
        except Exception as exc:
            return RawExtractedContent(readable=False, media_category="document", excerpt_text="", skip_reason=str(exc))

    # DOCX documents
    if ext == ".docx":
        try:
            from docx import Document

            doc = Document(str(path))
            parts = [p.text.strip() for p in doc.paragraphs[:25] if p.text and p.text.strip()]
            for tbl in doc.tables[:2]:
                for row in tbl.rows[:4]:
                    cells = [c.text.strip() for c in row.cells if c.text and c.text.strip()]
                    if cells:
                        parts.append(" | ".join(cells))
            txt = "\n".join(parts)[:max_chars]
            return RawExtractedContent(
                readable=bool(txt),
                media_category="document",
                excerpt_text=txt,
                detected_date=_extract_date_hint(path.name, txt[:800]),
            )
        except Exception as exc:
            return RawExtractedContent(readable=False, media_category="document", excerpt_text="", skip_reason=str(exc))

    # CSV / TSV spreadsheets
    if ext in SPREADSHEET_EXTS:
        try:
            with path.open("r", encoding="utf-8", errors="ignore", newline="") as fh:
                sample = fh.read(8192)
            lines = [ln for ln in sample.splitlines() if ln.strip()][:8]
            delim = ";" if (lines and lines[0].count(";") > lines[0].count(",")) else ("\t" if ext == ".tsv" else ",")
            parsed_rows = list(csv.reader(lines, delimiter=delim))
            header = parsed_rows[0] if parsed_rows else []
            body_preview = [" | ".join(r[:10]) for r in parsed_rows[1:6]]
            txt = f"CSV-Spalten ({len(header)}): {', '.join(header[:15])}\nBeispieldaten:\n" + "\n".join(body_preview)
            return RawExtractedContent(
                readable=bool(header),
                media_category="spreadsheet",
                excerpt_text=txt[:max_chars],
                detected_date=_extract_date_hint(path.name, sample[:1000]),
            )
        except Exception as exc:
            return RawExtractedContent(readable=False, media_category="spreadsheet", excerpt_text="", skip_reason=str(exc))

    # EML emails
    if ext == ".eml":
        try:
            msg = email.message_from_bytes(path.read_bytes()[:65536])
            subj = str(msg.get("Subject", ""))
            sender = str(msg.get("From", ""))
            dt = str(msg.get("Date", ""))
            body = ""
            if msg.is_multipart():
                for part in msg.walk():
                    if part.get_content_type() == "text/plain":
                        payload = part.get_payload(decode=True) or b""
                        body = payload.decode("utf-8", errors="ignore")[:1500]
                        break
            else:
                payload = msg.get_payload(decode=True) or b""
                body = payload.decode("utf-8", errors="ignore")[:1500]
            txt = f"E-Mail Von: {sender}\nBetreff: {subj}\nDatum: {dt}\n\n{body}".strip()
            return RawExtractedContent(
                readable=bool(subj or body),
                media_category="document",
                excerpt_text=txt[:max_chars],
                detected_date=_extract_date_hint(path.name, dt, body[:400]),
            )
        except Exception as exc:
            return RawExtractedContent(readable=False, media_category="document", excerpt_text="", skip_reason=str(exc))

    # Plain text / JSON / XML / SVG / Code
    if ext in TEXT_EXTS or ext in CODE_EXTS or ext == ".svg":
        try:
            with path.open("rb") as fh:
                txt = fh.read(max_chars).decode("utf-8", errors="ignore").strip()
            cat = "code" if ext in CODE_EXTS else ("image" if ext == ".svg" else "document")
            return RawExtractedContent(
                readable=bool(txt),
                media_category=cat,
                excerpt_text=txt,
                detected_date=_extract_date_hint(path.name, txt[:600]),
            )
        except OSError as exc:
            return RawExtractedContent(readable=False, media_category="unknown", excerpt_text="", skip_reason=str(exc))

    return RawExtractedContent(
        readable=False,
        media_category="unknown",
        excerpt_text="",
        skip_reason=f"Binärformat '{ext or '(ohne Endung)'}' ohne Text-Parser.",
    )


def build_deterministic_local_dossier(
    *,
    path: Path,
    sha256: str,
    raw: RawExtractedContent,
) -> FileDossier:
    """
    Build a content-grounded FileDossier locally (used for installers, offline/test mode,
    or when no LLM slot is reachable). Never guesses if raw.readable is False!
    """
    size = path.stat().st_size if path.exists() else 0
    ext = path.suffix.lower()

    if not raw.readable:
        return FileDossier(
            content_sha256=sha256,
            file_size=size,
            extension=ext,
            understood=False,
            analysis_source="unreadable",
            summary_de=raw.skip_reason or "Dateiinhalt nicht lesbar — bleibt unberührt.",
            gtd_state=GtdState.UNANALYZED,
            sphere=LifeSphere.UNKNOWN,
            doc_kind=DocumentKind.UNKNOWN,
            detected_date=raw.detected_date,
            confidence=0.0,
        )

    if raw.media_category == "installer":
        return FileDossier(
            content_sha256=sha256,
            file_size=size,
            extension=ext,
            understood=True,
            analysis_source="local_deep",
            summary_de=f"Installationspaket / System-Image ({path.name})",
            gtd_state=GtdState.TRASH_CANDIDATE,
            sphere=LifeSphere.IT_SYSTEM,
            doc_kind=DocumentKind.INSTALLER_BINARY,
            detected_date=raw.detected_date,
            keywords=("installer", ext.lstrip(".")),
            confidence=0.92,
        )

    hay = f"{path.stem} {raw.excerpt_text}".lower()

    # Detect concrete DocumentKind from actual content signals
    doc_kind = DocumentKind.DOCUMENT_NOTES
    gtd = GtdState.REFERENCE
    sphere = LifeSphere.UNKNOWN
    entity = ""

    if raw.media_category == "spreadsheet":
        doc_kind = DocumentKind.DATA_EXPORT_CSV
    elif raw.media_category == "archive":
        doc_kind = DocumentKind.ARCHIVE_BUNDLE
    elif raw.media_category == "code":
        doc_kind = DocumentKind.CODE_CONFIG
        sphere = LifeSphere.IT_SYSTEM

    if any(k in hay for k in ("rechnung", "invoice", "quittung", "zahlungsbetrag", "rechnungsnummer", "iban", "mwst", "ust-id")):
        doc_kind = DocumentKind.INVOICE_RECEIPT
        if any(k in hay for k in ("zahlbar bis", "fällig", "bitte überweisen", "due date")):
            gtd = GtdState.ACTIONABLE
    elif any(k in hay for k in ("finanzamt", "steuerbescheid", "umsatzsteuer", "einkommensteuer", "elster", "steuernummer", "datev", "stbar")):
        doc_kind = DocumentKind.TAX_AUTHORITY
        sphere = LifeSphere.BUSINESS
    elif any(k in hay for k in ("vertrag", "mietvertrag", "vereinbarung", "kündigung", "police", "versicherung")):
        doc_kind = DocumentKind.CONTRACT_LEGAL

    if sphere == LifeSphere.UNKNOWN:
        if any(k in hay for k in ("gmbh", "ug", "creativision", "buchhaltung", "openrouter", "stripe", "kunde", "projekt", "angebot", "datev", "dmarc")):
            sphere = LifeSphere.BUSINESS
        elif any(k in hay for k in ("docker", "kubernetes", "python", "api_key", "config", "linux", "grub", "ssl", "certificate")):
            sphere = LifeSphere.IT_SYSTEM
        elif any(k in hay for k in ("privat", "urlaub", "familie", "arzt", "krankenkasse", "wohnung", "schule")):
            sphere = LifeSphere.PRIVATE

    # Extract clean first line summary + top content keywords
    first_line = next((ln.strip() for ln in raw.excerpt_text.splitlines() if ln.strip()), path.name)
    words = [w for w in re.findall(r"[A-Za-zÄÖÜäöüß]{4,}", f"{path.stem} {first_line}") if w.lower() not in {"datei", "dokument", "spalten", "archiv", "einträge"}]
    if words:
        entity = f"@{words[0][:22]}"

    return FileDossier(
        content_sha256=sha256,
        file_size=size,
        extension=ext,
        understood=True,
        analysis_source="local_deep",
        summary_de=first_line[:160],
        gtd_state=gtd,
        sphere=sphere,
        doc_kind=doc_kind,
        entity_tag=entity,
        detected_date=raw.detected_date,
        keywords=tuple(dict.fromkeys(w.lower() for w in words[:8])),
        archive_members_preview=raw.archive_members[:10],
        confidence=0.78,
    )
