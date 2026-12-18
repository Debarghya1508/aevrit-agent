"""Independent 108-query held-out RAG evaluation for AEVRIT 3.1 (CORTEX)."""
import json
import math
import statistics
import tempfile
import time
from pathlib import Path
from typing import Any

from backend.core.configuration import get_settings


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(math.ceil((pct / 100.0) * len(sorted_vals))) - 1))
    return round(sorted_vals[idx], 2)


def _dcg(rels: list[int]) -> float:
    return sum((rel / math.log2(i + 2)) for i, rel in enumerate(rels))


def build_corpus_and_queries() -> tuple[dict[str, str], list[dict[str, Any]]]:
    docs = {
        "doc01_vram_quant.md": (
            "# RTX 3050 6GB Quantization Guide\n"
            "Four-bit Q4_K_M quantization compresses a 3B parameter language model to roughly 2.4 GB of video memory, "
            "leaving 1.0 GB of headroom for Windows desktop compositing on a 6GB VRAM laptop GPU. "
            "Attempting to load a 14B Q4_K_M checkpoint (~9.2 GB) causes host RAM spillover and severe throughput degradation."
        ),
        "doc02_sqlite_wal.md": (
            "# SQLite Concurrency and FTS5\n"
            "Enabling Write-Ahead Logging (WAL) allows concurrent readers alongside a single writer in embedded SQLite databases. "
            "FTS5 virtual tables support BM25 lexical ranking, while busy_timeout=5000 prevents transient write lock errors."
        ),
        "doc03_dpapi_vault.md": (
            "# Windows DPAPI Credential Protection\n"
            "AEVRIT VAULT encrypts OAuth refresh tokens using Windows CryptProtectData (DPAPI) bound to the current OS user account. "
            "Directory ACLs restrict access via icacls, while the SQLite metadata file relies on OS profile permissions rather than SQLCipher."
        ),
        "doc04_hermes_cli.md": (
            "# Hermes Subprocess Execution\n"
            "The backend invokes hermes.exe as a controlled subprocess with explicit timeout bounds and ANSI stripping. "
            "Arbitrary model-generated shell commands are never executed directly on the host operating system."
        ),
        "doc05_fastapi_sse.md": (
            "# FastAPI Server-Sent Events Streaming\n"
            "AEVRIT streams real-time agent lifecycle events (run_started, tool_started, tool_completed, run_completed) over HTTP SSE. "
            "Clients reconnect cleanly using persisted run identifiers stored in SQLite."
        ),
        "doc06_react_obsidian.md": (
            "# AEVRIT OBSIDIAN Frontend Architecture\n"
            "The React 19 and TypeScript workspace uses Vite for bundling and Tailwind CSS with an obsidian dark palette (#050609 canvas, #71DFFF cyan accent). "
            "Ctrl+K opens the global command palette for keyboard-first navigation."
        ),
        "doc07_career_ranking.md": (
            "# Explainable Career Opportunity Scoring\n"
            "Opportunities are scored deterministically against verified profile skills, deadline proximity, and eligibility constraints. "
            "Missing skills are surfaced explicitly rather than hidden behind opaque neural scores."
        ),
        "doc08_approval_gates.md": (
            "# External Action Approval Safeguards\n"
            "Outgoing emails, social media posts, and live calendar writes remain blocked by default via SENDS_ENABLED=False, "
            "PUBLISHES_ENABLED=False, and CALENDAR_WRITES_ENABLED=False until an out-of-band human authentication channel is qualified."
        ),
        "doc09_bge_embeddings.md": (
            "# Local BGE-Small Transformer Embeddings\n"
            "CORTEX uses BAAI/bge-small-en-v1.5 via fastembed ONNX Runtime on CPU, producing 384-dimensional dense vectors with 0 MB GPU VRAM usage. "
            "Reciprocal Rank Fusion (RRF) merges FTS5 lexical ranks with cosine similarity ranks."
        ),
        "doc10_apscheduler_flow.md": (
            "# Local APScheduler Automation\n"
            "Background jobs such as deadline checks and morning briefings run on APScheduler inside the local FastAPI process. "
            "Jobs cannot execute when the Windows laptop is powered off or suspended."
        ),
        "doc11_dag_replanning.md": (
            "# Checkpointed DAG Task Planning\n"
            "Mission Board validates task graphs for acyclicity before execution and saves per-step checkpoints. "
            "When a provider timeout occurs, bounded replanning recovers failed nodes up to max_replans=2."
        ),
        "doc12_browser_ssrf.md": (
            "# Authorized Browser Intelligence Policy\n"
            "Read-only web extraction enforces an explicit domain allowlist, private IP SSRF blocking, and untrusted HTML sanitization. "
            "Restricted authentication hosts and CAPTCHA-gated pages are blocked rather than bypassed."
        ),
        "doc13_pytorch_oom.md": (
            "# PyTorch CUDA Memory Fragmentation\n"
            "Gradient checkpointing trades extra backward-pass compute for lower activation memory during transformer fine-tuning. "
            "Setting PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True mitigates allocator fragmentation on 8GB GPUs."
        ),
        "doc14_oauth_pkce.md": (
            "# OAuth 2.0 Authorization Code Flow\n"
            "Gmail and LinkedIn integrations use Authorization Code flow with state verification on a loopback callback listener. "
            "Refresh tokens are persisted locally without embedding secrets in frontend bundles."
        ),
        "doc15_docx_export.md": (
            "# Grounded DOCX Document Generation\n"
            "Tailored resumes, cover letters, and deep research reports are exported as OpenXML .docx files via python-docx. "
            "Career generators draw strictly from verified profile facts to prevent fabricated credentials."
        ),
        "doc16_memory_provenance.md": (
            "# Multi-Tier Memory Provenance\n"
            "AEVRIT separates working, episodic, semantic, procedural, and approved preference memories with source provenance. "
            "Inferred preferences are never allowed to silently override user-verified facts."
        ),
        "doc17_multiagent_nexus.md": (
            "# NEXUS Supervisor-Worker Coordination\n"
            "AEVRIT PRIME coordinates specialist agents (CAREER, RESEARCH, COMM, FLOW, WATCH, KNOWLEDGE) with bounded parallel threads. "
            "MAX_DELEGATION_DEPTH=1 prevents recursive delegation loops."
        ),
        "doc18_desktop_webview.md": (
            "# Windows Desktop WebView2 Launcher\n"
            "The desktop shell wraps the local FastAPI and React UI in an Edge WebView2 window with system tray controls and single-instance locking. "
            "User databases are isolated in %LOCALAPPDATA%\\AEVRIT outside application directories."
        ),
    }

    # 18 topics x 6 categories = 108 held-out queries
    topics = [
        ("doc01_vram_quant.md", "2.4 GB",
         "How much video memory does a 3B 4-bit quantized model take on a 6GB laptop GPU?",
         "What is the GPU RAM footprint for a 3-billion parameter Q4 model on RTX 3050?",
         "Why does a 14B Q4 model slow down on 6GB VRAM while 3B fits?",
         "3B Q4_K_M VRAM",
         "doc17_multiagent_nexus.md", "2.4 GB"),
        ("doc02_sqlite_wal.md", "WAL",
         "How does the embedded database avoid locking when readers and writers overlap?",
         "Which journal setting enables simultaneous reads during a database write?",
         "How does SQLite handle concurrent reads without using SQLCipher?",
         "SQLite locking",
         "doc03_dpapi_vault.md", "WAL"),
        ("doc03_dpapi_vault.md", "CryptProtectData",
         "How are OAuth refresh tokens encrypted at rest on Windows?",
         "Which Windows API secures stored credentials to the user account?",
         "Does AEVRIT use SQLCipher or Windows DPAPI for token encryption?",
         "token encryption",
         "doc14_oauth_pkce.md", "CryptProtectData"),
        ("doc04_hermes_cli.md", "subprocess",
         "How does the backend run the Hermes agent without allowing arbitrary host commands?",
         "What mechanism isolates Hermes CLI invocation and strips terminal codes?",
         "How are Hermes CLI invocations bounded differently from browser SSRF checks?",
         "Hermes execution",
         "doc12_browser_ssrf.md", "subprocess"),
        ("doc05_fastapi_sse.md", "SSE",
         "How are live agent tool execution events pushed to the browser?",
         "Which streaming protocol delivers run_started and tool_completed updates?",
         "How does SSE reconnection work compared to Vite bundling?",
         "streaming events",
         "doc06_react_obsidian.md", "SSE"),
        ("doc06_react_obsidian.md", "Ctrl+K",
         "What keyboard shortcut opens the global navigation launcher in the dark UI?",
         "Which key combination triggers the command palette in the frontend?",
         "What palette colors and shortcut does the React frontend use instead of FTS5?",
         "command palette",
         "doc09_bge_embeddings.md", "Ctrl+K"),
        ("doc07_career_ranking.md", "deterministic",
         "How does AEVRIT rank internships without hiding skill gaps?",
         "How are job matches evaluated against verified user skills and deadlines?",
         "Why are missing skills shown explicitly rather than generated in DOCX files?",
         "internship scoring",
         "doc15_docx_export.md", "deterministic"),
        ("doc08_approval_gates.md", "SENDS_ENABLED",
         "Which flags prevent AEVRIT from automatically sending emails or posting online?",
         "What safeguards block outbound messages and live calendar edits by default?",
         "Why are external sends disabled even when OAuth tokens are stored?",
         "external action block",
         "doc14_oauth_pkce.md", "SENDS_ENABLED"),
        ("doc09_bge_embeddings.md", "384",
         "What embedding model runs on CPU without consuming GPU VRAM?",
         "Which transformer encoder creates 384-dim vectors and merges with FTS5 via RRF?",
         "Why does BGE-small use 0 MB VRAM compared to Q4_K_M language models?",
         "CPU embeddings",
         "doc01_vram_quant.md", "384"),
        ("doc10_apscheduler_flow.md", "APScheduler",
         "Why do scheduled morning briefings pause when the laptop sleeps?",
         "Which background job runner handles local reminders and deadline checks?",
         "How does APScheduler differ from DAG replanning retries?",
         "scheduled jobs",
         "doc11_dag_replanning.md", "APScheduler"),
        ("doc11_dag_replanning.md", "max_replans",
         "How does Mission Board recover from a provider timeout without infinite loops?",
         "What caps task graph revisions after a step failure?",
         "How are DAG checkpoints recovered compared to SSE stream reconnection?",
         "task replanning",
         "doc05_fastapi_sse.md", "max_replans"),
        ("doc12_browser_ssrf.md", "allowlist",
         "How does read-only web extraction prevent SSRF and untrusted script injection?",
         "What rules restrict authorized public website fetching?",
         "Why are CAPTCHA pages blocked instead of solved during browser research?",
         "web allowlist",
         "doc08_approval_gates.md", "allowlist"),
        ("doc13_pytorch_oom.md", "gradient checkpointing",
         "How can transformer fine-tuning reduce activation memory on 8GB GPUs?",
         "Which CUDA allocator setting reduces memory fragmentation during training?",
         "How does PyTorch activation memory differ from 4-bit inference VRAM?",
         "CUDA fragmentation",
         "doc01_vram_quant.md", "expandable_segments"),
        ("doc14_oauth_pkce.md", "state",
         "How do Gmail and LinkedIn logins verify callbacks on localhost?",
         "Which OAuth flow protects callback listeners without leaking secrets to the UI?",
         "How are OAuth callbacks secured before tokens reach DPAPI encryption?",
         "OAuth callback",
         "doc03_dpapi_vault.md", "state"),
        ("doc15_docx_export.md", "python-docx",
         "How are tailored resumes and research reports written to Word format?",
         "Which library builds OpenXML documents strictly from verified profile data?",
         "How does DOCX generation enforce verified facts unlike inferred preferences?",
         "Word export",
         "doc16_memory_provenance.md", "python-docx"),
        ("doc16_memory_provenance.md", "provenance",
         "How does AEVRIT stop inferred preferences from overwriting confirmed facts?",
         "How are episodic and semantic memories tracked with source attribution?",
         "How do memory provenance rules interact with specialist agent access?",
         "memory hierarchy",
         "doc17_multiagent_nexus.md", "provenance"),
        ("doc17_multiagent_nexus.md", "MAX_DELEGATION_DEPTH",
         "How does the supervisor agent coordinate specialists without infinite delegation?",
         "What constant prevents recursive agent-to-agent task spawning?",
         "How does PRIME coordinate specialists alongside DAG checkpoints?",
         "agent delegation",
         "doc11_dag_replanning.md", "MAX_DELEGATION_DEPTH"),
        ("doc18_desktop_webview.md", "WebView2",
         "Where does the desktop wrapper store user databases during app updates?",
         "Which Windows shell hosts the UI with system tray and single-instance lock?",
         "How does the WebView2 launcher isolate data while keeping APScheduler local?",
         "desktop tray",
         "doc10_apscheduler_flow.md", "WebView2"),
    ]

    unanswerables = [
        "What is the exact torque specification for a Boeing 737 main landing gear bolt?",
        "How do you ferment traditional Korean kimchi in an earthenware crock?",
        "What are the symptoms of Dutch elm disease in mature oak trees?",
        "Which chord progression is used in the bridge of Beethoven's 9th Symphony?",
        "How do you calibrate a marine sextant for celestial latitude sightings?",
        "What is the official FIFA regulation circumference for an indoor futsal ball?",
        "How does a nuclear pressurized water reactor control rod drive mechanism work?",
        "What is the chemical formula for synthesizing indigo dye from aniline?",
        "How do you prune espalier apple trees during late winter dormancy?",
        "Which tax form is required for reporting agricultural livestock depreciation in Iowa?",
        "How do you tune a 12-string baroque lute to French D-minor intervals?",
        "What is the optimal kiln firing temperature for stoneware celadon glaze?",
        "How does a mechanical watch tourbillon cage compensate for gravity?",
        "What are the breeding migration routes of Atlantic bluefin tuna?",
        "How do you repair a cracked spruce soundboard on a concert grand piano?",
        "What is the FAA minimum visibility requirement for Class B VFR flight?",
        "How do you calculate the Reynolds number for molten basalt lava flow?",
        "Which enzyme catalyzes the rate-limiting step of the Calvin photosynthesis cycle?",
    ]

    queries: list[dict[str, Any]] = []
    for doc, fact, para, syn, hard_neg, ambig, second_doc, _ in topics:
        queries.append({"category": "paraphrase", "query": para, "expected_docs": {doc}, "fact": fact, "answerable": True})
        queries.append({"category": "synonym", "query": syn, "expected_docs": {doc}, "fact": fact, "answerable": True})
        queries.append({"category": "hard_negative", "query": hard_neg, "expected_docs": {doc}, "fact": fact, "answerable": True})
        queries.append({"category": "ambiguous", "query": ambig, "expected_docs": {doc}, "fact": fact, "answerable": True})
        queries.append({
            "category": "multi_doc",
            "query": f"Explain both {fact} and how it relates to {second_doc.replace('.md', '').replace('_', ' ')}",
            "expected_docs": {doc, second_doc},
            "fact": fact,
            "answerable": True,
        })
    for uq in unanswerables:
        queries.append({"category": "unanswerable", "query": uq, "expected_docs": set(), "fact": "", "answerable": False})

    return docs, queries


