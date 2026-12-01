/**
 * Zone 3: Expandable Transparent Sorting Plan (down to every single file).
 * - Displays ONLY complete host-system paths (never container paths, never truncated)
 * - Group-level and per-file Include/Exclude checkboxes
 * - Diff highlight on newly added target path segment
 * - 1-Click "Pin in Top-Folder" and manual target override for Unclear files
 */

import { h, Fragment, useState, useMemo, formatBytes, CopyPathButton } from "../sdk.js";

function renderHighlightedTarget(sourceHost, targetHost) {
  if (!targetHost || !sourceHost) return <span className="kiss-path">{targetHost || ""}</span>;
  const srcParts = sourceHost.split("/");
  const dstParts = targetHost.split("/");
  let common = 0;
  while (common < srcParts.length - 1 && common < dstParts.length - 1 && srcParts[common] === dstParts[common]) {
    common++;
  }
  const prefix = dstParts.slice(0, common).join("/") + (common > 0 ? "/" : "");
  const middle = dstParts.slice(common, dstParts.length - 1).join("/");
  const filename = dstParts[dstParts.length - 1];

  return (
    <span className="kiss-path">
      <span className="kiss-path-muted">{prefix}</span>
      {middle && <span className="kiss-path-added">{middle}/</span>}
      <span>{filename}</span>
    </span>
  );
}

function tierBadge(tier, confidence) {
  const pct = Math.round((confidence || 0) * 100);
  if (tier === "high") return <span className="kiss-badge kiss-badge-green">✅ {pct}% Sicher</span>;
  if (tier === "review") return <span className="kiss-badge kiss-badge-yellow">🔍 {pct}% Prüfen</span>;
  return <span className="kiss-badge kiss-badge-slate">❓ Unklar</span>;
}

function renderActionBadge(badge, idx) {
  let cls = "kiss-badge kiss-badge-slate";
  if (badge.includes("KI-geprüft") || badge.includes("KI-Dossier") || badge.startsWith("@")) cls = "kiss-badge kiss-badge-purple";
  else if (badge.includes("Gelernte Regel")) cls = "kiss-badge kiss-badge-green";
  else if (badge.includes("Zu erledigen")) cls = "kiss-badge kiss-badge-yellow";
  else if (badge.includes("Müll-Kandidat") || badge.includes("Kollision")) cls = "kiss-badge kiss-badge-red";
  else if (badge.includes("Cross-Drive") || badge.includes("Business")) cls = "kiss-badge kiss-badge-blue";
  else if (badge.includes("Ganzer Ordner") || badge.includes("KISS-Struktur")) cls = "kiss-badge kiss-badge-yellow";
  return (
    <span key={idx} className={cls}>
      {badge}
    </span>
  );
}

