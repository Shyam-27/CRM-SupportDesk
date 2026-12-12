# SupportDesk CRM — REST API Design (`/api/v1`)

## 1. API Conventions

- **Base URL**: `/api/v1`
- **Authentication**:
  - `Authorization: Bearer <access_token>` (stored **in memory** on the frontend; never in `localStorage`).
  - Refresh token stored in an `HttpOnly`, `SameSite=Lax`, `Secure` (HTTPS) cookie scoped to `/api/v1/auth` with rotation on every refresh.
- **Server-Side Ownership & Role Integrity**:
  - Self-service endpoints (`POST /auth/login`, `POST /tickets`, etc.) never accept client-supplied `role` or cross-company `company_id` overrides for customers; tenant scope and role are always derived from the verified user record.
- **Consistent Error Envelope**:
  ```json
  {
    "error": {
      "code": "CONFLICT_OPTIMISTIC_LOCK",
      "message": "Ticket was modified by another user. Refresh and retry.",
      "details": { "current_version": 4 }
    }
  }
  ```
- **Standard Status Codes**:
  - `200 OK`, `201 Created`, `204 No Content`
  - `400 Bad Request` (malformed state or domain constraint)
  - `401 Unauthorized` (missing/expired/invalid/revoked JWT)
  - `403 Forbidden` (insufficient role, internal note access by customer, or cross-tenant access via manipulated IDs)
  - `404 Not Found`
  - `409 Conflict` (optimistic locking mismatch or duplicate email/name)
  - `422 Unprocessable Entity` (validation error, invalid status transition, invalid file type/size, expired 7-day reopen window, attempt to reopen `closed` ticket)
  - `429 Too Many Requests` (login rate limit exceeded, with `Retry-After`)

---

## 2. Endpoints by Module

### 2.1 Health (`/health`)
| Method | Path | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/health` | Public | Liveness & DB/Redis readiness check |

### 2.2 Auth (`/auth`)
| Method | Path | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/auth/login` | Public (Rate-limited) | Authenticate email + password (Redis rate-limited: max 5 attempts/min per IP+email → `429`), return in-memory access token + user profile and set `HttpOnly` refresh cookie |
| `POST` | `/auth/refresh` | Refresh Cookie | Rotate refresh token (revokes old `jti`, issues new pair; reuse of revoked token revokes all user sessions and bumps `token_version`) |
| `POST` | `/auth/logout` | Any Authenticated | Revoke active refresh token(s), clear cookie, and increment `users.token_version` |
| `GET` | `/auth/me` | Any Authenticated | Get current authenticated user profile |

### 2.3 Users (`/users`)
| Method | Path | Roles | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/users` | `agent`, `team_lead`, `admin` | List users (filter by `role`, `is_active`, `is_available`, `company_id`) |
| `POST` | `/users` | `admin` | Create user (staff or company-linked customer) |
| `PATCH` | `/users/{user_id}` | `admin` | Update role, `is_active`, `is_available`, `company_id` |
| `PATCH` | `/users/me/availability` | `agent`, `team_lead` | Toggle own `is_available` status for round-robin |

### 2.4 Companies (`/companies`)
| Method | Path | Roles | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/companies` | `agent`, `team_lead`, `admin` | Search & paginate companies (`q`, `is_active`) |
| `GET` | `/companies/{company_id}` | `customer` (own only), `agent`, `team_lead`, `admin` | View company details |
| `POST` | `/companies` | `admin` | Create company |
| `PATCH` | `/companies/{company_id}` | `admin` | Update company details |

