/**
 * Zone 2: Mandatory Pre-Sort KISS Structure Logic Check Banner.
 * Surfaces redundant sibling folders, Russian-doll chains, depth > 4, mixed axes, and empty/micro folders.
 */

import { h, useState, CopyPathButton } from "../sdk.js";

const ISSUE_ICONS = {
  REDUNDANT_SIBLINGS: "🔁",
  SINGLE_CHILD_CHAIN: "🪆",
  EXCESSIVE_DEPTH: "🏔️",
  MIXED_SORT_AXES: "🔀",
  EMPTY_OR_MICRO_FOLDERS: "👻",
};

export function LogicCheckBanner({
  issues,
  appliedFixKeys,
  onToggleApplyFix,
  onIgnoreIssue,
}) {
  const [expanded, setExpanded] = useState(true);
  const list = issues || [];

  if (list.length === 0) {
    return (
      <div className="kiss-logic-ok" role="status">
        <span>🧭 <strong>Vorab-Logik-Check (KISS):</strong> Ordnerstruktur ist sauber, logisch und flach (keine Redundanzen oder Über-Verschachtelungen).</span>
      </div>
    );
  }

  return (
    <section className="kiss-logic-card" aria-label="Vorab-Logik-Check der Ordnerstruktur">
      <div className="kiss-card-header">
        <div>
          <div className="kiss-section-label" style={{ color: "#fde047" }}>
            🧭 Vorab-Logik-Check der Ordnerstruktur (KISS)
          </div>
          <div style={{ fontSize: "0.9rem", fontWeight: 700, marginTop: "0.15rem" }}>
            {list.length} strukturelle(r) Hinweis(e) vor dem Sortieren erkannt
          </div>
        </div>
        <button
          type="button"
          className="kiss-btn kiss-btn-xs"
          onClick={() => setExpanded(!expanded)}
        >
          {expanded ? "Hinweise einklappen ▴" : "Hinweise anzeigen ▾"}
        </button>
      </div>

      {expanded && list.map((issue) => {
        const icon = ISSUE_ICONS[issue.issue_type] || "⚠️";
        const isApplied = appliedFixKeys.includes(issue.issue_key);
        const canAutoFix =
          issue.suggested_fix &&
          ["merge_folders", "flatten_chain", "remove_empty"].includes(issue.suggested_fix.fix_type);

        return (
          <div key={issue.issue_key} className="kiss-logic-item">
            <div className="kiss-card-header">
              <strong style={{ fontSize: "0.88rem" }}>
                {icon} {issue.title_de}
              </strong>
              <span className={`kiss-badge ${issue.severity === "warning" ? "kiss-badge-yellow" : "kiss-badge-blue"}`}>
                {issue.issue_type}
              </span>
            </div>

            <div style={{ fontSize: "0.82rem", color: "#e2e8f0" }}>{issue.explanation_de}</div>

            <div style={{ display: "flex", flexDirection: "column", gap: "0.25rem" }}>
              {(issue.affected_host_paths || []).map((p) => (
                <div key={p} className="kiss-row" style={{ justifyContent: "space-between", background: "#020617", padding: "0.3rem 0.55rem", borderRadius: "0.3rem" }}>
                  <span className="kiss-path">{p}</span>
                  <CopyPathButton path={p} />
                </div>
              ))}
            </div>

            <div style={{ fontSize: "0.8rem", color: "#fde68a" }}>
              <strong>KISS-Empfehlung:</strong> {issue.kiss_advice_de}
            </div>

            <div className="kiss-row" style={{ marginTop: "0.2rem" }}>
              {canAutoFix && (
                <button
                  type="button"
                  className={`kiss-btn kiss-btn-xs ${isApplied ? "kiss-btn-success" : "kiss-btn-warning"}`}
                  onClick={() => onToggleApplyFix(issue.issue_key)}
                >
                  {isApplied
                    ? "✓ Bereinigung im Plan enthalten (klicken zum Entfernen)"
                    : `✨ ${issue.suggested_fix.label_de}`}
                </button>
              )}
              <button
                type="button"
                className="kiss-btn-ghost kiss-btn-xs"
                onClick={() => onIgnoreIssue(issue.issue_key)}
              >
                ✓ Struktur so gewollt — dauerhaft ignorieren
              </button>
            </div>
          </div>
        );
      })}
    </section>
  );
}
