/**
 * Program Area 1: File Organization (1-Page KISS Flow).
 * Zone 1: Folder Picker + 1-Switch Control (Manual Review <-> Auto-Sort)
 * Zone 1B: Human-Readable Per-Drive Live Sorting Concept Summary
 * Zone 2: Mandatory Pre-Sort KISS Structure Logic Check
 * Zone 3: Expandable File-Level Plan (Full Host Paths + Checkboxes + Pinning)
 * Zone 4: Post-Run Evaluation & 1-Click Rollback + Sticky Bottom Action Bar
 */

import { h, Fragment, useState, useEffect, useCallback, useMemo, apiCall, formatBytes } from "../sdk.js";
import { GlobalConceptPanel } from "../components/GlobalConceptPanel.jsx";
import { StructureIntentGatePanel } from "../components/StructureIntentGatePanel.jsx";
import { BackgroundAnalyzerBar } from "../components/BackgroundAnalyzerBar.jsx";
import { LearningMemoryPanel } from "../components/LearningMemoryPanel.jsx";
import { DriveConceptCard } from "../components/DriveConceptCard.jsx";
import { LogicCheckBanner } from "../components/LogicCheckBanner.jsx";
import { ExpandablePlanTree } from "../components/ExpandablePlanTree.jsx";
import { RunEvaluationBar } from "../components/RunEvaluationBar.jsx";

