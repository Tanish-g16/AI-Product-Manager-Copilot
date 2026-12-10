export type ApiError = {
  status: number
  message: string
}

export type ApiFailureNotice = {
  path: string
  message: string
  status: number | null
  kind: 'request' | 'connection' | 'analysis'
  occurredAt: string
}

function publishApiFailure(path: string, message: string, status: number | null, kind: ApiFailureNotice['kind']) {
  window.dispatchEvent(new CustomEvent<ApiFailureNotice>('nexora:api-error', {
    detail: { path: path.split('?')[0], message, status, kind, occurredAt: new Date().toISOString() },
  }))
}

export class RequestError extends Error {
  status: number
  constructor(error: ApiError) {
    super(error.message)
    this.name = 'RequestError'
    this.status = error.status
  }
}

export type Workspace = {
  id: string
  name: string
  description?: string
}

export type AuthResponse = {
  access_token: string
  token_type: string
  user: { id: string; email: string; name: string; role?: UserRole; status?: string }
}
export type UserRole = 'user' | 'analyst' | 'admin'
export type LoginChallenge = { challenge_id: string; email: string; message: string }
export type FeedbackRecord = { id: string; feedback_id?: string; text: string; source: string; sentiment?: string; theme?: string; timestamp?: string; modified_at?: string; rating?: number; product_id?: string; customer_segment?: string }
export type WorkspaceFilters = {
  product_id?: string
  source?: string
  sentiment?: 'positive' | 'neutral' | 'negative'
  customer_segment?: string
  date_from?: string
  date_to?: string
}
export type AccessDecision = { id: string; status: string; notification_sent: boolean; notification_detail: string }
export type AgentFinding = {
  title: string
  detail: string
  kind: 'observed' | 'inferred' | 'suggestion'
  evidence_ids: string[]
  sentiment?: 'positive' | 'neutral' | 'negative' | null
  customer_need?: string | null
  product_experience?: string | null
  customer_impact?: string | null
  confidence: 'high' | 'medium' | 'low'
  confidence_basis: string
}
export type StrategyRecommendation = {
  category: 'direct_request' | 'evidence_opportunity' | 'suggestion'
  title: string
  problem: string
  evidence_ids: string[]
  business_value: string
  expected_impact: string
  priority: 'high' | 'medium' | 'low' | 'unranked'
  implementation_considerations: string[]
  risks: string[]
  assumptions: string[]
  confidence: 'high' | 'medium' | 'low'
}
export type RICEOpportunity = {
  id: string
  title: string
  evidence_ids: string[]
  reach: number | null
  reach_source: string | null
  impact: number | null
  impact_source: string | null
  confidence: number | null
  confidence_source: string | null
  effort: number | null
  effort_unit: string | null
  effort_source: string | null
  score: number | null
  score_status: 'calculated' | 'insufficient_data'
  rank: number | null
  assumptions: string[]
  missing_information: string[]
}
export type RICEScoringInput = {
  title: string
  reach: number
  reach_source: string
  impact: number
  impact_source: string
  confidence: number
  confidence_source: string
  effort: number
  effort_unit: string
  effort_source: string
}
export type ResponseLanguage = 'en' | 'as' | 'bn' | 'brx' | 'doi' | 'gu' | 'hi' | 'kn' | 'ks' | 'kok' | 'mai' | 'ml' | 'mni' | 'mr' | 'ne' | 'or' | 'pa' | 'sa' | 'sat' | 'sd' | 'ta' | 'te' | 'ur'
export type MultiAgentRequest = { question: string; top_k?: number; use_llm?: boolean; response_language?: ResponseLanguage; rice_inputs?: RICEScoringInput[]; filters?: WorkspaceFilters }
export type WorkspaceAgentRequest = { trigger_question: string; use_llm?: boolean; response_language?: ResponseLanguage; filters?: WorkspaceFilters }
export type AgentEvidence = { id: string; feedback_id?: string | null; excerpt: string; source: string; match_type: 'retrieved' | 'context' }
export type MultiAgentAgent = {
  role: string
  agent_name: string
  summary: string
  findings: AgentFinding[]
  evidence: AgentEvidence[]
  recommendations: StrategyRecommendation[]
  assumptions: string[]
  confidence: 'high' | 'medium' | 'low'
  confidence_basis: string
  processing_time_ms: number
  output: Record<string, unknown>
  provider: string
  model: string
  fallback_used: boolean
  status: 'complete' | 'deterministic' | 'fallback' | 'failed' | 'insufficient_evidence' | 'not_ready'
  warning?: string | null
}
export type ExecutiveSynthesis = {
  overview: string
  overall_customer_sentiment: string
  key_findings: AgentFinding[]
  product_opportunities: StrategyRecommendation[]
  evidence_backed_recommendations: StrategyRecommendation[]
  opportunity_prioritization: RICEOpportunity[]
  delivery_direction: string
  business_impact: string[]
  risks_and_missing_information: string[]
  next_actions: string[]
  verified_facts: string[]
  assumptions_and_suggestions: string[]
}
export type AnalysisLifecycle = 'QUEUED' | 'PROCESSING' | 'AGENTS_COMPLETED' | 'SYNTHESIZING' | 'COMPLETED' | 'PARTIAL_COMPLETION' | 'FAILED'
export type MultiAgentResult = {
  answer: string
  synthesis: ExecutiveSynthesis
  lifecycle_status: AnalysisLifecycle
  persisted_at?: string | null
  citations: Array<{ id: string; excerpt: string; source: string; score: number; match_type: 'retrieved' | 'context' }>
  agents: MultiAgentAgent[]
  rice: RICEOpportunity[]
  jira: Record<string, unknown> | null
  sentiment: { total?: number; counts?: Record<string, number>; percentages?: Record<string, number>; classification_policy?: string }
  workspace_analytics?: { received?: number; analyzed?: number; counts?: Record<string, number>; percentages?: Record<string, number>; classification_policy?: string } | null
  recommendations: string[]
  provenance: { provider: string; model: string; fallback_used: boolean }
  analysis_id?: string | null
}
export type WorkspaceArtifact = {
  id: string
  type: string
  title?: string
  content: Record<string, unknown>
  created_at?: string
  updated_at?: string
  version?: number
}
export type WorkspaceArtifactVersion = {
  version: number
  title: string
  created_at?: string
}
export type GeneratedArtifactMetadata = Pick<WorkspaceArtifact, 'id' | 'type' | 'title' | 'version' | 'created_at' | 'updated_at'>
export type SavedAgentRun = {
  id: string
  question: string
  scope?: 'question' | 'workspace'
  trigger_question?: string
  filters?: WorkspaceFilters
  status: string
  created_at?: string
  result: Record<string, unknown>
}
export type AnalysisJob = {
  id: string
  scope: 'question' | 'workspace'
  status: 'queued' | 'processing' | 'completed' | 'failed'
  question: string
  trigger_question?: string
  error?: string
  run_id?: string | null
  attempts?: number
  created_at?: string
  updated_at?: string
  completed_at?: string
}

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers)
  const token = localStorage.getItem('nexora_access_token')
  if (token) headers.set('Authorization', 'Bearer ' + token)
  if (!(init?.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers,
    })
  } catch (error) {
    if (error instanceof TypeError) {
      const message = 'Unable to reach the NEXORA API. Check that the backend is running and VITE_API_BASE_URL is configured.'
      publishApiFailure(path, message, null, 'connection')
      throw new Error(message)
    }
    throw error
  }

  if (!response.ok) {
    let message = 'We could not complete that request. Please try again.'
    try {
      const body = await response.json() as { detail?: string }
      if (body.detail) message = body.detail
    } catch {
      // Keep the user-facing message safe when an API does not return JSON.
    }
    if (response.status === 401) {
      localStorage.removeItem('nexora_access_token')
      localStorage.removeItem('nexora_workspace_id')
      window.dispatchEvent(new Event('nexora:unauthorized'))
    }
    if (response.status !== 401) publishApiFailure(path, message, response.status, 'request')
    throw new RequestError({ status: response.status, message })
  }

  return response.json() as Promise<T>
}

