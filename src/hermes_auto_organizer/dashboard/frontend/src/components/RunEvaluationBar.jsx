/**
 * Zone 4: Post-Run Evaluation Status, Batch Journal & 1-Click SHA-256 LIFO Rollback.
 */

import { h, useState, CopyPathButton } from "../sdk.js";

function verdictBadge(verdict) {
  if (verdict === "stable") return <span className="kiss-badge kiss-badge-green">🟢 Stabil</span>;
  if (verdict === "drift_review_required") return <span className="kiss-badge kiss-badge-yellow">🟡 Drift — Review nötig</span>;
  if (verdict === "paused_after_error_or_rollback") return <span className="kiss-badge kiss-badge-red">🔴 Pausiert (Manuell prüfen)</span>;
  return <span className="kiss-badge kiss-badge-slate">👁️ Erstlauf ausstehend</span>;
}

export function RunEvaluationBar({
  trustRecord,
  lastEvaluation,
  batches,
  onRollback,
  busyRollbackId,
}) {
  const [showHistory, setShowHistory] = useState(false);

  const verdict = (lastEvaluation && lastEvaluation.verdict) || (trustRecord && trustRecord.last_verdict) || "awaiting_first_acceptance";
  const reason = (lastEvaluation && lastEvaluation.reason_de) || (trustRecord && trustRecord.last_reason_de) || "";
  const latestBatch = batches && batches.length > 0 ? batches[0] : null;

  return (
    <section className="kiss-card" aria-label="Post-Run-Evaluation und Rollback-Journal">
      <div className="kiss-card-header">
        <div>
          <div className="kiss-section-label">🛡️ Post-Run-Evaluation & 1-Klick-Rollback (SHA-256 verifiziert)</div>
          <div className="kiss-row" style={{ marginTop: "0.3rem" }}>
            {verdictBadge(verdict)}
            <span style={{ fontSize: "0.84rem", color: "#e2e8f0" }}>{reason}</span>
          </div>
        </div>

        <div className="kiss-row">
          {latestBatch && latestBatch.can_rollback && (
            <button
              type="button"
              className="kiss-btn kiss-btn-danger kiss-btn-xs"
              disabled={busyRollbackId === latestBatch.batch_id}
              onClick={() => onRollback(latestBatch.batch_id)}
            >
              {busyRollbackId === latestBatch.batch_id
                ? "Rollback läuft…"
                : `↩ Letzten Lauf rückgängig (${latestBatch.executed_count} Dateien)`}
            </button>
          )}
          <button
            type="button"
            className="kiss-btn kiss-btn-xs"
            onClick={() => setShowHistory(!showHistory)}
          >
            📜 Journal ({(batches || []).length}) {showHistory ? "▴" : "▾"}
          </button>
        </div>
      </div>

      {showHistory && (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.6rem" }}>
          {(!batches || batches.length === 0) && (
            <div style={{ fontSize: "0.82rem", color: "#94a3b8" }}>
              Noch keine ausgeführten Batches für dieses Laufwerk.
            </div>
          )}
          {(batches || []).map((b) => (
            <div key={b.batch_id} className="kiss-logic-item">
              <div className="kiss-card-header">
                <div className="kiss-row">
                  <strong style={{ fontSize: "0.82rem" }}>Batch {b.batch_id.slice(0, 8)}</strong>
                  <span style={{ fontSize: "0.75rem", color: "#94a3b8" }}>{b.created_at}</span>
                  <span className={`kiss-badge ${b.rollback_state === "ROLLED_BACK" ? "kiss-badge-slate" : "kiss-badge-green"}`}>
                    {b.rollback_state} · {b.executed_count} Dateien
                  </span>
                </div>
                {b.can_rollback && (
                  <button
                    type="button"
                    className="kiss-btn kiss-btn-danger kiss-btn-xs"
                    disabled={busyRollbackId === b.batch_id}
                    onClick={() => onRollback(b.batch_id)}
                  >
                    ↩ Rollback
                  </button>
                )}
              </div>

              {(b.files || []).map((f, idx) => (
                <div key={idx} className="kiss-diff-box" style={{ borderLeftColor: "#475569" }}>
                  <div className="kiss-diff-line">
                    <span className="kiss-diff-label">Von:</span>
                    <span className="kiss-path kiss-path-muted">{f.source_host_path}</span>
                    <CopyPathButton path={f.source_host_path} />
                  </div>
                  <div className="kiss-diff-line">
                    <span className="kiss-diff-label">Nach:</span>
                    <span className="kiss-path">{f.destination_host_path}</span>
                    <CopyPathButton path={f.destination_host_path} />
                  </div>
                  <div style={{ fontSize: "0.72rem", color: "#94a3b8" }}>
                    SHA-256: <code>{(f.source_sha256 || "").slice(0, 16)}…</code> · Status: {f.rollback_state}
                  </div>
                </div>
              ))}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
