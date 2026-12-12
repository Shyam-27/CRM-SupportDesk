import type { UserRole } from "./auth";
import type {
  TicketCategory,
  TicketPriority,
  TicketStatus,
  TicketSummary,
} from "./ticket";

export type SentimentType = "angry" | "frustrated" | "neutral" | "positive";

export interface AIDraftPrediction {
  suggested_category: TicketCategory;
  suggested_priority: TicketPriority;
  sentiment: SentimentType;
  is_urgent_flagged: boolean;
  confidence: number;
  provider_used: string;
  model_name: string | null;
  is_fallback: boolean;
  reasoning: string;
}

export interface AIAnalysisItem {
  id: string;
  ticket_id: string;
  suggested_category: string | null;
  suggested_priority: string | null;
  sentiment: SentimentType | null;
  is_urgent_flagged: boolean;
  suggested_reply: string | null;
  confidence: number | null;
  provider_used: string;
  model_name: string | null;
  is_fallback: boolean;
  reasoning: string | null;
  created_at: string;
}

export interface AIAnalysisListResponse {
  items: AIAnalysisItem[];
  total: number;
}

export interface StatusCountItem {
  status: TicketStatus;
  count: number;
}

export interface PriorityCountItem {
  priority: TicketPriority;
  count: number;
  open_count: number;
}

export interface CategoryCountItem {
  category: TicketCategory;
  count: number;
}

export interface AgentWorkloadItem {
  user_id: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  is_available: boolean;
  open_tickets: number;
  resolved_tickets: number;
  breached_tickets: number;
}

export interface TicketTrendPoint {
  date: string;
  created_count: number;
  resolved_count: number;
}

export interface AnalyticsDashboardResponse {
  scope_company_id: string | null;
  total_tickets: number;
  open_tickets: number;
  resolved_tickets: number;
  closed_tickets: number;
  avg_resolution_hours: number | null;
  sla_compliance_percentage: number;
  first_response_breaches: number;
  resolution_breaches: number;
  tickets_by_status: StatusCountItem[];
  tickets_by_priority: PriorityCountItem[];
  tickets_by_category: CategoryCountItem[];
  agent_workload: AgentWorkloadItem[];
  ticket_trends: TicketTrendPoint[];
  recent_activity: TicketSummary[];
}
