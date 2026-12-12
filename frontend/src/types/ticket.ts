import type { UserRole } from "./auth";

export type TicketCategory =
  | "billing"
  | "technical"
  | "account"
  | "feature_request"
  | "bug"
  | "general";

export type TicketPriority = "low" | "medium" | "high" | "urgent";

export type TicketStatus =
  | "new"
  | "open"
  | "in_progress"
  | "waiting_on_customer"
  | "resolved"
  | "closed";

export interface SLATrackingSummary {
  policy_name: string;
  snapshot_first_response_minutes: number;
  snapshot_resolution_minutes: number;
  first_response_due_at: string;
  first_responded_at: string | null;
  first_response_breached: boolean;
  resolution_due_at: string;
  resolved_at: string | null;
  resolution_breached: boolean;
  is_paused: boolean;
  paused_at: string | null;
  total_paused_seconds: number;
  escalated_at: string | null;
}

export interface TicketComment {
  id: string;
  ticket_id: string;
  author_id: string;
  author_name: string;
  author_role: UserRole;
  body: string;
  is_internal: boolean;
  created_at: string;
}

export interface TicketHistoryItem {
  id: string;
  ticket_id: string;
  actor_id: string | null;
  actor_name: string | null;
  event_type: string;
  field_name: string | null;
  old_value: string | null;
  new_value: string | null;
  metadata_json: Record<string, unknown> | null;
  created_at: string;
}

export interface TicketAttachment {
  id: string;
  ticket_id?: string;
  comment_id?: string | null;
  uploaded_by_id?: string;
  original_filename: string;
  content_type: string;
  file_size_bytes: number;
  created_at: string;
}

export interface TicketSummary {
  id: string;
  ticket_number: string;
  company_id: string;
  company_name: string;
  contact_id: string;
  contact_name: string;
  created_by_id: string;
  assigned_to_id: string | null;
  assigned_to_name: string | null;
  title: string;
  category: TicketCategory;
  priority: TicketPriority;
  status: TicketStatus;
  version: number;
  first_responded_at: string | null;
  resolved_at: string | null;
  closed_at: string | null;
  reopened_count: number;
  created_at: string;
  updated_at: string;
  sla_tracking: SLATrackingSummary | null;
}

export interface TicketDetail extends TicketSummary {
  description: string;
  comments: TicketComment[];
  history: TicketHistoryItem[];
  attachments: TicketAttachment[];
}

export interface TicketListResponse {
  items: TicketSummary[];
  total: number;
}

export interface TicketCreatePayload {
  title: string;
  description: string;
  category: TicketCategory;
  priority: TicketPriority;
  company_id?: string | null;
  contact_id?: string | null;
  auto_assign?: boolean;
}

export interface TicketUpdatePayload {
  version: number;
  title?: string;
  description?: string;
  category?: TicketCategory;
  priority?: TicketPriority;
  status?: TicketStatus;
}

export interface TicketAssignPayload {
  version: number;
  mode: "manual" | "round_robin" | "claim";
  agent_id?: string;
}
