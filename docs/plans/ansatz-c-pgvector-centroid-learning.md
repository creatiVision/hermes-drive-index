# Architektur- & Migrationsplan: Ansatz C — PgVector-Zentroid-Klassifikator mit Online-Feedback-Lernen

> **Status:** Architektur-Plan (noch **nicht** implementiert).  
> **Aktiver Primäransatz:** **Ansatz A** (`feat/ansatz-a-dossier-intent-learning` — Hybrid Rule-Guard + LLM-Dossier-Matcher in SQLite).  
> **Zweck dieses Branches (`plan/ansatz-c-pgvector-centroid-learning`):** Vollständige Spezifikation für ein späteres Upgrade auf hochskalierbares, LAN-übergreifendes Vektor-Zentroid-Lernen in PostgreSQL 16 + `pgvector` (`shared-pg`), ohne die deterministischen Sicherheits-Leitplanken von Ansatz A aufzugeben.

---

## 1. Wann wird Ansatz C aktiviert? (Trigger-Kriterien)

Ansatz A deckt Einzel-Maschinen mit bis zu mehreren Tausend Dateien pro Inbox über SHA-256-Dossier-Cache + deterministische Regeln + LLM-Triage optimal ab. Ein Wechsel/Ausbau auf **Ansatz C** lohnt sich, sobald mindestens eines dieser Kriterien eintritt:

1. **Volumen-Skalierung:** > 10.000 aktive, fortlaufend neu eintreffende Dateien über viele Quellordner hinweg, bei denen LLM-Triage-Matching pro Ordner zu langsam würde.
2. **LAN-Mesh-Gedächtnis (Multi-Host):** Mehrere Maschinen im LAN (`kimi-laptop`, `kimi-debian1`, `hermes-laptop`, …) sollen ein **gemeinsames semantisches Organisations-Gedächtnis** über `shared-pg` (`agent_memory`) teilen.
3. **Feingranulare Sub-Cluster-Erkennung:** Tausende fachlich eng verwandte Dokumente (z. B. 50 verschiedene Bau-/Kundenprojekte derselben Domäne), die sich über dichte semantische Embeddings schärfer trennen lassen als über diskrete Facetten-Tags.

---

## 2. Kernidee: Kein „nackter“ Vektor-Raum, sondern Guarded Rocchio Centroids

Reine Vektor-Ähnlichkeit allein hat eine bekannte Schwäche: Ein CSV-Export zu einem Projekt und ein Foto-Ordner mit ähnlichem Namen können im Embedding-Raum nahe beieinander liegen („Blackbox-Ähnlichkeit“). Deshalb kombiniert **Ansatz C** zwingend die harten Leitplanken aus Ansatz A als **SQL-Pre-Filter** vor jeder Kosinus-Suche:

```
[FileDossier Text + GTD + Sphere + DocKind + Entity]
                         │
                         ▼ (Hermes Embedding Slot, z. B. multilingual-e5-large / 1536-dim)
              [v_file ∈ ℝ^1536 (L2-normiert)]
                         │
                         ▼
   ┌─────────────────────────────────────────────────────┐
   │ Stufe 1: Deterministischer SQL-Guard (0 Unschärfe)  │
   │  • Positive LearnedRules (Sofort-Treffer)           │
   │  • NOT IN NegativeBlock-Präfixe                     │
   │  • sphere IN folder.allowed_spheres                 │
   │  • doc_kind NOT IN folder.forbidden_doc_kinds       │
   └─────────────────────────────────────────────────────┘
                         │ (nur kompatible Zielordner!)
                         ▼
   ┌─────────────────────────────────────────────────────┐
   │ Stufe 2: PgVector HNSW Centroid + Repulsion Score   │
   │  score(f, d) = cos(v_file, c_pos[d])                │
   │                - λ · max(0, cos(v_file, c_neg[d]))  │
   └─────────────────────────────────────────────────────┘
                         │
                         ▼
   ┌─────────────────────────────────────────────────────┐
   │ Stufe 3: LLM-Tie-Breaker bei knappen Top-2 (< 0.06) │
   └─────────────────────────────────────────────────────┘
```

---

## 3. PostgreSQL-Schema-Erweiterung (`infrastructure/db/schema.sql`)

Aufbauend auf den bestehenden Tabellen `file_embeddings` und `organization_rules`:

```sql
-- 1. Ordner-Zentroide (Positiv-Prototyp + Negativ-Abstoßungsvektor aus Fehlkorrekturen)
CREATE TABLE IF NOT EXISTS folder_intent_centroids (
    folder_host_path      TEXT PRIMARY KEY,
    node_id               TEXT NOT NULL DEFAULT 'local',
    drive_host_path       TEXT NOT NULL,
    sphere                TEXT NOT NULL,
    allowed_doc_kinds     TEXT[] NOT NULL DEFAULT '{}',
    forbidden_doc_kinds   TEXT[] NOT NULL DEFAULT '{}',
    purpose_de            TEXT NOT NULL DEFAULT '',
    model_name            TEXT NOT NULL,
    pos_centroid          vector(1536),
    neg_centroid          vector(1536),
    pos_sample_count      INTEGER NOT NULL DEFAULT 0,
    neg_sample_count      INTEGER NOT NULL DEFAULT 0,
    is_confirmed          BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_folder_centroids_pos_hnsw
    ON folder_intent_centroids USING hnsw (pos_centroid vector_cosine_ops);

-- 2. Feedback-Ledger mit Embedding des korrigierten FileDossiers
CREATE TABLE IF NOT EXISTS routing_feedback_vectors (
    feedback_id             UUID PRIMARY KEY,
    content_sha256          TEXT NOT NULL,
    dossier_text            TEXT NOT NULL,
    dossier_embedding       vector(1536) NOT NULL,
    wrong_folder_host_path  TEXT,
    right_folder_host_path  TEXT,
    user_reason_de          TEXT NOT NULL DEFAULT '',
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_feedback_vectors_hnsw
    ON routing_feedback_vectors USING hnsw (dossier_embedding vector_cosine_ops);
```

