/**
 * Program Area 2: Dedicated Sync & Mirror Workspace (100% independent of File Organizer).
 * - Sub-Tab A: Google Drive Mirror (Active: Mappings CRUD, 3-Way Integrity Check, Conflict Resolver, Deletion-Guard)
 * - Sub-Tab B: Syncthing LAN-Mesh (Read-Only Monitor + GDrive Overlap Warnings)
 */

import { h, Fragment, useState, useEffect, useCallback, apiCall, formatBytes, CopyPathButton } from "../sdk.js";

function healthBadge(health) {
  if (health === "in_sync") return <span className="kiss-badge kiss-badge-green">🟢 Synchron</span>;
  if (health === "drift") return <span className="kiss-badge kiss-badge-yellow">🟡 Änderungen offen</span>;
  if (health === "conflict") return <span className="kiss-badge kiss-badge-red">🔴 Konflikt / Hash-Fehler</span>;
  if (health === "disconnected") return <span className="kiss-badge kiss-badge-slate">🔌 Drive nicht verbunden</span>;
  return <span className="kiss-badge kiss-badge-slate">⏳ Noch nicht geprüft</span>;
}

export function SyncMirrorView({ onNotice }) {
  const [subTab, setSubTab] = useState("gdrive"); // "gdrive" | "syncthing"
  const [mappings, setMappings] = useState([]);
  const [syncthing, setSyncthing] = useState(null);
  const [verifyReport, setVerifyReport] = useState(null);
  const [verifyingId, setVerifyingId] = useState(null);
  const [executingId, setExecutingId] = useState(null);
  const [resolutions, setResolutions] = useState({});
  const [showForm, setShowForm] = useState(false);

  const [form, setForm] = useState({
    name: "",
    local_path: "",
    drive_folder_path: "",
    direction: "bidirectional",
    deletion_guard: true,
  });

  const loadAll = useCallback(async () => {
    try {
      const [mRes, sRes] = await Promise.all([
        apiCall("/mirror/mappings"),
        apiCall("/mirror/syncthing"),
      ]);
      setMappings((mRes && mRes.mappings) || []);
      setSyncthing(sRes || null);
    } catch (err) {
      onNotice(`Sync & Mirror konnte nicht geladen werden: ${err.message}`, true);
    }
  }, [onNotice]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleSaveMapping = async (e) => {
    e.preventDefault();
    try {
      await apiCall("/mirror/mappings", {
        method: "POST",
        body: JSON.stringify(form),
      });
      onNotice(`Mirror-Mapping '${form.name}' gespeichert.`);
      setForm({ name: "", local_path: "", drive_folder_path: "", direction: "bidirectional", deletion_guard: true });
      setShowForm(false);
      await loadAll();
    } catch (err) {
      onNotice(`Fehler beim Speichern: ${err.message}`, true);
    }
  };

  const handleDeleteMapping = async (id, name) => {
    try {
      await apiCall(`/mirror/mappings/${encodeURIComponent(id)}`, { method: "DELETE" });
      onNotice(`Mirror-Mapping '${name}' entfernt.`);
      if (verifyReport && verifyReport.mapping_id === id) setVerifyReport(null);
      await loadAll();
    } catch (err) {
      onNotice(`Fehler beim Entfernen: ${err.message}`, true);
    }
  };

  const handleVerify = async (id) => {
    setVerifyingId(id);
    setResolutions({});
    try {
      const res = await apiCall(`/mirror/${encodeURIComponent(id)}/verify`, { method: "POST" });
      setVerifyReport(res);
      await loadAll();
    } catch (err) {
      onNotice(`Integritätsprüfung fehlgeschlagen: ${err.message}`, true);
    } finally {
      setVerifyingId(null);
    }
  };

  const handleExecuteSync = async (id) => {
    setExecutingId(id);
    try {
      const res = await apiCall(`/mirror/${encodeURIComponent(id)}/execute`, {
        method: "POST",
        body: JSON.stringify({ conflict_resolutions: resolutions, allow_deletions: false }),
      });
      onNotice(`Sync abgeschlossen: ${res.uploaded || 0} hochgeladen, ${res.downloaded || 0} heruntergeladen.`);
      await handleVerify(id);
    } catch (err) {
      onNotice(`Sync nicht ausgeführt: ${err.message}`, true);
    } finally {
      setExecutingId(null);
    }
  };

  return (
    <Fragment>
      {/* Sub-Navigation */}
      <div className="kiss-row" style={{ justifyContent: "space-between" }}>
        <div className="kiss-row">
          <button
            type="button"
            className={`kiss-pill ${subTab === "gdrive" ? "active" : ""}`}
            onClick={() => setSubTab("gdrive")}
          >
            ☁️ Google Drive Mirror ({mappings.length})
          </button>
          <button
            type="button"
            className={`kiss-pill ${subTab === "syncthing" ? "active" : ""}`}
            onClick={() => setSubTab("syncthing")}
          >
            🔄 Syncthing LAN-Monitor ({(syncthing && syncthing.total_folders) || 0})
            {syncthing && syncthing.overlap_warnings_count > 0 && (
              <span className="kiss-badge kiss-badge-yellow">⚠️ {syncthing.overlap_warnings_count}</span>
            )}
          </button>
        </div>

        {subTab === "gdrive" && (
          <button
            type="button"
            className="kiss-btn kiss-btn-primary kiss-btn-xs"
            onClick={() => setShowForm(!showForm)}
          >
            {showForm ? "✕ Schließen" : "+ Neues Mirror-Mapping"}
          </button>
        )}
      </div>

      {/* SUB-TAB A: Google Drive Mirror (Active) */}
      {subTab === "gdrive" && (
        <Fragment>
          {showForm && (
            <form className="kiss-card" onSubmit={handleSaveMapping}>
              <div className="kiss-section-label">Neues Google Drive ↔ Lokal Mirror-Paar</div>
              <div className="kiss-row">
                <input
                  className="kiss-input"
                  style={{ flex: "1 1 200px" }}
                  placeholder="Name (z. B. Buchhaltung 2026)"
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  required
                />
                <select
                  className="kiss-select"
                  value={form.direction}
                  onChange={(e) => setForm({ ...form, direction: e.target.value })}
                >
                  <option value="bidirectional">↔ Bidirektional</option>
                  <option value="push">⬆️ Nur Push (Lokal → GDrive Mirror)</option>
                  <option value="pull">⬇️ Nur Pull (GDrive → Lokal Mirror)</option>
                </select>
              </div>
              <div className="kiss-row">
                <input
                  className="kiss-input kiss-input-grow"
                  placeholder="Kompletter Host-Pfad (z. B. /media/work-data/001_cv-bookaccount)"
                  value={form.local_path}
                  onChange={(e) => setForm({ ...form, local_path: e.target.value })}
                  required
                />
                <input
                  className="kiss-input kiss-input-grow"
                  placeholder="Google-Drive-Pfad (z. B. Personal Files/Accounting)"
                  value={form.drive_folder_path}
                  onChange={(e) => setForm({ ...form, drive_folder_path: e.target.value })}
                  required
                />
              </div>
              <div className="kiss-row" style={{ justifyContent: "space-between" }}>
                <label className="kiss-row" style={{ fontSize: "0.82rem" }}>
                  <input
                    type="checkbox"
                    className="kiss-checkbox"
                    checked={form.deletion_guard}
                    onChange={(e) => setForm({ ...form, deletion_guard: e.target.checked })}
                  />
                  🛡️ Deletion-Guard aktiv (niemals automatisch löschen)
                </label>
                <button type="submit" className="kiss-btn kiss-btn-success kiss-btn-xs">
                  ✓ Mirror-Paar speichern
                </button>
              </div>
            </form>
          )}

          <section className="kiss-card">
            <div className="kiss-section-label">☁️ Konfigurierte Google-Drive-Mirror-Paare (eigenständig ohne Sortier-Sperre)</div>
            {mappings.length === 0 ? (
              <div style={{ fontSize: "0.86rem", color: "#94a3b8", padding: "0.75rem 0" }}>
                Noch keine Mirror-Paare angelegt. Klicke oben auf <strong>„+ Neues Mirror-Mapping“</strong>, um einen lokalen Host-Ordner mit Google Drive zu verbinden und die 3-Wege-Integrität zu prüfen.
              </div>
            ) : (
              mappings.map((m) => (
                <div key={m.id} className="kiss-logic-item">
                  <div className="kiss-card-header">
                    <div className="kiss-row">
                      <strong>{m.name}</strong>
                      <span className="kiss-badge kiss-badge-blue">{m.direction}</span>
                      {healthBadge(m.last_health)}
                      {m.deletion_guard && <span className="kiss-badge kiss-badge-green">🛡️ Deletion-Guard</span>}
                      {m.has_syncthing_overlap && (
                        <span className="kiss-badge kiss-badge-yellow">⚠️ Syncthing-Überschneidung</span>
                      )}
                    </div>
                    <div className="kiss-row">
                      <button
                        type="button"
                        className="kiss-btn kiss-btn-primary kiss-btn-xs"
                        disabled={verifyingId === m.id}
                        onClick={() => handleVerify(m.id)}
                      >
                        {verifyingId === m.id ? "Prüfe 3-Wege…" : "🔍 3-Wege-Integrität prüfen"}
                      </button>
                      <button
                        type="button"
                        className="kiss-btn-ghost kiss-btn-xs"
                        onClick={() => handleDeleteMapping(m.id, m.name)}
                      >
                        Entfernen
                      </button>
                    </div>
                  </div>

                  <div className="kiss-diff-box">
                    <div className="kiss-diff-line">
                      <span className="kiss-diff-label">Lokal:</span>
                      <span className="kiss-path">{m.local_host_path}</span>
                      <CopyPathButton path={m.local_host_path} />
                    </div>
                    <div className="kiss-diff-line">
                      <span className="kiss-diff-label">Drive:</span>
                      <span className="kiss-path kiss-path-muted">{m.drive_folder_path}</span>
                    </div>
                  </div>

                  {(m.syncthing_overlaps || []).map((ov, idx) => (
                    <div key={idx} style={{ fontSize: "0.78rem", color: "#fde047" }}>
                      ⚠️ {ov.warning_de}
                    </div>
                  ))}
                </div>
              ))
            )}
          </section>

          {/* 3-Way Integrity Verification Result */}
          {verifyReport && (
            <section className="kiss-card" aria-label="3-Wege-Integritätsbericht">
              <div className="kiss-card-header">
                <div>
                  <div className="kiss-section-label">🔍 3-Wege-Integritätsbericht: {verifyReport.mapping_name}</div>
                  <div className="kiss-row" style={{ marginTop: "0.25rem" }}>
                    {healthBadge(verifyReport.health)}
                    <span style={{ fontSize: "0.82rem", color: "#cbd5e1" }}>
                      ⬆️ {verifyReport.summary.to_upload} Upload · ⬇️ {verifyReport.summary.to_download} Download ·
                      🟢 {verifyReport.summary.in_sync} Synchron · 🔴 {verifyReport.summary.conflicts} Konflikte ·
                      🗑️ {verifyReport.summary.local_deleted + verifyReport.summary.remote_deleted} Lösch-Hinweise
                    </span>
                  </div>
                </div>
                {verifyReport.drive_connected && (
                  <button
                    type="button"
                    className="kiss-btn kiss-btn-success kiss-btn-xs"
                    disabled={executingId === verifyReport.mapping_id}
                    onClick={() => handleExecuteSync(verifyReport.mapping_id)}
                  >
                    {executingId === verifyReport.mapping_id ? "Synchronisiere…" : "▶ Geprüften Sync ausführen"}
                  </button>
                )}
              </div>

              {!verifyReport.drive_connected && (
                <div className="kiss-notice">
                  <span>🔌 {verifyReport.message_de}</span>
                </div>
              )}

              {(verifyReport.items || []).map((item) => {
                const isConflict = item.action === "conflict" || item.action === "integrity_mismatch";
                return (
                  <div key={item.relative_path} className="kiss-file-row" style={{ border: "1px solid #1e293b", borderRadius: "0.45rem" }}>
                    <div className="kiss-file-top">
                      <div className="kiss-row">
                        <span className={`kiss-badge ${isConflict ? "kiss-badge-red" : item.action === "in_sync" ? "kiss-badge-green" : "kiss-badge-blue"}`}>
                          {item.action}
                        </span>
                        <span className="kiss-path">{item.local_host_path}</span>
                      </div>
                      <CopyPathButton path={item.local_host_path} />
                    </div>
                    <div style={{ fontSize: "0.78rem", color: "#cbd5e1" }}>{item.reason}</div>
                    <div style={{ fontSize: "0.74rem", color: "#94a3b8" }}>
                      Lokal: {item.local_size != null ? formatBytes(item.local_size) : "—"} (MD5: {(item.local_md5 || "—").slice(0, 12)}) ·
                      Cloud: {item.drive_size != null ? formatBytes(item.drive_size) : "—"} (MD5: {(item.drive_md5 || "—").slice(0, 12)})
                    </div>

                    {isConflict && (
                      <div className="kiss-row" style={{ marginTop: "0.25rem" }}>
                        <span style={{ fontSize: "0.78rem", fontWeight: 700 }}>Konflikt lösen:</span>
                        {[
                          { val: "keep_local", label: "Lokal behalten (Upload)" },
                          { val: "keep_remote", label: "Cloud behalten (Download)" },
                          { val: "rename_both", label: "Beide behalten" },
                        ].map((opt) => (
                          <button
                            key={opt.val}
                            type="button"
                            className={`kiss-pill ${resolutions[item.relative_path] === opt.val ? "active" : ""}`}
                            onClick={() => setResolutions((prev) => ({ ...prev, [item.relative_path]: opt.val }))}
                          >
                            {opt.label}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}
            </section>
          )}
        </Fragment>
      )}

      {/* SUB-TAB B: Syncthing LAN-Mesh (Read-Only Monitor) */}
      {subTab === "syncthing" && (
        <section className="kiss-card">
          <div className="kiss-section-label">🔄 Syncthing LAN-Mesh (Read-Only Überwachung & GDrive-Überschneidungen)</div>
          {!syncthing || (syncthing.folders || []).length === 0 ? (
            <div style={{ fontSize: "0.85rem", color: "#94a3b8" }}>
              Keine lokale Syncthing-Konfiguration (`~/.config/syncthing/config.xml`) gefunden.
            </div>
          ) : (
            (syncthing.folders || []).map((sf) => (
              <div key={sf.id} className="kiss-logic-item">
                <div className="kiss-card-header">
                  <div className="kiss-row">
                    <strong>{sf.label || sf.id}</strong>
                    <span className="kiss-badge kiss-badge-blue">{sf.type}</span>
                    {sf.has_gdrive_overlap && (
                      <span className="kiss-badge kiss-badge-yellow">
                        ⚠️ Auch in GDrive-Mirror: {(sf.overlapping_gdrive_mirrors || []).join(", ")}
                      </span>
                    )}
                  </div>
                  <span style={{ fontSize: "0.78rem", color: "#94a3b8" }}>
                    Peers: {(sf.peers || []).join(", ") || "—"}
                  </span>
                </div>
                <div className="kiss-row" style={{ justifyContent: "space-between" }}>
                  <span className="kiss-path">{sf.path}</span>
                  <CopyPathButton path={sf.path} />
                </div>
              </div>
            ))
          )}
        </section>
      )}
    </Fragment>
  );
}
