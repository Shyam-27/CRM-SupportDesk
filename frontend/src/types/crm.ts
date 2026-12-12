import type { UserProfile, UserRole } from "./auth";
import type { TicketCategory, TicketPriority, TicketStatus } from "./ticket";

export type PlanTier = "standard" | "growth" | "enterprise";

export interface Company {
  id: string;
  name: string;
  domain: string | null;
  industry: string | null;
  plan_tier: PlanTier;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface CompanyListResponse {
  items: Company[];
  total: number;
}

export interface Contact {
  id: string;
  company_id: string;
  full_name: string;
  email: string;
  phone: string | null;
  job_title: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface ContactListResponse {
  items: Contact[];
  total: number;
}

export interface ContactTicketSummary {
  id: string;
  ticket_number: string;
  company_id: string;
  title: string;
  category: TicketCategory;
  priority: TicketPriority;
  status: TicketStatus;
  created_at: string;
  resolved_at: string | null;
}

export interface ContactTicketHistoryResponse {
  contact: Contact;
  tickets: ContactTicketSummary[];
}

export interface UserListResponse {
  items: UserProfile[];
  total: number;
}

export interface UserCreatePayload {
  email: string;
  full_name: string;
  password: string;
  role: UserRole;
  company_id?: string | null;
  contact_id?: string | null;
  is_active?: boolean;
  is_available?: boolean;
}

export interface UserUpdatePayload {
  full_name?: string;
  role?: UserRole;
  company_id?: string | null;
  contact_id?: string | null;
  is_active?: boolean;
  is_available?: boolean;
  password?: string;
}

export interface SLAPolicy {
  id: string;
  priority: TicketPriority;
  name: string;
  first_response_minutes: number;
  resolution_minutes: number;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface TicketSLAStatus {
  ticket_id: string;
  ticket_number: string;
  company_id: string;
  priority: TicketPriority;
  status: TicketStatus;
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

export interface SLABreachListResponse {
  items: TicketSLAStatus[];
  total: number;
}

export type NotificationType =
  | "new_ticket"
  | "ticket_assigned"
  | "customer_reply"
  | "agent_reply"
  | "sla_breach";

export interface NotificationItem {
  id: string;
  user_id: string;
  ticket_id: string | null;
  notification_type: NotificationType;
  title: string;
  message: string;
  is_read: boolean;
  created_at: string;
}

export interface NotificationListResponse {
  items: NotificationItem[];
  total: number;
  unread_count: number;
}
