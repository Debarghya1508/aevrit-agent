"""Fresh held-out evaluation dataset (72 queries, 12 unseen docs) for AEVRIT 3.2 Self-Healing RAG."""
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


def build_fresh_holdout() -> tuple[dict[str, str], list[dict[str, Any]]]:
    docs = {
        "h01_flash_attn.md": "FlashAttention-2 tiles softmax attention blocks in GPU SRAM to avoid materializing the quadratic HBM attention matrix.",
        "h02_raft_consensus.md": "Raft consensus elects a single cluster leader using randomized election timeouts and replicates log entries via AppendEntries RPCs.",
        "h03_grpc_http2.md": "gRPC multiplexes bidirectional Protobuf streams over a single persistent HTTP/2 TCP connection with HPACK header compression.",
        "h04_ebpf_xdp.md": "eBPF XDP attaches verified bytecode directly to the network driver ring buffer to drop DDoS packets before sk_buff allocation.",
        "h05_ros2_dds.md": "ROS 2 replaces the centralized roscore master with decentralized DDS discovery and configurable QoS reliability policies.",
        "h06_crispr_cas9.md": "CRISPR-Cas9 relies on a 20-nucleotide guide RNA and an adjacent NGG PAM sequence to induce targeted double-strand DNA breaks.",
        "h07_rust_borrow.md": "Rust's borrow checker enforces either one mutable reference or any number of immutable references at compile time without a garbage collector.",
        "h08_kafka_isr.md": "Apache Kafka guarantees durability when acks=all waits for every replica in the In-Sync Replicas (ISR) set to persist the batch.",
        "h09_zero_trust_mtls.md": "SPIFFE/SPIRE issues short-lived X.509 SVID certificates for workload-to-workload mutual TLS authentication in zero-trust meshes.",
        "h10_speculative_dec.md": "Speculative decoding uses a small draft model to propose K tokens verified in a single parallel forward pass of the target LLM.",
        "h11_duckdb_vector.md": "DuckDB executes vectorized columnar pipelines in 2048-tuple chunks directly on Parquet files without loading a server daemon.",
        "h12_oidc_pkce.md": "OAuth 2.1 mandates Proof Key for Code Exchange (PKCE) with S256 code challenges to prevent authorization code interception.",
    }

    topics = [
        ("h01_flash_attn.md", "SRAM",
         "How does FlashAttention-2 avoid storing the full quadratic attention matrix in HBM?",
         "Which technique tiles softmax into fast on-chip memory to cut GPU bandwidth bottlenecks?",
         "Why does FlashAttention-2 use SRAM tiling instead of speculative draft models?",
         "attention tiling", "h10_speculative_dec.md"),
        ("h02_raft_consensus.md", "AppendEntries",
         "How does Raft prevent split votes and replicate state machine logs across nodes?",
         "Which RPC and randomized timer mechanism maintains leader-based cluster consensus?",
         "How does Raft leader election differ from decentralized DDS discovery in ROS 2?",
         "leader election", "h05_ros2_dds.md"),
        ("h03_grpc_http2.md", "HTTP/2",
         "How does gRPC carry multiple concurrent Protobuf streams on one connection?",
         "Which transport protocol and header compression does gRPC use for RPC multiplexing?",
         "How does gRPC multiplexing differ from DuckDB vectorized Parquet scans?",
         "Protobuf streams", "h11_duckdb_vector.md"),
        ("h04_ebpf_xdp.md", "sk_buff",
         "Where does eBPF XDP drop malicious packets before kernel socket buffer allocation?",
         "How does verified driver-level bytecode mitigate volumetric packet floods?",
         "Why does XDP drop packets at the NIC ring rather than using mTLS certificates?",
         "packet filtering", "h09_zero_trust_mtls.md"),
        ("h05_ros2_dds.md", "DDS",
         "How did ROS 2 eliminate the single-point-of-failure master node from ROS 1?",
         "Which decentralized middleware provides QoS policies for robot node discovery?",
         "How does ROS 2 DDS discovery compare to Raft cluster leader election?",
         "robot middleware", "h02_raft_consensus.md"),
        ("h06_crispr_cas9.md", "PAM",
         "What sequence motif and guide molecule does Cas9 require to cut DNA?",
         "Which 20-nt RNA and NGG target site direct double-strand genome cleavage?",
         "Why does CRISPR-Cas9 require an NGG PAM site unlike Rust compile-time checks?",
         "gene editing", "h07_rust_borrow.md"),
        ("h07_rust_borrow.md", "borrow checker",
         "How does Rust guarantee memory safety without running a garbage collector?",
         "What compile-time aliasing rule restricts mutable and shared references?",
         "How does Rust ownership differ from eBPF bytecode verification?",
         "memory safety", "h04_ebpf_xdp.md"),
        ("h08_kafka_isr.md", "ISR",
         "Which Kafka producer setting waits for all in-sync replicas before acknowledging writes?",
         "How does Kafka's In-Sync Replicas mechanism ensure zero committed message loss?",
         "How does Kafka acks=all durability differ from gRPC HTTP/2 streaming?",
         "replica durability", "h03_grpc_http2.md"),
        ("h09_zero_trust_mtls.md", "SVID",
         "How do SPIFFE and SPIRE authenticate microservices in a zero-trust network?",
         "Which short-lived X.509 identity documents enable mutual TLS between workloads?",
         "How do SPIFFE SVIDs complement OIDC PKCE authorization flows?",
         "workload mTLS", "h12_oidc_pkce.md"),
        ("h10_speculative_dec.md", "draft model",
         "How can a small auxiliary model accelerate autoregressive LLM generation without changing output distribution?",
         "Which parallel verification trick lets a large transformer accept multiple proposed tokens at once?",
         "How does speculative decoding differ from FlashAttention-2 SRAM tiling?",
         "LLM speedup", "h01_flash_attn.md"),
        ("h11_duckdb_vector.md", "2048",
         "How does DuckDB query Parquet datasets quickly without a standalone database server?",
         "What batch size and columnar execution engine power embedded DuckDB analytics?",
         "Why does DuckDB process 2048-tuple batches instead of Kafka broker partitions?",
         "columnar Parquet", "h08_kafka_isr.md"),
        ("h12_oidc_pkce.md", "PKCE",
         "How does OAuth 2.1 stop attackers from intercepting authorization codes?",
         "Which S256 challenge mechanism secures public client code exchanges?",
         "How does PKCE protect code exchange compared to SPIRE X.509 workload certificates?",
         "code interception", "h09_zero_trust_mtls.md"),
    ]

    unanswerables = [
        "What is the melting point of tungsten carbide in Celsius?",
        "How do you tie a traditional bowline knot for sailboat rigging?",
        "Which hormone regulates circadian melatonin secretion in the pineal gland?",
        "What is the standard gauge width of Japanese Shinkansen bullet train tracks?",
        "How do you glaze a porcelain teapot using celadon ash?",
        "Which amendment to the US Constitution established the federal income tax?",
        "How does a differential planetary gearbox split torque in an automatic transmission?",
        "What is the half-life of Carbon-14 used in archaeological dating?",
        "How do you fold an origami crane from a square sheet of washi paper?",
        "Which violin luthier family crafted instruments in Cremona during the 1700s?",
        "What is the boiling point of liquid helium at standard atmospheric pressure?",
        "How do you brew authentic Ethiopian Yirgacheffe coffee in a jebena?",
    ]

    queries: list[dict[str, Any]] = []
    for doc, fact, para, syn, hard_neg, ambig, second_doc in topics:
        queries.append({"category": "paraphrase", "query": para, "expected_docs": {doc}, "fact": fact, "answerable": True})
        queries.append({"category": "synonym", "query": syn, "expected_docs": {doc}, "fact": fact, "answerable": True})
        queries.append({"category": "hard_negative", "query": hard_neg, "expected_docs": {doc}, "fact": fact, "answerable": True})
        queries.append({"category": "ambiguous", "query": ambig, "expected_docs": {doc}, "fact": fact, "answerable": True})
        queries.append({
            "category": "multi_doc",
            "query": f"Explain {fact} and how it relates to {second_doc.replace('.md', '').split('_', 1)[1].replace('_', ' ')}",
            "expected_docs": {doc, second_doc},
            "fact": fact,
            "answerable": True,
        })
    for uq in unanswerables:
        queries.append({"category": "unanswerable", "query": uq, "expected_docs": set(), "fact": "", "answerable": False})

    return docs, queries