---

## 4. Mathematisches Online-Lernen bei `👎 Falsch / Korrigieren` (Modified Rocchio Update)

Wenn der Benutzer einen Vorschlag $d_{\text{wrong}}$ ablehnt und stattdessen $d_{\text{right}}$ wählt, wird der normierte Dossier-Vektor $\mathbf{v} \in \mathbb{R}^{1536}$ ($\|\mathbf{v}\|_2 = 1$) sofort für beide Ordner genutzt:

1. **Attraktion zum richtigen Zielordner $d_{\text{right}}$** (mit gedämpfter Lernrate $\alpha_n = \max(0.08, \frac{1}{n_{\text{pos}} + 2})$):
   $$\mathbf{c}_{\text{pos}}^{\text{new}}(d_{\text{right}}) = \frac{(1 - \alpha_n)\,\mathbf{c}_{\text{pos}}(d_{\text{right}}) + \alpha_n\,\mathbf{v}}{\|(1 - \alpha_n)\,\mathbf{c}_{\text{pos}}(d_{\text{right}}) + \alpha_n\,\mathbf{v}\|_2}$$

2. **Repulsion vom falschen Zielordner $d_{\text{wrong}}$** (Aufbau eines expliziten Negativ-Zentroids $\mathbf{c}_{\text{neg}}(d_{\text{wrong}})$ mit $\beta_m = \max(0.15, \frac{1}{m_{\text{neg}} + 1})$):
   $$\mathbf{c}_{\text{neg}}^{\text{new}}(d_{\text{wrong}}) = \frac{(1 - \beta_m)\,\mathbf{c}_{\text{neg}}(d_{\text{wrong}}) + \beta_m\,\mathbf{v}}{\|(1 - \beta_m)\,\mathbf{c}_{\text{neg}}(d_{\text{wrong}}) + \beta_m\,\mathbf{v}\|_2}$$

3. **Kombinierter Routing-Score** ($\lambda = 0.35$):
   $$S(f, d) = \langle \mathbf{v}_f, \mathbf{c}_{\text{pos}}(d) \rangle - \lambda \cdot \max\bigl(0,\; \langle \mathbf{v}_f, \mathbf{c}_{\text{neg}}(d) \rangle - 0.55\bigr)$$

4. **Revisionssicherheit (Undo / Recompute):** Da jedes Feedback-Event unverändert in `routing_feedback_vectors` gespeichert bleibt, lässt sich jeder Zentroid beim Löschen einer Fehlkorrektur jederzeit exakt aus `(Initialer Ordner-Beschreibung + bestätigten Dateien + aktiven Feedback-Events)` neu berechnen.

---

## 5. Nahtloser Migrationspfad von Ansatz A nach Ansatz C

Ansatz A legt bereits **alle fachlichen Vorbedingungen** an, sodass später kein Umbau von Domain oder UI nötig ist:

1. **Wiederverwendung von `FileDossier` & `FolderIntent`:** Der Dossier-Text (`summary_de + sphere + doc_kind + entity_tag + keywords`) aus Ansatz A dient 1:1 als Eingabetext für das Embedding-Modell (`auxiliary.embedding` im Hermes-Profil).
2. **Port-Abstraktion (`RoutingMatcherPort`):** In `application/ports/` kapselt ein Interface das Matching hinter `(dossier, candidate_intents, learned_rules) -> MatchResult`. Ansatz A implementiert `HybridDossierRuleMatcher` (SQLite), Ansatz C ergänzt `PgVectorCentroidMatcher` (asyncpg) als austauschbaren Adapter mit automatischem Fallback auf Ansatz A, falls `shared-pg` offline ist.
3. **Einmaliges Backfill-Skript:** Liest bestehende SQLite-Tabellen (`file_dossiers`, `folder_intents`, `feedback_events`), berechnet die initialen Embeddings im Batch und befüllt `folder_intent_centroids` sowie `routing_feedback_vectors`.

---

## 6. Geplante Arbeitspakete bei späterer Umsetzung

- **C-1:** Datenbank-Migration für `folder_intent_centroids` & `routing_feedback_vectors` in `infrastructure/db/migrations.py` (mit dynamischer Embedding-Dimension aus `HERMES_EMBED_DIM` bzw. `config.yaml`).
- **C-2:** `HermesEmbeddingAdapter` in `infrastructure/ai/` (nutzt das im Hermes-Profil konfigurierte Embedding-Modell, z. B. `intfloat/multilingual-e5-large`, über `host.docker.internal` / OpenRouter).
- **C-3:** `PgVectorCentroidMatcher` inkl. Rocchio-Update, Repulsions-Term und Recompute-Funktion bei gelöschtem Feedback.
- **C-4:** Hermetic Unit-Tests (Mock `asyncpg` + exakte Numpy/Pure-Python-Vektor-Mathematik-Tests für Attraktion, Repulsion und SQL-Pre-Filter).
