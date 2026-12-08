/**
 * BrandForge AI — Centralized Frontend API Client
 */

import {
  Automation,
  AutomationExecution,
  AutomationStats,
  BrandBrief,
  BrandStrategyResponse,
  BrandStrategyStats,
  BrandStrategySummary,
  ContentStats,
  DeleteStrategyResponse,
  FacebookOAuthPendingPagesResponse,
  LinkedInStatusResponse,
  ManualPrepResponse,
  ManualPublishPayload,
  ScheduledPost,
  SocialAccount,
  StrategyFilterParams,
} from '@/types';

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000';

export class ApiError extends Error {
  status: number;
  data: unknown;

  constructor(message: string, status: number, data?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.data = data;
  }
}

/**
 * Format error response from FastAPI into a user-friendly message.
 */
function parseErrorMessage(status: number, data: unknown): string {
  if (data && typeof data === 'object' && 'detail' in data) {
    const detail = (data as { detail: unknown }).detail;
    if (typeof detail === 'string') {
      return detail;
    }
    if (Array.isArray(detail)) {
      return detail
        .map((item) => {
          if (typeof item === 'object' && item !== null && 'msg' in item) {
            const loc = Array.isArray(item.loc) ? item.loc.slice(1).join(' -> ') : '';
            return loc ? `${loc}: ${item.msg}` : item.msg;
          }
          return JSON.stringify(item);
        })
        .join('; ');
    }
  }

  switch (status) {
    case 404:
      return 'The requested brand strategy was not found.';
    case 422:
      return 'The submitted brand brief contained invalid fields.';
    case 502:
      return 'The AI strategy engine encountered an upstream provider or validation error. Please try again.';
    case 503:
      return 'The AI service is temporarily unavailable or credentials are not configured.';
    case 500:
      return 'A server or database error occurred while processing the request.';
    default:
      return `Server error (${status}). Please try again later.`;
  }
}

/**
 * Common request wrapper with network error handling.
 */
async function apiFetch<T>(
  endpoint: string,
  options?: RequestInit
): Promise<T> {
  const url = `${API_BASE_URL}${endpoint}`;
  let response: Response;

  try {
    response = await fetch(url, {
      ...options,
      headers: {
        'Content-Type': 'application/json',
        Accept: 'application/json',
        ...options?.headers,
      },
    });
  } catch (error) {
    const message =
      error instanceof Error && error.message
        ? `Unable to connect to BrandForge AI backend (${error.message}). Please verify the backend is running at ${API_BASE_URL}.`
        : `Network error connecting to ${API_BASE_URL}. Please verify your connection.`;
    throw new ApiError(message, 0);
  }

  if (!response.ok) {
    let errorData: unknown = null;
    try {
      errorData = await response.json();
    } catch {
      // response wasn't JSON
    }
    const message = parseErrorMessage(response.status, errorData);
    throw new ApiError(message, response.status, errorData);
  }

  return response.json() as Promise<T>;
}

/**
 * Generate a comprehensive brand strategy through the multi-agent pipeline.
 * Saves the generated strategy to the database and returns the persisted record.
 */
export async function generateBrandStrategy(
  brief: BrandBrief
): Promise<BrandStrategyResponse> {
  return apiFetch<BrandStrategyResponse>('/api/v1/brand/strategy', {
    method: 'POST',
    body: JSON.stringify(brief),
  });
}

/**
 * Retrieve paginated summary list of previously saved brand strategies.
 * Supports keyword search, industry filtering, approval status filter, and sorting.
 */
export async function listBrandStrategies(
  paramsOrSkip: StrategyFilterParams | number = 0,
  limitArg = 10
): Promise<BrandStrategySummary[]> {
  const query = new URLSearchParams();

  if (typeof paramsOrSkip === 'number') {
    query.set('skip', paramsOrSkip.toString());
    query.set('limit', limitArg.toString());
  } else {
    const {
      skip = 0,
      limit = 10,
      search,
      industry,
      approved,
      sort_by = 'created_at',
      sort_order = 'desc',
    } = paramsOrSkip;

    query.set('skip', skip.toString());
    query.set('limit', limit.toString());
    if (search && search.trim()) query.set('search', search.trim());
    if (industry && industry.trim()) query.set('industry', industry.trim());
    if (approved !== undefined) query.set('approved', String(approved));
    query.set('sort_by', sort_by);
    query.set('sort_order', sort_order);
  }

  return apiFetch<BrandStrategySummary[]>(
    `/api/v1/brand/strategies?${query.toString()}`,
    {
      method: 'GET',
    }
  );
}

/**
 * Retrieve unique industry domains from saved strategies for filtering.
 */
export async function listIndustries(): Promise<string[]> {
  return apiFetch<string[]>('/api/v1/brand/industries', {
    method: 'GET',
  });
}

/**
 * Permanently delete a saved brand strategy by its UUID.
 */
export async function deleteBrandStrategy(
  strategyId: string
): Promise<DeleteStrategyResponse> {
  return apiFetch<DeleteStrategyResponse>(
    `/api/v1/brand/strategy/${strategyId}`,
    {
      method: 'DELETE',
    }
  );
}

