# AEVRIT 2.1 — Known Limitations

1. **Hashed Vectors vs. Semantic Embeddings**: `backend/knowledge/embeddings.py` uses deterministic `zlib.crc32` hashed subword/word projections (`128` dims) rather than neural embeddings (`BGE-small` / `MiniLM`). It excels at zero-VRAM lexical/morphological matching (`P@5 = 1.0` on topical terms) but does not match unrelated synonyms.
2. **Deterministic Template Multi-Agent & DAG Handlers**: `backend/agents/coordinator.py` and `backend/tasks/planner.py` use deterministic specialist selection and predefined Python tool handlers rather than autonomous LLM-driven dynamic replanning.
3. **Local LLM Unverified on Hardware**: Ollama is not installed on the qualification machine, so local quantized model inference on the RTX 3050 6GB could not be benchmarked live.
4. **Desktop Launcher vs. Standalone Installer**: `AEVRIT Studio.lnk` launches `.venv\Scripts\pythonw.exe -m desktop.aevrit_desktop` (unsigned, requires local `.venv` and Edge WebView2) rather than a self-contained code-signed `.msi`/`.exe` installer.
5. **External Actions Intentionally Disabled**: `SENDS_ENABLED=False`, `PUBLISHES_ENABLED=False`, and `CALENDAR_WRITES_ENABLED=False` remain enforced because `/api/human/login` is a localhost endpoint without an out-of-band human authentication channel (2 tests in `tests/security/test_human_approval.py` remain intentionally skipped).
6. **Social Integrations**: WhatsApp, LinkedIn, and Instagram remain read-only/companion/approval-gated layers.
7. **Voice Interaction**: Explicitly out of scope for this release.
