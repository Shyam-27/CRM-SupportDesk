# SupportDesk CRM

A production-oriented, multi-company (multi-tenant B2B) Support Ticket Management CRM built with **FastAPI**, **React + TypeScript**, **PostgreSQL**, **Redis + Celery**, and a **modular AI service** with deterministic fallback.

Developed for the Nectar Software Engineer Internship assessment with a focus on server-enforced security, tenant isolation, SLA accuracy, concurrency safety, and clean architecture.

---

## Key Features

- **Role-Based Portals & Strict RBAC**: Dedicated experiences and server-enforced permissions for **Customer**, **Support Agent**, **Team Lead**, and **Admin**.
- **Company & Contact Isolation**: Multi-company tenant boundaries enforced in SQLAlchemy queries, database composite foreign keys, and `TenantScope` dependencies. Customers can never read or enumerate foreign-company records.
- **Full Ticket Lifecycle & Concurrency Control**:
  - Status workflow (`New` → `Open` → `In Progress` → `Waiting on Customer` → `Resolved` → `Closed`) with strict backend transition guards.
  - Optimistic locking (`version` column) rejecting concurrent stale edits with `409 Conflict`.
  - Manual, agent-claim, and PostgreSQL `SELECT ... FOR UPDATE` round-robin assignment (automatically skipping inactive/unavailable agents; partial unique index blocks duplicate active assignments).
  - Public conversation thread vs. staff-only **Internal Notes** stripped at query/serializer boundaries.
  - 7-day post-resolution reopen window (`Closed` tickets are permanently terminal).
- **24/7 UTC SLA Engine & Background Sweeps**:
  - Policy snapshotting per ticket at creation (`sla_tracking`), independent first-response & resolution deadlines/breach flags, cumulative pause/resume tracking across multiple `waiting_on_customer` cycles, and reopen SLA deadline adjustments.
  - Celery Beat periodic sweep (`sla_breach_sweep_task`) guarded by a Redis distributed lock and idempotent notification insertion.
- **Secure Attachments & Notifications**:
  - `5 MB` max upload limit, extension/MIME/magic-byte verification, PE/ELF/Mach-O executable signature rejection, UUID disk naming, path-traversal prevention, and `X-Content-Type-Options: nosniff` downloads.
  - In-app notification bell + unread management (`user_id == current_user.id`) and configurable SMTP/logger email adapter.
- **Modular AI Intelligence (`Gemini` + Deterministic Fallback)**:
  - Category prediction, priority suggestion, sentiment detection (`angry`, `frustrated`, `neutral`, `positive`), urgent flagging, and editable agent reply drafting.
  - Context strictly excludes internal notes (`is_internal=False`) and foreign-company tickets, passes `store=False` to Gemini, never auto-sends drafts, and falls back transparently when `AI_API_KEY` is missing or Gemini fails.
- **SQL-Aggregated Dashboard Analytics**:
  - `GET /api/v1/analytics/dashboard` computes ticket counts, average resolution hours, SLA compliance %, breach counts, status/priority/category distributions, 14-day trends, and role-scoped workload directly in PostgreSQL.

---

## Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | React 18, TypeScript, Vite 6, Tailwind CSS, React Router v7, Axios, Recharts, Lucide Icons |
| **Backend** | Python 3.12 (`uv`), FastAPI, Pydantic v2, SQLAlchemy 2.x, Alembic |
| **Database & Queue** | PostgreSQL 16, Redis 7, Celery, Celery Beat |
| **Security** | Argon2id (`pwdlib`), JWT (`pyjwt`), HttpOnly rotating refresh cookies, CSRF Origin guard, Redis rate limiting |
| **AI SDK** | Google `google-genai` (Interactions API, `gemini-4-hydrogen`) + `RuleBasedFallbackProvider` |
| **Testing & Infra** | Pytest + TestClient, Vitest + React Testing Library, Playwright E2E, Docker & Docker Compose |

---

## System Architecture

```mermaid
flowchart LR
    UI["React + TypeScript SPA<br/>(Vite :5173)"] -->|"HTTPS / Axios (In-Memory JWT + HttpOnly Cookie)"| API["FastAPI REST API<br/>(:8000 /api/v1)"]
    API -->|"SQLAlchemy 2.x / Alembic"| PG["PostgreSQL 16<br/>(13 Tables + Tenant Constraints)"]
    API -->|"Rate Limiting / Locks / Broker"| RD["Redis 7"]
    API -->|"Interactions API (store=False)"| AI["AIService<br/>(Gemini 4 Hydrogen / Fallback Rules)"]
    BEAT["Celery Beat<br/>(60s SLA Sweep)"] -->|"Enqueue"| RD
    RD -->|"Consume"| WORKER["Celery Worker<br/>(Breach Detection & Notifications)"]
    WORKER --> PG
```

