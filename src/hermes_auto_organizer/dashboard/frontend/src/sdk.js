/**
 * Shared Hermes Plugin SDK bridge, API helper, and accessible path-copy button.
 * Uses window.__HERMES_PLUGIN_SDK__.React directly (zero bundled React runtime).
 */

export const SDK = typeof window !== "undefined" ? window.__HERMES_PLUGIN_SDK__ : null;
export const React = SDK ? SDK.React : null;
export const h = React ? React.createElement : () => null;
export const Fragment = React ? React.Fragment : "div";

export const useState = (...args) => React.useState(...args);
export const useEffect = (...args) => React.useEffect(...args);
export const useCallback = (...args) => React.useCallback(...args);
export const useMemo = (...args) => React.useMemo(...args);
export const useRef = (...args) => React.useRef(...args);

export const API_BASE = "/api/plugins/auto-organizer";

export async function apiCall(endpoint, options = {}) {
  const url = API_BASE + endpoint;
  const sdk = (typeof window !== "undefined" && window.__HERMES_PLUGIN_SDK__) || SDK;
  if (sdk && typeof sdk.fetchJSON === "function") {
    const mergedHeaders = Object.assign(
      { "Content-Type": "application/json" },
      (options && options.headers) || {}
    );
    return await sdk.fetchJSON(url, Object.assign({}, options, { headers: mergedHeaders }));
  }

  const token = typeof window !== "undefined" ? window.__HERMES_SESSION_TOKEN__ : null;
  const baseHeaders = { "Content-Type": "application/json" };
  if (token) {
    baseHeaders["X-Hermes-Session-Token"] = token;
    baseHeaders["Authorization"] = "Bearer " + token;
  }
  const mergedHeaders = Object.assign(baseHeaders, (options && options.headers) || {});
  const fetchFn = (sdk && sdk.authedFetch) || window.fetch;
  const res = await fetchFn(url, Object.assign({}, options, { headers: mergedHeaders }));
  if (!res.ok) {
    let detail = await res.text();
    try {
      const parsed = JSON.parse(detail);
      detail = parsed.detail || parsed.error || detail;
    } catch (_) {
      // keep raw text
    }
    throw new Error(detail || `HTTP ${res.status}`);
  }
  return await res.json();
}

export function formatBytes(bytes) {
  const n = Number(bytes || 0);
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  if (n < 1024 * 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(2)} MB`;
  return `${(n / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

export function CopyPathButton({ path, label = "📋" }) {
  const [copied, setCopied] = useState(false);

  const handleCopy = (e) => {
    e.stopPropagation();
    if (!path) return;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(path).catch(() => {});
    }
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <span className="kiss-copy-wrap">
      <button
        type="button"
        className="kiss-btn-ghost kiss-btn-xs"
        onClick={handleCopy}
        aria-label="Dateipfad in die Zwischenablage kopieren"
        title={`Pfad kopieren: ${path}`}
      >
        {copied ? "✓ Kopiert!" : label}
      </button>
      <span className="kiss-sr-only" aria-live="polite">
        {copied ? `Pfad kopiert: ${path}` : ""}
      </span>
    </span>
  );
}