export function OrganizerView({ onNotice }) {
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
  const [selectedIds, setSelectedIds] = useState(new Set());
  const [customTargets, setCustomTargets] = useState({});

  const loadSystemConcept = useCallback(async () => {
    setLoadingConcept(true);
    try {
      const [auditRes, learnRes, anRes] = await Promise.all([
        apiCall("/organizer/intent-audit"),
        apiCall("/organizer/learning").catch(() => null),
        apiCall("/organizer/analyzer/status").catch(() => null),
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

  // Load holistic dynamic system map + Gate-1 intent audit + learning state on mount
  useEffect(() => {
    loadSystemConcept();
    apiCall("/system/overview")
      .then((res) => {
        const list = (res && res.mounts) || [];
        const usable = list.filter((m) => m.accessible && m.is_writable);
        setMounts(usable);
      })
      .catch(() => {});
  }, []);

  // Gentle 6s status poll while background FileDossier analyzer is actively running
  useEffect(() => {
    if (!analyzerStatus || analyzerStatus.state !== "running") return undefined;
    const qs = hostPath ? `?host_path=${encodeURIComponent(hostPath)}` : "";
    const timer = setInterval(() => {
      apiCall(`/organizer/analyzer/status${qs}`)
        .then((res) => {
          if (res && res.analyzer) setAnalyzerStatus(res.analyzer);
        })
        .catch(() => {});
    }, 6000);
    return () => clearInterval(timer);
  }, [analyzerStatus && analyzerStatus.state, hostPath]);

  const loadBatches = useCallback(async (pathToLoad) => {
    try {
      const qs = pathToLoad ? `?root_host_path=${encodeURIComponent(pathToLoad)}` : "";
      const res = await apiCall(`/organizer/batches${qs}`);
      setBatches((res && res.batches) || []);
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

      // Initialize per-file checkboxes from default selection (Unclear = false!)
      const defaults = new Set();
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
            gtd_filter: activeGtd === "all" ? null : activeGtd,
          }),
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
          user_note_de: userNoteDe,
        }),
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
        body: JSON.stringify({ unlocked }),
      });
      if (res && res.intent_audit) setIntentAudit(res.intent_audit);
      onNotice(
        unlocked
          ? "✅ Sortier-Gate mit abgeleiteten Standard-Intents freigeschaltet."
          : "🔒 Strenges Struktur-Gate wieder aktiviert."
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
        body: JSON.stringify(payload),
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
          ...feedbackPayload,
        }),
      });
      if (res && res.learning_overview) setLearningOverview(res.learning_overview);
      if (res && res.manifest) {
        await applyManifestResponse({
          manifest: res.manifest,
          markdown: res.markdown,
          learning_overview: res.learning_overview,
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
        body: JSON.stringify({ host_path: driveHostPath, role: newRole }),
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
        body: JSON.stringify({ issue_key: issueKey }),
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
          max_files: 10,
        }),
      });
      await applyManifestResponse(res);
      const errNote = res.error_count > 0 ? ` (${res.error_count} Fehler)` : "";
      onNotice(
        `🤖 Hermes-KI-Medienprüfung abgeschlossen: ${res.inspected_count} Datei(en) analysiert` +
          (res.cached_count > 0 ? ` (${res.cached_count} aus SHA-256-Cache)` : "") +
          `${errNote}.`
      );
    } catch (err) {
      onNotice(`KI-Medienprüfung fehlgeschlagen: ${err.message}`, true);
    } finally {
      setInspectingMedia(false);
    }
  };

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
  const discoveredDrives = (systemMap && systemMap.drives) || [];
  const dumpzoneDrives = discoveredDrives.filter((d) => d.role === "dumpzone");
  const targetDrives = discoveredDrives.filter((d) => d.role === "target_drive");
  const activeModels = (systemMap && systemMap.active_hermes_models && systemMap.active_hermes_models.slots) || {};

  return (
    <Fragment>
      {/* ZONE 0: Dynamic Multi-Drive Global Organization Concept (Always in Context) */}
      <GlobalConceptPanel
        systemMap={systemMap}
        loading={loadingConcept}
        onRefresh={loadSystemConcept}
        onChangeDriveRole={handleChangeDriveRole}
        onIgnoreGlobalIssue={handleIgnoreGlobalIssue}
        onSelectDrive={(drvPath) => {
          setHostPath(drvPath);
          setAppliedFixKeys([]);
          evaluatePath(drvPath, [], granularity, gtdFilter);
        }}
      />

      {/* GATE 1: Question Existing Structure & Clarify User Intent BEFORE Sorting */}
      <StructureIntentGatePanel
        intentAudit={intentAudit}
        onAnswerQuestion={handleAnswerIntentQuestion}
        onToggleUnlockGate={handleToggleUnlockGate}
      />

      {/* PARALLEL BACKGROUND PROCESS: Understand-First FileDossier & GTD Pre-Labeling */}
      <BackgroundAnalyzerBar
        analyzerStatus={analyzerStatus}
        hostPath={hostPath}
        gtdFilter={gtdFilter}
        onChangeGtdFilter={(nextGtd) => {
          setGtdFilter(nextGtd);
          if (manifest) evaluatePath(manifest.root_host_path, appliedFixKeys, granularity, nextGtd);
        }}
        onControlAnalyzer={handleControlAnalyzer}
        busyControl={busyAnalyzer}
      />

      {/* CONTINUOUS LEARNING MEMORY: Transparent Rules, Blocks & Feedback */}
      <LearningMemoryPanel
        learningOverview={learningOverview}
        onDeleteRule={handleDeleteLearnedRule}
        onDeleteFeedback={handleDeleteFeedbackEvent}
      />

      {/* ZONE 1: Folder Picker, 2-Stage Granularity Cascade & 1-Switch Control */}
      <section className="kiss-card" aria-label="Arbeitsordner und Modus wählen">
        <div className="kiss-section-label">2 · Arbeitsordner (Host-Pfad), Sortier-Stufe & Modus wählen</div>

        {dumpzoneDrives.length > 0 && (
          <div className="kiss-row">
            <span style={{ fontSize: "0.74rem", fontWeight: 700, color: "#fde047" }}>📥 Eingangs-Dumpzones leeren:</span>
            {dumpzoneDrives.map((d) => (
              <button
                key={d.host_path}
                type="button"
                className={`kiss-pill ${hostPath === d.host_path ? "active" : ""}`}
                onClick={() => {
                  setHostPath(d.host_path);
                  setAppliedFixKeys([]);
                  evaluatePath(d.host_path, [], granularity);
                }}
              >
                📥 {d.label}
              </button>
            ))}
          </div>
        )}

        {targetDrives.length > 0 ? (
          <div className="kiss-row">
            <span style={{ fontSize: "0.74rem", fontWeight: 700, color: "#7dd3fc" }}>🗄️ Ziel-Laufwerke fein-sortieren:</span>
            {targetDrives.map((d) => (
              <button
                key={d.host_path}
                type="button"
                className={`kiss-pill ${hostPath === d.host_path ? "active" : ""}`}
                onClick={() => {
                  setHostPath(d.host_path);
                  setAppliedFixKeys([]);
                  evaluatePath(d.host_path, [], granularity);
                }}
              >
                🗄️ {d.label}
              </button>
            ))}
          </div>
        ) : (
          mounts.length > 0 && (
            <div className="kiss-row">
              {mounts.slice(0, 8).map((m) => (
                <button
                  key={m.host_path}
                  type="button"
                  className={`kiss-pill ${hostPath === m.host_path ? "active" : ""}`}
                  onClick={() => {
                    setHostPath(m.host_path);
                    setAppliedFixKeys([]);
                    evaluatePath(m.host_path, [], granularity);
                  }}
                >
                  📂 {m.label}
                </button>
              ))}
            </div>
          )
        )}

        {/* 2-Stage Granularity Cascade Toggle */}
        <div className="kiss-row" role="group" aria-label="Sortier-Stufe wählen">
          <span style={{ fontSize: "0.74rem", fontWeight: 700, color: "#94a3b8" }}>Sortier-Tiefe:</span>
          <button
            type="button"
            className={`kiss-btn kiss-btn-xs ${granularity === "stage_1_coarse" ? "kiss-btn-primary" : ""}`}
            onClick={() => {
              setGranularity("stage_1_coarse");
              if (manifest) evaluatePath(manifest.root_host_path, appliedFixKeys, "stage_1_coarse");
            }}
          >
            📦 Stufe 1: Erst grob (Ebene-1-Hauptordner)
          </button>
          <button
            type="button"
            className={`kiss-btn kiss-btn-xs ${granularity === "stage_2_fine" ? "kiss-btn-primary" : ""}`}
            onClick={() => {
              setGranularity("stage_2_fine");
              if (manifest) evaluatePath(manifest.root_host_path, appliedFixKeys, "stage_2_fine");
            }}
          >
            🎯 Stufe 2: Fein (bis Unterordner)
          </button>
        </div>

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
            onClick={() => evaluatePath(hostPath, appliedFixKeys, granularity)}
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
          onInspectMedia={handleInspectMedia}
          inspectingMedia={inspectingMedia}
          activeModels={activeModels}
          onSubmitFeedback={handleSubmitFeedback}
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
