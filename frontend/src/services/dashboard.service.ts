import { api, unwrap } from "./api";
import type {
  AdminDashboardData,
  ApiEnvelope,
  AuthorityDashboardData,
  CitizenDashboardData,
} from "../types";

export const dashboardService = {
  citizen: () => unwrap(api.get<ApiEnvelope<CitizenDashboardData>>("/dashboard/citizen")),
  authority: () => unwrap(api.get<ApiEnvelope<AuthorityDashboardData>>("/dashboard/authority")),
  admin: () => unwrap(api.get<ApiEnvelope<AdminDashboardData>>("/dashboard/admin")),
};
