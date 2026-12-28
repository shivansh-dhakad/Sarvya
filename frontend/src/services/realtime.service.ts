import { API_BASE_URL, api, tokenStore, unwrap } from "./api";
import type { ApiEnvelope, AuthorityRealtimeEvent } from "../types";

export const REALTIME_EVENT_LABELS: Record<string, string> = {
  critical_ticket: "Critical ticket",
  hotspot_escalation: "Hotspot escalation",
  overdue_repair: "Overdue repair",
  ticket_reopened: "Ticket reopened",
  repair_verification_failed: "Failed verification",
  ticket_escalated: "Ticket escalated",
  inspection_requested: "Inspection requested",
  critical_ticket_created: "Critical ticket",
};

export function realtimeEventLabel(type: string): string {
  return REALTIME_EVENT_LABELS[type] ?? type.replace(/_/g, " ");
}

export async function recentAuthorityEvents(since = 0): Promise<AuthorityRealtimeEvent[]> {
  return unwrap(api.get<ApiEnvelope<AuthorityRealtimeEvent[]>>("/events/authority/recent", { params: { since } }));
}

export function streamUrl(): string {
  const token = tokenStore.access ?? "";
  return `${API_BASE_URL}/events/authority/stream?access_token=${encodeURIComponent(token)}`;
}

export function dispatchAuthorityEvent(event: AuthorityRealtimeEvent): void {
  window.dispatchEvent(new CustomEvent<AuthorityRealtimeEvent>("authority:realtime", { detail: event }));
}
