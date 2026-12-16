# AEVRIT - Autonomous Evolving Verifiable Reasoning and Intelligence Technology

**Intelligence That Evolves.**

## Overview

AEVRIT is a production-oriented, personalized, locally running, self-improving autonomous AI assistant powered by the official Nous Research Hermes Agent.

## Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Configure environment
cp .env.example .env
# Edit .env with your credentials

# 3. Run backend
uvicorn backend.main:app --reload

# 4. Run frontend (in separate terminal)
cd frontend && npm install && npm run dev
```

## Architecture

- **Core**: Hermes Agent runtime
- **Backend**: FastAPI + Python
- **Frontend**: React + TypeScript + Vite
- **Database**: SQLite + SQLAlchemy
- **Integrations**: Gmail, LinkedIn, WhatsApp, Instagram via MCP

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Integration Status](docs/INTEGRATION_STATUS.md)
- [Acceptance Criteria](docs/ACCEPTANCE_CRITERIA.md)
- [Security](SECURITY.md)

## License

MIT License - See LICENSE file for details.

## Upstream Attribution

Built on [Hermes Agent](https://github.com/NousResearch/hermes-agent) by Nous Research.
