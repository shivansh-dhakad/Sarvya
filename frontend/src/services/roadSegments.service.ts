import { api, unwrap } from "./api";
import type { ApiEnvelope, RoadSegment, RoadSegmentHistory } from "../types";
import { buildQuery } from "../utils/format";

export const roadSegmentsService = {
  list(params: { jurisdiction_id?: string; include_inactive?: boolean } = {}): Promise<RoadSegment[]> {
    return unwrap(api.get<ApiEnvelope<RoadSegment[]>>(`/road-segments${buildQuery({ ...params })}`));
  },
  get(id: string): Promise<RoadSegment> {
    return unwrap(api.get<ApiEnvelope<RoadSegment>>(`/road-segments/${id}`));
  },
  history(id: string): Promise<RoadSegmentHistory> {
    return unwrap(api.get<ApiEnvelope<RoadSegmentHistory>>(`/road-segments/${id}/history`));
  },
  recalculateHealth(id: string): Promise<RoadSegment> {
    return unwrap(api.post<ApiEnvelope<RoadSegment>>(`/road-segments/${id}/recalculate-health`, {}));
  },
};
