const API_BASE_URL = '/api/backend';

function clearLegacyAccessToken(): void {
  if (typeof window !== 'undefined') window.localStorage.removeItem('access_token');
}

function readCsrfCookie(): string | null {
  if (typeof document === 'undefined') return null;
  const cookie = document.cookie
    .split('; ')
    .find((entry) => entry.startsWith('gfi_csrf='));
  return cookie ? cookie.slice('gfi_csrf='.length) : null;
}

async function csrfToken(): Promise<string> {
  const existing = readCsrfCookie();
  if (existing) return existing;

  const response = await fetch(`${API_BASE_URL}/csrf`, {
    credentials: 'same-origin',
    cache: 'no-store',
  });
  if (!response.ok) throw new ApiError('Unable to establish a secure session.', response.status);
  const payload = await response.json() as { token?: unknown };
  if (typeof payload.token !== 'string' || !payload.token) {
    throw new Error('Backend did not provide a CSRF token.');
  }
  return payload.token;
}

export async function apiFetch(input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> {
  clearLegacyAccessToken();
  const headers = new Headers(init.headers);
  headers.delete('authorization');
  headers.delete('cookie');

  const method = (init.method ?? 'GET').toUpperCase();
  if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(method)) {
    headers.set('x-csrf-token', await csrfToken());
  }

  return fetch(input, {
    ...init,
    headers,
    credentials: 'same-origin',
  });
}

export interface TelephonyCallLog {
  id: string;
  status: string;
  intent: string | null;
  processing_ms: number | null;
  created_at: string;
}

export interface ECAHWorkflowRequest {
  operation_type: 'ECAH_FULL_SWEEP';
  patient_id?: number;
  patient_context: string;
  clinic_parameters: {
    region?: string;
    insurance_tariff_context?: string;
    compliance_rules?: string;
  };
}

export interface ECAHAgentResult {
  agent_type: 'emergency' | 'consult' | 'audit' | 'handover';
  status: 'completed' | 'timeout' | 'error' | 'simulated';
  execution_time_ms: number;
  output: Record<string, unknown> | null;
  error: string | null;
}

export interface ECAHWorkflowResponse {
  clinic_id: number;
  operation_type: 'ECAH_FULL_SWEEP';
  status: 'completed' | 'partial' | 'simulated';
  execution_time_ms: number;
  agents: ECAHAgentResult[];
}

export interface AgentSwarmResponse {
  execution_id: string;
  clinic_id: number;
  status: 'SUCCESS' | 'PARTIAL' | 'FAILED';
  execution_latency_ms: number;
  agents: Array<{
    agent_name: string;
    status: 'SUCCESS' | 'FAILED' | 'CIRCUIT_OPEN';
    output: Record<string, unknown> | null;
    error: string | null;
    execution_latency_ms: number;
    token_consumption: number;
    attempts: number;
  }>;
}

export interface ClaimsAuditRequest {
  patient_id?: number;
  patient_treatment_description: string;
  procedure_codes: string[];
  insurance_provider_rules: string;
  regional_tariffs: Record<string, number>;
}

export interface ClaimsAuditResponse {
  audit_id: number;
  claim_validity_status: 'APPROVED' | 'PENDING_DOCS' | 'REJECTED_POLICY_MISMATCH';
  confidence_score: number;
  compliance_notes: string[];
  billable_codes: string[];
  estimated_payout: number;
  payout_is_estimate: true;
}

export type FleetEntityType = 'appointment' | 'treatment' | 'inventory';

export interface FleetBranch {
  branch_id: string;
  location_name: string;
  device_fingerprint: string;
  last_sync_timestamp: string | null;
  is_active: boolean;
}

export interface FleetOfflineTransaction {
  transaction_id: string;
  entity_type: FleetEntityType;
  record_id: string;
  client_updated_at: string;
  changes: Record<string, unknown>;
}

export interface FleetSyncTransactionResult {
  transaction_id: string;
  entity_type: FleetEntityType;
  record_id: string;
  status: 'applied' | 'conflict_server_wins' | 'conflict_record_missing' | 'rejected';
  server_updated_at: string | null;
  detail: string | null;
}

