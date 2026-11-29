#!/usr/bin/env bash
# Script de lancement du serveur MLflow UI pour EVA-Guard
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

cd "${ROOT_DIR}"

VENV_BIN="${ROOT_DIR}/.venv/bin"
if [ ! -d "${VENV_BIN}" ]; then
  echo "Erreur : environnement virtuel non trouvé dans .venv"
  exit 1
fi

PORT=${MLFLOW_PORT:-5000}
HOST=${MLFLOW_HOST:-0.0.0.0}
DB_PATH="${ROOT_DIR}/mlflow.db"
ARTIFACTS_PATH="${ROOT_DIR}/mlruns"

echo "=========================================="
echo " Démarrage du serveur MLflow UI EVA-Guard"
echo " Backend Store : sqlite:///${DB_PATH}"
echo " Artifacts     : ${ARTIFACTS_PATH}"
echo " URL d'accès   : http://${HOST}:${PORT}"
echo "=========================================="

exec "${VENV_BIN}/mlflow" ui \
  --backend-store-uri "sqlite:///${DB_PATH}" \
  --default-artifact-root "${ARTIFACTS_PATH}" \
  --host "${HOST}" \
  --port "${PORT}"