function InlineFeedbackEditor({ act, availableTargets, onSubmitFeedback, onCancel }) {
  const dos = act.dossier || {};
  const currentParent =
    act.action_type !== "LEAVE_UNCLEAR" && act.target_host_path
      ? act.target_host_path.slice(0, Math.max(0, act.target_host_path.lastIndexOf("/")))
      : "";

  const [correctTarget, setCorrectTarget] = useState("");
  const [reasonDe, setReasonDe] = useState("");
  const [gtdState, setGtdState] = useState(dos.gtd_state || "");
  const [sphere, setSphere] = useState(dos.sphere || "");
  const [docKind, setDocKind] = useState(dos.doc_kind || "");
  const [learnPos, setLearnPos] = useState(true);
  const [learnNeg, setLearnNeg] = useState(Boolean(currentParent));
  const [saving, setSaving] = useState(false);

  const handleSave = async () => {
    setSaving(true);
    try {
      await onSubmitFeedback({
        action_id: act.action_id,
        source_host_path: act.source_host_path,
        wrong_target_host_path: currentParent,
        correct_target_host_path: correctTarget || "LEAVE_IN_PLACE",
        user_reason_de: reasonDe,
        learn_positive_rule: learnPos && Boolean(correctTarget) && correctTarget !== "LEAVE_IN_PLACE",
        learn_negative_block: learnNeg && Boolean(currentParent),
        corrected_gtd_state: gtdState !== (dos.gtd_state || "") ? gtdState : "",
        corrected_sphere: sphere !== (dos.sphere || "") ? sphere : "",
        corrected_doc_kind: docKind !== (dos.doc_kind || "") ? docKind : "",
      });
      onCancel();
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      className="kiss-logic-item"
      style={{ marginTop: "0.45rem", borderColor: "#f59e0b", background: "rgba(15, 23, 42, 0.96)" }}
    >
      <div className="kiss-row" style={{ justifyContent: "space-between" }}>
        <strong style={{ fontSize: "0.82rem", color: "#fde047" }}>
          🧠 Vorschlag korrigieren & dem System dauerhaft beibringen („{act.file_name}“)
        </strong>
        <button type="button" className="kiss-btn-ghost kiss-btn-xs" onClick={onCancel}>
          ✕ Abbrechen
        </button>
      </div>

      <div className="kiss-row">
        <select
          className="kiss-select"
          style={{ flex: "1 1 320px", fontSize: "0.78rem" }}
          value={correctTarget}
          onChange={(e) => setCorrectTarget(e.target.value)}
          aria-label={`Richtigen Zielordner für ${act.file_name} wählen`}
        >
          <option value="">— Richtigen Zielordner wählen (oder unten im Ordner belassen) —</option>
          <option value="LEAVE_IN_PLACE">✋ Im aktuellen Ordner belassen (nicht verschieben)</option>
          {(availableTargets || []).map((dir) => (
            <option key={dir} value={dir}>
              {dir}
            </option>
          ))}
        </select>
      </div>

      <div className="kiss-row">
        <select
          className="kiss-select"
          style={{ fontSize: "0.75rem" }}
          value={gtdState}
          onChange={(e) => setGtdState(e.target.value)}
          aria-label="GTD-Status korrigieren"
        >
          <option value="">GTD-Status beibehalten</option>
          <option value="actionable">⚡ Zu erledigen</option>
          <option value="project_support">📂 Projektmaterial</option>
          <option value="reference">📚 Referenz / Ablage</option>
          <option value="someday">⏳ Irgendwann</option>
          <option value="trash_candidate">🗑️ Müll-Kandidat</option>
        </select>

        <select
          className="kiss-select"
          style={{ fontSize: "0.75rem" }}
          value={sphere}
          onChange={(e) => setSphere(e.target.value)}
          aria-label="Lebensbereich korrigieren"
        >
          <option value="">Bereich beibehalten</option>
          <option value="business">💼 Business</option>
          <option value="private">🏠 Privat</option>
          <option value="it_system">🛠️ IT / System</option>
          <option value="media">🎬 Medien</option>
          <option value="shared">🤝 Austausch</option>
        </select>

        <select
          className="kiss-select"
          style={{ fontSize: "0.75rem" }}
          value={docKind}
          onChange={(e) => setDocKind(e.target.value)}
          aria-label="Dokumenttyp korrigieren"
        >
          <option value="">Dokumenttyp beibehalten</option>
          <option value="invoice_receipt">🧾 Rechnung/Beleg</option>
          <option value="data_export_csv">📊 Daten/Tabelle/CSV</option>
          <option value="contract_legal">📑 Vertrag/Recht</option>
          <option value="tax_authority">🏛️ Steuer/Behörde</option>
          <option value="document_notes">📄 Dokument/Notiz</option>
          <option value="photo_graphic">🖼️ Foto/Grafik</option>
          <option value="video_media">🎥 Video</option>
          <option value="audio_voice">🎙️ Audio/Sprachnotiz</option>
          <option value="archive_bundle">📦 Archiv</option>
          <option value="code_config">💻 Code/Config</option>
        </select>
      </div>

      <div className="kiss-row">
        <input
          type="text"
          className="kiss-input"
          style={{ flex: "1 1 300px", fontSize: "0.78rem" }}
          placeholder="Warum war der Vorschlag falsch? (z. B. 'Geschäftliche API-Abrechnung, gehört nie in Bilder')"
          value={reasonDe}
          onChange={(e) => setReasonDe(e.target.value)}
          aria-label="Begründung für das Lernsystem"
        />
      </div>

      <div className="kiss-row" style={{ justifyContent: "space-between" }}>
        <div className="kiss-row" style={{ gap: "0.85rem", fontSize: "0.76rem", color: "#cbd5e1" }}>
          <label className="kiss-row" style={{ cursor: "pointer" }}>
            <input
              type="checkbox"
              className="kiss-checkbox"
              checked={learnPos}
              onChange={(e) => setLearnPos(e.target.checked)}
            />
            <span>📏 Als Positiv-Regel für ähnliche Dateien merken</span>
          </label>
          {currentParent && (
            <label className="kiss-row" style={{ cursor: "pointer" }}>
              <input
                type="checkbox"
                className="kiss-checkbox"
                checked={learnNeg}
                onChange={(e) => setLearnNeg(e.target.checked)}
              />
              <span>🚫 Nie wieder diesen Dateityp nach „{currentParent}“ vorschlagen</span>
            </label>
          )}
        </div>

        <button
          type="button"
          className="kiss-btn kiss-btn-xs kiss-btn-success"
          disabled={saving}
          onClick={handleSave}
        >
          {saving ? "Speichere…" : "💾 Korrigieren & dazulernen"}
        </button>
      </div>
    </div>
  );
}

const INSPECTABLE_EXTS = new Set([
  ".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif", ".gif",
  ".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v",
  ".mp3", ".m4a", ".wav", ".ogg", ".flac", ".aac", ".opus",
  ".pdf", ".docx", ".txt", ".md", ".csv",
]);

function isInspectableMediaFile(act) {
  if (!act || !act.file_name || act.file_name.endsWith("/")) return false;
  const dot = act.file_name.lastIndexOf(".");
  if (dot < 0) return false;
  return INSPECTABLE_EXTS.has(act.file_name.slice(dot).toLowerCase());
}

export function ExpandablePlanTree({
  manifest,
  selectedIds,
  onToggleFile,
  onToggleGroup,
  onSelectPreset,
  onPinFile,
  customTargets,
  onSetCustomTarget,
  onInspectMedia,
  inspectingMedia,
  activeModels,
  onSubmitFeedback,
}) {
  const [tierFilter, setTierFilter] = useState("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [editingFeedbackId, setEditingFeedbackId] = useState(null);
  const [expandedGroups, setExpandedGroups] = useState(() => {
    const initial = {};
    (manifest.groups || []).forEach((g) => {
      initial[g.group_id] = true;
    });
    initial["__unclear__"] = true;
    return initial;
  });

  const q = searchQuery.trim().toLowerCase();
  const counts = manifest.counts || {};

  const filteredGroups = useMemo(() => {
    return (manifest.groups || [])
      .map((grp) => {
        const actions = (grp.actions || []).filter((a) => {
          if (tierFilter === "high" && a.tier !== "high") return false;
          if (tierFilter === "review" && a.tier !== "review") return false;
          if (tierFilter === "unclear") return false;
          if (q) {
            const hay = `${a.file_name} ${a.source_host_path} ${a.target_host_path} ${a.reason_de}`.toLowerCase();
            if (!hay.includes(q)) return false;
          }
          return true;
        });
        return { ...grp, actions };
      })
      .filter((g) => g.actions.length > 0);
  }, [manifest.groups, tierFilter, q]);

  const filteredUnclear = useMemo(() => {
    if (tierFilter === "high" || tierFilter === "review") return [];
    return (manifest.unclear_actions || []).filter((a) => {
      if (!q) return true;
      const hay = `${a.file_name} ${a.source_host_path} ${a.reason_de}`.toLowerCase();
      return hay.includes(q);
    });
  }, [manifest.unclear_actions, tierFilter, q]);

  const setAllExpanded = (open) => {
    const next = { __unclear__: open };
    (manifest.groups || []).forEach((g) => {
      next[g.group_id] = open;
    });
    setExpandedGroups(next);
  };

  const toggleExpand = (gid) => {
    setExpandedGroups((prev) => ({ ...prev, [gid]: !prev[gid] }));
  };

  const totalPlanned = counts.total_planned_actions || 0;
  const totalUnclear = counts.unclear_count || 0;

  return (
    <section className="kiss-card" aria-label="Aufklappbarer Sortierplan">
      <div className="kiss-card-header">
        <div>
          <div className="kiss-section-label">📋 Sortierplan (bis auf jede Einzeldatei aufklappbar · nur Host-Pfade)</div>
          <div style={{ fontSize: "0.86rem", color: "#cbd5e1", marginTop: "0.15rem" }}>
            Jede Datei kann vor dem Verschieben einzeln per Häkchen ein- oder ausgeschlossen werden.
          </div>
        </div>
        <div className="kiss-row">
          <button type="button" className="kiss-btn kiss-btn-xs" onClick={() => setAllExpanded(true)}>
            ▾ Alle aufklappen
          </button>
          <button type="button" className="kiss-btn kiss-btn-xs" onClick={() => setAllExpanded(false)}>
            ▸ Alle zuklappen
          </button>
          <button type="button" className="kiss-btn kiss-btn-xs" onClick={() => onSelectPreset("high")}>
            ☑ Nur sichere (≥90%)
          </button>
          <button type="button" className="kiss-btn kiss-btn-xs" onClick={() => onSelectPreset("all")}>
            ☑ Alle Vorschläge
          </button>
          <button type="button" className="kiss-btn kiss-btn-xs" onClick={() => onSelectPreset("none")}>
            ☐ Auswahl aufheben
          </button>
        </div>
      </div>

      {/* Filter Pills + Search */}
      <div className="kiss-row" style={{ justifyContent: "space-between" }}>
        <div className="kiss-row">
          {[
            { id: "all", label: `Alle (${totalPlanned + totalUnclear})` },
            { id: "high", label: `✅ Sicher ≥90% (${counts.high_confidence_count || 0})` },
            { id: "review", label: `🔍 Prüfen (${counts.review_confidence_count || 0})` },
            { id: "unclear", label: `❓ Unklar (${totalUnclear})` },
          ].map((f) => (
            <button
              key={f.id}
              type="button"
              className={`kiss-pill ${tierFilter === f.id ? "active" : ""}`}
              onClick={() => setTierFilter(f.id)}
            >
              {f.label}
            </button>
          ))}
        </div>
        <input
          type="search"
          className="kiss-input"
          style={{ minWidth: "250px" }}
          placeholder="Dateiname oder Host-Pfad filtern…"
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          aria-label="Sortierplan filtern"
        />
      </div>

      {/* Empty State */}
      {filteredGroups.length === 0 && filteredUnclear.length === 0 && (
        <div style={{ padding: "1.25rem", textAlign: "center", color: "#94a3b8", fontSize: "0.88rem" }}>
          Keine offenen Dateien für diesen Filter gefunden — der Ordner ist bereits sauber sortiert.
        </div>
      )}

      {/* Target Folder Groups */}
      {filteredGroups.map((grp) => {
        const isOpen = expandedGroups[grp.group_id] !== false;
        const checkedInGroup = grp.actions.filter((a) => selectedIds.has(a.action_id)).length;
        const allChecked = checkedInGroup === grp.actions.length && grp.actions.length > 0;
        const groupBytes = grp.actions.reduce((acc, a) => acc + (a.size_bytes || 0), 0);

        return (
          <div key={grp.group_id} className="kiss-group">
            <div className="kiss-group-header" onClick={() => toggleExpand(grp.group_id)}>
              <div className="kiss-group-left">
                <input
                  type="checkbox"
                  className="kiss-checkbox"
                  checked={allChecked}
                  onClick={(e) => e.stopPropagation()}
                  onChange={(e) => onToggleGroup(grp.actions.map((a) => a.action_id), e.target.checked)}
                  aria-label={`Alle Dateien für Zielordner ${grp.target_host_dir} auswählen`}
                />
                <span style={{ fontWeight: 700, color: "#94a3b8", userSelect: "none" }}>
                  {isOpen ? "▾" : "▸"}
                </span>
                <div style={{ minWidth: 0, flex: 1 }}>
                  <div style={{ fontSize: "0.72rem", color: "#94a3b8", fontWeight: 700 }}>
                    📁 ZIELORDNER (HOST-PFAD)
                  </div>
                  <div className="kiss-path" style={{ fontWeight: 600 }}>
                    {grp.target_host_dir}
                  </div>
                </div>
              </div>
              <div className="kiss-row">
                <span className="kiss-badge kiss-badge-blue">
                  {checkedInGroup} / {grp.actions.length} gewählt · {formatBytes(groupBytes)}
                </span>
                <CopyPathButton path={grp.target_host_dir} />
              </div>
            </div>

            {isOpen && (
              <div className="kiss-file-list">
                {grp.actions.map((act) => {
                  const isChecked = selectedIds.has(act.action_id);
                  return (
                    <div key={act.action_id} className={`kiss-file-row ${isChecked ? "" : "excluded"}`}>
                      <div className="kiss-file-top">
                        <div className="kiss-row" style={{ flex: "1 1 360px" }}>
                          <input
                            type="checkbox"
                            className="kiss-checkbox"
                            checked={isChecked}
                            onChange={(e) => onToggleFile(act.action_id, e.target.checked)}
                            aria-label={`${act.file_name} in Sortierung aufnehmen`}
                          />
                          <strong style={{ fontSize: "0.88rem" }}>{act.file_name}</strong>
                          <span style={{ fontSize: "0.76rem", color: "#94a3b8" }}>
                            ({formatBytes(act.size_bytes)})
                          </span>
                          {tierBadge(act.tier, act.confidence)}
                          {(act.badges || []).map((b, idx) => renderActionBadge(b, idx))}
                        </div>
                        <div className="kiss-row">
                          {onSubmitFeedback && !act.is_structure_fix && (
                            <button
                              type="button"
                              className="kiss-btn kiss-btn-warning kiss-btn-xs"
                              onClick={() =>
                                setEditingFeedbackId((prev) => (prev === act.action_id ? null : act.action_id))
                              }
                              title="Vorschlag oder Label als falsch melden und dauerhafte Regel lernen"
                            >
                              👎 Falsch / Korrigieren
                            </button>
                          )}
                          {!act.is_structure_fix && (
                            <button
                              type="button"
                              className="kiss-btn-ghost kiss-btn-xs"
                              onClick={() => onPinFile(act.source_host_path)}
                              title="Datei dauerhaft im Top-Ordner belassen und nie mehr vorschlagen"
                            >
                              📌 Im Top-Ordner pinnen
                            </button>
                          )}
                          <CopyPathButton path={act.source_host_path} label="📋 Quelle" />
                          <CopyPathButton path={act.target_host_path} label="📋 Ziel" />
                        </div>
                      </div>

                      <div className="kiss-diff-box">
                        <div className="kiss-diff-line">
                          <span className="kiss-diff-label">Von:</span>
                          <span className="kiss-path kiss-path-muted">{act.source_host_path}</span>
                        </div>
                        <div className="kiss-diff-line">
                          <span className="kiss-diff-label">Nach:</span>
                          {renderHighlightedTarget(act.source_host_path, act.target_host_path)}
                        </div>
                        {act.dossier && act.dossier.summary_de && (
                          <div style={{ fontSize: "0.78rem", color: "#93c5fd", marginTop: "0.15rem" }}>
                            <strong>🔬 Datei-Inhalt:</strong> {act.dossier.summary_de}
                            {act.dossier.archive_members_preview && act.dossier.archive_members_preview.length > 0
                              ? ` (Archiv-Inhalt: ${act.dossier.archive_members_preview.slice(0, 4).join(", ")})`
                              : ""}
                          </div>
                        )}
                        <div style={{ fontSize: "0.78rem", color: "#cbd5e1", marginTop: "0.15rem" }}>
                          <strong>Grund:</strong> {act.reason_de}
                        </div>
                      </div>

                      {editingFeedbackId === act.action_id && onSubmitFeedback && (
                        <InlineFeedbackEditor
                          act={act}
                          availableTargets={manifest.available_target_dirs}
                          onSubmitFeedback={onSubmitFeedback}
                          onCancel={() => setEditingFeedbackId(null)}
                        />
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        );
      })}

      {/* Unclear / Ambiguous Files Section (unchecked by default) */}
      {filteredUnclear.length > 0 && (
        <div className="kiss-group" style={{ borderColor: "#64748b" }}>
          <div className="kiss-group-header" onClick={() => toggleExpand("__unclear__")}>
            <div className="kiss-group-left">
              <span style={{ fontWeight: 700, color: "#94a3b8" }}>
                {expandedGroups.__unclear__ !== false ? "▾" : "▸"}
              </span>
              <div>
                <strong style={{ fontSize: "0.88rem" }}>
                  ❓ Unklare Dateien — bleiben standardmäßig unberührt ({filteredUnclear.length})
                </strong>
                <div style={{ fontSize: "0.78rem", color: "#94a3b8" }}>
                  Kein blindes Raten aus Dateinamen. Du kannst Medieninhalte optional per Hermes-Profil-KI prüfen oder manuell zuweisen.
                </div>
              </div>
            </div>
            {onInspectMedia && filteredUnclear.some(isInspectableMediaFile) && (
              <button
                type="button"
                className="kiss-btn kiss-btn-purple kiss-btn-xs"
                disabled={inspectingMedia}
                onClick={(e) => {
                  e.stopPropagation();
                  const mediaIds = filteredUnclear
                    .filter(isInspectableMediaFile)
                    .slice(0, 10)
                    .map((a) => a.action_id);
                  onInspectMedia(mediaIds);
                }}
                title={
                  activeModels && activeModels.vision && activeModels.vision.configured
                    ? `Prüft Bilder/Videos/Audio über Hermes-Modell (${activeModels.vision.model})`
                    : "Prüft Medieninhalte über das konfigurierte Hermes-Profil"
                }
              >
                {inspectingMedia
                  ? "🤖 Analysiere Inhalte…"
                  : `🤖 Unklare Medien per Hermes-KI prüfen (${Math.min(
                      10,
                      filteredUnclear.filter(isInspectableMediaFile).length
                    )})`}
              </button>
            )}
          </div>

          {expandedGroups.__unclear__ !== false && (
            <div className="kiss-file-list">
              {filteredUnclear.map((act) => {
                const chosenTarget = customTargets[act.action_id] || "";
                const isChecked = selectedIds.has(act.action_id) && Boolean(chosenTarget);
                const canInspect = Boolean(onInspectMedia) && isInspectableMediaFile(act);

                return (
                  <div key={act.action_id} className={`kiss-file-row ${isChecked ? "" : "excluded"}`}>
                    <div className="kiss-file-top">
                      <div className="kiss-row">
                        <input
                          type="checkbox"
                          className="kiss-checkbox"
                          checked={isChecked}
                          disabled={!chosenTarget}
                          onChange={(e) => onToggleFile(act.action_id, e.target.checked)}
                          aria-label={`Unklare Datei ${act.file_name} manuell verschieben`}
                        />
                        <strong style={{ fontSize: "0.86rem" }}>{act.file_name}</strong>
                        <span style={{ fontSize: "0.76rem", color: "#94a3b8" }}>
                          ({formatBytes(act.size_bytes)})
                        </span>
                        <span className="kiss-badge kiss-badge-slate">❓ Bleibt unberührt</span>
                        {(act.badges || []).map((b, idx) => renderActionBadge(b, idx))}
                      </div>
                      <div className="kiss-row">
                        {canInspect && (
                          <button
                            type="button"
                            className="kiss-btn kiss-btn-purple kiss-btn-xs"
                            disabled={inspectingMedia}
                            onClick={() => onInspectMedia([act.action_id])}
                            title="Inhalt dieser Datei (Bild/Video/Audio/PDF) via Hermes-KI erkennen"
                          >
                            {inspectingMedia ? "…" : "🤖 KI prüfen"}
                          </button>
                        )}
                        <select
                          className="kiss-select"
                          style={{ maxWidth: "360px", fontSize: "0.78rem" }}
                          value={chosenTarget}
                          onChange={(e) => {
                            const val = e.target.value;
                            onSetCustomTarget(act.action_id, val);
                            if (val) onToggleFile(act.action_id, true);
                            else onToggleFile(act.action_id, false);
                          }}
                          aria-label={`Zielordner für ${act.file_name} manuell wählen`}
                        >
                          <option value="">— Zielordner manuell zuweisen (optional) —</option>
                          {(manifest.available_target_dirs || []).map((dir) => (
                            <option key={dir} value={dir}>
                              {dir}
                            </option>
                          ))}
                        </select>
                        {onSubmitFeedback && (
                          <button
                            type="button"
                            className="kiss-btn kiss-btn-warning kiss-btn-xs"
                            onClick={() =>
                              setEditingFeedbackId((prev) => (prev === act.action_id ? null : act.action_id))
                            }
                            title="Richtige Zuordnung & Regel dauerhaft beibringen"
                          >
                            ✏️ Regel beibringen
                          </button>
                        )}
                        <button
                          type="button"
                          className="kiss-btn-ghost kiss-btn-xs"
                          onClick={() => onPinFile(act.source_host_path)}
                        >
                          📌 Pinnen
                        </button>
                      </div>
                    </div>

                    <div className="kiss-diff-box" style={{ borderLeftColor: "#64748b" }}>
                      <div className="kiss-diff-line">
                        <span className="kiss-diff-label">Pfad:</span>
                        <span className="kiss-path">{act.source_host_path}</span>
                      </div>
                      {chosenTarget && (
                        <div className="kiss-diff-line">
                          <span className="kiss-diff-label">Neu:</span>
                          <span className="kiss-path kiss-path-added">
                            {chosenTarget.replace(/\/$/, "")}/{act.file_name}
                          </span>
                        </div>
                      )}
                      {act.dossier && act.dossier.summary_de && (
                        <div style={{ fontSize: "0.78rem", color: "#93c5fd" }}>
                          <strong>🔬 Datei-Inhalt:</strong> {act.dossier.summary_de}
                        </div>
                      )}
                      <div style={{ fontSize: "0.78rem", color: "#94a3b8" }}>
                        {act.reason_de}
                      </div>
                    </div>

                    {editingFeedbackId === act.action_id && onSubmitFeedback && (
                      <InlineFeedbackEditor
                        act={act}
                        availableTargets={manifest.available_target_dirs}
                        onSubmitFeedback={onSubmitFeedback}
                        onCancel={() => setEditingFeedbackId(null)}
                      />
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