export interface FleetSyncBatchResponse {
  batch_id: string;
  branch_id: string;
  sync_status: 'success' | 'partial' | 'conflict';
  applied_count: number;
  conflict_count: number;
  results: FleetSyncTransactionResult[];
  last_sync_timestamp: string;
}

export interface LicenseReviewEntry {
  user_id: number;
  clinic_id: number;
  email: string;
  full_name: string;
  clinic_name: string;
  license_number: string;
  issuing_council: string;
  user_status: 'PENDING' | 'VERIFIED' | 'REJECTED' | 'REVOKED';
  clinic_status: 'PENDING' | 'VERIFIED' | 'REJECTED' | 'REVOKED';
  certificate_available: boolean;
}

export interface LicenseReviewAuditEntry {
  id: number;
  user_id: number;
  clinic_id: number;
  reviewer_id: string;
  previous_status: string;
  new_status: string;
  review_reason: string;
  ip_address: string;
  created_at: string;
}

async function licenseReviewerRequest<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/admin/license-reviews${path}`, {
    ...init,
    headers: {
      ...init.headers,
      ...(init.body ? { 'Content-Type': 'application/json' } : {}),
    },
    cache: 'no-store',
  });
  const payload = await response.json().catch(() => null) as T | { detail?: string } | null;
  if (!response.ok) {
    const detail = payload && typeof payload === 'object' && 'detail' in payload ? payload.detail : undefined;
    throw new ApiError(detail ?? 'License review request failed.', response.status);
  }
  return payload as T;
}

export function getPendingLicenseReviews() {
  return licenseReviewerRequest<LicenseReviewEntry[]>('/pending');
}

export function getVerifiedLicenseAccounts() {
  return licenseReviewerRequest<LicenseReviewEntry[]>('/verified');
}

export function getLicenseReviewAudit() {
  return licenseReviewerRequest<LicenseReviewAuditEntry[]>('/audit');
}

export function decideLicenseReview(
  userId: number,
  decision: 'VERIFIED' | 'REJECTED' | 'REVOKED',
  reviewReason: string,
) {
  return licenseReviewerRequest<{ audit_id: number; decision: string }>(
    `/${userId}/decision`,
    {
      method: 'POST',
      body: JSON.stringify({ decision, review_reason: reviewReason }),
    },
  );
}

export async function downloadLicenseCertificate(userId: number): Promise<Blob> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/admin/license-reviews/${userId}/certificate`,
    {
      cache: 'no-store',
    },
  );
  if (!response.ok) {
    const payload = await response.json().catch(() => null) as { detail?: string } | null;
    throw new ApiError(payload?.detail ?? 'Unable to retrieve license certificate.', response.status);
  }
  return response.blob();
}

export interface RegistrationRequest {
  email: string;
  full_name: string;
  password: string;
  clinic_name: string;
  dental_license_number: string;
  issuing_council: string;
  license_certificate: File;
  clinic_mobile?: string;
}

export class ApiError extends Error {
  constructor(message: string, public readonly status: number) {
    super(message);
    this.name = 'ApiError';
  }
}

async function postIdempotentJson<T>(path: string, payload: unknown): Promise<T> {
  const idempotencyKey = crypto.randomUUID();
  const body = JSON.stringify(payload);
  let response: Response | undefined;
  for (let attempt = 0; attempt < 3; attempt += 1) {
    try {
      response = await apiFetch(`${API_BASE_URL}${path}`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Idempotency-Key': idempotencyKey,
        },
        body,
        cache: 'no-store',
      });
      break;
    } catch (error) {
      if (attempt === 2) throw error;
      await new Promise((resolve) => window.setTimeout(resolve, 150 * (2 ** attempt) + Math.random() * 100));
    }
  }

  if (!response) throw new Error('Request failed before a response was received.');
  if (response.status === 401) {
    throw new Error('Your session expired. Sign in again.');
  }
  const result = await response.json().catch(() => null) as T | { detail?: string } | null;
  if (!response.ok) {
    const detail = result && typeof result === 'object' && 'detail' in result ? result.detail : undefined;
    throw new ApiError(detail ?? 'Request failed.', response.status);
  }
  return result as T;
}

