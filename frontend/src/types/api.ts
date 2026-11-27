export type UserRole = "admin" | "analyst" | "viewer";
export type ProjectStatus = "active" | "archived";
export type DocumentClassification =
  | "contract"
  | "addendum"
  | "technical_report"
  | "policy"
  | "invoice"
  | "correspondence"
  | "other";

export type PipelineStatus =
  | "QUEUED"
  | "VALIDATING"
  | "EXTRACTING"
  | "CHUNKING"
  | "EMBEDDING"
  | "ENTITY_EXTRACTION"
  | "ENTITY_RESOLUTION"
  | "GRAPH_BUILDING"
  | "INDEXING"
  | "COMPLETED"
  | "PARTIAL"
  | "FAILED"
  | "CANCELLED";

export type MergeCandidateStatus = "pending" | "approved" | "rejected";

export type EntityType =
  | "PERSON"
  | "COMPANY"
  | "ORGANIZATION"
  | "SUPPLIER"
  | "CLIENT"
  | "PROJECT"
  | "CONTRACT"
  | "CLAUSE"
  | "DATE"
  | "LOCATION"
  | "MONEY_AMOUNT"
  | "PRODUCT"
  | "REGULATION"
  | "EVENT"
  | "DEPENDENCY"
  | "OBLIGATION";

export type QueryIntent =
  | "fact_lookup"
  | "cross_document_relation"
  | "clause_comparison"
  | "inconsistency_check"
  | "timeline_analysis"
  | "entity_profile"
  | "multi_hop_discovery";

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface MessageResponse {
  message: string;
}

export interface HealthResponse {
  status: "ok" | "degraded" | "unhealthy";
  service: string;
  environment: string;
  checks: Record<string, { status?: string; [key: string]: unknown } | string>;
}

export interface UserOut {
  id: string;
  organization_id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  csrf_token: string;
  user: UserOut;
  default_workspace_id: string | null;
}

export interface SessionOut {
  id: string;
  user_agent: string | null;
  ip_address: string | null;
  expires_at: string;
  revoked_at: string | null;
  created_at: string;
  is_current: boolean;
}

export interface PasswordResetRequestResponse {
  message: string;
  dev_reset_token: string | null;
}

export interface WorkspaceOut {
  id: string;
  organization_id: string;
  name: string;
  slug: string;
  description: string | null;
  default_llm_model: string;
  default_embedding_model: string;
  default_embedding_dim: number;
  chunk_size: number;
  chunk_overlap: number;
  my_role: UserRole | null;
  created_at: string;
  updated_at: string;
}

export interface WorkspaceMemberOut {
  user_id: string;
  email: string;
  full_name: string;
  role: UserRole;
  joined_at: string;
}

export interface ProjectOut {
  id: string;
  workspace_id: string;
  name: string;
  code: string;
  description: string | null;
  status: ProjectStatus;
  created_by: string;
  document_count: number;
  created_at: string;
  updated_at: string;
}

export interface DocumentVersionOut {
  id: string;
  document_id: string;
  version_number: number;
  verified_mime_type: string;
  file_extension: string;
  file_size_bytes: number;
  sha256_hash: string;
  page_count: number | null;
  unreadable_pages_count: number;
  ocr_applied: boolean;
  extraction_model: string | null;
  embedding_model: string | null;
  embedding_model_version: string | null;
  embedding_dim: number | null;
  pipeline_version: string;
  chunk_count: number;
  entity_count: number;
  claim_count: number;
  status: PipelineStatus;
  uploaded_by: string;
  created_at: string;
  updated_at: string;
}

export interface DocumentOut {
  id: string;
  workspace_id: string;
  project_id: string;
  original_filename: string;
  classification: DocumentClassification;
  current_version_id: string | null;
  status: PipelineStatus;
  uploaded_by: string;
  version_number: number;
  file_size_bytes: number;
  verified_mime_type: string;
  page_count: number | null;
  sha256_hash: string;
  created_at: string;
  updated_at: string;
}

export interface DocumentDetailOut extends DocumentOut {
  versions: DocumentVersionOut[];
  latest_job_id: string | null;
  metadata: Record<string, unknown>;
}

export interface DocumentUploadItemOut {
  document_id: string;
  version_id: string;
  job_id: string | null;
  original_filename: string;
  sha256_hash: string;
  status: PipelineStatus;
  is_duplicate: boolean;
  duplicate_of_document_id: string | null;
}

export interface DocumentUploadBatchResponse {
  uploaded: DocumentUploadItemOut[];
  total_received: number;
}

export interface DocumentPreviewPage {
  page_number: number;
  text: string;
  char_count: number;
}

export interface DocumentPreviewResponse {
  document_id: string;
  version_id: string;
  original_filename: string;
  verified_mime_type: string;
  page_count: number;
  pages: DocumentPreviewPage[];
}

export interface IngestionJobEventOut {
  id: number;
  stage: string;
  status: string;
  message: string;
  details_json: Record<string, unknown>;
  created_at: string;
}

