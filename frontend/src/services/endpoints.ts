import { apiFetchBinary, apiRequest, apiUploadWithProgress } from "@/services/apiClient";
import type {
  AuditFindingOut,
  AuditLogOut,
  AuditScanResponse,
  AuthResponse,
  ClauseComparisonResponse,
  DashboardMetricsOut,
  DocumentClassification,
  DocumentDetailOut,
  DocumentOut,
  DocumentPreviewResponse,
  DocumentUploadBatchResponse,
  DocumentUploadItemOut,
  EntityMergeCandidateOut,
  EntityMergeHistoryOut,
  EntityProfileOut,
  EntitySummaryOut,
  FindingSeverity,
  FindingStatus,
  FindingType,
  GraphRAGQueryRequest,
  GraphRAGQueryResponse,
  HealthResponse,
  IngestionJobOut,
  MergeCandidateStatus,
  MessageResponse,
  PaginatedResponse,
  PasswordResetRequestResponse,
  PipelineStatus,
  ProjectOut,
  ProjectStatus,
  QueryRunSummaryOut,
  QuerySessionOut,
  RelationshipItemOut,
  ReportOut,
  SessionOut,
  SubgraphResponse,
  SystemSettingOut,
  TimelineResponse,
  UserOut,
  UserRole,
  WorkspaceMemberOut,
  WorkspaceOut,
} from "@/types/api";

export const healthApi = {
  ready: () => apiRequest<HealthResponse>("/health/ready", { skipAuth: true }),
};

export const authApi = {
  login: (payload: { email: string; password: string }) =>
    apiRequest<AuthResponse>("/auth/login", { method: "POST", body: payload, skipAuth: true }),
  register: (payload: {
    email: string;
    full_name: string;
    password: string;
    organization_name?: string;
  }) =>
    apiRequest<AuthResponse>("/auth/register", { method: "POST", body: payload, skipAuth: true }),
  logout: () => apiRequest<MessageResponse>("/auth/logout", { method: "POST" }),
  me: () => apiRequest<UserOut>("/auth/me"),
  listSessions: () => apiRequest<SessionOut[]>("/auth/sessions"),
  revokeSession: (sessionId: string) =>
    apiRequest<MessageResponse>(`/auth/sessions/${sessionId}`, { method: "DELETE" }),
  requestPasswordReset: (email: string) =>
    apiRequest<PasswordResetRequestResponse>("/auth/password-reset/request", {
      method: "POST",
      body: { email },
      skipAuth: true,
    }),
  confirmPasswordReset: (payload: { token: string; new_password: string }) =>
    apiRequest<MessageResponse>("/auth/password-reset/confirm", {
      method: "POST",
      body: payload,
      skipAuth: true,
    }),
  changePassword: (payload: { current_password: string; new_password: string }) =>
    apiRequest<MessageResponse>("/auth/change-password", { method: "POST", body: payload }),
};

export const workspacesApi = {
  list: () => apiRequest<WorkspaceOut[]>("/workspaces"),
  create: (payload: {
    name: string;
    description?: string;
    default_llm_model?: string;
    default_embedding_model?: string;
    default_embedding_dim?: number;
    chunk_size?: number;
    chunk_overlap?: number;
  }) => apiRequest<WorkspaceOut>("/workspaces", { method: "POST", body: payload }),
  update: (
    workspaceId: string,
    payload: Partial<{
      name: string;
      description: string;
      default_llm_model: string;
      default_embedding_model: string;
      default_embedding_dim: number;
      chunk_size: number;
      chunk_overlap: number;
    }>
  ) => apiRequest<WorkspaceOut>(`/workspaces/${workspaceId}`, { method: "PATCH", body: payload }),
  listMembers: (workspaceId: string) =>
    apiRequest<WorkspaceMemberOut[]>(`/workspaces/${workspaceId}/members`),
  addMember: (workspaceId: string, payload: { email: string; role: UserRole }) =>
    apiRequest<WorkspaceMemberOut>(`/workspaces/${workspaceId}/members`, {
      method: "POST",
      body: payload,
    }),
  updateMemberRole: (workspaceId: string, userId: string, role: UserRole) =>
    apiRequest<WorkspaceMemberOut>(`/workspaces/${workspaceId}/members/${userId}`, {
      method: "PATCH",
      body: { role },
    }),
  removeMember: (workspaceId: string, userId: string) =>
    apiRequest<MessageResponse>(`/workspaces/${workspaceId}/members/${userId}`, {
      method: "DELETE",
    }),
};

