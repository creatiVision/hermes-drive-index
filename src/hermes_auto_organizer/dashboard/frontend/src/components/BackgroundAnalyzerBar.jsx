/**
 * Throttled Background FileDossier Analyzer & GTD Pre-Label Filter Bar.
 * Shows live background understanding progress (Start / Pause / Analyze Now / Linux xattr toggle)
 * and lets the user filter files by GTD actionability state before/during sorting.
 */

import { h } from "../sdk.js";

const GTD_FILTERS = [
  { id: "all", label: "Alle Dateien" },
  { id: "actionable", label: "⚡ Zu erledigen" },
  { id: "project_support", label: "📂 Projektmaterial" },
  { id: "reference", label: "📚 Referenz / Ablage" },
  { id: "someday", label: "⏳ Irgendwann" },
  { id: "trash_candidate", label: "🗑️ Müll-Kandidat" },
  { id: "unanalyzed", label: "⏳ Noch in Analyse" },
];

export function BackgroundAnalyzerBar({
  analyzerStatus,
  hostPath,
  gtdFilter,
  onChangeGtdFilter,
  onControlAnalyzer,
  busyControl,
}) {
  const st = analyzerStatus || {};
  const state = st.state || "idle";
  const folderSummary = st.folder_summary || null;
  const gtdCounts = (folderSummary && folderSummary.gtd_counts) || {};

  let stateBadge = <span className="kiss-badge kiss-badge-slate">💤 Hintergrund-Analyse bereit</span>;
  if (state === "running") {
    stateBadge = <span className="kiss-badge kiss-badge-green">🟢 Hintergrund-Analyse aktiv</span>;
  } else if (state === "paused") {
    stateBadge = <span className="kiss-badge kiss-badge-yellow">⏸ Pausiert</span>;
  }

  return (
    <section className="kiss-card" aria-label="Hintergrund-Dateiverständnis und GTD-Filter">
      <div className="kiss-card-header">
        <div>
          <div className="kiss-section-label">
            🔬 Hintergrund-Dateiverständnis (Understand-First · SHA-256 Cache) & GTD-Vorab-Labels
          </div>
          <div style={{ fontSize: "0.8rem", color: "#cbd5e1", marginTop: "0.1rem" }}>
            Jede Datei wird erst inhaltlich verstanden (PDF/CSV/ZIP-Inhalt/Medien) und vorab nach GTD + Bereich gelabelt — kein Raten aus Dateinamen.
          </div>
        </div>

        <div className="kiss-row">
          {stateBadge}
          <span className="kiss-badge kiss-badge-blue">
            🗂️ {st.total_cached_dossiers || 0} Dossiers im SHA-256-Cache
          </span>
          {folderSummary && (
            <span className="kiss-badge kiss-badge-purple">
              📂 Aktueller Ordner: {folderSummary.analyzed_files} / {folderSummary.total_files} verstanden
            </span>
          )}
        </div>
      </div>

      <div className="kiss-row" style={{ justifyContent: "space-between" }}>
        <div className="kiss-row">
          {state !== "running" ? (
            <button
              type="button"
              className="kiss-btn kiss-btn-xs kiss-btn-success"
              disabled={busyControl}
              onClick={() => onControlAnalyzer("start", hostPath)}
            >
              ▶ Hintergrund-Scan starten
            </button>
          ) : (
            <button
              type="button"
              className="kiss-btn kiss-btn-xs kiss-btn-warning"
              disabled={busyControl}
              onClick={() => onControlAnalyzer("pause", hostPath)}
            >
              ⏸ Pausieren
            </button>
          )}
          {hostPath && (
            <button
              type="button"
              className="kiss-btn kiss-btn-xs kiss-btn-purple"
              disabled={busyControl}
              onClick={() => onControlAnalyzer("analyze_now", hostPath)}
              title="Analysiert sofort einen Batch noch unbekannter Dateien (inkl. Medien) im gewählten Ordner"
            >
              {busyControl ? "Analysiere Inhalt…" : "⚡ Gewählten Ordner sofort analysieren (Batch)"}
            </button>
          )}
        </div>

        <label className="kiss-row" style={{ fontSize: "0.78rem", color: "#cbd5e1", cursor: "pointer" }}>
          <input
            type="checkbox"
            className="kiss-checkbox"
            checked={Boolean(st.write_xattr)}
            onChange={(e) => onControlAnalyzer("status", hostPath, e.target.checked)}
          />
          <span>🏷️ Vorab-Labels zusätzlich verlustfrei in Linux-<code>xattr</code> speichern</span>
        </label>
      </div>

      {st.current_file && (
        <div style={{ fontSize: "0.76rem", color: "#7dd3fc" }}>
          🔄 Analysiere gerade: <span className="kiss-path">{st.current_file}</span>
        </div>
      )}

      {/* GTD Actionability Filter Pills */}
      <div className="kiss-row" role="group" aria-label="Nach GTD-Status filtern">
        <span style={{ fontSize: "0.74rem", fontWeight: 700, color: "#94a3b8" }}>GTD-Vorab-Filter:</span>
        {GTD_FILTERS.map((gf) => {
          const cnt = gf.id === "all" ? (folderSummary ? folderSummary.total_files : null) : (gtdCounts[gf.id] || 0);
          return (
            <button
              key={gf.id}
              type="button"
              className={`kiss-pill ${(gtdFilter || "all") === gf.id ? "active" : ""}`}
              onClick={() => onChangeGtdFilter(gf.id)}
            >
              {gf.label}
              {cnt !== null ? ` (${cnt})` : ""}
            </button>
          );
        })}
      </div>
    </section>
  );
}
