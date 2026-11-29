# Dashboard EVA-Guard (React + FastAPI)

Interface web React (Vite) connectée à l'API FastAPI ([dashboard/api.py](file:///home/vboxuser/EVA-Guard/dashboard/api.py)) pour explorer les runs expérimentaux (`data/raw/run_*.csv`), visualiser les métriques P2P / Système / RPC et exécuter le pipeline complet des agents.

## Démarrage rapide (mode production — un seul serveur)

Depuis la racine du dépôt :

```bash
# 1. Construire le bundle React (une fois)
cd dashboard && npm install && npm run build && cd ..

# 2. Lancer l'API + le frontend React compilé
.venv/bin/uvicorn dashboard.api:app --host 0.0.0.0 --port 8000
```

Puis ouvrir `http://127.0.0.1:8000`.

## Démarrage en mode développement (Vite hot-reload)

Terminal 1 (backend FastAPI) :
```bash
.venv/bin/uvicorn dashboard.api:app --reload --port 8000
```

Terminal 2 (frontend React Vite) :
```bash
cd dashboard && npm run dev
```

Puis ouvrir `http://127.0.0.1:5173` (proxy automatique `/api` -> `127.0.0.1:8000`).
