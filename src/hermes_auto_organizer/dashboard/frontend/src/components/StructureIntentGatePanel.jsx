/**
 * Gate 1 (Before Sorting): Structure & User-Intent Audit Panel.
 * Questions ambiguous drives, cross-drive duplicate folders, and suspicious export folders
 * BEFORE file sorting begins so the system obeys the user's true filing intent.
 */

import { h, useState, CopyPathButton } from "../sdk.js";

export function StructureIntentGatePanel({
  intentAudit,
  onAnswerQuestion,
  onToggleUnlockGate,
}) {
  const [notesByQid, setNotesByQid] = useState({});
  const [busyQid, setBusyQid] = useState(null);
  const [showResolved, setShowResolved] = useState(false);

  if (!intentAudit) return null;

  const isReady = Boolean(intentAudit.is_ready_for_sorting);
  const blockingCount = intentAudit.blocking_open_count || 0;
  const optionalCount = intentAudit.optional_open_count || 0;
  const openQuestions = intentAudit.open_questions || [];
  const resolvedQuestions = intentAudit.resolved_questions || [];

  const handlePickOption = async (questionId, optionId) => {
    setBusyQid(questionId);
    try {
      await onAnswerQuestion(questionId, optionId, notesByQid[questionId] || "");
    } finally {
      setBusyQid(null);
    }
  };

  return (
    <section
      className="kiss-card"
      style={{ borderColor: isReady ? "#22c55e" : "#eab308" }}
      aria-label="Struktur und User-Intent Gate"
    >
      <div className="kiss-card-header">
        <div>
          <div className="kiss-section-label">
            🧭 Gate 1 · Bestehende Struktur & User-Intent hinterfragen (vor dem Sortieren)
          </div>
          <div style={{ fontSize: "0.84rem", color: "#e2e8f0", marginTop: "0.15rem" }}>
            {isReady
              ? "✅ Struktur-Intent ist geklärt — das Sortier-Gate ist offen (Domänen & Ordnerzwecke sind aktiv)."
              : `🔒 Noch ${blockingCount} klärungsbedürftige Struktur-Frage(n) offen — bitte zuerst beantworten, damit nichts falsch einsortiert wird.`}
          </div>
        </div>

        <div className="kiss-row">
          {isReady ? (
            <span className="kiss-badge kiss-badge-green">✅ Sortier-Gate offen</span>
          ) : (
            <span className="kiss-badge kiss-badge-yellow">🔒 {blockingCount} Blocker offen</span>
          )}
          {optionalCount > 0 && (
            <span className="kiss-badge kiss-badge-slate">💡 {optionalCount} optionale Rückfrage(n)</span>
          )}
          {!isReady && (
            <button
              type="button"
              className="kiss-btn kiss-btn-warning kiss-btn-xs"
              onClick={() => onToggleUnlockGate(true)}
              title="Offene Fragen vorläufig mit den abgeleiteten Standard-Annahmen überspringen"
            >
              ⚡ Mit Standard-Annahmen freischalten
            </button>
          )}
          {intentAudit.gate_unlocked_override && blockingCount > 0 && (
            <button
              type="button"
              className="kiss-btn-ghost kiss-btn-xs"
              onClick={() => onToggleUnlockGate(false)}
            >
              🔒 Gate wieder streng prüfen
            </button>
          )}
          {resolvedQuestions.length > 0 && (
            <button
              type="button"
              className="kiss-btn-ghost kiss-btn-xs"
              onClick={() => setShowResolved((v) => !v)}
            >
              {showResolved ? "▾ Geklärte ausblenden" : `▸ ${resolvedQuestions.length} geklärte Antwort(en)`}
            </button>
          )}
        </div>
      </div>

      {/* Open Targeted Intent Questions */}
      {openQuestions.length > 0 && (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.65rem" }}>
          {openQuestions.map((q) => (
            <div
              key={q.question_id}
              className="kiss-logic-item"
              style={{ borderColor: q.blocking ? "#eab308" : "#475569" }}
            >
              <div className="kiss-row" style={{ justifyContent: "space-between" }}>
                <div className="kiss-row">
                  <span className={`kiss-badge ${q.blocking ? "kiss-badge-yellow" : "kiss-badge-slate"}`}>
                    {q.blocking ? "🔒 Vor Sortierung klären" : "💡 Optional"}
                  </span>
                  <strong style={{ fontSize: "0.86rem" }}>{q.title_de}</strong>
                </div>
                <CopyPathButton path={q.host_path} />
              </div>

              <div style={{ fontSize: "0.8rem", color: "#cbd5e1" }}>{q.explanation_de}</div>

              <div className="kiss-row">
                <input
                  type="text"
                  className="kiss-input"
                  style={{ flex: "1 1 260px", fontSize: "0.78rem", padding: "0.32rem 0.6rem" }}
                  placeholder="Optional: Eigene Notiz / feinere Regel für diesen Ordner…"
                  value={notesByQid[q.question_id] || ""}
                  onChange={(e) => setNotesByQid((prev) => ({ ...prev, [q.question_id]: e.target.value }))}
                  aria-label={`Eigene Notiz zu ${q.host_path}`}
                />
              </div>

              <div className="kiss-row">
                {(q.options || []).map((opt) => (
                  <button
                    key={opt.option_id}
                    type="button"
                    className="kiss-btn kiss-btn-xs"
                    disabled={busyQid === q.question_id}
                    onClick={() => handlePickOption(q.question_id, opt.option_id)}
                  >
                    {opt.label_de}
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

      {showResolved && resolvedQuestions.length > 0 && (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.4rem", borderTop: "1px solid #334155", paddingTop: "0.55rem" }}>
          {resolvedQuestions.map((rq) => (
            <div key={rq.question_id} className="kiss-row" style={{ justifyContent: "space-between", fontSize: "0.78rem", color: "#94a3b8" }}>
              <span>
                ✅ <strong>{rq.host_path}</strong> → Antwort: <code>{rq.chosen_option_id}</code>
                {rq.user_note_de ? ` (${rq.user_note_de})` : ""}
              </span>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
