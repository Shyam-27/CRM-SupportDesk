# SupportDesk CRM — System Architecture

## 1. Architectural Overview

SupportDesk CRM is a multi-company (multi-tenant B2B) Support Ticket Management CRM built with a strict separation between the **React + TypeScript SPA frontend**, the **FastAPI modular backend**, **PostgreSQL** for transactional persistence, **Redis + Celery / Celery Beat** for asynchronous tasks and scheduled SLA monitoring, and a **pluggable AI Service** with deterministic rule-based fallback.

```mermaid
flowchart LR
    subgraph Client["Frontend (React 18 + TypeScript + Vite)"]
        UI["Role-Based Views<br/>(Customer / Agent / Team Lead / Admin)"]
        API_Client["Axios Client + JWT Interceptor"]
        UI --> API_Client
    end

    subgraph Backend["Backend (FastAPI - Python 3.12+)"]
        Router["API Routers (v1)<br/>Validation & HTTP Mapping"]
        Auth["Auth & RBAC Dependencies<br/>(JWT + Argon2 + Tenant Guard)"]
        Services["Domain Services<br/>(Ticket, SLA, Assignment, Notification, Analytics)"]
        AI["Modular AI Service<br/>(LLM Provider + Rule-Based Fallback)"]
        Repos["Repository Layer<br/>(SQLAlchemy 2.x + Tenant Scoping)"]

        Router --> Auth --> Services --> Repos
        Services --> AI
    end

    subgraph Data["Data & Async Infrastructure"]
        PG[("PostgreSQL 16<br/>Normalized Schema + Alembic")]
        Redis[("Redis 7<br/>Broker / Lock / Cache")]
        Worker["Celery Worker<br/>(AI jobs, Email, Attachments)"]
        Beat["Celery Beat<br/>(SLA Breach Sweep)"]
        Storage[("Attachment Storage<br/>(Local Volume / S3-ready)")]
    end

    API_Client -->|HTTPS / REST JSON| Router
    Repos --> PG
    Services -->|Enqueue| Redis
    Services --> Storage
    Redis --> Worker
    Beat -->|Scheduled Ticks| Redis
    Worker --> PG
    Worker --> AI
```

---

## 2. Backend Layered Architecture

To keep business logic out of HTTP route handlers and maintain testability:

1. **API Layer (`app/api/v1/`)**:
   - Thin FastAPI routers handling request parsing (Pydantic v2), dependency injection (`get_current_user`, role checks), and HTTP status code mapping.
   - No direct SQLAlchemy queries or business state transitions inside routers.
2. **Core & Security (`app/core/`)**:
   - Environment configuration (`pydantic-settings`), structured logging, exception handlers (consistent RFC-style JSON error envelope), JWT signing/verification, Argon2 password hashing, and RBAC/Tenant dependencies.
3. **Service Layer (`app/services/`)**:
   - Encapsulates all domain invariants:
     - **TicketService**: State machine enforcement (strict `ALLOWED_TRANSITIONS` + role checks), 7-day reopen window (`resolved` only; `closed` is terminal), optimistic locking (`version`), audit trail (`ticket_history`).
     - **SLAService**: Calendar-hour UTC calculations (initial scope), per-ticket SLA policy snapshotting, separate first-response and resolution tracking, cumulative multi-cycle pause/resume on `waiting_on_customer`, reopen SLA continuation, breach detection, Team Lead escalation.
     - **AssignmentService**: Manual assignment and race-safe round-robin assignment across active & available agents (`SELECT ... FOR UPDATE`).
     - **NotificationService & EmailService**: Idempotent notification creation (`idempotency_key`) and non-blocking SMTP email dispatch with automatic logger-stub fallback when SMTP is disabled or unavailable.
     - **AttachmentService**: Streaming size limit (`5 MB`), path-traversal rejection, strict extension/MIME/magic-byte verification (`.log`, `.txt`, `.json`, `.csv`, `.pcap`, `.pcapng`, `.zip`, `.tar`, `.gz`, `.tgz`), executable binary rejection (PE/ELF/Mach-O), UUID storage paths, and safe download headers (`Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`).
     - **AIService**: Context sanitization (no internal notes, no cross-company data), provider selection, and transparent fallback execution.
4. **Repository Layer (`app/repositories/`)**:
   - Encapsulates SQLAlchemy 2.x queries.
   - Enforces tenant isolation for customer-scoped queries (`company_id == current_user.company_id`).
