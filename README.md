# EVA-Guard 🛡️

**Détection et confirmation agentiques des attaques ciblant les nœuds Ethereum**

EVA-Guard est un prototype de cybersécurité complet pour surveiller un nœud Ethereum Geth, détecter les anomalies par Machine Learning et règles heuristiques, formuler une hypothèse d'attaque via un LLM enrichi par RAG (ChromaDB + Groq), corréler les preuves observables sur une fenêtre temporelle multi-source (`±60 s`), appliquer une règle de confirmation déterministe et restituer la décision dans un **dashboard SOC React + FastAPI**.

> **Principe clé : détecter une anomalie ne signifie pas confirmer une attaque.** Le modèle ML et le LLM proposent uniquement une hypothèse ; la confirmation finale (`CONFIRMEE`, `NON_CONFIRMEE`, `INDETERMINEE`) repose sur la corrélation multi-source et une règle explicite traçable.





https://github.com/user-attachments/assets/9d5325f1-8b14-4ec1-98a8-3a966c0f7bc6


---

## 📌 Table des matières

- [Architecture du pipeline](#-architecture-du-pipeline)
- [Agents spécialisés](#-agents-spécialisés)
- [Banc expérimental, datasets & métriques collectées](#-banc-expérimental-datasets--métriques-collectées)
- [Modèles ML & résultats d'évaluation](#-modèles-ml--résultats-dévaluation)
- [Base de connaissances & RAG](#-base-de-connaissances--rag)
- [Règles de corrélation et de confirmation](#-règles-de-corrélation-et-de-confirmation)
- [Dashboard SOC (React + FastAPI)](#-dashboard-soc-react--fastapi)
- [Structure réelle du dépôt](#-structure-réelle-du-dépôt)
- [Installation et démarrage](#-installation-et-démarrage)
- [Tests automatisés](#-tests-automatisés)
- [Sécurité, limites & références](#-sécurité-limites--références)

---

## 🏗️ Architecture du pipeline

```mermaid
flowchart TD
    A[Réseau privé Geth 1.13.15 - 5 nœuds] --> B[Collecte 5s : 33 métriques P2P / Système / RPC]
    B --> C[Détection hybride : Random Forest 29 features + Règle Eclipse]
    C -->|Normal| N[NORMAL - Aucun appel LLM]
    C -->|MLAlert| D[Interprétation : RAG ChromaDB 123 chunks + Groq LLM]
    D --> E[Corrélation temporelle ±60s sans fuite de labels]
    E --> F[Confirmation : Règle déterministe multi-familles]
    F -->|Preuves suffisantes| G[CONFIRMEE]
    F -->|Preuves insuffisantes / Contradiction| H[INDETERMINEE]
    F -->|Rejetée| I[NON_CONFIRMEE]
    G --> J[Restitution KB08 & Dashboard React/FastAPI]
    H --> J
    I --> J
```

---

## 🤖 Agents spécialisés

| Agent | Module | Responsabilité | Sortie |
|---|---|---|---|
| **1. Détection** | [agents/detection_agent.py](agents/detection_agent.py) (`ml/detector.py`) | Analyse un échantillon via `RandomForest` (DoS) + règle `p2p_all_inbound` (Eclipse) et convertit en `MLAlert` (`agents/adapter.py`) | `hypothese`, `score` `[0..1]`, `methode`, `MLAlert` |
| **2. Interprétation** | [agents/interpretation_agent.py](agents/interpretation_agent.py) (`rag/interpreter.py`) | Recherche anti-biais dans ChromaDB et génère une hypothèse argumentée via Groq (ou mode repli RAG seul `--no-llm`) | `Interpretation` JSON (`hypothesis`, `confidence`, `sources_used`, `evidence_to_verify`) |
| **3. Corrélation** | [agents/correlation_agent.py](agents/correlation_agent.py) | Agrège les mesures dans `[t0 - 60s, t0 + 60s]`, supprime `LEAKY_KEYS`, évalue 9 familles d'indices et détecte les contradictions (`FP_007`/`FP_008`) | `CorrelationBundle` (`surfaces_drifting`, `families_triggered`, `trends`, `contradictions`) |
| **4. Confirmation** | [agents/confirmation_agent.py](agents/confirmation_agent.py) | Applique une règle fixe et traçable (exige fenêtre `>= 3` mesures, absence de contradiction, corroboration multi-source) | `ConfirmationDecision` (`CONFIRMEE` \| `NON_CONFIRMEE` \| `INDETERMINEE`) |
| **5. Restitution** | [agents/reporting_agent.py](agents/reporting_agent.py) | Génère le rapport lisible, la gravité et les vérifications/actions préventives issues de `KB08` | Rapport complet JSON + synthèse textuelle |

Orchestrateur séquentiel : [agents/pipeline.py](agents/pipeline.py) (`run_pipeline()`).

---

## 🔎 Banc expérimental, datasets & métriques collectées

### Infrastructure (`infra/`, `collect/`, `attacks/`)
- **Client** : Geth `1.13.15` sur réseau privé local à **5 nœuds** (sans Docker ; nœud victime `node2` sur RPC `8546` et métriques `6062`).
- **Fréquence de collecte** : toutes les **5 secondes** (`collect/collect.py`), sous charge applicative générée par `collect/traffic.py`.
- **Jeu brut** : **33 métriques numériques** (+ `timestamp` et `label` expérimental) réparties sur 3 surfaces :
  - **P2P (15)** : `p2p_n_peers`, `p2p_n_inbound`, `p2p_n_outbound`, `p2p_joined`, `p2p_left`, `p2p_churn`, `p2p_sync_lag`, `p2p_in_kbps`, `p2p_out_kbps`, `p2p_tcp_established`, `p2p_tcp_syn_recv`, `p2p_tcp_time_wait`, `p2p_log_warn`, `p2p_log_error`, `p2p_log_peer_search`.
  - **Système (9)** : `host_cpu_geth`, `host_rss_geth_mb`, `host_threads_geth`, `host_fds_geth`, `host_cpu_sys`, `host_mem_sys_pct`, `host_swap_pct`, `host_load1`, `host_lo_kbps`.
  - **RPC & Synchro (9)** : `api_lat_blocknumber_ms`, `api_lat_peercount_ms`, `api_lat_getblock_ms`, `api_lat_peers_ms`, `api_ok_ratio`, `api_block`, `api_is_syncing`, `api_txpool_pending`, `api_txpool_queued`.

### Campagnes collectées (`data/raw/`) et médianes observées

| Fichier (`data/raw/`) | Lignes | `p2p_n_peers` (in/out) | `p2p_in_kbps` | `p2p_tcp_established` | `host_fds_geth` | `host_rss_geth_mb` | `host_cpu_geth` | `host_load1` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `run_normal_mixed_20261119_085512.csv` | 360 | 4 (0 / 4) | 4.34 | 4.0 | 81 | 72.6 | 2.4% | 1.04 |
| `run_normal_mixed2_20261119_094757.csv` | 360 | 4 (0 / 4) | 5.03 | 4.0 | 81 | 78.5 | 2.2% | 1.38 |
| `run_dos_test_dostest01.csv` | 20 | 4 (0 / 4) | 187.84 | 23.0 | 100 | 84.3 | 4.15% | 1.18 |
| `run_dos_p2p_low_dos_low_01.csv` | 42 | 4 (0 / 4) | 23.73 | 9.0 | 86 | 85.2 | 1.0% | 0.78 |
| `run_dos_p2p_medium_dos_medium_01.csv` | 54 | 4 (0 / 4) | 195.62 | 24.0 | 100 | 89.1 | 2.2% | 0.88 |
| `run_dos_p2p_high_dos_high_01.csv` | 42 | 4 (0 / 4) | 942.20 | 59.5 (max 104) | 130 | 90.8 | 2.0% | 0.16 |
| `run_eclipse_test_eclipsetest01.csv` | 40 | 4 (4 / 0) | 1.05 | 4.0 | 79 | 65.05 | 0.2% | 3.97 |

> **Constats expérimentaux clés (`KB09`)** :
> - Sous **DoS P2P** sur ce banc, `host_cpu_geth` reste faible (`~1–4%`) et `api_ok_ratio` reste à `1.0`. Le signal réel réside dans la hausse conjointe de `p2p_in_kbps` (`x5` à `x200`), `p2p_tcp_established` (`9` à `104`), `host_fds_geth` (`86` à `131`), `host_rss_geth_mb` (`85` à `91`) et `host_lo_kbps`.
> - Sous **Eclipse**, `p2p_n_peers` reste à `4` mais la composition s'inverse complètement (`p2p_n_outbound = 0`, `p2p_n_inbound = 4`), accompagnée d'un `p2p_churn = 4` au basculement et d'une hausse de `host_load1` (`3.97`) / `host_cpu_sys` (`21.55%`).

La baseline de référence sauvegardée dans [ml/models/baseline.json](ml/models/baseline.json) contient les médianes normales sur 33 métriques.

---

## 📊 Modèles ML & résultats d'évaluation

### Détecteur hybride ([ml/detector.py](ml/detector.py), [ml/final.py](ml/final.py))
- **Branche Eclipse (règle prioritaire)** : `p2p_all_inbound = (p2p_n_outbound == 0) & (p2p_n_peers > 0)`. Sur `merged_eclipse_test_eclipsetest01.csv`, cette règle couvre **81.2%** des 32 fenêtres d'attaque (`ml/evaluation/eclipse_regle.txt`).
- **Branche DoS P2P (Random Forest)** : `RandomForestClassifier(n_estimators=300, max_depth=8, class_weight="balanced")` ([ml/models/rf_dos_final.joblib](ml/models/rf_dos_final.joblib)) sur **29 features** ([ml/models/features_final.joblib](ml/models/features_final.joblib), incluant `host_overload`, `p2p_all_inbound`, `api_lat_blocknumber_ms_avg5`, `api_lat_peers_ms_avg5`), entraîné avec **300 échantillons synthétiques** par interpolation linéaire (`a ∈ [0.05, 0.60]`) entre normal et DoS.

### Comparatif d'évaluation (*Leave-One-File-Out*, `ml/evaluation/`)

| Configuration | Accuracy | Rappel `dos_low` | Rappel `dos_medium` | Rappel `dos_high` | Rappel `dos_test` | Faux positifs (normal, 732 lignes) | Source |
|---|---:|---:|---:|---:|---:|---:|---|
| **Random Forest final (avec augmentation)** | **1.000** (872 lignes) | **1.00** (37) | **1.00** (49) | **1.00** (37) | **1.00** (17) | **0.000** (0/732) | [loo_final.txt](ml/evaluation/loo_final.txt) |
| Random Forest sans augmentation | — | 0.00 (37) | 1.00 (49) | 1.00 (37) | 1.00 (17) | 0.000 (0/732) | [loo_sans_augmentation.txt](ml/evaluation/loo_sans_augmentation.txt) |
| Isolation Forest (`contamination=0.01`) | — | 0.00 | 0.00 | 0.00 | 0.00 | 0.000–0.003 | [loo_isolation_forest.txt](ml/evaluation/loo_isolation_forest.txt) |
| Isolation Forest (`contamination=0.05`) | — | 0.03 | 0.98 | 0.97 | 0.94 | 0.058–0.070 | [loo_isolation_forest.txt](ml/evaluation/loo_isolation_forest.txt) |

L'étude de sensibilité ([ml/evaluation/sensitivity.txt](ml/evaluation/sensitivity.txt)) confirme un rappel de `1.00` sur `dos_low` et `0.000` faux positif sur les 3 graines pour les plages d'interpolation `0.05–0.3`, `0.05–0.6` et `0.2–0.6`.

---

## 📚 Base de connaissances & RAG

- **Corpus (`rag/data/`)** : **9 fiches Markdown** (`01_attack_eclipse.md` à `09_testbed_experimental_signatures.md`) couvrant les playbooks Eclipse/DoS, 8 diagnostics différentiels de faux positifs (`FP_001` à `FP_008`), les scénarios, le dictionnaire des métriques, la baseline, les règles de décision, les recommandations et les signatures expérimentales du banc.
- **Index vectoriel** : **123 chunks** indexés dans ChromaDB (`chroma_db/`, collection `eva_guard_kb`, similarité cosinus, embeddings `paraphrase-multilingual-MiniLM-L12-v2`).
- **Récupération anti-biais ([rag/retriever.py](rag/retriever.py))** : extrait systématiquement 6 rôles distincts (`open`, `support`, `counter`, `benign`, `rules`, `metrics`) avec filtrage par `target_agent` afin d'éviter la confirmation aveugle du détecteur ML.
- **Modèle LLM** : Groq (`openai/gpt-oss-120b` par défaut, surchargeable par `EVA_LLM_MODEL` ou `GROQ_MODEL` dans `.env`).

---

## 🔍 Traçabilité des Agents & LLMOps

EVA-Guard intègre une suite complète d'observabilité LLMOps pour auditer les latences de décision et certifier la fidélité du RAG :

### 1. Traces d'exécution & Latences OpenTelemetry ([agents/telemetry.py](agents/telemetry.py))
- Chaque étape de la chaîne multi-agents est encapsulée dans un span OpenTelemetry (`TracerProvider`, `SimpleSpanProcessor`, `InMemorySpanExporter`) :
  - **`1_detection_ml`** (`DetectionAgent`) : temps de passage du modèle hybride (règle Eclipse / Random Forest, typiquement `< 1 ms`).
  - **`2_interpretation_rag_llm`** (`InterpretationAgent`) : recherche vectorielle ChromaDB + inférence Groq LLM (ou extraction RAG hors-ligne).
  - **`3_correlation_multisource`** (`CorrelationAgent`) : requêtage temporel $\pm 60\,\text{s}$ sur les séries temporelles et détection multi-surfaces.
  - **`4_confirmation_rules`** (`ConfirmationAgent`) : application déterministe des règles expertes (`< 2 ms`).
  - **`5_reporting_kb08`** (`ReportingAgent`) : génération du bulletin SOC et des recommandations d'atténuation.
- **Diagramme en cascade (Waterfall)** : Le Dashboard SOC affiche en temps réel les barres de latence relatives et absolues de chaque agent.

### 2. Évaluation de la fidélité RAG (Inspiré de Ragas / TruLens, [rag/evaluator.py](rag/evaluator.py))
- **Context Precision (ChromaDB)** : Mesure quantitativement la pertinence des extraits documentaires récupérés dans les fiches `KB01–09` par rapport à l'attaque cible (proportion des chunks utiles et *Mean Reciprocal Rank* MRR du premier chunk discriminant).
- **Faithfulness (Anti-Hallucination)** :
  - *Anti-hallucination de métriques* : Vérifie que toutes les métriques suggérées par le LLM dans `evidence_to_verify` existent réellement dans la télémétrie reçue.
  - *Authenticité des citations* : Vérifie que les identifiants de scénarios (`SCN_*`, `FP_*`, `KB*`) cités dans le raisonnement proviennent strictement des sources extraites par le retriever anti-biais.
  - *Grounding global* : Score composite calculé et affiché dans l'interface SOC pour chaque alerte analysée.

---

## ⚖️ Règles de corrélation et de confirmation

### Prévention des fuites de vérité terrain
`LEAKY_KEYS` (`label`, `attack_name`, `attack_intensity`, `attack_active`, `traffic_profile`, `traffic_mult`) est supprimé avant l'appel à l'agent d'interprétation, à la corrélation et dans les réponses de l'API dashboard.

### Familles d'indices évaluées ([agents/correlation_agent.py](agents/correlation_agent.py))
- **Surface `P2P`** : `P2P_COMPOSITION` (`p2p_n_outbound == 0` ou chute de `p2p_n_peers` sur `>= 3` intervalles consécutifs), `P2P_CHURN`, `P2P_VOLUME` (`p2p_in_kbps >= max(18.0, 4 * base)` soutenu), `P2P_CONNEXIONS` (`p2p_tcp_established >= max(base + 3, 1.8 * base)` ou `p2p_tcp_syn_recv`), `P2P_LOGS`.
- **Surface `SYSTEM`** : `SYS_RESSOURCES` (`host_fds_geth >= base + 3`, `host_rss_geth_mb`, `host_lo_kbps`), `SYS_CPU` (`host_cpu_geth` ou couple `host_load1`/`host_cpu_sys`).
- **Surface `RPC`** : `RPC_SYNC` (tendance de `p2p_sync_lag`), `RPC_LATENCE` (`api_lat_*`, `api_ok_ratio < 0.95`).

### Règles de décision ([agents/confirmation_agent.py](agents/confirmation_agent.py))
- `RULE_MIN_WINDOW` → **`INDETERMINEE (INSUFFISANT)`** si `< 3` mesures dans la fenêtre temporelle.
- `RULE_CONTRADICTION` → **`INDETERMINEE (CONTRADICTOIRE)`** si `p2p_sync_lag` décroît (`FP_007`/`FP_008`), si les pairs sortants se rétablissent dans la fenêtre, ou si DoS et Eclipse coexistent.
- `RULE_DOS_P2P_MULTISOURCE` → **`CONFIRMEE`** si `score ML >= 0.5`, `>= 2` surfaces en dérive dont `P2P` (`P2P_VOLUME` ou `P2P_CONNEXIONS`) + impact collatéral (`SYS_RESSOURCES`, `SYS_CPU` ou `RPC_LATENCE`).
- `RULE_ECLIPSE_CORROBORATED` → **`CONFIRMEE`** si `score ML >= 0.5`, `P2P_COMPOSITION` persistante (`>= 3` intervalles) + au moins un signal secondaire (`P2P_CHURN`, `RPC_SYNC`, `SYS_CPU` ou `P2P_LOGS`).
- Absence totale de famille concordante (`score < 0.7` pour DoS ou aucune composition/indice pour Eclipse) → **`NON_CONFIRMEE (REJETEE)`**.

---

## 🖥️ Dashboard SOC (React + FastAPI)

Le dashboard dans [dashboard/](dashboard/) combine une API FastAPI ([dashboard/api.py](dashboard/api.py)) et une interface React 18 + Vite 6 ([dashboard/src/](dashboard/src/)) :

- **Endpoints API** :
  - `GET /api/health` — état API, ChromaDB, baseline, configuration Groq et nombre de runs.
  - `GET /api/baseline` — médianes normales (`ml/models/baseline.json`).
  - `GET /api/runs` & `GET /api/runs/{run_name}/series` — séries temporelles nettoyées + prédictions ML par instant.
  - `GET /api/examples` — 3 échantillons de démonstration.
  - `POST /api/analyze` — exécute le pipeline complet des 5 agents sur un instant d'un run ou un échantillon personnalisé.
- **Interface utilisateur** :
  - **Télémétrie multi-source** : 4 graphiques SVG interactifs (P2P débit/TCP, composition des pairs, système fds/RSS/CPU, RPC/sync lag) avec lignes de baseline et marqueurs ML.
  - **Décision & Trace des Agents** : barre de flux en 5 étapes, grille 2×2 détaillée (Détection, Interprétation RAG/LLM, Corrélation `±60 s`, Confirmation) et restitution KB08 pleine largeur.

---

## 📁 Structure réelle du dépôt

```text
EVA-Guard/
├── README.md
├── requirements.txt
├── pytest.ini
├── .env.example
├── agents/
│   ├── __init__.py
│   ├── adapter.py                 # Conversion detect_one() -> MLAlert & calcul baseline
│   ├── detection_agent.py         # Wrapper agent de détection ML
│   ├── interpretation_agent.py    # Wrapper agent d'interprétation RAG + Groq (avec repli)
│   ├── correlation_agent.py       # Corrélation temporelle multi-source ±60s
│   ├── confirmation_agent.py      # Règles de décision déterministes
│   ├── reporting_agent.py         # Restitution explicable & recommandations KB08
│   └── pipeline.py                # Orchestrateur séquentiel & CLI
├── ml/
│   ├── detector.py                # Inférence temps réel / batch (RF + règle Eclipse)
│   ├── final.py                   # Entraînement du modèle final avec augmentation
│   ├── models/                    # rf_dos_final.joblib, features_final.joblib, baseline.json
│   └── evaluation/                # loo_final.txt, sensitivity.txt, eval_interpreter.py, exemples_detection.json
├── rag/
│   ├── embeddings.py              # MiniLM multilingue ou HashingEmbedding hors-ligne
│   ├── ingest.py                  # Découpage & indexation Markdown -> ChromaDB
│   ├── retriever.py               # Récupération anti-biais (6 rôles)
│   ├── interpreter.py             # Agent d'interprétation Groq + RAG
│   └── data/                      # 01_*.md .. 09_*.md (base de connaissances)
├── chroma_db/                     # Base vectorielle locale générée (ignorée par Git)
├── dashboard/
│   ├── api.py                     # API FastAPI + serveur SPA
│   ├── package.json               # React 18, Vite 6, lucide-react
│   └── src/                       # App.jsx, TelemetryChart.jsx, AgentTrace.jsx, index.css
├── collect/                       # collect.py, traffic.py, merge.py, run_normal.sh
├── attacks/                       # Scénarios dos_p2p/, eclipse/, rpc_flooding/
├── infra/                         # Scripts réseau privé Geth (setup/start/stop/reconnect)
├── data/
│   ├── raw/                       # CSV bruts des campagnes (suivis via Git LFS)
│   └── merged/                    # CSV fusionnés (suivis via Git LFS)
└── tests/
    ├── conftest.py
    ├── test_kb_integrity.py       # 19 tests d'intégrité de la base KB
    ├── test_retrieval.py          # 13 tests de récupération RAG
    ├── test_agents_pipeline.py    # 6 tests unitaires & bout-en-bout des agents
    ├── test_dashboard_api.py      # 2 tests FastAPI + SPA
    └── test_groq_connection.py    # 2 tests API Groq (exécutés si GROQ_API_KEY définie)
```

---

## ⚙️ Installation et démarrage

### 1. Environnement Python
```bash
git clone https://github.com/maryem37/EVA-Guard.git
cd EVA-Guard
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configuration LLM (optionnelle pour le mode repli)
```bash
cp .env.example .env
# Renseigner GROQ_API_KEY=... dans .env (sinon le pipeline utilise le mode repli RAG seul)
```

### 3. Lancer le Dashboard SOC (React + FastAPI)
```bash
# Construire le frontend React (une fois, ou après modification de dashboard/src/)
cd dashboard && npm install && npm run build && cd ..

# Lancer le serveur (API + interface React sur http://127.0.0.1:8000)
.venv/bin/uvicorn dashboard.api:app --host 0.0.0.0 --port 8000
```
Mode développement avec rechargement à chaud (`http://127.0.0.1:5173`) :
```bash
.venv/bin/uvicorn dashboard.api:app --reload --port 8000
cd dashboard && npm run dev
```

### 4. Suivi des métriques et expériences avec MLflow
EVA-Guard intègre un serveur de tracking **MLflow** avec base SQLite (`mlflow.db`) et stockage des artefacts (`mlruns/`) pour auditer les paramètres, hyperparamètres du Random Forest, courbes d'évaluation et versions de modèles.

```bash
# 1. Entraîner le détecteur et consigner les métriques dans MLflow
.venv/bin/python ml/train_mlflow.py

# 2. Démarrer le serveur MLflow UI (accessible sur http://127.0.0.1:5000)
./scripts/run_mlflow.sh
```
Le Dashboard SOC affiche un badge cliquable **📊 MLflow UI** dans la barre supérieure pour ouvrir directement l'interface de suivi des métriques.

### 5. Exécuter le pipeline en ligne de commande
```bash
# Avec Groq (si GROQ_API_KEY est définie)
.venv/bin/python -m agents.pipeline ml/evaluation/exemples_detection.json

# Hors-ligne (RAG seul, sans appel LLM)
.venv/bin/python -m agents.pipeline ml/evaluation/exemples_detection.json --no-llm
```

---

## 🧪 Tests automatisés

```bash
.venv/bin/python -m pytest -v
```

État vérifié sur le dépôt : **44 tests collectés** — **42 passed, 2 skipped** (les 2 tests de `test_groq_connection.py` sont ignorés automatiquement si `GROQ_API_KEY` n'est pas configurée). Pour tester la plomberie RAG sans charger le modèle d'embedding, utiliser `EVA_FAKE_EMBED=1`.

---

## 🛡️ Sécurité, limites & références

- Les scénarios d'attaque doivent être exécutés uniquement en laboratoire isolé sur le réseau privé contrôlé.
- Les résultats actuels reposent sur un banc local à 4 pairs (`maxpeers` réduit) où l'attaquant DoS génère du trafic sur la boucle locale (`host_lo_kbps` élevé) et sur une seule campagne Eclipse ; les seuils de corrélation sont documentés et calibrés explicitement avant évaluation.
- **Références scientifiques** :
  1. **Houssel et al. — eX-NIDS (2026).** *Computers & Electrical Engineering*, 129, 110826.
  2. **Rehman et al. — Eclipse Attack Detection (2026).** *Journal of Network and Computer Applications*, 246, 104416.
  3. **Rosa-Bilbao et al. — Ethereum CEP Monitoring (2025).** *Computer Standards & Interfaces*, 91, 103882.

---

**EVA-Guard — Observer, détecter, corroborer, confirmer.**
