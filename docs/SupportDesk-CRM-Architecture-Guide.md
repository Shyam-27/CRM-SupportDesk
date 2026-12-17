# SupportDesk CRM — Personal Architecture & Technical Reference Guide

This document is your personal reference guide for understanding, navigating, and defending every architectural, security, database, workflow, SLA, AI, and frontend decision inside **SupportDesk CRM**.

---

## 1. High-Level System & Docker Architecture

SupportDesk CRM runs as **six isolated, health-checked containers** orchestrated by Docker Compose.

```mermaid
flowchart LR
    User["User Browser (Desktop and Mobile)"]
    FE["Frontend Container (React, Vite, Tailwind on Port 5173)"]
    API["Backend Container (FastAPI, Uvicorn on Port 8000)"]
    PG["PostgreSQL 16 Container (13 Tables + Sequence on Port 5432)"]
    RD["Redis 7 Container (Rate Limit, Locks, Celery Broker on Port 6379)"]
    BEAT["Celery Beat Container (60s SLA Sweep Scheduler)"]
    WORKER["Celery Worker Container (Async SLA Sweep and Notifications)"]
    GEMINI["Google Gemini API (gemini-4-hydrogen via Interactions API)"]
    VOL["Docker Volume (UUID Attachment Storage at /app/uploads)"]

    User -->|"HTTP / React SPA"| FE
    User -->|"HTTPS / REST + HttpOnly Cookie"| API
    API -->|"SQLAlchemy 2.x ORM"| PG
    API -->|"Login Rate Limits + Distributed Locks"| RD
    API -->|"Streaming File IO"| VOL
    API -->|"store=False JSON Schema Prompt"| GEMINI
    BEAT -->|"Enqueue sla_breach_sweep_task"| RD
    RD -->|"Task Queue"| WORKER
    WORKER -->|"Atomic Breach Flags + Notifications"| PG
```

### Container Responsibilities
| Container | Image / Runtime | Responsibility |
| :--- | :--- | :--- |
| `supportdesk-frontend` | Node 22 Alpine + Vite | Serves React 18 TypeScript SPA (`5173`) |
| `supportdesk-backend` | Python 3.12 (`uv`) + Uvicorn | FastAPI REST API (`/api/v1`, Swagger `/docs`) |
| `supportdesk-postgres` | `postgres:16-alpine` | Primary transactional relational database (`5432`) |
| `supportdesk-redis` | `redis:7-alpine` | Login throttling, distributed lock, Celery broker/results |
| `supportdesk-celery-worker` | Python 3.12 (`uv`) + Celery | Executes `sla_breach_sweep_task` & `worker_heartbeat` |
| `supportdesk-celery-beat` | Python 3.12 (`uv`) + Celery Beat | Dispatches SLA breach sweep every 60 seconds |

---

## 2. Backend 4-Layer Architecture & Request Flow

Every backend endpoint strictly separates HTTP routing, security checks, domain rules, and database queries.

```mermaid
flowchart TD
    REQ["Incoming HTTP Request"] --> CORS["CORSMiddleware and Exception Handlers"]
    CORS --> AUTH["get_current_user (JWT Access Token + DB Active + token_version Check)"]
    AUTH --> RBAC["require_roles and TenantScope (DB-Derived Role and company_id)"]
    RBAC --> ROUTER["Thin Router Layer (backend/app/api/v1/*.py)"]
    ROUTER --> SERVICE["Service Layer (backend/app/services/*.py)"]
    SERVICE --> REPO["Repository Layer (backend/app/repositories/*.py)"]
    REPO --> DB["PostgreSQL 16 (Composite FKs, Partial Unique Index, Optimistic Lock)"]
    SERVICE --> EXT["Side Effects (Redis Lock, Celery, Disk Attachments, AI Provider)"]
```

