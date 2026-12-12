import { apiClient } from "./api";
import type {
  TicketAssignPayload,
  TicketAttachment,
  TicketCategory,
  TicketComment,
  TicketCreatePayload,
  TicketDetail,
  TicketListResponse,
  TicketPriority,
  TicketStatus,
  TicketUpdatePayload,
} from "../types/ticket";

export interface TicketListParams {
  company_id?: string;
  status?: TicketStatus;
  priority?: TicketPriority;
  category?: TicketCategory;
  assigned_to_id?: string;
  unassigned?: boolean;
  sla_breached?: boolean;
  q?: string;
  skip?: number;
  limit?: number;
}

export async function listTickets(
  params: TicketListParams = {}
): Promise<TicketListResponse> {
  const response = await apiClient.get<TicketListResponse>("/tickets", {
    params,
  });
  return response.data;
}

export async function getTicket(ticketId: string): Promise<TicketDetail> {
  const response = await apiClient.get<TicketDetail>(`/tickets/${ticketId}`);
  return response.data;
}

export async function createTicket(
  payload: TicketCreatePayload
): Promise<TicketDetail> {
  const response = await apiClient.post<TicketDetail>("/tickets", payload);
  return response.data;
}

export async function updateTicket(
  ticketId: string,
  payload: TicketUpdatePayload
): Promise<TicketDetail> {
  const response = await apiClient.patch<TicketDetail>(
    `/tickets/${ticketId}`,
    payload
  );
  return response.data;
}

export async function assignTicket(
  ticketId: string,
  payload: TicketAssignPayload
): Promise<TicketDetail> {
  const response = await apiClient.post<TicketDetail>(
    `/tickets/${ticketId}/assign`,
    payload
  );
  return response.data;
}

export async function reopenTicket(
  ticketId: string,
  version: number,
  reason?: string
): Promise<TicketDetail> {
  const response = await apiClient.post<TicketDetail>(
    `/tickets/${ticketId}/reopen`,
    { version, reason: reason || undefined }
  );
  return response.data;
}

export async function closeTicket(
  ticketId: string,
  version: number
): Promise<TicketDetail> {
  const response = await apiClient.post<TicketDetail>(
    `/tickets/${ticketId}/close`,
    { version }
  );
  return response.data;
}

export async function addComment(
  ticketId: string,
  body: string,
  isInternal = false
): Promise<TicketComment> {
  const response = await apiClient.post<TicketComment>(
    `/tickets/${ticketId}/comments`,
    { body, is_internal: isInternal }
  );
  return response.data;
}

export async function uploadAttachment(
  ticketId: string,
  file: File
): Promise<TicketAttachment> {
  const formData = new FormData();
  formData.append("file", file);
  const response = await apiClient.post<TicketAttachment>(
    `/tickets/${ticketId}/attachments`,
    formData,
    {
      headers: {
        "Content-Type": "multipart/form-data",
      },
    }
  );
  return response.data;
}

export async function downloadAttachment(
  ticketId: string,
  attachmentId: string,
  originalFilename: string
): Promise<void> {
  const response = await apiClient.get<Blob>(
    `/tickets/${ticketId}/attachments/${attachmentId}/download`,
    { responseType: "blob" }
  );
  const blobUrl = window.URL.createObjectURL(response.data);
  const link = document.createElement("a");
  link.href = blobUrl;
  link.download = originalFilename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.URL.revokeObjectURL(blobUrl);
}
