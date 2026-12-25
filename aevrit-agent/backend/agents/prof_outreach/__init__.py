"""Academic Professor Outreach Agent (Phase 3).

Provides:
- `discovery`: OpenAlex, Semantic Scholar (with 429 graceful fallback), and arXiv XML API discovery.
- `drafter`: Grounded, anti-cliché (<180 words) email drafter with memory feedback injection.
- `executor`: Hard-gated Gmail OAuth2 / DRY_RUN MIME executor with 30-day cooldown & follow-up due tracking.
"""