export async function registerUser(user: RegistrationRequest) {
  const formData = new FormData();
  formData.set('email', user.email);
  formData.set('full_name', user.full_name);
  formData.set('password', user.password);
  formData.set('clinic_name', user.clinic_name);
  formData.set('dental_license_number', user.dental_license_number);
  formData.set('issuing_council', user.issuing_council);
  formData.set('license_certificate', user.license_certificate);
  if (user.clinic_mobile) formData.set('clinic_mobile', user.clinic_mobile);

  const response = await apiFetch(`${API_BASE_URL}/api/v1/auth/register`, {
    method: 'POST',
    body: formData,
  });

  if (!response.ok) {
    const error = (await response.json().catch(() => null)) as { detail?: string } | null;
    throw new ApiError(error?.detail ?? 'Unable to create your clinic account.', response.status);
  }

  return response.json();
}

export async function loginUser(email: string, password: string) {
  const body = new URLSearchParams({ username: email, password });
  const response = await apiFetch(`${API_BASE_URL}/api/v1/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body,
  });

  if (!response.ok) {
    const error = (await response.json().catch(() => null)) as { detail?: string } | null;
    throw new ApiError(error?.detail ?? 'Invalid email or password.', response.status);
  }

  return response.json() as Promise<{ authenticated: boolean; token_type: string }>;
}

export async function getTelephonyCallLogs(): Promise<TelephonyCallLog[]> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/telephony/calls?limit=25`, {
    cache: 'no-store',
  });

  if (response.status === 401) {
    throw new Error('Your session expired. Sign in again.');
  }
  if (!response.ok) {
    throw new Error('Call activity is temporarily unavailable.');
  }

  return response.json() as Promise<TelephonyCallLog[]>;
}

export async function executeECAHWorkflow(
  request: ECAHWorkflowRequest,
): Promise<ECAHWorkflowResponse> {
  return postIdempotentJson<ECAHWorkflowResponse>('/api/v1/ecah/execute-workflow', request);
}

export async function auditClaim(request: ClaimsAuditRequest): Promise<ClaimsAuditResponse> {
  return postIdempotentJson<ClaimsAuditResponse>('/api/v1/claims/audit-and-submit', request);
}

export async function executeAgentSwarm(request: {
  patient_id?: number;
  patient_context: string;
  clinic_parameters: { region?: string; insurance_tariff_context?: string; compliance_rules?: string };
}): Promise<AgentSwarmResponse> {
  return postIdempotentJson<AgentSwarmResponse>('/api/v1/swarm/execute-comprehensive-case', request);
}

export interface AuthenticatedSession {
  user_id: number;
  clinic_id: number;
  role: string;
}

export async function getCurrentSession(): Promise<AuthenticatedSession | null> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/auth/session`, { cache: 'no-store' });
  if (response.status === 401) return null;
  const payload = await response.json().catch(() => null) as AuthenticatedSession | { detail?: string } | null;
  if (!response.ok || !payload || !('clinic_id' in payload)) {
    const detail = payload && 'detail' in payload ? payload.detail : undefined;
    throw new ApiError(detail ?? 'Unable to verify the current session.', response.status);
  }
  return payload;
}

export async function logoutUser(): Promise<void> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/auth/logout`, { method: 'POST' });
  if (!response.ok) throw new ApiError('Unable to end the current session.', response.status);
}

export async function registerFleetBranch(locationName: string, publicKey: string) {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/fleet/branches/register`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ location_name: locationName, public_key: publicKey }),
  });
  const payload = await response.json().catch(() => null) as { branch_id?: string; detail?: string } | null;
  if (response.status === 401) {
    throw new Error('Your session expired. Sign in again.');
  }
  if (!response.ok || !payload?.branch_id) {
    throw new ApiError(payload?.detail ?? 'Unable to register this branch device.', response.status);
  }
  return payload as { branch_id: string; device_fingerprint: string; location_name: string };
}

export async function getFleetBranches(): Promise<FleetBranch[]> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/fleet/branches`, {
    cache: 'no-store',
  });
  const payload = await response.json().catch(() => null) as FleetBranch[] | { detail?: string } | null;
  if (response.status === 401) {
    throw new Error('Your session expired. Sign in again.');
  }
  if (!response.ok || !Array.isArray(payload)) {
    const detail = payload && !Array.isArray(payload) ? payload.detail : undefined;
    throw new ApiError(detail ?? 'Unable to load clinic branches.', response.status);
  }
  return payload;
}

