(() => {
  // src/sdk.js
  var SDK = typeof window !== "undefined" ? window.__HERMES_PLUGIN_SDK__ : null;
  var React = SDK ? SDK.React : null;
  var h = React ? React.createElement : () => null;
  var Fragment = React ? React.Fragment : "div";
  var useState = (...args) => React.useState(...args);
  var useEffect = (...args) => React.useEffect(...args);
  var useCallback = (...args) => React.useCallback(...args);
  var useMemo = (...args) => React.useMemo(...args);
  var API_BASE = "/api/plugins/auto-organizer";
  async function apiCall(endpoint, options = {}) {
    const url = API_BASE + endpoint;
    const sdk = typeof window !== "undefined" && window.__HERMES_PLUGIN_SDK__ || SDK;
    if (sdk && typeof sdk.fetchJSON === "function") {
      const mergedHeaders2 = Object.assign(
        { "Content-Type": "application/json" },
        options && options.headers || {}
      );
      return await sdk.fetchJSON(url, Object.assign({}, options, { headers: mergedHeaders2 }));
    }
    const token = typeof window !== "undefined" ? window.__HERMES_SESSION_TOKEN__ : null;
    const baseHeaders = { "Content-Type": "application/json" };
    if (token) {
      baseHeaders["X-Hermes-Session-Token"] = token;
      baseHeaders["Authorization"] = "Bearer " + token;
    }
    const mergedHeaders = Object.assign(baseHeaders, options && options.headers || {});
    const fetchFn = sdk && sdk.authedFetch || window.fetch;
    const res = await fetchFn(url, Object.assign({}, options, { headers: mergedHeaders }));
    if (!res.ok) {
      let detail = await res.text();
      try {
        const parsed = JSON.parse(detail);
        detail = parsed.detail || parsed.error || detail;
      } catch (_) {
      }
      throw new Error(detail || `HTTP ${res.status}`);
    }
    return await res.json();
  }
  function formatBytes(bytes) {
    const n = Number(bytes || 0);
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    if (n < 1024 * 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(2)} MB`;
    return `${(n / (1024 * 1024 * 1024)).toFixed(2)} GB`;
  }
  function CopyPathButton({ path, label = "📋" }) {
    const [copied, setCopied] = useState(false);
    const handleCopy = (e) => {
      e.stopPropagation();
      if (!path) return;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(path).catch(() => {
        });
      }
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    };
    return /* @__PURE__ */ h("span", { className: "kiss-copy-wrap" }, /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: "kiss-btn-ghost kiss-btn-xs",
        onClick: handleCopy,
        "aria-label": "Dateipfad in die Zwischenablage kopieren",
        title: `Pfad kopieren: ${path}`
      },
      copied ? "✓ Kopiert!" : label
    ), /* @__PURE__ */ h("span", { className: "kiss-sr-only", "aria-live": "polite" }, copied ? `Pfad kopiert: ${path}` : ""));
  }

  // src/styles.js
  var KISS_STYLES = `
  .auto-org-container {
    position: relative;
    display: flex;
    flex-direction: column;
    gap: 1rem;
    padding: 1.25rem 1.5rem 5.5rem 1.5rem;
    width: 100%;
    max-width: 1380px;
    margin: 0 auto;
    box-sizing: border-box;
    font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    color: #f8fafc !important;
  }
  .auto-org-container *, .auto-org-container *::before, .auto-org-container *::after {
    box-sizing: border-box;
  }
  .auto-org-container h1, .auto-org-container h2, .auto-org-container h3, .auto-org-container h4 {
    color: #ffffff !important;
    margin: 0;
  }
  .auto-org-container button:focus-visible,
  .auto-org-container input:focus-visible,
  .auto-org-container select:focus-visible {
    outline: 2px solid #38bdf8 !important;
    outline-offset: 2px !important;
  }

  /* Header & Top-Level Tabs */
  .kiss-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 1rem;
    flex-wrap: wrap;
    border-bottom: 1px solid #334155;
    padding-bottom: 0.85rem;
  }
  .kiss-brand {
    display: flex;
    align-items: center;
    gap: 0.65rem;
  }
  .kiss-brand-title {
    font-size: 1.25rem;
    font-weight: 700;
    color: #ffffff !important;
  }
  .kiss-brand-sub {
    font-size: 0.78rem;
    color: #94a3b8 !important;
  }
  .kiss-tablist {
    display: inline-flex;
    gap: 0.35rem;
    background: #0f172a;
    border: 1px solid #334155;
    padding: 0.25rem;
    border-radius: 0.6rem;
    flex-wrap: wrap;
  }
  .kiss-tab {
    padding: 0.5rem 0.95rem;
    border: 1px solid transparent;
    border-radius: 0.45rem;
    background: transparent;
    color: #cbd5e1 !important;
    font-size: 0.85rem;
    font-weight: 600;
    cursor: pointer;
    transition: all 0.15s ease;
  }
  .kiss-tab:hover {
    background: #1e293b;
    color: #ffffff !important;
  }
  .kiss-tab.active {
    background: #2563eb;
    border-color: #3b82f6;
    color: #ffffff !important;
  }

  /* Cards & Sections */
  .kiss-card {
    background: #0f172a;
    border: 1px solid #334155;
    border-radius: 0.65rem;
    padding: 1rem 1.15rem;
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
  }
  .kiss-card-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 0.75rem;
    flex-wrap: wrap;
  }
  .kiss-section-label {
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: #94a3b8 !important;
  }

  /* Inputs & Buttons */
  .kiss-row {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    flex-wrap: wrap;
  }
  .kiss-input, .kiss-select {
    background: #020617 !important;
    color: #f8fafc !important;
    -webkit-text-fill-color: #f8fafc !important;
    border: 1px solid #475569 !important;
    border-radius: 0.45rem;
    padding: 0.5rem 0.75rem;
    font-size: 0.85rem;
  }
  .kiss-input-grow {
    flex: 1 1 320px;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  }
  .kiss-btn {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    padding: 0.5rem 0.9rem;
    border-radius: 0.45rem;
    font-size: 0.84rem;
    font-weight: 600;
    cursor: pointer;
    border: 1px solid #475569;
    background: #1e293b;
    color: #f8fafc !important;
    transition: all 0.15s ease;
  }
  .kiss-btn:hover:not(:disabled) {
    background: #334155;
    border-color: #64748b;
  }
  .kiss-btn:disabled {
    opacity: 0.45;
    cursor: not-allowed;
  }
  .kiss-btn-primary {
    background: #2563eb;
    border-color: #3b82f6;
    color: #ffffff !important;
  }
  .kiss-btn-primary:hover:not(:disabled) {
    background: #1d4ed8;
  }
  .kiss-btn-success {
    background: #15803d;
    border-color: #22c55e;
    color: #ffffff !important;
  }
  .kiss-btn-success:hover:not(:disabled) {
    background: #166534;
  }
  .kiss-btn-warning {
    background: rgba(234, 179, 8, 0.18);
    border-color: #eab308;
    color: #fde047 !important;
  }
  .kiss-btn-danger {
    background: rgba(239, 68, 68, 0.18);
    border-color: #ef4444;
    color: #fca5a5 !important;
  }
  .kiss-btn-ghost {
    background: transparent;
    border: 1px solid #334155;
    color: #cbd5e1 !important;
    border-radius: 0.35rem;
    cursor: pointer;
  }
  .kiss-btn-ghost:hover {
    background: #1e293b;
    color: #ffffff !important;
  }
  .kiss-btn-xs {
    padding: 0.22rem 0.5rem;
    font-size: 0.74rem;
    font-weight: 600;
  }

  /* Quick Drive Pills & Stats Strip */
  .kiss-pill {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    padding: 0.32rem 0.7rem;
    border-radius: 9999px;
    border: 1px solid #334155;
    background: #1e293b;
    color: #e2e8f0 !important;
    font-size: 0.78rem;
    font-weight: 600;
    cursor: pointer;
  }
  .kiss-pill.active {
    background: rgba(56, 189, 248, 0.2);
    border-color: #38bdf8;
    color: #7dd3fc !important;
  }
  .kiss-stats-strip {
    display: flex;
    gap: 0.85rem;
    flex-wrap: wrap;
    font-size: 0.82rem;
    color: #cbd5e1 !important;
    padding: 0.45rem 0.75rem;
    background: rgba(2, 6, 23, 0.6);
    border: 1px solid #1e293b;
    border-radius: 0.45rem;
  }

  /* Full Host Paths (NEVER truncated with ellipsis!) */
  .kiss-path {
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 0.8rem;
    line-height: 1.45;
    color: #f8fafc !important;
    word-break: break-all;
    overflow-wrap: anywhere;
    white-space: normal;
  }
  .kiss-path-muted {
    color: #94a3b8 !important;
  }
  .kiss-path-added {
    background: rgba(34, 197, 94, 0.2);
    color: #86efac !important;
    padding: 0.05rem 0.25rem;
    border-radius: 0.25rem;
    font-weight: 600;
  }

  /* Badges */
  .kiss-badge {
    display: inline-flex;
    align-items: center;
    gap: 0.25rem;
    padding: 0.16rem 0.5rem;
    border-radius: 9999px;
    font-size: 0.72rem;
    font-weight: 700;
    border: 1px solid transparent;
  }
  .kiss-badge-green { background: rgba(34, 197, 94, 0.16); border-color: #22c55e; color: #86efac !important; }
  .kiss-badge-yellow { background: rgba(234, 179, 8, 0.16); border-color: #eab308; color: #fde047 !important; }
  .kiss-badge-red { background: rgba(239, 68, 68, 0.16); border-color: #ef4444; color: #fca5a5 !important; }
  .kiss-badge-blue { background: rgba(56, 189, 248, 0.16); border-color: #38bdf8; color: #7dd3fc !important; }
  .kiss-badge-purple { background: rgba(168, 85, 247, 0.18); border-color: #a855f7; color: #e9d5ff !important; }
  .kiss-badge-slate { background: rgba(148, 163, 184, 0.16); border-color: #64748b; color: #cbd5e1 !important; }
  .kiss-btn-purple {
    background: rgba(147, 51, 234, 0.25);
    border-color: #a855f7;
    color: #f3e8ff !important;
  }
  .kiss-btn-purple:hover:not(:disabled) {
    background: rgba(147, 51, 234, 0.42);
  }
  .kiss-drive-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(310px, 1fr));
    gap: 0.65rem;
  }
  .kiss-drive-tile {
    background: rgba(2, 6, 23, 0.72);
    border: 1px solid #334155;
    border-radius: 0.5rem;
    padding: 0.7rem 0.85rem;
    display: flex;
    flex-direction: column;
    gap: 0.4rem;
  }
  .kiss-drive-tile.dumpzone {
    border-left: 3px solid #eab308;
  }
  .kiss-drive-tile.target_drive {
    border-left: 3px solid #38bdf8;
  }
  .kiss-drive-tile.protected {
    border-left: 3px solid #64748b;
    opacity: 0.85;
  }

  /* Drive Concept Summary Card (Zone 1B) */
  .kiss-concept-card {
    background: linear-gradient(135deg, rgba(15, 23, 42, 0.96), rgba(30, 58, 138, 0.2));
    border: 1px solid #3b82f6;
    border-radius: 0.65rem;
    padding: 1rem 1.15rem;
    display: flex;
    flex-direction: column;
    gap: 0.6rem;
  }
  .kiss-concept-list {
    margin: 0;
    padding-left: 1.2rem;
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
    font-size: 0.84rem;
    color: #e2e8f0 !important;
  }

  /* Pre-Sort KISS Logic Check (Zone 2) */
  .kiss-logic-ok {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0.6rem 0.95rem;
    border-radius: 0.5rem;
    background: rgba(21, 128, 61, 0.15);
    border: 1px solid #22c55e;
    font-size: 0.84rem;
    color: #86efac !important;
  }
  .kiss-logic-card {
    background: rgba(113, 63, 18, 0.18);
    border: 1px solid #eab308;
    border-radius: 0.65rem;
    padding: 0.95rem 1.1rem;
    display: flex;
    flex-direction: column;
    gap: 0.7rem;
  }
  .kiss-logic-item {
    background: rgba(15, 23, 42, 0.85);
    border: 1px solid #475569;
    border-radius: 0.5rem;
    padding: 0.75rem 0.9rem;
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
  }

  /* Expandable Plan Tree (Zone 3) */
  .kiss-group {
    border: 1px solid #334155;
    border-radius: 0.55rem;
    background: #020617;
    overflow: hidden;
  }
  .kiss-group-header {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 0.75rem;
    padding: 0.7rem 0.9rem;
    background: #1e293b;
    cursor: pointer;
    flex-wrap: wrap;
  }
  .kiss-group-left {
    display: flex;
    align-items: flex-start;
    gap: 0.55rem;
    flex: 1 1 420px;
    min-width: 0;
  }
  .kiss-file-list {
    display: flex;
    flex-direction: column;
  }
  .kiss-file-row {
    padding: 0.75rem 0.95rem;
    border-top: 1px solid #1e293b;
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
  }
  .kiss-file-row.excluded {
    opacity: 0.58;
    background: rgba(15, 23, 42, 0.4);
  }
  .kiss-file-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
    flex-wrap: wrap;
  }
  .kiss-diff-box {
    background: rgba(15, 23, 42, 0.9);
    border-left: 3px solid #38bdf8;
    border-radius: 0.3rem;
    padding: 0.45rem 0.7rem;
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
  }
  .kiss-diff-line {
    display: flex;
    gap: 0.5rem;
    align-items: baseline;
  }
  .kiss-diff-label {
    font-size: 0.72rem;
    font-weight: 700;
    color: #94a3b8 !important;
    min-width: 3rem;
    flex-shrink: 0;
  }

  /* Sticky Action Bar */
  .kiss-sticky-bar {
    position: sticky;
    bottom: 0.5rem;
    z-index: 30;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 0.75rem;
    flex-wrap: wrap;
    padding: 0.85rem 1.15rem;
    background: rgba(15, 23, 42, 0.96);
    backdrop-filter: blur(8px);
    border: 1px solid #38bdf8;
    border-radius: 0.65rem;
    box-shadow: 0 10px 30px rgba(0, 0, 0, 0.55);
  }

  /* Toast & Screen-reader helpers */
  .kiss-notice {
    padding: 0.65rem 0.95rem;
    border-radius: 0.5rem;
    background: rgba(30, 58, 138, 0.3);
    border: 1px solid #3b82f6;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 0.75rem;
    font-size: 0.85rem;
  }
  .kiss-notice.error {
    background: rgba(127, 29, 29, 0.35);
    border-color: #ef4444;
    color: #fecaca !important;
  }
  .kiss-sr-only {
    position: absolute;
    width: 1px;
    height: 1px;
    padding: 0;
    margin: -1px;
    overflow: hidden;
    clip: rect(0, 0, 0, 0);
    white-space: nowrap;
    border: 0;
  }
  .kiss-checkbox {
    width: 16px;
    height: 16px;
    accent-color: #38bdf8;
    cursor: pointer;
    flex-shrink: 0;
    margin-top: 2px;
  }
`;
  function injectKissStyles() {
    if (typeof document === "undefined") return;
    if (document.getElementById("auto-org-kiss-styles")) return;
    const el = document.createElement("style");
    el.id = "auto-org-kiss-styles";
    el.textContent = KISS_STYLES;
    document.head.appendChild(el);
  }

  // src/components/GlobalConceptPanel.jsx
  function roleMeta(role) {
    if (role === "dumpzone") {
      return { icon: "📥", label: "Eingangs-Dumpzone", badge: "kiss-badge-yellow" };
    }
    if (role === "protected") {
      return { icon: "🔒", label: "Geschützt", badge: "kiss-badge-slate" };
    }
    return { icon: "🗄️", label: "Ziel-Laufwerk", badge: "kiss-badge-blue" };
  }
  function GlobalConceptPanel({
    systemMap,
    loading,
    onRefresh,
    onChangeDriveRole,
    onIgnoreGlobalIssue,
    onSelectDrive
  }) {
    const [expanded, setExpanded] = useState(true);
    const [busyRolePath, setBusyRolePath] = useState(null);
    if (!systemMap) {
      return /* @__PURE__ */ h("section", { className: "kiss-card", "aria-label": "Globales Organisationskonzept" }, /* @__PURE__ */ h("div", { className: "kiss-card-header" }, /* @__PURE__ */ h("div", { className: "kiss-section-label" }, "🌐 Schritt 1 · Globales Multi-Drive-Organisationskonzept (dynamische Selbst-Erforschung)"), /* @__PURE__ */ h("button", { type: "button", className: "kiss-btn kiss-btn-xs", disabled: loading, onClick: onRefresh }, loading ? "Erforsche Laufwerke…" : "🔄 Neu einlesen")), /* @__PURE__ */ h("div", { style: { fontSize: "0.84rem", color: "#94a3b8" } }, loading ? "Erforsche alle gemounteten Laufwerke, Ebene 1 & 2, Syncthing & Hermes-Modelle…" : "Noch kein Systemkonzept geladen."));
    }
    const drives = systemMap.drives || [];
    const counts = systemMap.counts || {};
    const globalIssues = systemMap.cross_drive_issues || [];
    const activeModels = systemMap.active_hermes_models && systemMap.active_hermes_models.slots || {};
    const cliTools = systemMap.active_hermes_models && systemMap.active_hermes_models.cli_tools || {};
    const totalTargetFolders = (counts.total_level1_folders || 0) + (counts.total_level2_folders || 0);
    const handleRoleSelect = async (hostPath, newRole) => {
      setBusyRolePath(hostPath);
      try {
        await onChangeDriveRole(hostPath, newRole);
      } finally {
        setBusyRolePath(null);
      }
    };
    return /* @__PURE__ */ h("section", { className: "kiss-card", style: { borderColor: "#38bdf8" }, "aria-label": "Globales Multi-Drive Organisationskonzept" }, /* @__PURE__ */ h("div", { className: "kiss-card-header" }, /* @__PURE__ */ h("div", { style: { display: "flex", alignItems: "center", gap: "0.6rem", flexWrap: "wrap" } }, /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: "kiss-btn-ghost kiss-btn-xs",
        onClick: () => setExpanded((v) => !v),
        "aria-expanded": expanded
      },
      expanded ? "▾ Zuklappen" : "▸ Aufklappen"
    ), /* @__PURE__ */ h("div", null, /* @__PURE__ */ h("div", { className: "kiss-section-label" }, "🌐 Schritt 1 · Dynamisch erforschtes Gesamt-Organisationskonzept (", systemMap.node_id || "local", ")"), /* @__PURE__ */ h("div", { style: { fontSize: "0.82rem", color: "#cbd5e1", marginTop: "0.1rem" } }, systemMap.global_summary_de || "Alle Laufwerke (Ebene 1 & 2) sind dauerhaft im Sortier-Kontext · Dumpzones sortieren immer nach außen auf Ziel-Drives."))), /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-yellow" }, "📥 ", counts.dumpzones || 0, " Dumpzone(s)"), /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-blue" }, "🗄️ ", counts.target_drives || 0, " Ziel-Drive(s)"), /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-slate" }, "📁 ", totalTargetFolders, " Zielordner (E1/E2)"), globalIssues.length > 0 && /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-yellow" }, "🧭 ", globalIssues.length, " Global-Hinweis(e)"), /* @__PURE__ */ h("button", { type: "button", className: "kiss-btn kiss-btn-xs", disabled: loading, onClick: onRefresh }, loading ? "Aktualisiere…" : "🔄 Neu erforschen"))), /* @__PURE__ */ h("div", { className: "kiss-stats-strip" }, /* @__PURE__ */ h("span", null, /* @__PURE__ */ h("strong", null, "🤖 Hermes-Profil-Modelle:")), activeModels.vision && activeModels.vision.configured ? /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-purple" }, "👁️ Vision: ", activeModels.vision.model) : /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-slate" }, "👁️ Vision: nicht konfiguriert"), activeModels.audio && activeModels.audio.configured ? /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-purple" }, "🎙️ Audio/STT: ", activeModels.audio.model) : /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-slate" }, "🎙️ Audio: nicht konfiguriert"), activeModels.triage && activeModels.triage.configured && /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-blue" }, "🧠 Triage: ", activeModels.triage.model), /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-slate" }, "🎬 CLI: ", cliTools.ffmpeg ? "ffmpeg ✓" : "ffmpeg ✗", " · ", cliTools.ffprobe ? "ffprobe ✓" : "ffprobe ✗")), expanded && /* @__PURE__ */ h("div", { style: { display: "flex", flexDirection: "column", gap: "0.75rem" } }, /* @__PURE__ */ h("div", { className: "kiss-drive-grid" }, drives.map((drv) => {
      const rm = roleMeta(drv.role);
      const l1 = drv.level1_signatures || [];
      const l2Count = drv.level2_count || (drv.level2_signatures || []).length;
      const stPeers = drv.syncthing_peers || [];
      const gdMirrors = drv.gdrive_mirrors || [];
      return /* @__PURE__ */ h("div", { key: drv.host_path, className: `kiss-drive-tile ${drv.role}` }, /* @__PURE__ */ h("div", { className: "kiss-row", style: { justifyContent: "space-between", alignItems: "flex-start" } }, /* @__PURE__ */ h("div", { style: { minWidth: 0, flex: 1 } }, /* @__PURE__ */ h("div", { className: "kiss-row", style: { gap: "0.35rem" } }, /* @__PURE__ */ h("strong", { style: { fontSize: "0.86rem" } }, rm.icon, " ", drv.label), /* @__PURE__ */ h("span", { className: `kiss-badge ${rm.badge}` }, rm.label)), /* @__PURE__ */ h("div", { className: "kiss-path kiss-path-muted", style: { fontSize: "0.74rem", marginTop: "0.15rem" } }, drv.host_path)), /* @__PURE__ */ h(CopyPathButton, { path: drv.host_path, label: "📋" })), /* @__PURE__ */ h("div", { className: "kiss-row", style: { justifyContent: "space-between" } }, /* @__PURE__ */ h(
        "select",
        {
          className: "kiss-select",
          style: { fontSize: "0.74rem", padding: "0.2rem 0.45rem" },
          value: drv.role,
          disabled: busyRolePath === drv.host_path,
          onChange: (e) => handleRoleSelect(drv.host_path, e.target.value),
          "aria-label": `Rolle für ${drv.host_path}`
        },
        /* @__PURE__ */ h("option", { value: "dumpzone" }, "📥 Eingangs-Dumpzone"),
        /* @__PURE__ */ h("option", { value: "target_drive" }, "🗄️ Ziel-Laufwerk"),
        /* @__PURE__ */ h("option", { value: "protected" }, "🔒 Geschützt (nie ändern)")
      ), drv.role !== "protected" && /* @__PURE__ */ h(
        "button",
        {
          type: "button",
          className: "kiss-btn kiss-btn-xs",
          onClick: () => onSelectDrive(drv.host_path)
        },
        "🔍 Prüfen"
      )), (stPeers.length > 0 || gdMirrors.length > 0) && /* @__PURE__ */ h("div", { className: "kiss-row", style: { gap: "0.3rem" } }, stPeers.length > 0 && /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-green" }, "🔄 Syncthing (", stPeers.join(", "), ")"), gdMirrors.map((m, i) => /* @__PURE__ */ h("span", { key: `gd-${i}`, className: "kiss-badge kiss-badge-blue" }, "☁️ GDrive: ", m))), /* @__PURE__ */ h("div", { style: { fontSize: "0.76rem", color: "#cbd5e1" } }, l1.length > 0 ? /* @__PURE__ */ h("span", null, /* @__PURE__ */ h("strong", null, "Ebene 1 (", l1.length, "):"), " ", l1.slice(0, 6).map((f) => f.name).join(", "), l1.length > 6 ? ` … (+${l1.length - 6})` : "", l2Count > 0 ? ` · Ebene 2: ${l2Count} Unterordner` : "") : /* @__PURE__ */ h("span", { style: { color: "#94a3b8" } }, drv.loose_root_files_count || 0, " lose Datei(en) · keine Unterordner")));
    })), globalIssues.length > 0 && /* @__PURE__ */ h("div", { className: "kiss-logic-card" }, /* @__PURE__ */ h("div", { className: "kiss-card-header" }, /* @__PURE__ */ h("strong", { style: { fontSize: "0.86rem", color: "#fde047" } }, "🧭 Laufwerksübergreifender KISS-Logik-Check (", globalIssues.length, " Hinweis(e))")), globalIssues.map((iss) => /* @__PURE__ */ h("div", { key: iss.issue_key, className: "kiss-logic-item" }, /* @__PURE__ */ h("div", { className: "kiss-row", style: { justifyContent: "space-between" } }, /* @__PURE__ */ h("strong", { style: { fontSize: "0.84rem" } }, iss.title_de), /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: "kiss-btn-ghost kiss-btn-xs",
        onClick: () => onIgnoreGlobalIssue(iss.issue_key)
      },
      "✓ Gewollt / Ignorieren"
    )), /* @__PURE__ */ h("div", { style: { fontSize: "0.8rem", color: "#cbd5e1" } }, iss.explanation_de), iss.recommendation_de && /* @__PURE__ */ h("div", { style: { fontSize: "0.78rem", color: "#86efac" } }, /* @__PURE__ */ h("strong", null, "Empfehlung:"), " ", iss.recommendation_de))))));
  }

  // src/components/StructureIntentGatePanel.jsx
  function StructureIntentGatePanel({
    intentAudit,
    onAnswerQuestion,
    onToggleUnlockGate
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
    return /* @__PURE__ */ h(
      "section",
      {
        className: "kiss-card",
        style: { borderColor: isReady ? "#22c55e" : "#eab308" },
        "aria-label": "Struktur und User-Intent Gate"
      },
      /* @__PURE__ */ h("div", { className: "kiss-card-header" }, /* @__PURE__ */ h("div", null, /* @__PURE__ */ h("div", { className: "kiss-section-label" }, "🧭 Gate 1 · Bestehende Struktur & User-Intent hinterfragen (vor dem Sortieren)"), /* @__PURE__ */ h("div", { style: { fontSize: "0.84rem", color: "#e2e8f0", marginTop: "0.15rem" } }, isReady ? "✅ Struktur-Intent ist geklärt — das Sortier-Gate ist offen (Domänen & Ordnerzwecke sind aktiv)." : `🔒 Noch ${blockingCount} klärungsbedürftige Struktur-Frage(n) offen — bitte zuerst beantworten, damit nichts falsch einsortiert wird.`)), /* @__PURE__ */ h("div", { className: "kiss-row" }, isReady ? /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-green" }, "✅ Sortier-Gate offen") : /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-yellow" }, "🔒 ", blockingCount, " Blocker offen"), optionalCount > 0 && /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-slate" }, "💡 ", optionalCount, " optionale Rückfrage(n)"), !isReady && /* @__PURE__ */ h(
        "button",
        {
          type: "button",
          className: "kiss-btn kiss-btn-warning kiss-btn-xs",
          onClick: () => onToggleUnlockGate(true),
          title: "Offene Fragen vorläufig mit den abgeleiteten Standard-Annahmen überspringen"
        },
        "⚡ Mit Standard-Annahmen freischalten"
      ), intentAudit.gate_unlocked_override && blockingCount > 0 && /* @__PURE__ */ h(
        "button",
        {
          type: "button",
          className: "kiss-btn-ghost kiss-btn-xs",
          onClick: () => onToggleUnlockGate(false)
        },
        "🔒 Gate wieder streng prüfen"
      ), resolvedQuestions.length > 0 && /* @__PURE__ */ h(
        "button",
        {
          type: "button",
          className: "kiss-btn-ghost kiss-btn-xs",
          onClick: () => setShowResolved((v) => !v)
        },
        showResolved ? "▾ Geklärte ausblenden" : `▸ ${resolvedQuestions.length} geklärte Antwort(en)`
      ))),
      openQuestions.length > 0 && /* @__PURE__ */ h("div", { style: { display: "flex", flexDirection: "column", gap: "0.65rem" } }, openQuestions.map((q) => /* @__PURE__ */ h(
        "div",
        {
          key: q.question_id,
          className: "kiss-logic-item",
          style: { borderColor: q.blocking ? "#eab308" : "#475569" }
        },
        /* @__PURE__ */ h("div", { className: "kiss-row", style: { justifyContent: "space-between" } }, /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h("span", { className: `kiss-badge ${q.blocking ? "kiss-badge-yellow" : "kiss-badge-slate"}` }, q.blocking ? "🔒 Vor Sortierung klären" : "💡 Optional"), /* @__PURE__ */ h("strong", { style: { fontSize: "0.86rem" } }, q.title_de)), /* @__PURE__ */ h(CopyPathButton, { path: q.host_path })),
        /* @__PURE__ */ h("div", { style: { fontSize: "0.8rem", color: "#cbd5e1" } }, q.explanation_de),
        /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h(
          "input",
          {
            type: "text",
            className: "kiss-input",
            style: { flex: "1 1 260px", fontSize: "0.78rem", padding: "0.32rem 0.6rem" },
            placeholder: "Optional: Eigene Notiz / feinere Regel für diesen Ordner…",
            value: notesByQid[q.question_id] || "",
            onChange: (e) => setNotesByQid((prev) => ({ ...prev, [q.question_id]: e.target.value })),
            "aria-label": `Eigene Notiz zu ${q.host_path}`
          }
        )),
        /* @__PURE__ */ h("div", { className: "kiss-row" }, (q.options || []).map((opt) => /* @__PURE__ */ h(
          "button",
          {
            key: opt.option_id,
            type: "button",
            className: "kiss-btn kiss-btn-xs",
            disabled: busyQid === q.question_id,
            onClick: () => handlePickOption(q.question_id, opt.option_id)
          },
          opt.label_de
        )))
      ))),
      showResolved && resolvedQuestions.length > 0 && /* @__PURE__ */ h("div", { style: { display: "flex", flexDirection: "column", gap: "0.4rem", borderTop: "1px solid #334155", paddingTop: "0.55rem" } }, resolvedQuestions.map((rq) => /* @__PURE__ */ h("div", { key: rq.question_id, className: "kiss-row", style: { justifyContent: "space-between", fontSize: "0.78rem", color: "#94a3b8" } }, /* @__PURE__ */ h("span", null, "✅ ", /* @__PURE__ */ h("strong", null, rq.host_path), " → Antwort: ", /* @__PURE__ */ h("code", null, rq.chosen_option_id), rq.user_note_de ? ` (${rq.user_note_de})` : ""))))
    );
  }

  // src/components/BackgroundAnalyzerBar.jsx
  var GTD_FILTERS = [
    { id: "all", label: "Alle Dateien" },
    { id: "actionable", label: "⚡ Zu erledigen" },
    { id: "project_support", label: "📂 Projektmaterial" },
    { id: "reference", label: "📚 Referenz / Ablage" },
    { id: "someday", label: "⏳ Irgendwann" },
    { id: "trash_candidate", label: "🗑️ Müll-Kandidat" },
    { id: "unanalyzed", label: "⏳ Noch in Analyse" }
  ];
  function BackgroundAnalyzerBar({
    analyzerStatus,
    hostPath,
    gtdFilter,
    onChangeGtdFilter,
    onControlAnalyzer,
    busyControl
  }) {
    const st = analyzerStatus || {};
    const state = st.state || "idle";
    const folderSummary = st.folder_summary || null;
    const gtdCounts = folderSummary && folderSummary.gtd_counts || {};
    let stateBadge = /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-slate" }, "💤 Hintergrund-Analyse bereit");
    if (state === "running") {
      stateBadge = /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-green" }, "🟢 Hintergrund-Analyse aktiv");
    } else if (state === "paused") {
      stateBadge = /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-yellow" }, "⏸ Pausiert");
    }
    return /* @__PURE__ */ h("section", { className: "kiss-card", "aria-label": "Hintergrund-Dateiverständnis und GTD-Filter" }, /* @__PURE__ */ h("div", { className: "kiss-card-header" }, /* @__PURE__ */ h("div", null, /* @__PURE__ */ h("div", { className: "kiss-section-label" }, "🔬 Hintergrund-Dateiverständnis (Understand-First · SHA-256 Cache) & GTD-Vorab-Labels"), /* @__PURE__ */ h("div", { style: { fontSize: "0.8rem", color: "#cbd5e1", marginTop: "0.1rem" } }, "Jede Datei wird erst inhaltlich verstanden (PDF/CSV/ZIP-Inhalt/Medien) und vorab nach GTD + Bereich gelabelt — kein Raten aus Dateinamen.")), /* @__PURE__ */ h("div", { className: "kiss-row" }, stateBadge, /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-blue" }, "🗂️ ", st.total_cached_dossiers || 0, " Dossiers im SHA-256-Cache"), folderSummary && /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-purple" }, "📂 Aktueller Ordner: ", folderSummary.analyzed_files, " / ", folderSummary.total_files, " verstanden"))), /* @__PURE__ */ h("div", { className: "kiss-row", style: { justifyContent: "space-between" } }, /* @__PURE__ */ h("div", { className: "kiss-row" }, state !== "running" ? /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: "kiss-btn kiss-btn-xs kiss-btn-success",
        disabled: busyControl,
        onClick: () => onControlAnalyzer("start", hostPath)
      },
      "▶ Hintergrund-Scan starten"
    ) : /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: "kiss-btn kiss-btn-xs kiss-btn-warning",
        disabled: busyControl,
        onClick: () => onControlAnalyzer("pause", hostPath)
      },
      "⏸ Pausieren"
    ), hostPath && /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: "kiss-btn kiss-btn-xs kiss-btn-purple",
        disabled: busyControl,
        onClick: () => onControlAnalyzer("analyze_now", hostPath),
        title: "Analysiert sofort einen Batch noch unbekannter Dateien (inkl. Medien) im gewählten Ordner"
      },
      busyControl ? "Analysiere Inhalt…" : "⚡ Gewählten Ordner sofort analysieren (Batch)"
    )), /* @__PURE__ */ h("label", { className: "kiss-row", style: { fontSize: "0.78rem", color: "#cbd5e1", cursor: "pointer" } }, /* @__PURE__ */ h(
      "input",
      {
        type: "checkbox",
        className: "kiss-checkbox",
        checked: Boolean(st.write_xattr),
        onChange: (e) => onControlAnalyzer("status", hostPath, e.target.checked)
      }
    ), /* @__PURE__ */ h("span", null, "🏷️ Vorab-Labels zusätzlich verlustfrei in Linux-", /* @__PURE__ */ h("code", null, "xattr"), " speichern"))), st.current_file && /* @__PURE__ */ h("div", { style: { fontSize: "0.76rem", color: "#7dd3fc" } }, "🔄 Analysiere gerade: ", /* @__PURE__ */ h("span", { className: "kiss-path" }, st.current_file)), /* @__PURE__ */ h("div", { className: "kiss-row", role: "group", "aria-label": "Nach GTD-Status filtern" }, /* @__PURE__ */ h("span", { style: { fontSize: "0.74rem", fontWeight: 700, color: "#94a3b8" } }, "GTD-Vorab-Filter:"), GTD_FILTERS.map((gf) => {
      const cnt = gf.id === "all" ? folderSummary ? folderSummary.total_files : null : gtdCounts[gf.id] || 0;
      return /* @__PURE__ */ h(
        "button",
        {
          key: gf.id,
          type: "button",
          className: `kiss-pill ${(gtdFilter || "all") === gf.id ? "active" : ""}`,
          onClick: () => onChangeGtdFilter(gf.id)
        },
        gf.label,
        cnt !== null ? ` (${cnt})` : ""
      );
    })));
  }

  // src/components/LearningMemoryPanel.jsx
  function LearningMemoryPanel({
    learningOverview,
    onDeleteRule,
    onDeleteFeedback
  }) {
    const [expanded, setExpanded] = useState(false);
    if (!learningOverview) return null;
    const counts = learningOverview.counts || {};
    const rules = learningOverview.rules || [];
    const events = learningOverview.feedback_events || [];
    if (rules.length === 0 && events.length === 0) {
      return null;
    }
    return /* @__PURE__ */ h("section", { className: "kiss-card", "aria-label": "Gelerntes Wissen und Regeln" }, /* @__PURE__ */ h("div", { className: "kiss-card-header" }, /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: "kiss-btn-ghost kiss-btn-xs",
        onClick: () => setExpanded((v) => !v),
        "aria-expanded": expanded
      },
      expanded ? "▾ Zuklappen" : "▸ Einsehen / Bearbeiten"
    ), /* @__PURE__ */ h("div", null, /* @__PURE__ */ h("div", { className: "kiss-section-label" }, "🧠 Continuous Learning · Gelernte Regeln, Verbote & Korrekturen"))), /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-green" }, "📏 ", counts.positive_rules || 0, " Positiv-Regel(n)"), /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-red" }, "🚫 ", counts.negative_blocks || 0, " Nie-wieder-Verbot(e)"), /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-purple" }, "🏷️ ", counts.label_overrides || 0, " Label-Regel(n)"), /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-slate" }, "📝 ", counts.feedback_events || 0, " Beispiel(e)"))), expanded && /* @__PURE__ */ h("div", { style: { display: "flex", flexDirection: "column", gap: "0.65rem" } }, rules.length > 0 && /* @__PURE__ */ h("div", { style: { display: "flex", flexDirection: "column", gap: "0.4rem" } }, /* @__PURE__ */ h("strong", { style: { fontSize: "0.8rem", color: "#cbd5e1" } }, "Aktive deterministische Regeln:"), rules.map((r) => {
      const isNeg = r.rule_kind === "negative_block";
      const isLbl = r.rule_kind === "label_override";
      return /* @__PURE__ */ h("div", { key: r.rule_id, className: "kiss-logic-item", style: { padding: "0.55rem 0.75rem" } }, /* @__PURE__ */ h("div", { className: "kiss-row", style: { justifyContent: "space-between" } }, /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h("span", { className: `kiss-badge ${isNeg ? "kiss-badge-red" : isLbl ? "kiss-badge-purple" : "kiss-badge-green"}` }, isNeg ? "🚫 Nie wieder" : isLbl ? "🏷️ Label-Korrektur" : "📏 Positiv-Routing"), /* @__PURE__ */ h("span", { className: "kiss-path", style: { fontSize: "0.78rem" } }, [
        r.match_doc_kind && `Typ=${r.match_doc_kind}`,
        r.match_sphere && `Bereich=${r.match_sphere}`,
        r.match_entity_tag && `Entität=@${r.match_entity_tag}`,
        r.match_filename_glob && `Muster=${r.match_filename_glob}`
      ].filter(Boolean).join(" · "), r.target_host_path ? ` → ${r.target_host_path}` : ""), /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-slate" }, r.hit_count || 0, "× angewendet")), /* @__PURE__ */ h(
        "button",
        {
          type: "button",
          className: "kiss-btn-ghost kiss-btn-xs",
          onClick: () => onDeleteRule(r.rule_id)
        },
        "🗑️ Regel löschen"
      )), r.reason_de && /* @__PURE__ */ h("div", { style: { fontSize: "0.76rem", color: "#94a3b8" } }, "Grund: ", r.reason_de));
    })), events.length > 0 && /* @__PURE__ */ h("div", { style: { display: "flex", flexDirection: "column", gap: "0.35rem" } }, /* @__PURE__ */ h("strong", { style: { fontSize: "0.8rem", color: "#cbd5e1" } }, "Gelernte Few-Shot-Beispiele:"), events.slice(0, 12).map((ev) => /* @__PURE__ */ h(
      "div",
      {
        key: ev.feedback_id,
        className: "kiss-row",
        style: { justifyContent: "space-between", fontSize: "0.76rem", color: "#cbd5e1", borderBottom: "1px solid #1e293b", paddingBottom: "0.25rem" }
      },
      /* @__PURE__ */ h("span", null, /* @__PURE__ */ h("strong", null, ev.file_name), ": falsch war ", /* @__PURE__ */ h("code", null, ev.wrong_target_host_path || "—"), " → richtig:", " ", /* @__PURE__ */ h("code", null, ev.correct_target_host_path || "Im Ordner belassen"), ev.user_reason_de ? ` („${ev.user_reason_de}")` : ""),
      /* @__PURE__ */ h(
        "button",
        {
          type: "button",
          className: "kiss-btn-ghost kiss-btn-xs",
          onClick: () => onDeleteFeedback(ev.feedback_id)
        },
        "✕"
      )
    )))));
  }

  // src/components/DriveConceptCard.jsx
  function DriveConceptCard({
    concept,
    trustRecord,
    pinnedPaths,
    onConfirmConcept,
    onUnpinPath
  }) {
    const [showPins, setShowPins] = useState(false);
    if (!concept) return null;
    const isConfirmed = Boolean(trustRecord && trustRecord.concept_confirmed);
    return /* @__PURE__ */ h("section", { className: "kiss-concept-card", "aria-label": "Live-Sortierkonzept dieses Laufwerks" }, /* @__PURE__ */ h("div", { className: "kiss-card-header" }, /* @__PURE__ */ h("div", null, /* @__PURE__ */ h("div", { className: "kiss-section-label" }, "📖 Live-Sortierkonzept für dieses Laufwerk (zur Evaluierung)"), /* @__PURE__ */ h("h3", { style: { fontSize: "1rem", marginTop: "0.2rem" } }, concept.headline_de)), /* @__PURE__ */ h("div", { className: "kiss-row" }, pinnedPaths && pinnedPaths.length > 0 && /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: "kiss-btn kiss-btn-xs",
        onClick: () => setShowPins(!showPins)
      },
      "📌 ",
      pinnedPaths.length,
      " gepinnt ",
      showPins ? "▴" : "▾"
    ), /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: `kiss-btn kiss-btn-xs ${isConfirmed ? "kiss-btn-success" : "kiss-btn-primary"}`,
        onClick: () => onConfirmConcept(!isConfirmed)
      },
      isConfirmed ? "✓ Konzept bestätigt" : "✓ Konzept passt — bestätigen"
    ))), /* @__PURE__ */ h("p", { style: { margin: 0, fontSize: "0.86rem", color: "#e2e8f0" } }, concept.detected_structure_de), /* @__PURE__ */ h("ul", { className: "kiss-concept-list" }, (concept.active_sorting_rules_de || []).map((ruleText, idx) => /* @__PURE__ */ h("li", { key: idx }, ruleText))), /* @__PURE__ */ h("div", { style: { fontSize: "0.8rem", color: "#cbd5e1", paddingTop: "0.2rem", borderTop: "1px solid rgba(148,163,184,0.2)" } }, concept.sync_and_health_summary_de), showPins && pinnedPaths && pinnedPaths.length > 0 && /* @__PURE__ */ h("div", { style: { display: "flex", flexDirection: "column", gap: "0.35rem", paddingTop: "0.4rem" } }, /* @__PURE__ */ h("div", { className: "kiss-section-label" }, "Dauerhaft im Top-Ordner gepinnt (werden nie verschoben)"), pinnedPaths.map((p) => /* @__PURE__ */ h("div", { key: p, className: "kiss-row", style: { justifyContent: "space-between", background: "rgba(2,6,23,0.7)", padding: "0.4rem 0.65rem", borderRadius: "0.35rem" } }, /* @__PURE__ */ h("span", { className: "kiss-path" }, p), /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h(CopyPathButton, { path: p }), /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: "kiss-btn-ghost kiss-btn-xs",
        onClick: () => onUnpinPath(p)
      },
      "Entpinnen"
    ))))));
  }

  // src/components/LogicCheckBanner.jsx
  var ISSUE_ICONS = {
    REDUNDANT_SIBLINGS: "🔁",
    SINGLE_CHILD_CHAIN: "🪆",
    EXCESSIVE_DEPTH: "🏔️",
    MIXED_SORT_AXES: "🔀",
    EMPTY_OR_MICRO_FOLDERS: "👻"
  };
  function LogicCheckBanner({
    issues,
    appliedFixKeys,
    onToggleApplyFix,
    onIgnoreIssue
  }) {
    const [expanded, setExpanded] = useState(true);
    const list = issues || [];
    if (list.length === 0) {
      return /* @__PURE__ */ h("div", { className: "kiss-logic-ok", role: "status" }, /* @__PURE__ */ h("span", null, "🧭 ", /* @__PURE__ */ h("strong", null, "Vorab-Logik-Check (KISS):"), " Ordnerstruktur ist sauber, logisch und flach (keine Redundanzen oder Über-Verschachtelungen)."));
    }
    return /* @__PURE__ */ h("section", { className: "kiss-logic-card", "aria-label": "Vorab-Logik-Check der Ordnerstruktur" }, /* @__PURE__ */ h("div", { className: "kiss-card-header" }, /* @__PURE__ */ h("div", null, /* @__PURE__ */ h("div", { className: "kiss-section-label", style: { color: "#fde047" } }, "🧭 Vorab-Logik-Check der Ordnerstruktur (KISS)"), /* @__PURE__ */ h("div", { style: { fontSize: "0.9rem", fontWeight: 700, marginTop: "0.15rem" } }, list.length, " strukturelle(r) Hinweis(e) vor dem Sortieren erkannt")), /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: "kiss-btn kiss-btn-xs",
        onClick: () => setExpanded(!expanded)
      },
      expanded ? "Hinweise einklappen ▴" : "Hinweise anzeigen ▾"
    )), expanded && list.map((issue) => {
      const icon = ISSUE_ICONS[issue.issue_type] || "⚠️";
      const isApplied = appliedFixKeys.includes(issue.issue_key);
      const canAutoFix = issue.suggested_fix && ["merge_folders", "flatten_chain", "remove_empty"].includes(issue.suggested_fix.fix_type);
      return /* @__PURE__ */ h("div", { key: issue.issue_key, className: "kiss-logic-item" }, /* @__PURE__ */ h("div", { className: "kiss-card-header" }, /* @__PURE__ */ h("strong", { style: { fontSize: "0.88rem" } }, icon, " ", issue.title_de), /* @__PURE__ */ h("span", { className: `kiss-badge ${issue.severity === "warning" ? "kiss-badge-yellow" : "kiss-badge-blue"}` }, issue.issue_type)), /* @__PURE__ */ h("div", { style: { fontSize: "0.82rem", color: "#e2e8f0" } }, issue.explanation_de), /* @__PURE__ */ h("div", { style: { display: "flex", flexDirection: "column", gap: "0.25rem" } }, (issue.affected_host_paths || []).map((p) => /* @__PURE__ */ h("div", { key: p, className: "kiss-row", style: { justifyContent: "space-between", background: "#020617", padding: "0.3rem 0.55rem", borderRadius: "0.3rem" } }, /* @__PURE__ */ h("span", { className: "kiss-path" }, p), /* @__PURE__ */ h(CopyPathButton, { path: p })))), /* @__PURE__ */ h("div", { style: { fontSize: "0.8rem", color: "#fde68a" } }, /* @__PURE__ */ h("strong", null, "KISS-Empfehlung:"), " ", issue.kiss_advice_de), /* @__PURE__ */ h("div", { className: "kiss-row", style: { marginTop: "0.2rem" } }, canAutoFix && /* @__PURE__ */ h(
        "button",
        {
          type: "button",
          className: `kiss-btn kiss-btn-xs ${isApplied ? "kiss-btn-success" : "kiss-btn-warning"}`,
          onClick: () => onToggleApplyFix(issue.issue_key)
        },
        isApplied ? "✓ Bereinigung im Plan enthalten (klicken zum Entfernen)" : `✨ ${issue.suggested_fix.label_de}`
      ), /* @__PURE__ */ h(
        "button",
        {
          type: "button",
          className: "kiss-btn-ghost kiss-btn-xs",
          onClick: () => onIgnoreIssue(issue.issue_key)
        },
        "✓ Struktur so gewollt — dauerhaft ignorieren"
      )));
    }));
  }

  // src/components/ExpandablePlanTree.jsx
  function renderHighlightedTarget(sourceHost, targetHost) {
    if (!targetHost || !sourceHost) return /* @__PURE__ */ h("span", { className: "kiss-path" }, targetHost || "");
    const srcParts = sourceHost.split("/");
    const dstParts = targetHost.split("/");
    let common = 0;
    while (common < srcParts.length - 1 && common < dstParts.length - 1 && srcParts[common] === dstParts[common]) {
      common++;
    }
    const prefix = dstParts.slice(0, common).join("/") + (common > 0 ? "/" : "");
    const middle = dstParts.slice(common, dstParts.length - 1).join("/");
    const filename = dstParts[dstParts.length - 1];
    return /* @__PURE__ */ h("span", { className: "kiss-path" }, /* @__PURE__ */ h("span", { className: "kiss-path-muted" }, prefix), middle && /* @__PURE__ */ h("span", { className: "kiss-path-added" }, middle, "/"), /* @__PURE__ */ h("span", null, filename));
  }
  function tierBadge(tier, confidence) {
    const pct = Math.round((confidence || 0) * 100);
    if (tier === "high") return /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-green" }, "✅ ", pct, "% Sicher");
    if (tier === "review") return /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-yellow" }, "🔍 ", pct, "% Prüfen");
    return /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-slate" }, "❓ Unklar");
  }
  function renderActionBadge(badge, idx) {
    let cls = "kiss-badge kiss-badge-slate";
    if (badge.includes("KI-geprüft") || badge.includes("KI-Dossier") || badge.startsWith("@")) cls = "kiss-badge kiss-badge-purple";
    else if (badge.includes("Gelernte Regel")) cls = "kiss-badge kiss-badge-green";
    else if (badge.includes("Zu erledigen")) cls = "kiss-badge kiss-badge-yellow";
    else if (badge.includes("Müll-Kandidat") || badge.includes("Kollision")) cls = "kiss-badge kiss-badge-red";
    else if (badge.includes("Cross-Drive") || badge.includes("Business")) cls = "kiss-badge kiss-badge-blue";
    else if (badge.includes("Ganzer Ordner") || badge.includes("KISS-Struktur")) cls = "kiss-badge kiss-badge-yellow";
    return /* @__PURE__ */ h("span", { key: idx, className: cls }, badge);
  }
  function InlineFeedbackEditor({ act, availableTargets, onSubmitFeedback, onCancel }) {
    const dos = act.dossier || {};
    const currentParent = act.action_type !== "LEAVE_UNCLEAR" && act.target_host_path ? act.target_host_path.slice(0, Math.max(0, act.target_host_path.lastIndexOf("/"))) : "";
    const [correctTarget, setCorrectTarget] = useState("");
    const [reasonDe, setReasonDe] = useState("");
    const [gtdState, setGtdState] = useState(dos.gtd_state || "");
    const [sphere, setSphere] = useState(dos.sphere || "");
    const [docKind, setDocKind] = useState(dos.doc_kind || "");
    const [learnPos, setLearnPos] = useState(true);
    const [learnNeg, setLearnNeg] = useState(Boolean(currentParent));
    const [saving, setSaving] = useState(false);
    const handleSave = async () => {
      setSaving(true);
      try {
        await onSubmitFeedback({
          action_id: act.action_id,
          source_host_path: act.source_host_path,
          wrong_target_host_path: currentParent,
          correct_target_host_path: correctTarget || "LEAVE_IN_PLACE",
          user_reason_de: reasonDe,
          learn_positive_rule: learnPos && Boolean(correctTarget) && correctTarget !== "LEAVE_IN_PLACE",
          learn_negative_block: learnNeg && Boolean(currentParent),
          corrected_gtd_state: gtdState !== (dos.gtd_state || "") ? gtdState : "",
          corrected_sphere: sphere !== (dos.sphere || "") ? sphere : "",
          corrected_doc_kind: docKind !== (dos.doc_kind || "") ? docKind : ""
        });
        onCancel();
      } finally {
        setSaving(false);
      }
    };
    return /* @__PURE__ */ h(
      "div",
      {
        className: "kiss-logic-item",
        style: { marginTop: "0.45rem", borderColor: "#f59e0b", background: "rgba(15, 23, 42, 0.96)" }
      },
      /* @__PURE__ */ h("div", { className: "kiss-row", style: { justifyContent: "space-between" } }, /* @__PURE__ */ h("strong", { style: { fontSize: "0.82rem", color: "#fde047" } }, "🧠 Vorschlag korrigieren & dem System dauerhaft beibringen („", act.file_name, "“)"), /* @__PURE__ */ h("button", { type: "button", className: "kiss-btn-ghost kiss-btn-xs", onClick: onCancel }, "✕ Abbrechen")),
      /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h(
        "select",
        {
          className: "kiss-select",
          style: { flex: "1 1 320px", fontSize: "0.78rem" },
          value: correctTarget,
          onChange: (e) => setCorrectTarget(e.target.value),
          "aria-label": `Richtigen Zielordner für ${act.file_name} wählen`
        },
        /* @__PURE__ */ h("option", { value: "" }, "— Richtigen Zielordner wählen (oder unten im Ordner belassen) —"),
        /* @__PURE__ */ h("option", { value: "LEAVE_IN_PLACE" }, "✋ Im aktuellen Ordner belassen (nicht verschieben)"),
        (availableTargets || []).map((dir) => /* @__PURE__ */ h("option", { key: dir, value: dir }, dir))
      )),
      /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h(
        "select",
        {
          className: "kiss-select",
          style: { fontSize: "0.75rem" },
          value: gtdState,
          onChange: (e) => setGtdState(e.target.value),
          "aria-label": "GTD-Status korrigieren"
        },
        /* @__PURE__ */ h("option", { value: "" }, "GTD-Status beibehalten"),
        /* @__PURE__ */ h("option", { value: "actionable" }, "⚡ Zu erledigen"),
        /* @__PURE__ */ h("option", { value: "project_support" }, "📂 Projektmaterial"),
        /* @__PURE__ */ h("option", { value: "reference" }, "📚 Referenz / Ablage"),
        /* @__PURE__ */ h("option", { value: "someday" }, "⏳ Irgendwann"),
        /* @__PURE__ */ h("option", { value: "trash_candidate" }, "🗑️ Müll-Kandidat")
      ), /* @__PURE__ */ h(
        "select",
        {
          className: "kiss-select",
          style: { fontSize: "0.75rem" },
          value: sphere,
          onChange: (e) => setSphere(e.target.value),
          "aria-label": "Lebensbereich korrigieren"
        },
        /* @__PURE__ */ h("option", { value: "" }, "Bereich beibehalten"),
        /* @__PURE__ */ h("option", { value: "business" }, "💼 Business"),
        /* @__PURE__ */ h("option", { value: "private" }, "🏠 Privat"),
        /* @__PURE__ */ h("option", { value: "it_system" }, "🛠️ IT / System"),
        /* @__PURE__ */ h("option", { value: "media" }, "🎬 Medien"),
        /* @__PURE__ */ h("option", { value: "shared" }, "🤝 Austausch")
      ), /* @__PURE__ */ h(
        "select",
        {
          className: "kiss-select",
          style: { fontSize: "0.75rem" },
          value: docKind,
          onChange: (e) => setDocKind(e.target.value),
          "aria-label": "Dokumenttyp korrigieren"
        },
        /* @__PURE__ */ h("option", { value: "" }, "Dokumenttyp beibehalten"),
        /* @__PURE__ */ h("option", { value: "invoice_receipt" }, "🧾 Rechnung/Beleg"),
        /* @__PURE__ */ h("option", { value: "data_export_csv" }, "📊 Daten/Tabelle/CSV"),
        /* @__PURE__ */ h("option", { value: "contract_legal" }, "📑 Vertrag/Recht"),
        /* @__PURE__ */ h("option", { value: "tax_authority" }, "🏛️ Steuer/Behörde"),
        /* @__PURE__ */ h("option", { value: "document_notes" }, "📄 Dokument/Notiz"),
        /* @__PURE__ */ h("option", { value: "photo_graphic" }, "🖼️ Foto/Grafik"),
        /* @__PURE__ */ h("option", { value: "video_media" }, "🎥 Video"),
        /* @__PURE__ */ h("option", { value: "audio_voice" }, "🎙️ Audio/Sprachnotiz"),
        /* @__PURE__ */ h("option", { value: "archive_bundle" }, "📦 Archiv"),
        /* @__PURE__ */ h("option", { value: "code_config" }, "💻 Code/Config")
      )),
      /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h(
        "input",
        {
          type: "text",
          className: "kiss-input",
          style: { flex: "1 1 300px", fontSize: "0.78rem" },
          placeholder: "Warum war der Vorschlag falsch? (z. B. 'Geschäftliche API-Abrechnung, gehört nie in Bilder')",
          value: reasonDe,
          onChange: (e) => setReasonDe(e.target.value),
          "aria-label": "Begründung für das Lernsystem"
        }
      )),
      /* @__PURE__ */ h("div", { className: "kiss-row", style: { justifyContent: "space-between" } }, /* @__PURE__ */ h("div", { className: "kiss-row", style: { gap: "0.85rem", fontSize: "0.76rem", color: "#cbd5e1" } }, /* @__PURE__ */ h("label", { className: "kiss-row", style: { cursor: "pointer" } }, /* @__PURE__ */ h(
        "input",
        {
          type: "checkbox",
          className: "kiss-checkbox",
          checked: learnPos,
          onChange: (e) => setLearnPos(e.target.checked)
        }
      ), /* @__PURE__ */ h("span", null, "📏 Als Positiv-Regel für ähnliche Dateien merken")), currentParent && /* @__PURE__ */ h("label", { className: "kiss-row", style: { cursor: "pointer" } }, /* @__PURE__ */ h(
        "input",
        {
          type: "checkbox",
          className: "kiss-checkbox",
          checked: learnNeg,
          onChange: (e) => setLearnNeg(e.target.checked)
        }
      ), /* @__PURE__ */ h("span", null, "🚫 Nie wieder diesen Dateityp nach „", currentParent, "“ vorschlagen"))), /* @__PURE__ */ h(
        "button",
        {
          type: "button",
          className: "kiss-btn kiss-btn-xs kiss-btn-success",
          disabled: saving,
          onClick: handleSave
        },
        saving ? "Speichere…" : "💾 Korrigieren & dazulernen"
      ))
    );
  }
  var INSPECTABLE_EXTS = /* @__PURE__ */ new Set([
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".bmp",
    ".tiff",
    ".tif",
    ".gif",
    ".mp4",
    ".mov",
    ".mkv",
    ".webm",
    ".avi",
    ".m4v",
    ".mp3",
    ".m4a",
    ".wav",
    ".ogg",
    ".flac",
    ".aac",
    ".opus",
    ".pdf",
    ".docx",
    ".txt",
    ".md",
    ".csv"
  ]);
  function isInspectableMediaFile(act) {
    if (!act || !act.file_name || act.file_name.endsWith("/")) return false;
    const dot = act.file_name.lastIndexOf(".");
    if (dot < 0) return false;
    return INSPECTABLE_EXTS.has(act.file_name.slice(dot).toLowerCase());
  }
  function ExpandablePlanTree({
    manifest,
    selectedIds,
    onToggleFile,
    onToggleGroup,
    onSelectPreset,
    onPinFile,
    customTargets,
    onSetCustomTarget,
    onInspectMedia,
    inspectingMedia,
    activeModels,
    onSubmitFeedback
  }) {
    const [tierFilter, setTierFilter] = useState("all");
    const [searchQuery, setSearchQuery] = useState("");
    const [editingFeedbackId, setEditingFeedbackId] = useState(null);
    const [expandedGroups, setExpandedGroups] = useState(() => {
      const initial = {};
      (manifest.groups || []).forEach((g) => {
        initial[g.group_id] = true;
      });
      initial["__unclear__"] = true;
      return initial;
    });
    const q = searchQuery.trim().toLowerCase();
    const counts = manifest.counts || {};
    const filteredGroups = useMemo(() => {
      return (manifest.groups || []).map((grp) => {
        const actions = (grp.actions || []).filter((a) => {
          if (tierFilter === "high" && a.tier !== "high") return false;
          if (tierFilter === "review" && a.tier !== "review") return false;
          if (tierFilter === "unclear") return false;
          if (q) {
            const hay = `${a.file_name} ${a.source_host_path} ${a.target_host_path} ${a.reason_de}`.toLowerCase();
            if (!hay.includes(q)) return false;
          }
          return true;
        });
        return { ...grp, actions };
      }).filter((g) => g.actions.length > 0);
    }, [manifest.groups, tierFilter, q]);
    const filteredUnclear = useMemo(() => {
      if (tierFilter === "high" || tierFilter === "review") return [];
      return (manifest.unclear_actions || []).filter((a) => {
        if (!q) return true;
        const hay = `${a.file_name} ${a.source_host_path} ${a.reason_de}`.toLowerCase();
        return hay.includes(q);
      });
    }, [manifest.unclear_actions, tierFilter, q]);
    const setAllExpanded = (open) => {
      const next = { __unclear__: open };
      (manifest.groups || []).forEach((g) => {
        next[g.group_id] = open;
      });
      setExpandedGroups(next);
    };
    const toggleExpand = (gid) => {
      setExpandedGroups((prev) => ({ ...prev, [gid]: !prev[gid] }));
    };
    const totalPlanned = counts.total_planned_actions || 0;
    const totalUnclear = counts.unclear_count || 0;
    return /* @__PURE__ */ h("section", { className: "kiss-card", "aria-label": "Aufklappbarer Sortierplan" }, /* @__PURE__ */ h("div", { className: "kiss-card-header" }, /* @__PURE__ */ h("div", null, /* @__PURE__ */ h("div", { className: "kiss-section-label" }, "📋 Sortierplan (bis auf jede Einzeldatei aufklappbar · nur Host-Pfade)"), /* @__PURE__ */ h("div", { style: { fontSize: "0.86rem", color: "#cbd5e1", marginTop: "0.15rem" } }, "Jede Datei kann vor dem Verschieben einzeln per Häkchen ein- oder ausgeschlossen werden.")), /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h("button", { type: "button", className: "kiss-btn kiss-btn-xs", onClick: () => setAllExpanded(true) }, "▾ Alle aufklappen"), /* @__PURE__ */ h("button", { type: "button", className: "kiss-btn kiss-btn-xs", onClick: () => setAllExpanded(false) }, "▸ Alle zuklappen"), /* @__PURE__ */ h("button", { type: "button", className: "kiss-btn kiss-btn-xs", onClick: () => onSelectPreset("high") }, "☑ Nur sichere (≥90%)"), /* @__PURE__ */ h("button", { type: "button", className: "kiss-btn kiss-btn-xs", onClick: () => onSelectPreset("all") }, "☑ Alle Vorschläge"), /* @__PURE__ */ h("button", { type: "button", className: "kiss-btn kiss-btn-xs", onClick: () => onSelectPreset("none") }, "☐ Auswahl aufheben"))), /* @__PURE__ */ h("div", { className: "kiss-row", style: { justifyContent: "space-between" } }, /* @__PURE__ */ h("div", { className: "kiss-row" }, [
      { id: "all", label: `Alle (${totalPlanned + totalUnclear})` },
      { id: "high", label: `✅ Sicher ≥90% (${counts.high_confidence_count || 0})` },
      { id: "review", label: `🔍 Prüfen (${counts.review_confidence_count || 0})` },
      { id: "unclear", label: `❓ Unklar (${totalUnclear})` }
    ].map((f) => /* @__PURE__ */ h(
      "button",
      {
        key: f.id,
        type: "button",
        className: `kiss-pill ${tierFilter === f.id ? "active" : ""}`,
        onClick: () => setTierFilter(f.id)
      },
      f.label
    ))), /* @__PURE__ */ h(
      "input",
      {
        type: "search",
        className: "kiss-input",
        style: { minWidth: "250px" },
        placeholder: "Dateiname oder Host-Pfad filtern…",
        value: searchQuery,
        onChange: (e) => setSearchQuery(e.target.value),
        "aria-label": "Sortierplan filtern"
      }
    )), filteredGroups.length === 0 && filteredUnclear.length === 0 && /* @__PURE__ */ h("div", { style: { padding: "1.25rem", textAlign: "center", color: "#94a3b8", fontSize: "0.88rem" } }, "Keine offenen Dateien für diesen Filter gefunden — der Ordner ist bereits sauber sortiert."), filteredGroups.map((grp) => {
      const isOpen = expandedGroups[grp.group_id] !== false;
      const checkedInGroup = grp.actions.filter((a) => selectedIds.has(a.action_id)).length;
      const allChecked = checkedInGroup === grp.actions.length && grp.actions.length > 0;
      const groupBytes = grp.actions.reduce((acc, a) => acc + (a.size_bytes || 0), 0);
      return /* @__PURE__ */ h("div", { key: grp.group_id, className: "kiss-group" }, /* @__PURE__ */ h("div", { className: "kiss-group-header", onClick: () => toggleExpand(grp.group_id) }, /* @__PURE__ */ h("div", { className: "kiss-group-left" }, /* @__PURE__ */ h(
        "input",
        {
          type: "checkbox",
          className: "kiss-checkbox",
          checked: allChecked,
          onClick: (e) => e.stopPropagation(),
          onChange: (e) => onToggleGroup(grp.actions.map((a) => a.action_id), e.target.checked),
          "aria-label": `Alle Dateien für Zielordner ${grp.target_host_dir} auswählen`
        }
      ), /* @__PURE__ */ h("span", { style: { fontWeight: 700, color: "#94a3b8", userSelect: "none" } }, isOpen ? "▾" : "▸"), /* @__PURE__ */ h("div", { style: { minWidth: 0, flex: 1 } }, /* @__PURE__ */ h("div", { style: { fontSize: "0.72rem", color: "#94a3b8", fontWeight: 700 } }, "📁 ZIELORDNER (HOST-PFAD)"), /* @__PURE__ */ h("div", { className: "kiss-path", style: { fontWeight: 600 } }, grp.target_host_dir))), /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-blue" }, checkedInGroup, " / ", grp.actions.length, " gewählt · ", formatBytes(groupBytes)), /* @__PURE__ */ h(CopyPathButton, { path: grp.target_host_dir }))), isOpen && /* @__PURE__ */ h("div", { className: "kiss-file-list" }, grp.actions.map((act) => {
        const isChecked = selectedIds.has(act.action_id);
        return /* @__PURE__ */ h("div", { key: act.action_id, className: `kiss-file-row ${isChecked ? "" : "excluded"}` }, /* @__PURE__ */ h("div", { className: "kiss-file-top" }, /* @__PURE__ */ h("div", { className: "kiss-row", style: { flex: "1 1 360px" } }, /* @__PURE__ */ h(
          "input",
          {
            type: "checkbox",
            className: "kiss-checkbox",
            checked: isChecked,
            onChange: (e) => onToggleFile(act.action_id, e.target.checked),
            "aria-label": `${act.file_name} in Sortierung aufnehmen`
          }
        ), /* @__PURE__ */ h("strong", { style: { fontSize: "0.88rem" } }, act.file_name), /* @__PURE__ */ h("span", { style: { fontSize: "0.76rem", color: "#94a3b8" } }, "(", formatBytes(act.size_bytes), ")"), tierBadge(act.tier, act.confidence), (act.badges || []).map((b, idx) => renderActionBadge(b, idx))), /* @__PURE__ */ h("div", { className: "kiss-row" }, onSubmitFeedback && !act.is_structure_fix && /* @__PURE__ */ h(
          "button",
          {
            type: "button",
            className: "kiss-btn kiss-btn-warning kiss-btn-xs",
            onClick: () => setEditingFeedbackId((prev) => prev === act.action_id ? null : act.action_id),
            title: "Vorschlag oder Label als falsch melden und dauerhafte Regel lernen"
          },
          "👎 Falsch / Korrigieren"
        ), !act.is_structure_fix && /* @__PURE__ */ h(
          "button",
          {
            type: "button",
            className: "kiss-btn-ghost kiss-btn-xs",
            onClick: () => onPinFile(act.source_host_path),
            title: "Datei dauerhaft im Top-Ordner belassen und nie mehr vorschlagen"
          },
          "📌 Im Top-Ordner pinnen"
        ), /* @__PURE__ */ h(CopyPathButton, { path: act.source_host_path, label: "📋 Quelle" }), /* @__PURE__ */ h(CopyPathButton, { path: act.target_host_path, label: "📋 Ziel" }))), /* @__PURE__ */ h("div", { className: "kiss-diff-box" }, /* @__PURE__ */ h("div", { className: "kiss-diff-line" }, /* @__PURE__ */ h("span", { className: "kiss-diff-label" }, "Von:"), /* @__PURE__ */ h("span", { className: "kiss-path kiss-path-muted" }, act.source_host_path)), /* @__PURE__ */ h("div", { className: "kiss-diff-line" }, /* @__PURE__ */ h("span", { className: "kiss-diff-label" }, "Nach:"), renderHighlightedTarget(act.source_host_path, act.target_host_path)), act.dossier && act.dossier.summary_de && /* @__PURE__ */ h("div", { style: { fontSize: "0.78rem", color: "#93c5fd", marginTop: "0.15rem" } }, /* @__PURE__ */ h("strong", null, "🔬 Datei-Inhalt:"), " ", act.dossier.summary_de, act.dossier.archive_members_preview && act.dossier.archive_members_preview.length > 0 ? ` (Archiv-Inhalt: ${act.dossier.archive_members_preview.slice(0, 4).join(", ")})` : ""), /* @__PURE__ */ h("div", { style: { fontSize: "0.78rem", color: "#cbd5e1", marginTop: "0.15rem" } }, /* @__PURE__ */ h("strong", null, "Grund:"), " ", act.reason_de)), editingFeedbackId === act.action_id && onSubmitFeedback && /* @__PURE__ */ h(
          InlineFeedbackEditor,
          {
            act,
            availableTargets: manifest.available_target_dirs,
            onSubmitFeedback,
            onCancel: () => setEditingFeedbackId(null)
          }
        ));
      })));
    }), filteredUnclear.length > 0 && /* @__PURE__ */ h("div", { className: "kiss-group", style: { borderColor: "#64748b" } }, /* @__PURE__ */ h("div", { className: "kiss-group-header", onClick: () => toggleExpand("__unclear__") }, /* @__PURE__ */ h("div", { className: "kiss-group-left" }, /* @__PURE__ */ h("span", { style: { fontWeight: 700, color: "#94a3b8" } }, expandedGroups.__unclear__ !== false ? "▾" : "▸"), /* @__PURE__ */ h("div", null, /* @__PURE__ */ h("strong", { style: { fontSize: "0.88rem" } }, "❓ Unklare Dateien — bleiben standardmäßig unberührt (", filteredUnclear.length, ")"), /* @__PURE__ */ h("div", { style: { fontSize: "0.78rem", color: "#94a3b8" } }, "Kein blindes Raten aus Dateinamen. Du kannst Medieninhalte optional per Hermes-Profil-KI prüfen oder manuell zuweisen."))), onInspectMedia && filteredUnclear.some(isInspectableMediaFile) && /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: "kiss-btn kiss-btn-purple kiss-btn-xs",
        disabled: inspectingMedia,
        onClick: (e) => {
          e.stopPropagation();
          const mediaIds = filteredUnclear.filter(isInspectableMediaFile).slice(0, 10).map((a) => a.action_id);
          onInspectMedia(mediaIds);
        },
        title: activeModels && activeModels.vision && activeModels.vision.configured ? `Prüft Bilder/Videos/Audio über Hermes-Modell (${activeModels.vision.model})` : "Prüft Medieninhalte über das konfigurierte Hermes-Profil"
      },
      inspectingMedia ? "🤖 Analysiere Inhalte…" : `🤖 Unklare Medien per Hermes-KI prüfen (${Math.min(
        10,
        filteredUnclear.filter(isInspectableMediaFile).length
      )})`
    )), expandedGroups.__unclear__ !== false && /* @__PURE__ */ h("div", { className: "kiss-file-list" }, filteredUnclear.map((act) => {
      const chosenTarget = customTargets[act.action_id] || "";
      const isChecked = selectedIds.has(act.action_id) && Boolean(chosenTarget);
      const canInspect = Boolean(onInspectMedia) && isInspectableMediaFile(act);
      return /* @__PURE__ */ h("div", { key: act.action_id, className: `kiss-file-row ${isChecked ? "" : "excluded"}` }, /* @__PURE__ */ h("div", { className: "kiss-file-top" }, /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h(
        "input",
        {
          type: "checkbox",
          className: "kiss-checkbox",
          checked: isChecked,
          disabled: !chosenTarget,
          onChange: (e) => onToggleFile(act.action_id, e.target.checked),
          "aria-label": `Unklare Datei ${act.file_name} manuell verschieben`
        }
      ), /* @__PURE__ */ h("strong", { style: { fontSize: "0.86rem" } }, act.file_name), /* @__PURE__ */ h("span", { style: { fontSize: "0.76rem", color: "#94a3b8" } }, "(", formatBytes(act.size_bytes), ")"), /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-slate" }, "❓ Bleibt unberührt"), (act.badges || []).map((b, idx) => renderActionBadge(b, idx))), /* @__PURE__ */ h("div", { className: "kiss-row" }, canInspect && /* @__PURE__ */ h(
        "button",
        {
          type: "button",
          className: "kiss-btn kiss-btn-purple kiss-btn-xs",
          disabled: inspectingMedia,
          onClick: () => onInspectMedia([act.action_id]),
          title: "Inhalt dieser Datei (Bild/Video/Audio/PDF) via Hermes-KI erkennen"
        },
        inspectingMedia ? "…" : "🤖 KI prüfen"
      ), /* @__PURE__ */ h(
        "select",
        {
          className: "kiss-select",
          style: { maxWidth: "360px", fontSize: "0.78rem" },
          value: chosenTarget,
          onChange: (e) => {
            const val = e.target.value;
            onSetCustomTarget(act.action_id, val);
            if (val) onToggleFile(act.action_id, true);
            else onToggleFile(act.action_id, false);
          },
          "aria-label": `Zielordner für ${act.file_name} manuell wählen`
        },
        /* @__PURE__ */ h("option", { value: "" }, "— Zielordner manuell zuweisen (optional) —"),
        (manifest.available_target_dirs || []).map((dir) => /* @__PURE__ */ h("option", { key: dir, value: dir }, dir))
      ), onSubmitFeedback && /* @__PURE__ */ h(
        "button",
        {
          type: "button",
          className: "kiss-btn kiss-btn-warning kiss-btn-xs",
          onClick: () => setEditingFeedbackId((prev) => prev === act.action_id ? null : act.action_id),
          title: "Richtige Zuordnung & Regel dauerhaft beibringen"
        },
        "✏️ Regel beibringen"
      ), /* @__PURE__ */ h(
        "button",
        {
          type: "button",
          className: "kiss-btn-ghost kiss-btn-xs",
          onClick: () => onPinFile(act.source_host_path)
        },
        "📌 Pinnen"
      ))), /* @__PURE__ */ h("div", { className: "kiss-diff-box", style: { borderLeftColor: "#64748b" } }, /* @__PURE__ */ h("div", { className: "kiss-diff-line" }, /* @__PURE__ */ h("span", { className: "kiss-diff-label" }, "Pfad:"), /* @__PURE__ */ h("span", { className: "kiss-path" }, act.source_host_path)), chosenTarget && /* @__PURE__ */ h("div", { className: "kiss-diff-line" }, /* @__PURE__ */ h("span", { className: "kiss-diff-label" }, "Neu:"), /* @__PURE__ */ h("span", { className: "kiss-path kiss-path-added" }, chosenTarget.replace(/\/$/, ""), "/", act.file_name)), act.dossier && act.dossier.summary_de && /* @__PURE__ */ h("div", { style: { fontSize: "0.78rem", color: "#93c5fd" } }, /* @__PURE__ */ h("strong", null, "🔬 Datei-Inhalt:"), " ", act.dossier.summary_de), /* @__PURE__ */ h("div", { style: { fontSize: "0.78rem", color: "#94a3b8" } }, act.reason_de)), editingFeedbackId === act.action_id && onSubmitFeedback && /* @__PURE__ */ h(
        InlineFeedbackEditor,
        {
          act,
          availableTargets: manifest.available_target_dirs,
          onSubmitFeedback,
          onCancel: () => setEditingFeedbackId(null)
        }
      ));
    }))));
  }

  // src/components/RunEvaluationBar.jsx
  function verdictBadge(verdict) {
    if (verdict === "stable") return /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-green" }, "🟢 Stabil");
    if (verdict === "drift_review_required") return /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-yellow" }, "🟡 Drift — Review nötig");
    if (verdict === "paused_after_error_or_rollback") return /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-red" }, "🔴 Pausiert (Manuell prüfen)");
    return /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-slate" }, "👁️ Erstlauf ausstehend");
  }
  function RunEvaluationBar({
    trustRecord,
    lastEvaluation,
    batches,
    onRollback,
    busyRollbackId
  }) {
    const [showHistory, setShowHistory] = useState(false);
    const verdict = lastEvaluation && lastEvaluation.verdict || trustRecord && trustRecord.last_verdict || "awaiting_first_acceptance";
    const reason = lastEvaluation && lastEvaluation.reason_de || trustRecord && trustRecord.last_reason_de || "";
    const latestBatch = batches && batches.length > 0 ? batches[0] : null;
    return /* @__PURE__ */ h("section", { className: "kiss-card", "aria-label": "Post-Run-Evaluation und Rollback-Journal" }, /* @__PURE__ */ h("div", { className: "kiss-card-header" }, /* @__PURE__ */ h("div", null, /* @__PURE__ */ h("div", { className: "kiss-section-label" }, "🛡️ Post-Run-Evaluation & 1-Klick-Rollback (SHA-256 verifiziert)"), /* @__PURE__ */ h("div", { className: "kiss-row", style: { marginTop: "0.3rem" } }, verdictBadge(verdict), /* @__PURE__ */ h("span", { style: { fontSize: "0.84rem", color: "#e2e8f0" } }, reason))), /* @__PURE__ */ h("div", { className: "kiss-row" }, latestBatch && latestBatch.can_rollback && /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: "kiss-btn kiss-btn-danger kiss-btn-xs",
        disabled: busyRollbackId === latestBatch.batch_id,
        onClick: () => onRollback(latestBatch.batch_id)
      },
      busyRollbackId === latestBatch.batch_id ? "Rollback läuft…" : `↩ Letzten Lauf rückgängig (${latestBatch.executed_count} Dateien)`
    ), /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: "kiss-btn kiss-btn-xs",
        onClick: () => setShowHistory(!showHistory)
      },
      "📜 Journal (",
      (batches || []).length,
      ") ",
      showHistory ? "▴" : "▾"
    ))), showHistory && /* @__PURE__ */ h("div", { style: { display: "flex", flexDirection: "column", gap: "0.6rem" } }, (!batches || batches.length === 0) && /* @__PURE__ */ h("div", { style: { fontSize: "0.82rem", color: "#94a3b8" } }, "Noch keine ausgeführten Batches für dieses Laufwerk."), (batches || []).map((b) => /* @__PURE__ */ h("div", { key: b.batch_id, className: "kiss-logic-item" }, /* @__PURE__ */ h("div", { className: "kiss-card-header" }, /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h("strong", { style: { fontSize: "0.82rem" } }, "Batch ", b.batch_id.slice(0, 8)), /* @__PURE__ */ h("span", { style: { fontSize: "0.75rem", color: "#94a3b8" } }, b.created_at), /* @__PURE__ */ h("span", { className: `kiss-badge ${b.rollback_state === "ROLLED_BACK" ? "kiss-badge-slate" : "kiss-badge-green"}` }, b.rollback_state, " · ", b.executed_count, " Dateien")), b.can_rollback && /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: "kiss-btn kiss-btn-danger kiss-btn-xs",
        disabled: busyRollbackId === b.batch_id,
        onClick: () => onRollback(b.batch_id)
      },
      "↩ Rollback"
    )), (b.files || []).map((f, idx) => /* @__PURE__ */ h("div", { key: idx, className: "kiss-diff-box", style: { borderLeftColor: "#475569" } }, /* @__PURE__ */ h("div", { className: "kiss-diff-line" }, /* @__PURE__ */ h("span", { className: "kiss-diff-label" }, "Von:"), /* @__PURE__ */ h("span", { className: "kiss-path kiss-path-muted" }, f.source_host_path), /* @__PURE__ */ h(CopyPathButton, { path: f.source_host_path })), /* @__PURE__ */ h("div", { className: "kiss-diff-line" }, /* @__PURE__ */ h("span", { className: "kiss-diff-label" }, "Nach:"), /* @__PURE__ */ h("span", { className: "kiss-path" }, f.destination_host_path), /* @__PURE__ */ h(CopyPathButton, { path: f.destination_host_path })), /* @__PURE__ */ h("div", { style: { fontSize: "0.72rem", color: "#94a3b8" } }, "SHA-256: ", /* @__PURE__ */ h("code", null, (f.source_sha256 || "").slice(0, 16), "…"), " · Status: ", f.rollback_state)))))));
  }

  // src/views/OrganizerView.jsx
  function OrganizerView({ onNotice }) {
    const [mounts, setMounts] = useState([]);
    const [systemMap, setSystemMap] = useState(null);
    const [intentAudit, setIntentAudit] = useState(null);
    const [analyzerStatus, setAnalyzerStatus] = useState(null);
    const [learningOverview, setLearningOverview] = useState(null);
    const [busyAnalyzer, setBusyAnalyzer] = useState(false);
    const [loadingConcept, setLoadingConcept] = useState(false);
    const [hostPath, setHostPath] = useState("");
    const [granularity, setGranularity] = useState("stage_2_fine");
    const [gtdFilter, setGtdFilter] = useState("all");
    const [loading, setLoading] = useState(false);
    const [inspectingMedia, setInspectingMedia] = useState(false);
    const [executing, setExecuting] = useState(false);
    const [busyRollbackId, setBusyRollbackId] = useState(null);
    const [manifest, setManifest] = useState(null);
    const [markdownExport, setMarkdownExport] = useState("");
    const [trustRecord, setTrustRecord] = useState(null);
    const [lastEvaluation, setLastEvaluation] = useState(null);
    const [batches, setBatches] = useState([]);
    const [appliedFixKeys, setAppliedFixKeys] = useState([]);
    const [selectedIds, setSelectedIds] = useState(/* @__PURE__ */ new Set());
    const [customTargets, setCustomTargets] = useState({});
    const loadSystemConcept = useCallback(async () => {
      setLoadingConcept(true);
      try {
        const [auditRes, learnRes, anRes] = await Promise.all([
          apiCall("/organizer/intent-audit"),
          apiCall("/organizer/learning").catch(() => null),
          apiCall("/organizer/analyzer/status").catch(() => null)
        ]);
        if (auditRes && auditRes.system_map) {
          setSystemMap(auditRes.system_map);
          const drives = auditRes.system_map.drives || [];
          if (!hostPath && drives.length > 0) {
            const firstDump = drives.find((d) => d.role === "dumpzone");
            setHostPath((firstDump || drives[0]).host_path);
          }
        }
        if (auditRes && auditRes.intent_audit) setIntentAudit(auditRes.intent_audit);
        if (learnRes && learnRes.ok) setLearningOverview(learnRes);
        if (anRes && anRes.analyzer) setAnalyzerStatus(anRes.analyzer);
      } catch (err) {
        onNotice(`Systemkonzept konnte nicht geladen werden: ${err.message}`, true);
      } finally {
        setLoadingConcept(false);
      }
    }, [hostPath, onNotice]);
    useEffect(() => {
      loadSystemConcept();
      apiCall("/system/overview").then((res) => {
        const list = res && res.mounts || [];
        const usable = list.filter((m) => m.accessible && m.is_writable);
        setMounts(usable);
      }).catch(() => {
      });
    }, []);
    useEffect(() => {
      if (!analyzerStatus || analyzerStatus.state !== "running") return void 0;
      const qs = hostPath ? `?host_path=${encodeURIComponent(hostPath)}` : "";
      const timer = setInterval(() => {
        apiCall(`/organizer/analyzer/status${qs}`).then((res) => {
          if (res && res.analyzer) setAnalyzerStatus(res.analyzer);
        }).catch(() => {
        });
      }, 6e3);
      return () => clearInterval(timer);
    }, [analyzerStatus && analyzerStatus.state, hostPath]);
    const loadBatches = useCallback(async (pathToLoad) => {
      try {
        const qs = pathToLoad ? `?root_host_path=${encodeURIComponent(pathToLoad)}` : "";
        const res = await apiCall(`/organizer/batches${qs}`);
        setBatches(res && res.batches || []);
      } catch (_) {
        setBatches([]);
      }
    }, []);
    const applyManifestResponse = useCallback(
      async (res) => {
        if (res.system_map) setSystemMap(res.system_map);
        if (res.intent_audit) setIntentAudit(res.intent_audit);
        if (res.analyzer_status) setAnalyzerStatus(res.analyzer_status);
        if (res.learning_overview) setLearningOverview(res.learning_overview);
        if (res.gate_blocked) {
          setManifest(null);
          onNotice(
            "🔒 Gate 1: Bitte kläre zuerst die offenen Struktur-/Intent-Fragen oben (oder schalte mit Standard-Annahmen frei), bevor sortiert wird.",
            true
          );
          return;
        }
        const m = res.manifest;
        if (!m) return;
        setManifest(m);
        setMarkdownExport(res.markdown || "");
        setTrustRecord(res.trust_record || null);
        setCustomTargets({});
        const defaults = /* @__PURE__ */ new Set();
        (m.groups || []).forEach((g) => {
          (g.actions || []).forEach((a) => {
            if (a.selected_by_default) defaults.add(a.action_id);
          });
        });
        setSelectedIds(defaults);
        await loadBatches(m.root_host_path);
      },
      [loadBatches, onNotice]
    );
    const evaluatePath = useCallback(
      async (targetPath, fixKeys = [], granOverride = null, gtdOverride = null) => {
        const clean = (targetPath || "").trim();
        if (!clean) {
          onNotice("Bitte zuerst einen Host-Ordnerpfad auswählen oder eingeben.", true);
          return;
        }
        const activeGran = granOverride || granularity;
        const activeGtd = gtdOverride !== null ? gtdOverride : gtdFilter;
        setLoading(true);
        try {
          const res = await apiCall("/organizer/evaluate", {
            method: "POST",
            body: JSON.stringify({
              host_path: clean,
              apply_logic_fixes: fixKeys,
              granularity: activeGran,
              require_intent_gate: true,
              gtd_filter: activeGtd === "all" ? null : activeGtd
            })
          });
          await applyManifestResponse(res);
        } catch (err) {
          onNotice(`Evaluierung fehlgeschlagen: ${err.message}`, true);
        } finally {
          setLoading(false);
        }
      },
      [applyManifestResponse, granularity, gtdFilter, onNotice]
    );
    const handleAnswerIntentQuestion = async (questionId, chosenOptionId, userNoteDe = "") => {
      try {
        const res = await apiCall("/organizer/intent-audit/answer", {
          method: "POST",
          body: JSON.stringify({
            question_id: questionId,
            chosen_option_id: chosenOptionId,
            user_note_de: userNoteDe
          })
        });
        if (res && res.intent_audit) setIntentAudit(res.intent_audit);
        onNotice("✅ Ordner-Intent gespeichert.");
      } catch (err) {
        onNotice(`Antwort konnte nicht gespeichert werden: ${err.message}`, true);
      }
    };
    const handleToggleUnlockGate = async (unlocked) => {
      try {
        const res = await apiCall("/organizer/intent-audit/unlock", {
          method: "POST",
          body: JSON.stringify({ unlocked })
        });
        if (res && res.intent_audit) setIntentAudit(res.intent_audit);
        onNotice(
          unlocked ? "✅ Sortier-Gate mit abgeleiteten Standard-Intents freigeschaltet." : "🔒 Strenges Struktur-Gate wieder aktiviert."
        );
      } catch (err) {
        onNotice(`Gate-Fehler: ${err.message}`, true);
      }
    };
    const handleControlAnalyzer = async (action, targetHp = null, writeXattr = null) => {
      setBusyAnalyzer(true);
      try {
        const payload = { action, host_path: targetHp || hostPath || null };
        if (writeXattr !== null) payload.write_xattr = Boolean(writeXattr);
        const res = await apiCall("/organizer/analyzer/control", {
          method: "POST",
          body: JSON.stringify(payload)
        });
        if (res && res.analyzer) setAnalyzerStatus(res.analyzer);
        if (action === "analyze_now" && (targetHp || hostPath) && manifest) {
          await evaluatePath(manifest.root_host_path, appliedFixKeys, granularity, gtdFilter);
        }
      } catch (err) {
        onNotice(`Hintergrund-Analyzer Fehler: ${err.message}`, true);
      } finally {
        setBusyAnalyzer(false);
      }
    };
    const handleSubmitFeedback = async (feedbackPayload) => {
      try {
        const res = await apiCall("/organizer/feedback", {
          method: "POST",
          body: JSON.stringify({
            manifest_id: manifest ? manifest.manifest_id : null,
            ...feedbackPayload
          })
        });
        if (res && res.learning_overview) setLearningOverview(res.learning_overview);
        if (res && res.manifest) {
          await applyManifestResponse({
            manifest: res.manifest,
            markdown: res.markdown,
            learning_overview: res.learning_overview
          });
        }
        const createdCnt = (res.created_rules || []).length;
        onNotice(`🧠 Korrektur gelernt (${createdCnt} Regel(n) angelegt) — Sortierplan wurde sofort aktualisiert.`);
      } catch (err) {
        onNotice(`Feedback-Fehler: ${err.message}`, true);
      }
    };
    const handleDeleteLearnedRule = async (ruleId) => {
      try {
        const res = await apiCall(`/organizer/learning/rule/${encodeURIComponent(ruleId)}`, { method: "DELETE" });
        if (res && res.learning_overview) setLearningOverview(res.learning_overview);
        onNotice("Gelernte Regel gelöscht.");
        if (manifest) await evaluatePath(manifest.root_host_path, appliedFixKeys, granularity, gtdFilter);
      } catch (err) {
        onNotice(`Löschen fehlgeschlagen: ${err.message}`, true);
      }
    };
    const handleDeleteFeedbackEvent = async (feedbackId) => {
      try {
        const res = await apiCall(`/organizer/learning/feedback/${encodeURIComponent(feedbackId)}`, { method: "DELETE" });
        if (res && res.learning_overview) setLearningOverview(res.learning_overview);
      } catch (err) {
        onNotice(`Löschen fehlgeschlagen: ${err.message}`, true);
      }
    };
    const handleChangeDriveRole = async (driveHostPath, newRole) => {
      try {
        const res = await apiCall("/organizer/drive-role", {
          method: "POST",
          body: JSON.stringify({ host_path: driveHostPath, role: newRole })
        });
        if (res && res.system_map) setSystemMap(res.system_map);
        onNotice(`Laufwerksrolle für ${driveHostPath} auf '${newRole}' aktualisiert.`);
        if (manifest) {
          await evaluatePath(manifest.root_host_path, appliedFixKeys);
        }
      } catch (err) {
        onNotice(`Rollenwechsel fehlgeschlagen: ${err.message}`, true);
      }
    };
    const handleIgnoreGlobalIssue = async (issueKey) => {
      try {
        const res = await apiCall("/organizer/global-logic-issues/ignore", {
          method: "POST",
          body: JSON.stringify({ issue_key: issueKey })
        });
        if (res && res.system_map) setSystemMap(res.system_map);
        onNotice("Globaler Struktur-Hinweis als gewollt gespeichert.");
      } catch (err) {
        onNotice(`Fehler beim Ignorieren: ${err.message}`, true);
      }
    };
    const handleInspectMedia = async (actionIds = null) => {
      if (!manifest) return;
      setInspectingMedia(true);
      try {
        const res = await apiCall("/organizer/inspect-media", {
          method: "POST",
          body: JSON.stringify({
            manifest_id: manifest.manifest_id,
            action_ids: actionIds,
            max_files: 10
          })
        });
        await applyManifestResponse(res);
        const errNote = res.error_count > 0 ? ` (${res.error_count} Fehler)` : "";
        onNotice(
          `🤖 Hermes-KI-Medienprüfung abgeschlossen: ${res.inspected_count} Datei(en) analysiert` + (res.cached_count > 0 ? ` (${res.cached_count} aus SHA-256-Cache)` : "") + `${errNote}.`
        );
      } catch (err) {
        onNotice(`KI-Medienprüfung fehlgeschlagen: ${err.message}`, true);
      } finally {
        setInspectingMedia(false);
      }
    };
    const handleToggleApplyFix = (issueKey) => {
      const next = appliedFixKeys.includes(issueKey) ? appliedFixKeys.filter((k) => k !== issueKey) : [...appliedFixKeys, issueKey];
      setAppliedFixKeys(next);
      if (manifest) evaluatePath(manifest.root_host_path, next);
    };
    const handleIgnoreIssue = async (issueKey) => {
      if (!manifest) return;
      try {
        await apiCall("/organizer/logic-issues/ignore", {
          method: "POST",
          body: JSON.stringify({ root_host_path: manifest.root_host_path, issue_key: issueKey })
        });
        onNotice("Struktur-Hinweis als gewollt gespeichert und ausgeblendet.");
        await evaluatePath(manifest.root_host_path, appliedFixKeys.filter((k) => k !== issueKey));
      } catch (err) {
        onNotice(`Fehler beim Ignorieren: ${err.message}`, true);
      }
    };
    const handleConfirmConcept = async (confirmed) => {
      if (!manifest) return;
      try {
        const res = await apiCall("/organizer/concept/confirm", {
          method: "POST",
          body: JSON.stringify({ root_host_path: manifest.root_host_path, confirmed })
        });
        setTrustRecord(res.trust_record);
        onNotice(confirmed ? "Live-Sortierkonzept für dieses Laufwerk bestätigt." : "Bestätigung zurückgenommen.");
      } catch (err) {
        onNotice(`Fehler: ${err.message}`, true);
      }
    };
    const handlePinFile = async (fileHostPath, pinned = true) => {
      if (!manifest) return;
      try {
        await apiCall("/organizer/pin", {
          method: "POST",
          body: JSON.stringify({ root_host_path: manifest.root_host_path, path: fileHostPath, pinned })
        });
        onNotice(pinned ? `Dauerhaft im Top-Ordner gepinnt: ${fileHostPath}` : `Pin entfernt: ${fileHostPath}`);
        await evaluatePath(manifest.root_host_path, appliedFixKeys);
      } catch (err) {
        onNotice(`Pin-Fehler: ${err.message}`, true);
      }
    };
    const handleSwitchMode = async (mode) => {
      if (!manifest) return;
      try {
        const res = await apiCall("/organizer/mode", {
          method: "POST",
          body: JSON.stringify({ root_host_path: manifest.root_host_path, mode })
        });
        setTrustRecord(res.trust_record);
        onNotice(mode === "auto_sort" ? "Auto-Sort (≥90%) aktiviert." : "Modus auf 'Manuell prüfen' gestellt.");
      } catch (err) {
        onNotice(err.message, true);
      }
    };
    const handleToggleFile = (actionId, checked) => {
      setSelectedIds((prev) => {
        const next = new Set(prev);
        if (checked) next.add(actionId);
        else next.delete(actionId);
        return next;
      });
    };
    const handleToggleGroup = (actionIds, checked) => {
      setSelectedIds((prev) => {
        const next = new Set(prev);
        actionIds.forEach((id) => {
          if (checked) next.add(id);
          else next.delete(id);
        });
        return next;
      });
    };
    const handleSelectPreset = (preset) => {
      if (!manifest) return;
      const next = /* @__PURE__ */ new Set();
      if (preset === "all" || preset === "high") {
        (manifest.groups || []).forEach((g) => {
          (g.actions || []).forEach((a) => {
            if (preset === "all" || a.tier === "high") next.add(a.action_id);
          });
        });
      }
      setSelectedIds(next);
    };
    const selectionStats = useMemo(() => {
      if (!manifest) return { count: 0, bytes: 0, syncCount: 0, untouched: 0 };
      const allPlanned = (manifest.groups || []).flatMap((g) => g.actions || []);
      const allUnclear = manifest.unclear_actions || [];
      const all = [...allPlanned, ...allUnclear];
      let count = 0;
      let bytes = 0;
      let syncCount = 0;
      all.forEach((a) => {
        const hasManualTarget = a.action_type !== "LEAVE_UNCLEAR" || Boolean(customTargets[a.action_id]);
        if (selectedIds.has(a.action_id) && hasManualTarget) {
          count++;
          bytes += a.size_bytes || 0;
          if ((a.badges || []).some((b) => b.includes("GDrive") || b.includes("Syncthing"))) {
            syncCount++;
          }
        }
      });
      return { count, bytes, syncCount, untouched: Math.max(0, all.length - count) };
    }, [manifest, selectedIds, customTargets]);
    const handleExecute = async () => {
      if (!manifest || selectionStats.count === 0) return;
      setExecuting(true);
      try {
        const ids = Array.from(selectedIds);
        const res = await apiCall("/organizer/execute", {
          method: "POST",
          body: JSON.stringify({
            manifest_id: manifest.manifest_id,
            selected_action_ids: ids,
            custom_targets: customTargets
          })
        });
        setLastEvaluation(res.evaluation || null);
        if (res.evaluation && res.evaluation.trust_record) {
          setTrustRecord(res.evaluation.trust_record);
        }
        onNotice(
          `Ausführung abgeschlossen: ${res.executed_count} Datei(en) SHA-256-verifiziert verschoben` + (res.failed_count > 0 ? ` (${res.failed_count} Fehler)` : ".")
        );
        setAppliedFixKeys([]);
        await evaluatePath(manifest.root_host_path, []);
      } catch (err) {
        onNotice(`Ausführung fehlgeschlagen: ${err.message}`, true);
      } finally {
        setExecuting(false);
      }
    };
    const handleRollback = async (batchId) => {
      setBusyRollbackId(batchId);
      try {
        const res = await apiCall("/organizer/rollback", {
          method: "POST",
          body: JSON.stringify({ batch_id: batchId })
        });
        setLastEvaluation(res.evaluation || null);
        if (res.evaluation && res.evaluation.trust_record) {
          setTrustRecord(res.evaluation.trust_record);
        }
        onNotice(`Rollback abgeschlossen: ${res.rolled_back_count} Datei(en) exakt wiederhergestellt.`);
        if (manifest) await evaluatePath(manifest.root_host_path, appliedFixKeys);
        else await loadBatches(hostPath);
      } catch (err) {
        onNotice(`Rollback fehlgeschlagen: ${err.message}`, true);
      } finally {
        setBusyRollbackId(null);
      }
    };
    const handleDownloadMarkdown = () => {
      if (!markdownExport) return;
      const blob = new Blob([markdownExport], { type: "text/markdown;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `sortierplan-${manifest && manifest.manifest_id.slice(0, 8) || "export"}.md`;
      a.click();
      URL.revokeObjectURL(url);
    };
    const canAutoSort = Boolean(trustRecord && trustRecord.can_enable_auto_sort);
    const currentMode = trustRecord && trustRecord.mode || "manual_review";
    const discoveredDrives = systemMap && systemMap.drives || [];
    const dumpzoneDrives = discoveredDrives.filter((d) => d.role === "dumpzone");
    const targetDrives = discoveredDrives.filter((d) => d.role === "target_drive");
    const activeModels = systemMap && systemMap.active_hermes_models && systemMap.active_hermes_models.slots || {};
    return /* @__PURE__ */ h(Fragment, null, /* @__PURE__ */ h(
      GlobalConceptPanel,
      {
        systemMap,
        loading: loadingConcept,
        onRefresh: loadSystemConcept,
        onChangeDriveRole: handleChangeDriveRole,
        onIgnoreGlobalIssue: handleIgnoreGlobalIssue,
        onSelectDrive: (drvPath) => {
          setHostPath(drvPath);
          setAppliedFixKeys([]);
          evaluatePath(drvPath, [], granularity, gtdFilter);
        }
      }
    ), /* @__PURE__ */ h(
      StructureIntentGatePanel,
      {
        intentAudit,
        onAnswerQuestion: handleAnswerIntentQuestion,
        onToggleUnlockGate: handleToggleUnlockGate
      }
    ), /* @__PURE__ */ h(
      BackgroundAnalyzerBar,
      {
        analyzerStatus,
        hostPath,
        gtdFilter,
        onChangeGtdFilter: (nextGtd) => {
          setGtdFilter(nextGtd);
          if (manifest) evaluatePath(manifest.root_host_path, appliedFixKeys, granularity, nextGtd);
        },
        onControlAnalyzer: handleControlAnalyzer,
        busyControl: busyAnalyzer
      }
    ), /* @__PURE__ */ h(
      LearningMemoryPanel,
      {
        learningOverview,
        onDeleteRule: handleDeleteLearnedRule,
        onDeleteFeedback: handleDeleteFeedbackEvent
      }
    ), /* @__PURE__ */ h("section", { className: "kiss-card", "aria-label": "Arbeitsordner und Modus wählen" }, /* @__PURE__ */ h("div", { className: "kiss-section-label" }, "2 · Arbeitsordner (Host-Pfad), Sortier-Stufe & Modus wählen"), dumpzoneDrives.length > 0 && /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h("span", { style: { fontSize: "0.74rem", fontWeight: 700, color: "#fde047" } }, "📥 Eingangs-Dumpzones leeren:"), dumpzoneDrives.map((d) => /* @__PURE__ */ h(
      "button",
      {
        key: d.host_path,
        type: "button",
        className: `kiss-pill ${hostPath === d.host_path ? "active" : ""}`,
        onClick: () => {
          setHostPath(d.host_path);
          setAppliedFixKeys([]);
          evaluatePath(d.host_path, [], granularity);
        }
      },
      "📥 ",
      d.label
    ))), targetDrives.length > 0 ? /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h("span", { style: { fontSize: "0.74rem", fontWeight: 700, color: "#7dd3fc" } }, "🗄️ Ziel-Laufwerke fein-sortieren:"), targetDrives.map((d) => /* @__PURE__ */ h(
      "button",
      {
        key: d.host_path,
        type: "button",
        className: `kiss-pill ${hostPath === d.host_path ? "active" : ""}`,
        onClick: () => {
          setHostPath(d.host_path);
          setAppliedFixKeys([]);
          evaluatePath(d.host_path, [], granularity);
        }
      },
      "🗄️ ",
      d.label
    ))) : mounts.length > 0 && /* @__PURE__ */ h("div", { className: "kiss-row" }, mounts.slice(0, 8).map((m) => /* @__PURE__ */ h(
      "button",
      {
        key: m.host_path,
        type: "button",
        className: `kiss-pill ${hostPath === m.host_path ? "active" : ""}`,
        onClick: () => {
          setHostPath(m.host_path);
          setAppliedFixKeys([]);
          evaluatePath(m.host_path, [], granularity);
        }
      },
      "📂 ",
      m.label
    ))), /* @__PURE__ */ h("div", { className: "kiss-row", role: "group", "aria-label": "Sortier-Stufe wählen" }, /* @__PURE__ */ h("span", { style: { fontSize: "0.74rem", fontWeight: 700, color: "#94a3b8" } }, "Sortier-Tiefe:"), /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: `kiss-btn kiss-btn-xs ${granularity === "stage_1_coarse" ? "kiss-btn-primary" : ""}`,
        onClick: () => {
          setGranularity("stage_1_coarse");
          if (manifest) evaluatePath(manifest.root_host_path, appliedFixKeys, "stage_1_coarse");
        }
      },
      "📦 Stufe 1: Erst grob (Ebene-1-Hauptordner)"
    ), /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: `kiss-btn kiss-btn-xs ${granularity === "stage_2_fine" ? "kiss-btn-primary" : ""}`,
        onClick: () => {
          setGranularity("stage_2_fine");
          if (manifest) evaluatePath(manifest.root_host_path, appliedFixKeys, "stage_2_fine");
        }
      },
      "🎯 Stufe 2: Fein (bis Unterordner)"
    )), /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h(
      "input",
      {
        type: "text",
        className: "kiss-input kiss-input-grow",
        value: hostPath,
        onChange: (e) => setHostPath(e.target.value),
        placeholder: "/media/work-data oder /home/mb/Downloads",
        "aria-label": "Host-Ordnerpfad"
      }
    ), /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: "kiss-btn kiss-btn-primary",
        disabled: loading,
        onClick: () => evaluatePath(hostPath, appliedFixKeys, granularity)
      },
      loading ? "Lese Baum ein…" : "🔍 Baum einlesen & Logik prüfen"
    )), manifest && /* @__PURE__ */ h("div", { className: "kiss-row", style: { justifyContent: "space-between" } }, /* @__PURE__ */ h("div", { className: "kiss-stats-strip" }, /* @__PURE__ */ h("span", null, "📂 ", /* @__PURE__ */ h("strong", null, manifest.profile_summary.subdirs_count), " Unterordner"), /* @__PURE__ */ h("span", null, "📄 ", /* @__PURE__ */ h("strong", null, manifest.profile_summary.loose_root_files_count), " lose Top-Dateien"), /* @__PURE__ */ h("span", null, "✅ ", /* @__PURE__ */ h("strong", null, manifest.counts.high_confidence_count), " Sicher ≥90%"), /* @__PURE__ */ h("span", null, "❓ ", /* @__PURE__ */ h("strong", null, manifest.counts.unclear_count), " Unklar"), /* @__PURE__ */ h("span", null, "🏔️ Max. Tiefe: ", /* @__PURE__ */ h("strong", null, manifest.profile_summary.max_depth))), /* @__PURE__ */ h("div", { className: "kiss-row", role: "group", "aria-label": "Workflow-Modus" }, /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: `kiss-btn kiss-btn-xs ${currentMode === "manual_review" ? "kiss-btn-primary" : ""}`,
        onClick: () => handleSwitchMode("manual_review")
      },
      "👁️ Manuell prüfen"
    ), /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: `kiss-btn kiss-btn-xs ${currentMode === "auto_sort" ? "kiss-btn-success" : ""}`,
        disabled: !canAutoSort,
        title: canAutoSort ? "Eindeutige Treffer ≥90% automatisch einsortieren" : trustRecord && trustRecord.auto_sort_lock_reason_de,
        onClick: () => handleSwitchMode("auto_sort")
      },
      canAutoSort ? "⚡ Auto-Sort (≥90%)" : "🔒 Auto-Sort (erst nach Lauf #1)"
    )))), manifest && /* @__PURE__ */ h(
      DriveConceptCard,
      {
        concept: manifest.concept_summary,
        trustRecord,
        pinnedPaths: manifest.pinned_paths,
        onConfirmConcept: handleConfirmConcept,
        onUnpinPath: (p) => handlePinFile(p, false)
      }
    ), manifest && /* @__PURE__ */ h(
      LogicCheckBanner,
      {
        issues: manifest.logic_issues,
        appliedFixKeys,
        onToggleApplyFix: handleToggleApplyFix,
        onIgnoreIssue: handleIgnoreIssue
      }
    ), manifest && /* @__PURE__ */ h(
      ExpandablePlanTree,
      {
        key: manifest.manifest_id,
        manifest,
        selectedIds,
        onToggleFile: handleToggleFile,
        onToggleGroup: handleToggleGroup,
        onSelectPreset: handleSelectPreset,
        onPinFile: (p) => handlePinFile(p, true),
        customTargets,
        onSetCustomTarget: (aid, dir) => setCustomTargets((prev) => ({ ...prev, [aid]: dir })),
        onInspectMedia: handleInspectMedia,
        inspectingMedia,
        activeModels,
        onSubmitFeedback: handleSubmitFeedback
      }
    ), (manifest || batches.length > 0) && /* @__PURE__ */ h(
      RunEvaluationBar,
      {
        trustRecord,
        lastEvaluation,
        batches,
        onRollback: handleRollback,
        busyRollbackId
      }
    ), manifest && /* @__PURE__ */ h("div", { className: "kiss-sticky-bar", role: "region", "aria-label": "Aktionsleiste" }, /* @__PURE__ */ h("div", { style: { fontSize: "0.86rem" } }, /* @__PURE__ */ h("strong", null, "Bereit: ", selectionStats.count, " Datei(en) verschieben"), " ", /* @__PURE__ */ h("span", { style: { color: "#94a3b8" } }, "(", formatBytes(selectionStats.bytes), " · ", selectionStats.untouched, " bleiben unberührt)"), selectionStats.syncCount > 0 && /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-yellow", style: { marginLeft: "0.5rem" } }, "☁️ ", selectionStats.syncCount, " in Sync/Mirror-Ordner")), /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h("button", { type: "button", className: "kiss-btn kiss-btn-xs", onClick: handleDownloadMarkdown }, "📄 Plan als Markdown"), /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: "kiss-btn kiss-btn-success",
        disabled: executing || selectionStats.count === 0,
        onClick: handleExecute
      },
      executing ? "Führe sicher aus (SHA-256)…" : `▶ Jetzt ${selectionStats.count} ausgewählte Aktion(en) ausführen`
    ))));
  }

  // src/views/SyncMirrorView.jsx
  function healthBadge(health) {
    if (health === "in_sync") return /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-green" }, "🟢 Synchron");
    if (health === "drift") return /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-yellow" }, "🟡 Änderungen offen");
    if (health === "conflict") return /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-red" }, "🔴 Konflikt / Hash-Fehler");
    if (health === "disconnected") return /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-slate" }, "🔌 Drive nicht verbunden");
    return /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-slate" }, "⏳ Noch nicht geprüft");
  }
  function SyncMirrorView({ onNotice }) {
    const [subTab, setSubTab] = useState("gdrive");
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
      deletion_guard: true
    });
    const loadAll = useCallback(async () => {
      try {
        const [mRes, sRes] = await Promise.all([
          apiCall("/mirror/mappings"),
          apiCall("/mirror/syncthing")
        ]);
        setMappings(mRes && mRes.mappings || []);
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
          body: JSON.stringify(form)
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
          body: JSON.stringify({ conflict_resolutions: resolutions, allow_deletions: false })
        });
        onNotice(`Sync abgeschlossen: ${res.uploaded || 0} hochgeladen, ${res.downloaded || 0} heruntergeladen.`);
        await handleVerify(id);
      } catch (err) {
        onNotice(`Sync nicht ausgeführt: ${err.message}`, true);
      } finally {
        setExecutingId(null);
      }
    };
    return /* @__PURE__ */ h(Fragment, null, /* @__PURE__ */ h("div", { className: "kiss-row", style: { justifyContent: "space-between" } }, /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: `kiss-pill ${subTab === "gdrive" ? "active" : ""}`,
        onClick: () => setSubTab("gdrive")
      },
      "☁️ Google Drive Mirror (",
      mappings.length,
      ")"
    ), /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: `kiss-pill ${subTab === "syncthing" ? "active" : ""}`,
        onClick: () => setSubTab("syncthing")
      },
      "🔄 Syncthing LAN-Monitor (",
      syncthing && syncthing.total_folders || 0,
      ")",
      syncthing && syncthing.overlap_warnings_count > 0 && /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-yellow" }, "⚠️ ", syncthing.overlap_warnings_count)
    )), subTab === "gdrive" && /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: "kiss-btn kiss-btn-primary kiss-btn-xs",
        onClick: () => setShowForm(!showForm)
      },
      showForm ? "✕ Schließen" : "+ Neues Mirror-Mapping"
    )), subTab === "gdrive" && /* @__PURE__ */ h(Fragment, null, showForm && /* @__PURE__ */ h("form", { className: "kiss-card", onSubmit: handleSaveMapping }, /* @__PURE__ */ h("div", { className: "kiss-section-label" }, "Neues Google Drive ↔ Lokal Mirror-Paar"), /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h(
      "input",
      {
        className: "kiss-input",
        style: { flex: "1 1 200px" },
        placeholder: "Name (z. B. Buchhaltung 2026)",
        value: form.name,
        onChange: (e) => setForm({ ...form, name: e.target.value }),
        required: true
      }
    ), /* @__PURE__ */ h(
      "select",
      {
        className: "kiss-select",
        value: form.direction,
        onChange: (e) => setForm({ ...form, direction: e.target.value })
      },
      /* @__PURE__ */ h("option", { value: "bidirectional" }, "↔ Bidirektional"),
      /* @__PURE__ */ h("option", { value: "push" }, "⬆️ Nur Push (Lokal → GDrive Mirror)"),
      /* @__PURE__ */ h("option", { value: "pull" }, "⬇️ Nur Pull (GDrive → Lokal Mirror)")
    )), /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h(
      "input",
      {
        className: "kiss-input kiss-input-grow",
        placeholder: "Kompletter Host-Pfad (z. B. /media/work-data/001_cv-bookaccount)",
        value: form.local_path,
        onChange: (e) => setForm({ ...form, local_path: e.target.value }),
        required: true
      }
    ), /* @__PURE__ */ h(
      "input",
      {
        className: "kiss-input kiss-input-grow",
        placeholder: "Google-Drive-Pfad (z. B. Personal Files/Accounting)",
        value: form.drive_folder_path,
        onChange: (e) => setForm({ ...form, drive_folder_path: e.target.value }),
        required: true
      }
    )), /* @__PURE__ */ h("div", { className: "kiss-row", style: { justifyContent: "space-between" } }, /* @__PURE__ */ h("label", { className: "kiss-row", style: { fontSize: "0.82rem" } }, /* @__PURE__ */ h(
      "input",
      {
        type: "checkbox",
        className: "kiss-checkbox",
        checked: form.deletion_guard,
        onChange: (e) => setForm({ ...form, deletion_guard: e.target.checked })
      }
    ), "🛡️ Deletion-Guard aktiv (niemals automatisch löschen)"), /* @__PURE__ */ h("button", { type: "submit", className: "kiss-btn kiss-btn-success kiss-btn-xs" }, "✓ Mirror-Paar speichern"))), /* @__PURE__ */ h("section", { className: "kiss-card" }, /* @__PURE__ */ h("div", { className: "kiss-section-label" }, "☁️ Konfigurierte Google-Drive-Mirror-Paare (eigenständig ohne Sortier-Sperre)"), mappings.length === 0 ? /* @__PURE__ */ h("div", { style: { fontSize: "0.86rem", color: "#94a3b8", padding: "0.75rem 0" } }, "Noch keine Mirror-Paare angelegt. Klicke oben auf ", /* @__PURE__ */ h("strong", null, "„+ Neues Mirror-Mapping“"), ", um einen lokalen Host-Ordner mit Google Drive zu verbinden und die 3-Wege-Integrität zu prüfen.") : mappings.map((m) => /* @__PURE__ */ h("div", { key: m.id, className: "kiss-logic-item" }, /* @__PURE__ */ h("div", { className: "kiss-card-header" }, /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h("strong", null, m.name), /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-blue" }, m.direction), healthBadge(m.last_health), m.deletion_guard && /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-green" }, "🛡️ Deletion-Guard"), m.has_syncthing_overlap && /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-yellow" }, "⚠️ Syncthing-Überschneidung")), /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: "kiss-btn kiss-btn-primary kiss-btn-xs",
        disabled: verifyingId === m.id,
        onClick: () => handleVerify(m.id)
      },
      verifyingId === m.id ? "Prüfe 3-Wege…" : "🔍 3-Wege-Integrität prüfen"
    ), /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: "kiss-btn-ghost kiss-btn-xs",
        onClick: () => handleDeleteMapping(m.id, m.name)
      },
      "Entfernen"
    ))), /* @__PURE__ */ h("div", { className: "kiss-diff-box" }, /* @__PURE__ */ h("div", { className: "kiss-diff-line" }, /* @__PURE__ */ h("span", { className: "kiss-diff-label" }, "Lokal:"), /* @__PURE__ */ h("span", { className: "kiss-path" }, m.local_host_path), /* @__PURE__ */ h(CopyPathButton, { path: m.local_host_path })), /* @__PURE__ */ h("div", { className: "kiss-diff-line" }, /* @__PURE__ */ h("span", { className: "kiss-diff-label" }, "Drive:"), /* @__PURE__ */ h("span", { className: "kiss-path kiss-path-muted" }, m.drive_folder_path))), (m.syncthing_overlaps || []).map((ov, idx) => /* @__PURE__ */ h("div", { key: idx, style: { fontSize: "0.78rem", color: "#fde047" } }, "⚠️ ", ov.warning_de))))), verifyReport && /* @__PURE__ */ h("section", { className: "kiss-card", "aria-label": "3-Wege-Integritätsbericht" }, /* @__PURE__ */ h("div", { className: "kiss-card-header" }, /* @__PURE__ */ h("div", null, /* @__PURE__ */ h("div", { className: "kiss-section-label" }, "🔍 3-Wege-Integritätsbericht: ", verifyReport.mapping_name), /* @__PURE__ */ h("div", { className: "kiss-row", style: { marginTop: "0.25rem" } }, healthBadge(verifyReport.health), /* @__PURE__ */ h("span", { style: { fontSize: "0.82rem", color: "#cbd5e1" } }, "⬆️ ", verifyReport.summary.to_upload, " Upload · ⬇️ ", verifyReport.summary.to_download, " Download · 🟢 ", verifyReport.summary.in_sync, " Synchron · 🔴 ", verifyReport.summary.conflicts, " Konflikte · 🗑️ ", verifyReport.summary.local_deleted + verifyReport.summary.remote_deleted, " Lösch-Hinweise"))), verifyReport.drive_connected && /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: "kiss-btn kiss-btn-success kiss-btn-xs",
        disabled: executingId === verifyReport.mapping_id,
        onClick: () => handleExecuteSync(verifyReport.mapping_id)
      },
      executingId === verifyReport.mapping_id ? "Synchronisiere…" : "▶ Geprüften Sync ausführen"
    )), !verifyReport.drive_connected && /* @__PURE__ */ h("div", { className: "kiss-notice" }, /* @__PURE__ */ h("span", null, "🔌 ", verifyReport.message_de)), (verifyReport.items || []).map((item) => {
      const isConflict = item.action === "conflict" || item.action === "integrity_mismatch";
      return /* @__PURE__ */ h("div", { key: item.relative_path, className: "kiss-file-row", style: { border: "1px solid #1e293b", borderRadius: "0.45rem" } }, /* @__PURE__ */ h("div", { className: "kiss-file-top" }, /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h("span", { className: `kiss-badge ${isConflict ? "kiss-badge-red" : item.action === "in_sync" ? "kiss-badge-green" : "kiss-badge-blue"}` }, item.action), /* @__PURE__ */ h("span", { className: "kiss-path" }, item.local_host_path)), /* @__PURE__ */ h(CopyPathButton, { path: item.local_host_path })), /* @__PURE__ */ h("div", { style: { fontSize: "0.78rem", color: "#cbd5e1" } }, item.reason), /* @__PURE__ */ h("div", { style: { fontSize: "0.74rem", color: "#94a3b8" } }, "Lokal: ", item.local_size != null ? formatBytes(item.local_size) : "—", " (MD5: ", (item.local_md5 || "—").slice(0, 12), ") · Cloud: ", item.drive_size != null ? formatBytes(item.drive_size) : "—", " (MD5: ", (item.drive_md5 || "—").slice(0, 12), ")"), isConflict && /* @__PURE__ */ h("div", { className: "kiss-row", style: { marginTop: "0.25rem" } }, /* @__PURE__ */ h("span", { style: { fontSize: "0.78rem", fontWeight: 700 } }, "Konflikt lösen:"), [
        { val: "keep_local", label: "Lokal behalten (Upload)" },
        { val: "keep_remote", label: "Cloud behalten (Download)" },
        { val: "rename_both", label: "Beide behalten" }
      ].map((opt) => /* @__PURE__ */ h(
        "button",
        {
          key: opt.val,
          type: "button",
          className: `kiss-pill ${resolutions[item.relative_path] === opt.val ? "active" : ""}`,
          onClick: () => setResolutions((prev) => ({ ...prev, [item.relative_path]: opt.val }))
        },
        opt.label
      ))));
    }))), subTab === "syncthing" && /* @__PURE__ */ h("section", { className: "kiss-card" }, /* @__PURE__ */ h("div", { className: "kiss-section-label" }, "🔄 Syncthing LAN-Mesh (Read-Only Überwachung & GDrive-Überschneidungen)"), !syncthing || (syncthing.folders || []).length === 0 ? /* @__PURE__ */ h("div", { style: { fontSize: "0.85rem", color: "#94a3b8" } }, "Keine lokale Syncthing-Konfiguration (`~/.config/syncthing/config.xml`) gefunden.") : (syncthing.folders || []).map((sf) => /* @__PURE__ */ h("div", { key: sf.id, className: "kiss-logic-item" }, /* @__PURE__ */ h("div", { className: "kiss-card-header" }, /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h("strong", null, sf.label || sf.id), /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-blue" }, sf.type), sf.has_gdrive_overlap && /* @__PURE__ */ h("span", { className: "kiss-badge kiss-badge-yellow" }, "⚠️ Auch in GDrive-Mirror: ", (sf.overlapping_gdrive_mirrors || []).join(", "))), /* @__PURE__ */ h("span", { style: { fontSize: "0.78rem", color: "#94a3b8" } }, "Peers: ", (sf.peers || []).join(", ") || "—")), /* @__PURE__ */ h("div", { className: "kiss-row", style: { justifyContent: "space-between" } }, /* @__PURE__ */ h("span", { className: "kiss-path" }, sf.path), /* @__PURE__ */ h(CopyPathButton, { path: sf.path }))))));
  }

  // src/views/SystemView.jsx
  function SystemView({ onNotice }) {
    const [overview, setOverview] = useState(null);
    const [checkPath, setCheckPath] = useState("");
    const [checkResult, setCheckResult] = useState(null);
    useEffect(() => {
      apiCall("/system/overview").then(setOverview).catch((err) => onNotice(`System-Übersicht fehlgeschlagen: ${err.message}`, true));
    }, [onNotice]);
    const handleCheckPath = async () => {
      if (!checkPath.trim()) return;
      try {
        const res = await apiCall("/system/check-path", {
          method: "POST",
          body: JSON.stringify({ path: checkPath.trim() })
        });
        setCheckResult(res);
      } catch (err) {
        onNotice(`Pfadprüfung fehlgeschlagen: ${err.message}`, true);
      }
    };
    return /* @__PURE__ */ h(Fragment, null, /* @__PURE__ */ h("section", { className: "kiss-card" }, /* @__PURE__ */ h("div", { className: "kiss-section-label" }, "⚙️ Laufwerke & Container-Mounts (nur Host-Pfade)"), overview && /* @__PURE__ */ h("div", { className: "kiss-stats-strip" }, /* @__PURE__ */ h("span", null, "Umgebung: ", /* @__PURE__ */ h("strong", null, overview.in_container ? "Docker-Container" : "Direkt auf Host")), /* @__PURE__ */ h("span", null, "Lokaler GDrive-SQLite-Index: ", /* @__PURE__ */ h("strong", null, overview.drive_index_db_exists ? "✓ Vorhanden" : "Nicht erstellt"))), /* @__PURE__ */ h("div", { style: { display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(340px, 1fr))", gap: "0.65rem" } }, (overview && overview.mounts || []).map((m) => /* @__PURE__ */ h("div", { key: m.host_path, className: "kiss-logic-item" }, /* @__PURE__ */ h("div", { className: "kiss-card-header" }, /* @__PURE__ */ h("strong", { style: { fontSize: "0.86rem" } }, m.label), /* @__PURE__ */ h("span", { className: `kiss-badge ${m.is_writable ? "kiss-badge-green" : m.accessible ? "kiss-badge-yellow" : "kiss-badge-red"}` }, m.is_writable ? "Schreibbar" : m.accessible ? "Nur Lesen" : "Nicht gemountet")), /* @__PURE__ */ h("div", { className: "kiss-row", style: { justifyContent: "space-between" } }, /* @__PURE__ */ h("span", { className: "kiss-path" }, m.host_path), /* @__PURE__ */ h(CopyPathButton, { path: m.host_path })), /* @__PURE__ */ h("div", { style: { fontSize: "0.76rem", color: "#94a3b8" } }, m.total_gb > 0 ? `${m.free_gb} GB frei von ${m.total_gb} GB (${m.used_percent}% belegt)` : m.description))))), /* @__PURE__ */ h("section", { className: "kiss-card" }, /* @__PURE__ */ h("div", { className: "kiss-section-label" }, "🔎 Host-Pfad-Prüfer"), /* @__PURE__ */ h("div", { className: "kiss-row" }, /* @__PURE__ */ h(
      "input",
      {
        type: "text",
        className: "kiss-input kiss-input-grow",
        placeholder: "/media/work-data/mein-ordner",
        value: checkPath,
        onChange: (e) => setCheckPath(e.target.value)
      }
    ), /* @__PURE__ */ h("button", { type: "button", className: "kiss-btn kiss-btn-primary kiss-btn-xs", onClick: handleCheckPath }, "Pfad prüfen")), checkResult && /* @__PURE__ */ h("div", { className: `kiss-notice ${checkResult.valid ? "" : "error"}` }, /* @__PURE__ */ h("span", null, checkResult.message))));
  }

  // src/index.jsx
  injectKissStyles();
  var TOP_TABS = [
    { id: "tab-organizer", key: "organizer", label: "🗂️ Dateiorganisation" },
    { id: "tab-sync-mirror", key: "sync-mirror", label: "☁️ Sync & Mirror" },
    { id: "tab-system", key: "system", label: "⚙️ System" }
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
    return /* @__PURE__ */ h("div", { className: "auto-org-container" }, /* @__PURE__ */ h("header", { className: "kiss-header" }, /* @__PURE__ */ h("div", { className: "kiss-brand" }, /* @__PURE__ */ h("div", null, /* @__PURE__ */ h("div", { className: "kiss-brand-title" }, "🗂️ Hermes File Organizer & Sync"), /* @__PURE__ */ h("div", { className: "kiss-brand-sub" }, "KISS · Baum-Zuerst · Vorab-Logik-Check · Komplette Host-Pfade · SHA-256 Rollback"))), /* @__PURE__ */ h(
      "div",
      {
        className: "kiss-tablist",
        role: "tablist",
        "aria-label": "Programmbereiche",
        onKeyDown: handleTabKeyDown
      },
      TOP_TABS.map((t) => {
        const isSelected = activeTab === t.key;
        return /* @__PURE__ */ h(
          "button",
          {
            key: t.key,
            id: t.id,
            type: "button",
            role: "tab",
            "aria-selected": isSelected,
            tabIndex: isSelected ? 0 : -1,
            className: `kiss-tab ${isSelected ? "active" : ""}`,
            onClick: () => setActiveTab(t.key)
          },
          t.label
        );
      })
    )), notice && /* @__PURE__ */ h("div", { className: `kiss-notice ${notice.isError ? "error" : ""}`, role: "status", "aria-live": "polite" }, /* @__PURE__ */ h("span", null, notice.message), /* @__PURE__ */ h(
      "button",
      {
        type: "button",
        className: "kiss-btn-ghost kiss-btn-xs",
        onClick: () => setNotice(null),
        "aria-label": "Hinweis schließen"
      },
      "✕"
    )), activeTab === "organizer" && /* @__PURE__ */ h(OrganizerView, { onNotice: showNotice }), activeTab === "sync-mirror" && /* @__PURE__ */ h(SyncMirrorView, { onNotice: showNotice }), activeTab === "system" && /* @__PURE__ */ h(SystemView, { onNotice: showNotice }));
  }
  function HeaderStatus() {
    const [overview, setOverview] = useState(null);
    useEffect(() => {
      apiCall("/system/overview").then(setOverview).catch(() => null);
    }, []);
    if (!overview) return null;
    const writableCount = (overview.mounts || []).filter((m) => m.is_writable).length;
    return /* @__PURE__ */ h(
      "div",
      {
        style: {
          display: "inline-flex",
          alignItems: "center",
          gap: "0.375rem",
          fontSize: "0.75rem",
          color: "#94a3b8"
        }
      },
      /* @__PURE__ */ h(
        "span",
        {
          style: {
            width: "8px",
            height: "8px",
            borderRadius: "9999px",
            backgroundColor: writableCount > 0 ? "#4ade80" : "#f59e0b"
          }
        }
      ),
      /* @__PURE__ */ h("span", null, "Organizer: ", writableCount, " Laufwerke bereit")
    );
  }
  if (SDK && typeof window !== "undefined" && window.__HERMES_PLUGINS__) {
    window.__HERMES_PLUGINS__.register("auto-organizer", AutoOrganizerApp);
    window.__HERMES_PLUGINS__.registerSlot("auto-organizer", "header-right", HeaderStatus);
  }
})();
