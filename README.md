<!--
Modifications Copyright (c) 2026 creatiVision
Original Work Copyright (c) Gregory Horn and contributors
Licensed under the Apache License, Version 2.0 (the "License").
You may obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
In accordance with Section 4(b) of the Apache 2.0 License, this file and the repository
have been modified to expand the project from hermes-drive-index into hermes-auto-organizer.
-->

# Hermes Auto-Organizer & Drive Index

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/)
[![PostgreSQL](https://img.shields.io/badge/database-PostgreSQL_16_%2B_pgvector_HNSW-336791)](https://github.com/pgvector/pgvector)
[![SQLite FTS5](https://img.shields.io/badge/legacy_search-SQLite_FTS5-00bcd4)](https://www.sqlite.org/fts5.html)
[![Hermes Agent](https://img.shields.io/badge/Hermes_Agent-plugin-8a2be2)](https://github.com/NousResearch/hermes-agent)

> **Autonomous, rule-based file management, semantic clustering, and private document search engine for the NousResearch Hermes Agent.**

---

## Attribution & Project Lineage

This project is an authorized fork and extension of [`hermes-drive-index`](https://github.com/gregoryhorn/hermes-drive-index), originally created by **Gregory Horn and contributors** under the Apache License, Version 2.0.

- **Upstream Repository:** https://github.com/gregoryhorn/hermes-drive-index
- **Fork & Extension:** Developed by **creatiVision** under the Apache License, Version 2.0.
- **Prominent Notice of Modifications:** In compliance with Section 4 of the Apache 2.0 License, substantial modifications and additions have been introduced:
  1. Expansion from Google Drive FTS5 indexing into a full multi-root, local and cloud storage auto-organizer (`hermes-auto-organizer`).
  2. Dual-State Architecture ($\mathcal{S}_{\text{now}} \xrightarrow{\mathcal{R}} \mathcal{S}_{\text{ideal}}$) powered by semantic clustering and deterministic rule compilation.
  3. Relational and vector persistence layer utilizing **PostgreSQL 16 + pgvector with HNSW indexing**.
  4. Content-Hash Cache Pattern (two-tier probe + streamed SHA-256) for zero-redundancy multi-modal extraction.
  5. Multi-modal parsers for CAD/drawings (`.dwg`, `.dxf`), documents (`.pdf`, `.docx`), audio stems (`mutagen`), and video containers (`ffprobe`).
  6. Interactive Obsidian Vault integration (real-time Markdown dashboards, taxonomy maps, and dry-run checklists).
  7. Atomic execution engine featuring cross-device (`EXDEV`) copy-verify-trash and full LIFO rollback ledger.
  8. Full retention of original Google Drive search, local drive indexing, selective sync, and cleanup skills.
  9. Original `LICENSE` is retained in full; attribution details are recorded in `NOTICE`.

---

## Why Hermes Auto-Organizer?

Modern workflows scatter critical documents across local partitions (NVMe, SSDs, external backup drives), network mounts, and Google Drive accounts. Traditional indexing aids lookup, but storage inevitably deteriorates into cluttered "dump zones" (`~/Downloads`, `~/Desktop`) with broken hierarchies, near-duplicates, and untracked versions.

**Hermes Auto-Organizer solves this without permitting chaotic, hallucinated file moves:**

```
       [ Local Drives / GDrive / Network Mounts ]
                          │
                          ▼ (Background Ingestion Worker)
               [ Multi-Modal Parsers ]
                          │
                          ▼
            [ PostgreSQL + pgvector DB ]
           /                            \
(Now-State Metadata)             (Content Embeddings)
           \                            /
            ▼                          ▼
       [ Structural Analyzer & Cluster Engine ]
                          │
                          ▼
        [ Synthesized "Ideal Tree" Ontology ]
                          │
                          ▼
          [ Obsidian Vault Sync & Visualizer ]
                          │
                          ▼ (Hermes Interactive Chat)
             [ User Rule Approval Loop ]
                          │
             [ Approved Rules Store ]
                          │
                          ▼
                 [ Dry-Run Manifest ]
                          │ (User Approves Chunk)
                          ▼
             [ Atomic Execution Engine ]
                          │
            [ LIFO Rollback Audit Buffer ]
```

1. **The "Now-State" ($\mathcal{S}_{\text{now}}$):** Physical reality across all storage roots (paths, hashes, sizes, MIME types, metadata).
2. **The "Ideal Tree" ($\mathcal{S}_{\text{ideal}}$):** Synthesized target ontology derived by clustering semantic file embeddings and learning historical path naming conventions.
3. **The Deterministic Bridge ($\mathcal{R}$):** The system **never** permits unconstrained, hallucinated file moves. The LLM acts solely as a compiler from semantic clusters into deterministic match-and-move rules that require explicit user approval via Hermes chat before execution.

---

## Key Features

### 1. Storage Intelligence & Ingestion
- **Multi-Root Support:** Ingest and index local directories, external mounts, and Google Drive roots under unified namespaces.
- **Two-Tier Content Addressing:** Fast change-detection probe ($O(1)$ head/tail `xxHash64` + size + mtime) paired with streamed chunked `SHA-256` for exact deduplication.
- **Content-Hash Extraction Cache:** Heavy operations (PDF parsing, OCR, CAD layer extraction, LLM summaries) are keyed by SHA-256—moving or renaming a 500 MB file incurs **zero** re-extraction or re-embedding cost.
- **Multi-Modal Extractors:**
  - *CAD / Architecture:* `.dwg`, `.dxf` via `ezdxf` and fallback converter.
  - *Documents:* `.pdf`, `.docx`, `.md`, `.txt` via `pypdf` with optional OCR (`ocrmypdf`, `tesseract`).
  - *Audio / Stems:* `.mp3`, `.flac`, `.wav`, `.m4a` via `mutagen`.
  - *Video / Renders:* `.mp4`, `.mov`, `.mkv` via `ffprobe`.

### 2. Semantic Clustering & Rule Engine
- **PostgreSQL 16 + pgvector (HNSW):** High-dimensional cosine distance similarity search with real-time incremental indexing.
- **Density-Based Clustering:** Agglomerative and HDBSCAN grouping of semantic centroids.
- **Deterministic Rule Compiler:** Synthesizes parametric rules (`organization_rules`) with structured matching conditions and path templates (e.g. `Projects/{client}/{year}/CAD/{file_name}`).
- **Strict State Machine:** Rules transition explicitly through `DRAFT` $\to$ `DRY_RUN_VERIFIED` $\to$ `USER_APPROVED` $\to$ `EXECUTED`.

### 3. Strict Safety Guardrails & Atomic Execution
- **Zero Unattended Deletions:** System reorganizes and archives. Permanent `rm` is forbidden; local operations use system trash (`gio trash` / `send2trash`).
- **Cross-Device Move Guard (`EXDEV`):** Atomic two-phase copy $\to$ SHA-256 verification $\to$ atomic rename $\to$ trash source for cross-partition moves.
- **Collision Avoidance:** Collision-safe non-overwriting rename policy (`{name}_conflict_{timestamp}_{hash}.{ext}`).
- **LIFO Rollback Ledger:** Every executed move is atomically committed to `execution_log`, enabling instant one-command rollbacks.

### 4. Interactive Obsidian Vault Visualizer
- Maintains live Markdown dashboards in `<Obsidian_Vault>/Auto-Organizer/`:
  - `📊 Current State Overview.md`: Root metrics, scan health, unorganized dump file tallies.
  - `🗺️ Ideal Taxonomy Map.md`: Synthesized target hierarchy with wikilinks and item counts.
  - `📋 Pending Moves.md`: Dry-run results formatted as interactive Markdown checklists.
  - `⚠️ Redundancies and Conflicts.md`: Detailed duplicate hash reports across local drives and Google Drive.

### 5. Retained Core Drive Index & Cleanup Skills
- **Google Drive SQLite FTS5 Search:** Full-text snippet search and direct Drive web links.
- **Selective Sync Engine:** Granular bi-directional folder syncing with conflict resolution.
- **File Organizer Skills:** Full suite of standalone cleanups (`file-organizer`, `auto-organize-downloads`, `duplicate-detector`, `intelligent-document-organizer`, `old-file-cleanup`).

---

## Architecture (KISS · Hexagonal / Ports & Adapters)

> **Detailed Architecture Documentation:** See **[docs/architecture.md](docs/architecture.md)** for the full architectural blueprint, all 12 Global System Rules, Mermaid sequence/component diagrams, API router contracts, and frontend build documentation.

The application is cleanly separated into **two independent program areas** (plus a compact System/Mounts view) with zero cross-gating:

1. **🗂️ Program Area 1 — File Organization (`OrganizerSessionService`, `/organizer/*`)**:
   - **Tree-First Profiling**: Reads existing subdirectories via `RecursiveSubtreeProfiler`; organized subfolders stay untouched while loose top-folder files act as an inbox routed into matching existing folders.
   - **Per-Drive Live Concept Summary (`DriveConceptSummary`)**: Generates a plain-German summary of the detected folder philosophy for user review before sorting.
   - **Mandatory Pre-Sort KISS Logic Check (`StructureLogicChecker`)**: Flags redundant sibling folders, empty "Russian doll" chains, excessive nesting (> 4 levels), mixed sort axes (years + topics + file types), and empty/1-file micro-folders before moving any file.
   - **Full-Host-Path Expandable Plan (`ChangeManifest`)**: Every group expands down to individual files with unabbreviated host paths, per-file Include/Exclude checkboxes, top-folder pinning, and sync/collision badges.
   - **1-Switch Control (`Manual Review` ↔ `Auto-Sort`)**: `Auto-Sort` is locked until ≥ 1 real run is manually accepted and automatically downgrades back to `Manual Review` on any error, rollback, or tree drift (`run_evaluator.py`).
   - **Atomic Execution & LIFO Rollback**: All moves execute via `AtomicExecutionRunner` with pre/post SHA-256 verification and `send2trash` safety.

2. **☁️ Program Area 2 — Sync & Mirror (`SyncMirrorService`, `/mirror/*`)**:
   - **Google Drive Mirror (Active)**: 3-way integrity verification (`Local ↔ Sync Snapshot ↔ Google Drive`), duplicate-free in-place `files().update()`, per-file conflict resolution, and strict Deletion-Guard.
   - **Syncthing LAN-Mesh (Read-Only Monitor)**: Reads local Syncthing configuration and warns whenever a folder overlaps with an active Google Drive mirror; provides `SyncGuard` badges to the File Organizer.

```text
src/
├── hermes_auto_organizer/
│   ├── domain/                         # Pure business entities & policies (zero I/O, zero framework imports)
│   │   ├── models.py                   # StorageRoot, FileNode, Rule, MoveIntent, ExecutionRecord
│   │   ├── policies.py                 # BoundaryPolicy, CollisionPolicy, DiskCleaningPolicy
│   │   ├── structure_logic.py          # Pre-Sort KISS Logic Checker (5 anti-KISS detectors)
│   │   ├── change_manifest.py          # ChangeManifest, PlannedFileAction, DriveConceptSummary
│   │   └── run_evaluator.py            # First-Run Acceptance Gate & Post-Run Re-Evaluation
│   ├── application/use_cases/
│   │   ├── organizer_session.py        # Unified Tree-First evaluation, atomic execution & LIFO rollback
│   │   ├── sync_mirror_service.py      # Standalone 3-way GDrive Mirror + Syncthing overlap monitor
│   │   └── ...                         # Subtree profiler, disk analyzer, LAN mesh, SSH inspection
│   ├── infrastructure/                 # Concrete adapters (AtomicExecutionRunner, DB, Docker mounts, parsers)
│   ├── adapters/                       # Inbound CLI (`hermes-organizer`) & Hermes Agent RPC tools
│   └── dashboard/
│       ├── plugin_api.py               # FastAPI aggregator mounting modular routers
│       ├── routers/                    # organizer_router.py, mirror_router.py, system_router.py
│       ├── frontend/src/               # Modular JSX UI (esbuild -> ../dist/index.js)
│       └── dist/                       # Prebuilt IIFE plugin bundle (index.js, style.css)
└── hermes_drive_index/                 # Retained core SQLite FTS5 search & 3-way selective sync engine
```

---

## Installation & Setup

### Requirements
- Python 3.11+
- PostgreSQL 16 with `pgvector` extension enabled (`shared-pg` Docker container or local instance)
- Optional CLI helpers: `ffprobe`, `dwg2dxf`, `ocrmypdf`, `tesseract`

### 1. Install Package
```bash
# Clone or navigate to workspace
cd /media/xchg/skripts/skripts-ai/hermes_gdrive_index_fork+localdrives

# Install dependencies in virtual environment
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev,test]'
```

### 2. Configure Database & Environment
Set environment variables or create a `.env` file:
```bash
HERMES_DB_HOST=localhost
HERMES_DB_PORT=5432
HERMES_DB_USER=postgres
HERMES_DB_PASSWORD=secret
HERMES_DB_NAME=hermes_organizer
HERMES_OBSIDIAN_VAULT=/media/xchg/ai-knowledge-base/obsidian-vault
```

### 3. Run Database Migrations
```bash
python -m hermes_auto_organizer.infrastructure.db.migrations
```

### 4. Enable Hermes Agent Plugin
In `~/.hermes/config.yaml`:
```yaml
plugins:
  enabled:
    - auto_organizer
    - drive_index
```

---

## CLI Usage

```bash
# Ingest and scan a local storage root
hermes-organizer ingest --root /media/work-data/002_cv-projects --name projects

# Analyze clusters and synthesize Ideal Tree
hermes-organizer analyze --synthesize-rules

# Export status and proposed taxonomy to Obsidian Vault
hermes-organizer sync-obsidian

# Run dry-run verification for a staged rule
hermes-organizer dry-run --rule-id <UUID>

# Execute an approved batch with atomic rollback safety
hermes-organizer execute --rule-id <UUID> --batch-size 50

# Revert a previously executed batch (LIFO rollback)
hermes-organizer rollback --batch-id <UUID>
```

---

## Dashboard Web Plugin — Step-by-Step User Guide

The Hermes Auto-Organizer Dashboard Plugin integrates seamlessly into the Hermes Agent Web Dashboard (`http://localhost:9119/organizer`).

### 1. Opening the Web Interface
- **Direct URL**: Open your browser at [http://localhost:9119/organizer](http://localhost:9119/organizer).
- **Navigation via Sidebar**: Click **Plugins** in the left sidebar, then select **Auto Organizer** (or click the top-bar tab `Auto Organizer`).
- **Troubleshooting Black Screen / Browser Cache**: If you see a blank or black screen, your browser is holding cached JavaScript assets from an earlier version. Perform a **hard reload**:
  - **Chrome / Firefox / Edge**: Press `Ctrl + Shift + R` or `Ctrl + F5` (on Mac: `Cmd + Shift + R`).
  - Or test in an Incognito / Private browsing window.

---

### 2. KISS v3 1-Page Organization Flow (Intent Gate · Understand-First GTD · Continuous Learning)

The dashboard organizes your files in three clearly decoupled top-level areas (**🗂️ Dateiorganisation**, **☁️ Sync & Mirror**, **⚙️ System**):

#### Zone 0 & Gate 1 · Global Multi-Drive Concept & Structure-Intent Audit
- **Zero Hardcoding**: Dynamically discovers all mounted drives, XDG user folders (`Downloads`, `Desktop`, etc.), Syncthing LAN folders, and active Hermes profile AI models (`config.yaml` Vision / Audio / Triage slots).
- **Gate 1 — Question Existing Structure First**: Infers `FolderIntent`s (`Business | Privat | IT | Medien`, allowed/forbidden document kinds) and raises targeted 1-click clarification questions for ambiguous drives or cross-drive duplicate folders **before** sorting unlocks.
- **Automatic Storage Roles (User-Overridable)**:
  - **`📥 Eingangs-Dumpzone`** (e.g. `Downloads`, `Schreibtisch`): Files and dropped folders (`MOVE_DIR`) are **never** stored in local subfolders of the dumpzone — they always route **out** to matching `TARGET_DRIVE`s.
  - **`🗄️ Ziel-Laufwerk`**: Structured drives whose Level-1 & Level-2 folders form the global destination catalog. Misplaced files can also route cross-drive (`🔀 Cross-Drive`).
  - **`🔒 Geschützt`**: Technical/agent workspaces excluded from automatic sorting.

#### Parallel Background Worker · Understand-First (`FileDossier`) & GTD Pre-Labeling
- **Real Content Before Routing**: A pauseable, throttled background worker inspects actual file contents (PDF/DOCX text & tables, CSV columns/rows, ZIP/TAR contents without unpacking, and images/videos/audio via `ffmpeg` + Hermes Vision/Audio/Triage models), cached permanently by SHA-256 (+ optional lossless Linux `xattr` tags).
- **GTD + 3-Facet Pre-Labels**: Filter any inbox by **`⚡ Zu erledigen`**, **`📂 Projektmaterial`**, **`📚 Referenz / Ablage`**, **`⏳ Irgendwann`**, or **`🗑️ Müll-Kandidat`**, combined with sphere (`💼 Business`, `🏠 Privat`, `🛠️ IT`, `🎬 Medien`), document kind, and `@Entity` tag. Unreadable/unanalyzed files are **never guessed from filenames**.

#### Zone 1–3 · Guarded Routing (`FilingConstitution`) & Continuous Learning (`👎 Falsch / Korrigieren`)
- **Hard Filing Constitution**: Blocks date-only matches (`2026` alone never routes a file), enforces Business/Private separation, and strictly forbids spreadsheets/invoices/code inside photo/video folders.
- **Continuous Learning**: Click **`👎 Falsch / Korrigieren`** on any file row to pick the right folder/label, add a brief reason, and save a **Positive Rule**, a **`🚫 Nie-wieder` Negative Block**, and a **Few-Shot Feedback Example** — refreshing the plan immediately.

#### Zone 1 · Arbeitsordner, 2-Stufen-Kaskade & Modus
- **2-Stage Granularity Cascade**:
  - **`📦 Stufe 1: Erst grob (Ebene-1-Hauptordner)`**: Route files first to their target drive and Level-1 top folder.
  - **`🎯 Stufe 2: Fein (bis Unterordner)`**: Route directly into matching Level-2/3 subfolders (with automatic Level-1 fallback).
- **1-Switch Autonomy Control**: Starts strictly in **`👁️ Manuell prüfen`**; **`⚡ Auto-Sort (≥90%)`** unlocks only after at least one manually accepted real run (`accepted_runs_count >= 1`) and automatically downgrades on any error, rollback, or folder drift.

#### Zone 2 & 3 · Per-Drive Concept, KISS Pre-Sort Check & Expandable File Plan
- **Full Host-System Paths Only**: Every source and destination displays the complete, untruncated host path (`word-break: break-all`) with 1-click copy buttons.
- **Per-File Checkboxes & Pinning**: Exclude individual files, assign manual targets to `❓ Unklar` files, or permanently pin files in the top folder.
- **On-Demand Multimodal Content Inspection (`🤖 Hermes-KI`)**: For cryptic photos (`IMG_*.jpg`), videos (`VID_*.mp4`), voice memos (`audio_*.m4a`), or scans, click **`🤖 Unklare Medien per Hermes-KI prüfen`** — `ffmpeg`/`ffprobe` extracts compact preview keyframes or 35s audio snippets, delegates analysis to the Vision/Audio models defined in your active Hermes profile, caches results by SHA-256, and immediately updates the sorting plan.

#### Zone 4 · Atomic SHA-256 Execution & 1-Click LIFO Rollback
- Every move executes through `AtomicExecutionRunner` with pre/post SHA-256 verification, cross-device (`EXDEV`) copy-verify-trash safety (`send2trash` / `.hermes_trash` — never permanent `rm`), and a 1-click LIFO rollback ledger.

#### Standalone Program Area: ☁️ Sync & Mirror
- Completely independent of file-organizer gating: 3-way Google Drive diff (`Local ↔ Snapshot ↔ GDrive`), duplicate-free in-place Drive updates, Deletion-Guard, and read-only Syncthing LAN overlap monitoring.

---

### 3. Multi-Computer Tree & Radar Window (🌐 Global File System)

Click the top-bar button **"🌐 Multi-Computer Tree & Radar (5 Hosts)"** at any time to open the full-screen system explorer:

1. **🕸️ `folders2graph` Obsidian-Graph View**:
   - Modeled after the Obsidian [folders2graph](https://github.com/Ratibus11/folders2graph) plugin.
   - **Weighted Nodes**: Hub folders with more descendants scale up logarithmically (`radius = 11 + log2(N+1)*3`), making large data directories immediately visible.
   - **Subtree Folding**: Click any folder node to collapse its subtree (renders with a glowing halo and a `+N` count pill). Click again or `Shift + Click` to unfold recursively.
   - **Dynamic Physics & HUD Controls**: Zoom, pan, drag nodes, `Auto-Fit`, `[+] Alles`, `[-] Nur Mounts`, and search filter.
2. **🌲 Realer Dateibaum**:
   - Hierarchical collapsible directory tree displaying exact host mounts (`/media/...`, `/home/...`).
   - Shows active backup protection badges (🛡️ `pg-backup.sh`, `docker-backup.sh`, `rclone`) and Syncthing sync state.
3. **🌐 Multi-Computer Radar**:
   - Visualizes LAN topology across machines (`kimi-laptop`, `kimi-debian1`, `agy-laptop`, `agy-debian1`, `hermes-laptop`) and their synchronized P2P Syncthing folders.

---

### 4. Interactive State Switching & Hover Rollover

- **Mouse Rollover (Hover-Card)**: Moving your cursor over any folder or file displays the `SyncRolloverTooltip`:
  - Indicates whether proposed moves or Syncthing transfers exist.
  - Displays target destination path, rule matches, file sizes, permissions, and indexing state.
- **Strict Color Rules**:
  - 🟢 **Grün (`approved`)**: Genehmigt & aktiv einbezogen.
  - 🟡 **Gelb (`proposed`)**: Als Vorschlag für Synchronisation oder Reorganisation markiert.
  - ⚪ **Grau (`excluded`)**: Nicht einbezogen / explizit ignoriert.
- **Right-Click Context Menu**:
  - **Rechtsklick** auf ein beliebiges Element öffnet das schwebende Obsidian-Kontextmenü.
  - Wählen Sie per Klick 🟢 *Freigeben*, 🟡 *Als Vorschlag* oder ⚪ *Nicht einbezogen*.
  - Änderungen werden sofort in der UI reflektiert und persistent im Backend (`POST /api/plugins/auto-organizer/filesystem-tree/node-switch`) gespeichert.

---

### 5. Automated Web UI Test Harness

To test and debug the web UI without opening a desktop browser, run the included headless Chrome test:
```bash
./scripts/test_web_ui.js
```
This script launches headless Chrome via the Chrome DevTools Protocol (CDP), navigates to `http://127.0.0.1:9119/organizer`, tests all modals, canvas renders, right-click context menus, and captures diagnostic screenshots in `/tmp/screen_organizer.png`, `/tmp/screen_f2g.png`, and `/tmp/screen_context_menu.png`.


---

## Testing & Quality Assurance

Run the test suite:
```bash
.venv/bin/pytest -q
```

The test suite includes:
- Unit tests for domain models and policies.
- Two-tier hashing verification and extraction cache benchmarks.
- Cross-device `EXDEV` move and collision safety tests.
- Public-data guard checks preventing leakage of private tokens or credentials.

---

## License & Attribution

This project is licensed under the **Apache License, Version 2.0**.
See the [LICENSE](LICENSE) file for the full license text.

- Original Work Copyright (c) Gregory Horn and contributors (`hermes-drive-index`).
- Modifications and Additions Copyright (c) 2026 creatiVision (`hermes-auto-organizer`).
- Detailed attributions and third-party notices are maintained in [NOTICE](NOTICE).