export const projectsApi = {
  list: (
    workspaceId: string,
    params?: { page?: number; page_size?: number; search?: string; status?: ProjectStatus }
  ) => apiRequest<PaginatedResponse<ProjectOut>>(`/workspaces/${workspaceId}/projects`, { params }),
  create: (
    workspaceId: string,
    payload: { name: string; code: string; description?: string }
  ) =>
    apiRequest<ProjectOut>(`/workspaces/${workspaceId}/projects`, {
      method: "POST",
      body: payload,
    }),
  update: (
    projectId: string,
    payload: Partial<{ name: string; description: string; status: ProjectStatus }>
  ) => apiRequest<ProjectOut>(`/projects/${projectId}`, { method: "PATCH", body: payload }),
  remove: (projectId: string) =>
    apiRequest<MessageResponse>(`/projects/${projectId}`, { method: "DELETE" }),
};

export const documentsApi = {
  list: (
    workspaceId: string,
    params?: {
      project_id?: string;
      page?: number;
      page_size?: number;
      search?: string;
      status?: PipelineStatus;
      classification?: DocumentClassification;
      sort_by?: string;
      sort_order?: "asc" | "desc";
    }
  ) =>
    apiRequest<PaginatedResponse<DocumentOut>>(`/workspaces/${workspaceId}/documents`, { params }),
  detail: (documentId: string) => apiRequest<DocumentDetailOut>(`/documents/${documentId}`),
  uploadBatch: (
    projectId: string,
    files: File[],
    classification: DocumentClassification,
    onProgress?: (pct: number) => void
  ) => {
    const fd = new FormData();
    fd.append("classification", classification);
    for (const file of files) {
      fd.append("files", file);
    }
    return apiUploadWithProgress<DocumentUploadBatchResponse>(
      `/projects/${projectId}/documents/upload`,
      fd,
      onProgress
    );
  },
  uploadNewVersion: (documentId: string, file: File, onProgress?: (pct: number) => void) => {
    const fd = new FormData();
    fd.append("file", file);
    return apiUploadWithProgress<DocumentUploadItemOut>(
      `/documents/${documentId}/versions`,
      fd,
      onProgress
    );
  },
  update: (
    documentId: string,
    payload: Partial<{ classification: DocumentClassification; original_filename: string }>
  ) => apiRequest<DocumentOut>(`/documents/${documentId}`, { method: "PATCH", body: payload }),
  reprocess: (documentId: string) =>
    apiRequest<IngestionJobOut>(`/documents/${documentId}/reprocess`, { method: "POST" }),
  remove: (documentId: string) =>
    apiRequest<MessageResponse>(`/documents/${documentId}`, { method: "DELETE" }),
  preview: (
    documentId: string,
    params?: { version_id?: string | null; page_from?: number; page_to?: number }
  ) => apiRequest<DocumentPreviewResponse>(`/documents/${documentId}/preview`, { params }),
  downloadBinary: (documentId: string, versionId?: string | null, signal?: AbortSignal) =>
    apiFetchBinary(
      `/documents/${documentId}/download`,
      versionId ? { version_id: versionId } : undefined,
      signal
    ),
  listJobs: (documentId: string) => apiRequest<IngestionJobOut[]>(`/documents/${documentId}/jobs`),
  getJob: (jobId: string) => apiRequest<IngestionJobOut>(`/ingestion/${jobId}`),
  cancelJob: (jobId: string) =>
    apiRequest<IngestionJobOut>(`/ingestion/${jobId}/cancel`, { method: "POST" }),
};

export const graphApi = {
  subgraph: (params: {
    workspace_id: string;
    project_id?: string;
    document_id?: string;
    entity_types?: string[];
    predicates?: string[];
    search?: string;
    center_entity_id?: string;
    limit_nodes?: number;
  }) => apiRequest<SubgraphResponse>("/graph/subgraph", { params }),
  expandEntity: (entityId: string, workspaceId: string, limit = 40) =>
    apiRequest<SubgraphResponse>(`/graph/entities/${entityId}/expand`, {
      params: { workspace_id: workspaceId, limit },
    }),
  findPaths: (params: {
    workspace_id: string;
    source_entity_id: string;
    target_entity_id: string;
    max_hops?: number;
  }) => apiRequest<SubgraphResponse>("/graph/paths", { params }),
  listEntities: (params: {
    workspace_id: string;
    entity_type?: string;
    search?: string;
    page?: number;
    page_size?: number;
  }) => apiRequest<PaginatedResponse<EntitySummaryOut>>("/entities", { params }),
  entityProfile: (entityId: string, workspaceId: string) =>
    apiRequest<EntityProfileOut>(`/entities/${entityId}`, {
      params: { workspace_id: workspaceId },
    }),
  listRelationships: (params: {
    workspace_id: string;
    predicate?: string;
    search?: string;
    page?: number;
    page_size?: number;
  }) => apiRequest<PaginatedResponse<RelationshipItemOut>>("/relationships", { params }),
};