5. **Workers (`app/workers/`)**:
   - Celery Beat schedules `sla_breach_sweep_task` every 60 seconds with automatic retry/backoff (`max_retries=3`, `acks_late=True`) and a Redis distributed lock (`lock:sla_breach_sweep`) so concurrent workers cannot emit duplicate breach notifications or audit rows.
   - *Scope Note*: Ticket closure (`resolved` → `closed`) is manual in the initial release; automated closure after 7 days is deferred as a future enhancement.

---

## 3. Frontend Architecture

Built with React, TypeScript, Vite, Tailwind CSS, React Router, Axios, and Recharts:

- **Auth & Session Layer (`context/AuthContext.tsx`, `services/api.ts`)**:
  - Stores short-lived JWT access token **in memory only** (React state/context, never `localStorage`), paired with an `HttpOnly`, `SameSite=Lax` refresh cookie and Axios interceptors for automatic silent refresh, `401` handling, and consistent error extraction.
- **Role-Based Route Guards & Layouts (`layouts/`)**:
  - Shared clean SaaS shell (responsive sidebar + top header with notification bell + role badge).
  - Dedicated views and navigation menus tailored to **Customer**, **Agent**, **Team Lead**, and **Admin**.
- **Reusable UI Components (`components/`)**:
  - Status/Priority badges, SLA countdown & breach indicators, Optimistic-lock conflict refresh banner, Confirmation modals, Filterable DataTables, Empty/Loading/Error states, and AI Suggestion drawer/cards (showing `provider_used` and `is_fallback` transparently).

---

## 4. Authentication & Multi-Tenant Isolation Strategy

### 4.1 Authentication, Token Lifecycle & Password Security
- **Password Hashing**: Argon2id via `pwdlib` (`argon2-cffi`), memory-hard and resistant to GPU/ASIC cracking.
- **JWT Access & Refresh Token Rotation**:
  - Short-lived Access Token (15–30 minutes) signed with `HS256` (`JWT_SECRET_KEY`), carrying `sub`, `role`, `company_id`, and `token_version`. Stored **in-memory** on the frontend to prevent XSS token theft.
  - Refresh Token (7 days) stored as a hashed record in `refresh_tokens` (`jti`, `token_hash`, `expires_at`, `revoked_at`, `replaced_by_jti`) and delivered in an `HttpOnly`, `SameSite=Lax`, `Secure` (when HTTPS) cookie scoped to `/api/v1/auth`.
  - **Rotation & Reuse Detection**: Each `POST /auth/refresh` revokes the presented refresh token, issues a new rotated token pair, and links `replaced_by_jti`. Presenting an already-revoked refresh token triggers reuse detection: all active refresh tokens for that user are revoked and `users.token_version` is incremented.
- **Logout & Token Revocation**: `POST /auth/logout` revokes the user's refresh token(s), clears the cookie, and increments `users.token_version` so existing access tokens immediately fail verification.
- **Login Rate Limiting**: Redis-backed rate limiter on `POST /auth/login` (e.g., max 5 attempts per IP+email per 60 seconds; returns `429 Too Many Requests` with `Retry-After`).
- **Server-Side Identity Binding**: Public/self-service payloads cannot set or override `role` or `company_id`. Customer `company_id` and `role` are always resolved server-side from the authenticated database user (only `admin` on `/users` may assign roles or `company_id`).
- **Unauthorized Responses**:
  - Missing/invalid/expired/revoked token → `401 Unauthorized`.
  - Valid token without required role or tenant ownership → `403 Forbidden`.

### 4.2 Role-Based Access Control (RBAC) Matrix

| Capability | Customer | Agent | Team Lead | Admin |
| :--- | :---: | :---: | :---: | :---: |
| Create ticket (own company) | Yes | Yes (for contact) | Yes | Yes |
| View tickets | Own company only | All companies | All companies | All companies |
| Reply publicly | Own company tickets | Yes | Yes | Yes |
| Add/view internal notes | **No (403 / hidden)** | Yes | Yes | Yes |
| Reopen ticket (<= 7 days) | Own company tickets | Yes | Yes | Yes |
| Assign / reassign tickets | No | Claim unassigned / self | Any agent | Any agent |
| Trigger round-robin assign | On ticket creation (auto) / No manual | No | Yes | Yes |
| Manage companies & contacts | View own only | View / Create / Update | View / Create / Update | Full CRUD |
| View & edit AI suggestions | **No** | Yes | Yes | Yes |
| Receive SLA escalations | No | Assigned breach alerts | **Yes (Escalation target)** | Yes |
| Manage SLA policies & users | No | No | View SLA policies | **Full CRUD** |