/**
 * Retrieve a complete saved brand strategy report by UUID.
 */
export async function getBrandStrategy(
  strategyId: string
): Promise<BrandStrategyResponse> {
  return apiFetch<BrandStrategyResponse>(
    `/api/v1/brand/strategy/${strategyId}`,
    {
      method: 'GET',
    }
  );
}

/**
 * Retrieve aggregate dashboard analytics and performance metrics.
 * Computed directly via database queries across all saved strategies.
 */
export async function getBrandStats(): Promise<BrandStrategyStats> {
  return apiFetch<BrandStrategyStats>('/api/v1/brand/stats', {
    method: 'GET',
  });
}

/**
 * Download a saved brand strategy report as PDF, Markdown, or JSON.
 * Triggers a native browser file download.
 */
export async function downloadStrategyExport(
  strategyId: string,
  format: 'json' | 'markdown' | 'pdf'
): Promise<void> {
  const url = `${API_BASE_URL}/api/v1/brand/strategy/${strategyId}/export/${format}`;
  let response: Response;

  try {
    response = await fetch(url, {
      method: 'GET',
    });
  } catch (error) {
    const message =
      error instanceof Error && error.message
        ? `Network error while downloading export (${error.message}).`
        : 'Network error connecting to backend for document export.';
    throw new ApiError(message, 0);
  }

  if (!response.ok) {
    let errorDetail = `Failed to export document (${response.status}).`;
    try {
      const errJson = await response.json();
      if (errJson && typeof errJson === 'object' && 'detail' in errJson) {
        errorDetail = String(errJson.detail);
      }
    } catch {
      // non-JSON response
    }
    throw new ApiError(errorDetail, response.status);
  }

  let filename = `brand-strategy-${strategyId}.${format === 'markdown' ? 'md' : format}`;
  const disposition = response.headers.get('Content-Disposition');
  if (disposition) {
    const filenameMatch = disposition.match(/filename=["']?([^"';]+)["']?/i);
    if (filenameMatch && filenameMatch[1]) {
      filename = filenameMatch[1].trim();
    }
  }

  const blob = await response.blob();
  const blobUrl = window.URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = blobUrl;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  window.URL.revokeObjectURL(blobUrl);
}

// ---------------------------------------------------------------------------
// Automation Platform API Client
// ---------------------------------------------------------------------------

export async function buildAutomations(strategyId: string): Promise<Automation[]> {
  return apiFetch<Automation[]>(`/api/v1/brand/strategy/${strategyId}/build-automations`, {
    method: 'POST',
  });
}

export async function getAutomationStats(): Promise<AutomationStats> {
  return apiFetch<AutomationStats>('/api/v1/automations/stats', {
    method: 'GET',
  });
}

export async function listAutomations(params?: {
  strategy_id?: string;
  platform?: string;
  status?: string;
}): Promise<Automation[]> {
  const query = new URLSearchParams();
  if (params?.strategy_id) query.set('strategy_id', params.strategy_id);
  if (params?.platform) query.set('platform', params.platform);
  if (params?.status) query.set('status', params.status);

  const qs = query.toString() ? `?${query.toString()}` : '';
  return apiFetch<Automation[]>(`/api/v1/automations${qs}`, {
    method: 'GET',
  });
}

export async function getAutomation(id: string): Promise<Automation> {
  return apiFetch<Automation>(`/api/v1/automations/${id}`, {
    method: 'GET',
  });
}

