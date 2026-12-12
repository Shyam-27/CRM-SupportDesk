import { apiClient } from "./api";
import type {
  NotificationItem,
  NotificationListResponse,
} from "../types/crm";

export async function listNotifications(params?: {
  unread_only?: boolean;
  skip?: number;
  limit?: number;
}): Promise<NotificationListResponse> {
  const response = await apiClient.get<NotificationListResponse>(
    "/notifications",
    { params }
  );
  return response.data;
}

export async function markNotificationRead(
  notificationId: string
): Promise<NotificationItem> {
  const response = await apiClient.patch<NotificationItem>(
    `/notifications/${notificationId}/read`
  );
  return response.data;
}

export async function markAllNotificationsRead(): Promise<{
  updated_count: number;
}> {
  const response = await apiClient.post<{ updated_count: number }>(
    "/notifications/read-all"
  );
  return response.data;
}
