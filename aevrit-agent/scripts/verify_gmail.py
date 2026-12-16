"""One-off verification of Gmail integration after OAuth completion."""
import asyncio
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from backend.integrations.gmail import tools as gmail_tools  # noqa: E402


def main() -> None:
    print("=== 1. connection_status ===")
    print(asyncio.run(gmail_tools.call_tool("gmail_connection_status", {})))

    print("\n=== 2. list_messages (5 latest) ===")
    msgs = asyncio.run(gmail_tools.call_tool("gmail_list_messages", {"max_results": 5}))
    print(f"count: {msgs.get('count')}")
    for m in msgs.get("messages", []):
        print(f"  - [{m.get('date')}] {(m.get('from') or '')[:60]} :: {(m.get('subject') or '')[:70]}")

    print("\n=== 3. summarize (inference only, no side effects) ===")
    summary = asyncio.run(gmail_tools.call_tool("gmail_summarize_inbox", {"max_results": 20}))
    print(summary)

    print("\n=== 4. manifest tool count ===")
    print(f"{len(gmail_tools.TOOLS)} tools exposed via MCP")


if __name__ == "__main__":
    main()
