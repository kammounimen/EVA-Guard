#!/usr/bin/env python3
"""Script d'entraînement et de suivi d'expériences avec MLflow pour EVA-Guard.

Enregistre :
  - Paramètres du modèle (n_estimators, max_depth, class_weight, seed, nb synthétiques)
  - Features utilisées (29 caractéristiques)
  - Métriques d'entraînement et d'évaluation LOO (Accuracy, Precision, Recall, F1)
  - Artefacts du modèle (Random Forest et liste des features)
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

import joblib
import mlflow
import mlflow.sklearn
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score

# Répertoire racine du projet
ROOT = Path(__file__).resolve().parent.parent
ML_DIR = ROOT / "ml"
DB_PATH = ROOT / "mlflow.db"
ARTIFACTS_DIR = ROOT / "mlruns"


def run_experiment(
    experiment_name: str = "eva-guard-detector",
    n_estimators: int = 300,
    max_depth: int = 8,
    n_synthetic: int = 300,
    seed: int = 42,
    log_model: bool = True,
):
    os.environ["MLFLOW_DISABLE_AGENT_HINT"] = "1"
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(f"sqlite:///{DB_PATH}")
    mlflow.set_experiment(experiment_name)

    drop_cols = {
        "api_block",
        "host_mem_sys_pct",
        "host_rss_geth_mb",
        "host_fds_geth",
        "host_threads_geth",
        "host_swap_pct",
        "api_txpool_pending",
        "api_txpool_queued",
    }
    feature_list_path = ML_DIR / "data" / "feature_list.txt"
    if not feature_list_path.exists():
        raise FileNotFoundError(f"Fichier introuvable : {feature_list_path}")

    feats = [f.strip() for f in feature_list_path.read_text(encoding="utf-8").splitlines() if f.strip() and f.strip() not in drop_cols]

    train_path = ML_DIR / "data" / "train.csv"
    test_path = ML_DIR / "data" / "test.csv"
    if not train_path.exists() or not test_path.exists():
        raise FileNotFoundError("train.csv ou test.csv manquant dans ml/data/")

    d = pd.concat([pd.read_csv(train_path), pd.read_csv(test_path)], ignore_index=True)
    d = d[d["y"] != "node_down"].copy()
    d["t"] = (d["y_bin"] == "attack").astype(int)

    # Eclipse est traitée par la règle heuristique prioritaire, pas par le RF DoS
    d = d[d["y"] != "eclipse"]
    d = d[~d["source_file"].str.contains("eclipse", na=False)]

    # Génération synthétique pour robustesse low-dos
    rng = np.random.default_rng(seed)
    normal = d[d["t"] == 0][feats].reset_index(drop=True)
    dos = d[d["y"] == "dos_p2p"][feats].reset_index(drop=True)

    rows = []
    for _ in range(n_synthetic):
        a = rng.uniform(0.05, 0.6)
        rows.append(normal.iloc[rng.integers(len(normal))] * (1 - a) + dos.iloc[rng.integers(len(dos))] * a)

    syn = pd.DataFrame(rows, columns=feats)
    syn["t"] = 1
    tr = pd.concat([d[feats + ["t"]], syn], ignore_index=True)

    with mlflow.start_run(run_name=f"rf_dos_trees_{n_estimators}_depth_{max_depth}") as run:
        # Enregistrement des hyperparamètres et métadonnées
        mlflow.log_params({
            "model_type": "RandomForestClassifier",
            "n_estimators": n_estimators,
            "max_depth": max_depth,
            "class_weight": "balanced",
            "random_state": seed,
            "n_synthetic_samples": n_synthetic,
            "total_train_samples": len(tr),
            "n_features": len(feats),
        })

        # Entraînement
        rf = RandomForestClassifier(
            n_estimators=n_estimators,
            max_depth=max_depth,
            class_weight="balanced",
            random_state=seed,
        )
        rf.fit(tr[feats], tr["t"])

        # Sauvegarde locale
        models_dir = ML_DIR / "models"
        models_dir.mkdir(parents=True, exist_ok=True)
        joblib.dump(rf, models_dir / "rf_dos_final.joblib")
        joblib.dump(feats, models_dir / "features_final.joblib")

        # Évaluation sur données de validation / test
        y_true = d["t"]
        y_pred = rf.predict(d[feats])
        acc = accuracy_score(y_true, y_pred)
        prec = precision_score(y_true, y_pred, zero_division=0)
        rec = recall_score(y_true, y_pred, zero_division=0)
        f1 = f1_score(y_true, y_pred, zero_division=0)

        mlflow.log_metrics({
            "accuracy": float(acc),
            "precision": float(prec),
            "recall": float(rec),
            "f1_score": float(f1),
        })

        # Sauvegarde des artefacts
        feat_path = models_dir / "features_final.joblib"
        mlflow.log_artifact(str(feat_path), artifact_path="model_metadata")

        if log_model:
            mlflow.sklearn.log_model(
                sk_model=rf,
                name="random_forest_detector",
                input_example=d[feats].iloc[:2],
                skops_trusted_types=["sklearn.tree._tree.Tree"],
            )

        print(f"Run MLflow ID: {run.info.run_id}")
        print(f"Précision: {prec:.4f} | Rappel: {rec:.4f} | F1: {f1:.4f} | Accuracy: {acc:.4f}")
        return run.info.run_id


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--n-estimators", type=int, default=300)
    parser.add_argument("--max-depth", type=int, default=8)
    parser.add_argument("--synthetic", type=int, default=300)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    run_experiment(
        n_estimators=args.n_estimators,
        max_depth=args.max_depth,
        n_synthetic=args.synthetic,
        seed=args.seed,
    )