def main() -> None:
    td = Path(tempfile.mkdtemp(prefix="aevrit_holdout_v32_"))
    s = get_settings()
    s.database_url = f"sqlite:///{(td / 'holdout.db').as_posix()}"

    from backend.database.session import init_db
    init_db()

    docs, queries = build_fresh_holdout()
    kb_dir = td / "corpus"
    kb_dir.mkdir(parents=True, exist_ok=True)
    for fname, content in docs.items():
        (kb_dir / fname).write_text(content, encoding="utf-8")

    from backend.knowledge.ingest import add_source, list_documents
    add_source(str(kb_dir), label="Fresh Holdout V32", sensitivity="public", auto_index=True)

    from backend.knowledge import rag as kb_rag

    answerable = [q for q in queries if q["answerable"]]
    unanswerable = [q for q in queries if not q["answerable"]]

    ans_ok = 0
    cit_ok = 0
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

    unans_rej = 0
    for q in unanswerable:
        t0 = time.perf_counter()
        g = kb_rag.grounded_query(q["query"], limit=3, synthesize_with_hermes=False)
        lats.append((time.perf_counter() - t0) * 1000.0)
        if g.get("insufficient_evidence", False):
            unans_rej += 1

    sorted_lat = sorted(lats)
    out = {
        "holdout_docs": len(docs),
        "total_queries": len(queries),
        "answerable_fact_accuracy": round(ans_ok / len(answerable), 4),
        "answerable_citation_accuracy": round(cit_ok / len(answerable), 4),
        "unanswerable_rejection_rate": round(unans_rej / len(unanswerable), 4),
        "overall_correctness": round((ans_ok + unans_rej) / len(queries), 4),
        "p50_latency_ms": _percentile(sorted_lat, 50),
        "p95_latency_ms": _percentile(sorted_lat, 95),
    }
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
