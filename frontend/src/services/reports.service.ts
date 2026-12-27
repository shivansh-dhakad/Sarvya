import { api, unwrap, unwrapPaged } from "./api";
import type { ApiEnvelope, Paged, Report, ReportPredictions, ReportStatusResponse } from "../types";
import { buildQuery } from "../utils/format";

export interface ReportListParams {
  page?: number;
  per_page?: number;
  status?: string;
  damage_type?: string;
  jurisdiction_id?: string;
  search?: string;
}

export interface CreateReportInput {
  description?: string;
  damage_type: string;
  severity_claim?: string | null;
  latitude: number;
  longitude: number;
  jurisdiction_id: string;
  address_text?: string;
  client_uuid?: string;
  gps_accuracy_m?: number | null;
  captured_at?: string | null;
  location_source?: "gps" | "manual";
  image_roles?: ("context" | "detail")[];
}

export const reportsService = {
  list(params: ReportListParams): Promise<Paged<Report>> {
    return unwrapPaged(api.get<ApiEnvelope<Report[]>>(`/reports${buildQuery({ ...params })}`));
  },
  async get(id: string): Promise<Report> {
    return unwrap(api.get<ApiEnvelope<Report>>(`/reports/${id}`));
  },
  async create(input: CreateReportInput): Promise<Report> {
    return unwrap(api.post<ApiEnvelope<Report>>("/reports", input));
  },
  /**
   * Submit the report and its photos in ONE multipart request.
   * The API stores the images, queues inference and returns immediately with
   * `processing_status: "queued"`. `Idempotency-Key` prevents duplicate reports on retry.
   */
  async createWithImages(input: CreateReportInput, files: File[]): Promise<Report> {
    const form = new FormData();
    if (input.description) form.append("description", input.description);
    form.append("damage_type", input.damage_type);
    if (input.severity_claim) form.append("severity_claim", input.severity_claim);
    form.append("latitude", String(input.latitude));
    form.append("longitude", String(input.longitude));
    form.append("jurisdiction_id", input.jurisdiction_id);
    if (input.address_text) form.append("address_text", input.address_text);
    if (input.client_uuid) form.append("client_uuid", input.client_uuid);
    if (input.gps_accuracy_m !== undefined && input.gps_accuracy_m !== null) {
      form.append("gps_accuracy_m", String(input.gps_accuracy_m));
    }
    if (input.captured_at) form.append("captured_at", input.captured_at);
    if (input.location_source) form.append("location_source", input.location_source);
    if (input.image_roles && input.image_roles.length > 0) {
      form.append("image_roles", JSON.stringify(input.image_roles));
    }
    for (const file of files) form.append("images", file, file.name);
    const headers: Record<string, string> = {};
    if (input.client_uuid) headers["Idempotency-Key"] = input.client_uuid;
    // Uploads can be larger than normal JSON calls; give the server more time.
    return unwrap(api.post<ApiEnvelope<Report>>("/reports", form, { headers, timeout: 60000 }));
  },
  async addImage(reportId: string, file: File, imageRole?: "context" | "detail", capturedAt?: string): Promise<Report> {
    const form = new FormData();
    form.append("file", file);
    if (imageRole) form.append("image_role", imageRole);
    if (capturedAt) form.append("captured_at", capturedAt);
    return unwrap(api.post<ApiEnvelope<Report>>(`/reports/${reportId}/images`, form, { timeout: 60000 }));
  },
  async getStatus(reportId: string): Promise<ReportStatusResponse> {
    return unwrap(api.get<ApiEnvelope<ReportStatusResponse>>(`/reports/${reportId}/status`));
  },
  async getPredictions(reportId: string): Promise<ReportPredictions> {
    return unwrap(api.get<ApiEnvelope<ReportPredictions>>(`/reports/${reportId}/predictions`));
  },
  async requestManualReview(reportId: string, reason?: string): Promise<{ report_id: string; already_requested: boolean; requires_manual_review: boolean }> {
    return unwrap(api.post<ApiEnvelope<{ report_id: string; already_requested: boolean; requires_manual_review: boolean }>>(
      `/reports/${reportId}/manual-review`,
      reason ? { reason } : {},
    ));
  },
  async review(reportId: string, status: string, reason?: string): Promise<Report> {
    return unwrap(api.patch<ApiEnvelope<Report>>(`/reports/${reportId}/status`, { status, reason }));
  },
  async withdraw(reportId: string): Promise<Report> {
    return unwrap(api.post<ApiEnvelope<Report>>(`/reports/${reportId}/withdraw`));
  },
  async remove(reportId: string): Promise<void> {
    await api.delete(`/reports/${reportId}`);
  },
};
