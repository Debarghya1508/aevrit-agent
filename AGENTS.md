# AEVRIT Agent Guidelines

## Core Principles
1. **Intelligence That Evolves**: Focus on learning from user feedback and creating reusable skills.
2. **Privacy First**: Maintain local persistence and ensure sensitive data stays on the device.
3. **Autonomy with Approval**: Execute multi-step workflows but always request approval for consequential external actions.
4. **Hermes-Powered**: Reuse and extend the official Hermes Agent infrastructure.

## Module Responsibilities
- **Aevrit Core**: Central Hermes-powered agent runtime.
- **Aevrit Mail**: Highest priority. Gmail integration via OAuth.
- **Aevrit Career**: Flagship workflow. Internship/Job discovery and tailoring.
- **Aevrit Connect**: LinkedIn, WhatsApp, Instagram companion workflows.
- **Aevrit Studio**: Premium React-based dashboard.

## Security Guidelines
- Never store secrets or API keys in general memory or logs.
- Bind local services to loopback interfaces.
- Use OS-protected credential storage.
- All external actions (sending emails, posts) MUST be approved via the Approval Centre.

## Collaboration
- Maintain `PROGRESS.md` and `ROADMAP.md` at every implementation checkpoint.
- Use descriptive commit messages.
- Document architectural decisions in `docs/ARCHITECTURE.md`.
