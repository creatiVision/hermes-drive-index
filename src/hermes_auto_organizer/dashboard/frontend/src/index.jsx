/**
 * Hermes Auto-Organizer & Sync/Mirror — Modular KISS Dashboard Entry Point.
 * Built with esbuild -> ../dist/index.js (IIFE compatible with window.__HERMES_PLUGIN_SDK__).
 */

import { h, useState, useEffect, useCallback, SDK, apiCall } from "./sdk.js";
import { injectKissStyles } from "./styles.js";
import { OrganizerView } from "./views/OrganizerView.jsx";
import { SyncMirrorView } from "./views/SyncMirrorView.jsx";
import { SystemView } from "./views/SystemView.jsx";

injectKissStyles();

const TOP_TABS = [
  { id: "tab-organizer", key: "organizer", label: "🗂️ Dateiorganisation" },
  { id: "tab-sync-mirror", key: "sync-mirror", label: "☁️ Sync & Mirror" },
  { id: "tab-system", key: "system", label: "⚙️ System" },
];

function AutoOrganizerApp() {
  const [activeTab, setActiveTab] = useState("organizer");
  const [notice, setNotice] = useState(null);

  const showNotice = useCallback((message, isError = false) => {
    setNotice({ message, isError });
  }, []);

  const handleTabKeyDown = (e) => {
    const keys = TOP_TABS.map((t) => t.key);
    const currentIdx = keys.indexOf(activeTab);
    let nextIdx = currentIdx;
    if (e.key === "ArrowRight") nextIdx = (currentIdx + 1) % keys.length;
    else if (e.key === "ArrowLeft") nextIdx = (currentIdx - 1 + keys.length) % keys.length;
    else if (e.key === "Home") nextIdx = 0;
    else if (e.key === "End") nextIdx = keys.length - 1;
    else return;

    e.preventDefault();
    const target = TOP_TABS[nextIdx];
    setActiveTab(target.key);
    const el = document.getElementById(target.id);
    if (el) el.focus();
  };

  return (
    <div className="auto-org-container">
      <header className="kiss-header">
        <div className="kiss-brand">
          <div>
            <div className="kiss-brand-title">🗂️ Hermes File Organizer & Sync</div>
            <div className="kiss-brand-sub">
              KISS · Baum-Zuerst · Vorab-Logik-Check · Komplette Host-Pfade · SHA-256 Rollback
            </div>
          </div>
        </div>

        <div
          className="kiss-tablist"
          role="tablist"
          aria-label="Programmbereiche"
          onKeyDown={handleTabKeyDown}
        >
          {TOP_TABS.map((t) => {
            const isSelected = activeTab === t.key;
            return (
              <button
                key={t.key}
                id={t.id}
                type="button"
                role="tab"
                aria-selected={isSelected}
                tabIndex={isSelected ? 0 : -1}
                className={`kiss-tab ${isSelected ? "active" : ""}`}
                onClick={() => setActiveTab(t.key)}
              >
                {t.label}
              </button>
            );
          })}
        </div>
      </header>

      {notice && (
        <div className={`kiss-notice ${notice.isError ? "error" : ""}`} role="status" aria-live="polite">
          <span>{notice.message}</span>
          <button
            type="button"
            className="kiss-btn-ghost kiss-btn-xs"
            onClick={() => setNotice(null)}
            aria-label="Hinweis schließen"
          >
            ✕
          </button>
        </div>
      )}

      {activeTab === "organizer" && <OrganizerView onNotice={showNotice} />}
      {activeTab === "sync-mirror" && <SyncMirrorView onNotice={showNotice} />}
      {activeTab === "system" && <SystemView onNotice={showNotice} />}
    </div>
  );
}

function HeaderStatus() {
  const [overview, setOverview] = useState(null);
  useEffect(() => {
    apiCall("/system/overview").then(setOverview).catch(() => null);
  }, []);

  if (!overview) return null;
  const writableCount = (overview.mounts || []).filter((m) => m.is_writable).length;
  return (
    <div
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: "0.375rem",
        fontSize: "0.75rem",
        color: "#94a3b8",
      }}
    >
      <span
        style={{
          width: "8px",
          height: "8px",
          borderRadius: "9999px",
          backgroundColor: writableCount > 0 ? "#4ade80" : "#f59e0b",
        }}
      />
      <span>Organizer: {writableCount} Laufwerke bereit</span>
    </div>
  );
}

if (SDK && typeof window !== "undefined" && window.__HERMES_PLUGINS__) {
  window.__HERMES_PLUGINS__.register("auto-organizer", AutoOrganizerApp);
  window.__HERMES_PLUGINS__.registerSlot("auto-organizer", "header-right", HeaderStatus);
}