### Layered Backend Structure
- `backend/app/api/v1/`: Thin FastAPI route handlers (`auth`, `users`, `companies`, `contacts`, `tickets`, `sla`, `notifications`, `ai`, `analytics`, `health`)
- `backend/app/services/`: Domain business logic, SLA calculations, optimistic locking, AI provider orchestration
- `backend/app/repositories/`: Tenant-scoped SQLAlchemy queries and SQL analytics aggregations
- `backend/app/models/` & `backend/migrations/`: Normalized ORM models & versioned Alembic schema migrations

### Database Overview (13 Tables)
- **Tenants & Identity**: `companies`, `contacts`, `users`, `refresh_tokens`
- **Tickets & Collaboration**: `tickets` (with PostgreSQL sequence `ticket_number_seq`), `ticket_comments`, `ticket_attachments`, `ticket_assignments`, `ticket_history`
- **SLA, Notifications & AI**: `sla_policies`, `sla_tracking`, `notifications`, `ai_analyses`

Detailed design references live in:
- [System Architecture](docs/architecture.md)
- [Database Design & ER Diagram](docs/database-design.md)
- [REST API Reference](docs/api-design.md)
- [Implementation Roadmap](docs/implementation-plan.md)

---

## Quick Start (Clean Machine in Under 15 Minutes)

### Prerequisites
- **Docker** & **Docker Compose v2**
- *(Optional for local frontend test commands)* **Node.js 20+** (`npm.cmd` in Windows PowerShell)

### 1. Clone and Configure Environment
```powershell
git clone https://github.com/Shyam-27/CRM-SupportDesk.git
cd CRM-SupportDesk
Copy-Item .env.example .env    # macOS/Linux: cp .env.example .env
```

Edit `.env` and replace placeholder secrets before starting:
- `POSTGRES_PASSWORD` (and matching password inside `DATABASE_URL`)
- `JWT_SECRET_KEY` (32+ random characters)
- `SEED_DEMO_PASSWORD` (password applied to seeded demo users)
- *(Optional)* `AI_API_KEY` (leave empty to use deterministic rule-based AI fallback)

### 2. Start All 6 Services with Docker Compose
```powershell
docker compose up --build -d --wait
```

Verify all services are healthy:
```powershell
docker compose ps -a
```

### 3. Apply Migrations & Seed Demo Data
```powershell
docker compose exec backend uv run --no-sync alembic upgrade head
docker compose exec backend uv run --no-sync python -m app.db.seed
```

### 4. Access the Application
- **Web Portal**: http://localhost:5173
- **Swagger / OpenAPI Docs**: http://localhost:8000/docs
- **Health Check**: http://localhost:8000/api/v1/health

---

## Seeded Demo Accounts

All seeded users share the password you configure in `.env` under `SEED_DEMO_PASSWORD` (never hardcoded in source control). If you change `SEED_DEMO_PASSWORD` after running `seed`, update password hashes cleanly or reset with `docker compose down -v` and re-seed.

| Role | Email | Permissions & Notes |
| :--- | :--- | :--- |
| **Admin** | `admin@supportdesk.local` | Full system access: users, companies, contacts, SLA policies, analytics |
| **Team Lead** | `lead@supportdesk.local` | Team workload analytics, manual/round-robin assignment, SLA breaches |
| **Support Agent** | `agent1@supportdesk.local` | Active & available (`is_available=true`) for round-robin assignment |
| **Support Agent** | `agent2@supportdesk.local` | Active & available (`is_available=true`) |
| **Support Agent (Paused)** | `agent3@supportdesk.local` | Marked `is_available=false` (automatically skipped by round-robin) |
| **Customer (Acme Corp)** | `alice.mercer@acme.example.com` | Restricted strictly to Acme Corporation tickets & contacts |
| **Customer (Globex Ind.)** | `priya.nair@globex.example.com` | Restricted strictly to Globex Industries tickets & contacts |

---

## Environment Variables

All supported settings are documented in [`.env.example`](.env.example). Never commit `.env` or real credentials.

