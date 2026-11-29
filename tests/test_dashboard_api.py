"""Tests de l'API FastAPI du dashboard EVA-Guard."""
from __future__ import annotations

from fastapi.testclient import TestClient

from agents.adapter import LEAKY_KEYS
from agents.interpretation_agent import InterpretationRunner
from dashboard.api import app


def test_dashboard_health_runs_and_series(col):
    app.state.interpreter = InterpretationRunner(collection=col, allow_fallback=True)
    client = TestClient(app)

    h = client.get("/api/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"
    assert h.json()["runs_count"] >= 1

    spa = client.get("/")
    assert spa.status_code == 200
    assert "EVA-Guard" in spa.text

    runs = client.get("/api/runs")
    assert runs.status_code == 200
    names = [r["name"] for r in runs.json()]
    assert "run_dos_p2p_high_dos_high_01.csv" in names

    # Sécurité path traversal
    assert client.get("/api/runs/..%2F..%2Fetc%2Fpasswd/series").status_code == 404

    series_res = client.get("/api/runs/run_dos_p2p_high_dos_high_01.csv/series")
    assert series_res.status_code == 200
    payload = series_res.json()
    assert payload["series"]
    first = payload["series"][0]
    for leaky in (LEAKY_KEYS - {"timestamp"}):
        assert leaky not in first


def test_dashboard_examples_and_analyze_pipeline(col):
    app.state.interpreter = InterpretationRunner(collection=col, allow_fallback=True)
    client = TestClient(app)

    ex_res = client.get("/api/examples")
    assert ex_res.status_code == 200
    examples = ex_res.json()
    assert len(examples) == 3

    # Exemple normal
    r_norm = client.post("/api/analyze", json={"sample": examples[0]["sample"], "use_llm": False})
    assert r_norm.status_code == 200
    assert r_norm.json()["status"] == "NORMAL"

    # Exemple DoS P2P
    r_dos = client.post("/api/analyze", json={"sample": examples[1]["sample"], "use_llm": False})
    assert r_dos.status_code == 200
    dos_json = r_dos.json()
    assert dos_json["status"] == "CONFIRMEE"
    assert dos_json["attack_type"] == "DOS_P2P"
    assert dos_json["interpretation"]["sources_used"]

    # Analyse directe d'un instant dans un run Eclipse
    r_ecl = client.post(
        "/api/analyze",
        json={
            "run_name": "run_eclipse_test_eclipsetest01.csv",
            "timestamp": "2026-11-19T12:42:11",
            "use_llm": False,
        },
    )
    assert r_ecl.status_code == 200
    ecl_json = r_ecl.json()
    assert ecl_json["status"] == "CONFIRMEE"
    assert ecl_json["attack_type"] == "ECLIPSE"