async function streamRequest(
  path: string,
  payload: unknown,
  onEvent: (event: string, data: unknown, eventId?: number) => void,
  signal?: AbortSignal,
  method: 'GET' | 'POST' = 'POST',
): Promise<void> {
  const headers = new Headers({ 'Content-Type': 'application/json' })
  const token = localStorage.getItem('nexora_access_token')
  if (token) headers.set('Authorization', 'Bearer ' + token)
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers,
      ...(method === 'POST' ? { body: JSON.stringify(payload) } : {}),
      signal,
    })
  } catch (error) {
    if (error instanceof TypeError) {
      const message = 'Unable to reach the NEXORA API. Check that the backend is running and VITE_API_BASE_URL is configured.'
      publishApiFailure(path, message, null, 'connection')
      throw new Error(message)
    }
    throw error
  }
  if (!response.ok) {
    let message = 'We could not complete that request. Please try again.'
    try {
      const body = await response.json() as { detail?: string }
      if (body.detail) message = body.detail
    } catch {
      // Keep the user-facing message safe when an API does not return JSON.
    }
    if (response.status === 401) {
      localStorage.removeItem('nexora_access_token')
      localStorage.removeItem('nexora_workspace_id')
      window.dispatchEvent(new Event('nexora:unauthorized'))
    }
    if (response.status !== 401) publishApiFailure(path, message, response.status, 'request')
    throw new RequestError({ status: response.status, message })
  }
  if (!response.body) throw new Error('The API did not open a streaming response.')
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  const dispatchFrames = () => {
    buffer = buffer.replace(/\r\n/g, '\n')
    let boundary = buffer.indexOf('\n\n')
    while (boundary >= 0) {
      const frame = buffer.slice(0, boundary)
      buffer = buffer.slice(boundary + 2)
      let event = 'message'
      let eventId: number | undefined
      const data: string[] = []
      for (const line of frame.split('\n')) {
        if (line.startsWith('event:')) event = line.slice(6).trim()
        else if (line.startsWith('id:')) {
          const parsed = Number(line.slice(3).trim())
          if (Number.isSafeInteger(parsed) && parsed >= 0) eventId = parsed
        }
        else if (line.startsWith('data:')) data.push(line.slice(5).trim())
      }
      if (data.length) {
        try {
          const parsedData = JSON.parse(data.join('\n')) as unknown
          if (event === 'error') {
            const eventData = parsedData !== null && typeof parsedData === 'object'
              ? parsedData as { detail?: unknown; message?: unknown }
              : {}
            const message = typeof eventData.detail === 'string'
              ? eventData.detail
              : typeof eventData.message === 'string'
                ? eventData.message
                : 'The analysis service reported an error.'
            publishApiFailure(path, message, null, 'analysis')
          }
          onEvent(event, parsedData, eventId)
        } catch (error) {
          if (error instanceof SyntaxError) throw new Error('The API returned an invalid streaming event.')
          throw error
        }
      }
      boundary = buffer.indexOf('\n\n')
    }
  }
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    dispatchFrames()
  }
  buffer += decoder.decode()
  dispatchFrames()
}

