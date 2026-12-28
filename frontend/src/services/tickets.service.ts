import { api, unwrap, unwrapPaged } from "./api";
import type { ApiEnvelope, Paged, PriorityExplanation, Ticket, TicketSummary, TicketTrackingData } from "../types";
import { buildQuery } from "../utils/format";

export interface TicketListParams {
  page?: number;
  per_page?: number;
  status?: string;
  priority?: string;
  jurisdiction_id?: string;
  search?: string;
}

export interface CreateTicketInput {
  title: string;
  description?: string;
  damage_type?: string;
  priority?: string;
  verified_severity?: string | null;
  jurisdiction_id?: string;
  road_segment_id?: string | null;
  latitude?: number | null;
  longitude?: number | null;
  report_ids?: string[];
}

export const ticketsService = {
  list(params: TicketListParams): Promise<Paged<TicketSummary>> {
    return unwrapPaged(api.get<ApiEnvelope<TicketSummary[]>>(`/tickets${buildQuery({ ...params })}`));
  },
  async get(id: string): Promise<Ticket> {
    return unwrap(api.get<ApiEnvelope<Ticket>>(`/tickets/${id}`));
  },
  async create(input: CreateTicketInput): Promise<Ticket> {
    return unwrap(api.post<ApiEnvelope<Ticket>>("/tickets", input));
  },
  async update(id: string, payload: Record<string, unknown>): Promise<Ticket> {
    return unwrap(api.patch<ApiEnvelope<Ticket>>(`/tickets/${id}`, payload));
  },
  async explanation(id: string): Promise<PriorityExplanation> {
    return unwrap(api.get<ApiEnvelope<PriorityExplanation>>(`/tickets/${id}/explanation`));
  },
  async changeStatus(id: string, status: string, reason?: string): Promise<Ticket> {
    return unwrap(api.post<ApiEnvelope<Ticket>>(`/tickets/${id}/status`, { status, reason }));
  },
  async assign(id: string, assigneeId: string, notes?: string): Promise<Ticket> {
    return unwrap(api.post<ApiEnvelope<Ticket>>(`/tickets/${id}/assignments`, { assignee_id: assigneeId, notes }));
  },
  async updateAssignment(ticketId: string, assignmentId: string, status: string): Promise<Ticket> {
    return unwrap(api.patch<ApiEnvelope<Ticket>>(`/tickets/${ticketId}/assignments/${assignmentId}`, { status }));
  },
  async addEvidence(ticketId: string, file: File, evidenceType: string, note?: string): Promise<void> {
    const form = new FormData();
    form.append("file", file);
    form.append("evidence_type", evidenceType);
    if (note) form.append("note", note);
    await api.post(`/tickets/${ticketId}/evidence`, form);
  },
  async track(ticketId: string): Promise<TicketTrackingData> {
    return unwrap(api.get<ApiEnvelope<TicketTrackingData>>(`/tickets/${ticketId}/track`));
  },
  async submitFeedback(
    ticketId: string,
    payload: { feedback_type: "confirm_repair" | "dispute_repair"; comment?: string },
  ): Promise<{ ticket_status: string; closed: boolean; message: string }> {
    return unwrap(
      api.post<ApiEnvelope<{ ticket_status: string; closed: boolean; message: string }>>(
        `/tickets/${ticketId}/feedback`,
        payload,
      ),
    );
  },
  async linkReports(ticketId: string, reportIds: string[], note?: string): Promise<Ticket> {
    return unwrap(api.post<ApiEnvelope<Ticket>>(`/tickets/${ticketId}/reports`, { report_ids: reportIds, note }));
  },
};
