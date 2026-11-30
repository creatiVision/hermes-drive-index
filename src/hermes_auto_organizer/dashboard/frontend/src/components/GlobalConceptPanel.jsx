/**
 * Zone 0 (Step 1 — Always in Context): Dynamic Global Multi-Drive Organization Map.
 * Displays all dynamically discovered drives (Host paths, Level 1 & 2 structures,
 * Dumpzone vs Target Drive vs Protected roles, Sync/Mirror metadata, active Hermes
 * multimodal AI slots, and Cross-Drive KISS logic findings).
 */

import { h, useState, CopyPathButton } from "../sdk.js";

function roleMeta(role) {
  if (role === "dumpzone") {
    return { icon: "📥", label: "Eingangs-Dumpzone", badge: "kiss-badge-yellow" };
  }
  if (role === "protected") {
    return { icon: "🔒", label: "Geschützt", badge: "kiss-badge-slate" };
  }
  return { icon: "🗄️", label: "Ziel-Laufwerk", badge: "kiss-badge-blue" };
}

export function GlobalConceptPanel({
  systemMap,
  loading,
  onRefresh,
  onChangeDriveRole,
  onIgnoreGlobalIssue,
  onSelectDrive,
}) {
  const [expanded, setExpanded] = useState(true);
  const [busyRolePath, setBusyRolePath] = useState(null);

  if (!systemMap) {
    return (
      <section className="kiss-card" aria-label="Globales Organisationskonzept">
        <div className="kiss-card-header">
          <div className="kiss-section-label">
            🌐 Schritt 1 · Globales Multi-Drive-Organisationskonzept (dynamische Selbst-Erforschung)
          </div>
          <button type="button" className="kiss-btn kiss-btn-xs" disabled={loading} onClick={onRefresh}>
            {loading ? "Erforsche Laufwerke…" : "🔄 Neu einlesen"}
          </button>
        </div>
        <div style={{ fontSize: "0.84rem", color: "#94a3b8" }}>
          {loading ? "Erforsche alle gemounteten Laufwerke, Ebene 1 & 2, Syncthing & Hermes-Modelle…" : "Noch kein Systemkonzept geladen."}
        </div>
      </section>
    );
  }

  const drives = systemMap.drives || [];
  const counts = systemMap.counts || {};
  const globalIssues = systemMap.cross_drive_issues || [];
  const activeModels = (systemMap.active_hermes_models && systemMap.active_hermes_models.slots) || {};
  const cliTools = (systemMap.active_hermes_models && systemMap.active_hermes_models.cli_tools) || {};
  const totalTargetFolders = (counts.total_level1_folders || 0) + (counts.total_level2_folders || 0);

  const handleRoleSelect = async (hostPath, newRole) => {
    setBusyRolePath(hostPath);
    try {
      await onChangeDriveRole(hostPath, newRole);
    } finally {
      setBusyRolePath(null);
    }
  };

  return (
    <section className="kiss-card" style={{ borderColor: "#38bdf8" }} aria-label="Globales Multi-Drive Organisationskonzept">
      <div className="kiss-card-header">
        <div style={{ display: "flex", alignItems: "center", gap: "0.6rem", flexWrap: "wrap" }}>
          <button
            type="button"
            className="kiss-btn-ghost kiss-btn-xs"
            onClick={() => setExpanded((v) => !v)}
            aria-expanded={expanded}
          >
            {expanded ? "▾ Zuklappen" : "▸ Aufklappen"}
          </button>
          <div>
            <div className="kiss-section-label">
              🌐 Schritt 1 · Dynamisch erforschtes Gesamt-Organisationskonzept ({systemMap.node_id || "local"})
            </div>
            <div style={{ fontSize: "0.82rem", color: "#cbd5e1", marginTop: "0.1rem" }}>
              {systemMap.global_summary_de ||
                "Alle Laufwerke (Ebene 1 & 2) sind dauerhaft im Sortier-Kontext · Dumpzones sortieren immer nach außen auf Ziel-Drives."}
            </div>
          </div>
        </div>

        <div className="kiss-row">
          <span className="kiss-badge kiss-badge-yellow">📥 {counts.dumpzones || 0} Dumpzone(s)</span>
          <span className="kiss-badge kiss-badge-blue">🗄️ {counts.target_drives || 0} Ziel-Drive(s)</span>
          <span className="kiss-badge kiss-badge-slate">📁 {totalTargetFolders} Zielordner (E1/E2)</span>
          {globalIssues.length > 0 && (
            <span className="kiss-badge kiss-badge-yellow">🧭 {globalIssues.length} Global-Hinweis(e)</span>
          )}
          <button type="button" className="kiss-btn kiss-btn-xs" disabled={loading} onClick={onRefresh}>
            {loading ? "Aktualisiere…" : "🔄 Neu erforschen"}
          </button>
        </div>
      </div>

      {/* Active Hermes Profile AI Models strip */}
      <div className="kiss-stats-strip">
        <span><strong>🤖 Hermes-Profil-Modelle:</strong></span>
        {activeModels.vision && activeModels.vision.configured ? (
          <span className="kiss-badge kiss-badge-purple">👁️ Vision: {activeModels.vision.model}</span>
        ) : (
          <span className="kiss-badge kiss-badge-slate">👁️ Vision: nicht konfiguriert</span>
        )}
        {activeModels.audio && activeModels.audio.configured ? (
          <span className="kiss-badge kiss-badge-purple">🎙️ Audio/STT: {activeModels.audio.model}</span>
        ) : (
          <span className="kiss-badge kiss-badge-slate">🎙️ Audio: nicht konfiguriert</span>
        )}
        {activeModels.triage && activeModels.triage.configured && (
          <span className="kiss-badge kiss-badge-blue">🧠 Triage: {activeModels.triage.model}</span>
        )}
        <span className="kiss-badge kiss-badge-slate">
          🎬 CLI: {cliTools.ffmpeg ? "ffmpeg ✓" : "ffmpeg ✗"} · {cliTools.ffprobe ? "ffprobe ✓" : "ffprobe ✗"}
        </span>
      </div>

      {expanded && (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          {/* Discovered Drives Grid */}
          <div className="kiss-drive-grid">
            {drives.map((drv) => {
              const rm = roleMeta(drv.role);
              const l1 = drv.level1_signatures || [];
              const l2Count = drv.level2_count || (drv.level2_signatures || []).length;
              const stPeers = drv.syncthing_peers || [];
              const gdMirrors = drv.gdrive_mirrors || [];
              return (
                <div key={drv.host_path} className={`kiss-drive-tile ${drv.role}`}>
                  <div className="kiss-row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
                    <div style={{ minWidth: 0, flex: 1 }}>
                      <div className="kiss-row" style={{ gap: "0.35rem" }}>
                        <strong style={{ fontSize: "0.86rem" }}>{rm.icon} {drv.label}</strong>
                        <span className={`kiss-badge ${rm.badge}`}>{rm.label}</span>
                      </div>
                      <div className="kiss-path kiss-path-muted" style={{ fontSize: "0.74rem", marginTop: "0.15rem" }}>
                        {drv.host_path}
                      </div>
                    </div>
                    <CopyPathButton path={drv.host_path} label="📋" />
                  </div>

                  {/* Role Override Selector + Quick Evaluate */}
                  <div className="kiss-row" style={{ justifyContent: "space-between" }}>
                    <select
                      className="kiss-select"
                      style={{ fontSize: "0.74rem", padding: "0.2rem 0.45rem" }}
                      value={drv.role}
                      disabled={busyRolePath === drv.host_path}
                      onChange={(e) => handleRoleSelect(drv.host_path, e.target.value)}
                      aria-label={`Rolle für ${drv.host_path}`}
                    >
                      <option value="dumpzone">📥 Eingangs-Dumpzone</option>
                      <option value="target_drive">🗄️ Ziel-Laufwerk</option>
                      <option value="protected">🔒 Geschützt (nie ändern)</option>
                    </select>
                    {drv.role !== "protected" && (
                      <button
                        type="button"
                        className="kiss-btn kiss-btn-xs"
                        onClick={() => onSelectDrive(drv.host_path)}
                      >
                        🔍 Prüfen
                      </button>
                    )}
                  </div>

                  {/* Sync / Mirror Badges */}
                  {(stPeers.length > 0 || gdMirrors.length > 0) && (
                    <div className="kiss-row" style={{ gap: "0.3rem" }}>
                      {stPeers.length > 0 && (
                        <span className="kiss-badge kiss-badge-green">🔄 Syncthing ({stPeers.join(", ")})</span>
                      )}
                      {gdMirrors.map((m, i) => (
                        <span key={`gd-${i}`} className="kiss-badge kiss-badge-blue">☁️ GDrive: {m}</span>
                      ))}
                    </div>
                  )}

                  {/* Level 1 & Level 2 Preview */}
                  <div style={{ fontSize: "0.76rem", color: "#cbd5e1" }}>
                    {l1.length > 0 ? (
                      <span>
                        <strong>Ebene 1 ({l1.length}):</strong>{" "}
                        {l1.slice(0, 6).map((f) => f.name).join(", ")}
                        {l1.length > 6 ? ` … (+${l1.length - 6})` : ""}
                        {l2Count > 0 ? ` · Ebene 2: ${l2Count} Unterordner` : ""}
                      </span>
                    ) : (
                      <span style={{ color: "#94a3b8" }}>
                        {drv.loose_root_files_count || 0} lose Datei(en) · keine Unterordner
                      </span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>

          {/* Global Cross-Drive KISS Logic Issues */}
          {globalIssues.length > 0 && (
            <div className="kiss-logic-card">
              <div className="kiss-card-header">
                <strong style={{ fontSize: "0.86rem", color: "#fde047" }}>
                  🧭 Laufwerksübergreifender KISS-Logik-Check ({globalIssues.length} Hinweis(e))
                </strong>
              </div>
              {globalIssues.map((iss) => (
                <div key={iss.issue_key} className="kiss-logic-item">
                  <div className="kiss-row" style={{ justifyContent: "space-between" }}>
                    <strong style={{ fontSize: "0.84rem" }}>{iss.title_de}</strong>
                    <button
                      type="button"
                      className="kiss-btn-ghost kiss-btn-xs"
                      onClick={() => onIgnoreGlobalIssue(iss.issue_key)}
                    >
                      ✓ Gewollt / Ignorieren
                    </button>
                  </div>
                  <div style={{ fontSize: "0.8rem", color: "#cbd5e1" }}>{iss.explanation_de}</div>
                  {iss.recommendation_de && (
                    <div style={{ fontSize: "0.78rem", color: "#86efac" }}>
                      <strong>Empfehlung:</strong> {iss.recommendation_de}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
