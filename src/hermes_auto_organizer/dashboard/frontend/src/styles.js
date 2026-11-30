/**
 * High-contrast KISS Dark Slate stylesheet injected into document.head.
 * Guarantees full, non-truncated host paths (word-break: break-all) and WCAG AA/AAA readability.
 */

export const KISS_STYLES = `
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

export function injectKissStyles() {
  if (typeof document === "undefined") return;
  if (document.getElementById("auto-org-kiss-styles")) return;
  const el = document.createElement("style");
  el.id = "auto-org-kiss-styles";
  el.textContent = KISS_STYLES;
  document.head.appendChild(el);
}
