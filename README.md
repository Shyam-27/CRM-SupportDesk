# SupportDesk CRM

A multi-company (multi-tenant B2B) Support Ticket Management CRM built with **FastAPI**, **React + TypeScript**, **PostgreSQL**, **Redis + Celery**, and a **modular AI service** with deterministic fallback.

> **Current Status**: Days 1–6 complete (Database, Auth/RBAC, Tickets/SLA/Attachments/Notifications, Role-Based Frontend Portals, Modular AI & SQL Analytics). See [implementation-plan.md](docs/implementation-plan.md) for Day 7 verification & polish tasks.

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

## Running Tests

### Backend (Pytest inside Docker against PostgreSQL & Redis)
```bash
docker build --target test -t crm-backend-test ./backend
docker run --rm --network crm_default --env-file .env crm-backend-test
```

### Frontend (Vitest + Production Build)
```bash
cd frontend
npm.cmd install   # or `npm install` on macOS/Linux
npm.cmd test
npm.cmd run build
```

---

## Environment Variables

See [`.env.example`](.env.example) for the complete list of required variables, including optional Gemini AI configuration (`AI_PROVIDER=gemini`, `AI_API_KEY=`, `AI_MODEL=gemini-4-hydrogen`, `AI_TIMEOUT_SECONDS=15.0`). Leave `AI_API_KEY` empty to run in deterministic rule-based fallback mode without paid credentials. Never commit `.env` or real API keys/secrets to Git.
