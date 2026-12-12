# SupportDesk CRM — Database Design

## 1. Design Principles

- **PostgreSQL 16** with **SQLAlchemy 2.x** ORM and **Alembic** migrations.
- **UUID primary keys** (or `BIGINT` / `UUID` — we use `UUID v4` for external-facing entities to prevent ID enumeration, and server-side UTC `TIMESTAMPTZ` for all timestamps).
- **Referential Integrity & Composite Tenant Constraints**:
  - `contacts` has `UNIQUE (company_id, id)`.
  - `tickets` references `contacts` via `(company_id, contact_id) -> contacts(company_id, id)` so a ticket can never belong to Company A while linking a Contact from Company B.
- **Optimistic Concurrency Control**: `tickets.version` (`INTEGER NOT NULL DEFAULT 1`).
- **Idempotency**: `notifications.idempotency_key` (`VARCHAR(255) UNIQUE`).
- **Auditability**: Every meaningful mutation on a ticket writes an immutable row in `ticket_history`.

---

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    COMPANIES ||--o{ USERS : employs_customers
    COMPANIES ||--o{ CONTACTS : has
    COMPANIES ||--o{ TICKETS : owns
    CONTACTS ||--o| USERS : linked_account
    CONTACTS ||--o{ TICKETS : submits
    USERS ||--o{ TICKETS : created_or_assigned
    TICKETS ||--o{ TICKET_COMMENTS : has
    USERS ||--o{ TICKET_COMMENTS : authors
    TICKETS ||--o{ TICKET_ATTACHMENTS : has
    TICKET_COMMENTS ||--o{ TICKET_ATTACHMENTS : optional_comment
    TICKETS ||--o{ TICKET_ASSIGNMENTS : tracks
    USERS ||--o{ TICKET_ASSIGNMENTS : agent_history
    SLA_POLICIES ||--o{ SLA_TRACKING : governs
    TICKETS ||--|| SLA_TRACKING : monitored_by
    TICKETS ||--o{ TICKET_HISTORY : audits
    USERS ||--o{ TICKET_HISTORY : actor
    USERS ||--o{ REFRESH_TOKENS : owns
    TICKETS ||--o{ AI_ANALYSES : analyzed_by
    USERS ||--o{ NOTIFICATIONS : receives
    TICKETS ||--o{ NOTIFICATIONS : relates_to
```

---

## 3. Table Specifications

### 3.1 `companies`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | Default `uuid4()` |
| `name` | `VARCHAR(150)` | `NOT NULL`, `UNIQUE` | Company legal/display name |
| `domain` | `VARCHAR(150)` | `NULL` | Optional email domain (e.g. `acme.com`) |
| `industry` | `VARCHAR(100)` | `NULL` | |
| `plan_tier` | `VARCHAR(50)` | `NOT NULL DEFAULT 'standard'` | `standard`, `growth`, `enterprise` |
| `is_active` | `BOOLEAN` | `NOT NULL DEFAULT TRUE` | Soft disable |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

### 3.2 `contacts`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `company_id` | `UUID` | `NOT NULL`, FK → `companies.id` | Tenant owner |
| `full_name` | `VARCHAR(150)` | `NOT NULL` | |
| `email` | `VARCHAR(255)` | `NOT NULL` | Unique per company `UNIQUE(company_id, email)` |
| `phone` | `VARCHAR(40)` | `NULL` | |
| `job_title` | `VARCHAR(100)` | `NULL` | |
| `is_active` | `BOOLEAN` | `NOT NULL DEFAULT TRUE` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

- **Indexes & Constraints**: `UNIQUE (company_id, id)` (enables composite FK from `tickets`), `UNIQUE (company_id, email)`, `INDEX ix_contacts_company_id (company_id)`.

### 3.3 `users`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `email` | `VARCHAR(255)` | `NOT NULL`, `UNIQUE` | Login identifier |
| `password_hash` | `VARCHAR(255)` | `NOT NULL` | Argon2id hash |
| `full_name` | `VARCHAR(150)` | `NOT NULL` | |
| `role` | `ENUM('customer','agent','team_lead','admin')` | `NOT NULL` | RBAC role |
| `company_id` | `UUID` | `NULL`, FK → `companies.id` | Required for `customer`, `NULL` for staff |
| `contact_id` | `UUID` | `NULL`, FK → `contacts.id` | Optional link for customer user |
| `is_active` | `BOOLEAN` | `NOT NULL DEFAULT TRUE` | Account enabled |
| `is_available` | `BOOLEAN` | `NOT NULL DEFAULT TRUE` | Round-robin eligibility for agents |
| `last_assigned_at` | `TIMESTAMPTZ` | `NULL` | Round-robin fairness pointer |
| `token_version` | `INTEGER` | `NOT NULL DEFAULT 1` | Incremented on password change / logout-all |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

- **Constraints**:
  - `CHECK ((role = 'customer' AND company_id IS NOT NULL) OR (role <> 'customer' AND company_id IS NULL))`
- **Indexes**: `ix_users_role_active_avail (role, is_active, is_available, last_assigned_at)`, `ix_users_company_id (company_id)`.

### 3.4 `tickets`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `ticket_number` | `VARCHAR(30)` | `NOT NULL`, `UNIQUE` | Human-readable e.g. `TCK-0001` (sequence-backed) |
| `company_id` | `UUID` | `NOT NULL`, FK → `companies.id` | Tenant owner |
| `contact_id` | `UUID` | `NOT NULL` | Composite FK `(company_id, contact_id)` → `contacts(company_id, id)` |
| `created_by_id` | `UUID` | `NOT NULL`, FK → `users.id` | User who logged the ticket |
| `assigned_to_id` | `UUID` | `NULL`, FK → `users.id` | Currently assigned active agent |
| `title` | `VARCHAR(200)` | `NOT NULL` | |
| `description` | `TEXT` | `NOT NULL` | |
| `category` | `ENUM('billing','technical','account','feature_request','bug','general')` | `NOT NULL DEFAULT 'general'` | |
| `priority` | `ENUM('low','medium','high','urgent')` | `NOT NULL DEFAULT 'medium'` | |
| `status` | `ENUM('new','open','in_progress','waiting_on_customer','resolved','closed')` | `NOT NULL DEFAULT 'new'` | State machine enforced in service |
| `version` | `INTEGER` | `NOT NULL DEFAULT 1` | Optimistic lock version |
| `first_responded_at` | `TIMESTAMPTZ` | `NULL` | First public staff reply |
| `resolved_at` | `TIMESTAMPTZ` | `NULL` | Used for 7-day reopen check & resolution time |
| `closed_at` | `TIMESTAMPTZ` | `NULL` | |
| `reopened_count` | `INTEGER` | `NOT NULL DEFAULT 0` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

- **Indexes**:
  - `ix_tickets_company_status (company_id, status)`
  - `ix_tickets_assigned_status (assigned_to_id, status)`
  - `ix_tickets_status_priority (status, priority)`
  - `ix_tickets_created_at (created_at DESC)`

### 3.5 `ticket_comments`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `ticket_id` | `UUID` | `NOT NULL`, FK → `tickets.id` (`ON DELETE CASCADE`) | |
| `author_id` | `UUID` | `NOT NULL`, FK → `users.id` | |
| `body` | `TEXT` | `NOT NULL` | |
| `is_internal` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Staff-only internal note when `TRUE` |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

- **Indexes**: `ix_comments_ticket_created (ticket_id, created_at ASC)`.

### 3.6 `ticket_attachments`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `ticket_id` | `UUID` | `NOT NULL`, FK → `tickets.id` (`ON DELETE CASCADE`) | |
| `comment_id` | `UUID` | `NULL`, FK → `ticket_comments.id` | Optional association |
| `uploaded_by_id` | `UUID` | `NOT NULL`, FK → `users.id` | |
| `original_filename` | `VARCHAR(255)` | `NOT NULL` | Sanitized display name |
| `stored_filename` | `VARCHAR(255)` | `NOT NULL`, `UNIQUE` | UUID filename on disk |
| `content_type` | `VARCHAR(120)` | `NOT NULL` | Verified MIME type |
| `file_size_bytes` | `INTEGER` | `NOT NULL` | Enforced <= `MAX_ATTACHMENT_SIZE_BYTES` |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

### 3.7 `ticket_assignments`
Prevents invalid overlapping active assignments and preserves full assignment history.

| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `ticket_id` | `UUID` | `NOT NULL`, FK → `tickets.id` (`ON DELETE CASCADE`) | |
| `agent_id` | `UUID` | `NOT NULL`, FK → `users.id` | |
| `assigned_by_id` | `UUID` | `NULL`, FK → `users.id` | `NULL` if system round-robin |
| `assignment_type` | `ENUM('manual','round_robin','claim')` | `NOT NULL` | |
| `is_active` | `BOOLEAN` | `NOT NULL DEFAULT TRUE` | |
| `assigned_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `unassigned_at` | `TIMESTAMPTZ` | `NULL` | |

- **Partial Unique Index**:
  - `CREATE UNIQUE INDEX uq_active_ticket_assignment ON ticket_assignments (ticket_id) WHERE is_active = TRUE;`
  - Guarantees at the database level that a ticket can **never** have two simultaneous active assignments.

### 3.8 `sla_policies`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `priority` | `ENUM('low','medium','high','urgent')` | `NOT NULL`, `UNIQUE` | One active rule per priority |
| `name` | `VARCHAR(100)` | `NOT NULL` | e.g., `High Priority SLA` |
| `first_response_minutes` | `INTEGER` | `NOT NULL` | e.g., `240` for High (4 hours) |
| `resolution_minutes` | `INTEGER` | `NOT NULL` | e.g., `1440` for High (24 hours) |
| `is_active` | `BOOLEAN` | `NOT NULL DEFAULT TRUE` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

### 3.9 `sla_tracking`
Stores per-ticket SLA deadlines and **snapshots the applied policy values** at creation so later admin changes to `sla_policies` never alter existing tickets. Initial calculations use 24/7 calendar minutes in UTC.

| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `ticket_id` | `UUID` | `NOT NULL`, `UNIQUE`, FK → `tickets.id` (`ON DELETE CASCADE`) | 1:1 with ticket |
| `policy_id` | `UUID` | `NOT NULL`, FK → `sla_policies.id` | Reference to source policy |
| `policy_name` | `VARCHAR(100)` | `NOT NULL` | Snapshot of policy name at creation |
| `snapshot_first_response_minutes` | `INTEGER` | `NOT NULL` | Snapshot of first-response SLA target |
| `snapshot_resolution_minutes` | `INTEGER` | `NOT NULL` | Snapshot of resolution SLA target |
| `first_response_due_at` | `TIMESTAMPTZ` | `NOT NULL` | Shifted on resume from pause if unanswered |
| `first_responded_at` | `TIMESTAMPTZ` | `NULL` | Set on first public staff reply |
| `first_response_breached` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Tracked independently |
| `resolution_due_at` | `TIMESTAMPTZ` | `NOT NULL` | Shifted on resume from pause & reopen |
| `resolved_at` | `TIMESTAMPTZ` | `NULL` | Cleared if ticket is reopened within 7 days |
| `resolution_breached` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Preserved across reopen if already breached |
| `is_paused` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | `TRUE` when `waiting_on_customer` |
| `paused_at` | `TIMESTAMPTZ` | `NULL` | Timestamp current pause began |
| `total_paused_seconds` | `INTEGER` | `NOT NULL DEFAULT 0` | Cumulative pause duration across cycles |
| `escalated_at` | `TIMESTAMPTZ` | `NULL` | Set when escalated to Team Lead |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

- **Indexes**: `ix_sla_tracking_sweep (is_paused, first_response_breached, first_response_due_at, resolution_breached, resolution_due_at)`.
- **Multi-Cycle Pause & Reopen Behavior**: Every transition into `waiting_on_customer` sets `paused_at` and `is_paused = TRUE`; every resume accumulates `(now - paused_at)` into `total_paused_seconds` and extends `resolution_due_at` (and `first_response_due_at` if `first_responded_at IS NULL`). On reopen (`resolved` → `open` within 7 days), `(reopened_at - resolved_at)` is likewise added to `total_paused_seconds` and `resolution_due_at`, and `resolved_at` is cleared.

### 3.10 `ticket_history`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `ticket_id` | `UUID` | `NOT NULL`, FK → `tickets.id` (`ON DELETE CASCADE`) | |
| `actor_id` | `UUID` | `NULL`, FK → `users.id` | `NULL` for system/Celery |
| `event_type` | `VARCHAR(60)` | `NOT NULL` | e.g., `created`, `status_changed`, `assigned`, `priority_changed`, `sla_breached`, `reopened` |
| `field_name` | `VARCHAR(60)` | `NULL` | |
| `old_value` | `TEXT` | `NULL` | |
| `new_value` | `TEXT` | `NULL` | |
| `metadata_json` | `JSONB` | `NULL` | Extra structured details |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

- **Indexes**: `ix_ticket_history_ticket_created (ticket_id, created_at ASC)`.

### 3.11 `notifications`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `user_id` | `UUID` | `NOT NULL`, FK → `users.id` (`ON DELETE CASCADE`) | Recipient |
| `ticket_id` | `UUID` | `NULL`, FK → `tickets.id` (`ON DELETE CASCADE`) | Related ticket |
| `notification_type` | `ENUM('new_ticket','ticket_assigned','customer_reply','agent_reply','sla_breach')` | `NOT NULL` | |
| `title` | `VARCHAR(200)` | `NOT NULL` | |
| `message` | `TEXT` | `NOT NULL` | |
| `is_read` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | |
| `idempotency_key` | `VARCHAR(255)` | `NOT NULL`, `UNIQUE` | Prevents duplicate notifications |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

- **Indexes**: `ix_notifications_user_unread (user_id, is_read, created_at DESC)`.

### 3.12 `ai_analyses`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `ticket_id` | `UUID` | `NOT NULL`, FK → `tickets.id` (`ON DELETE CASCADE`) | |
| `suggested_category` | `VARCHAR(50)` | `NULL` | |
| `suggested_priority` | `VARCHAR(30)` | `NULL` | |
| `sentiment` | `ENUM('angry','frustrated','neutral','positive')` | `NULL` | |
| `is_urgent_flagged` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | True if angry/urgent detected |
| `suggested_reply` | `TEXT` | `NULL` | Editable draft for agents |
| `confidence` | `FLOAT` | `NULL` | `0.0` – `1.0` |
| `provider_used` | `VARCHAR(60)` | `NOT NULL` | e.g., `gemini`, `fallback_rules` |
| `model_name` | `VARCHAR(100)` | `NULL` | Exact model or `"rule-engine-v1"` |
| `is_fallback` | `BOOLEAN` | `NOT NULL` | Explicitly tracks fallback mode |
| `reasoning` | `TEXT` | `NULL` | Short explanation of suggestion |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

### 3.13 `refresh_tokens`
Supports secure refresh-token rotation, logout revocation, and stolen-token reuse detection.

| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `user_id` | `UUID` | `NOT NULL`, FK → `users.id` (`ON DELETE CASCADE`) | Token owner |
| `jti` | `UUID` | `NOT NULL`, `UNIQUE` | JWT token ID |
| `token_hash` | `VARCHAR(255)` | `NOT NULL`, `UNIQUE` | SHA-256 hash of opaque/JWT refresh token |
| `expires_at` | `TIMESTAMPTZ` | `NOT NULL` | Expiration timestamp |
| `revoked_at` | `TIMESTAMPTZ` | `NULL` | Set on rotation or logout |
| `replaced_by_jti` | `UUID` | `NULL` | Links rotation chain |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

- **Indexes**: `ix_refresh_tokens_user_active (user_id, revoked_at, expires_at)`.