### 4.3 Multi-Company (Tenant) Isolation
1. **Schema-Level Ownership**:
   - Customer users (`role == 'customer'`) must have a non-null `company_id` (enforced by a PostgreSQL `CHECK` constraint).
   - Staff users (`agent`, `team_lead`, `admin`) have `company_id IS NULL`.
   - `tickets` carries `company_id` AND a composite foreign key `(company_id, contact_id) -> contacts(company_id, id)` so a ticket can never reference a contact from a different company.
2. **Comprehensive Surface-Level Enforcement**:
   - **Tickets**: Customer queries unconditionally filter `company_id == current_user.company_id`; single-record lookups verify ownership and raise `403 Forbidden` on manipulated or cross-company IDs.
   - **Comments**: Inherit ticket-level tenant verification plus a mandatory `is_internal == False` filter for customers (posting `is_internal=True` as a customer returns `403`).
   - **Attachments**: Both upload and download verify `ticket.company_id == current_user.company_id` and confirm `attachment.ticket_id == ticket.id` before reading/serving files.
   - **Notifications**: Scoped strictly to `notifications.user_id == current_user.id`; customers only receive notifications for their own company's tickets and cannot mark or view another user's notifications (`403`/`404`).
   - **Ticket History**: Inherited via ticket ownership check; internal-only audit events/details are excluded for customers.
   - **AI Context & Endpoints**: Customers receive `403 Forbidden` on `/api/v1/ai/*`. The AI context builder strictly excludes `is_internal = True` comments and only uses same-company resolved tickets (never foreign-company tickets or PII).

### 4.4 Ticket Workflow & SLA Calculation Rules
- **Valid Ticket Status Transitions** (enforced in `TicketService`):
  - `new` → `open`, `in_progress`
  - `open` → `in_progress`, `waiting_on_customer`, `resolved`
  - `in_progress` → `open`, `waiting_on_customer`, `resolved`
  - `waiting_on_customer` → `open` (automatic on customer reply or manual staff transition), `in_progress`, `resolved`
  - `resolved` → `closed` (manual closure by staff or owning customer), `open` (reopen **only** if `now_utc() - resolved_at <= 7 days`)
  - `closed` → **terminal** (no transitions allowed; cannot be reopened)
  - Invalid transitions return `422 Unprocessable Entity`; unauthorized role transitions return `403 Forbidden`.
- **SLA Calculation Model (Initial Implementation)**:
  - Uses **24/7 calendar hours/minutes in UTC** (business-hour calendars and holiday schedules are deferred as future enhancements).
  - **Policy Snapshotting**: At ticket creation, `sla_tracking` snapshots `policy_id`, `policy_name`, `snapshot_first_response_minutes`, and `snapshot_resolution_minutes`. Admin updates to `sla_policies` affect only newly created tickets.
  - **Separate Deadlines**: `first_response_due_at` (satisfied on first public staff reply) and `resolution_due_at` (satisfied on transition to `resolved`) are tracked, breached, and reported independently.
  - **Cumulative Pause/Resume**: Transitioning into `waiting_on_customer` sets `is_paused = True` and `paused_at = now_utc()`. Resuming adds `now_utc() - paused_at` to `total_paused_seconds` and shifts `resolution_due_at` (and `first_response_due_at` if still unanswered) forward across any number of pause/resume cycles.
  - **Reopen Behavior**: Reopening (`resolved` → `open` within 7 days) clears `tickets.resolved_at` and `sla_tracking.resolved_at`, increments `reopened_count`, adds the elapsed time spent in `resolved` (`reopened_at - resolved_at`) to `total_paused_seconds`, and shifts `resolution_due_at` forward by that duration while preserving any prior `first_response` completion or breach flags.

---

## 5. Folder Structure

