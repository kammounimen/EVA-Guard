"""Package des agents spécialisés EVA-Guard.

Pipeline séquentiel :
    DetectionAgent -> InterpretationRunner -> CorrelationAgent -> ConfirmationAgent -> ReportingAgent
"""
from __future__ import annotations

__all__ = [
    "ConfirmationAgent",
    "ConfirmationDecision",
    "CorrelationAgent",
    "CorrelationBundle",
    "DetectionAgent",
    "InterpretationRunner",
    "ReportingAgent",
    "run_pipeline",
]

_EXPORTS = {
    "ConfirmationAgent": ("agents.confirmation_agent", "ConfirmationAgent"),
    "ConfirmationDecision": ("agents.confirmation_agent", "ConfirmationDecision"),
    "CorrelationAgent": ("agents.correlation_agent", "CorrelationAgent"),
    "CorrelationBundle": ("agents.correlation_agent", "CorrelationBundle"),
    "DetectionAgent": ("agents.detection_agent", "DetectionAgent"),
    "InterpretationRunner": ("agents.interpretation_agent", "InterpretationRunner"),
    "ReportingAgent": ("agents.reporting_agent", "ReportingAgent"),
    "run_pipeline": ("agents.pipeline", "run_pipeline"),
}


def __getattr__(name: str):
    if name not in _EXPORTS:
        raise AttributeError(f"module 'agents' has no attribute {name!r}")
    mod_name, attr = _EXPORTS[name]
    mod = __import__(mod_name, fromlist=[attr])
    return getattr(mod, attr)
