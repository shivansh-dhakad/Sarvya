import { api, unwrap } from "./api";
import type {
  AdminDashboardData,
  AdminMonitoringData,
  ApiEnvelope,
  AuthorityDashboardData,
  AuthorityMapData,
  CitizenDashboardData,
} from "../types";
import { buildQuery } from "../utils/format";

export interface AuthorityMapParams {
  priority?: string;
  damage_type?: string;
  status?: string;
  date_from?: string;
  date_to?: string;
  ward?: string;
  hotspot_status?: string;
}

export const dashboardService = {
  citizen: () => unwrap(api.get<ApiEnvelope<CitizenDashboardData>>("/dashboard/citizen")),
  authority: () => unwrap(api.get<ApiEnvelope<AuthorityDashboardData>>("/dashboard/authority")),
  authorityMap: (params: AuthorityMapParams) =>
    unwrap(api.get<ApiEnvelope<AuthorityMapData>>(`/dashboard/authority/map${buildQuery({ ...params })}`)),
  admin: () => unwrap(api.get<ApiEnvelope<AdminDashboardData>>("/dashboard/admin")),
  adminMonitoring: () => unwrap(api.get<ApiEnvelope<AdminMonitoringData>>("/dashboard/admin/monitoring")),
};
