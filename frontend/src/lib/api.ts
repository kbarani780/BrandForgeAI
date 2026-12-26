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
  ChatMessage,
  ChatSession,
  ChatSessionDetail,
  ChatTimings,
  ChatTurnResponse,
  ContentStats,
  DeleteStrategyResponse,
  FacebookOAuthPendingPagesResponse,
  LinkedInStatusResponse,
  ManualPrepResponse,
  ManualPublishPayload,
  MediaAsset,
  MediaGenerateResponse,
  MediaProviderStatus,
  PostImageStatusResponse,
  PostImproveResponse,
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
 * Read double-submit CSRF cookie for state-changing requests.
 */
function getCsrfToken(): string | null {
  if (typeof document === 'undefined') return null;
  const match = document.cookie
    .split('; ')
    .find((row) => row.startsWith('bf_csrf_token='));
  return match ? decodeURIComponent(match.split('=')[1] || '') : null;
}

function buildAuthHeaders(
  method?: string,
  extra?: HeadersInit
): Record<string, string> {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    Accept: 'application/json',
  };
  if (extra) {
    if (extra instanceof Headers) {
      extra.forEach((v, k) => {
        headers[k] = v;
      });
    } else if (Array.isArray(extra)) {
      for (const [k, v] of extra) headers[k] = v;
    } else {
      Object.assign(headers, extra);
    }
  }
  const upperMethod = (method || 'GET').toUpperCase();
  if (upperMethod !== 'GET' && upperMethod !== 'HEAD' && upperMethod !== 'OPTIONS') {
    const csrf = getCsrfToken();
    if (csrf && !headers['X-CSRF-Token']) {
      headers['X-CSRF-Token'] = csrf;
    }
  }
  return headers;
}

