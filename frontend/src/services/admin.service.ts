import { api, unwrap, unwrapPaged } from "./api";
import type {
  ApiEnvelope,
  AuditLogEntry,
  Hotspot,
  HotspotDetectionResult,
  Paged,
  RoadSegment,
  ScoringConfiguration,
  ScoringFactor,
  ScoringMeta,
  User,
  UserSummary,
} from "../types";
import { buildQuery } from "../utils/format";

export interface UserListParams {
  page?: number;
  per_page?: number;
  role?: string;
  search?: string;
  is_active?: boolean | null;
  jurisdiction_id?: string;
}

export interface CreateStaffInput {
  email: string;
  password: string;
  full_name: string;
  role: "authority" | "admin";
  phone?: string;
  jurisdiction_id?: string | null;
  permissions?: string[] | null;
}

export const usersService = {
  list(params: UserListParams): Promise<Paged<User>> {
    return unwrapPaged(
      api.get<ApiEnvelope<User[]>>(
        `/users${buildQuery({
          page: params.page,
          per_page: params.per_page,
          role: params.role,
          search: params.search,
          jurisdiction_id: params.jurisdiction_id,
          is_active: params.is_active === null || params.is_active === undefined ? undefined : params.is_active,
        })}`,
      ),
    );
  },
  async create(input: CreateStaffInput): Promise<User> {
    return unwrap(api.post<ApiEnvelope<User>>("/users", input));
  },
  async update(id: string, payload: Record<string, unknown>): Promise<User> {
    return unwrap(api.patch<ApiEnvelope<User>>(`/users/${id}`, payload));
  },
  async deactivate(id: string): Promise<void> {
    await api.delete(`/users/${id}`);
  },
  async assignable(jurisdictionId?: string): Promise<UserSummary[]> {
    const query = jurisdictionId ? `?jurisdiction_id=${jurisdictionId}` : "";
    return unwrap(api.get<ApiEnvelope<UserSummary[]>>(`/users/assignable${query}`));
  },
};

export const scoringService = {
  async meta(): Promise<ScoringMeta> {
    return unwrap(api.get<ApiEnvelope<ScoringMeta>>("/scoring/meta"));
  },
  async list(): Promise<ScoringConfiguration[]> {
    return unwrap(api.get<ApiEnvelope<ScoringConfiguration[]>>("/scoring/configurations"));
  },
  async active(): Promise<ScoringConfiguration> {
    return unwrap(api.get<ApiEnvelope<ScoringConfiguration>>("/scoring/configurations/active"));
  },
  async create(input: { name: string; description?: string; activate?: boolean }): Promise<ScoringConfiguration> {
    return unwrap(api.post<ApiEnvelope<ScoringConfiguration>>("/scoring/configurations", input));
  },
  async activate(id: string): Promise<ScoringConfiguration> {
    return unwrap(api.post<ApiEnvelope<ScoringConfiguration>>(`/scoring/configurations/${id}/activate`));
  },
  async updateFactor(id: string, payload: { weight?: number; parameters?: Record<string, unknown> }): Promise<ScoringFactor> {
    return unwrap(api.patch<ApiEnvelope<ScoringFactor>>(`/scoring/factors/${id}`, payload));
  },
};

export interface AuditLogParams {
  page?: number;
  per_page?: number;
  action?: string;
  entity_type?: string;
  actor_id?: string;
}

export const auditService = {
  list(params: AuditLogParams): Promise<Paged<AuditLogEntry>> {
    return unwrapPaged(api.get<ApiEnvelope<AuditLogEntry[]>>(`/audit-logs${buildQuery({ ...params })}`));
  },
};

export interface HotspotParams {
  page?: number;
  per_page?: number;
  status?: string;
  jurisdiction_id?: string;
}

export const hotspotsService = {
  list(params: HotspotParams): Promise<Paged<Hotspot>> {
    return unwrapPaged(api.get<ApiEnvelope<Hotspot[]>>(`/hotspots${buildQuery({ ...params })}`));
  },
  async get(id: string): Promise<Hotspot> {
    return unwrap(api.get<ApiEnvelope<Hotspot>>(`/hotspots/${id}`));
  },
  async create(input: Record<string, unknown>): Promise<Hotspot> {
    return unwrap(api.post<ApiEnvelope<Hotspot>>("/hotspots", input));
  },
  async detect(jurisdictionId?: string): Promise<HotspotDetectionResult> {
    return unwrap(api.post<ApiEnvelope<HotspotDetectionResult>>("/hotspots/detect", jurisdictionId ? { jurisdiction_id: jurisdictionId } : {}));
  },
};

export const roadSegmentsService = {
  async list(jurisdictionId?: string): Promise<RoadSegment[]> {
    const query = jurisdictionId ? `?jurisdiction_id=${jurisdictionId}` : "";
    return unwrap(api.get<ApiEnvelope<RoadSegment[]>>(`/road-segments${query}`));
  },
};
