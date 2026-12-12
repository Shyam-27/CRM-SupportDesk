# SupportDesk CRM — 7-Day Implementation Plan

## Phase Readiness & Development Environment Standards

- **Standard Python Version & Package Manager**:
  - **Python 3.12** is the standard version for both local development (`uv python install 3.12` / `uv venv --python 3.12`) and Docker images (`python:3.12-slim`).
  - **`uv`** is used for Python dependency and virtual-environment management (`pyproject.toml` + `uv.lock`).
- **Node.js & npm Requirements**:
  - **Node.js >= 20 LTS** (verified `v24.19.0`) and **npm >= 10** (`npm.cmd 11.17.0` on Windows PowerShell where script execution policy blocks `npm.ps1`).
  - Playwright browsers installed via `npx playwright install`.
- **Verified Infrastructure Tools**:
  - Docker `29.7.2`, Docker Compose `v5.4.0`, Git `2.55.0`.
- **First-Phase Backend Dependencies (`pyproject.toml` via `uv`)**:
  - `fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `sqlalchemy>=2.0`, `psycopg[binary]`, `alembic`, `pwdlib[argon2]`, `pyjwt`, `python-multipart`, `celery`, `redis`, `httpx`, `google-genai` (optional real AI provider), `pytest`.
- **First-Phase Frontend Dependencies (`package.json` via `npm.cmd`)**:
  - `react`, `react-dom`, `react-router-dom`, `axios`, `recharts`, `lucide-react`, `typescript`, `vite`, `tailwindcss`, `vitest`, `@testing-library/react`, `@playwright/test`.

---

## Seven-Day Roadmap

### Day 1 — Architecture, Database Schema & Project Scaffolding
- Initialize Git repository, `.gitignore`, `.env.example`, `backend/pyproject.toml` (`uv`), and `docker-compose.yml` (PostgreSQL 16, Redis 7, Backend API, Celery Worker, Celery Beat, Frontend) with Docker health checks (`pg_isready`, `redis-cli ping`, HTTP `/api/v1/health`) and `condition: service_healthy` startup dependencies.
- Scaffold FastAPI backend (`app/core/config.py`, `app/core/exceptions.py`, `app/db/session.py`, `/api/v1/health`).
- Define all 13 SQLAlchemy 2.x models (including `refresh_tokens` and SLA policy snapshot columns on `sla_tracking`) with constraints, indexes, and composite tenant foreign keys.
- Configure Alembic and verify clean-database migration (`alembic upgrade head`) + idempotent `app/db/seed.py` with realistic multi-company data and demo accounts for all 4 roles.
- Scaffold React + TypeScript + Vite + Tailwind CSS frontend shell.

### Day 2 — Authentication, RBAC, Tenant Isolation & Company/Contact Management
- Implement Argon2id password hashing, in-memory JWT access tokens, `HttpOnly` refresh-token rotation + reuse detection (`refresh_tokens`), logout revocation (`token_version`), Redis-backed login rate limiting (`429`), and `/auth` endpoints.
- Implement RBAC dependencies (`require_roles`) and `TenantGuard` verifying isolation across tickets, comments, attachments, notifications, ticket history, and AI context (ignoring/rejecting client-supplied `role` or `company_id` overrides).
- Build `/users`, `/companies`, and `/contacts` repositories, services, and endpoints (including contact ticket history).
- Write Pytest tests covering `401`/`403`/`429` enforcement, refresh rotation, cross-company isolation, and user/company management.

### Day 3 — Core Ticket Workflow, Assignments, Comments & Concurrency Control
- Implement `/tickets` CRUD with strict backend state machine transitions (`New -> Open -> In Progress -> Waiting on Customer -> Resolved -> Closed`), where `closed` is terminal and closure is manual (`POST /tickets/{id}/close` or `PATCH`).
- Implement optimistic locking (`version` column returning `409 Conflict` on stale updates).
- Implement manual assignment, agent self-claim, and race-safe round-robin assignment (`is_active=True AND is_available=True`).
- Implement public comments vs `is_internal` staff notes and `ticket_history` audit logging.
- Enforce the 7-day reopen window (`resolved_at` check on `resolved` tickets only; reject `closed` tickets with `422`).
- Write Pytest integration tests for all ticket edge cases.

### Day 4 — SLA Engine, Background Workers, File Attachments & Notifications
- Seed and expose `/sla/policies` (configurable per priority).
- Implement server-side 24/7 calendar-hour UTC SLA calculations with policy snapshotting into `sla_tracking`, separate first-response & resolution deadlines, multi-cycle cumulative pause/resume on `waiting_on_customer`, and reopen SLA continuation.
- Implement Celery + Celery Beat periodic `sla_breach_sweep` guarded by Redis distributed locks and idempotent notification writes (`idempotency_key`). *(Automatic ticket closure after 7 days is excluded from mandatory initial scope and documented as a future enhancement.)*
- Implement secure file attachments (allowlist, magic-byte validation, size limit, UUID storage, safe download headers).
- Build in-app notification endpoints (`/notifications`) and configurable SMTP email service stub/adapter.

### Day 5 — Frontend Role-Specific Experiences & Dashboards *(Completed)*
- Implemented `LoginPage`, `AuthContext` (with silent `/auth/refresh` bootstrap), Axios JWT interceptors (`withCredentials: true`, in-memory access token only), and `ProtectedRoute` role guards.
- Built shared SaaS `AppShell` layout (blue/white theme, role-filtered sidebar, Agent/Team Lead availability toggle, `NotificationBell` connected to `/notifications`).
- Built **Customer Portal**: `/dashboard` KPIs, `/tickets`, `/tickets/new` with attachments, `/tickets/:ticketId` public thread view (internal notes excluded), 7-day reopen & manual close, and read-only own company/contact history (`/companies`).
- Built **Support Agent Console**: assigned/unassigned queue views, claim unassigned ticket, split Public Reply vs visually distinct Internal Note composer, workflow transitions with `409` optimistic-lock reload banner, and availability toggle.
- Built **Team Lead Console**: unassigned queue, manual & round-robin assignment controls, `/sla-breaches` escalation report, team workload table, and Recharts status/priority charts (backed by existing `/tickets`, `/users`, and `/sla/breaches` endpoints until Day 6 `/analytics/dashboard`).
- Built **Admin Console**: `/admin/users` user/role/availability/active management, `/companies` company & contact CRUD, `/admin/sla` policy editor, and `/system` health view.
- Added Vitest + React Testing Library coverage across `ProtectedRoute`, `LoginPage`, `RoleNavigation`, `TicketDetailPage` internal-note isolation, `NotificationBell`, and `App` routing (16/16 passing) plus clean TypeScript + Vite production build.

### Day 6 — Modular AI Service & Analytics Endpoints *(Completed)*
- Implemented `app/services/ai/` (`AIProvider` interface, `GeminiProvider` using `google-genai` Interactions API + `gemini-4-hydrogen` + `store=False`, `RuleBasedFallbackProvider`, and `AIService`) plus `repositories/ai_repository.py`, `schemas/ai.py`, and `/api/v1/ai/` endpoints (`/predict`, `/tickets/{id}/analyze`, `/tickets/{id}/analyses`, `/tickets/{id}/suggest-reply`).
- Enforced strict context sanitization (`TicketComment.is_internal=False` and same-company resolved tickets only), automatic deterministic fallback on missing API key / timeout / invalid JSON or schema (`is_fallback=True`, `provider_used="fallback_rules"`), and persistence to `ai_analyses`.
- Implemented SQL-aggregated `GET /api/v1/analytics/dashboard` (`analytics_repository.py`, `analytics_service.py`) computing counts, SLA compliance %, breach counts, avg resolution hours, status/priority/category breakdowns, 14-day trends, and role-scoped `agent_workload`.
- Integrated AI prediction into `CreateTicketPage`, staff AI Support Assistant panel with editable reply drafting into `TicketDetailPage`, and `/analytics/dashboard` charts into `DashboardPage`.
- Verified with backend PostgreSQL/Redis tests (53 passing) and frontend Vitest + TypeScript/Vite build (21 passing).

### Day 7 — Comprehensive Verification, Testing, Docker Polish & Documentation
- Implement and pass all **8 mandatory backend test scenarios** in Pytest:
  1. **Cross-company ticket access**: Customer from Company A attempting to read/modify Company B tickets, comments, attachments, or contacts returns `404 Not Found` (preventing ID enumeration/existence disclosure) or `403 Forbidden` when manipulating `company_id` parameters.
  2. **Internal note visibility**: Customers receive `403` when creating `is_internal=true` comments and never see internal notes in ticket/comment responses.
  3. **Concurrent ticket assignments**: Simultaneous assignment/round-robin requests preserve `uq_active_ticket_assignment`, prevent double-assignment, and never assign inactive or unavailable agents.
  4. **SLA pause and resume**: Multiple `waiting_on_customer` pause/resume cycles accumulate `total_paused_seconds`, extend deadlines accurately, and prevent false breaches while paused.
  5. **Seven-day reopening boundary**: Reopening at `6d 23h` succeeds; reopening at `7d 1m` or on a `closed` ticket returns `422 Unprocessable Entity`.
  6. **Concurrent ticket updates**: Simultaneous updates with the same `version` succeed once (`version + 1`) and return `409 Conflict` for the stale writer.
  7. **Invalid attachment uploads**: Disallowed extensions (`.exe`, `.sh`, `.html`, `.svg`, `.png`), PE/ELF/Mach-O executable signatures, path-traversal filenames, spoofed MIME headers failing magic-byte verification, and files exceeding `5 MB` are rejected (`422`).
  8. **AI fallback without an API key**: Missing/empty `AI_API_KEY` or provider failure executes `RuleBasedFallbackProvider` cleanly with `is_fallback=true` and `provider_used="fallback_rules"`.
- Add Vitest + React Testing Library component tests and **Playwright** end-to-end tests covering login/role routing, customer ticket submission, agent reply vs internal note isolation, assignment, and SLA admin updates.
- Verify clean-database migrations, idempotent seeding, and `docker compose up --build` health checks in under 15 minutes.
- Provide a **reproducible single-command test procedure** (e.g., `scripts/run-tests.ps1` / `Makefile` target running backend Pytest, frontend Vitest, and Playwright E2E against the Docker stack).
- Finalize `README.md` with setup instructions, architecture & ER diagrams, demo credentials, API reference, test commands, future enhancements (e.g., business-hour SLA calendars, automated 7-day ticket closure), and known limitations.