async function tryRefreshSession(): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/auth/refresh`, {
      method: 'POST',
      credentials: 'include',
      headers: buildAuthHeaders('POST'),
    });
    return res.ok;
  } catch {
    return false;
  }
}

/**
 * Common request wrapper with network error handling, cookie credentials, CSRF, and 401 refresh.
 */
async function apiFetch<T>(
  endpoint: string,
  options?: RequestInit,
  _retried = false
): Promise<T> {
  const url = `${API_BASE_URL}${endpoint}`;
  let response: Response;

  try {
    response = await fetch(url, {
      ...options,
      credentials: 'include',
      headers: buildAuthHeaders(options?.method, options?.headers),
    });
  } catch (error) {
    const message =
      error instanceof Error && error.message
        ? `Unable to connect to BrandForge AI backend (${error.message}). Please verify the backend is running at ${API_BASE_URL}.`
        : `Network error connecting to ${API_BASE_URL}. Please verify your connection.`;
    throw new ApiError(message, 0);
  }

  if (
    response.status === 401 &&
    !_retried &&
    !endpoint.startsWith('/api/v1/auth/login') &&
    !endpoint.startsWith('/api/v1/auth/refresh') &&
    !endpoint.startsWith('/api/v1/auth/me')
  ) {
    const refreshed = await tryRefreshSession();
    if (refreshed) {
      return apiFetch<T>(endpoint, options, true);
    }
    if (typeof window !== 'undefined') {
      window.dispatchEvent(new CustomEvent('brandforge:unauthorized'));
    }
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
      credentials: 'include',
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

export async function improvePostContent(
  id: string,
  payload?: {
    focus?: string;
    brand_voice?: string;
    custom_instruction?: string;
    apply_changes?: boolean;
  }
): Promise<PostImproveResponse> {
  return apiFetch<PostImproveResponse>(`/api/v1/content/posts/${id}/improve`, {
    method: 'POST',
    body: JSON.stringify(payload || { focus: 'all', apply_changes: false }),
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

// ---------------------------------------------------------------------------
// Recurring Automations Creation
// ---------------------------------------------------------------------------

export async function createAutomation(payload: {
  strategy_id?: string | null;
  social_account_id?: string | null;
  brand_name: string;
  name: string;
  platform: string;
  platforms?: string[];
  description?: string;
  frequency: string;
  preferred_days?: string[];
  preferred_time: string;
  timezone: string;
  posts_per_day?: number;
  publish_mode?: string;
  content_type?: string;
  brand_voice?: string;
  target_audience: string;
  hashtag_preferences?: string[];
  approval_required?: boolean;
  start_date?: string | null;
  end_date?: string | null;
}): Promise<Automation> {
  return apiFetch<Automation>('/api/v1/automations', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

// ---------------------------------------------------------------------------
// Media & Content Library API Client
// ---------------------------------------------------------------------------

export function resolveMediaPreviewUrl(url?: string | null): string {
  if (!url) return '';
  if (url.startsWith('http://') || url.startsWith('https://') || url.startsWith('data:')) {
    return url;
  }
  return `${API_BASE_URL}${url.startsWith('/') ? '' : '/'}${url}`;
}

export async function getMediaProviderStatus(): Promise<MediaProviderStatus> {
  return apiFetch<MediaProviderStatus>('/api/v1/media/status', { method: 'GET' });
}

export async function listMediaAssets(params?: {
  brand_name?: string;
  platform_target?: string;
}): Promise<MediaAsset[]> {
  const query = new URLSearchParams();
  if (params?.brand_name) query.set('brand_name', params.brand_name);
  if (params?.platform_target) query.set('platform_target', params.platform_target);
  const qs = query.toString();
  return apiFetch<MediaAsset[]>(`/api/v1/media${qs ? `?${qs}` : ''}`, { method: 'GET' });
}

export async function uploadMediaAsset(payload: {
  filename: string;
  mime_type: string;
  data_base64?: string;
  external_url?: string;
  brand_name?: string;
  platform_target?: string;
  strategy_id?: string;
  post_id?: string;
}): Promise<MediaAsset> {
  return apiFetch<MediaAsset>('/api/v1/media/upload', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function generateMediaAsset(payload: {
  brand_name: string;
  platform: string;
  topic: string;
  brand_voice?: string;
  visual_style?: string;
  caption_context?: string;
  visual_concept?: string;
  aspect_variant?: string;
  strategy_id?: string;
  post_id?: string;
  force_regenerate?: boolean;
  async_mode?: boolean;
}): Promise<MediaGenerateResponse> {
  return apiFetch<MediaGenerateResponse>('/api/v1/media/generate', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function generatePostImage(
  postId: string,
  payload?: {
    prompt_override?: string;
    modification_request?: string;
    visual_style?: string;
    aspect_variant?: string;
    force_regenerate?: boolean;
    async_mode?: boolean;
  }
): Promise<MediaGenerateResponse> {
  return apiFetch<MediaGenerateResponse>(`/api/v1/media/posts/${postId}/generate`, {
    method: 'POST',
    body: JSON.stringify(payload || {}),
  });
}

export async function getPostImageStatus(postId: string): Promise<PostImageStatusResponse> {
  return apiFetch<PostImageStatusResponse>(`/api/v1/media/posts/${postId}/image-status`, {
    method: 'GET',
  });
}

export async function removePostImage(postId: string): Promise<PostImageStatusResponse> {
  return apiFetch<PostImageStatusResponse>(`/api/v1/media/posts/${postId}/image`, {
    method: 'DELETE',
  });
}

export async function attachMediaToPost(assetId: string, postId: string): Promise<MediaAsset> {
  return apiFetch<MediaAsset>(`/api/v1/media/${assetId}/attach/${postId}`, {
    method: 'POST',
  });
}

export async function deleteMediaAsset(assetId: string): Promise<{ message: string; id: string }> {
  return apiFetch<{ message: string; id: string }>(`/api/v1/media/${assetId}`, {
    method: 'DELETE',
  });
}

export async function syncMediaAssetToPublic(assetId: string): Promise<MediaAsset> {
  return apiFetch<MediaAsset>(`/api/v1/media/${assetId}/sync-public`, {
    method: 'POST',
  });
}

// ---------------------------------------------------------------------------
// Conversational Chat-First Workspace API Client
// ---------------------------------------------------------------------------

export async function listChatSessions(): Promise<ChatSession[]> {
  return apiFetch<ChatSession[]>('/api/v1/chat/sessions', { method: 'GET' });
}

export async function createChatSession(payload?: {
  title?: string;
  strategy_id?: string | null;
  brand_name?: string | null;
  timezone?: string;
}): Promise<ChatSessionDetail> {
  return apiFetch<ChatSessionDetail>('/api/v1/chat/sessions', {
    method: 'POST',
    body: JSON.stringify(payload || {}),
  });
}

export async function getChatSession(
  sessionId: string,
  limit = 60
): Promise<ChatSessionDetail> {
  return apiFetch<ChatSessionDetail>(`/api/v1/chat/sessions/${sessionId}?limit=${limit}`, {
    method: 'GET',
  });
}

export async function setSessionBrand(
  sessionId: string,
  payload: { strategy_id?: string | null; timezone?: string }
): Promise<ChatSession> {
  return apiFetch<ChatSession>(`/api/v1/chat/sessions/${sessionId}/brand`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

export async function deleteChatSession(sessionId: string): Promise<{ message: string; id: string }> {
  return apiFetch<{ message: string; id: string }>(`/api/v1/chat/sessions/${sessionId}`, {
    method: 'DELETE',
  });
}

export async function sendChatMessage(payload: {
  session_id?: string | null;
  strategy_id?: string | null;
  message: string;
  platforms?: string[];
  attachment_asset_id?: string | null;
}): Promise<ChatTurnResponse> {
  const startedAt = typeof performance !== 'undefined' ? performance.now() : Date.now();
  const res = await apiFetch<ChatTurnResponse>('/api/v1/chat/message', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
  const frontendMs = Math.round(
    (typeof performance !== 'undefined' ? performance.now() : Date.now()) - startedAt
  );
  console.info('[BrandForge Chat] Request timing:', {
    frontend_ms: frontendMs,
    backend_ms: res.timings?.backend_ms,
    ai_ms: res.timings?.ai_ms,
    intent: res.timings?.intent,
  });
  return res;
}

export interface StreamChatCallbacks {
  onUserMessage?: (session: ChatSession, userMessage: ChatMessage) => void;
  onStatus?: (label: string) => void;
  onDelta?: (deltaText: string, accumulatedText: string) => void;
  timeoutMs?: number;
}

export async function streamChatMessage(
  payload: {
    session_id?: string | null;
    strategy_id?: string | null;
    message: string;
    platforms?: string[];
    attachment_asset_id?: string | null;
  },
  callbacks?: StreamChatCallbacks
): Promise<ChatTurnResponse> {
  const timeoutMs = callbacks?.timeoutMs ?? 90_000;
  const controller = new AbortController();
  const timeoutHandle = setTimeout(() => controller.abort(), timeoutMs);
  const startedAt = typeof performance !== 'undefined' ? performance.now() : Date.now();
  let firstTokenAt: number | null = null;

  try {
    let response: Response;
    try {
      response = await fetch(`${API_BASE_URL}/api/v1/chat/message/stream`, {
        method: 'POST',
        credentials: 'include',
        headers: buildAuthHeaders('POST', {
          Accept: 'text/event-stream',
        }),
        body: JSON.stringify(payload),
        signal: controller.signal,
      });
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        throw new ApiError(
          `Request timed out after ${Math.round(timeoutMs / 1000)}s. Please try again.`,
          408
        );
      }
      const message =
        err instanceof Error && err.message
          ? `Unable to connect to BrandForge AI backend (${err.message}).`
          : `Network error connecting to ${API_BASE_URL}.`;
      throw new ApiError(message, 0);
    }

    if (!response.ok) {
      let errorData: unknown = null;
      try {
        errorData = await response.json();
      } catch {
        // ignore non-JSON error
      }
      throw new ApiError(parseErrorMessage(response.status, errorData), response.status, errorData);
    }

    if (!response.body) {
      return sendChatMessage(payload);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let accumulated = '';
    let finalTurn: ChatTurnResponse | null = null;

    const processBlock = (rawBlock: string) => {
      const lines = rawBlock.split(/\r?\n/);
      let eventType = 'message';
      const dataLines: string[] = [];
      for (const line of lines) {
        if (line.startsWith('event:')) {
          eventType = line.slice(6).trim();
        } else if (line.startsWith('data:')) {
          dataLines.push(line.slice(5).trimStart());
        }
      }
      if (dataLines.length === 0) return;
      const parsed = JSON.parse(dataLines.join('\n')) as Record<string, unknown>;

      if (eventType === 'user_message') {
        callbacks?.onUserMessage?.(
          parsed.session as ChatSession,
          parsed.user_message as ChatMessage
        );
      } else if (eventType === 'status') {
        callbacks?.onStatus?.(String(parsed.label || 'Thinking...'));
      } else if (eventType === 'delta') {
        const chunk = String(parsed.text || '');
        if (chunk) {
          if (firstTokenAt === null) {
            firstTokenAt = typeof performance !== 'undefined' ? performance.now() : Date.now();
          }
          accumulated += chunk;
          callbacks?.onDelta?.(chunk, accumulated);
        }
      } else if (eventType === 'done') {
        finalTurn = {
          session: parsed.session as ChatSession,
          user_message: parsed.user_message as ChatMessage,
          assistant_message: parsed.assistant_message as ChatMessage,
          timings: (parsed.timings as ChatTimings | null) ?? null,
        };
      } else if (eventType === 'error') {
        throw new ApiError(String(parsed.detail || 'Chat streaming error.'), 502);
      }
    };

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const parts = buffer.split(/\r?\n\r?\n/);
      buffer = parts.pop() || '';
      for (const part of parts) {
        if (part.trim()) {
          processBlock(part);
        }
      }
    }

    if (buffer.trim()) {
      processBlock(buffer);
    }

    if (!finalTurn) {
      throw new ApiError('Stream ended before completing the response.', 502);
    }

    const finishedAt = typeof performance !== 'undefined' ? performance.now() : Date.now();
    const frontendMs = Math.round(finishedAt - startedAt);
    const frontendFirstTokenMs =
      firstTokenAt !== null ? Math.round(firstTokenAt - startedAt) : frontendMs;

    const resolvedTurn: ChatTurnResponse = finalTurn;
    console.info('[BrandForge Chat] Stream timing:', {
      frontend_ms: frontendMs,
      frontend_first_token_ms: frontendFirstTokenMs,
      backend_ms: resolvedTurn.timings?.backend_ms,
      ai_ms: resolvedTurn.timings?.ai_ms,
      ai_first_token_ms: resolvedTurn.timings?.first_token_ms,
      intent: resolvedTurn.timings?.intent,
    });

    return resolvedTurn;
  } finally {
    clearTimeout(timeoutHandle);
  }
}

export async function confirmChatAction(payload: {
  session_id: string;
  confirmation_id?: string | null;
  confirm: boolean;
}): Promise<ChatMessage> {
  return apiFetch<ChatMessage>('/api/v1/chat/confirm', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function editPostInChat(payload: {
  session_id: string;
  post_id: string;
  headline?: string;
  content?: string;
  hashtags?: string[];
  call_to_action?: string;
  scheduled_time?: string;
}): Promise<ChatMessage> {
  return apiFetch<ChatMessage>('/api/v1/chat/edit-post', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}




// ---------------------------------------------------------------------------
// Brand-Based WhatsApp Approval Center (Phase 5 — Mock Mode)
// ---------------------------------------------------------------------------

export interface PrimaryApproverPublic {
  id: string;
  brand_id: string;
  display_name: string;
  phone_masked: string;
  phone_verified: boolean;
  is_primary: boolean;
  active: boolean;
  created_at: string;
  updated_at: string;
}

export interface BrandApprovalOverview {
  brand_id: string;
  brand_name: string;
  approval_channel: string;
  approval_policy: string;
  enabled: boolean;
  mock_mode: boolean;
  primary_approver: PrimaryApproverPublic | null;
  pending_request_count: number;
  last_notification_status: string | null;
}

export interface WhatsAppApprovalRequestItem {
  id: string;
  brand_id: string;
  post_id: string;
  primary_approver_id: string;
  status: string;
  delivery_status: string;
  message_preview: string | null;
  expires_at: string;
  consumed_at: string | null;
  created_at: string;
  duplicate: boolean;
}

export interface WhatsAppApprovalEventItem {
  id: string;
  request_id: string;
  brand_id: string;
  post_id: string;
  actor_approver_id: string | null;
  action: string;
  event_timestamp: string;
  safe_metadata: Record<string, unknown>;
}

export async function listBrandApprovals(): Promise<BrandApprovalOverview[]> {
  return apiFetch<BrandApprovalOverview[]>('/api/v1/approvals/brands');
}

export async function updateBrandApprovalEnabled(
  brandId: string,
  enabled: boolean
): Promise<BrandApprovalOverview> {
  return apiFetch<BrandApprovalOverview>(`/api/v1/approvals/brands/${brandId}/settings`, {
    method: 'PUT',
    body: JSON.stringify({ enabled }),
  });
}

export async function setBrandPrimaryApprover(
  brandId: string,
  payload: {
    display_name: string;
    phone_number_e164: string;
    phone_verified: boolean;
    enabled?: boolean;
  }
): Promise<BrandApprovalOverview> {
  return apiFetch<BrandApprovalOverview>(`/api/v1/approvals/brands/${brandId}/primary-approver`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

export async function sendMockTestApprovalNotification(
  brandId: string
): Promise<{
  mock_mode: boolean;
  delivery_success: boolean;
  delivery_status: string;
  recipient_masked: string;
  message_preview: string;
  error: string | null;
}> {
  return apiFetch('/api/v1/approvals/whatsapp/mock/test-notification', {
    method: 'POST',
    body: JSON.stringify({ brand_id: brandId, simulate_failure: false }),
  });
}

export async function listWhatsAppApprovalRequests(params?: {
  brand_id?: string;
  status?: string;
}): Promise<WhatsAppApprovalRequestItem[]> {
  const sp = new URLSearchParams();
  if (params?.brand_id) sp.set('brand_id', params.brand_id);
  if (params?.status) sp.set('status', params.status);
  const qs = sp.toString() ? `?${sp.toString()}` : '';
  return apiFetch<WhatsAppApprovalRequestItem[]>(`/api/v1/approvals/whatsapp/requests${qs}`);
}

export async function listWhatsAppApprovalEvents(params?: {
  brand_id?: string;
  request_id?: string;
}): Promise<WhatsAppApprovalEventItem[]> {
  const sp = new URLSearchParams();
  if (params?.brand_id) sp.set('brand_id', params.brand_id);
  if (params?.request_id) sp.set('request_id', params.request_id);
  const qs = sp.toString() ? `?${sp.toString()}` : '';
  return apiFetch<WhatsAppApprovalEventItem[]>(`/api/v1/approvals/whatsapp/events${qs}`);
}

export interface WhatsAppIntegrationStatus {
  provider: string;
  enabled: boolean;
  mock_mode: boolean;
  graph_api_version: string;
  access_token_configured: boolean;
  phone_number_id_configured: boolean;
  phone_number_id_masked?: string | null;
  business_account_id_configured: boolean;
  business_account_id_masked?: string | null;
  meta_webhook_secret_configured: boolean;
  webhook_verify_token_configured: boolean;
  ready_for_live_send: boolean;
  can_manage_global: boolean;
}

export async function getWhatsAppStatus(): Promise<WhatsAppIntegrationStatus> {
  return apiFetch<WhatsAppIntegrationStatus>('/api/v1/approvals/whatsapp/status');
}

export async function testWhatsAppConnection(): Promise<{
  ok: boolean;
  mock_mode: boolean;
  provider: string;
  verified_name?: string | null;
  display_phone_masked?: string | null;
  message: string;
}> {
  return apiFetch('/api/v1/approvals/whatsapp/test-connection', {
    method: 'POST',
  });
}

// ---------------------------------------------------------------------------
// Authentication & User/Role Management (Phase 6E)
// ---------------------------------------------------------------------------

export interface AuthUser {
  id: string;
  email: string;
  full_name: string;
  global_role: 'owner' | 'member' | string;
  is_active: boolean;
  email_verified: boolean;
  created_at: string;
}

export interface BrandMembershipItem {
  id: string;
  user_id: string;
  brand_id: string;
  brand_name: string | null;
  role: 'admin' | 'brand_manager' | 'viewer' | string;
  created_at: string;
}

export interface UserWithMemberships extends AuthUser {
  memberships: BrandMembershipItem[];
}

export async function fetchAuthPublicConfig(): Promise<{ public_signup_enabled: boolean }> {
  return apiFetch<{ public_signup_enabled: boolean }>('/api/v1/auth/config');
}

export async function loginWithPassword(email: string, password: string): Promise<AuthUser> {
  return apiFetch<AuthUser>('/api/v1/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  });
}

export async function logoutSession(): Promise<{ message: string }> {
  return apiFetch<{ message: string }>('/api/v1/auth/logout', {
    method: 'POST',
  });
}

export async function fetchCurrentUser(): Promise<AuthUser> {
  return apiFetch<AuthUser>('/api/v1/auth/me');
}

export async function listMyMemberships(): Promise<BrandMembershipItem[]> {
  return apiFetch<BrandMembershipItem[]>('/api/v1/users/me/memberships');
}

export async function listManagedUsers(): Promise<UserWithMemberships[]> {
  return apiFetch<UserWithMemberships[]>('/api/v1/users');
}

export async function inviteUserAccount(payload: {
  email: string;
  full_name: string;
  brand_assignments: Array<{ brand_id: string; role: string }>;
}): Promise<{
  user_id: string;
  email: string;
  full_name: string;
  invite_token: string | null;
  memberships_created: number;
}> {
  return apiFetch('/api/v1/users/invite', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function acceptUserInvite(token: string, password: string): Promise<{ message: string }> {
  return apiFetch('/api/v1/users/accept-invite', {
    method: 'POST',
    body: JSON.stringify({ token, password }),
  });
}

export async function updateUserAccountStatus(
  userId: string,
  payload: { is_active?: boolean; global_role?: string }
): Promise<AuthUser> {
  return apiFetch<AuthUser>(`/api/v1/users/${userId}/status`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

export async function upsertUserBrandMembership(
  userId: string,
  brandId: string,
  role: string
): Promise<BrandMembershipItem> {
  return apiFetch<BrandMembershipItem>(`/api/v1/users/${userId}/brands/${brandId}`, {
    method: 'PUT',
    body: JSON.stringify({ role }),
  });
}

export async function removeUserBrandMembership(
  userId: string,
  brandId: string
): Promise<{ message: string }> {
  return apiFetch<{ message: string }>(`/api/v1/users/${userId}/brands/${brandId}`, {
    method: 'DELETE',
  });
}

export async function registerAccount(payload: {
  email: string;
  password: string;
  confirm_password: string;
  full_name: string;
  terms_accepted: boolean;
  privacy_accepted: boolean;
}): Promise<AuthUser> {
  return apiFetch<AuthUser>('/api/v1/auth/register', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function requestPasswordReset(email: string): Promise<{ message: string }> {
  return apiFetch<{ message: string }>('/api/v1/auth/password-reset/request', {
    method: 'POST',
    body: JSON.stringify({ email }),
  });
}

export async function confirmPasswordReset(
  token: string,
  newPassword: string
): Promise<{ message: string }> {
  return apiFetch<{ message: string }>('/api/v1/auth/password-reset/confirm', {
    method: 'POST',
    body: JSON.stringify({ token, new_password: newPassword }),
  });
}

export async function verifyEmailToken(token: string): Promise<{ message: string }> {
  return apiFetch<{ message: string }>('/api/v1/auth/email/verify', {
    method: 'POST',
    body: JSON.stringify({ token }),
  });
}

export async function resendVerificationEmail(email: string): Promise<{ message: string }> {
  return apiFetch<{ message: string }>('/api/v1/auth/email/resend-verification', {
    method: 'POST',
    body: JSON.stringify({ email }),
  });
}