export interface IngestionJobOut {
  id: string;
  workspace_id: string;
  project_id: string;
  document_id: string;
  document_version_id: string;
  celery_task_id: string | null;
  status: PipelineStatus;
  current_stage: string;
  progress_pct: number;
  attempt_count: number;
  max_attempts: number;
  error_code: string | null;
  error_message: string | null;
  metrics_json: Record<string, unknown>;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
  events: IngestionJobEventOut[];
}

export interface SSEProgressEvent {
  job_id: string;
  status: PipelineStatus;
  stage: string;
  progress_pct: number;
  message: string;
  metrics?: Record<string, unknown>;
}

export interface SubgraphNode {
  id: string;
  label: string;
  node_type: "Entity" | "Document" | "Claim" | string;
  entity_type: string | null;
  mention_count: number;
  document_count: number;
  is_seed: boolean;
  properties: Record<string, unknown>;
}

export interface SubgraphEdge {
  id: string;
  source: string;
  target: string;
  label: string;
  claim_id: string | null;
  confidence: number;
  evidence_count: number;
  supporting_documents: string[];
  properties: Record<string, unknown>;
}

export interface SubgraphResponse {
  workspace_id: string;
  nodes: SubgraphNode[];
  edges: SubgraphEdge[];
  truncated: boolean;
  total_nodes: number;
  total_edges: number;
}

export interface EntitySummaryOut {
  entity_id: string;
  canonical_name: string;
  normalized_name: string;
  entity_type: string;
  aliases: string[];
  mention_count: number;
  document_count: number;
}

export interface EvidenceLinkOut {
  evidence_id: string;
  chunk_id: string;
  document_id: string;
  document_version_id: string;
  filename: string;
  page_start: number;
  page_end: number;
  char_start: number;
  char_end: number;
  quote: string;
}

export interface RelationshipItemOut {
  claim_id: string;
  predicate: string;
  subject_id: string;
  subject_name: string;
  subject_type: string;
  object_id: string;
  object_name: string;
  object_type: string;
  confidence: number;
  summary_text: string;
  clause_ref: string | null;
  effective_date: string | null;
  expiry_date: string | null;
  amount_value: number | null;
  amount_currency: string | null;
  validation_status: string;
  evidence_count: number;
  evidences: EvidenceLinkOut[];
}

export interface EntityDocumentRefOut {
  document_id: string;
  filename: string;
  project_id: string;
  mention_count: number;
}

export interface EntityProfileOut {
  entity_id: string;
  workspace_id: string;
  canonical_name: string;
  normalized_name: string;
  entity_type: string;
  aliases: string[];
  mention_count: number;
  document_count: number;
  documents: EntityDocumentRefOut[];
  outgoing_relationships: RelationshipItemOut[];
  incoming_relationships: RelationshipItemOut[];
  merge_history: Record<string, unknown>[];
}

export interface EntityMergeCandidateOut {
  id: string;
  workspace_id: string;
  source_entity_neo4j_id: string;
  target_entity_neo4j_id: string;
  source_name: string;
  target_name: string;
  entity_type: string;
  similarity_score: number;
  match_reason: string;
  status: MergeCandidateStatus;
  reviewed_by: string | null;
  reviewed_at: string | null;
  created_at: string;
}

export interface EntityMergeHistoryOut {
  id: string;
  workspace_id: string;
  source_entity_neo4j_id: string;
  target_entity_neo4j_id: string;
  source_snapshot_json: Record<string, unknown>;
  relinked_claims_count: number;
  relinked_mentions_count: number;
  merge_mode: string;
  merged_by: string | null;
  merged_at: string;
  rolled_back_at: string | null;
}

export interface VerifiedCitationOut {
  citation_label: string;
  evidence_id: string | null;
  chunk_id: string;
  claim_id: string | null;
  document_id: string;
  document_version_id: string;
  filename: string;
  version_number: number;
  uploaded_at: string | null;
  page_start: number;
  page_end: number;
  char_start: number;
  char_end: number;
  section_title: string;
  quote_excerpt: string;
  relevance_score: number;
  retrieval_channels: string[];
  supported_relationship: string | null;
}

export interface VerifiedFindingOut {
  statement: string;
  confidence: number;
  citations: string[];
}

export interface InvolvedEntityOut {
  entity_id: string;
  canonical_name: string;
  entity_type: string;
  document_count: number;
}

export interface DiscoveredRelationshipOut {
  claim_id: string;
  subject_name: string;
  predicate: string;
  object_name: string;
  confidence: number;
  clause_ref: string | null;
  supporting_citations: string[];
}

export interface RetrievalMetricsOut {
  vector_hits: number;
  fulltext_hits: number;
  graph_claims: number;
  fused_candidates: number;
  max_vector_score: number;
  latency_ms: number;
}

export interface GraphRAGQueryRequest {
  workspace_id: string;
  project_id?: string | null;
  session_id?: string | null;
  question: string;
  top_k?: number;
  max_hops?: number;
}