export async function submitFleetSyncBatch(
  body: {
    signed_payload: string;
    signature: string;
  },
): Promise<FleetSyncBatchResponse> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/fleet/sync-batch`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(body),
    cache: 'no-store',
  });
  const payload = await response.json().catch(() => null) as FleetSyncBatchResponse | { detail?: string } | null;
  if (response.status === 401) {
    throw new Error('Your session expired. Sign in again.');
  }
  if (!response.ok) {
    const detail = payload && 'detail' in payload ? payload.detail : undefined;
    throw new ApiError(detail ?? 'Fleet sync failed.', response.status);
  }
  return payload as FleetSyncBatchResponse;
}

export interface OutboxMetrics {
  pending_count: number;
  due_pending_count: number;
  processing_count: number;
  published_count: number;
  failed_count: number;
  dead_letter_count: number;
  total_count: number;
  oldest_pending_age_seconds: number | null;
}

export interface OutboxDeadLetterEvent {
  id: number;
  event_id: string;
  event_type: string;
  aggregate_type: string;
  aggregate_id: string;
  status: string;
  attempts: number;
  last_error: string | null;
  created_at: string | null;
  processed_at: string | null;
}

export interface OutboxBulkReplayResponse {
  replayed_count: number;
  event_ids: string[];
}

async function outboxRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/governance/outbox${path}`, {
    ...init,
    headers: {
      ...init.headers,
      ...(init.body ? { 'Content-Type': 'application/json' } : {}),
    },
    cache: 'no-store',
  });
  const payload = await response.json().catch(() => null) as T | { detail?: string } | null;
  if (response.status === 401) {
    throw new ApiError('Your session expired. Sign in again.', 401);
  }
  if (!response.ok) {
    const detail = payload && typeof payload === 'object' && 'detail' in payload ? payload.detail : undefined;
    throw new ApiError(detail ?? 'Outbox request failed.', response.status);
  }
  return payload as T;
}

export function getOutboxMetrics(): Promise<OutboxMetrics> {
  return outboxRequest<OutboxMetrics>('/metrics');
}

export function getOutboxDeadLetters(limit = 50, offset = 0): Promise<OutboxDeadLetterEvent[]> {
  const params = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  return outboxRequest<OutboxDeadLetterEvent[]>(`/dead-letters?${params.toString()}`);
}

export function replayOutboxDeadLetter(eventId: string): Promise<OutboxDeadLetterEvent> {
  return outboxRequest<OutboxDeadLetterEvent>(`/${encodeURIComponent(eventId)}/replay`, {
    method: 'POST',
  });
}

export function replayAllOutboxDeadLetters(
  params: { event_type?: string | null; limit?: number } = {},
): Promise<OutboxBulkReplayResponse> {
  const body: { event_type?: string; limit: number } = {
    limit: params.limit ?? 50,
  };
  const trimmedEventType = params.event_type?.trim();
  if (trimmedEventType) {
    body.event_type = trimmedEventType;
  }
  return outboxRequest<OutboxBulkReplayResponse>('/dead-letters/replay-all', {
    method: 'POST',
    body: JSON.stringify(body),
  });
}

export const agentApi = {
  // Agents
  triggerInsuranceAgent: (clinicId: number, treatmentPlanId: number) =>
    postIdempotentJson(`/api/v1/agents/insurance/process/${clinicId}/${treatmentPlanId}`, {}),
    
  triggerRetentionAgent: (clinicId: number) =>
    postIdempotentJson(`/api/v1/agents/retention/scan/${clinicId}`, {}),
    
  triggerInventoryAgent: (clinicId: number) =>
    postIdempotentJson(`/api/v1/agents/inventory/monitor/${clinicId}`, {}),
    
  triggerAuditAgent: (clinicId: number, treatmentPlanId: number) =>
    postIdempotentJson(`/api/v1/agents/audit/check/${clinicId}/${treatmentPlanId}`, {}),

  // Odontogram / Treatment Plans
  updateToothState: (clinicId: number, patientId: number, toothId: string, state: string) =>
    postIdempotentJson(`/api/v1/treatments/`, {
        patient_id: patientId,
        diagnosis: `Tooth ${toothId}: ${state}`,
        procedure_name: `Intervention for ${state}`,
        cost: 0
    })
};
