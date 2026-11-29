import React from "react";
import { Clock, Layers, Sparkles, CheckCircle2, AlertTriangle } from "lucide-react";

export default function WaterfallTrace({ telemetry, ragEval }) {
  if (!telemetry || !telemetry.spans || telemetry.spans.length === 0) {
    return null;
  }

  const spans = telemetry.spans;
  const totalMs = Math.max(telemetry.total_duration_ms || 1, 1);

  // Couleurs distinctes par agent pour le diagramme cascade
  const AGENT_COLORS = {
    DetectionAgent: "#34d399",       // vert émeraude
    InterpretationAgent: "#818cf8",   // violet / indigo
    CorrelationAgent: "#38bdf8",      // bleu cyan
    ConfirmationAgent: "#fbbf24",     // ambre
    ReportingAgent: "#f472b6",        // rose
  };

  const formatMs = (ms) => {
    if (ms >= 1000) return `${(ms / 1000).toFixed(2)}s`;
    if (ms < 1) return `${ms.toFixed(2)}ms`;
    return `${Math.round(ms)}ms`;
  };

  return (
    <div style={{ marginTop: "20px", display: "flex", flexDirection: "column", gap: "16px" }}>
      {/* 1. SECTION WATERFALL OPENTELEMETRY */}
      <div style={{
        background: "rgba(15, 23, 42, 0.75)",
        border: "1px solid rgba(56, 189, 248, 0.2)",
        borderRadius: "8px",
        padding: "16px",
      }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: "12px" }}>
          <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
            <Clock size={16} color="#38bdf8" />
            <span style={{ fontWeight: 600, fontSize: "0.95rem", color: "#e2e8f0" }}>
              Traces d'exécution &amp; Latences OpenTelemetry (Waterfall)
            </span>
          </div>
          <span style={{
            fontSize: "0.8rem",
            background: "rgba(56, 189, 248, 0.15)",
            color: "#38bdf8",
            padding: "3px 8px",
            borderRadius: "4px",
            fontWeight: 500,
          }}>
            Total : {formatMs(telemetry.total_duration_ms)}
          </span>
        </div>

        {/* Lignes du diagramme cascade */}
        <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
          {spans.map((s, idx) => {
            const leftPct = Math.min(100, Math.max(0, (s.start_ms / totalMs) * 100));
            const widthPct = Math.min(100 - leftPct, Math.max(1.5, (s.duration_ms / totalMs) * 100));
            const color = AGENT_COLORS[s.agent] || "#94a3b8";

            return (
              <div key={idx} style={{ display: "flex", alignItems: "center", fontSize: "0.82rem" }}>
                {/* Nom de l'agent */}
                <div style={{ width: "190px", flexShrink: 0, color: "#cbd5e1", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  <span style={{ color }}>●</span> {s.agent}
                </div>

                {/* Timeline bar */}
                <div style={{
                  flex: 1,
                  position: "relative",
                  height: "20px",
                  background: "rgba(30, 41, 59, 0.6)",
                  borderRadius: "4px",
                  overflow: "hidden",
                  margin: "0 12px",
                }}>
                  <div
                    style={{
                      position: "absolute",
                      left: `${leftPct}%`,
                      width: `${widthPct}%`,
                      height: "100%",
                      background: color,
                      borderRadius: "3px",
                      opacity: 0.85,
                      boxShadow: `0 0 8px ${color}66`,
                    }}
                    title={`${s.name} : ${s.duration_ms}ms`}
                  />
                </div>

                {/* Valeur durée */}
                <div style={{ width: "70px", textAlign: "right", color: "#94a3b8", fontVariantNumeric: "tabular-nums" }}>
                  {formatMs(s.duration_ms)}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* 2. SECTION ÉVALUATION DE FIDÉLITÉ RAG (LLMOps) */}
      {ragEval && (
        <div style={{
          background: "rgba(15, 23, 42, 0.75)",
          border: "1px solid rgba(129, 140, 248, 0.2)",
          borderRadius: "8px",
          padding: "16px",
        }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: "12px" }}>
            <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
              <Sparkles size={16} color="#818cf8" />
              <span style={{ fontWeight: 600, fontSize: "0.95rem", color: "#e2e8f0" }}>
                Évaluation LLMOps &amp; Fidélité RAG (Ragas / TruLens Pattern)
              </span>
            </div>
            <span style={{
              fontSize: "0.8rem",
              background: ragEval.is_grounded ? "rgba(52, 211, 153, 0.15)" : "rgba(251, 191, 36, 0.15)",
              color: ragEval.is_grounded ? "#34d399" : "#fbbf24",
              padding: "3px 8px",
              borderRadius: "4px",
              fontWeight: 500,
            }}>
              Score global : {(ragEval.overall_score * 100).toFixed(0)}%
            </span>
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: "10px" }}>
            {/* Context Precision */}
            <div style={{ background: "rgba(30, 41, 59, 0.5)", padding: "10px 12px", borderRadius: "6px", border: "1px solid rgba(255,255,255,0.05)" }}>
              <div style={{ color: "#94a3b8", fontSize: "0.75rem", textTransform: "uppercase", letterSpacing: "0.5px" }}>
                Context Precision (ChromaDB)
              </div>
              <div style={{ fontSize: "1.1rem", fontWeight: 700, color: "#38bdf8", marginTop: "4px" }}>
                {(ragEval.context_precision * 100).toFixed(1)}%
              </div>
              <div style={{ fontSize: "0.75rem", color: "#64748b", marginTop: "2px" }}>
                {ragEval.relevant_chunks}/{ragEval.total_chunks} chunks pertinents · MRR: {ragEval.mrr}
              </div>
            </div>

            {/* Faithfulness */}
            <div style={{ background: "rgba(30, 41, 59, 0.5)", padding: "10px 12px", borderRadius: "6px", border: "1px solid rgba(255,255,255,0.05)" }}>
              <div style={{ color: "#94a3b8", fontSize: "0.75rem", textTransform: "uppercase", letterSpacing: "0.5px" }}>
                Faithfulness (Anti-Hallucination)
              </div>
              <div style={{ fontSize: "1.1rem", fontWeight: 700, color: ragEval.faithfulness >= 0.8 ? "#34d399" : "#fbbf24", marginTop: "4px" }}>
                {(ragEval.faithfulness * 100).toFixed(1)}%
              </div>
              <div style={{ fontSize: "0.75rem", color: "#64748b", marginTop: "2px" }}>
                {ragEval.is_grounded ? "✓ Hypothèse et métriques ancrées" : "⚠ Vérifications à ajuster"}
              </div>
            </div>

            {/* Contexte & Ancrage */}
            <div style={{ background: "rgba(30, 41, 59, 0.5)", padding: "10px 12px", borderRadius: "6px", border: "1px solid rgba(255,255,255,0.05)" }}>
              <div style={{ color: "#94a3b8", fontSize: "0.75rem", textTransform: "uppercase", letterSpacing: "0.5px" }}>
                Audit des Citations KB01-09
              </div>
              <div style={{ fontSize: "1.1rem", fontWeight: 700, color: "#818cf8", marginTop: "4px" }}>
                {ragEval.issues && ragEval.issues.length === 0 ? "100% Conforme" : "Avertissement"}
              </div>
              <div style={{ fontSize: "0.75rem", color: "#64748b", marginTop: "2px" }}>
                {ragEval.issues && ragEval.issues.length === 0
                  ? "Aucune hallucination de métriques"
                  : ragEval.issues[0]}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