### 2.5 Contacts (`/contacts`)
| Method | Path | Roles | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/contacts` | `customer` (own company), `agent`, `team_lead`, `admin` | List/search contacts (`company_id`, `q`) |
| `GET` | `/contacts/{contact_id}` | `customer` (own company), `agent`, `team_lead`, `admin` | View contact + ticket history summary |
| `GET` | `/contacts/{contact_id}/tickets` | `customer` (own company), `agent`, `team_lead`, `admin` | Ticket history for contact |
| `POST` | `/contacts` | `agent`, `team_lead`, `admin` | Create contact under a company |
| `PATCH` | `/contacts/{contact_id}` | `agent`, `team_lead`, `admin` | Update contact |

### 2.6 Tickets (`/tickets`)
All `/tickets/*` endpoints enforce strict server-side tenant isolation (`company_id == current_user.company_id` for `customer` role: direct lookups with another company's `ticket_id` return `404 Not Found` to avoid disclosing record existence, while cross-company `company_id` payload/query manipulation or unauthorized actions return `403 Forbidden`) and valid status transition checks (`new → open | in_progress`, `open → in_progress | waiting_on_customer | resolved`, `in_progress → open | waiting_on_customer | resolved`, `waiting_on_customer → open | in_progress | resolved`, `resolved → closed | open (<= 7d)`, `closed → terminal`).

| Method | Path | Roles | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/tickets` | All (customer scoped to `company_id`) | Filterable list (`status`, `priority`, `category`, `assigned_to_id`, `company_id`, `sla_breached`, `q`, pagination) |
| `POST` | `/tickets` | All | Create ticket (customer `company_id` derived from auth token, never payload; optional `auto_assign=true` triggers round-robin); snapshots SLA policy into `sla_tracking` & logs `ticket_history` |
| `GET` | `/tickets/{ticket_id}` | All (tenant-checked) | Full ticket detail, SLA status, history (internal details stripped), comments (internal notes stripped for `customer`), attachments |
| `PATCH` | `/tickets/{ticket_id}` | `agent`, `team_lead`, `admin` | Update `title`, `description`, `category`, `priority`, `status` (validates state machine transition; requires `version` for optimistic lock → `409`) |
| `POST` | `/tickets/{ticket_id}/assign` | `agent` (self-claim), `team_lead`, `admin` | Assign manually (`agent_id`) or via `mode: "round_robin"` (requires `version`) |
| `POST` | `/tickets/{ticket_id}/reopen` | All (tenant-checked) | Reopen a `resolved` ticket if `now() - resolved_at <= 7 days` (rejects `closed` or > 7 days with `422`; requires `version`) |
| `POST` | `/tickets/{ticket_id}/close` | All (tenant-checked) | Manually close a `resolved` ticket (`resolved` → `closed`; terminal state; requires `version`) |
| `GET` | `/tickets/{ticket_id}/history` | All (tenant-checked) | Audit log of ticket changes (scoped to tenant; internal-note events excluded for `customer`) |
| `GET` | `/tickets/{ticket_id}/comments` | All (tenant-checked) | List comments (excludes `is_internal=true` for `customer`) |
| `POST` | `/tickets/{ticket_id}/comments` | All (tenant-checked) | Add reply or internal note (`is_internal=true` rejected with `403` for `customer`); resumes SLA if customer replies on `waiting_on_customer` |
| `GET` | `/tickets/{ticket_id}/attachments` | All (tenant-checked) | List ticket attachment metadata (stored filenames & disk paths omitted) |
| `POST` | `/tickets/{ticket_id}/attachments` | All (tenant-checked) | Streaming validated upload (<= 5 MB; `.log,.txt,.json,.csv,.pcap,.pcapng,.zip,.tar,.gz,.tgz`; PE/ELF/Mach-O & path-traversal rejected) |
| `GET` | `/tickets/{ticket_id}/attachments/{attachment_id}/download` | All (tenant-checked) | Authenticated download with `Content-Disposition: attachment` and `X-Content-Type-Options: nosniff` |

### 2.7 SLA Policies (`/sla`)
| Method | Path | Roles | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/sla/policies` | Any Authenticated | List configured SLA rules per priority |
| `POST` | `/sla/policies` | `admin` | Create SLA rule for an unconfigured priority (`409` on duplicate) |
| `PUT` | `/sla/policies/{priority}` | `admin` | Update `name`, `first_response_minutes`, `resolution_minutes`, `is_active` (existing ticket snapshots unaffected) |
| `GET` | `/sla/tickets/{ticket_id}` | All (tenant-checked) | Retrieve per-ticket snapshotted SLA status & deadlines (`404` on cross-company ID) |
| `GET` | `/sla/breaches` | `team_lead`, `admin` | List currently breached or escalated tickets (`breach_type` filter) |

### 2.8 Notifications (`/notifications`)
| Method | Path | Roles | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/notifications` | Any Authenticated | List strictly current user's notifications (`user_id == current_user.id`, `unread_only`, `unread_count`, pagination) |
| `PATCH` | `/notifications/{notification_id}/read` | Any Authenticated (owner) | Mark single notification as read (`404` if missing or owned by another user) |
| `POST` | `/notifications/read-all` | Any Authenticated | Mark all current user's unread notifications as read |

### 2.9 Analytics & Dashboards (`/analytics`)
| Method | Path | Roles | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/analytics/dashboard` | All (scoped by role) | SQL-aggregated metrics (`?company_id=` for staff, `?trend_days=7..30`): total/open/resolved/closed counts, avg resolution hours, SLA compliance %, first-response & resolution breaches, status/priority/category breakdowns, 14-day trend series, role-scoped `agent_workload` (omitted for customers; self-scoped for agents), and 5 recent tickets |

### 2.10 AI Assistant (`/ai`)
| Method | Path | Roles | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/ai/predict` | Any Authenticated | Stateless advisory triage prediction (`suggested_category`, `suggested_priority`, `sentiment`, `is_urgent_flagged`, `provider_used`, `is_fallback`) from unsaved draft `{title, description}` during ticket creation |
| `POST` | `/ai/tickets/{ticket_id}/analyze` | `agent`, `team_lead`, `admin` | Run classification, priority prediction, sentiment analysis, urgent flagging, and editable draft reply using only public comments and same-company resolved tickets; persists record to `ai_analyses` (`403` for customers) |
| `GET` | `/ai/tickets/{ticket_id}/analyses` | `agent`, `team_lead`, `admin` | Retrieve persisted AI analyses for a ticket (`provider_used`, `model_name`, `is_fallback`, `sentiment`, `suggested_reply`) (`403` for customers) |
| `POST` | `/ai/tickets/{ticket_id}/suggest-reply` | `agent`, `team_lead`, `admin` | Generate/regenerate editable draft reply with optional `{tone, instructions}`; persists record to `ai_analyses` and never auto-sends replies (`403` for customers) |
