// Shared API types. These mirror the JSON returned by the Flask backend.

export type UserRole = "citizen" | "authority" | "admin";
export type DamageType = "D00" | "D10" | "D20" | "D40" | "unknown";
export type SeverityLevel = "low" | "medium" | "high" | "critical";
export type ReportStatus =
  | "submitted"
  | "under_review"
  | "linked_to_ticket"
  | "resolved"
  | "rejected"
  | "withdrawn";
export type TicketStatus =
  | "open"
  | "triaged"
  | "assigned"
  | "in_progress"
  | "repair_submitted"
  | "under_verification"
  | "approved"
  | "reopened"
  | "resolved"
  | "closed"
  | "rejected";
export type HealthGrade = "healthy" | "good" | "needs_attention" | "poor" | "critical" | "not_assessed";
export type VerificationStatus = "pending" | "passed" | "failed" | "needs_review";
export type TicketPriority = "low" | "medium" | "high" | "critical";
export type AssignmentStatus = "assigned" | "accepted" | "completed" | "cancelled";
export type EvidenceType = "completion" | "verification" | "inspection";
export type NotificationType = "report_update" | "ticket_update" | "assignment" | "system";
export type Tone = "neutral" | "info" | "success" | "warning" | "danger" | "brand";
export type ReportProcessingStatus = "no_images" | "queued" | "processing" | "completed" | "failed";
export type PredictionDecision = "damage_detected" | "no_damage_detected" | "manual_review" | "failed";
export type InferenceDecision = PredictionDecision | null;

export interface GeoPoint {
  latitude: number;
  longitude: number;
}

export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
}

export interface UserProfile {
  user_id: string;
  avatar_url: string | null;
  preferred_language: string;
  notification_preferences: Record<string, unknown>;
}

export interface JurisdictionSummary {
  id: string;
  name: string;
  code: string;
}