### Why This Layering Matters
1. **Routers (`api/v1/`)** contain **zero business logic** — they validate Pydantic schemas, apply `Depends(...)` security guards, delegate to a service, and return response models.
2. **Services (`services/`)** enforce domain state machines, SLA calculations, optimistic locking (`version`), attachment validation, AI fallback selection, and cross-service orchestration.
3. **Repositories (`repositories/`)** isolate SQLAlchemy 2.x queries, apply `company_id` tenant filters consistently, and compute PostgreSQL SQL aggregations (`COUNT`, `AVG`, `GROUP BY`, `DATE_TRUNC`) without loading full tables into Python.
4. **Models (`models/`)** encode structural invariants directly in PostgreSQL so bugs in application code cannot corrupt tenant integrity.

---

## 3. Authentication, Refresh Token Rotation & Security Flow

Access tokens stay strictly in **JavaScript module memory** (`inMemoryAccessToken` in `frontend/src/services/api.ts`) so XSS scripts cannot read tokens from `localStorage` or `sessionStorage`. Long-lived refresh tokens stay in `HttpOnly` cookies with server-side hash storage, single-use rotation, and reuse family revocation.

```mermaid
sequenceDiagram
    participant Browser as "React App (In-Memory Token)"
    participant API as "FastAPI Auth Router"
    participant Redis as "Redis Rate Limiter"
    participant PG as "PostgreSQL (users & refresh_tokens)"

    Browser->>API: "POST /api/v1/auth/login (email, password)"
    API->>Redis: "Check failed login threshold (5 per min per IP+EmailHash)"
    API->>PG: "Verify Argon2id password_hash and is_active"
    PG-->>API: "Valid user + token_version"
    API->>PG: "Insert hashed refresh JTI in refresh_tokens"
    API-->>Browser: "200 OK (access_token in JSON) + Set-Cookie HttpOnly refresh_token"

    Note over Browser,API: "On page reload (F5) or 401 expiry, single-flight refreshSession runs once"
    Browser->>API: "POST /api/v1/auth/refresh (Origin header + HttpOnly Cookie)"
    API->>API: "verify_csrf_origin checks allowed Origin"
    API->>PG: "Lock refresh_tokens row inside transaction (SELECT FOR UPDATE)"
    alt "Token valid and unused"
        API->>PG: "Revoke old JTI, set replaced_by_jti, insert new hashed refresh token"
        API-->>Browser: "200 OK (new access_token) + rotated HttpOnly cookie"
    else "Reused or revoked JTI detected"
        API->>PG: "Revoke entire refresh token family and increment users.token_version"
        API-->>Browser: "401 Unauthorized (Force full re-login)"
    end
```

### Additional Security Guardrails
- **Single-Flight Refresh Deduplication**: `refreshSession()` in `frontend/src/services/api.ts` shares one in-flight Promise across simultaneous React `<StrictMode>` mounts and Axios 401 retries, preventing accidental self-induced reuse revocation on browser refresh.
- **No Role/Company Spoofing**: JWT payload contains identity (`sub`, `tv`) — authorization always checks database-loaded `user.role`, `user.company_id`, and `user.is_active`.
- **Safe Error Envelope**: Unknown emails and wrong passwords return identical `401` errors; cross-company lookups by Customer return `404` rather than `403` to block ID enumeration.

---

## 4. Normalized Database Entity-Relationship Design (13 Tables + 1 Sequence)

```mermaid
erDiagram
    COMPANIES ||--o{ CONTACTS : "owns"
    COMPANIES ||--o{ USERS : "scopes_customers"
    COMPANIES ||--o{ TICKETS : "owns"
    CONTACTS ||--o| USERS : "links_optional_login"
    CONTACTS ||--o{ TICKETS : "submitted_by"
    USERS ||--o{ TICKETS : "created_or_assigned"
    USERS ||--o{ REFRESH_TOKENS : "sessions"
    USERS ||--o{ NOTIFICATIONS : "receives"

    SLA_POLICIES ||--o{ SLA_TRACKING : "policy_reference"
    TICKETS ||--|| SLA_TRACKING : "monitored_by"
    TICKETS ||--o{ TICKET_COMMENTS : "thread"
    TICKETS ||--o{ TICKET_ATTACHMENTS : "files"
    TICKET_COMMENTS ||--o{ TICKET_ATTACHMENTS : "optional_comment_file"
    TICKETS ||--o{ TICKET_ASSIGNMENTS : "assignment_log"
    TICKETS ||--o{ TICKET_HISTORY : "audit_trail"
    TICKETS ||--o{ AI_ANALYSES : "advisory_triage"
    TICKETS ||--o{ NOTIFICATIONS : "alerts"
```