export async function updateAutomation(
  id: string,
  payload: Partial<Automation>
): Promise<Automation> {
  return apiFetch<Automation>(`/api/v1/automations/${id}`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

export async function toggleAutomation(id: string): Promise<Automation> {
  return apiFetch<Automation>(`/api/v1/automations/${id}/toggle`, {
    method: 'POST',
  });
}

export async function runAutomationNow(id: string): Promise<AutomationExecution> {
  return apiFetch<AutomationExecution>(`/api/v1/automations/${id}/run`, {
    method: 'POST',
  });
}

export async function getAutomationExecutions(id: string): Promise<AutomationExecution[]> {
  return apiFetch<AutomationExecution[]>(`/api/v1/automations/${id}/executions`, {
    method: 'GET',
  });
}

export async function deleteAutomation(id: string): Promise<{ message: string; id: string }> {
  return apiFetch<{ message: string; id: string }>(`/api/v1/automations/${id}`, {
    method: 'DELETE',
  });
}

// ---------------------------------------------------------------------------
// Content Calendar API Client
// ---------------------------------------------------------------------------

export async function listScheduledPosts(params?: {
  platform?: string;
  status?: string;
  automation_id?: string;
  strategy_id?: string;
}): Promise<ScheduledPost[]> {
  const query = new URLSearchParams();
  if (params?.platform) query.set('platform', params.platform);
  if (params?.status) query.set('status', params.status);
  if (params?.automation_id) query.set('automation_id', params.automation_id);
  if (params?.strategy_id) query.set('strategy_id', params.strategy_id);

  const qs = query.toString() ? `?${query.toString()}` : '';
  return apiFetch<ScheduledPost[]>(`/api/v1/content/posts${qs}`, {
    method: 'GET',
  });
}

export async function createScheduledPost(payload: Partial<ScheduledPost>): Promise<ScheduledPost> {
  return apiFetch<ScheduledPost>('/api/v1/content/posts', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function updateScheduledPost(
  id: string,
  payload: Partial<ScheduledPost>
): Promise<ScheduledPost> {
  return apiFetch<ScheduledPost>(`/api/v1/content/posts/${id}`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

export async function deleteScheduledPost(id: string): Promise<{ message: string; id: string }> {
  return apiFetch<{ message: string; id: string }>(`/api/v1/content/posts/${id}`, {
    method: 'DELETE',
  });
}

export async function approveScheduledPost(id: string, approvedBy?: string): Promise<ScheduledPost> {
  return apiFetch<ScheduledPost>(`/api/v1/content/posts/${id}/approve`, {
    method: 'POST',
    body: JSON.stringify({ approved_by: approvedBy || 'Editorial Team' }),
  });
}

export async function rejectScheduledPost(id: string, reason: string): Promise<ScheduledPost> {
  return apiFetch<ScheduledPost>(`/api/v1/content/posts/${id}/reject`, {
    method: 'POST',
    body: JSON.stringify({ rejection_reason: reason }),
  });
}

export async function publishScheduledPost(id: string): Promise<ScheduledPost> {
  return apiFetch<ScheduledPost>(`/api/v1/content/posts/${id}/publish`, {
    method: 'POST',
  });
}

export async function prepareManualPublish(id: string): Promise<ManualPrepResponse> {
  return apiFetch<ManualPrepResponse>(`/api/v1/content/posts/${id}/manual-prep`, {
    method: 'GET',
  });
}

export async function confirmManualPublish(
  id: string,
  payload?: ManualPublishPayload
): Promise<ScheduledPost> {
  return apiFetch<ScheduledPost>(`/api/v1/content/posts/${id}/manual-publish`, {
    method: 'POST',
    body: JSON.stringify(payload || { confirm_published: true }),
  });
}

export async function schedulePost(
  id: string,
  scheduledTime: string,
  timezone: string = 'Asia/Kolkata'
): Promise<ScheduledPost> {
  return apiFetch<ScheduledPost>(`/api/v1/content/posts/${id}/schedule`, {
    method: 'POST',
    body: JSON.stringify({
      scheduled_time: scheduledTime,
      timezone,
    }),
  });
}

export async function retryFailedPost(id: string): Promise<ScheduledPost> {
  return apiFetch<ScheduledPost>(`/api/v1/content/posts/${id}/retry`, {
    method: 'POST',
  });
}

export async function getContentStats(): Promise<ContentStats> {
  return apiFetch<ContentStats>('/api/v1/content/stats', {
    method: 'GET',
  });
}

// ---------------------------------------------------------------------------
// Social Integrations API Client
// ---------------------------------------------------------------------------

export async function listSocialAccounts(): Promise<SocialAccount[]> {
  return apiFetch<SocialAccount[]>('/api/v1/integrations/accounts', {
    method: 'GET',
  });
}

export async function connectSocialAccount(payload: {
  platform: string;
  account_name: string;
  account_id: string;
  access_token: string;
  account_type?: string;
  publishing_supported?: boolean;
  verified_scopes?: string[];
  profile_url?: string;
  avatar_url?: string;
}): Promise<SocialAccount> {
  return apiFetch<SocialAccount>('/api/v1/integrations/accounts/connect', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function disconnectSocialAccount(id: string): Promise<{ message: string; id: string }> {
  return apiFetch<{ message: string; id: string }>(`/api/v1/integrations/accounts/${id}/disconnect`, {
    method: 'POST',
  });
}

export async function getFacebookOAuthPages(
  sessionId: string
): Promise<FacebookOAuthPendingPagesResponse> {
  const query = new URLSearchParams({ session_id: sessionId });
  return apiFetch<FacebookOAuthPendingPagesResponse>(
    `/api/v1/integrations/facebook/oauth/pages?${query.toString()}`,
    { method: 'GET' }
  );
}

export async function selectFacebookOAuthPage(
  sessionId: string,
  pageId: string
): Promise<SocialAccount> {
  return apiFetch<SocialAccount>('/api/v1/integrations/facebook/oauth/select', {
    method: 'POST',
    body: JSON.stringify({ session_id: sessionId, page_id: pageId }),
  });
}

export async function cancelFacebookOAuthSession(
  sessionId: string
): Promise<{ cleared: boolean }> {
  const query = new URLSearchParams({ session_id: sessionId });
  return apiFetch<{ cleared: boolean }>(
    `/api/v1/integrations/facebook/oauth/session?${query.toString()}`,
    { method: 'DELETE' }
  );
}

export async function getLinkedInStatus(): Promise<LinkedInStatusResponse> {
  return apiFetch<LinkedInStatusResponse>('/api/v1/integrations/linkedin/status', {
    method: 'GET',
  });
}