export interface Jurisdiction extends JurisdictionSummary {
  description: string | null;
  center: GeoPoint | null;
  boundary: unknown;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface User {
  id: string;
  email: string;
  full_name: string;
  phone: string | null;
  role: UserRole;
  jurisdiction_id: string | null;
  jurisdiction: JurisdictionSummary | null;
  permissions: string[];
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
  updated_at: string;
  profile?: UserProfile | null;
}

export interface UserSummary {
  id: string;
  full_name: string;
  email: string;
  role: UserRole;
}

export interface RoadSegmentSummary {
  id: string;
  name: string;
  road_code: string | null;
  jurisdiction_id: string;
}

export interface RoadSegmentHealthFactorBreakdown {
  ticket_id: string;
  priority: TicketPriority;
  penalty: number;
}

export interface RoadSegmentHealth {
  road_segment_id: string;
  condition_score: number | null;
  health_grade: HealthGrade;
  grade_boundaries?: Record<string, number>;
  active_ticket_count: number;
  repaired_ticket_count: number;
  recent_verified_repairs: number;
  formula?: string;
  factors: {
    base_health: number;
    active_damage_penalty: number;
    active_ticket_breakdown: RoadSegmentHealthFactorBreakdown[];
    verified_repair_bonus: number;
    inspection_status: "recent" | "aging" | "stale" | "unavailable" | string;
    inspection_age_days: number | null;
    inspection_adjustment: number;
    reopened_penalty?: number;
    evidence_penalty?: number;
    evidence_coverage?: number;
    uninspected_cap_applied?: boolean;
    raw_score?: number;
  };
  notes: string[];
  calculated_at: string;
}

export interface RoadSegment extends RoadSegmentSummary {
  road_class: string | null;
  geometry: unknown;
  length_m: number | null;
  condition_score: number | null;
  health_grade?: HealthGrade;
  active_ticket_count: number;
  last_inspection_at: string | null;
  last_condition_calculated_at: string | null;
  traffic_exposure: number | null;
  near_school_hospital: boolean | null;
  health?: RoadSegmentHealth;
  repair_history?: {
    ticket_id: string;
    ticket_number: string;
    title: string;
    damage_type: DamageType | null;
    status: TicketStatus;
    priority: TicketPriority | null;
    resolved_at: string | null;
    approved_at?: string | null;
    closed_at?: string | null;
    repaired_at?: string | null;
    reopen_count?: number;
    after_evidence?: { id: string; url: string | null; captured_at: string | null; verification_status: string }[];
  }[];
  is_active: boolean;
  jurisdiction: JurisdictionSummary | null;
  created_at: string;
  updated_at: string;
}

export interface ReportImage {
  id: string;
  report_id: string;
  storage_provider: string;
  storage_path?: string;
  original_filename: string | null;
  mime_type: string | null;
  size_bytes: number | null;
  width?: number | null;
  height?: number | null;
  checksum_sha256: string | null;
  is_primary: boolean;
  image_role?: "context" | "detail" | string;
  captured_at?: string | null;
  redaction_status?: "pending" | "redacted" | "clean" | "skipped" | "failed" | string;
  redaction_summary?: {
    status?: string;
    faces_blurred?: number;
    plates_blurred?: number;
    exif_stripped?: boolean;
    method?: string;
  } | null;
  created_at: string;
  url: string | null;
  redacted_url?: string | null;
  thumbnail_url?: string | null;
}

export interface TicketRef {
  id: string;
  ticket_number: string;
  status: TicketStatus;
  priority: TicketPriority;
  is_merged?: boolean;
  report_count?: number;
}

export interface BoundingBox {
  class_id: number;
  class_code: string;
  class_label: string;
  confidence: number;
  x_min: number;
  y_min: number;
  x_max: number;
  y_max: number;
  width: number;
  height: number;
}

export interface ImageQualityWarning {
  code: string;
  severity: "severe" | "warning" | string;
  message: string;
  metric?: number;
  image_id?: string;
}

export interface ManualReviewState {
  requested: boolean;
  requested_at: string | null;
  reason: string | null;
  requested_by: string | null;
}

export interface PredictionSummary {
  status: string | null;
  decision: InferenceDecision;
  decision_message: string | null;
  detected_damage: boolean | null;
  detected_damage_type: string | null;
  damage_categories: string[];
  requires_manual_review: boolean;
  annotated_preview_url: string | null;
  inference_duration_ms: number | null;
}

export interface InferenceJobInfo {
  id: string;
  job_key: string;
  report_id: string;
  report_image_id: string;
  status: string;
  attempts: number;
  max_attempts: number;
  worker_id: string | null;
  last_error: string | null;
  next_attempt_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ReportStatusResponse {
  report_id: string;
  reference_code: string;
  processing_status: ReportProcessingStatus;
  requires_manual_review: boolean;
  manual_review: ManualReviewState;
  images_total: number;
  images_processed: number;
  jobs: InferenceJobInfo[];
  predictions_count: number;
  updated_at: string | null;
}

export interface PredictionImageEntry {
  image_id: string;
  url: string | null;
  is_primary: boolean;
  job_status: string | null;
  job_attempts: number;
  prediction: {
    status: string;
    decision: PredictionDecision;
    decision_message: string | null;
    detected_damage: boolean | null;
    detected_damage_type: string | null;
    damage_categories: string[];
    decision_reasons: { code: string; message: string }[];
    requires_manual_review: boolean;
    error_message: string | null;
    annotated_preview_url: string | null;
  } | null;
}

export interface ReportPredictions {
  report_id: string;
  reference_code: string;
  processing_status: ReportProcessingStatus;
  decision: InferenceDecision;
  decision_message: string | null;
  detected_damage: boolean | null;
  detected_damage_type: string | null;
  damage_categories: string[];
  bounding_boxes: BoundingBox[];
  class_labels: string[];
  confidence_scores: number[];
  ensemble_metadata: Record<string, unknown>;
  model_versions: Record<string, unknown>;
  inference_duration: { milliseconds: number; seconds: number; per_image: { image_id: string; milliseconds: number }[] } | null;
  image_quality_warnings: ImageQualityWarning[];
  requires_manual_review: boolean;
  manual_review: ManualReviewState;
  annotated_preview_url: string | null;
  annotated_previews: { image_id: string; url: string }[];
  images: PredictionImageEntry[];
  jobs: InferenceJobInfo[];
  updated_at: string | null;
}

export interface Report {
  id: string;
  reference_code: string;
  reporter_id: string;
  reporter: UserSummary | null;
  jurisdiction_id: string | null;
  jurisdiction: JurisdictionSummary | null;
  road_segment_id: string | null;
  road_segment: RoadSegmentSummary | null;
  description: string | null;
  damage_type: DamageType;
  severity_claim: SeverityLevel | null;
  location: GeoPoint | null;
  address_text: string | null;
  gps_accuracy_m?: number | null;
  captured_at?: string | null;
  location_source?: "gps" | "manual" | string;
  location_verified?: boolean;
  status: ReportStatus;
  processing_status: ReportProcessingStatus;
  requires_manual_review: boolean;
  manual_review: ManualReviewState;
  submitted_at: string;
  created_at: string;
  updated_at: string;
  images: ReportImage[];
  thumbnail_url?: string | null;
  ticket: TicketRef | null;
  prediction: PredictionSummary | null;
}

export interface ScoreFactorExplanation {
  factor_key: string;
  label: string;
  weight: number;
  raw_value: number | string | null;
  normalized: number | null;
  available: boolean;
  detail: string;
  effective_weight: number | null;
}

export interface PriorityExplanation {
  score: number;
  priority: TicketPriority;
  damage_severity: {
    score: number;
    normalized?: number;
    level: string;
    category_base?: number;
    extent?: string;
    extent_multiplier?: number;
  };
  factors: ScoreFactorExplanation[];
  weights: Record<string, number>;
  effective_weights: Record<string, number | null>;
  thresholds?: Record<string, number>;
  escalated: boolean;
  escalation_reason: string | null;
  unavailable_factors: string[];
  configuration_id?: string;
  configuration_version: number;
  calculated_at: string;
  method?: string;
  // Snapshot view keys (from /tickets/<id>/explanation)
  trigger?: string;
  explanation?: PriorityExplanation;
}

export interface TicketSummary {
  id: string;
  ticket_number: string;
  title: string;
  status: TicketStatus;
  priority: TicketPriority;
  priority_score: number | null;
  unique_reporter_count?: number;
  scoring_config_version?: number | null;
  scored_at?: string | null;
  priority_explanation?: PriorityExplanation | null;
  verified_severity: SeverityLevel | null;
  damage_type: DamageType;
  jurisdiction_id: string;
  jurisdiction: JurisdictionSummary | null;
  road_segment: RoadSegmentSummary | null;
  report_count: number;
  location: GeoPoint | null;
  sla_due_at: string | null;
  resolved_at: string | null;
  repair_submitted_at?: string | null;
  verification_started_at?: string | null;
  approved_at?: string | null;
  closed_at?: string | null;
  reopened_at?: string | null;
  reopen_count?: number;
  reporter_notified_at?: string | null;
  created_at: string;
  updated_at: string;
  assignee: UserSummary | null;
  team?: RepairTeamSummary | null;
  expected_completion_at?: string | null;
  pending_duration_hours?: number | null;
  pending_duration_days?: number | null;
  is_overdue?: boolean;
  severity_score?: number | null;
}

export interface RepairTeamSummary {
  id: string;
  name: string;
  jurisdiction_id: string;
  lead_user_id: string | null;
}

export interface RepairTeam extends RepairTeamSummary {
  jurisdiction: JurisdictionSummary | null;
  contact_name: string | null;
  contact_phone: string | null;
  contact_email: string | null;
  specializations: string[];
  lead_user: UserSummary | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface TicketAssignment {
  id: string;
  ticket_id: string;
  assignee_id: string;
  assignee: UserSummary | null;
  assigned_by: string | null;
  assigner: UserSummary | null;
  team_id?: string | null;
  team?: RepairTeam | null;
  expected_completion_at?: string | null;
  reason?: string | null;
  status: AssignmentStatus;
  notes: string | null;
  assigned_at: string;
  accepted_at: string | null;
  completed_at: string | null;
}

export interface StatusHistoryEntry {
  id: string;
  ticket_id: string;
  from_status: TicketStatus | null;
  to_status: TicketStatus;
  changed_by: string | null;
  changed_by_user: UserSummary | null;
  reason: string | null;
  details: Record<string, unknown> | null;
  changed_at: string;
}

export interface RepairEvidence {
  id: string;
  ticket_id: string;
  assignment_id: string | null;
  uploaded_by: string | null;
  evidence_type: EvidenceType;
  storage_provider: string;
  storage_path: string;
  original_filename: string | null;
  mime_type: string | null;
  note: string | null;
  location: GeoPoint | null;
  gps_accuracy_m?: number | null;
  captured_at: string | null;
  created_at: string;
  url: string | null;
  verification_status?: VerificationStatus | null;
  verification_checks?: {
    checked_at?: string;
    checks?: { code: string; label?: string; passed: boolean; message?: string; [key: string]: unknown }[];
    failures?: string[];
    warnings?: string[];
    requires_manual_review?: boolean;
  } | null;
  yolo_result?: Record<string, unknown> | null;
  quality_result?: Record<string, unknown> | null;
  location_verified?: boolean;
  location_distance_m?: number | null;
  similarity_score?: number | null;
  duplicate_detected?: boolean;
  review_reason?: string | null;
  reviewed_by?: string | null;
  reviewed_at?: string | null;
  uploader?: UserSummary | null;
}

export interface TicketReportEntry {
  id: string;
  reference_code: string;
  status: ReportStatus;
  damage_type: DamageType;
  severity_claim: SeverityLevel | null;
  description: string | null;
  address_text?: string | null;
  gps_accuracy_m?: number | null;
  captured_at?: string | null;
  location_source?: string;
  location_verified?: boolean;
  processing_status?: ReportProcessingStatus;
  requires_manual_review?: boolean;
  location: GeoPoint | null;
  submitted_at: string;
  reporter: UserSummary | null;
  images: ReportImage[];
  is_primary: boolean;
  linked_at: string;
  prediction?: {
    id?: string;
    status: string | null;
    decision: PredictionDecision | null;
    decision_message: string | null;
    detected_damage: boolean | null;
    detected_damage_type: string | null;
    damage_categories: string[];
    class_labels: string[];
    confidence_scores: number[];
    bounding_boxes: BoundingBox[];
    model_versions: Record<string, unknown>;
    ensemble_metadata: Record<string, unknown>;
    requires_manual_review: boolean;
    annotated_preview_url: string | null;
    inference_duration_ms: number | null;
    decision_reasons?: { code: string; message: string }[];
    image_quality_warnings?: ImageQualityWarning[];
    image_width?: number | null;
    image_height?: number | null;
  } | null;
  distance_from_ticket_m?: number | null;
}

export interface TicketHotspotLink {
  id: string;
  name: string;
  status: string | null;
  risk_score: number | null;
  jurisdiction_id: string | null;
  severity?: string;
  distance_m?: number | null;
  radius_m?: number | null;
}

export interface TicketInvestigationNote {
  id: string;
  ticket_id: string;
  report_id: string | null;
  author_id: string | null;
  author: UserSummary | null;
  note_type: "finding" | "note" | "inspection_request" | string;
  body: string;
  created_at: string;
}

export interface Ticket extends TicketSummary {
  description: string | null;
  severity_score: number | null;
  first_reported_at: string | null;
  last_reported_at: string | null;
  creator: UserSummary | null;
  reports: TicketReportEntry[];
  assignments: TicketAssignment[];
  status_history: StatusHistoryEntry[];
  evidence: RepairEvidence[];
  feedback?: CitizenFeedbackItem[];
  hotspots?: TicketHotspotLink[];
  investigation_notes?: TicketInvestigationNote[];
  audit_history?: AuditLogEntry[];
}

export interface Notification {
  id: string;
  user_id: string;
  type: NotificationType;
  event_type?: string | null;
  channels?: string[];
  metadata?: Record<string, unknown>;
  title: string;
  body: string | null;
  entity_type: string | null;
  entity_id: string | null;
  is_read: boolean;
  read_at: string | null;
  created_at: string;
}

export interface CitizenFeedbackItem {
  id: string;
  ticket_id: string;
  report_id: string | null;
  user_id: string;
  user_name: string | null;
  feedback_type: "confirm_repair" | "dispute_repair" | "comment";
  comment: string | null;
  created_at: string;
}

export interface TicketTimelineStep {
  key:
    | "submitted"
    | "ai_processing"
    | "verified"
    | "assigned"
    | "repair_in_progress"
    | "repair_submitted"
    | "closed";
  state: "completed" | "current" | "pending";
  timestamp: string | null;
}

export interface TicketTrackingData {
  id: string;
  ticket_number: string;
  title: string;
  description: string | null;
  status: TicketStatus;
  priority: TicketPriority;
  damage_type: DamageType;
  jurisdiction: JurisdictionSummary | null;
  location: GeoPoint | null;
  report_count: number;
  is_merged_ticket: boolean;
  assigned_team: string | null;
  sla_due_at: string | null;
  resolved_at: string | null;
  created_at: string;
  updated_at: string;
  timeline: TicketTimelineStep[];
  authority_updates: {
    id: string;
    from_status: TicketStatus | null;
    to_status: TicketStatus;
    reason: string | null;
    changed_at: string | null;
    actor_role: string;
  }[];
  repair_evidence: {
    id: string;
    evidence_type: EvidenceType;
    note: string | null;
    verification_status?: VerificationStatus | null;
    location_verified?: boolean;
    location_distance_m?: number | null;
    gps_accuracy_m?: number | null;
    duplicate_detected?: boolean;
    captured_at: string | null;
    created_at: string;
    url: string | null;
  }[];
  my_reports: {
    id: string;
    reference_code: string;
    status: ReportStatus;
    processing_status: ReportProcessingStatus;
    is_primary: boolean;
    is_merged: boolean;
    submitted_at: string | null;
  }[];
  feedback: CitizenFeedbackItem[];
  can_submit_feedback: boolean;
}

export interface ScoringFactor {
  id: string;
  configuration_id: string;
  factor_key: string;
  label: string | null;
  weight: number;
  parameters: Record<string, unknown>;
  description: string | null;
}

export interface ScoringConfiguration {
  id: string;
  name: string;
  version: number;
  description: string | null;
  is_active: boolean;
  settings?: Record<string, number | string>;
  effective_from: string | null;
  effective_to: string | null;
  factors: ScoringFactor[];
  created_at: string;
  updated_at: string;
}

export interface ScoringMeta {
  factor_keys: string[];
  weighted_factor_keys?: string[];
  default_factors: {
    factor_key: string;
    label: string;
    weight: number;
    description: string;
    parameters: Record<string, unknown>;
  }[];
  default_settings?: Record<string, number>;
  setting_limits?: Record<string, { min: number; max: number }>;
  sample_tickets?: ScoringSampleInput[];
  priority_thresholds: Record<string, number>;
  permissions: { key: string; description: string }[];
}

export interface ScoringSampleInput {
  label: string;
  damage_type: DamageType;
  severity_claim: SeverityLevel | null;
  unique_reports: number;
  pending_days: number;
  road_class?: string | null;
  near_school_hospital?: boolean | null;
  traffic_exposure?: number | null;
}

export interface ScoringPreviewResult {
  configuration_version: number;
  samples: {
    label: string;
    damage_type: string;
    severity_claim: string | null;
    unique_reports: number;
    pending_days: number;
    score: number;
    priority: TicketPriority;
    damage_severity_score: number;
    escalated: boolean;
    thresholds: Record<string, number>;
  }[];
}

export interface RecalculationPreviewResult {
  configuration_id: string;
  configuration_name: string;
  configuration_version: number;
  affected_count: number;
  changed_count: number;
  tickets: {
    ticket_id: string;
    ticket_number: string;
    title: string;
    status: TicketStatus;
    previous_score: number | null;
    new_score: number;
    delta: number | null;
    previous_priority: TicketPriority | null;
    new_priority: TicketPriority;
  }[];
}

export interface AuditLogEntry {
  id: number;
  actor_id: string | null;
  actor: UserSummary | null;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  ip_address: string | null;
  user_agent: string | null;
  details: Record<string, unknown> | null;
  created_at: string;
}

export interface Hotspot {
  id: string;
  name: string;
  status: "active" | "monitoring" | "resolved";
  severity?: "normal" | "high" | string;
  risk_score: number | null;
  jurisdiction_id: string;
  jurisdiction: JurisdictionSummary | null;
  road_segment_id?: string | null;
  center: GeoPoint | null;
  boundary?: { type: string; coordinates: number[][][] | number[][] } | null;
  radius_m: number | null;
  report_count: number;
  ticket_count: number;
  unique_reporter_count?: number;
  distinct_ticket_count?: number;
  critical_ticket_count?: number;
  active_report_count?: number;
  avg_priority_score?: number | null;
  max_priority_score?: number | null;
  window_days?: number | null;
  config_version?: number | null;
  first_detected_at?: string | null;
  last_detected_at?: string | null;
  created_date?: string | null;
  created_at: string;
}

export interface HotspotDetectionResult {
  detected: number;
  high_severity: number;
  escalation_threshold_reporters: number;
  hotspot_radius_m: number;
  window_days: number;
  configuration_version: number;
  hotspots: Hotspot[];
}

export interface CitizenMapReport {
  id: string;
  reference_code: string;
  status: ReportStatus;
  damage_type: DamageType;
  location: GeoPoint;
  location_verified: boolean;
  ticket_id: string | null;
  ticket_number: string | null;
}

export interface AllocationSummary {
  total_reports: number;
  under_review_reports: number;
  active_tickets: number;
  resolved_reports: number;
  by_status: Record<string, number>;
  linked_tickets: number;
  unread_notifications: number;
}

export interface CitizenDashboardData {
  summary: AllocationSummary;
  recent_reports: Report[];
  map_reports: CitizenMapReport[];
}

export interface AuthoritySummary {
  total_tickets: number;
  open_tickets: number;
  critical_tickets: number;
  high_priority_tickets?: number;
  resolved_tickets: number;
  pending_reports: number;
  active_hotspots: number;
  team_members: number;
  unread_notifications: number;
  total_active_tickets?: number;
  pending_verification?: number;
  awaiting_assignment?: number;
  repairs_in_progress?: number;
  completed_repairs?: number;
  overdue_tickets?: number;
}

export interface MapPoint {
  id: string;
  ticket_number: string;
  title: string;
  status: TicketStatus;
  priority: TicketPriority;
  priority_score: number | null;
  location: GeoPoint;
  damage_type?: DamageType;
  report_count?: number;
  unique_reporter_count?: number;
  created_at?: string;
  jurisdiction?: JurisdictionSummary | null;
  road_segment?: RoadSegmentSummary | null;
}

export interface WardDamageRow {
  ward_id: string;
  ward_name: string;
  code: string;
  total: number;
  active: number;
  critical: number;
  completed: number;
}

export interface CompletionTrendPoint {
  period: string;
  completed: number;
}

export interface ResolutionDurationData {
  average_days: number | null;
  sample_size: number;
  by_damage_type: { damage_type: string; average_days: number; count: number }[];
}

export interface AuthorityDashboardData {
  summary: AuthoritySummary;
  tickets_by_status: Record<string, number>;
  tickets_by_priority: Record<string, number>;
  tickets_by_damage_category?: Record<string, number>;
  ward_wise_damage?: WardDamageRow[];
  repair_completion_trends?: CompletionTrendPoint[];
  resolution_duration?: ResolutionDurationData;
  recent_tickets: TicketSummary[];
  map_points: MapPoint[];
}

export interface AuthorityMapTicket {
  id: string;
  ticket_number: string;
  title: string;
  status: TicketStatus;
  priority: TicketPriority;
  priority_score: number | null;
  damage_type: DamageType;
  verified_severity: SeverityLevel | null;
  report_count: number;
  unique_reporter_count: number;
  created_at: string;
  location: GeoPoint;
  jurisdiction: JurisdictionSummary | null;
  road_segment: RoadSegmentSummary | null;
  assignee: UserSummary | null;
  team: RepairTeamSummary | null;
}

export interface AuthorityMapData {
  tickets: AuthorityMapTicket[];
  hotspots: Hotspot[];
  road_segments: RoadSegment[];
  jurisdictions: Jurisdiction[];
}

export interface InvestigationReport extends TicketReportEntry {
  duplicate_signals: { code: string; message: string }[];
  duplicate_suspicion: boolean;
}

export interface TicketInvestigation {
  ticket: {
    id: string;
    ticket_number: string;
    title: string;
    description: string | null;
    status: TicketStatus;
    priority: TicketPriority;
    priority_score: number | null;
    severity_score: number | null;
    verified_severity: SeverityLevel | null;
    damage_type: DamageType;
    jurisdiction: JurisdictionSummary | null;
    road_segment: RoadSegmentSummary | null;
    location: GeoPoint | null;
    report_count: number;
    unique_reporter_count: number;
    created_at: string;
  };
  reports: InvestigationReport[];
  hotspots: TicketHotspotLink[];
  findings: TicketInvestigationNote[];
  history: StatusHistoryEntry[];
  audit_history: AuditLogEntry[];
  suspect_duplicates: { reference_code: string; report_id: string; reasons: string[] }[];
  duplicate_policy: string;
}

export interface AuthorityRealtimeEvent {
  id: string;
  seq: number;
  type: string;
  jurisdiction_id: string;
  title: string;
  body: string | null;
  entity_type: string | null;
  entity_id: string | null;
  ticket_id?: string | null;
  ticket_number?: string | null;
  metadata?: Record<string, unknown>;
  created_at: string;
}

export interface SystemHealthSummary {
  status: "ok" | "degraded" | string;
  degraded_reasons: string[];
  queue_backend: string | null;
  queue_reachable: boolean;
  workers_active: number;
  jobs_pending: number;
  jobs_queued: number;
  jobs_running: number;
  jobs_failed: number;
  engine_loaded_in_this_process: boolean;
}

export interface AdminDashboardData {
  summary: {
    total_users: number;
    total_citizens?: number;
    total_authority_users?: number;
    total_admins?: number;
    total_reports: number;
    total_tickets: number;
    total_jurisdictions: number;
    active_jurisdictions?: number;
    total_road_segments: number;
    active_hotspots: number;
    failed_inference_jobs?: number;
    system_health_status?: string;
    current_scoring_version?: number | null;
    current_scoring_name?: string | null;
  };
  system_health?: SystemHealthSummary;
  users_by_role: Record<string, number>;
  tickets_by_status: Record<string, number>;
  reports_by_status: Record<string, number>;
  recent_audit: AuditLogEntry[];
}

export interface AdminMonitoringData {
  health: {
    status: string;
    degraded_reasons: string[];
    queue: { backend?: string; reachable?: boolean; error?: string };
    workers: {
      total: number;
      active: number;
      stale: number;
      items: {
        worker_id: string;
        hostname: string | null;
        device: string | null;
        queue_backend: string | null;
        status: string;
        engine_loaded: boolean;
        processed_jobs: number;
        failed_jobs: number;
        last_heartbeat_at: string | null;
        healthy: boolean;
      }[];
    };
    jobs: Record<string, number>;
    engine: {
      engine_loaded_in_this_process: boolean;
      configured_device: string;
      main_weights: string;
      secondary_weights: string;
      queue_backend: string;
    };
    settings: Record<string, unknown>;
    checked_at: string;
  };
  metrics: {
    inference_request_count: number;
    completed_jobs: number;
    failed_jobs: number;
    queue_depth: number;
    total_predictions: number;
    manual_review_count: number;
    manual_review_rate: number;
    avg_latency_ms: number | null;
  };
  model_versions: {
    configured: {
      main_weights: string;
      secondary_weights: string;
      device: string;
    };
    observed: string[];
  };
  class_distribution: Record<string, number>;
  decision_distribution: Record<string, number>;
  recent_failed_jobs: {
    id: string;
    job_key: string;
    report_id: string;
    attempts: number;
    max_attempts: number;
    last_error: string | null;
    updated_at: string | null;
  }[];
  evaluation_metrics: {
    available: boolean;
    note: string;
    runs: {
      dataset_name: string;
      evaluated_at: string;
      precision: number;
      recall: number;
      map50: number;
      map50_95?: number;
      notes?: string;
    }[];
  };
}

export interface Pagination {
  page: number;
  per_page: number;
  total: number;
  pages: number;
}

export interface ApiMeta {
  pagination?: Pagination;
}

export interface ApiErrorDetail {
  field?: string;
  message: string;
}

export interface ApiErrorEnvelope {
  success: false;
  error: {
    code: string;
    message: string;
    details?: ApiErrorDetail[] | Record<string, unknown>;
    [key: string]: unknown;
  };
}

export interface ApiEnvelope<T> {
  success: true;
  data: T;
  message?: string;
  meta?: ApiMeta;
}

export interface Paged<T> {
  items: T[];
  pagination: Pagination;
}

export interface RoadHistoryImage {
  id: string;
  url: string | null;
  captured_at: string | null;
}

export interface RoadHistoryTicket {
  id: string;
  ticket_number: string;
  title: string;
  status: TicketStatus;
  priority: TicketPriority | null;
  damage_type: DamageType | null;
  report_count: number;
  reopen_count: number;
  created_at: string | null;
  repair_submitted_at: string | null;
  approved_at: string | null;
  repaired_at: string | null;
  before_images: RoadHistoryImage[];
  after_images: RoadHistoryImage[];
}

export interface RoadSegmentHistory extends RoadSegment {
  reports: {
    id: string;
    reference_code: string;
    ticket_id: string;
    ticket_number: string;
    damage_type: DamageType | null;
    severity_claim: SeverityLevel | null;
    description: string | null;
    location: GeoPoint | null;
    gps_accuracy_m: number | null;
    submitted_at: string | null;
    status: ReportStatus | null;
    reporter_name: string | null;
    images: RoadHistoryImage[];
  }[];
  tickets: RoadHistoryTicket[];
  health_trends: {
    condition_score: number | null;
    health_grade: HealthGrade;
    active_ticket_count: number;
    calculated_at: string | null;
    trigger: string;
  }[];
  recurring_damage_locations: {
    latitude: number;
    longitude: number;
    ticket_count: number;
    report_count: number;
    reopened_tickets: number;
    ticket_numbers: string[];
    damage_types: string[];
  }[];
}

export interface AuthorityAnalytics {
  generated_at: string;
  jurisdiction_id: string | null;
  average_repair_duration: {
    average_days: number | null;
    average_hours: number | null;
    sample_size: number;
  };
  repair_completion_rate: {
    rate_percent: number | null;
    completed_tickets: number;
    total_tickets: number;
  };
  reopened_ticket_rate: {
    rate_percent: number | null;
    reopened_tickets: number;
    total_tickets: number;
  };
  recurring_damage_areas: {
    key: string;
    road_segment_id: string | null;
    road_segment_name: string | null;
    road_segment_code: string | null;
    latitude: number | null;
    longitude: number | null;
    ticket_count: number;
    report_count: number;
    reopened_tickets: number;
    active_tickets: number;
    damage_types: string[];
    ticket_numbers: string[];
  }[];
  ward_wise_road_health: {
    ward_id: string;
    ward_name: string;
    code: string | null;
    total_segments: number;
    assessed_segments: number;
    not_assessed_segments: number;
    average_health_score: number | null;
    grade_counts: Record<HealthGrade, number>;
  }[];
  critical_ticket_resolution_trends: {
    period: string;
    created: number;
    resolved: number;
    average_resolution_days: number | null;
  }[];
}