### Critical Database Constraints to Know for Review
- **Composite Tenant Foreign Key (`fk_tickets_company_contact`)**: `contacts` has `UNIQUE (company_id, id)` and `tickets` enforces `(company_id, contact_id) -> contacts(company_id, id)`. A ticket owned by Company A can **never** reference a Contact from Company B.
- **Partial Unique Index (`uq_active_ticket_assignment`)**: Ensures at most **one** row in `ticket_assignments` per `ticket_id` can have `unassigned_at IS NULL`, blocking concurrent double-assignment even under race conditions.
- **Optimistic Concurrency Column (`tickets.version`)**: Integer incremented on every ticket update/assignment/reopen/close. Simultaneous edits with stale `version` immediately fail with `409 Conflict`.
- **Notification Idempotency (`notifications.idempotency_key`)**: Unique key combined with PostgreSQL `ON CONFLICT DO NOTHING` guarantees duplicate SLA sweeps or Celery retries never duplicate alerts.

---

## 5. Ticket Lifecycle, Workflow & SLA Engine

```mermaid
stateDiagram-v2
    [*] --> New : "Customer or Staff creates ticket (SLA policy snapshotted)"
    New --> Open : "Agent claims or Lead assigns"
    New --> InProgress : "Staff starts work"
    Open --> InProgress : "Staff moves to active investigation"
    InProgress --> Open : "Returned to open queue"
    Open --> WaitingOnCustomer : "Pause SLA clock (is_paused=True, paused_at=now)"
    InProgress --> WaitingOnCustomer : "Pause SLA clock (is_paused=True, paused_at=now)"
    WaitingOnCustomer --> Open : "Customer replies or Staff resumes (extend deadlines by pause delta)"
    WaitingOnCustomer --> InProgress : "Staff resumes work (accumulate total_paused_seconds)"
    Open --> Resolved : "Mark resolved (sets resolved_at, checks SLA)"
    InProgress --> Resolved : "Mark resolved"
    WaitingOnCustomer --> Resolved : "Mark resolved"
    Resolved --> Open : "Reopen within 7 days (extends resolution_due_at)"
    Resolved --> Closed : "Manual close (Terminal state)"
    Closed --> [*]
```

### How SLA Calculations Stay Reliable
1. **Policy Snapshotting**: At ticket creation, `sla_tracking` copies `policy_name`, `snapshot_first_response_minutes`, and `snapshot_resolution_minutes`. If an Admin later edits `sla_policies`, existing open tickets keep their original promised deadlines.
2. **24/7 Calendar UTC Math**: Deadlines are stored as timezone-aware UTC timestamps (`TIMESTAMPTZ`).
3. **Cumulative Multi-Cycle Pause/Resume**: Every transition out of `waiting_on_customer` adds `(now - paused_at)` to `total_paused_seconds` and shifts `resolution_due_at` (and `first_response_due_at` if still unanswered) forward.
4. **7-Day Reopen Window**: Reopening is valid **only** when `status == resolved` and `(now - resolved_at) <= 7 days`. Time spent resolved is also added to `total_paused_seconds` while preserving historical `first_responded_at` / breach status.
5. **Distributed Celery Sweep**: Every 60 seconds, Celery Beat triggers `sla_breach_sweep_task`. It acquires a **Redis lock with Lua atomic compare-and-delete release**, skips paused tickets (`is_paused = False`), marks `first_response_breached` and `resolution_breached` independently, sets `escalated_at`, writes `ticket_history`, and sends idempotent alerts to Team Leads.

