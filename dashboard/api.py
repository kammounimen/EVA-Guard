"""API FastAPI du dashboard EVA-Guard.

Expose les séries temporelles des runs expérimentaux, la baseline normale,
les exemples de détection et l'exécution complète du pipeline multi-agents
(Détection -> Interprétation RAG/LLM -> Corrélation -> Confirmation -> Restitution).

Lancement depuis la racine du dépôt :
    uvicorn dashboard.api:app --reload --port 8000
"""
from __future__ import annotations

import json
import math
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from agents.adapter import LEAKY_KEYS, load_baseline
from agents.confirmation_agent import ConfirmationAgent
from agents.correlation_agent import CorrelationAgent
from agents.interpretation_agent import InterpretationRunner
from agents.pipeline import run_pipeline
from agents.reporting_agent import ReportingAgent
from ml.detector import detect, prepare

_ROOT = Path(__file__).resolve().parent.parent
_RAW_DIR = _ROOT / "data" / "raw"
_EXAMPLES_PATH = _ROOT / "ml" / "evaluation" / "exemples_detection.json"
_BASELINE_PATH = _ROOT / "ml" / "models" / "baseline.json"
_DIST_DIR = Path(__file__).resolve().parent / "dist"

_SERIES_COLS = [
    "timestamp",
    "p2p_n_peers",
    "p2p_n_inbound",
    "p2p_n_outbound",
    "p2p_churn",
    "p2p_sync_lag",
    "p2p_in_kbps",
    "p2p_out_kbps",
    "p2p_tcp_established",
    "p2p_tcp_syn_recv",
    "p2p_log_error",
    "p2p_log_warn",
    "host_cpu_geth",
    "host_rss_geth_mb",
    "host_fds_geth",
    "host_cpu_sys",
    "host_load1",
    "host_lo_kbps",
    "api_lat_blocknumber_ms",
    "api_lat_getblock_ms",
    "api_ok_ratio",
    "api_block",
    "api_is_syncing",
]

