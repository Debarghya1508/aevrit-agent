# AEVRIT 3.0 — Cognitive System Qualification Report

**Branch**: `v3/cognitive-intelligence` (branched from stable AEVRIT 2.1 `main` at `93e2bb8`)  
**Date**: 2026-12-18  
**Hardware**: Windows 11, Python 3.12, Node.js, NVIDIA RTX 3050 6GB GPU  

## 1. Executive Summary
AEVRIT 3.0 (Phases 21–30) evolves AEVRIT onto a dedicated `v3/cognitive-intelligence` branch while preserving AEVRIT 2.1 (`main` `93e2bb8`) untouched. Every external-action gate (`SENDS_ENABLED=False`, `PUBLISHES_ENABLED=False`, `CALENDAR_WRITES_ENABLED=False`) remains enforced.

## 2. Benchmark & Qualification Matrix (Phases 21–30)
| Phase | Suite / Capability | Status | Evidence & Measured Results |
|---|---|---|---|
| **21** | **AEVRIT COGNITION** (Hermes LLM dynamic planning + deterministic validator) | **Live verified** / **Automatically tested** | Live `hermes.exe` decomposed a novel 3-domain objective (`planner_source=hermes_dynamic_llm`, `validated=True`); `test_cognition_phase21.py` (`3 passed`) verifies cycle/tool/budget rejection & bounded repair. |
| **22** | **AEVRIT NEXUS** (7 agents w/ `AEVRIT KNOWLEDGE`, distinct instructions, single-vs-multi benchmark) | **Automatically tested** / **Mock verified** | `test_nexus_phase22.py` (`3 passed`): distinct `system_instructions`, `allow_cloud=False` guard, single-agent vs multi-agent coverage gain (`>= 2` domains). |
| **23** | **AEVRIT CORTEX** (`BAAI/bge-small-en-v1.5` 384-dim ONNX + FTS5 + RRF + rerank) | **Live measured** / **Automatically tested** | `test_cortex_phase23.py` on synonyms, paraphrases & distractors: `lexical` Recall@3=`0.25` / MRR=`0.25`; `hashed` Recall@3=`1.0` / MRR=`0.875`; `semantic`/`hybrid`/`hybrid_rerank` Recall@3=`1.0` / MRR=`1.0` / nDCG@3=`1.0` (`11.34 ms` avg, `0 MB` GPU VRAM). |
| **24** | **AEVRIT MISSION** (`.docx` resumes/cover letters, `LocalDraft`, `CalendarEventDraft`, bounded replanning) | **Automatically tested** | `test_mission_phase24.py` (`2 passed`): real `.docx` files on disk from verified facts only, `LocalDraft`, `CalendarEventDraft`, and `max_replans=2` cap. |
| **25** | **AEVRIT INFERENCE** (Capability registry, tool/context/VRAM filtering) | **Automatically tested** / **Mock verified** / **Blocked (live Ollama)** | `test_inference_phase25.py` (`2 passed`) verifies capability filtering & mocked Ollama benchmarker (`40.0 tok/s`). Live Ollama benchmark **Blocked** (Ollama not installed on machine). |
| **26** | **AEVRIT DEEP RESEARCH** (6 modes, KB + web extraction, citation check, MD/DOCX export) | **Automatically tested** / **Mock verified** | `test_deep_research_phase26.py` (`2 passed`): comparative report, unanswerable gap detection, Markdown + `.docx` export. |
| **27** | **AEVRIT FORGE** (NL workflow builder, dry-run, rollback, APScheduler, Flow UI) | **Live verified** / **Automatically tested** | `test_forge_phase27.py` (`2 passed`) + Live browser qualification in `Flow.tsx` (`4`-step preview, `external_writes=false`, `v1 · draft` saved, `0` console/5xx errors). |
| **28** | **AEVRIT VAULT** (Windows DPAPI, scoped agent memory, injection filtering, `/api/vault/audit`) | **Automatically tested** | `test_vault_phase28.py` (`2 passed`): `win32crypt` DPAPI round-trip, `read_none`/`approved_prefs_only` enforcement, 7-pipeline audit. |
| **29** | **AEVRIT DESKTOP** (Tray notifications, user-data isolation, Desktop + Start Menu shortcuts, `--uninstall`) | **Automatically tested** | `test_desktop_v3_phase29.py` (`3 passed`): `%LOCALAPPDATA%\AEVRIT` isolation, `HKCU\...\Run` toggle, Desktop + Start Menu `.lnk`. |
| **30** | **Full Regression & Build Qualification** | **Automatically tested** | `pytest tests/ -q`: **`158 passed, 2 skipped, 2 deselected`** (`0` failures); `npm run build` + `npm run lint`: **`0` errors**. |

## 3. Unresolved Limitations (Documented Honestly)
1. **Local LLM Hardware Benchmark Blocked**: Ollama is not installed on this laptop, so live local quantized model inference on the RTX 3050 6GB remains unbenchmarked (`refused_no_compliant_provider` protects private tasks when `allow_cloud_processing=False`).
2. **2 Intentionally Skipped Security Tests**: `tests/security/test_human_approval.py` (`test_no_automated_path_to_real_send`, `test_trustworthy_human_channel_required_for_send`) remain intentionally skipped while `SENDS_ENABLED=False` (Option B) because `/api/human/login` has no out-of-band human authentication channel.
3. **Desktop Distribution**: Uses an unsigned local Python + Edge WebView2 launcher rather than an Authenticode-signed `.msi` installer.
4. **SQLite File Encryption**: User secrets/tokens use Windows DPAPI + `icacls` ACLs; `data/aevrit.db` relies on OS user-profile permissions rather than SQLCipher.