| Variable | Description |
| :--- | :--- |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `DATABASE_URL` | PostgreSQL 16 connection settings |
| `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` | Redis cache, login rate limiter, and Celery queues |
| `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS` | JWT signing and expiration lifetimes |
| `COOKIE_SECURE`, `COOKIE_SAMESITE`, `BACKEND_CORS_ORIGINS` | Refresh cookie security and CSRF Origin allowlist |
| `LOGIN_RATE_LIMIT_PER_MINUTE`, `LOGIN_RATE_LIMIT_WINDOW_SECONDS` | Redis failed-login throttling configuration |
| `UPLOAD_DIR`, `MAX_ATTACHMENT_SIZE_MB` | Secure attachment storage volume and 5 MB limit |
| `AI_PROVIDER`, `AI_API_KEY`, `AI_MODEL`, `AI_TIMEOUT_SECONDS` | Gemini API config (`gemini-4-hydrogen`, `15.0s` timeout; empty key triggers fallback) |
| `EMAIL_ENABLED`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `EMAIL_FROM` | Optional SMTP delivery (defaults to safe logger stub) |
| `SEED_DEMO_PASSWORD`, `VITE_API_BASE_URL` | Seed account password and frontend API base URL |

---

## AI Provider & Deterministic Fallback Behavior

- **Live Gemini Provider (`GeminiProvider`)**: When `AI_PROVIDER=gemini` and `AI_API_KEY` is non-empty, `AIService` calls Google's Interactions API (`google-genai` `client.interactions.create`, `store=False`, JSON Schema structured output) with `AI_MODEL=gemini-4-hydrogen`.
- **Automatic Deterministic Fallback (`RuleBasedFallbackProvider`)**: If `AI_API_KEY` is blank or if Gemini times out, fails, or returns malformed JSON, `AIService` seamlessly falls back to keyword/punctuation rules (`provider_used="fallback_rules"`, `model_name="deterministic-v1"`, `is_fallback=True`). The UI and API always disclose transparently when fallback rules were executed.
- **Privacy & Advisory Guarantees**:
  - `TicketComment.is_internal=True` notes and other companies' tickets are excluded before prompt assembly.
  - AI classification, priority predictions, and suggested replies are strictly advisory; replies are editable and never auto-sent.

---

## Running Tests

### 1. Backend Regression Suite (Pytest inside Docker against PostgreSQL & Redis)
```powershell
docker build --target test -t crm-backend-test ./backend
docker run --rm --network crm_default --env-file .env crm-backend-test
```

### 2. Frontend Unit & Component Suite + Production Build
```powershell
cd frontend
npm.cmd install
npm.cmd test
npm.cmd run build
```

### 3. End-to-End Browser Suite (Playwright)
With Docker Compose running and seeded:
```powershell
cd frontend
npx playwright install chromium   # first time only
npm.cmd run test:e2e
```

---

## Known Limitations & Future Enhancements

- **24/7 Calendar SLA**: Deadlines are calculated in continuous UTC calendar hours; business-hour calendars and regional public holidays are deferred enhancements.
- **Manual Ticket Closure**: Tickets remain in `Resolved` until manually closed (or reopened within 7 days); scheduled automatic closure is out of initial mandatory scope.
- **Email Delivery Stub**: By default `EMAIL_ENABLED=false` logs outgoing emails safely in development until SMTP credentials are supplied.
- **Frontend Bundle Size**: Production Vite bundle includes full Recharts visualization components (~785 kB minified) without route-level dynamic chunk splitting.

---

## Suggested Evaluation Demo Sequence (3–5 Minutes)

1. **Customer Portal (`alice.mercer@acme.example.com`)**: Raise a billing/outage ticket using **Predict Category & Priority**, attach a `.txt`/`.log` file, verify `/admin/users` displays **Access Restricted**, and verify internal notes are absent.
2. **Support Agent (`agent1@supportdesk.local`)**: Open the ticket, add an **Internal Note**, run **Analyze Ticket** in the AI Support Assistant, edit the suggested reply draft, click **Use Draft in Public Reply**, and move status to `In Progress` / `Waiting on Customer`.
3. **Cross-Tenant Check (`priya.nair@globex.example.com`)**: Confirm Globex sees only Globex tickets and cannot view Acme records or Acme internal notes.
4. **Team Lead (`lead@supportdesk.local`)**: Inspect the SQL-aggregated Dashboard Analytics (status/priority/category/14-day trends & Team Workload) and review `/sla-breaches`.
5. **Admin (`admin@supportdesk.local`)**: Inspect Users (`/admin/users`), Companies & Contacts (`/companies`), SLA Policies (`/admin/sla`), and System Health (`/system`).
