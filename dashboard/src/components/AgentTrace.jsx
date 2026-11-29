import React from "react";
import {
  Activity,
  BookOpen,
  CheckCircle2,
  Cpu,
  FileText,
  GitCompare,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import WaterfallTrace from "./WaterfallTrace.jsx";

function statusClass(status) {
  if (status === "CONFIRMEE") return "danger";
  if (status === "INDETERMINEE") return "warn";
  if (status === "NON_CONFIRMEE" || status === "NORMAL") return "ok";
  return "info";
}

function parseRagSource(raw) {
  const parts = String(raw).split(":");
  const role = parts[0]?.trim() || "rag";
  const rest = parts.slice(1).join(":").trim();
  const [doc, section] = rest.split("|").map((s) => s.trim());
  const shortDoc = (doc || "").replace(/^\d+_/, "").replace(/\.md$/, "");
  const shortSec = section && section.length > 36 ? `${section.slice(0, 36)}…` : section;
  return { role, label: shortSec ? `${shortDoc} · ${shortSec}` : shortDoc || rest, full: raw };
}

export default function AgentTrace({ result, loading }) {
  if (loading) {
    return (
      <section className="panel">
        <div className="panel-header">
          <h2 className="panel-title">
            <Cpu size={18} color="#38bdf8" /> Pipeline multi-agents en cours...
          </h2>
          <span className="pill info">Analyse séquentielle</span>
        </div>
        <p style={{ color: "#8fa1bf", fontSize: "0.85rem", margin: 0 }}>
          Exécution : Détection ML → Interprétation RAG/LLM → Corrélation ±60s → Confirmation → Restitution KB08.
        </p>
      </section>
    );
  }

  if (!result) {
    return (
      <section className="panel">
        <div className="panel-header">
          <h2 className="panel-title">
            <Cpu size={18} color="#38bdf8" /> Décision &amp; Trace des Agents
          </h2>
          <span className="pill">En attente</span>
        </div>
        <p style={{ color: "#8fa1bf", fontSize: "0.85rem", margin: 0 }}>
          Cliquez sur un point des graphiques ci-dessus ou sur « Analyser cet instant » pour afficher l’exécution complète des 5 agents.
        </p>
      </section>
    );
  }

  if (result.status === "NORMAL") {
    const det = result.detection || {};
    return (
      <section className="panel">
        <div className="panel-header">
          <h2 className="panel-title">
            <CheckCircle2 size={18} color="#34d399" /> Décision &amp; Trace des Agents
          </h2>
          <span className="pill ok">NORMAL — Aucune anomalie</span>
        </div>
        <p className="agent-body" style={{ marginTop: 0 }}>{result.message}</p>
        <div className="tag-row">
          <span className="tag">Horodatage : {det.timestamp || "n/a"}</span>
          <span className="tag">Méthode : {det.methode || "random_forest"}</span>
          <span className="tag">Score ML : {det.score ?? 0}</span>
        </div>
        <WaterfallTrace telemetry={result.telemetry} ragEval={result.rag_eval} />
      </section>
    );
  }

  const ml = result.ml_alert || {};
  const interp = result.interpretation || {};
  const corr = result.correlation || {};
  const conf = result.confirmation || {};
  const families = corr.families_triggered || {};
  const scorePct = Math.round(Math.min(1, Math.max(0, Number(ml.anomaly_score || 0))) * 100);
  const sources = Array.isArray(interp.sources_used) ? interp.sources_used.map(parseRagSource) : [];

  return (
    <section className="panel">
      <div className="panel-header">
        <h2 className="panel-title">
          <ShieldAlert size={19} color="#38bdf8" /> Décision &amp; Trace des Agents
        </h2>
        <span className={`pill ${statusClass(result.status)}`}>
          {result.status} ({result.substatus})
        </span>
      </div>

      {/* Barre de flux des 5 agents */}
      <div className="pipeline-stepper">
        <div className="step-node">
          <span className="step-num">1</span>
          <div className="step-meta">
            <div className="step-label">Détection ML</div>
            <div className="step-sub">{ml.predicted_attack} · {scorePct}%</div>
          </div>
        </div>
        <div className="step-node">
          <span className="step-num">2</span>
          <div className="step-meta">
            <div className="step-label">Interprétation</div>
            <div className="step-sub">{interp.hypothesis || "n/a"} · {sources.length} sources</div>
          </div>
        </div>
        <div className="step-node">
          <span className="step-num">3</span>
          <div className="step-meta">
            <div className="step-label">Corrélation</div>
            <div className="step-sub">{(corr.surfaces_drifting || []).join(" + ") || "aucune"} · {corr.n_measures ?? 0} pts</div>
          </div>
        </div>
        <div className="step-node">
          <span className="step-num">4</span>
          <div className="step-meta">
            <div className="step-label">Confirmation</div>
            <div className="step-sub">{conf.status}</div>
          </div>
        </div>
        <div className="step-node">
          <span className="step-num">5</span>
          <div className="step-meta">
            <div className="step-label">Restitution</div>
            <div className="step-sub">Gravité : {result.severity}</div>
          </div>
        </div>
      </div>

      {/* Grille des agents */}
      <div className="agents-grid">
        <article className="agent-card">
          <div className="agent-card-head">
            <span className="agent-name">
              <Activity size={16} color="#38bdf8" /> 1. Agent de Détection (ML)
            </span>
            <span className="pill info">{ml.predicted_attack}</span>
          </div>
          <div className="metric-pair-row">
            <div className="mini-stat">
              <div className="mini-stat-label">Score ML</div>
              <div className="mini-stat-val">{Number(ml.anomaly_score || 0).toFixed(3)}</div>
            </div>
            <div className="mini-stat">
              <div className="mini-stat-label">Méthode</div>
              <div className="mini-stat-val" style={{ fontSize: "0.78rem" }}>{ml.method || "n/a"}</div>
            </div>
            <div className="mini-stat">
              <div className="mini-stat-label">Horodatage</div>
              <div className="mini-stat-val" style={{ fontSize: "0.78rem" }}>
                {String(result.timestamp || "").slice(11, 19) || "n/a"}
              </div>
            </div>
          </div>
          <div>
            <div className="score-bar-track">
              <div className="score-bar-fill" style={{ width: `${scorePct}%` }} />
            </div>
          </div>
        </article>

        <article className="agent-card interp">
          <div className="agent-card-head">
            <span className="agent-name">
              <BookOpen size={16} color="#a78bfa" /> 2. Agent d’Interprétation (RAG + LLM)
            </span>
            <span className="pill purple">
              {interp.hypothesis || "n/a"} ({Math.round((interp.confidence || 0) * 100)}%)
            </span>
          </div>
          <div className="agent-body">
            <div>{interp.reasoning || "Aucune explication disponible."}</div>
            {Array.isArray(interp.supporting_evidence) && interp.supporting_evidence.length > 0 && (
              <ul className="bullet-list">
                {interp.supporting_evidence.slice(0, 3).map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            )}
          </div>
          {sources.length > 0 && (
            <div className="tag-row">
              {sources.slice(0, 5).map((src, idx) => (
                <span key={idx} className="tag rag-src" title={src.full}>
                  <span className="rag-role">{src.role}</span>
                  {src.label}
                </span>
              ))}
            </div>
          )}
        </article>

        <article className="agent-card corr">
          <div className="agent-card-head">
            <span className="agent-name">
              <GitCompare size={16} color="#38bdf8" /> 3. Agent de Corrélation (±{corr.window_s ?? 60}s)
            </span>
            <span className="pill info">{corr.n_measures ?? 0} mesures</span>
          </div>
          <div className="agent-body">
            <div>
              Surfaces en dérive :{" "}
              <strong>{(corr.surfaces_drifting || []).join(", ") || "aucune"}</strong>
            </div>
            <div className="tag-row" style={{ marginTop: "8px" }}>
              {Object.entries(families).map(([fam, info]) => (
                <span key={fam} className="tag family">
                  {fam} ({info.count}/{info.total})
                </span>
              ))}
              {(corr.contradictions || []).map((c, idx) => (
                <span key={idx} className="tag contra">
                  Contradiction : {c}
                </span>
              ))}
            </div>
            {Array.isArray(corr.concordant_evidence) && corr.concordant_evidence.length > 0 && (
              <ul className="bullet-list">
                {corr.concordant_evidence.map((ev, idx) => (
                  <li key={idx}>{ev}</li>
                ))}
              </ul>
            )}
          </div>
        </article>

        <article className={`agent-card conf ${statusClass(conf.status)}`}>
          <div className="agent-card-head">
            <span className="agent-name">
              <ShieldCheck size={16} color="#34d399" /> 4. Agent de Confirmation (Règle explicite)
            </span>
            <span className={`pill ${statusClass(conf.status)}`}>{conf.rule_applied}</span>
          </div>
          <div className="agent-body">
            <div>{conf.justification}</div>
            {Array.isArray(conf.missing_evidence) && conf.missing_evidence.length > 0 && (
              <div style={{ marginTop: "8px", color: "#fbbf24" }}>
                Preuves manquantes : {conf.missing_evidence.join(" ; ")}
              </div>
            )}
          </div>
        </article>

        <article className="agent-card restit">
          <div className="agent-card-head">
            <span className="agent-name">
              <FileText size={16} color="#93c5fd" /> 5. Agent de Restitution (KB08)
            </span>
            <span className={`pill ${statusClass(result.status)}`}>Gravité : {result.severity}</span>
          </div>
          <div className="restit-grid">
            <pre className="summary-pre">{result.summary_text}</pre>
            <div style={{ display: "flex", flexDirection: "column", gap: "10px" }}>
              {Array.isArray(result.verifications_recommandees) && (
                <div className="rec-box">
                  <div className="rec-title">Vérifications recommandées</div>
                  <ul className="bullet-list agent-body">
                    {result.verifications_recommandees.map((v, idx) => (
                      <li key={idx}>{v}</li>
                    ))}
                  </ul>
                </div>
              )}
              {Array.isArray(result.actions_preventives) && (
                <div className="rec-box">
                  <div className="rec-title">Actions préventives</div>
                  <ul className="bullet-list agent-body">
                    {result.actions_preventives.map((a, idx) => (
                      <li key={idx}>{a}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          </div>
        </article>
      </div>

      {/* Traces OpenTelemetry (Waterfall) et Évaluation RAG */}
      <WaterfallTrace telemetry={result.telemetry} ragEval={result.rag_eval} />
    </section>
  );
}
