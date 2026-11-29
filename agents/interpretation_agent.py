"""Agent d'interprétation EVA-Guard (RAG + LLM Groq).

Encapsule `rag.interpreter.InterpretationAgent` et `rag.retriever` pour proposer
une hypothèse d'attaque étayée par la base de connaissances ChromaDB sans jamais
confirmer unilatéralement une attaque.
"""
from __future__ import annotations

import os
from dataclasses import asdict

from rag.interpreter import (
    Interpretation,
    InterpretationAgent,
    MLAlert,
    build_query,
    load_collection,
)
from rag.retriever import retrieve


class InterpretationRunner:
    """Exécute l'agent d'interprétation RAG+LLM sur une `MLAlert`."""

    def __init__(
        self,
        collection=None,
        agent: InterpretationAgent | None = None,
        db_path: str = "chroma_db",
        allow_fallback: bool = False,
    ):
        self._db_path = db_path
        self._col = collection
        self._agent = agent
        self.allow_fallback = allow_fallback

    def _get_collection(self):
        if self._col is None:
            self._col = load_collection(self._db_path)
        return self._col

    def _get_agent(self) -> InterpretationAgent:
        if self._agent is None:
            self._agent = InterpretationAgent(self._get_collection())
        return self._agent

    def _fallback_interpret(self, alert: MLAlert, reason: str) -> dict:
        """Repli explicite sans appel LLM (RAG seul) lorsque `allow_fallback=True`."""
        sources: list[str] = []
        rag_hits: dict[str, list[str]] = {}
        try:
            col = self._get_collection()
            query, metric_names = build_query(alert)
            hits = retrieve(
                col,
                query,
                predicted_attack=alert.predicted_attack,
                metrics=metric_names,
                agent="interpretation",
            )
            rag_hits = {r: [h.id for h in hs] for r, hs in hits.items()}
            for role in ("open", "support", "counter", "benign", "rules", "metrics"):
                for h in hits.get(role, []):
                    m = h.metadata
                    label = m.get("scenario_id") or m.get("metric") or m.get("heading", "")
                    sources.append(f"{role}: {m.get('source')} | {label}")
        except Exception:
            pass

        hyp = alert.predicted_attack if alert.anomaly_score >= 0.5 else "UNKNOWN"
        out = Interpretation(
            hypothesis=hyp,
            confidence=round(min(1.0, max(0.0, alert.anomaly_score)), 3),
            agrees_with_ml=(hyp == alert.predicted_attack),
            reasoning=(
                f"Mode repli sans appel LLM ({reason}). Hypothèse provisoire reprise du "
                f"détecteur ({alert.predicted_attack}, score={alert.anomaly_score:.3f}), "
                "à corroborer impérativement par l'agent de corrélation multi-source."
            ),
            supporting_evidence=[],
            contradicting_evidence=[],
            alternatives=["Anomalie bénigne (vérifier persistance et multi-surface)"],
            evidence_to_verify=[
                {
                    "metric": k,
                    "condition": "vérifier persistance sur fenêtre temporelle",
                    "source": "p2p" if k.startswith("p2p_") else ("system" if k.startswith("host_") else "rpc"),
                }
                for k in sorted(alert.features)[:4]
            ],
            sources_used=sources,
        )
        return {"interpretation": asdict(out), "rag_hits": rag_hits, "mode": "fallback_no_llm"}

    def interpret(self, alert: MLAlert, use_llm: bool = True) -> dict:
        """Interprète une `MLAlert` via RAG + LLM (ou repli RAG seul si autorisé)."""
        if not use_llm:
            return self._fallback_interpret(alert, "use_llm=False")
        if self._agent is None and not os.environ.get("GROQ_API_KEY"):
            if self.allow_fallback:
                return self._fallback_interpret(alert, "GROQ_API_KEY absente")
            raise RuntimeError("GROQ_API_KEY absente (passez allow_fallback=True ou use_llm=False)")
        try:
            res = self._get_agent().interpret(alert)
            res.setdefault("mode", "llm_rag")
            return res
        except Exception as exc:
            if self.allow_fallback:
                return self._fallback_interpret(alert, f"erreur LLM: {exc}")
            raise


__all__ = ["InterpretationAgent", "InterpretationRunner", "MLAlert", "load_collection"]
