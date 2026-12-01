/**
 * Transparent Continuous Learning Inspector & Editor.
 * Displays all user-taught positive routing rules, "🚫 Nie wieder" negative blocks,
 * label overrides, and historical feedback examples with 1-click deletion.
 */

import { h, useState } from "../sdk.js";

export function LearningMemoryPanel({
  learningOverview,
  onDeleteRule,
  onDeleteFeedback,
}) {
  const [expanded, setExpanded] = useState(false);

  if (!learningOverview) return null;
  const counts = learningOverview.counts || {};
  const rules = learningOverview.rules || [];
  const events = learningOverview.feedback_events || [];

  if (rules.length === 0 && events.length === 0) {
    return null;
  }

  return (
    <section className="kiss-card" aria-label="Gelerntes Wissen und Regeln">
      <div className="kiss-card-header">
        <div className="kiss-row">
          <button
            type="button"
            className="kiss-btn-ghost kiss-btn-xs"
            onClick={() => setExpanded((v) => !v)}
            aria-expanded={expanded}
          >
            {expanded ? "▾ Zuklappen" : "▸ Einsehen / Bearbeiten"}
          </button>
          <div>
            <div className="kiss-section-label">
              🧠 Continuous Learning · Gelernte Regeln, Verbote & Korrekturen
            </div>
          </div>
        </div>

        <div className="kiss-row">
          <span className="kiss-badge kiss-badge-green">📏 {counts.positive_rules || 0} Positiv-Regel(n)</span>
          <span className="kiss-badge kiss-badge-red">🚫 {counts.negative_blocks || 0} Nie-wieder-Verbot(e)</span>
          <span className="kiss-badge kiss-badge-purple">🏷️ {counts.label_overrides || 0} Label-Regel(n)</span>
          <span className="kiss-badge kiss-badge-slate">📝 {counts.feedback_events || 0} Beispiel(e)</span>
        </div>
      </div>

      {expanded && (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.65rem" }}>
          {rules.length > 0 && (
            <div style={{ display: "flex", flexDirection: "column", gap: "0.4rem" }}>
              <strong style={{ fontSize: "0.8rem", color: "#cbd5e1" }}>Aktive deterministische Regeln:</strong>
              {rules.map((r) => {
                const isNeg = r.rule_kind === "negative_block";
                const isLbl = r.rule_kind === "label_override";
                return (
                  <div key={r.rule_id} className="kiss-logic-item" style={{ padding: "0.55rem 0.75rem" }}>
                    <div className="kiss-row" style={{ justifyContent: "space-between" }}>
                      <div className="kiss-row">
                        <span className={`kiss-badge ${isNeg ? "kiss-badge-red" : isLbl ? "kiss-badge-purple" : "kiss-badge-green"}`}>
                          {isNeg ? "🚫 Nie wieder" : isLbl ? "🏷️ Label-Korrektur" : "📏 Positiv-Routing"}
                        </span>
                        <span className="kiss-path" style={{ fontSize: "0.78rem" }}>
                          {[
                            r.match_doc_kind && `Typ=${r.match_doc_kind}`,
                            r.match_sphere && `Bereich=${r.match_sphere}`,
                            r.match_entity_tag && `Entität=@${r.match_entity_tag}`,
                            r.match_filename_glob && `Muster=${r.match_filename_glob}`,
                          ]
                            .filter(Boolean)
                            .join(" · ")}
                          {r.target_host_path ? ` → ${r.target_host_path}` : ""}
                        </span>
                        <span className="kiss-badge kiss-badge-slate">{r.hit_count || 0}× angewendet</span>
                      </div>
                      <button
                        type="button"
                        className="kiss-btn-ghost kiss-btn-xs"
                        onClick={() => onDeleteRule(r.rule_id)}
                      >
                        🗑️ Regel löschen
                      </button>
                    </div>
                    {r.reason_de && (
                      <div style={{ fontSize: "0.76rem", color: "#94a3b8" }}>Grund: {r.reason_de}</div>
                    )}
                  </div>
                );
              })}
            </div>
          )}

          {events.length > 0 && (
            <div style={{ display: "flex", flexDirection: "column", gap: "0.35rem" }}>
              <strong style={{ fontSize: "0.8rem", color: "#cbd5e1" }}>Gelernte Few-Shot-Beispiele:</strong>
              {events.slice(0, 12).map((ev) => (
                <div
                  key={ev.feedback_id}
                  className="kiss-row"
                  style={{ justifyContent: "space-between", fontSize: "0.76rem", color: "#cbd5e1", borderBottom: "1px solid #1e293b", paddingBottom: "0.25rem" }}
                >
                  <span>
                    <strong>{ev.file_name}</strong>: falsch war <code>{ev.wrong_target_host_path || "—"}</code> → richtig:{" "}
                    <code>{ev.correct_target_host_path || "Im Ordner belassen"}</code>
                    {ev.user_reason_de ? ` („${ev.user_reason_de}")` : ""}
                  </span>
                  <button
                    type="button"
                    className="kiss-btn-ghost kiss-btn-xs"
                    onClick={() => onDeleteFeedback(ev.feedback_id)}
                  >
                    ✕
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
