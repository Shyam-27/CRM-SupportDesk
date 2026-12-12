import { apiClient } from "./api";
import type {
  AIAnalysisItem,
  AIAnalysisListResponse,
  AIDraftPrediction,
  AnalyticsDashboardResponse,
} from "../types/ai";

export async function predictTicketDraft(payload: {
  title: string;
  description: string;
}): Promise<AIDraftPrediction> {
  const response = await apiClient.post<AIDraftPrediction>("/ai/predict", payload);
  return response.data;
}

export async function analyzeTicket(ticketId: string): Promise<AIAnalysisItem> {
  const response = await apiClient.post<AIAnalysisItem>(
    `/ai/tickets/${ticketId}/analyze`
  );
  return response.data;
}

export async function listTicketAnalyses(
  ticketId: string,
  params?: { skip?: number; limit?: number }
): Promise<AIAnalysisListResponse> {
  const response = await apiClient.get<AIAnalysisListResponse>(
    `/ai/tickets/${ticketId}/analyses`,
    { params }
  );
  return response.data;
}

export async function suggestTicketReply(
  ticketId: string,
  payload?: {
    tone?: "professional" | "empathetic" | "concise";
    instructions?: string;
  }
): Promise<AIAnalysisItem> {
  const response = await apiClient.post<AIAnalysisItem>(
    `/ai/tickets/${ticketId}/suggest-reply`,
    payload ?? { tone: "professional" }
  );
  return response.data;
}

export async function getDashboardAnalytics(params?: {
  company_id?: string;
  trend_days?: number;
}): Promise<AnalyticsDashboardResponse> {
  const response = await apiClient.get<AnalyticsDashboardResponse>(
    "/analytics/dashboard",
    { params }
  );
  return response.data;
}
