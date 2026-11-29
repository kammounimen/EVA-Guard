import React, { useCallback, useEffect, useState } from "react";
import { Play, RefreshCw, Shield, Sparkles } from "lucide-react";
import TelemetryChart from "./components/TelemetryChart.jsx";
import AgentTrace from "./components/AgentTrace.jsx";

const API_BASE = "";

export default function App() {
  const [health, setHealth] = useState(null);
  const [runs, setRuns] = useState([]);
  const [examples, setExamples] = useState([]);
  const [selectedRun, setSelectedRun] = useState("");
  const [runData, setRunData] = useState(null);
  const [selectedTimestamp, setSelectedTimestamp] = useState("");
  const [windowS, setWindowS] = useState(60);
  const [useLlm, setUseLlm] = useState(false);
  const [analysis, setAnalysis] = useState(null);
  const [loadingRun, setLoadingRun] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    async function boot() {
      try {
        const [hRes, rRes, eRes] = await Promise.all([
          fetch(`${API_BASE}/api/health`),
          fetch(`${API_BASE}/api/runs`),
          fetch(`${API_BASE}/api/examples`),
        ]);
        const h = await hRes.json();
        const r = await rRes.json();
        const e = await eRes.json();
        setHealth(h);
        setUseLlm(Boolean(h.llm_configured));
        setRuns(Array.isArray(r) ? r : []);
        setExamples(Array.isArray(e) ? e : []);
        if (Array.isArray(r) && r.length > 0) {
          const preferred = r.find((x) => x.name.includes("dos_p2p_high")) || r[0];
          setSelectedRun(preferred.name);
        }
      } catch (err) {
        setError(`Impossible de joindre l'API backend (${err.message}). Démarrez FastAPI sur le port 8000.`);
      }
    }
    boot();
  }, []);

  const loadRun = useCallback(async (runName) => {
    if (!runName) return;
    setLoadingRun(true);
    setError("");
    try {
      const res = await fetch(`${API_BASE}/api/runs/${encodeURIComponent(runName)}/series`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      setRunData(data);
      const anomaly = data.series?.find((row) => row.ml_prediction !== "normal");
      const target = anomaly || data.series?.[Math.floor((data.series?.length || 1) / 2)];
      setSelectedTimestamp(target ? target.timestamp : "");
      setAnalysis(null);
    } catch (err) {
      setError(`Erreur de chargement du run ${runName} : ${err.message}`);
    } finally {
      setLoadingRun(false);
    }
  }, []);

  useEffect(() => {
    if (selectedRun) loadRun(selectedRun);
  }, [selectedRun, loadRun]);

  const runAnalysis = async ({ runName, timestamp, sample }) => {
    setAnalyzing(true);
    setError("");
    try {
      const payload = sample
        ? { sample, window_s: Number(windowS) || 60, use_llm: useLlm }
        : { run_name: runName, timestamp, window_s: Number(windowS) || 60, use_llm: useLlm };
      const res = await fetch(`${API_BASE}/api/analyze`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail || `HTTP ${res.status}`);
      }
      setAnalysis(await res.json());
    } catch (err) {
      setError(`Échec de l'analyse : ${err.message}`);
    } finally {
      setAnalyzing(false);
    }
  };

  const series = runData?.series || [];
  const baseline = runData?.baseline || {};
  const mlCounts = runData?.summary?.ml_counts || {};

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-icon">
            <Shield size={22} />
          </div>
          <div>
            <h1>EVA-Guard · Console SOC Ethereum</h1>
            <p>Détection ML · Interprétation RAG/LLM · Corrélation multi-source · Confirmation traçable</p>
          </div>
        </div>
        <div className="status-pills">
          <span className={`pill ${health?.status === "ok" ? "ok" : "warn"}`}>
            API {health?.status === "ok" ? "connectée" : "hors ligne"}
          </span>
          <span className={`pill ${health?.chroma_db_present ? "ok" : "warn"}`}>
            RAG ChromaDB {health?.chroma_db_present ? "prêt" : "absent"}
          </span>
          <span className={`pill ${health?.llm_configured ? "info" : "warn"}`}>
            Groq LLM {health?.llm_configured ? "configuré" : "mode repli RAG"}
          </span>
          <a
            href={health?.mlflow_ui_url || "http://127.0.0.1:5000"}
            target="_blank"
            rel="noreferrer"
            className={`pill ${health?.mlflow_db_present ? "ok" : "warn"}`}
            style={{ textDecoration: "none", cursor: "pointer" }}
            title="Ouvrir le serveur de tracking MLflow (métriques et modèles)"
          >
            📊 MLflow UI {health?.mlflow_db_present ? "prêt (:5000)" : "non initialisé"}
          </a>
        </div>
      </header>

      {error && <div className="error-banner">{error}</div>}

      <section className="toolbar">
        <div className="control-group">
          <label htmlFor="run-select">Run expérimental (data/raw)</label>
          <select
            id="run-select"
            value={selectedRun}
            onChange={(e) => setSelectedRun(e.target.value)}
            disabled={loadingRun}
          >
            {runs.map((r) => (
              <option key={r.name} value={r.name}>
                {r.name} ({r.n_rows ?? "?"} pts)
              </option>
            ))}
          </select>
        </div>

        <div className="control-group" style={{ minWidth: "180px" }}>
          <label htmlFor="ts-select">Horodatage inspecté</label>
          <select
            id="ts-select"
            value={selectedTimestamp}
            onChange={(e) => setSelectedTimestamp(e.target.value)}
            disabled={!series.length}
          >
            {series.map((row) => (
              <option key={row.timestamp} value={row.timestamp}>
                {row.timestamp.slice(11, 19)} ({row.ml_prediction})
              </option>
            ))}
          </select>
        </div>

        <div className="control-group" style={{ minWidth: "110px" }}>
          <label htmlFor="win-input">Fenêtre (±s)</label>
          <input
            id="win-input"
            type="number"
            min={10}
            max={300}
            value={windowS}
            onChange={(e) => setWindowS(e.target.value)}
          />
        </div>

        <label className="toggle-chip" title="Utiliser Groq LLM (nécessite GROQ_API_KEY)">
          <input
            type="checkbox"
            checked={useLlm}
            onChange={(e) => setUseLlm(e.target.checked)}
          />
          <Sparkles size={14} color="#a78bfa" />
          LLM Groq
        </label>

        <button
          className="btn primary"
          disabled={!selectedRun || !selectedTimestamp || analyzing}
          onClick={() => runAnalysis({ runName: selectedRun, timestamp: selectedTimestamp })}
        >
          {analyzing ? <RefreshCw size={15} className="spin" /> : <Play size={15} />}
          Analyser cet instant
        </button>

        <div className="example-bar">
          {examples.map((ex) => (
            <button
              key={ex.id}
              className="btn"
              disabled={analyzing}
              onClick={() => runAnalysis({ sample: ex.sample })}
              title="Exécuter le pipeline sur cet exemple de ml/evaluation/exemples_detection.json"
            >
              {ex.detector_hint?.toUpperCase()}
            </button>
          ))}
        </div>
      </section>

      <section className="kpi-grid">
        <div
          className={`kpi-card ${
            analysis?.status === "CONFIRMEE"
              ? "danger"
              : analysis?.status === "INDETERMINEE"
              ? "warn"
              : analysis?.status === "NON_CONFIRMEE" || analysis?.status === "NORMAL"
              ? "ok"
              : ""
          }`}
        >
          <div className="kpi-label">Décision finale</div>
          <div className="kpi-value">
            {analysis ? analysis.status : "En attente"}
          </div>
          <div className="kpi-sub">
            {analysis
              ? `${analysis.attack_type || "NORMAL"} · ${analysis.substatus || "—"}`
              : "Lancez une analyse sur un point ou exemple"}
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Détection ML sur le run</div>
          <div className="kpi-value">{series.length} mesures</div>
          <div className="kpi-sub">
            {Object.entries(mlCounts)
              .map(([k, v]) => `${k}: ${v}`)
              .join(" · ") || "—"}
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Surfaces en dérive</div>
          <div className="kpi-value">
            {analysis?.correlation?.surfaces_drifting?.length
              ? analysis.correlation.surfaces_drifting.join(" + ")
              : "—"}
          </div>
          <div className="kpi-sub">
            {analysis?.confirmation?.triggered_families?.length
              ? `${analysis.confirmation.triggered_families.length} famille(s) déclenchée(s)`
              : "Aucune famille active"}
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Confiance & Gravité</div>
          <div className="kpi-value">
            {analysis?.confidence !== undefined
              ? `${Math.round(analysis.confidence * 100)}%`
              : "—"}
          </div>
          <div className="kpi-sub">
            {analysis?.severity ? `Gravité : ${analysis.severity}` : "Calibration déterministe"}
          </div>
        </div>
      </section>

      <main className="sections-stack">
        <section className="panel">
          <div className="panel-header">
            <h2 className="panel-title">Télémétrie multi-source ({selectedRun || "—"})</h2>
            <span className="timeline-hint">
              Lignes pointillées = baseline · Barres verticales = alertes ML
            </span>
          </div>

          <div className="charts-grid">
            <TelemetryChart
              title="P2P — Débit & Connexions TCP"
              series={series}
              baseline={baseline}
              selectedTimestamp={selectedTimestamp}
              onSelectTimestamp={(ts) => {
                setSelectedTimestamp(ts);
                runAnalysis({ runName: selectedRun, timestamp: ts });
              }}
              metrics={[
                { key: "p2p_in_kbps", label: "in kbps", color: "#38bdf8" },
                { key: "p2p_tcp_established", label: "tcp est.", color: "#f87171" },
              ]}
            />
            <TelemetryChart
              title="P2P — Composition des pairs"
              series={series}
              baseline={baseline}
              selectedTimestamp={selectedTimestamp}
              onSelectTimestamp={(ts) => {
                setSelectedTimestamp(ts);
                runAnalysis({ runName: selectedRun, timestamp: ts });
              }}
              metrics={[
                { key: "p2p_n_peers", label: "peers", color: "#34d399" },
                { key: "p2p_n_outbound", label: "outbound", color: "#fbbf24" },
                { key: "p2p_n_inbound", label: "inbound", color: "#a78bfa" },
              ]}
            />
            <TelemetryChart
              title="Système — Descripteurs, RAM & CPU"
              series={series}
              baseline={baseline}
              selectedTimestamp={selectedTimestamp}
              onSelectTimestamp={(ts) => {
                setSelectedTimestamp(ts);
                runAnalysis({ runName: selectedRun, timestamp: ts });
              }}
              metrics={[
                { key: "host_fds_geth", label: "fds", color: "#fb923c" },
                { key: "host_rss_geth_mb", label: "RSS MB", color: "#38bdf8" },
                { key: "host_cpu_geth", label: "CPU %", color: "#f472b6" },
              ]}
            />
            <TelemetryChart
              title="RPC & Synchronisation"
              series={series}
              baseline={baseline}
              selectedTimestamp={selectedTimestamp}
              onSelectTimestamp={(ts) => {
                setSelectedTimestamp(ts);
                runAnalysis({ runName: selectedRun, timestamp: ts });
              }}
              metrics={[
                { key: "api_lat_blocknumber_ms", label: "lat ms", color: "#fbbf24" },
                { key: "p2p_sync_lag", label: "sync lag", color: "#a78bfa" },
              ]}
            />
          </div>
        </section>

        <AgentTrace result={analysis} loading={analyzing} />
      </main>
    </div>
  );
}
