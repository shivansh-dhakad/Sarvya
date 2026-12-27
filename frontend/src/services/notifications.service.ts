import { api, unwrap, unwrapPaged } from "./api";
import type { ApiEnvelope, Notification, Paged } from "../types";
import { buildQuery } from "../utils/format";

export const notificationsService = {
  list(params: { page?: number; per_page?: number; unread_only?: boolean }): Promise<Paged<Notification>> {
    return unwrapPaged(api.get<ApiEnvelope<Notification[]>>(`/notifications${buildQuery({ ...params })}`));
  },
  async markRead(id: string): Promise<Notification> {
    return unwrap(api.patch<ApiEnvelope<Notification>>(`/notifications/${id}/read`));
  },
  async markAllRead(): Promise<number> {
    const data = await unwrap(api.post<ApiEnvelope<{ updated: number }>>("/notifications/read-all"));
    return data.updated;
  },
  async unreadCount(): Promise<number> {
    const data = await unwrap(api.get<ApiEnvelope<{ unread_count: number }>>("/notifications/unread-count"));
    return data.unread_count;
  },
};
