"""Support OpenTelemetry et métriques de latence des agents EVA-Guard.

Fournit :
1. Un TracerProvider avec span processors pour suivre chaque étape du pipeline
   (Detection -> RAG Retrieve -> LLM Call -> Correlation -> Confirmation -> Reporting).
2. Un collecteur de traces en mémoire (InMemorySpanExporter) permettant d'extraire
   les spans sous forme structurée pour le front-end (diagramme waterfall).
3. Un chronomètre contextuel précis pour enregistrer les temps de chaque agent en ms.
"""
from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Any, Generator

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

# Initialisation du provider global EVA-Guard si non encore configuré
_RESOURCE = Resource.create({"service.name": "eva-guard-soc", "service.version": "2.0.0"})
_TRACER_PROVIDER: TracerProvider | None = None
_MEMORY_EXPORTER: InMemorySpanExporter | None = None


def get_tracer_provider() -> TracerProvider:
    global _TRACER_PROVIDER, _MEMORY_EXPORTER
    if _TRACER_PROVIDER is None:
        _TRACER_PROVIDER = TracerProvider(resource=_RESOURCE)
        _MEMORY_EXPORTER = InMemorySpanExporter()
        _TRACER_PROVIDER.add_span_processor(SimpleSpanProcessor(_MEMORY_EXPORTER))
        # N'écrase pas si déjà initialisé globalement
        try:
            trace.set_tracer_provider(_TRACER_PROVIDER)
        except Exception:
            pass
    return _TRACER_PROVIDER


def get_tracer(name: str = "eva_guard.pipeline"):
    provider = get_tracer_provider()
    return provider.get_tracer(name)


class TraceCollector:
    """Collecte les temps d'exécution et produit le waterfall JSON."""

    def __init__(self):
        self.spans: list[dict[str, Any]] = []
        self._start_perf = time.perf_counter()

    @contextmanager
    def span(self, name: str, agent: str, attributes: dict[str, Any] | None = None) -> Generator[dict[str, Any], None, None]:
        tracer = get_tracer()
        attrs = attributes or {}
        span_entry: dict[str, Any] = {
            "name": name,
            "agent": agent,
            "start_ms": round((time.perf_counter() - self._start_perf) * 1000, 2),
            "duration_ms": 0.0,
            "attributes": attrs,
        }
        start_t = time.perf_counter()
        with tracer.start_as_current_span(name, attributes={"agent": agent, **attrs}) as otel_span:
            try:
                yield span_entry
            finally:
                duration_ms = round((time.perf_counter() - start_t) * 1000, 2)
                span_entry["duration_ms"] = duration_ms
                span_entry["end_ms"] = round(span_entry["start_ms"] + duration_ms, 2)
                if otel_span:
                    otel_span.set_attribute("duration_ms", duration_ms)
                self.spans.append(span_entry)

    def to_waterfall(self) -> dict[str, Any]:
        total_duration_ms = sum(s["duration_ms"] for s in self.spans)
        # Trier par start_ms
        sorted_spans = sorted(self.spans, key=lambda s: s["start_ms"])
        max_end = max((s.get("end_ms", s["start_ms"] + s["duration_ms"]) for s in sorted_spans), default=0.0)
        return {
            "total_duration_ms": round(max_end, 2),
            "spans": sorted_spans,
            "by_agent": {
                s["agent"]: round(s["duration_ms"], 2)
                for s in sorted_spans
            },
        }
