"""Module d'explicabilité globale et locale pour le modèle ML EVA-Guard (SHAP & LIME).

Fournit :
1. SHAP TreeExplainer : calcul des valeurs de Shapley pour quantifier l'attribution globale
   et locale de chaque métrique à la prédiction DoS P2P (ex: p2p_in_kbps, host_fds_geth, p2p_tcp_established).
2. LIME TabularExplainer : explications locales linéaires de substitution (surrogate) pour
   expliquer la décision prise sur un échantillon individuel.
3. Export JSON structuré et rapports récapitulatifs pour le Dashboard SOC et l'auditabilité.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import shap
from lime import lime_tabular

_ROOT = Path(__file__).resolve().parent.parent
_MODEL_PATH = _ROOT / "ml" / "models" / "rf_dos_final.joblib"
_FEATURES_PATH = _ROOT / "ml" / "models" / "features_final.joblib"
_EVAL_DIR = _ROOT / "ml" / "evaluation"


def load_model_and_features():
    model = joblib.load(_MODEL_PATH)
    features = joblib.load(_FEATURES_PATH)
    return model, features


def compute_shap_explanations(
    model,
    X_train: pd.DataFrame,
    X_samples: pd.DataFrame,
    feature_names: list[str],
) -> dict[str, Any]:
    """Calcule les valeurs SHAP pour un ensemble d'échantillons."""
    explainer = shap.TreeExplainer(model)
    shap_values = explainer.shap_values(X_samples)

    # Pour classification binaire, shap_values peut être une liste [vals_class_0, vals_class_1] ou 3D
    if isinstance(shap_values, list):
        vals_pos = shap_values[1]
    elif len(shap_values.shape) == 3:
        vals_pos = shap_values[:, :, 1]
    else:
        vals_pos = shap_values

    # Importance globale moyenne |SHAP|
    mean_abs_shap = np.mean(np.abs(vals_pos), axis=0)
    top_indices = np.argsort(mean_abs_shap)[::-1]

    global_importance = [
        {
            "feature": feature_names[i],
            "importance": round(float(mean_abs_shap[i]), 5),
            "rank": rank + 1,
        }
        for rank, i in enumerate(top_indices[:15])
    ]

    # Explication locale pour le premier échantillon (ou chaque échantillon)
    sample_explanations = []
    for idx in range(len(X_samples)):
        sample_vals = vals_pos[idx]
        local_top = np.argsort(np.abs(sample_vals))[::-1]
        sample_explanations.append({
            "sample_index": idx,
            "top_contributors": [
                {
                    "feature": feature_names[i],
                    "value": round(float(X_samples.iloc[idx, i]), 4),
                    "shap_value": round(float(sample_vals[i]), 5),
                    "direction": "RISQUE_ATTAQUE" if sample_vals[i] > 0 else "NORMAL",
                }
                for i in local_top[:8]
            ],
        })

    return {
        "global_importance": global_importance,
        "sample_explanations": sample_explanations,
        "base_value": float(explainer.expected_value[1] if isinstance(explainer.expected_value, (list, np.ndarray)) else explainer.expected_value),
    }


def compute_lime_explanations(
    model,
    X_train: pd.DataFrame,
    sample: pd.Series | np.ndarray,
    feature_names: list[str],
    num_features: int = 8,
) -> dict[str, Any]:
    """Génère une explication locale LIME (modèle linéaire de substitution)."""
    explainer = lime_tabular.LimeTabularExplainer(
        training_data=X_train.to_numpy(),
        feature_names=feature_names,
        class_names=["NORMAL", "DOS_P2P"],
        mode="classification",
        random_state=42,
    )

    sample_arr = sample.to_numpy() if hasattr(sample, "to_numpy") else np.array(sample)
    exp = explainer.explain_instance(
        data_row=sample_arr,
        predict_fn=model.predict_proba,
        num_features=num_features,
        top_labels=1,
    )

    pred_class_idx = model.predict(sample_arr.reshape(1, -1))[0]
    pred_proba = model.predict_proba(sample_arr.reshape(1, -1))[0]

    rules = exp.as_list(label=1)
    lime_rules = [
        {
            "condition": r[0],
            "weight": round(float(r[1]), 5),
            "effect": "POUSSE_VERS_ATTAQUE" if r[1] > 0 else "POUSSE_VERS_NORMAL",
        }
        for r in rules
    ]

    return {
        "predicted_class": int(pred_class_idx),
        "predicted_proba_dos": round(float(pred_proba[1]), 4),
        "local_intercept": round(float(exp.intercept.get(1, 0.0)), 4) if hasattr(exp, "intercept") and isinstance(exp.intercept, dict) else 0.0,
        "score_r2": round(float(exp.score), 4) if hasattr(exp, "score") else 1.0,
        "rules": lime_rules,
    }


def run_explainability_suite(output_json: Path | None = None) -> dict[str, Any]:
    """Exécute l'analyse SHAP et LIME sur les données réelles et sauvegarde le rapport."""
    model, features = load_model_and_features()

    train_csv = _ROOT / "ml" / "data" / "train.csv"
    test_csv = _ROOT / "ml" / "data" / "test.csv"
    d = pd.concat([pd.read_csv(train_csv), pd.read_csv(test_csv)], ignore_index=True)
    d = d[d.y != "node_down"].copy()
    d["t"] = (d.y_bin == "attack").astype(int)
    d = d[d.y != "eclipse"]
    d = d[~d.source_file.str.contains("eclipse")]

    X = d[features].fillna(0.0)

    # Échantillons DoS et Normaux
    idx_dos = d[d["y"] == "dos_p2p"].index[:5]
    idx_normal = d[d["t"] == 0].index[:5]

    sample_indices = list(idx_dos) + list(idx_normal)
    X_samples = X.loc[sample_indices]

    print("[*] Calcul des valeurs SHAP...")
    shap_results = compute_shap_explanations(model, X, X_samples, features)

    print("[*] Calcul de l'explication locale LIME sur dos_p2p...")
    sample_dos = X.loc[idx_dos[0]]
    lime_results = compute_lime_explanations(model, X, sample_dos, features)

    report = {
        "model": "RandomForestClassifier(n_estimators=300, max_depth=8)",
        "n_features": len(features),
        "shap": shap_results,
        "lime_sample_dos": lime_results,
    }

    out_path = output_json or (_EVAL_DIR / "shap_lime_explanations.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[✓] Explications SHAP et LIME sauvegardées dans {out_path}")
    return report


if __name__ == "__main__":
    run_explainability_suite()
