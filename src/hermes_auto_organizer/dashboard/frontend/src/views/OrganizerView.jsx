/**
 * Program Area 1: File Organization (1-Page KISS Flow).
 * Zone 1: Folder Picker + 1-Switch Control (Manual Review <-> Auto-Sort)
 * Zone 1B: Human-Readable Per-Drive Live Sorting Concept Summary
 * Zone 2: Mandatory Pre-Sort KISS Structure Logic Check
 * Zone 3: Expandable File-Level Plan (Full Host Paths + Checkboxes + Pinning)
 * Zone 4: Post-Run Evaluation & 1-Click Rollback + Sticky Bottom Action Bar
 */

import { h, Fragment, useState, useEffect, useCallback, useMemo, apiCall, formatBytes } from "../sdk.js";
import { DriveConceptCard } from "../components/DriveConceptCard.jsx";
import { LogicCheckBanner } from "../components/LogicCheckBanner.jsx";
import { ExpandablePlanTree } from "../components/ExpandablePlanTree.jsx";
import { RunEvaluationBar } from "../components/RunEvaluationBar.jsx";

export function OrganizerView({ onNotice }) {
  const [mounts, setMounts] = useState([]);
  const [hostPath, setHostPath] = useState("");
  const [loading, setLoading] = useState(false);
  const [executing, setExecuting] = useState(false);
  const [busyRollbackId, setBusyRollbackId] = useState(null);

  const [manifest, setManifest] = useState(null);
  const [markdownExport, setMarkdownExport] = useState("");
  const [trustRecord, setTrustRecord] = useState(null);
  const [lastEvaluation, setLastEvaluation] = useState(null);
  const [batches, setBatches] = useState([]);

  const [appliedFixKeys, setAppliedFixKeys] = useState([]);
  const [selectedIds, setSelectedIds] = useState(new Set());
  const [customTargets, setCustomTargets] = useState({});

  // Load real mounted drives from /system/overview (Zero hardcoded fake counts!)
  useEffect(() => {
    apiCall("/system/overview")
      .then((res) => {
        const list = (res && res.mounts) || [];
        const usable = list.filter((m) => m.accessible && m.is_writable);
        setMounts(usable);
        if (!hostPath && usable.length > 0) {
          setHostPath(usable[0].host_path);
        }
      })
      .catch((err) => onNotice(`Mounts konnten nicht geladen werden: ${err.message}`, true));
  }, []);

  const loadBatches = useCallback(async (pathToLoad) => {
    try {
      const qs = pathToLoad ? `?root_host_path=${encodeURIComponent(pathToLoad)}` : "";
      const res = await apiCall(`/organizer/batches${qs}`);
      setBatches((res && res.batches) || []);
    } catch (_) {
      setBatches([]);
    }
  }, []);

  const evaluatePath = useCallback(async (targetPath, fixKeys = []) => {
    const clean = (targetPath || "").trim();
    if (!clean) {
      onNotice("Bitte zuerst einen Host-Ordnerpfad auswählen oder eingeben.", true);
      return;
    }
    setLoading(true);
    try {
      const res = await apiCall("/organizer/evaluate", {
        method: "POST",
        body: JSON.stringify({ host_path: clean, apply_logic_fixes: fixKeys }),
      });
      const m = res.manifest;
      setManifest(m);
      setMarkdownExport(res.markdown || "");
      setTrustRecord(res.trust_record || null);
      setCustomTargets({});

      // Initialize per-file checkboxes from default selection (Unclear = false!)
      const defaults = new Set();
      (m.groups || []).forEach((g) => {
        (g.actions || []).forEach((a) => {
          if (a.selected_by_default) defaults.add(a.action_id);
        });
      });
      setSelectedIds(defaults);
      await loadBatches(m.root_host_path);
    } catch (err) {
      onNotice(`Evaluierung fehlgeschlagen: ${err.message}`, true);
    } finally {
      setLoading(false);
    }
  }, [loadBatches, onNotice]);

  const handleToggleApplyFix = (issueKey) => {
    const next = appliedFixKeys.includes(issueKey)
      ? appliedFixKeys.filter((k) => k !== issueKey)
      : [...appliedFixKeys, issueKey];
    setAppliedFixKeys(next);
    if (manifest) evaluatePath(manifest.root_host_path, next);
  };

  const handleIgnoreIssue = async (issueKey) => {
    if (!manifest) return;
    try {
      await apiCall("/organizer/logic-issues/ignore", {
        method: "POST",
        body: JSON.stringify({ root_host_path: manifest.root_host_path, issue_key: issueKey }),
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
        body: JSON.stringify({ root_host_path: manifest.root_host_path, confirmed }),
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
        body: JSON.stringify({ root_host_path: manifest.root_host_path, path: fileHostPath, pinned }),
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
        body: JSON.stringify({ root_host_path: manifest.root_host_path, mode }),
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
    const next = new Set();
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
          custom_targets: customTargets,
        }),
      });
      setLastEvaluation(res.evaluation || null);
      if (res.evaluation && res.evaluation.trust_record) {
        setTrustRecord(res.evaluation.trust_record);
      }
      onNotice(
        `Ausführung abgeschlossen: ${res.executed_count} Datei(en) SHA-256-verifiziert verschoben` +
          (res.failed_count > 0 ? ` (${res.failed_count} Fehler)` : ".")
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
        body: JSON.stringify({ batch_id: batchId }),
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
    a.download = `sortierplan-${(manifest && manifest.manifest_id.slice(0, 8)) || "export"}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const canAutoSort = Boolean(trustRecord && trustRecord.can_enable_auto_sort);
  const currentMode = (trustRecord && trustRecord.mode) || "manual_review";

  return (
    <Fragment>
      {/* ZONE 1: Folder Picker & 1-Switch Control */}
      <section className="kiss-card" aria-label="Arbeitsordner und Modus wählen">
        <div className="kiss-section-label">1 · Arbeitsordner (Host-Pfad) & Modus wählen</div>

        {mounts.length > 0 && (
          <div className="kiss-row">
            {mounts.slice(0, 8).map((m) => (
              <button
                key={m.host_path}
                type="button"
                className={`kiss-pill ${hostPath === m.host_path ? "active" : ""}`}
                onClick={() => {
                  setHostPath(m.host_path);
                  setAppliedFixKeys([]);
                  evaluatePath(m.host_path, []);
                }}
              >
                📂 {m.label}
              </button>
            ))}
          </div>
        )}

        <div className="kiss-row">
          <input
            type="text"
            className="kiss-input kiss-input-grow"
            value={hostPath}
            onChange={(e) => setHostPath(e.target.value)}
            placeholder="/media/work-data oder /home/mb/Downloads"
            aria-label="Host-Ordnerpfad"
          />
          <button
            type="button"
            className="kiss-btn kiss-btn-primary"
            disabled={loading}
            onClick={() => evaluatePath(hostPath, appliedFixKeys)}
          >
            {loading ? "Lese Baum ein…" : "🔍 Baum einlesen & Logik prüfen"}
          </button>
        </div>

        {manifest && (
          <div className="kiss-row" style={{ justifyContent: "space-between" }}>
            <div className="kiss-stats-strip">
              <span>📂 <strong>{manifest.profile_summary.subdirs_count}</strong> Unterordner</span>
              <span>📄 <strong>{manifest.profile_summary.loose_root_files_count}</strong> lose Top-Dateien</span>
              <span>✅ <strong>{manifest.counts.high_confidence_count}</strong> Sicher ≥90%</span>
              <span>❓ <strong>{manifest.counts.unclear_count}</strong> Unklar</span>
              <span>🏔️ Max. Tiefe: <strong>{manifest.profile_summary.max_depth}</strong></span>
            </div>

            {/* Simplified 1-Switch Autonomy Control */}
            <div className="kiss-row" role="group" aria-label="Workflow-Modus">
              <button
                type="button"
                className={`kiss-btn kiss-btn-xs ${currentMode === "manual_review" ? "kiss-btn-primary" : ""}`}
                onClick={() => handleSwitchMode("manual_review")}
              >
                👁️ Manuell prüfen
              </button>
              <button
                type="button"
                className={`kiss-btn kiss-btn-xs ${currentMode === "auto_sort" ? "kiss-btn-success" : ""}`}
                disabled={!canAutoSort}
                title={canAutoSort ? "Eindeutige Treffer ≥90% automatisch einsortieren" : (trustRecord && trustRecord.auto_sort_lock_reason_de)}
                onClick={() => handleSwitchMode("auto_sort")}
              >
                {canAutoSort ? "⚡ Auto-Sort (≥90%)" : "🔒 Auto-Sort (erst nach Lauf #1)"}
              </button>
            </div>
          </div>
        )}
      </section>

      {/* ZONE 1B: Human-Readable Per-Drive Live Sorting Concept */}
      {manifest && (
        <DriveConceptCard
          concept={manifest.concept_summary}
          trustRecord={trustRecord}
          pinnedPaths={manifest.pinned_paths}
          onConfirmConcept={handleConfirmConcept}
          onUnpinPath={(p) => handlePinFile(p, false)}
        />
      )}

      {/* ZONE 2: Mandatory Pre-Sort KISS Logic Check */}
      {manifest && (
        <LogicCheckBanner
          issues={manifest.logic_issues}
          appliedFixKeys={appliedFixKeys}
          onToggleApplyFix={handleToggleApplyFix}
          onIgnoreIssue={handleIgnoreIssue}
        />
      )}

      {/* ZONE 3: Expandable Transparent Sorting Plan */}
      {manifest && (
        <ExpandablePlanTree
          key={manifest.manifest_id}
          manifest={manifest}
          selectedIds={selectedIds}
          onToggleFile={handleToggleFile}
          onToggleGroup={handleToggleGroup}
          onSelectPreset={handleSelectPreset}
          onPinFile={(p) => handlePinFile(p, true)}
          customTargets={customTargets}
          onSetCustomTarget={(aid, dir) => setCustomTargets((prev) => ({ ...prev, [aid]: dir }))}
        />
      )}

      {/* ZONE 4: Post-Run Evaluation & 1-Click Rollback */}
      {(manifest || batches.length > 0) && (
        <RunEvaluationBar
          trustRecord={trustRecord}
          lastEvaluation={lastEvaluation}
          batches={batches}
          onRollback={handleRollback}
          busyRollbackId={busyRollbackId}
        />
      )}

      {/* Sticky Bottom Action Bar */}
      {manifest && (
        <div className="kiss-sticky-bar" role="region" aria-label="Aktionsleiste">
          <div style={{ fontSize: "0.86rem" }}>
            <strong>Bereit: {selectionStats.count} Datei(en) verschieben</strong>{" "}
            <span style={{ color: "#94a3b8" }}>
              ({formatBytes(selectionStats.bytes)} · {selectionStats.untouched} bleiben unberührt)
            </span>
            {selectionStats.syncCount > 0 && (
              <span className="kiss-badge kiss-badge-yellow" style={{ marginLeft: "0.5rem" }}>
                ☁️ {selectionStats.syncCount} in Sync/Mirror-Ordner
              </span>
            )}
          </div>
          <div className="kiss-row">
            <button type="button" className="kiss-btn kiss-btn-xs" onClick={handleDownloadMarkdown}>
              📄 Plan als Markdown
            </button>
            <button
              type="button"
              className="kiss-btn kiss-btn-success"
              disabled={executing || selectionStats.count === 0}
              onClick={handleExecute}
            >
              {executing
                ? "Führe sicher aus (SHA-256)…"
                : `▶ Jetzt ${selectionStats.count} ausgewählte Aktion(en) ausführen`}
            </button>
          </div>
        </div>
      )}
    </Fragment>
  );
}