---

## 6. Modular AI Intelligence & Fallback Pipeline

```mermaid
flowchart TD
    TRIGGER["Staff Clicks Analyze Ticket or Suggest Reply (or Creator Clicks Predict)"]
    BUILD["ai_repository builds TicketAIContext"]
    FILTER1["Filter 1: TicketComment.is_internal == False (Strip Internal Notes)"]
    FILTER2["Filter 2: Resolved Reference Tickets Strictly Match ticket.company_id"]
    SVC["AIService Checks AI_PROVIDER and AI_API_KEY"]
    HASKEY{"Valid API Key Present?"}
    GEMINI["GeminiProvider (google-genai Interactions API, gemini-4-hydrogen, store=False)"]
    OK{"Valid Schema Within Timeout?"}
    FALLBACK["RuleBasedFallbackProvider (Deterministic Keywords and Heuristics)"]
    SAVE["Persist to ai_analyses (provider_used, model_name, is_fallback)"]
    UI["Render Advisory Badges + Editable Draft (Never Auto-Sent)"]

    TRIGGER --> BUILD
    BUILD --> FILTER1
    FILTER1 --> FILTER2
    FILTER2 --> SVC
    SVC --> HASKEY
    HASKEY -->|"Yes"| GEMINI
    HASKEY -->|"No (Empty Key)"| FALLBACK
    GEMINI --> OK
    OK -->|"Yes (is_fallback=False)"| SAVE
    OK -->|"Timeout, Error, or Bad JSON (is_fallback=True)"| FALLBACK
    FALLBACK --> SAVE
    SAVE --> UI
```

### AI Safety & Privacy Contracts
- **Never Leak Internal Notes**: `TicketComment.is_internal == True` is filtered in SQL and verified again inside `AIService.build_ticket_context()`.
- **Never Leak Cross-Tenant History**: Historical solved-ticket context queries strictly `Ticket.company_id == ticket.company_id`.
- **Zero External Retention**: `GeminiProvider` passes `store=False` to `client.interactions.create(...)`.
- **Honest Provider Reporting**: When fallback executes, `is_fallback` is always `True`, `provider_used="fallback_rules"`, and `model_name="deterministic-v1"`.
- **Human-in-the-Loop**: Drafts populate an editable textarea (`ai-draft-reply`) and require explicit agent click to copy into the reply box (`Use Draft in Public Reply`) and another click (`Send Reply`) to send.

---

## 7. Role-Based Access Matrix

| Capability / Resource | Customer | Support Agent | Team Lead | Admin |
| :--- | :--- | :--- | :--- | :--- |
| View/Create Tickets | Own company only | All tickets | All tickets | All tickets |
| Public Comments & Attachments | Own company tickets | All tickets | All tickets | All tickets |
| View & Post Internal Notes | Blocked (`403` / stripped) | Allowed | Allowed | Allowed |
| Claim Ticket / Round-Robin Availability | Blocked (`403`) | Allowed (`claim` + toggle) | Allowed (`claim` + toggle) | Blocked/Admin only assigns |
| Manual & Round-Robin Assignment | Blocked (`403`) | Blocked (`403`) | Allowed | Allowed |
| Reopen (`<=7d`) & Close Ticket | Own company (`resolved` only) | Allowed | Allowed | Allowed |
| View Companies & Contacts | Own company read-only | Search + Create/Edit contacts | Search + Create/Edit contacts | Full Company & Contact CRUD |
| View SLA Breaches (`/sla-breaches`) | Blocked (`403`) | Blocked (`403`) | Allowed | Allowed |
| AI Triage Preview (`POST /ai/predict`) | Allowed (draft text only) | Allowed | Allowed | Allowed |
| AI Analyze & Suggest Reply (`/ai/tickets/*`) | Blocked (`403`) | Allowed | Allowed | Allowed |
| Dashboard Analytics (`/analytics/dashboard`) | Company-scoped (`workload=[]`) | Global (`workload=[self]`) | Global + Full Team Workload | Global + Full Team Workload |
| User & SLA Policy Management | Blocked (`403`) | Blocked (`403`) | Blocked (`403`) | Allowed |