export const entitiesApi = {
  listMergeCandidates: (workspaceId: string, status?: MergeCandidateStatus) =>
    apiRequest<EntityMergeCandidateOut[]>(
      `/workspaces/${workspaceId}/entities/merge-candidates`,
      { params: status ? { status } : undefined }
    ),
  approveMerge: (workspaceId: string, candidateId: string) =>
    apiRequest<EntityMergeHistoryOut>(
      `/workspaces/${workspaceId}/entities/merge-candidates/${candidateId}/approve`,
      { method: "POST" }
    ),
  rejectMerge: (workspaceId: string, candidateId: string) =>
    apiRequest<EntityMergeCandidateOut>(
      `/workspaces/${workspaceId}/entities/merge-candidates/${candidateId}/reject`,
      { method: "POST" }
    ),
  listMergeHistory: (workspaceId: string) =>
    apiRequest<EntityMergeHistoryOut[]>(`/workspaces/${workspaceId}/entities/merge-history`),
};

export const graphragApi = {
  query: (payload: GraphRAGQueryRequest) =>
    apiRequest<GraphRAGQueryResponse>("/graphrag/query", { method: "POST", body: payload }),
  suggestions: (workspaceId: string) =>
    apiRequest<string[]>("/graphrag/suggestions", { params: { workspace_id: workspaceId } }),
  listSessions: (workspaceId: string) =>
    apiRequest<QuerySessionOut[]>("/queries/sessions", { params: { workspace_id: workspaceId } }),
  sessionRuns: (sessionId: string) =>
    apiRequest<QueryRunSummaryOut[]>(`/queries/sessions/${sessionId}`),
  getRun: (queryRunId: string) => apiRequest<QueryRunSummaryOut>(`/queries/${queryRunId}`),
};

export const adminApi = {
  dashboardMetrics: (workspaceId: string) =>
    apiRequest<DashboardMetricsOut>(`/analytics/workspaces/${workspaceId}/dashboard`),
  listUsers: (params?: { page?: number; page_size?: number; search?: string }) =>
    apiRequest<PaginatedResponse<UserOut>>("/admin/users", { params }),
  createUser: (payload: {
    email: string;
    full_name: string;
    password: string;
    role: UserRole;
  }) => apiRequest<UserOut>("/admin/users", { method: "POST", body: payload }),
  updateUser: (
    userId: string,
    payload: Partial<{ full_name: string; role: UserRole; is_active: boolean }>
  ) => apiRequest<UserOut>(`/admin/users/${userId}`, { method: "PATCH", body: payload }),
  listAuditLogs: (params?: {
    workspace_id?: string;
    action?: string;
    page?: number;
    page_size?: number;
  }) => apiRequest<PaginatedResponse<AuditLogOut>>("/admin/audit-logs", { params }),
  listSettings: () => apiRequest<SystemSettingOut[]>("/admin/settings"),
  upsertSetting: (key: string, value: Record<string, unknown>) =>
    apiRequest<SystemSettingOut>(`/admin/settings/${key}`, { method: "PUT", body: { value } }),
};

export const findingsApi = {
  list: (params: {
    workspace_id: string;
    project_id?: string;
    finding_type?: FindingType;
    severity?: FindingSeverity;
    status?: FindingStatus;
    page?: number;
    page_size?: number;
  }) => apiRequest<PaginatedResponse<AuditFindingOut>>("/findings", { params }),
  updateStatus: (findingId: string, status: FindingStatus) =>
    apiRequest<AuditFindingOut>(`/findings/${findingId}`, { method: "PATCH", body: { status } }),
  compareClauses: (payload: {
    workspace_id: string;
    document_a_id: string;
    document_b_id: string;
    min_similarity?: number;
    persist_findings?: boolean;
  }) => apiRequest<ClauseComparisonResponse>("/findings/compare-clauses", { method: "POST", body: payload }),
  detectInconsistencies: (payload: {
    workspace_id: string;
    project_id?: string | null;
    persist_findings?: boolean;
  }) => apiRequest<AuditScanResponse>("/findings/detect-inconsistencies", { method: "POST", body: payload }),
  detectHiddenRelationships: (payload: {
    workspace_id: string;
    project_id?: string | null;
    persist_findings?: boolean;
  }) =>
    apiRequest<AuditScanResponse>("/findings/detect-hidden-relationships", {
      method: "POST",
      body: payload,
    }),
  timeline: (params: { workspace_id: string; project_id?: string }) =>
    apiRequest<TimelineResponse>("/findings/timeline", { params }),
};

export const reportsApi = {
  request: (payload: {
    workspace_id: string;
    project_id?: string | null;
    title: string;
    report_type: "executive_audit" | "project_dossier" | "inconsistencies_brief";
    query_run_ids?: string[];
    include_findings?: boolean;
    include_timeline?: boolean;
  }) => apiRequest<ReportOut>("/reports", { method: "POST", body: payload }),
  list: (workspaceId: string, projectId?: string) =>
    apiRequest<ReportOut[]>("/reports", {
      params: { workspace_id: workspaceId, project_id: projectId || undefined },
    }),
  get: (reportId: string) => apiRequest<ReportOut>(`/reports/${reportId}`),
  downloadPdf: (reportId: string) => apiFetchBinary(`/reports/${reportId}/download`),
};