app = FastAPI(title="EVA-Guard API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class AnalyzeRequest(BaseModel):
    run_name: str | None = None
    timestamp: str | None = None
    sample: dict[str, Any] | None = None
    window_s: int = Field(default=60, ge=5, le=600)
    use_llm: bool | None = None


def _clean_value(v: Any) -> Any:
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    if hasattr(v, "item"):
        return _clean_value(v.item())
    return v


def _clean_record(rec: dict[str, Any]) -> dict[str, Any]:
    return {k: _clean_value(v) for k, v in rec.items()}


def _list_run_files() -> dict[str, Path]:
    if not _RAW_DIR.exists():
        return {}
    return {p.name: p for p in sorted(_RAW_DIR.glob("run_*.csv"))}


def _read_run_csv(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, encoding="utf-8-sig")
    df.columns = [c.strip() for c in df.columns]
    # Supprime immédiatement les colonnes de vérité terrain pour éviter toute fuite
    drop_cols = [c for c in (LEAKY_KEYS - {"timestamp"}) if c in df.columns]
    if drop_cols:
        df = df.drop(columns=drop_cols)
    return df


@lru_cache(maxsize=1)
def _get_default_interpreter() -> InterpretationRunner:
    return InterpretationRunner(db_path=str(_ROOT / "chroma_db"), allow_fallback=True)


def _get_interpreter() -> InterpretationRunner:
    override = getattr(app.state, "interpreter", None)
    return override if override is not None else _get_default_interpreter()


@app.get("/api/health")
def health() -> dict[str, Any]:
    runs = _list_run_files()
    mlflow_db_path = _ROOT / "mlflow.db"
    return {
        "status": "ok",
        "llm_configured": bool(os.environ.get("GROQ_API_KEY")),
        "chroma_db_present": (_ROOT / "chroma_db").exists(),
        "baseline_present": _BASELINE_PATH.exists(),
        "runs_count": len(runs),
        "mlflow_db_present": mlflow_db_path.exists(),
        "mlflow_ui_url": "http://127.0.0.1:5000",
    }


@app.get("/api/baseline")
def get_baseline() -> dict[str, float]:
    return load_baseline(_BASELINE_PATH)


@app.get("/api/runs")
def list_runs() -> list[dict[str, Any]]:
    items = []
    for name, path in _list_run_files().items():
        try:
            df = _read_run_csv(path)
            ts = df["timestamp"].astype(str).tolist() if "timestamp" in df.columns else []
            items.append({
                "name": name,
                "n_rows": int(len(df)),
                "start": ts[0] if ts else None,
                "end": ts[-1] if ts else None,
                "p2p_in_kbps_max": _clean_value(float(df["p2p_in_kbps"].max())) if "p2p_in_kbps" in df else None,
                "p2p_n_outbound_min": _clean_value(float(df["p2p_n_outbound"].min())) if "p2p_n_outbound" in df else None,
            })
        except Exception as exc:
            items.append({"name": name, "error": str(exc)})
    return items


@app.get("/api/runs/{run_name}/series")
def get_run_series(run_name: str) -> dict[str, Any]:
    runs = _list_run_files()
    if run_name not in runs:
        raise HTTPException(status_code=404, detail=f"Run introuvable : {run_name}")
    raw_df = _read_run_csv(runs[run_name])
    if raw_df.empty:
        return {"run_name": run_name, "baseline": load_baseline(_BASELINE_PATH), "series": []}

    preds = detect(raw_df).tolist()
    prepared = prepare(raw_df)
    cols = [c for c in _SERIES_COLS if c in raw_df.columns]
    series = []
    for idx, row in raw_df[cols].iterrows():
        rec = _clean_record(row.to_dict())
        rec["timestamp"] = str(row["timestamp"])
        rec["ml_prediction"] = preds[idx]
        rec["p2p_all_inbound"] = int(prepared["p2p_all_inbound"].iloc[idx]) if "p2p_all_inbound" in prepared else 0
        series.append(rec)

    summary = {
        "n_rows": len(series),
        "ml_counts": {k: int(preds.count(k)) for k in sorted(set(preds))},
    }
    return {
        "run_name": run_name,
        "baseline": load_baseline(_BASELINE_PATH),
        "summary": summary,
        "series": series,
    }


@app.get("/api/examples")
def get_examples() -> list[dict[str, Any]]:
    if not _EXAMPLES_PATH.exists():
        return []
    raw = json.loads(_EXAMPLES_PATH.read_text(encoding="utf-8"))
    out = []
    for i, item in enumerate(raw):
        mesures = {k: v for k, v in item.get("mesures", {}).items() if k not in (LEAKY_KEYS - {"timestamp"})}
        out.append({
            "id": f"example-{i}",
            "title": f"{item.get('hypothese', 'sample').upper()} — {item.get('timestamp', '')}",
            "timestamp": item.get("timestamp"),
            "detector_hint": item.get("hypothese"),
            "score_hint": item.get("score"),
            "sample": _clean_record(mesures),
        })
    return out


@app.post("/api/analyze")
def analyze(req: AnalyzeRequest) -> dict[str, Any]:
    baseline = load_baseline(_BASELINE_PATH)
    sample = req.sample
    corr_data = None

    if req.run_name:
        runs = _list_run_files()
        if req.run_name not in runs:
            raise HTTPException(status_code=404, detail=f"Run introuvable : {req.run_name}")
        df = _read_run_csv(runs[req.run_name])
        if df.empty:
            raise HTTPException(status_code=400, detail="Run vide")
        if req.timestamp:
            matches = df[df["timestamp"].astype(str) == str(req.timestamp)]
            if matches.empty:
                raise HTTPException(status_code=404, detail=f"Horodatage introuvable : {req.timestamp}")
            row = matches.iloc[0]
        else:
            row = df.iloc[len(df) // 2]
        sample = _clean_record(row.to_dict())
        corr_data = df

    if not sample:
        raise HTTPException(status_code=400, detail="Fournissez 'sample' ou 'run_name'")

    use_llm = bool(os.environ.get("GROQ_API_KEY")) if req.use_llm is None else req.use_llm
    result = run_pipeline(
        sample,
        use_llm=use_llm,
        allow_fallback=True,
        window_s=req.window_s,
        data_glob=str(_RAW_DIR / "run_*.csv"),
        correlation_data=corr_data,
        baseline=baseline,
        interpreter=_get_interpreter(),
        correlator=CorrelationAgent(data_glob=str(_RAW_DIR / "run_*.csv"), window_s=req.window_s, baseline=baseline),
        confirmer=ConfirmationAgent(),
        reporter=ReportingAgent(),
    )
    return _clean_record(result)


if _DIST_DIR.exists():
    assets_dir = _DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Endpoint API introuvable")
        candidate = _DIST_DIR / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(_DIST_DIR / "index.html")
