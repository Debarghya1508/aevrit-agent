"""One-off: inspect why an approved execute returns 400."""
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from backend.database.session import session_scope
from backend.database.models import Approval, ExternalAction
from sqlalchemy import select

with session_scope() as session:
    approvals = session.execute(select(Approval).order_by(Approval.created_at.desc()).limit(3)).scalars().all()
    for a in approvals:
        print(f"{a.id[:8]} status={a.status} type={a.action_type} ph={a.payload_hash[:12]}")
    actions = session.execute(select(ExternalAction).limit(5)).scalars().all()
    for x in actions:
        print(f"action: approval={x.approval_id[:8] if x.approval_id else None} success={x.success} error={x.error}")
