"""Tests du pipeline multi-agents EVA-Guard (détection, corrélation, confirmation, restitution)."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from agents.adapter import load_baseline
from agents.confirmation_agent import ConfirmationAgent
from agents.correlation_agent import CorrelationAgent
from agents.detection_agent import DetectionAgent
from agents.interpretation_agent import InterpretationRunner
from agents.pipeline import run_pipeline
from rag.interpreter import MLAlert

ROOT = Path(__file__).resolve().parent.parent


def _examples() -> list[dict]:
    return json.loads((ROOT / "ml/evaluation/exemples_detection.json").read_text(encoding="utf-8"))


def test_detection_agent_on_examples():
    det_agent = DetectionAgent(baseline=load_baseline())
    samples = _examples()

    det_norm, alert_norm = det_agent.run(samples[0]["mesures"])
    assert det_norm["hypothese"] == "normal"
    assert alert_norm is None

    det_dos, alert_dos = det_agent.run(samples[1]["mesures"])
    assert det_dos["hypothese"] == "dos_p2p"
    assert alert_dos is not None and alert_dos.predicted_attack == "DOS_P2P"

    det_ecl, alert_ecl = det_agent.run(samples[2]["mesures"])
    assert det_ecl["hypothese"] == "eclipse"
    assert alert_ecl is not None and alert_ecl.predicted_attack == "ECLIPSE"


def test_correlation_strips_leaky_columns_and_confirms_real_dos_runs():
    corr = CorrelationAgent(data_glob="data/raw/run_*.csv", window_s=60, baseline=load_baseline())
    conf = ConfirmationAgent()

    # DoS high (from exemples_detection.json)
    dos_high_ts = "2026-11-19T11:35:49"
    win = corr.load_window(dos_high_ts)
    assert not win.empty
    for leaky in ("label", "attack_name", "attack_intensity", "attack_active"):
        assert leaky not in win.columns

    bundle = corr.correlate(dos_high_ts)
    assert {"P2P_VOLUME", "P2P_CONNEXIONS", "SYS_RESSOURCES"} <= bundle.families_triggered.keys()
    assert {"P2P", "SYSTEM"} <= set(bundle.surfaces_drifting)
    assert not bundle.contradictions

    alert = MLAlert(predicted_attack="DOS_P2P", anomaly_score=0.999, timestamp=dos_high_ts)
    decision = conf.confirm(alert, bundle)
    assert decision.status == "CONFIRMEE"
    assert decision.attack_type == "DOS_P2P"


def test_correlation_and_confirmation_on_real_dos_low_and_eclipse():
    corr = CorrelationAgent(data_glob="data/raw/run_*.csv", window_s=60, baseline=load_baseline())
    conf = ConfirmationAgent()

    # DoS low (doit être confirmé grâce à p2p_in_kbps + p2p_tcp_established + host_fds_geth)
    dos_low_ts = "2026-11-19T11:22:01"
    b_low = corr.correlate(dos_low_ts)
    assert "P2P_VOLUME" in b_low.families_triggered
    assert "P2P_CONNEXIONS" in b_low.families_triggered
    assert "SYS_RESSOURCES" in b_low.families_triggered
    d_low = conf.confirm(MLAlert(predicted_attack="DOS_P2P", anomaly_score=0.85, timestamp=dos_low_ts), b_low)
    assert d_low.status == "CONFIRMEE"

    # Eclipse test (p2p_n_outbound == 0 persistant + P2P_CHURN / SYS_CPU)
    ecl_ts = "2026-11-19T12:42:11"
    b_ecl = corr.correlate(ecl_ts)
    assert "P2P_COMPOSITION" in b_ecl.families_triggered
    assert any(f in b_ecl.families_triggered for f in ("P2P_CHURN", "SYS_CPU", "RPC_SYNC"))
    d_ecl = conf.confirm(MLAlert(predicted_attack="ECLIPSE", anomaly_score=1.0, timestamp=ecl_ts), b_ecl)
    assert d_ecl.status == "CONFIRMEE"
    assert d_ecl.attack_type == "ECLIPSE"


def test_normal_run_not_confirmed_even_if_ml_flags_anomaly():
    corr = CorrelationAgent(data_glob="data/raw/run_*.csv", window_s=60, baseline=load_baseline())
    conf = ConfirmationAgent()

    normal_ts = "2026-11-19T08:59:27"
    bundle = corr.correlate(normal_ts)
    assert not {"P2P_CONNEXIONS", "SYS_RESSOURCES", "P2P_COMPOSITION"} & bundle.families_triggered.keys()

    # Même si un détecteur isolé donnait un score élevé, la règle ne confirme jamais sans corrélation
    decision = conf.confirm(MLAlert(predicted_attack="DOS_P2P", anomaly_score=0.65, timestamp=normal_ts), bundle)
    assert decision.status in ("NON_CONFIRMEE", "INDETERMINEE")
    assert decision.status != "CONFIRMEE"


def test_confirmation_indeterminee_on_insufficient_window_or_contradiction():
    corr = CorrelationAgent(baseline=load_baseline())
    conf = ConfirmationAgent()

    # Fenêtre trop petite (1 seule mesure)
    single_row = pd.DataFrame([{
        "timestamp": "2026-11-19T15:00:00",
        "p2p_in_kbps": 1000.0,
        "p2p_tcp_established": 50,
        "host_fds_geth": 120,
    }])
    b_small = corr.correlate("2026-11-19T15:00:00", data=single_row)
    d_small = conf.confirm(MLAlert(predicted_attack="DOS_P2P", anomaly_score=0.95, timestamp="2026-11-19T15:00:00"), b_small)
    assert d_small.status == "INDETERMINEE"
    assert d_small.substatus == "INSUFFISANT"

    # Contradiction FP_008 : sync lag décroissant et retour de pairs sortants
    restart_rows = [
        {"timestamp": "2026-11-19T15:00:00", "p2p_n_peers": 4, "p2p_n_outbound": 0, "p2p_sync_lag": 20, "api_is_syncing": 1},
        {"timestamp": "2026-11-19T15:00:05", "p2p_n_peers": 4, "p2p_n_outbound": 0, "p2p_sync_lag": 15, "api_is_syncing": 1},
        {"timestamp": "2026-11-19T15:00:10", "p2p_n_peers": 4, "p2p_n_outbound": 0, "p2p_sync_lag": 10, "api_is_syncing": 1},
        {"timestamp": "2026-11-19T15:00:15", "p2p_n_peers": 4, "p2p_n_outbound": 2, "p2p_sync_lag": 5, "api_is_syncing": 1},
        {"timestamp": "2026-11-19T15:00:20", "p2p_n_peers": 4, "p2p_n_outbound": 4, "p2p_sync_lag": 1, "api_is_syncing": 0},
    ]
    b_restart = corr.correlate("2026-11-19T15:00:10", data=restart_rows)
    assert b_restart.contradictions
    d_restart = conf.confirm(MLAlert(predicted_attack="ECLIPSE", anomaly_score=1.0, timestamp="2026-11-19T15:00:10"), b_restart)
    assert d_restart.status == "INDETERMINEE"
    assert d_restart.substatus == "CONTRADICTOIRE"


def test_end_to_end_pipeline_no_llm(col):
    samples = _examples()
    interp = InterpretationRunner(collection=col, allow_fallback=True)

    res_norm = run_pipeline(samples[0], use_llm=False, interpreter=interp)
    assert res_norm["status"] == "NORMAL"

    res_dos = run_pipeline(samples[1], use_llm=False, interpreter=interp)
    assert res_dos["status"] == "CONFIRMEE"
    assert res_dos["attack_type"] == "DOS_P2P"
    assert res_dos["interpretation"]["sources_used"]
    assert res_dos["verifications_recommandees"]

    res_ecl = run_pipeline(samples[2], use_llm=False, interpreter=interp)
    assert res_ecl["status"] == "CONFIRMEE"
    assert res_ecl["attack_type"] == "ECLIPSE"
    assert res_ecl["interpretation"]["sources_used"]
    assert "Statut : CONFIRMEE" in res_ecl["summary_text"]
