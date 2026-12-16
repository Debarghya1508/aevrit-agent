"""One-off pipeline test: opportunity add + ranking + resume generation."""
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from backend.career.discovery import add_manual_opportunity, list_opportunities  # noqa: E402
from backend.career.ranking import rank  # noqa: E402
from backend.career.profile import verified_profile  # noqa: E402

r = add_manual_opportunity(
    "AI Research Intern - Summer 2027",
    company="Nous Research",
    url="https://example.com/careers/ai-intern-2027",
    description=("Research internship focused on large language models, agentic AI systems, "
                 "and reinforcement learning. Requirements: Python, PyTorch, machine learning "
                 "fundamentals."),
)
print("added:", r)

facts = verified_profile()
profile = {
    "skills": list(facts.get("skill", {}).keys()),
    "interests": ["artificial intelligence", "llm", "agentic ai"],
    "preferred_locations": [],
    "experience_keywords": [],
}
ranked = rank(list_opportunities(), profile)
for o in ranked:
    total = o["score"]["total"]
    title = o["title"]
    company = o.get("company")
    action = o["score"]["suggested_action"]
    print(f"[{total:.2f}] {title} @ {company} -> {action}")

print("\n--- resume generation ---")
from backend.documents.resume_generator import build_tailored_resume  # noqa: E402

res = build_tailored_resume(r.get("opportunity_id"),
                            "Research internship LLM agentic AI Python PyTorch machine learning")
print("resume id:", res["document_id"], "version:", res["version"])
print("file:", res["file_path"])
print(res["content"])
