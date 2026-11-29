"""Agent de détection EVA-Guard.

Encapsule le détecteur ML + règle Eclipse (`ml.detector`) et l'adaptateur
(`agents.adapter`) pour produire des alertes structurées `MLAlert`.
"""
from __future__ import annotations

from agents.adapter import detection_to_alert, load_baseline
from ml.detector import detect, detect_one
from rag.interpreter import MLAlert


class DetectionAgent:
    """Exécute la détection ML/heuristique et convertit les anomalies en `MLAlert`."""

    def __init__(self, baseline: dict[str, float] | None = None, node_id: str = "node-1"):
        self.baseline = baseline if baseline is not None else load_baseline()
        self.node_id = node_id

    def detect_sample(self, sample: dict) -> dict:
        """Analyse un dictionnaire de métriques brutes (une ligne de capteurs)."""
        return detect_one(sample)

    def to_alert(self, detection: dict) -> MLAlert | None:
        """Convertit la sortie de `detect_one` en `MLAlert` (None si normal)."""
        return detection_to_alert(detection, baseline=self.baseline, node_id=self.node_id)

    def run(self, sample: dict) -> tuple[dict, MLAlert | None]:
        """Détecte sur un échantillon et retourne `(detection_dict, alert_or_none)`."""
        det = self.detect_sample(sample)
        return det, self.to_alert(det)


__all__ = ["DetectionAgent", "detect", "detect_one"]
