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

function statusClass(status) {
  if (status === "CONFIRMEE") return "danger";
  if (status === "INDETERMINEE") return "warn";
  if (status === "NON_CONFIRMEE" || status === "NORMAL") return "ok";
  return "info";
}

export default function AgentTrace({ result, loading }) {
  if (loading) {
    return (
      <div className="panel">
        <div className="panel-header">
          <h2 className="panel-title">
            <Cpu size={18} /> Pipeline multi-agents en cours...
          </h2>
        </div>
        <p style={{ color: "#8fa1bf", fontSize: "0.85rem" }}>
          Exécution séquentielle : Détection ML → Interprétation RAG/LLM → Corrélation ±60s → Confirmation → Restitution.
        </p>
      </div>
    );
  }

  if (!result) {
    return (
      <div className="panel">
        <div className="panel-header">
          <h2 className="panel-title">
            <Cpu size={18} /> Trace des agents spécialisés
          </h2>
        </div>
        <p style={{ color: "#8fa1bf", fontSize: "0.85rem" }}>
          Sélectionnez un run ou un exemple de détection puis cliquez sur un point de la timeline pour inspecter la chaîne de décision complète.
        </p>
      </div>
    );
  }

  if (result.status === "NORMAL") {
    const det = result.detection || {};
    return (
      <div className="panel">
        <div className="panel-header">
          <h2 className="panel-title">
            <CheckCircle2 size={18} color="#34d399" /> Aucune anomalie détectée
          </h2>
          <span className="pill ok">NORMAL</span>
        </div>
        <p className="agent-body">{result.message}</p>
        <div className="tag-row">
          <span className="tag">Horodatage : {det.timestamp || "n/a"}</span>
          <span className="tag">Méthode : {det.methode || "random_forest"}</span>
          <span className="tag">Score : {det.score ?? 0}</span>
        </div>
      </div>
    );
  }

  const ml = result.ml_alert || {};
  const interp = result.interpretation || {};
  const corr = result.correlation || {};
  const conf = result.confirmation || {};
  const families = corr.families_triggered || {};

  return (
    <div className="panel">
      <div className="panel-header">
        <h2 className="panel-title">
          <ShieldAlert size={18} /> Décision & Trace des Agents
        </h2>
        <span className={`pill ${statusClass(result.status)}`}>
          {result.status} ({result.substatus})
        </span>
      </div>

      <div className="step-list">
        <div className="agent-card">
          <div className="agent-card-head">
            <span className="agent-name">
              <Activity size={15} color="#38bdf8" /> 1. Agent de Détection (ML)
            </span>
            <span className="pill info">{ml.predicted_attack}</span>
          </div>
          <div className="agent-body">
            Méthode : <strong>{ml.method || "n/a"}</strong> · Score d’anomalie :{" "}
            <strong>{Number(ml.anomaly_score || 0).toFixed(3)}</strong> · Horodatage :{" "}
            <code>{result.timestamp}</code>
          </div>
        </div>

        <div className="agent-card">
          <div className="agent-card-head">
            <span className="agent-name">
              <BookOpen size={15} color="#a78bfa" /> 2. Agent d’Interprétation (RAG + LLM)
            </span>
            <span className="pill info">
              Hypothèse : {interp.hypothesis || "n/a"} ({Math.round((interp.confidence || 0) * 100)}%)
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
            {Array.isArray(interp.sources_used) && interp.sources_used.length > 0 && (
              <div className="tag-row">
                {interp.sources_used.slice(0, 5).map((src, idx) => (
                  <span key={idx} className="tag">
                    {src}
                  </span>
                ))}
              </div>
            )}
          </div>
        </div>

        <div className="agent-card">
          <div className="agent-card-head">
            <span className="agent-name">
              <GitCompare size={15} color="#38bdf8" /> 3. Agent de Corrélation (±{corr.window_s ?? 60}s)
            </span>
            <span className="pill info">{corr.n_measures ?? 0} mesures</span>
          </div>
          <div className="agent-body">
            <div>
              Surfaces en dérive :{" "}
              <strong>{(corr.surfaces_drifting || []).join(", ") || "aucune"}</strong>
            </div>
            <div className="tag-row">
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
        </div>

        <div className="agent-card">
          <div className="agent-card-head">
            <span className="agent-name">
              <ShieldCheck size={15} color="#34d399" /> 4. Agent de Confirmation (Règle explicite)
            </span>
            <span className={`pill ${statusClass(conf.status)}`}>{conf.rule_applied}</span>
          </div>
          <div className="agent-body">
            <div>{conf.justification}</div>
            {Array.isArray(conf.missing_evidence) && conf.missing_evidence.length > 0 && (
              <div style={{ marginTop: "6px", color: "#fbbf24" }}>
                Preuves manquantes : {conf.missing_evidence.join(" ; ")}
              </div>
            )}
          </div>
        </div>

        <div className="agent-card">
          <div className="agent-card-head">
            <span className="agent-name">
              <FileText size={15} color="#93c5fd" /> 5. Agent de Restitution (KB08)
            </span>
            <span className="pill info">Gravité : {result.severity}</span>
          </div>
          <div className="agent-body">
            <pre className="summary-pre">{result.summary_text}</pre>
            {Array.isArray(result.verifications_recommandees) && (
              <>
                <div style={{ marginTop: "8px", fontWeight: 600 }}>Vérifications recommandées :</div>
                <ul className="bullet-list">
                  {result.verifications_recommandees.map((v, idx) => (
                    <li key={idx}>{v}</li>
                  ))}
                </ul>
              </>
            )}
            {Array.isArray(result.actions_preventives) && (
              <>
                <div style={{ marginTop: "8px", fontWeight: 600 }}>Actions préventives :</div>
                <ul className="bullet-list">
                  {result.actions_preventives.map((a, idx) => (
                    <li key={idx}>{a}</li>
                  ))}
                </ul>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
