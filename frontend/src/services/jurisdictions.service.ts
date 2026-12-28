import { api, unwrap } from "./api";
import type { ApiEnvelope, Jurisdiction, JurisdictionSummary } from "../types";

export interface JurisdictionInput {
  name: string;
  code: string;
  description?: string;
  center_latitude?: number | null;
  center_longitude?: number | null;
  boundary?: unknown;
  is_active?: boolean;
}

export const jurisdictionsService = {
  async publicList(): Promise<JurisdictionSummary[]> {
    return unwrap(api.get<ApiEnvelope<JurisdictionSummary[]>>("/jurisdictions/public"));
  },
  async list(includeInactive = false): Promise<Jurisdiction[]> {
    return unwrap(
      api.get<ApiEnvelope<Jurisdiction[]>>(`/jurisdictions${includeInactive ? "?include_inactive=true" : ""}`),
    );
  },
  async create(input: JurisdictionInput): Promise<Jurisdiction> {
    return unwrap(api.post<ApiEnvelope<Jurisdiction>>("/jurisdictions", input));
  },
  async update(id: string, input: Partial<JurisdictionInput>): Promise<Jurisdiction> {
    return unwrap(api.patch<ApiEnvelope<Jurisdiction>>(`/jurisdictions/${id}`, input));
  },
  async remove(id: string): Promise<void> {
    await api.delete(`/jurisdictions/${id}`);
  },
};
