"""Module d'évaluation de la fidélité et de la précision RAG (LLMOps).

Implémente les métriques standardisées pour le pipeline EVA-Guard :
1. Context Precision : Mesure la proportion et le rang des fragments (chunks KB01-09)
   récupérés par ChromaDB qui contiennent effectivement les concepts clés
   ou règles nécessaires au scénario (Eclipse, DoS P2P, bascule de peers, descripteurs).
2. Faithfulness (Fidélité) : Vérifie que les affirmations, hypothèses et métriques citées
   dans l'interprétation du LLM s'appuient strictement sur les fragments du contexte
   récupéré, sans invention ni hallucination (absence d'identifiants fantômes ou de métriques inexistantes).
3. Citation Match Rate : Ratio des identifiants KB cités dans le raisonnement
   qui figurent réellement dans les sources retournées par le RAG.
"""
from __future__ import annotations

import re
from typing import Any

# Mots-clés discriminants par attaque / contexte
_GROUND_TRUTH_KEYWORDS: dict[str, list[str]] = {
    "ECLIPSE": [
        "eclipse", "peer", "inbound", "outbound", "churn",
        "p2p_n_peers", "p2p_n_inbound", "p2p_n_outbound", "isolement",
        "table kademlia", "monopolisation", "eclipsetest"
    ],
    "DOS_P2P": [
        "dos", "flooding", "kbps", "tcp", "established",
        "syn_recv", "p2p_in_kbps", "host_fds_geth", "host_rss", "saturation",
        "bande passante", "descripteur"
    ],
    "BENIGN": [
        "benign", "gc", "garbage collection", "reorg", "synchro",
        "pic transitoire", "maintenance", "normal"
    ],
}


def compute_context_precision(
    target_attack: str,
    rag_sources: list[str],
    retrieved_chunks: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Calcule la Context Precision des fragments retournés par ChromaDB.
    
    Precision = (nombre de documents pertinents pour la cible) / (total des documents récupérés).
    Intègre également le Mean Reciprocal Rank (MRR) du premier document pertinent.
    """
    if not rag_sources:
        return {"context_precision": 0.0, "mrr": 0.0, "relevant_count": 0, "total_chunks": 0}

    target = target_attack.upper()
    keywords = _GROUND_TRUTH_KEYWORDS.get(target, ["p2p", "geth", "host", "reseau"])
    
    relevant_hits = 0
    first_rank: int | None = None

    for idx, src in enumerate(rag_sources):
        src_lower = src.lower()
        is_relevant = any(k in src_lower for k in keywords)
        
        # Prise en compte du rôle (ex: support ou open pour l'attaque cible)
        if target == "DOS_P2P" and "dos" in src_lower:
            is_relevant = True
        elif target == "ECLIPSE" and "eclipse" in src_lower:
            is_relevant = True

        if is_relevant:
            relevant_hits += 1
            if first_rank is None:
                first_rank = idx + 1

    total = len(rag_sources)
    precision = round(relevant_hits / total, 3) if total > 0 else 0.0
    mrr = round(1.0 / first_rank, 3) if first_rank else 0.0

    return {
        "context_precision": precision,
        "mrr": mrr,
        "relevant_chunks": relevant_hits,
        "total_chunks": total,
    }


def compute_faithfulness(
    interpretation: dict[str, Any],
    rag_sources: list[str],
    available_features: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Évalue la fidélité (Faithfulness) de l'interprétation par rapport au contexte RAG.
    
    Vérifie 3 composantes majeures :
    - grounded_metrics : Les métriques de `evidence_to_verify` existent-elles dans l'échantillon réel ?
    - citation_authenticity : Les fiches KB citées dans le texte correspondent-elles aux sources RAG ?
    - claim_grounding : Les termes de l'hypothèse sont-ils conformes aux fragments récupérés.
    """
    reasons: list[str] = []
    penalties = 0.0

    features = available_features or {}
    evidence_to_verify = interpretation.get("evidence_to_verify", [])
    
    # 1. Vérification métriques (anti-hallucination métriques)
    if evidence_to_verify and features:
        hallucinated_metrics = [
            e.get("metric") for e in evidence_to_verify
            if isinstance(e, dict) and e.get("metric") and e.get("metric") not in features
        ]
        if hallucinated_metrics:
            penalties += 0.3 * (len(hallucinated_metrics) / len(evidence_to_verify))
            reasons.append(f"Métriques non présentes dans l'échantillon : {hallucinated_metrics}")

    # 2. Vérification des mentions KB (anti-hallucination sources)
    reasoning_text = str(interpretation.get("reasoning", ""))
    supporting = " ".join(str(s) for s in interpretation.get("supporting_evidence", []))
    full_text = f"{reasoning_text} {supporting}"

    cited_kbs = set(re.findall(r"KB\d{2}|SCN_[A-Z0-9_]+|FP_\d{3}", full_text))
    sources_str = " ".join(rag_sources)
    
    unbacked_citations = [k for k in cited_kbs if k not in sources_str]
    if unbacked_citations:
        penalties += 0.25 * (len(unbacked_citations) / max(len(cited_kbs), 1))
        reasons.append(f"Citations non présentes dans les sources RAG : {unbacked_citations}")

    # 3. Vérification de la cohérence d'hypothèse
    hyp = interpretation.get("hypothesis", "UNKNOWN")
    if hyp != "UNKNOWN" and not any(hyp.lower().replace("_", "") in s.lower().replace("_", "") for s in rag_sources):
        # L'hypothèse n'a aucune mention dans les fragments documentaires
        penalties += 0.2
        reasons.append("L'hypothèse ne figure dans aucun extrait contextuel retourné par le RAG")

    faithfulness_score = round(max(0.0, min(1.0, 1.0 - penalties)), 3)

    return {
        "faithfulness_score": faithfulness_score,
        "grounded": faithfulness_score >= 0.75,
        "penalties_applied": round(penalties, 3),
        "issues": reasons,
        "citations_verified": list(cited_kbs - set(unbacked_citations)),
    }


def evaluate_rag_step(
    target_attack: str,
    interpretation: dict[str, Any],
    rag_sources: list[str],
    available_features: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Combine Context Precision et Faithfulness pour une évaluation LLMOps complète."""
    prec = compute_context_precision(target_attack, rag_sources)
    faith = compute_faithfulness(interpretation, rag_sources, available_features)

    overall_rag_score = round((prec["context_precision"] * 0.4) + (faith["faithfulness_score"] * 0.6), 3)

    return {
        "overall_score": overall_rag_score,
        "context_precision": prec["context_precision"],
        "mrr": prec["mrr"],
        "relevant_chunks": prec["relevant_chunks"],
        "total_chunks": prec["total_chunks"],
        "faithfulness": faith["faithfulness_score"],
        "is_grounded": faith["grounded"],
        "issues": faith["issues"],
    }
