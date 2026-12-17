# AEVRIT — Roadmap

**Product:** AEVRIT — Intelligence That Evolves  
**Repository:** https://github.com/Debarghya1508/aevrit-agent  
**Last Updated:** 2026-12-18

---

## Phase Status Overview

| Phase | Name | Status | Target |
|-------|------|--------|--------|
| 1 | Privacy, Permissions & Approval Security | ✅ Complete | Week 1 |
| 2 | Hermes Agent Core & Multi-turn Chat | ✅ Complete | Week 2 |
| 3 | Smart Mail (Gmail) | ✅ Complete | Week 3 |
| 4 | Career Autopilot | 🟡 Next | Week 4 |
| 5 | Persistent Memory & Reusable Skills | ⏳ Planned | Week 5 |
| 6 | Calendar & Social Integrations | ⏳ Planned | Week 6 |
| 7 | Background Automation & Recovery | ⏳ Planned | Week 7 |
| 8 | Product Qualification & Documentation | ⏳ Planned | Week 8 |

---

## Phase 3 — Smart Mail (Complete)

### Scope
- User-initiated Gmail OAuth (PKCE, offline refresh)
- Inbox categorization (`recruiter`, `interview`, `deadline`, `professor`, `newsletter`, `other`)
- Deadline & follow-up extraction with source thread references
- Reply preparation + persistent Local Drafts (SQLite) + explicit Gmail draft push
- Approval Centre gating + MCP server Gmail tools (privacy-enforced)

### Acceptance Criteria (Verified)
1. Gmail OAuth connected (`rik.deb1508@gmail.com`) — status, search, pagination, unread/important filters work in Studio UI
2. Categorization badges & client-side category filters render cleanly in Smart Inbox
3. Deadlines tab surfaces extracted dates with source message references and `View thread`
4. Full-body thread view, `Prepare reply`, editable/persistent `Local Drafts` (SQLite), and `Push to Gmail Draft` implemented
5. Privacy middleware: `ALLOW_CLOUD_PROCESSING=False` → synthetic fixtures for PRIVATE tools; RESTRICTED blocked
6. `SENDS_ENABLED=False` remains enforced (no real sends)

### Technical Tasks
- [x] Gmail OAuth flow & connection status in Studio
- [x] Categorization & deadline extraction endpoints + Smart Inbox UI
- [x] LocalDraft SQLite model, CRUD endpoints, and explicit Gmail draft push
- [x] Full-body thread view + inline Reply Draft Editor
- [x] MCP server tools privacy boundary verified with synthetic canaries
- [x] Unit tests for classification, HTML unescape, thread body, deadlines, and local drafts (`tests/unit/test_gmail_service.py`)

---

## Phase 4 — Career Autopilot (Next)

### Scope
- Opportunity discovery (job boards, company career pages)
- 6-component explainable ranking (match, growth, culture, compensation, location, visa)
- Eligibility verification against profile
- Kanban application tracking (saved → applied → interview → offer → rejected)
- Follow-up workflow with editable draft generation

### Acceptance Criteria
1. "Find internships" → discovers ≥5 relevant opportunities from test dataset
2. Ranking explains each score component with evidence
3. Eligibility check reads only verified profile facts (A14 guard)
4. Shortlist → cover letter draft saved to Documents
5. Follow-up: lists applications needing follow-up + generates editable draft text

### Technical Tasks
- [ ] Discovery adapters (Greenhouse, Lever, custom)
- [ ] Ranking engine with explainability
- [ ] Verified profile integration (A14)
- [ ] Kanban board in Studio
- [ ] Follow-up draft generation (no auto-send)
- [ ] Integration tests with synthetic opportunities

---

## Phase 5 — Persistent Memory & Reusable Skills

### Scope
- Personal knowledge base (SQLite + vector search)
- Hermes skills for reusable procedures
- Profile facts with A14 no-fabrication guard
- Skill discovery and versioning

### Acceptance Criteria
1. "Remember that I prefer remote work" → stored, retrieved in future chats
2. Skill "tailor_resume" → learns from feedback, improves over time
3. Profile facts: verified vs inferred clearly separated
4. Skills exportable/importable as JSON

### Technical Tasks
- [ ] Memory schema + vector index
- [ ] Skill registry (Hermes-compatible)
- [ ] A14 guard in document generation
- [ ] Memory/skill UI in Studio

---

## Phase 6 — Calendar & Social Integrations

### Scope
- Google Calendar (OAuth) for interview scheduling
- WhatsApp/LinkedIn/Instagram companion mode (draft-only)
- No autonomous posting (ToS + E2E encryption)

### Acceptance Criteria
1. Calendar: "Show my interviews this week" → lists from Google Calendar
2. Social: "Draft LinkedIn connection note for X" → editable text, user posts manually
3. Privacy: no message content sent to cloud without explicit consent

---

## Phase 7 — Background Automation & Recovery

### Scope
- APScheduler workflows with durable JobRun history
- Crash recovery (in-progress jobs resume)
- Health checks and observability
- Scheduled workflows: daily digest, weekly opportunity scan, monthly cleanup

### Acceptance Criteria
1. Backend restart → in-progress jobs resume or mark failed cleanly
2. JobRun history queryable in Studio
3. Health endpoint reports: Hermes status, DB, Gmail tokens, queue depth
4. All scheduled workflows have acceptance tests

---

## Phase 8 — Product Qualification & Documentation

### Scope
- End-to-end recorded demo (synthetic data)
- User guide and architecture docs
- Security audit checklist
- Release checklist and versioning

### Acceptance Criteria
1. 5-minute demo: opportunity → ranking → shortlist → resume/cover letter → saved application
2. Follow-up workflow generates editable draft (no send)
3. `SENDS_ENABLED=False` verified in running backend
4. Agent Chat cannot access real Gmail content (privacy middleware verified)
5. All broken UI controls documented
6. Shortest reliable recording sequence documented

---

## Technical Debt & Known Issues

| Item | Phase | Priority |
|------|-------|----------|
| Hermes streaming output not supported | 2 | Low |
| Tool call visibility in UI | 2 | Medium |
| Frontend tests (Playwright) not yet added | 3 | Medium |
| Windows asyncio stdio compat (use MCP SDK) | 1 | Done |
| Gmail refresh token 7-day expiry (Testing mode) | 3 | Document |

---

## Commit History (Key Checkpoints)

| Commit | Date | Phase | Description |
|--------|------|-------|-------------|
| `c34278d` | — | P0 | Defect fixes: duplicate calls, auth, pagination |
| `bdc9259` | — | P0 | Approval boundary, Mail UI, Gmail pagination |
| `a264cc2` | — | P0 | SENDS_ENABLED=False fail-safe |
| `ab1efde` | 2026-12-17 | 1 | Privacy middleware, atomic execution, docs |
| `f31c0d3` | 2026-12-17 | 2 | Multi-turn chat context, session delete, Hermes v1.0.5 |

---

## Hardware Constraints (Verified)

- **GPU:** NVIDIA RTX 3050 6 GB
- **RAM:** 16 GB
- **OS:** Windows 11 (PowerShell 5.1)
- **Local Models:** Use GGUF/llama.cpp if needed; cloud only with explicit consent
- **Network:** Loopback-only (127.0.0.1); no inbound exposure