```text
CRM/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   ├── deps.py               # Auth, RBAC, DB session, TenantGuard
│   │   │   └── v1/
│   │   │       ├── router.py
│   │   │       ├── auth.py
│   │   │       ├── users.py
│   │   │       ├── companies.py
│   │   │       ├── contacts.py
│   │   │       ├── tickets.py
│   │   │       ├── sla.py
│   │   │       ├── notifications.py
│   │   │       ├── analytics.py
│   │   │       └── ai.py
│   │   ├── core/
│   │   │   ├── config.py             # Pydantic Settings (.env)
│   │   │   ├── security.py           # JWT + Argon2id
│   │   │   ├── exceptions.py         # Domain exceptions + HTTP handlers
│   │   │   └── logging.py
│   │   ├── db/
│   │   │   ├── base.py
│   │   │   ├── session.py
│   │   │   └── seed.py               # Realistic demo data & accounts
│   │   ├── models/                   # SQLAlchemy 2.x ORM models
│   │   ├── schemas/                  # Pydantic v2 request/response schemas
│   │   ├── repositories/             # Tenant-aware DB queries
│   │   ├── services/                 # Business logic + AI package
│   │   │   └── ai/
│   │   │       ├── base.py
│   │   │       ├── gemini_provider.py
│   │   │       ├── fallback_provider.py
│   │   │       └── service.py
│   │   ├── workers/
│   │   │   ├── celery_app.py
│   │   │   └── tasks.py              # SLA sweep, email/AI tasks
│   │   └── main.py
│   ├── migrations/                   # Alembic versions
│   ├── tests/                        # Pytest + TestClient suite
│   ├── alembic.ini
│   ├── pyproject.toml                # uv-managed Python 3.12 dependencies
│   ├── uv.lock
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── context/
│   │   ├── hooks/
│   │   ├── layouts/
│   │   ├── pages/
│   │   ├── services/
│   │   ├── types/
│   │   ├── App.tsx
│   │   └── main.tsx
│   ├── e2e/                          # Playwright E2E test suite
│   ├── playwright.config.ts
│   ├── package.json
│   └── Dockerfile
├── docs/
│   ├── architecture.md
│   ├── database-design.md
│   ├── api-design.md
│   └── implementation-plan.md
├── docker-compose.yml
├── .env.example
├── .gitignore
└── README.md
```

---

## 6. Key Technical Risks & Mitigations

| Risk / Edge Case | Impact | Mitigation Strategy |
| :--- | :--- | :--- |
| **Concurrent ticket edits overwriting changes** | Lost status/assignment updates | Optimistic locking (`version` integer column) on `tickets`; mismatch returns `409 Conflict` with latest snapshot. |
| **SLA timer inaccuracy during `waiting_on_customer`** | False SLA breaches | Server-side pause (`paused_at`, `total_paused_seconds`) shifts `first_response_due_at` & `resolution_due_at` upon customer reply; Celery sweep skips `is_paused = True`. |
| **Duplicate SLA breach alerts / Celery beat overlap** | Notification spam | Atomic `UPDATE ... WHERE breached = FALSE` + Redis distributed lock + `UNIQUE(idempotency_key)` on `notifications` with `ON CONFLICT DO NOTHING`. |
| **Round-robin assigning to offline/inactive agents** | Unattended tickets | PostgreSQL `SELECT ... FOR UPDATE` over `role='agent' AND is_active=TRUE AND is_available=TRUE` ordered by `last_assigned_at ASC NULLS FIRST`. |
| **Cross-tenant data leakage via API or AI** | Severe security breach | DB-level composite FK `(company_id, contact_id)`, repository-level `company_id` filter for customers, and strict exclusion of internal notes & foreign-company tickets from AI prompts. |
| **Malicious or oversized file uploads** | XSS / DoS / Disk exhaustion | Strict extension (`.log`, `.txt`, `.json`, `.csv`, `.pcap`, `.pcapng`, `.zip`, `.tar`, `.gz`, `.tgz`), MIME, magic-byte & PE/ELF/Mach-O rejection, streaming `5 MB` cap, path-traversal check, UUID disk names, `Content-Disposition: attachment` + `nosniff`. |
| **External AI API missing / rate-limited / down** | Ticket workflow blocked | Graceful catch + automatic fallback to deterministic `RuleBasedFallbackProvider`; response explicitly marks `is_fallback: true` and `provider_used: "fallback_rules"`. |
| **Development vs Docker Python parity** | Native wheel build mismatches | Standardize on **Python 3.12** both locally (managed via `uv`) and in Docker (`python:3.12-slim`) with pure-wheel dependencies (`psycopg[binary]`, `pwdlib[argon2]`). |

---

## 7. Infrastructure & Testing Overview

