/**
 * Zone 1B: Human-Readable Per-Drive Live Sorting Concept Summary.
 * Lets the user review and confirm the detected organizational logic for each drive.
 */

import { h, useState, CopyPathButton } from "../sdk.js";

export function DriveConceptCard({
  concept,
  trustRecord,
  pinnedPaths,
  onConfirmConcept,
  onUnpinPath,
}) {
  const [showPins, setShowPins] = useState(false);

  if (!concept) return null;

  const isConfirmed = Boolean(trustRecord && trustRecord.concept_confirmed);

  return (
    <section className="kiss-concept-card" aria-label="Live-Sortierkonzept dieses Laufwerks">
      <div className="kiss-card-header">
        <div>
          <div className="kiss-section-label">
            📖 Live-Sortierkonzept für dieses Laufwerk (zur Evaluierung)
          </div>
          <h3 style={{ fontSize: "1rem", marginTop: "0.2rem" }}>{concept.headline_de}</h3>
        </div>
        <div className="kiss-row">
          {pinnedPaths && pinnedPaths.length > 0 && (
            <button
              type="button"
              className="kiss-btn kiss-btn-xs"
              onClick={() => setShowPins(!showPins)}
            >
              📌 {pinnedPaths.length} gepinnt {showPins ? "▴" : "▾"}
            </button>
          )}
          <button
            type="button"
            className={`kiss-btn kiss-btn-xs ${isConfirmed ? "kiss-btn-success" : "kiss-btn-primary"}`}
            onClick={() => onConfirmConcept(!isConfirmed)}
          >
            {isConfirmed ? "✓ Konzept bestätigt" : "✓ Konzept passt — bestätigen"}
          </button>
        </div>
      </div>

      <p style={{ margin: 0, fontSize: "0.86rem", color: "#e2e8f0" }}>
        {concept.detected_structure_de}
      </p>

      <ul className="kiss-concept-list">
        {(concept.active_sorting_rules_de || []).map((ruleText, idx) => (
          <li key={idx}>{ruleText}</li>
        ))}
      </ul>

      <div style={{ fontSize: "0.8rem", color: "#cbd5e1", paddingTop: "0.2rem", borderTop: "1px solid rgba(148,163,184,0.2)" }}>
        {concept.sync_and_health_summary_de}
      </div>

      {showPins && pinnedPaths && pinnedPaths.length > 0 && (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.35rem", paddingTop: "0.4rem" }}>
          <div className="kiss-section-label">Dauerhaft im Top-Ordner gepinnt (werden nie verschoben)</div>
          {pinnedPaths.map((p) => (
            <div key={p} className="kiss-row" style={{ justifyContent: "space-between", background: "rgba(2,6,23,0.7)", padding: "0.4rem 0.65rem", borderRadius: "0.35rem" }}>
              <span className="kiss-path">{p}</span>
              <div className="kiss-row">
                <CopyPathButton path={p} />
                <button
                  type="button"
                  className="kiss-btn-ghost kiss-btn-xs"
                  onClick={() => onUnpinPath(p)}
                >
                  Entpinnen
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
