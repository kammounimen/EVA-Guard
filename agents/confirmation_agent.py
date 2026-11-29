"""Agent de confirmation EVA-Guard.

Applique une règle de décision déterministe, explicite et traçable à partir
de l'alerte ML et du paquet de preuves de corrélation multi-source.
Ne confirme jamais une attaque sur le seul score ML ou la seule sortie du LLM.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from agents.correlation_agent import CorrelationBundle
from rag.interpreter import MLAlert

MIN_WINDOW_MEASURES = 3


@dataclass
class ConfirmationDecision:
    """Décision finale explicable produite par l'agent de confirmation."""

    status: str  # "CONFIRMEE" | "NON_CONFIRMEE" | "INDETERMINEE"
    substatus: str  # "CONFIRMABLE" | "HYPOTHESE" | "INSUFFISANT" | "CONTRADICTOIRE" | "REJETEE"
    attack_type: str
    confidence: float
    justification: str
    rule_applied: str
    triggered_families: list[str] = field(default_factory=list)
    surfaces_drifting: list[str] = field(default_factory=list)
    contradictions: list[str] = field(default_factory=list)
    missing_evidence: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ConfirmationAgent:
    """Dernier point de contrôle : règle de décision fixe avant évaluation."""

    def __init__(self, min_ml_score: float = 0.5, min_window_measures: int = MIN_WINDOW_MEASURES):
        self.min_ml_score = min_ml_score
        self.min_window_measures = min_window_measures

    def confirm(
        self,
        alert: MLAlert,
        correlation: CorrelationBundle,
        interpretation: dict[str, Any] | None = None,
    ) -> ConfirmationDecision:
        fams = set(correlation.families_triggered.keys())
        surfaces = list(correlation.surfaces_drifting)
        contradictions = list(correlation.contradictions)
        attack = alert.predicted_attack.upper()
        score = float(alert.anomaly_score)

        # 1) Vérification de la fenêtre temporelle
        if correlation.n_measures < self.min_window_measures:
            return ConfirmationDecision(
                status="INDETERMINEE",
                substatus="INSUFFISANT",
                attack_type=attack,
                confidence=round(score * 0.4, 3),
                justification=(
                    f"Preuves temporelles insuffisantes ({correlation.n_measures} mesure(s) "
                    f"< {self.min_window_measures} requises dans ±{correlation.window_s}s). "
                    "Une alerte isolée ne permet jamais de confirmer une attaque."
                ),
                rule_applied="RULE_MIN_WINDOW",
                triggered_families=sorted(fams),
                surfaces_drifting=surfaces,
                contradictions=contradictions,
                missing_evidence=[f"au moins {self.min_window_measures} mesures dans la fenêtre temporelle"],
            )

        # 2) Contradictions bloquantes (KB07 §6.5)
        if contradictions:
            return ConfirmationDecision(
                status="INDETERMINEE",
                substatus="CONTRADICTOIRE",
                attack_type=attack,
                confidence=round(score * 0.5, 3),
                justification="Signaux contradictoires détectés lors de la corrélation : " + "; ".join(contradictions),
                rule_applied="RULE_CONTRADICTION",
                triggered_families=sorted(fams),
                surfaces_drifting=surfaces,
                contradictions=contradictions,
                missing_evidence=["résolution des signaux contradictoires sur une fenêtre étendue"],
            )

        # 3) Règle DoS P2P (KB07 + calibration KB09)
        if attack == "DOS_P2P":
            has_p2p = bool(fams & {"P2P_VOLUME", "P2P_CONNEXIONS"})
            has_collateral = bool(fams & {"SYS_RESSOURCES", "SYS_CPU", "RPC_LATENCE"})
            n_distinct = len(fams & {"P2P_VOLUME", "P2P_CONNEXIONS", "P2P_LOGS", "SYS_RESSOURCES", "SYS_CPU", "RPC_LATENCE"})
            missing = []
            if not has_p2p:
                missing.append("hausse soutenue P2P_VOLUME ou P2P_CONNEXIONS")
            if not has_collateral:
                missing.append("impact système (SYS_RESSOURCES / SYS_CPU) ou RPC_LATENCE")

            if score >= self.min_ml_score and has_p2p and has_collateral and len(surfaces) >= 2 and n_distinct >= 2:
                return ConfirmationDecision(
                    status="CONFIRMEE",
                    substatus="CONFIRMABLE",
                    attack_type="DOS_P2P",
                    confidence=round(min(0.99, 0.5 * score + 0.12 * n_distinct), 3),
                    justification=(
                        f"DoS P2P confirmé par corrélation multi-source ({', '.join(surfaces)}) : "
                        f"familles concordantes {sorted(fams)} et score ML={score:.3f}."
                    ),
                    rule_applied="RULE_DOS_P2P_MULTISOURCE",
                    triggered_families=sorted(fams),
                    surfaces_drifting=surfaces,
                )

            if len(fams) == 0 and score < 0.7:
                return ConfirmationDecision(
                    status="NON_CONFIRMEE",
                    substatus="REJETEE",
                    attack_type="DOS_P2P",
                    confidence=round(1.0 - score, 3),
                    justification=(
                        f"Aucune famille d'indices DoS persistante dans ±{correlation.window_s}s "
                        f"(score ML={score:.3f}). Hypothèse rejetée (faux positif probable)."
                    ),
                    rule_applied="RULE_DOS_NO_CORROBORATION",
                    triggered_families=[],
                    surfaces_drifting=surfaces,
                    missing_evidence=missing,
                )

            return ConfirmationDecision(
                status="INDETERMINEE",
                substatus="HYPOTHESE" if len(surfaces) >= 1 else "INSUFFISANT",
                attack_type="DOS_P2P",
                confidence=round(min(0.65, score * 0.7), 3),
                justification=(
                    f"Preuves partielles pour DoS P2P (surfaces={surfaces or ['aucune']}, "
                    f"familles={sorted(fams) or ['aucune']}). Corroboration multi-source incomplète."
                ),
                rule_applied="RULE_DOS_PARTIAL",
                triggered_families=sorted(fams),
                surfaces_drifting=surfaces,
                missing_evidence=missing,
            )

        # 4) Règle Eclipse (KB07 + calibration KB09)
        if attack == "ECLIPSE":
            has_comp = "P2P_COMPOSITION" in fams
            has_secondary = bool(fams & {"P2P_CHURN", "RPC_SYNC", "SYS_CPU", "P2P_LOGS"})
            missing = []
            if not has_comp:
                missing.append("isolement persistant P2P_COMPOSITION (>= 3 intervalles)")
            if not has_secondary:
                missing.append("signal complémentaire (P2P_CHURN, RPC_SYNC croissant ou charge SYS_CPU)")

            if score >= self.min_ml_score and has_comp and has_secondary:
                return ConfirmationDecision(
                    status="CONFIRMEE",
                    substatus="CONFIRMABLE",
                    attack_type="ECLIPSE",
                    confidence=round(min(0.99, 0.55 * score + 0.15 * len(fams)), 3),
                    justification=(
                        f"Eclipse confirmée : P2P_COMPOSITION persistante corroborée par "
                        f"{sorted(fams - {'P2P_COMPOSITION'})} (surfaces={surfaces})."
                    ),
                    rule_applied="RULE_ECLIPSE_CORROBORATED",
                    triggered_families=sorted(fams),
                    surfaces_drifting=surfaces,
                )

            if not has_comp and len(fams) == 0:
                return ConfirmationDecision(
                    status="NON_CONFIRMEE",
                    substatus="REJETEE",
                    attack_type="ECLIPSE",
                    confidence=0.8,
                    justification=(
                        "Aucun isolement P2P persistant ni signal secondaire observé dans la fenêtre "
                        f"±{correlation.window_s}s."
                    ),
                    rule_applied="RULE_ECLIPSE_NO_CORROBORATION",
                    triggered_families=[],
                    surfaces_drifting=surfaces,
                    missing_evidence=missing,
                )

            return ConfirmationDecision(
                status="INDETERMINEE",
                substatus="HYPOTHESE" if has_comp else "INSUFFISANT",
                attack_type="ECLIPSE",
                confidence=round(min(0.65, score * 0.65), 3),
                justification=(
                    f"Preuves partielles pour Eclipse (familles={sorted(fams) or ['aucune']}). "
                    "Attente de preuves complémentaires indépendantes."
                ),
                rule_applied="RULE_ECLIPSE_PARTIAL",
                triggered_families=sorted(fams),
                surfaces_drifting=surfaces,
                missing_evidence=missing,
            )

        # 5) Autres cas (BENIGN / UNKNOWN)
        return ConfirmationDecision(
            status="NON_CONFIRMEE",
            substatus="REJETEE",
            attack_type=attack,
            confidence=round(1.0 - min(1.0, score), 3),
            justification="Aucune attaque caractérisée : l'alerte est classée bénigne ou inconnue.",
            rule_applied="RULE_NON_ATTACK",
            triggered_families=sorted(fams),
            surfaces_drifting=surfaces,
        )