- **Docker Compose Health Checks & Startup Order**:
  - `postgres` (`pg_isready`) and `redis` (`redis-cli ping`) expose health checks.
  - `backend` depends on `postgres` and `redis` (`condition: service_healthy`), runs `alembic upgrade head` and idempotent seed logic cleanly on an empty DB, and exposes `GET /api/v1/health` as its Docker health check.
  - `celery-worker` and `celery-beat` depend on `postgres`, `redis`, and `backend` (`condition: service_healthy`).
  - `frontend` depends on `backend` (`condition: service_healthy`).
- **Verification Layers**: Backend unit/integration tests (**Pytest + FastAPI TestClient**), frontend component tests (**Vitest + React Testing Library**), and full-stack browser tests (**Playwright**).

---

## 8. Day 5 Frontend Architecture (Implemented)

- **Authentication & Token Storage (`services/api.ts`, `context/AuthContext.tsx`)**:
  - Short-lived access JWTs reside strictly in JS module memory (`inMemoryAccessToken`) and are never written to `localStorage` or `sessionStorage`.
  - Session persistence across reloads runs through `POST /api/v1/auth/refresh` using the `HttpOnly` refresh cookie (`withCredentials: true`).
  - `ProtectedRoute` enforces client-side route guards per role while backend RBAC remains authoritative.
- **Role-Based Portals & Routes (`App.tsx`, `layouts/AppShell.tsx`)**:
  - `/login` (`LoginPage`): validated sign-in with loading/error states and email-only demo account hint buttons.
  - `/dashboard` (`DashboardPage`): server-computed KPIs, status/priority/category/trend Recharts visualizations, role-scoped workload summary, and recent activity powered by `GET /api/v1/analytics/dashboard`.
  - `/tickets`, `/tickets/new`, `/tickets/:ticketId` (`TicketsPage`, `CreateTicketPage`, `TicketDetailPage`): queue filtering, attachment upload/blob download, `409` optimistic-lock reload prompts, 7-day reopen/close confirmation modals, assignment controls, and staff-only Internal Note composer (completely omitted for `customer`).
  - `/companies` (`CompaniesContactsPage`): customer-scoped company/contact/ticket-history view, staff contact creation/editing, and Admin company creation/editing.
  - `/sla-breaches` (`SLABreachesPage`, Team Lead & Admin), `/admin/users` (`AdminUsersPage`, Admin), `/admin/sla` (`AdminSLAPoliciesPage`, Admin), and `/system` (`FoundationStatusPage`, Admin).
  - Header `NotificationBell` polls/syncs unread notifications from `/notifications`, marks individual items read (`PATCH /notifications/{id}/read`), and marks all read (`POST /notifications/read-all`).

---

## 9. Day 6 AI Architecture & SQL Analytics (Implemented)

- **Modular Provider Design (`backend/app/services/ai/`)**:
  - `AIProvider` (`base.py`): defines `analyze_ticket`, `suggest_reply`, and `preview_triage` contracts with structured dataclasses.
  - `GeminiProvider` (`gemini_provider.py`): uses the `google-genai` (v3.9.0) Interactions API (`client.interactions.create`, `store=False`, JSON Schema `response_format`, configurable `AI_TIMEOUT_SECONDS`) defaulting to `gemini-4-hydrogen` (replacing legacy `gemini-2.5-*` per current Gemini SDK guidance).
  - `RuleBasedFallbackProvider` (`fallback_provider.py`): deterministic keyword/punctuation triage and structured reply generator returning `provider_used="fallback_rules"`, `model_name="deterministic-v1"`, and `is_fallback=True`.
  - `AIService` (`service.py`): enforces internal-note exclusion (`is_internal=False`) and strictly same-company historical context via `ai_repository.py`, automatically degrades to fallback on missing `AI_API_KEY`, timeouts, or invalid responses without falsely claiming Gemini was used, and persists analyses in `ai_analyses`.
- **SQL-Aggregated Analytics (`analytics_repository.py`, `analytics_service.py`)**:
  - Computes counts, average resolution hours, status/priority/category distributions, SLA compliance percentage, breach counts, per-agent workload, and 14-day `DATE_TRUNC` trends directly inside PostgreSQL rather than scanning tickets into Python.
  - Customers receive strictly `company_id`-scoped metrics with `agent_workload=[]`; Agents receive only their own workload row; Team Leads and Admins receive full team workload and optional `?company_id=` filtering.
