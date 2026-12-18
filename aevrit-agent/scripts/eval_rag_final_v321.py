"""Independent final RAG evaluation set (60 queries, 10 unseen docs) for AEVRIT 3.2.1."""
import json
import math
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


def build_final_eval() -> tuple[dict[str, str], list[dict[str, Any]]]:
    docs = {
        "f01_otel_trace.md": "OpenTelemetry propagates W3C traceparent headers across microservices to link distributed spans into one trace.",
        "f02_redis_streams.md": "Redis Streams consumer groups track pending entry lists (PEL) and require XACK after processing messages.",
        "f03_webgpu.md": "WebGPU exposes explicit GPU compute pipelines and WGSL shaders directly inside modern web browsers.",
        "f04_diff_privacy.md": "Differential privacy bounds individual record leakage by calibrating Laplacian or Gaussian noise to query sensitivity.",
        "f05_graphql_fed.md": "Apollo Federation composes subgraph schemas into a single supergraph router using @key entity resolvers.",
        "f06_tf_state.md": "Terraform stores infrastructure mappings in state files and acquires remote backend locks to prevent concurrent corruption.",
        "f07_http3_quic.md": "HTTP/3 runs over QUIC UDP streams to eliminate TCP head-of-line blocking and speed up 0-RTT handshakes.",
        "f08_onnx_ep.md": "ONNX Runtime Execution Providers dispatch graph sub-nodes to TensorRT, DirectML, or CPU SIMD kernels.",
        "f09_wireguard.md": "WireGuard establishes lightweight kernel-space VPN tunnels using Curve25519 keys and ChaCha20-Poly1305 encryption.",
        "f10_dma_zerocopy.md": "Linux sendfile transfers file descriptors directly from page cache to NIC buffers via DMA without user-space copies.",
    }
    topics = [
        ("f01_otel_trace.md", "traceparent", "How does OpenTelemetry correlate spans across microservices?", "distributed tracing", "f07_http3_quic.md"),
        ("f02_redis_streams.md", "XACK", "How do Redis Streams consumer groups track unacknowledged messages?", "message queue", "f06_tf_state.md"),
        ("f03_webgpu.md", "WGSL", "How do browsers run GPU compute shaders natively with WebGPU?", "browser compute", "f08_onnx_ep.md"),
        ("f04_diff_privacy.md", "Gaussian", "How does differential privacy limit leakage of individual records?", "privacy noise", "f09_wireguard.md"),
        ("f05_graphql_fed.md", "supergraph", "How does Apollo Federation combine multiple GraphQL subgraphs?", "schema router", "f01_otel_trace.md"),
        ("f06_tf_state.md", "locks", "How does Terraform prevent concurrent infrastructure state corruption?", "IaC state", "f02_redis_streams.md"),
        ("f07_http3_quic.md", "QUIC", "How does HTTP/3 avoid TCP head-of-line blocking?", "UDP transport", "f09_wireguard.md"),
        ("f08_onnx_ep.md", "DirectML", "How does ONNX Runtime accelerate subgraphs across GPU and CPU backends?", "model runtime", "f03_webgpu.md"),
        ("f09_wireguard.md", "Curve25519", "Which cryptography and kernel design power WireGuard VPN tunnels?", "VPN tunnel", "f04_diff_privacy.md"),
        ("f10_dma_zerocopy.md", "sendfile", "How does zero-copy transfer move file data to network cards without user-space copies?", "DMA transfer", "f07_http3_quic.md"),
    ]
    unanswerables = [
        "What is the freezing point of mercury in Fahrenheit?",
        "How do you sharpen a Japanese yanagiba sushi knife on a whetstone?",
        "Which bone in the human ear is the smallest?",
        "How do you calculate the orbital period of Halley's Comet?",
        "What is the standard pitch frequency of concert A above middle C?",
        "How do you graft a citrus scion onto trifoliate orange rootstock?",
        "Which treaty ended the Thirty Years' War in 1648?",
        "How does a Jacquard loom read punched cards to weave brocade?",
        "What is the specific gravity of pure platinum at room temperature?",
        "How do you temper dark couverture chocolate for glossy pralines?",
    ]
    queries: list[dict[str, Any]] = []
    for doc, fact, para, ambig, second_doc in topics:
        queries.append({"category": "paraphrase", "query": para, "expected_docs": {doc}, "fact": fact, "answerable": True})
        queries.append({"category": "ambiguous", "query": ambig, "expected_docs": {doc}, "fact": fact, "answerable": True})
        queries.append({"category": "hard_negative", "query": f"How does {fact} work in {doc.split('_')[1].split('.')[0]} rather than {second_doc.split('_')[1].split('.')[0]}?", "expected_docs": {doc}, "fact": fact, "answerable": True})
        queries.append({"category": "synonym", "query": f"Explain {ambig} mechanism using {fact}", "expected_docs": {doc}, "fact": fact, "answerable": True})
        queries.append({"category": "multi_doc", "query": f"Explain {fact} and how it relates to {second_doc.replace('.md', '').split('_', 1)[1].replace('_', ' ')}", "expected_docs": {doc, second_doc}, "fact": fact, "answerable": True})
    for uq in unanswerables:
        queries.append({"category": "unanswerable", "query": uq, "expected_docs": set(), "fact": "", "answerable": False})
    return docs, queries


def main() -> None:
    td = Path(tempfile.mkdtemp(prefix="aevrit_final_v321_"))
    s = get_settings()
    s.database_url = f"sqlite:///{(td / 'final.db').as_posix()}"
    from backend.database.session import init_db
    init_db()
    docs, queries = build_final_eval()
    kd = td / "kb"
    kd.mkdir()
    for k, v in docs.items():
        (kd / k).write_text(v, encoding="utf-8")
    from backend.knowledge.ingest import add_source
    from backend.knowledge import rag as kb_rag
    add_source(str(kd), label="Final V321", sensitivity="public", auto_index=True)

    answerable = [q for q in queries if q["answerable"]]
    unanswerable = [q for q in queries if not q["answerable"]]
    ans_ok = cit_ok = unans_rej = 0
    lats: list[float] = []
    for q in answerable:
        t0 = time.perf_counter()
        g = kb_rag.grounded_query(q["query"], limit=3, synthesize_with_hermes=False)
        lats.append((time.perf_counter() - t0) * 1000.0)
        cits = [Path(c.get("file_path", "")).name for c in g.get("citations", [])]
        if any(c in q["expected_docs"] for c in cits):
            cit_ok += 1
        if not g.get("insufficient_evidence", True) and q["fact"].lower() in str(g.get("answer") or "").lower():
            ans_ok += 1
    for q in unanswerable:
        t0 = time.perf_counter()
        g = kb_rag.grounded_query(q["query"], limit=3, synthesize_with_hermes=False)
        lats.append((time.perf_counter() - t0) * 1000.0)
        if g.get("insufficient_evidence", False):
            unans_rej += 1
    sl = sorted(lats)
    print(json.dumps({
        "docs": len(docs),
        "total_queries": len(queries),
        "answerable_fact_accuracy": round(ans_ok / len(answerable), 4),
        "answerable_citation_accuracy": round(cit_ok / len(answerable), 4),
        "unanswerable_rejection_rate": round(unans_rej / len(unanswerable), 4),
        "overall_correctness": round((ans_ok + unans_rej) / len(queries), 4),
        "p50_latency_ms": _percentile(sl, 50),
        "p95_latency_ms": _percentile(sl, 95),
    }, indent=2))


if __name__ == "__main__":
    main()
