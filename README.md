# SupportDesk CRM

A multi-company (multi-tenant B2B) Support Ticket Management CRM built with **FastAPI**, **React + TypeScript**, **PostgreSQL**, **Redis + Celery**, and a **modular AI service** with deterministic fallback.

> **Current Status**: Day 1 Foundation & Infrastructure complete. See [implementation-plan.md](docs/implementation-plan.md) for the full 7-day roadmap.

---

## Documentation

- [System Architecture](docs/architecture.md)
- [Database Design](docs/database-design.md)
- [REST API Design](docs/api-design.md)
- [7-Day Implementation Plan](docs/implementation-plan.md)

---

## Tech Stack

- **Frontend**: React 18, TypeScript, Vite, Tailwind CSS, React Router, Axios, Recharts
- **Backend**: Python 3.12 (`uv`), FastAPI, Pydantic v2, SQLAlchemy 2.x, Alembic
- **Database & Async**: PostgreSQL 16, Redis 7, Celery, Celery Beat
- **Testing**: Pytest + FastAPI TestClient, Vitest + React Testing Library, Playwright
- **Infrastructure**: Docker & Docker Compose

---

## Prerequisites (Clean Machine Setup)

- **Docker** & **Docker Compose**
- For local non-Docker tooling/tests:
  - **Python 3.12** + **`uv`**
  - **Node.js >= 20 LTS** + **npm** (on Windows PowerShell, use `npm.cmd`)

---

## Quick Start with Docker Compose

1. **Create your local environment file** from the template:
   ```bash
   cp .env.example .env
   ```
   *(Update `POSTGRES_PASSWORD` and `JWT_SECRET_KEY` in `.env` as needed.)*

2. **Build and start all services**:
   ```bash
   docker compose up --build -d
   ```

3. **Check service health**:
   ```bash
   docker compose ps
   ```
   - **Frontend UI**: http://localhost:5173
   - **Backend Swagger Docs**: http://localhost:8000/docs
   - **Backend Health Endpoint**: http://localhost:8000/api/v1/health

---

## Running Day 1 Tests Locally

### Backend (Pytest via `uv`)
```bash
cd backend
uv sync --python 3.12
uv run pytest -v
```

### Frontend (Vitest)
```bash
cd frontend
npm.cmd install   # or `npm install` on macOS/Linux
npm.cmd test
```

---

## Environment Variables

See [`.env.example`](.env.example) for the complete list of required variables. Never commit `.env` or real API keys/secrets to Git.
