"""Orchestrateur du pipeline multi-agents EVA-Guard.

Flux séquentiel :
    1. Détection ML (`DetectionAgent`, si entrée brute) -> `MLAlert`
    2. Interprétation RAG + LLM (`InterpretationRunner`)
    3. Corrélation multi-source (`CorrelationAgent`)
    4. Confirmation par règle explicite (`ConfirmationAgent`)
    5. Restitution (`ReportingAgent`)

Usage CLI depuis la racine du dépôt :
    python -m agents.pipeline ml/evaluation/exemples_detection.json --no-llm
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from agents.adapter import detection_to_alert, load_baseline
from agents.confirmation_agent import ConfirmationAgent
from agents.correlation_agent import CorrelationAgent
from agents.detection_agent import DetectionAgent
from agents.interpretation_agent import InterpretationRunner
from agents.reporting_agent import ReportingAgent
from agents.telemetry import TraceCollector
from rag.evaluator import evaluate_rag_step
from rag.interpreter import MLAlert


def run_pipeline(
    alert_or_sample: MLAlert | dict[str, Any],
    *,
    use_llm: bool = True,
    allow_fallback: bool = True,
    window_s: int = 60,
    data_glob: str = "data/raw/run_*.csv",
    correlation_data: Any = None,
    baseline: dict[str, float] | None = None,
    interpreter: InterpretationRunner | None = None,
    correlator: CorrelationAgent | None = None,
    confirmer: ConfirmationAgent | None = None,
    reporter: ReportingAgent | None = None,
) -> dict[str, Any]:
    """Exécute la chaîne complète d'agents sur une `MLAlert` ou un échantillon brut."""
    base = baseline if baseline is not None else load_baseline()
    detection_raw: dict[str, Any] | None = None
    telemetry = TraceCollector()

    with telemetry.span("1_detection_ml", agent="DetectionAgent", attributes={"method": "hybrid"}):
        if isinstance(alert_or_sample, MLAlert):
            alert = alert_or_sample
        elif "hypothese" in alert_or_sample and "mesures" in alert_or_sample:
            detection_raw = alert_or_sample
            alert = detection_to_alert(alert_or_sample, baseline=base)
        else:
            detector = DetectionAgent(baseline=base)
            detection_raw, alert = detector.run(alert_or_sample)

    if alert is None:
        return {
            "status": "NORMAL",
            "detection": detection_raw,
            "message": "Aucune anomalie détectée (comportement normal, pas d'appel LLM).",
            "telemetry": telemetry.to_waterfall(),
        }

    interp_runner = interpreter or InterpretationRunner(allow_fallback=allow_fallback)
    corr_agent = correlator or CorrelationAgent(data_glob=data_glob, window_s=window_s, baseline=base)
    conf_agent = confirmer or ConfirmationAgent()
    rep_agent = reporter or ReportingAgent()

    with telemetry.span("2_interpretation_rag_llm", agent="InterpretationAgent", attributes={"use_llm": use_llm}):
        interp_res = interp_runner.interpret(alert, use_llm=use_llm)

    with telemetry.span("3_correlation_multisource", agent="CorrelationAgent", attributes={"window_s": window_s}):
        corr_bundle = corr_agent.correlate(alert.timestamp, baseline=base, data=correlation_data)

    with telemetry.span("4_confirmation_rules", agent="ConfirmationAgent"):
        decision = conf_agent.confirm(alert, corr_bundle, interpretation=interp_res)

    with telemetry.span("5_reporting_kb08", agent="ReportingAgent"):
        report = rep_agent.report(alert, interp_res, corr_bundle, decision)

    # Évaluation LLMOps de fidélité RAG
    rag_sources = interp_res.get("interpretation", {}).get("sources_used", [])
    rag_eval = evaluate_rag_step(
        target_attack=alert.predicted_attack,
        interpretation=interp_res.get("interpretation", {}),
        rag_sources=rag_sources,
        available_features=alert.features,
    )

    report["telemetry"] = telemetry.to_waterfall()
    report["rag_eval"] = rag_eval

    if detection_raw is not None:
        report["detection"] = detection_raw
    return report


def _load_inputs(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, list) else [payload]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Pipeline multi-agents EVA-Guard")
    ap.add_argument("input_json", help="Fichier JSON (alerte, sortie detect_one, ou liste d'exemples)")
    ap.add_argument("--no-llm", action="store_true", help="Exécute le RAG sans appel API Groq")
    ap.add_argument("--window", type=int, default=60, help="Fenêtre de corrélation en secondes (+/-)")
    ap.add_argument("--data-glob", default="data/raw/run_*.csv", help="Motif des CSV pour la corrélation")
    args = ap.parse_args(argv)

    base = load_baseline()
    interp = InterpretationRunner(allow_fallback=True)
    corr = CorrelationAgent(data_glob=args.data_glob, window_s=args.window, baseline=base)
    conf = ConfirmationAgent()
    rep = ReportingAgent()

    items = _load_inputs(Path(args.input_json))
    results = []
    for item in items:
        if {"predicted_attack", "anomaly_score", "timestamp"} <= item.keys():
            inp: MLAlert | dict[str, Any] = MLAlert(
                predicted_attack=item["predicted_attack"],
                anomaly_score=float(item["anomaly_score"]),
                probabilities=item.get("probabilities", {}),
                features=item.get("features", {}),
                baseline=item.get("baseline") or base,
                timestamp=item["timestamp"],
                node_id=item.get("node_id", "node-1"),
                method=item.get("method", "cli"),
            )
        else:
            inp = item
        results.append(
            run_pipeline(
                inp,
                use_llm=not args.no_llm,
                window_s=args.window,
                data_glob=args.data_glob,
                baseline=base,
                interpreter=interp,
                correlator=corr,
                confirmer=conf,
                reporter=rep,
            )
        )

    out = results[0] if len(results) == 1 else results
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
