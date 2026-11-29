"""Agent de restitution EVA-Guard (gabarit KB08).

Produit un rapport structuré lisible pour l'utilisateur et le dashboard à partir
des sorties des agents de détection, interprétation, corrélation et confirmation.
"""
from __future__ import annotations

from typing import Any

from agents.confirmation_agent import ConfirmationDecision
from agents.correlation_agent import CorrelationBundle
from rag.interpreter import MLAlert

_RECOMMENDATIONS: dict[str, dict[str, Any]] = {
    "DOS_P2P": {
        "verifications": [
            "Vérifier les connexions TCP (SYN_RECV, ESTABLISHED, TIME_WAIT) et la concentration des IP sources.",
            "Vérifier les ressources système (descripteurs de fichiers host_fds_geth, RSS, CPU) et les logs P2P.",
            "Vérifier la concomitance temporelle entre débit entrant, descripteurs/mémoire et latence RPC.",
        ],
        "actions_preventives": [
            "Appliquer une limitation de débit/connexions par IP source sur le port P2P (pare-feu).",
            "Activer les protections TCP (ex. SYN cookies) et ajuster les limites maxpeers / pending du client.",
        ],
    },
    "ECLIPSE": {
        "verifications": [
            "Vérifier la diversité des pairs (IP, sous-réseaux, ASN, Node ID) et le ratio inbound/outbound.",
            "Comparer la hauteur de bloc locale à REF_RPC et suivre la tendance de p2p_sync_lag.",
            "Vérifier l'absence de redémarrage récent ou de règle NAT bloquant les connexions sortantes.",
        ],
        "actions_preventives": [
            "Configurer un ensemble de pairs statiques de confiance et surveiller leur connexion.",
            "Limiter le nombre de pairs par sous-réseau/CIDR et surveiller les fenêtres après redémarrage.",
        ],
    },
    "BENIGN": {
        "verifications": [
            "Poursuivre le monitoring sur plusieurs intervalles pour confirmer le retour à la normale.",
            "Vérifier l'absence d'apparition d'une seconde surface en dérive.",
        ],
        "actions_preventives": [
            "Ne déclencher aucune mesure de blocage automatique sur un signal bénin ou mono-surface.",
        ],
    },
}


class ReportingAgent:
    """Construit le rapport final explicable conforme à `08_attack_response_and_recommendations.md`."""

    def report(
        self,
        alert: MLAlert,
        interpretation: dict[str, Any] | None,
        correlation: CorrelationBundle,
        decision: ConfirmationDecision,
    ) -> dict[str, Any]:
        interp_data = (interpretation or {}).get("interpretation", {})
        rec_key = decision.attack_type if decision.attack_type in _RECOMMENDATIONS else "BENIGN"
        if decision.status == "NON_CONFIRMEE":
            rec_key = "BENIGN"
        recs = _RECOMMENDATIONS[rec_key]

        if decision.status == "CONFIRMEE":
            severity = "élevée"
        elif decision.status == "INDETERMINEE":
            severity = "moyenne"
        else:
            severity = "faible"

        text_lines = [
            f"Statut : {decision.status} ({decision.substatus}) — {decision.attack_type}",
            f"Confiance : {decision.confidence:.2f} | Sévérité potentielle : {severity}",
            f"Justification : {decision.justification}",
            f"Surfaces en dérive : {', '.join(decision.surfaces_drifting) or 'aucune'}",
            f"Preuves concordantes : {'; '.join(correlation.concordant_evidence) or 'aucune'}",
        ]
        if decision.contradictions:
            text_lines.append(f"Contradictions : {'; '.join(decision.contradictions)}")
        if decision.missing_evidence:
            text_lines.append(f"Preuves manquantes : {'; '.join(decision.missing_evidence)}")
        if interp_data.get("sources_used"):
            text_lines.append(f"Sources RAG ({len(interp_data['sources_used'])}) : " + ", ".join(interp_data["sources_used"][:4]))

        return {
            "timestamp": alert.timestamp,
            "node_id": alert.node_id,
            "status": decision.status,
            "substatus": decision.substatus,
            "attack_type": decision.attack_type,
            "severity": severity,
            "confidence": decision.confidence,
            "summary_text": "\n".join(text_lines),
            "verifications_recommandees": recs["verifications"],
            "actions_preventives": recs["actions_preventives"],
            "ml_alert": {
                "predicted_attack": alert.predicted_attack,
                "anomaly_score": alert.anomaly_score,
                "method": alert.method,
            },
            "interpretation": interp_data,
            "correlation": correlation.to_dict(),
            "confirmation": decision.to_dict(),
        }
