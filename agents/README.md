# Agents spécialisés EVA-Guard

Pipeline séquentiel implémenté dans `agents/` :

1. `detection_agent.py` — détection ML (`ml/detector.py`) et conversion en `MLAlert` (`adapter.py`).
2. `interpretation_agent.py` — interprétation par RAG (`chroma_db`) + LLM Groq (`rag/interpreter.py`), avec mode repli `--no-llm` si aucune clé `GROQ_API_KEY` n'est définie.
3. `correlation_agent.py` — corrélation multi-source sur fenêtre temporelle (`+/- 60 s`) entre indicateurs P2P, système et RPC.
4. `confirmation_agent.py` — règle de décision explicite et déterministe (`CONFIRMEE` / `NON_CONFIRMEE` / `INDETERMINEE`).
5. `reporting_agent.py` — restitution explicable et recommandations défensives (`KB08`).
6. `pipeline.py` — orchestrateur séquentiel (`run_pipeline` et CLI `python -m agents.pipeline`).