---

## 8. File Attachment Security Controls

Every upload passes through strict streaming validation inside `AttachmentService`:
1. **Extension Allowlist**: `.log`, `.txt`, `.json`, `.csv`, `.pcap`, `.pcapng`, `.zip`, `.tar`, `.gz`, `.tgz`.
2. **Size Cap**: Streamed in chunks and aborted above `5 MB` (`422` / `413` safe rejection without exhausting memory).
3. **Executable Signature Rejection**: Inspects leading bytes and rejects **PE** (`MZ`), **ELF** (`\x7fELF`), and **Mach-O** binaries regardless of file extension.
4. **Magic-Byte / Content Validation**: Verifies gzip/tar/zip/pcap/pcapng headers and UTF-8/JSON/CSV validity — preventing MIME spoofing (e.g., renaming `.png` or `.exe` to `.txt`).
5. **Path Traversal & Safe Downloads**: Generates UUIDv4 storage names inside `/app/uploads`, never exposes physical paths, and serves downloads with `Content-Disposition: attachment` and `X-Content-Type-Options: nosniff`.

---

## 9. REST API Modules Overview (`/api/v1`)

| Prefix | Router File | Key Endpoints |
| :--- | :--- | :--- |
| `/health` | `health.py` | `GET /health` (PostgreSQL + Redis checks) |
| `/auth` | `auth.py` | `POST /login`, `POST /refresh`, `POST /logout`, `GET /me` |
| `/users` | `users.py` | `GET /users`, `POST /users`, `PATCH /users/{id}`, `PATCH /users/me/availability` |
| `/companies` | `companies.py` | `GET /companies`, `POST /companies`, `GET /companies/{id}`, `PATCH /companies/{id}` |
| `/contacts` | `contacts.py` | `GET /contacts`, `POST /contacts`, `PATCH /contacts/{id}`, `GET /contacts/{id}/tickets` |
| `/tickets` | `tickets.py` | CRUD, `/assign`, `/reopen`, `/close`, `/comments`, `/attachments`, `/attachments/{id}/download` |
| `/sla` | `sla.py` | `GET/POST /policies`, `PUT /policies/{priority}`, `GET /tickets/{id}`, `GET /breaches` |
| `/notifications` | `notifications.py` | `GET /notifications`, `PATCH /{id}/read`, `POST /read-all` |
| `/ai` | `ai.py` | `POST /predict`, `POST /tickets/{id}/analyze`, `GET /tickets/{id}/analyses`, `POST /tickets/{id}/suggest-reply` |
| `/analytics` | `analytics.py` | `GET /dashboard` (SQL aggregations) |

---

## 10. Quick Commands & Verification Cheat Sheet

### Start & Inspect Services
```powershell
cd D:\CRM
docker compose up --build -d --wait
docker compose ps -a
```

### Migrate & Seed Clean Database
```powershell
docker compose exec backend uv run --no-sync alembic upgrade head
docker compose exec backend uv run --no-sync python -m app.db.seed
```

### Run All Test Suites
```powershell
# 1. Backend Regression Suite (53 Pytest tests in Docker against PostgreSQL & Redis)
docker build --target test -t crm-backend-test ./backend
docker run --rm --network crm_default --env-file .env crm-backend-test

# 2. Frontend Unit Tests + TypeScript + Production Build (21 Vitest tests)
cd D:\CRM\frontend
npm.cmd test
npm.cmd run build

# 3. Playwright End-to-End Browser Tests (against live Docker stack)
npm.cmd run test:e2e
```
