import { api, unwrap } from "./api";
import type { ApiEnvelope, AuthorityAnalytics } from "../types";

export const analyticsService = {
  authority(): Promise<AuthorityAnalytics> {
    return unwrap(api.get<ApiEnvelope<AuthorityAnalytics>>("/analytics/authority"));
  },
};