def main() -> None:
    td = Path(tempfile.mkdtemp(prefix="aevrit_rag108_"))
    s = get_settings()
    s.database_url = f"sqlite:///{(td / 'rag_eval.db').as_posix()}"

    from backend.database.session import init_db
    init_db()

    docs, queries = build_corpus_and_queries()
    kb_dir = td / "corpus"
    kb_dir.mkdir(parents=True, exist_ok=True)
    for fname, content in docs.items():
        (kb_dir / fname).write_text(content, encoding="utf-8")

    from backend.knowledge.ingest import add_source, list_documents
    add_source(str(kb_dir), label="Held-Out Eval Corpus", sensitivity="public", auto_index=True)

    doc_id_to_name = {d["id"]: Path(d["file_path"]).name for d in list_documents()}

    from backend.knowledge import rag as kb_rag
    from backend.knowledge import retriever as kb_retriever

    modes = ["lexical", "hashed", "semantic", "hybrid", "hybrid_rerank"]
    report: dict[str, Any] = {
        "corpus_docs": len(docs),
        "total_queries": len(queries),
        "categories": {c: sum(1 for q in queries if q["category"] == c) for c in ["paraphrase", "synonym", "hard_negative", "ambiguous", "multi_doc", "unanswerable"]},
        "modes": {},
    }

    answerable_qs = [q for q in queries if q["answerable"]]
    unanswerable_qs = [q for q in queries if not q["answerable"]]

    for mode in modes:
        recalls_3: list[float] = []
        recalls_5: list[float] = []
        mrrs: list[float] = []
        ndcgs_3: list[float] = []
        cit_accs: list[float] = []
        latencies_ms: list[float] = []

        for q in answerable_qs:
            t0 = time.perf_counter()
            res = kb_retriever.hybrid_search(q["query"], limit=5, retrieval_mode=mode)
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)

            ranked_names = [doc_id_to_name.get(r["doc_id"], r["title"]) for r in res.get("results", [])]
            exp = q["expected_docs"]

            hits3 = len(exp & set(ranked_names[:3]))
            hits5 = len(exp & set(ranked_names[:5]))
            recalls_3.append(hits3 / len(exp))
            recalls_5.append(hits5 / len(exp))

            rr = 0.0
            for idx, name in enumerate(ranked_names[:5]):
                if name in exp:
                    rr = 1.0 / (idx + 1)
                    break
            mrrs.append(rr)

            rels3 = [1 if n in exp else 0 for n in ranked_names[:3]]
            ideal3 = sorted([1] * min(len(exp), 3) + [0] * max(0, 3 - len(exp)), reverse=True)
            idcg = _dcg(ideal3)
            ndcgs_3.append(_dcg(rels3) / idcg if idcg > 0 else 0.0)

            top1_ok = 1.0 if (ranked_names and ranked_names[0] in exp) else 0.0
            cit_accs.append(top1_ok)

        sorted_lat = sorted(latencies_ms)
        report["modes"][mode] = {
            "recall_at_3": round(statistics.mean(recalls_3), 4),
            "recall_at_5": round(statistics.mean(recalls_5), 4),
            "mrr": round(statistics.mean(mrrs), 4),
            "ndcg_at_3": round(statistics.mean(ndcgs_3), 4),
            "top1_citation_accuracy": round(statistics.mean(cit_accs), 4),
            "p50_latency_ms": _percentile(sorted_lat, 50),
            "p95_latency_ms": _percentile(sorted_lat, 95),
        }

    # Grounded RAG answer correctness + unanswerable rejection on hybrid_rerank
    ans_ok = 0
    ans_cit_ok = 0
    for q in answerable_qs:
        g = kb_rag.grounded_query(q["query"], limit=3, synthesize_with_hermes=False)
        ans_text = str(g.get("answer") or "").lower()
        cits = [Path(c.get("file_path", "")).name if c.get("file_path") else c.get("title", "") for c in g.get("citations", [])]
        if any(c in q["expected_docs"] for c in cits):
            ans_cit_ok += 1
        if not g.get("insufficient_evidence", True) and q["fact"].lower() in ans_text:
            ans_ok += 1

    unans_rejected = 0
    for q in unanswerable_qs:
        g = kb_rag.grounded_query(q["query"], limit=3, synthesize_with_hermes=False)
        if g.get("insufficient_evidence", False):
            unans_rejected += 1

    total_q = len(queries)
    report["grounded_rag_hybrid_rerank"] = {
        "answerable_fact_accuracy": round(ans_ok / len(answerable_qs), 4),
        "answerable_citation_accuracy": round(ans_cit_ok / len(answerable_qs), 4),
        "unanswerable_rejection_rate": round(unans_rejected / len(unanswerable_qs), 4),
        "overall_answer_correctness": round((ans_ok + unans_rejected) / total_q, 4),
    }

    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