export const api = {
  register: (payload: { name: string; email: string; password: string; role: 'user' | 'analyst' }) =>
    request<{ message: string; user: AuthResponse['user']; notification_sent?: boolean | null; notification_detail?: string | null }>('/api/auth/register', { method: 'POST', body: JSON.stringify(payload) }),
  authProviders: () => request<{ google: boolean; microsoft: boolean }>('/api/auth/providers'),
  oauthStartUrl: (provider: 'google' | 'microsoft', flow: 'signin' | 'register', role: UserRole) => {
    const query = new URLSearchParams({ flow, role })
    return `${API_BASE_URL}/api/auth/oauth/${provider}?${query.toString()}`
  },
  exchangeOAuthCode: (code: string) =>
    request<AuthResponse>('/api/auth/oauth/exchange', { method: 'POST', body: JSON.stringify({ code }) }),
  login: (payload: { email: string; password: string; role: UserRole }) =>
    request<LoginChallenge>('/api/auth/login', { method: 'POST', body: JSON.stringify(payload) }),
  verifyLogin: (payload: { challenge_id: string; code: string }) =>
    request<AuthResponse>('/api/auth/verify-login', { method: 'POST', body: JSON.stringify(payload) }),
  resendLogin: (challenge_id: string) =>
    request<{ message: string }>('/api/auth/resend-login', { method: 'POST', body: JSON.stringify({ challenge_id }) }),
  forgotPassword: (email: string) =>
    request<{ message: string }>('/api/auth/forgot-password', { method: 'POST', body: JSON.stringify({ email }) }),
  resetPassword: (token: string, password: string) =>
    request<{ message: string }>('/api/auth/reset-password', {
      method: 'POST', body: JSON.stringify({ token, password }),
    }),
  logout: () => localStorage.removeItem('nexora_access_token'),
  me: () => request<{ id: string; email: string; name: string; role?: UserRole; status?: string; feedback_limit?: number; copilot_feedback_limit?: number }>('/api/auth/me'),
  analystOverview: () => request<{ role?: string; feedback_limit?: number; feedback_used?: number; workspace_count?: number; permissions?: string[] }>('/api/analyst/overview'),
  adminOverview: () => request<{ users: number; active_users: number; analysts: number; pending_analysts: number; workspaces: number; feedback: number; audit_events: number }>('/api/admin/overview'),
  health: () => request<{ status: string; database: string; detail?: string | null }>('/health'),
  adminHealth: () => request<{ status: string; database: string; ai_service: string; ai_version?: string | null }>('/api/admin/health'),
  adminAuditLogs: () => request<Array<{ action?: string; actor_id?: string; target_id?: string; details?: Record<string, unknown>; created_at?: string }>>('/api/admin/audit-logs'),
  evaluateWorkspaceQuality: (workspaceId: string, records: Array<{ feedback_id: string; expected_sentiment: 'positive' | 'neutral' | 'negative'; expected_theme?: string; expected_aspects?: string[] }>) =>
    request<Record<string, unknown>>(`/api/workspaces/${workspaceId}/quality-evaluation`, {
      method: 'POST', body: JSON.stringify({ records }),
    }),
  deleteWorkspaceData: (workspaceId: string) =>
    request<{ workspace_id: string; deleted_counts: Record<string, number> }>(`/api/workspaces/${workspaceId}/data`, {
      method: 'DELETE', body: JSON.stringify({ confirmation: 'DELETE ALL WORKSPACE DATA' }),
    }),
  listWorkspaces: () => request<Workspace[]>('/api/workspaces'),
  createWorkspace: (payload: Pick<Workspace, 'name' | 'description'>) =>
    request<Workspace>('/api/workspaces', { method: 'POST', body: JSON.stringify(payload) }),
  updateWorkspace: (workspaceId: string, payload: Pick<Workspace, 'name' | 'description'>) =>
    request<Workspace>(`/api/workspaces/${workspaceId}`, { method: 'PUT', body: JSON.stringify(payload) }),
  importFeedback: (workspaceId: string, file: File) => {
    const body = new FormData()
    body.append('file', file)
    return request<{ accepted: number; rejected: number; duplicates: number }>(
      `/api/workspaces/${workspaceId}/feedback/import`,
      { method: 'POST', body },
    )
  },
  validateFeedback: (workspaceId: string, file: File) => {
    const body = new FormData()
    body.append('file', file)
    return request<{ import_id: string; total: number; valid: number; invalid: number; duplicates: number; errors: Array<{ row: number; reason: string }>; sample: Array<{ id: string; text: string; source: string }> }>(
      `/api/workspaces/${workspaceId}/feedback/validate`, { method: 'POST', body },
    )
  },
  confirmFeedbackImport: (workspaceId: string, importId: string) =>
    request<{ import_id: string; accepted: number; rejected: number; duplicates: number }>(
      `/api/workspaces/${workspaceId}/feedback/import/confirm`, {
        method: 'POST', body: JSON.stringify({ import_id: importId }),
      },
    ),
  overview: (workspaceId: string, filters: WorkspaceFilters = {}) => {
    const query = new URLSearchParams(Object.entries(filters).filter((entry): entry is [string, string] => Boolean(entry[1])))
    const queryString = query.toString()
    return request<Record<string, unknown>>(`/api/workspaces/${workspaceId}/overview${queryString ? `?${queryString}` : ''}`)
  },
  feedback: (workspaceId: string, limit = 200) =>
    request<FeedbackRecord[]>(`/api/workspaces/${workspaceId}/feedback?limit=${limit}`),
  score: (workspaceId: string, payload: Record<string, unknown>) =>
    request<Record<string, unknown>>(`/api/workspaces/${workspaceId}/opportunities/score`, { method: 'POST', body: JSON.stringify(payload) }),
  prioritizationRuns: (workspaceId: string, limit = 10) =>
    request<Array<{ id: string; request: Record<string, unknown>; result: Record<string, unknown>; filters?: WorkspaceFilters; created_at?: string }>>(
      `/api/workspaces/${workspaceId}/prioritization-runs?limit=${limit}`,
    ),
  copilot: (workspaceId: string, payload: { question: string; top_k?: number; use_llm?: boolean; filters?: WorkspaceFilters }) =>
    request<Record<string, unknown>>(`/api/workspaces/${workspaceId}/copilot/query`, {
      method: 'POST', body: JSON.stringify(payload),
    }),
  multiAgent: (workspaceId: string, payload: MultiAgentRequest) =>
    request<MultiAgentResult>(`/api/workspaces/${workspaceId}/multi-agent/query`, {
      method: 'POST', body: JSON.stringify(payload),
    }),
  streamMultiAgent: (workspaceId: string, payload: MultiAgentRequest,
    onEvent: (event: string, data: unknown) => void, signal?: AbortSignal) =>
    streamRequest(`/api/workspaces/${workspaceId}/multi-agent/query/stream`, payload, onEvent, signal),
  streamWorkspaceAgents: (workspaceId: string, payload: WorkspaceAgentRequest,
    onEvent: (event: string, data: unknown) => void, signal?: AbortSignal) =>
    streamRequest(`/api/workspaces/${workspaceId}/multi-agent/workspace-query/stream`, payload, onEvent, signal),
  analysisJobs: (workspaceId: string, scope: AnalysisJob['scope'], limit = 10) =>
    request<AnalysisJob[]>(`/api/workspaces/${workspaceId}/analysis-jobs?scope=${scope}&limit=${limit}`),
  streamAnalysisJobEvents: (workspaceId: string, jobId: string, after: number,
    onEvent: (event: string, data: unknown, eventId?: number) => void, signal?: AbortSignal) =>
    streamRequest(`/api/workspaces/${workspaceId}/analysis-jobs/${jobId}/events?after=${after}`, undefined, onEvent, signal, 'GET'),
  workspaceAgentRuns: (workspaceId: string, limit = 5) =>
    request<SavedAgentRun[]>(`/api/workspaces/${workspaceId}/workspace-agent-runs?limit=${limit}`),
  explain: (workspaceId: string, payload: { record_id?: string; text?: string; label?: string }) =>
    request<Record<string, unknown>>(`/api/workspaces/${workspaceId}/explain`, {
      method: 'POST', body: JSON.stringify(payload),
    }),
  createJiraIssue: (workspaceId: string, payload: Record<string, unknown>) =>
    request<Record<string, unknown>>(`/api/workspaces/${workspaceId}/jira/issue`, {
      method: 'POST', body: JSON.stringify(payload),
    }),
  createPrd: (workspaceId: string, payload: { title: string; opportunity_summary?: string; constraints?: string[]; use_llm?: boolean }) =>
    request<Record<string, unknown> & { artifact: GeneratedArtifactMetadata }>(`/api/workspaces/${workspaceId}/artifacts/prd`, {
      method: 'POST', body: JSON.stringify(payload),
    }),
  createUserStories: (workspaceId: string, payload: { title: string; problem?: string; constraints?: string[]; use_llm?: boolean }) =>
    request<Record<string, unknown> & { artifact: GeneratedArtifactMetadata }>(`/api/workspaces/${workspaceId}/artifacts/user-stories`, {
      method: 'POST', body: JSON.stringify(payload),
    }),
  planRoadmap: (workspaceId: string, payload: { horizons?: string[]; use_llm?: boolean; filters?: WorkspaceFilters } = {}) =>
    request<Record<string, unknown>>(`/api/workspaces/${workspaceId}/roadmap/plan`, {
      method: 'POST', body: JSON.stringify(payload),
    }),
  strategyReport: (workspaceId: string, payload: { title?: string; use_llm?: boolean } = {}) =>
    request<Record<string, unknown>>(`/api/workspaces/${workspaceId}/reports/strategy`, {
      method: 'POST', body: JSON.stringify(payload),
    }),
  workspaceArtifacts: (workspaceId: string, artifactType?: string) =>
    request<WorkspaceArtifact[]>(`/api/workspaces/${workspaceId}/artifacts${artifactType ? `?artifact_type=${encodeURIComponent(artifactType)}` : ''}`),
  updateArtifact: (workspaceId: string, artifactId: string, payload: {
    title: string; content: Record<string, unknown>; expected_version: number
  }) => request<WorkspaceArtifact>(`/api/workspaces/${workspaceId}/artifacts/${artifactId}`, {
    method: 'PUT', body: JSON.stringify(payload),
  }),
  artifactVersions: (workspaceId: string, artifactId: string) =>
    request<WorkspaceArtifactVersion[]>(`/api/workspaces/${workspaceId}/artifacts/${artifactId}/versions`),
  restoreArtifactVersion: (workspaceId: string, artifactId: string, version: number, expected_version: number) =>
    request<WorkspaceArtifact>(`/api/workspaces/${workspaceId}/artifacts/${artifactId}/versions/${version}/restore`, {
      method: 'POST', body: JSON.stringify({ expected_version }),
    }),
  adminPendingAnalysts: () => request<Array<Record<string, unknown>>>('/api/admin/analysts/pending'),
  adminAnalysts: () => request<Array<Record<string, unknown>>>('/api/admin/analysts'),
  approveAnalyst: (id: string) => request<AccessDecision>(`/api/admin/analysts/${id}/approve`, { method: 'POST' }),
  rejectAnalyst: (id: string) => request<AccessDecision>(`/api/admin/analysts/${id}/reject`, { method: 'POST' }),
  removeAnalyst: (id: string) => request<{ id: string; removed: boolean }>(`/api/admin/analysts/${id}`, { method: 'DELETE' }),
  updateAnalystStatus: (id: string, status: 'active' | 'suspended' | 'rejected') =>
    request<Record<string, unknown>>(`/api/admin/analysts/${id}/status`, { method: 'PATCH', body: JSON.stringify({ status }) }),
  analysisRuns: (workspaceId: string, limit = 10) =>
    request<Array<{ id: string; run_id?: string; status?: string; summary?: string | Record<string, unknown>; created_at?: string }>>(
      `/api/workspaces/${workspaceId}/analysis-runs?limit=${limit}`,
    ),
  agentRuns: (workspaceId: string, limit = 20) =>
    request<SavedAgentRun[]>(`/api/workspaces/${workspaceId}/agent-runs?limit=${limit}`),
}
