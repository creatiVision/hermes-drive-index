/**
 * Program Area 3: System & Diagnostics (Mounts, Disk Usage, Path Validator).
 */

import { h, Fragment, useState, useEffect, apiCall, CopyPathButton } from "../sdk.js";

export function SystemView({ onNotice }) {
  const [overview, setOverview] = useState(null);
  const [checkPath, setCheckPath] = useState("");
  const [checkResult, setCheckResult] = useState(null);

  useEffect(() => {
    apiCall("/system/overview")
      .then(setOverview)
      .catch((err) => onNotice(`System-Übersicht fehlgeschlagen: ${err.message}`, true));
  }, [onNotice]);

  const handleCheckPath = async () => {
    if (!checkPath.trim()) return;
    try {
      const res = await apiCall("/system/check-path", {
        method: "POST",
        body: JSON.stringify({ path: checkPath.trim() }),
      });
      setCheckResult(res);
    } catch (err) {
      onNotice(`Pfadprüfung fehlgeschlagen: ${err.message}`, true);
    }
  };

  return (
    <Fragment>
      <section className="kiss-card">
        <div className="kiss-section-label">⚙️ Laufwerke & Container-Mounts (nur Host-Pfade)</div>
        {overview && (
          <div className="kiss-stats-strip">
            <span>Umgebung: <strong>{overview.in_container ? "Docker-Container" : "Direkt auf Host"}</strong></span>
            <span>Lokaler GDrive-SQLite-Index: <strong>{overview.drive_index_db_exists ? "✓ Vorhanden" : "Nicht erstellt"}</strong></span>
          </div>
        )}

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(340px, 1fr))", gap: "0.65rem" }}>
          {((overview && overview.mounts) || []).map((m) => (
            <div key={m.host_path} className="kiss-logic-item">
              <div className="kiss-card-header">
                <strong style={{ fontSize: "0.86rem" }}>{m.label}</strong>
                <span className={`kiss-badge ${m.is_writable ? "kiss-badge-green" : m.accessible ? "kiss-badge-yellow" : "kiss-badge-red"}`}>
                  {m.is_writable ? "Schreibbar" : m.accessible ? "Nur Lesen" : "Nicht gemountet"}
                </span>
              </div>
              <div className="kiss-row" style={{ justifyContent: "space-between" }}>
                <span className="kiss-path">{m.host_path}</span>
                <CopyPathButton path={m.host_path} />
              </div>
              <div style={{ fontSize: "0.76rem", color: "#94a3b8" }}>
                {m.total_gb > 0 ? `${m.free_gb} GB frei von ${m.total_gb} GB (${m.used_percent}% belegt)` : m.description}
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="kiss-card">
        <div className="kiss-section-label">🔎 Host-Pfad-Prüfer</div>
        <div className="kiss-row">
          <input
            type="text"
            className="kiss-input kiss-input-grow"
            placeholder="/media/work-data/mein-ordner"
            value={checkPath}
            onChange={(e) => setCheckPath(e.target.value)}
          />
          <button type="button" className="kiss-btn kiss-btn-primary kiss-btn-xs" onClick={handleCheckPath}>
            Pfad prüfen
          </button>
        </div>
        {checkResult && (
          <div className={`kiss-notice ${checkResult.valid ? "" : "error"}`}>
            <span>{checkResult.message}</span>
          </div>
        )}
      </section>
    </Fragment>
  );
}
