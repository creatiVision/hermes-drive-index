# Architektur-Dokumentation: Ansatz A — Hybrid Rule-Guard + LLM-Dossier-Matcher (KISS v3)

> **Status:** Vollständig implementiert & verifiziert auf Branch `feat/ansatz-a-dossier-intent-learning`.  
> **Zukunftspfad für > 10.000 Dateien / LAN-Mesh:** Siehe Branch `plan/ansatz-c-pgvector-centroid-learning`.

---

## 1. Kernprinzipien

1. **Gate 1 — Bestehende Struktur & User-Intent zuerst klären (`StructureIntentService`):**
   - Leitet für alle erkannten Ziel-Laufwerke und Ebene-1-/Ebene-2-Ordner dynamisch ein `FolderIntent` ab (`sphere`, `purpose_de`, `allowed_doc_kinds`, `forbidden_doc_kinds`).
   - Stellt gezielte `IntentQuestion`s nur bei echten Mehrdeutigkeiten (unklare Laufwerksdomänen wie `Dokumente` neben `work-data`/`privat-data`, laufwerksübergreifende Ordner-Duplikate, entpackte Einzel-Export-Ordner).
   - Schützt das Sortieren über ein explizites Readiness-Gate (`is_ready_for_sorting`).

2. **Paralleler, gedrosselter Hintergrund-Worker & GTD-Vorab-Labeling (`BackgroundFileAnalyzer`):**
   - Versteht jede Datei zuerst anhand ihres **echten Inhalts** (`DeepContentExtractor` für PDF, DOCX, CSV/TSV, EML, Text, Code sowie **In-Memory ZIP/TAR-Inhaltsverzeichnisse ohne Entpacken**; `MultimodalMediaInspector` + `ffmpeg`/`ffprobe` für Bilder, Videos und Audio).
   - Vergibt vorab strukturierte **GTD- + 3-Facetten-Labels** (`gtd_state`, `sphere`, `doc_kind`, `entity_tag`), dauerhaft gecacht per `content_sha256` (+ schnellem Stat-Index `file_stat_cache`) in SQLite und optional verlustfrei gespiegelt in Linux-`xattr` (`user.hermes.*`, `user.xdg.tags`).
   - Nicht lesbare oder noch unanalysierte Dateien (`understood = False`) werden **niemals anhand des Dateinamens geraten**, sondern bleiben ehrlich in `❓ Unklar`.

3. **Filing-Konstitution & Continuous Learning (`FilingConstitution` + `LearningService`):**
   - **Deterministische Leitplanken vor jedem Match:** Gelernte Positiv-Regeln → `🚫 Nie-wieder`-Negativ-Constraints → `FilingConstitution` (keine Tabellen/Rechnungen/Code in Medien-/Foto-Ordner, strikte Business-/Privat-Trennung, kein Allein-Match über Jahreszahlen/Daten).
   - **Direktes Feedback (`👎 Falsch / Korrigieren`) an jeder Dateizeile:** Speichert `FeedbackEvent` (Few-Shot-Gedächtnis), optionale Positiv-Regeln, `🚫 Nie-wieder`-Verbote und Label-Korrekturen und bewertet den aktuellen Sortierplan sofort neu.