export interface GraphRAGQueryResponse {
  query_run_id: string;
  session_id: string;
  question: string;
  intent: QueryIntent;
  has_sufficient_evidence: boolean;
  direct_answer: string;
  findings: VerifiedFindingOut[];
  entities_involved: InvolvedEntityOut[];
  relationships_found: DiscoveredRelationshipOut[];
  citations: VerifiedCitationOut[];
  confidence: number;
  limitations: string;
  llm_model: string;
  embedding_model: string;
  retrieval_metrics: RetrievalMetricsOut;
  subgraph: SubgraphResponse;
  created_at: string;
}

export interface QuerySessionOut {
  id: string;
  workspace_id: string;
  project_id: string | null;
  title: string;
  runs_count: number;
  created_at: string;
  updated_at: string;
}

export interface QueryRunSummaryOut {
  id: string;
  session_id: string;
  question_text: string;
  answer_markdown: string;
  has_sufficient_evidence: boolean;
  confidence_score: number;
  limitations_text: string | null;
  structured_findings_json: {
    findings?: VerifiedFindingOut[];
    entities_involved?: InvolvedEntityOut[];
    relationships_found?: DiscoveredRelationshipOut[];
  };
  subgraph_snapshot_json: SubgraphResponse;
  citations: VerifiedCitationOut[];
  vector_hits_count: number;
  fulltext_hits_count: number;
  graph_nodes_count: number;
  latency_ms: number;
  llm_model: string;
  embedding_model: string;
  created_at: string;
}

export interface AuditLogOut {
  id: number;
  correlation_id: string;
  organization_id: string | null;
  workspace_id: string | null;
  user_id: string | null;
  action: string;
  resource_type: string | null;
  resource_id: string | null;
  outcome: string;
  ip_address: string | null;
  duration_ms: number | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface SystemSettingOut {
  id: string;
  scope: string;
  scope_id: string;
  key: string;
  value_json: Record<string, unknown>;
  updated_at: string;
}

export interface TimeSeriesPoint {
  date: string;
  count: number;
}

export interface DashboardMetricsOut {
  workspace_id: string;
  documents_processed: number;
  documents_pending: number;
  documents_failed: number;
  documents_total: number;
  active_projects: number;
  queries_executed: number;
  entities_identified: number;
  relationships_discovered: number;
  chunks_indexed: number;
  entity_distribution: Record<string, number>;
  document_growth_series: TimeSeriesPoint[];
  query_activity_series: TimeSeriesPoint[];
  recent_activity: AuditLogOut[];
}

export type FindingType =
  | "clause_similarity"
  | "inconsistency"
  | "hidden_relationship"
  | "temporal_conflict";

export type FindingSeverity = "info" | "low" | "medium" | "high" | "critical";
export type FindingStatus = "open" | "reviewed" | "confirmed" | "dismissed";
export type ReportStatus = "queued" | "generating" | "completed" | "failed";

export interface FindingEvidenceRef {
  document_id: string;
  document_version_id?: string | null;
  filename: string;
  page_start: number;
  page_end: number;
  chunk_id?: string | null;
  claim_id?: string | null;
  quote: string;
  side?: string;
}

export interface AuditFindingOut {
  id: string;
  workspace_id: string;
  project_id: string | null;
  finding_type: FindingType;
  severity: FindingSeverity;
  title: string;
  summary: string;
  analysis_json: Record<string, unknown>;
  evidences_json: FindingEvidenceRef[];
  confidence_score: number;
  status: FindingStatus;
  created_by: string | null;
  reviewed_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface AuditScanResponse {
  workspace_id: string;
  project_id: string | null;
  scan_type: string;
  total_detected: number;
  findings: AuditFindingOut[];
  disclaimer: string;
}

export interface ClauseMatchItem {
  chunk_a_id: string;
  clause_a_title: string;
  clause_a_page: number;
  clause_a_excerpt: string;
  chunk_b_id: string;
  clause_b_title: string;
  clause_b_page: number;
  clause_b_excerpt: string;
  semantic_similarity: number;
  lexical_similarity: number;
  combined_score: number;
  shared_signals: string[];
  textual_differences: string[];
  analytical_note: string;
}

export interface ClauseComparisonResponse {
  workspace_id: string;
  document_a_id: string;
  document_a_filename: string;
  document_b_id: string;
  document_b_filename: string;
  total_clauses_a: number;
  total_clauses_b: number;
  matches: ClauseMatchItem[];
  persisted_finding_ids: string[];
  disclaimer: string;
}

export interface TimelineEventOut {
  date_iso: string;
  date_raw: string;
  event_kind: string;
  title: string;
  description: string;
  entities_involved: string[];
  document_id: string;
  document_version_id?: string | null;
  filename: string;
  page_start: number;
  quote: string;
  claim_id?: string | null;
}

export interface TimelineResponse {
  workspace_id: string;
  project_id: string | null;
  total_events: number;
  earliest_date: string | null;
  latest_date: string | null;
  events: TimelineEventOut[];
  temporal_anomalies: Record<string, unknown>[];
}

export interface ReportOut {
  id: string;
  workspace_id: string;
  project_id: string | null;
  title: string;
  report_type: string;
  parameters_json: Record<string, unknown>;
  status: ReportStatus;
  file_size_bytes: number | null;
  sha256_hash: string | null;
  generated_by: string;
  created_at: string;
  completed_at: string | null;
}
