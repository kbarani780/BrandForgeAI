/**
 * BrandForge AI — TypeScript Type Definitions
 * Matches backend schemas in app/schemas/brand.py
 */

export interface BrandBrief {
  brand_name: string;
  industry: string;
  product_or_service: string;
  target_audience: string;
  geographic_market: string;
  business_goals: string[];
  competitors?: string[];
  additional_context?: string | null;
}

export interface MarketResearchOutput {
  market_overview: string;
  target_audience_insights: string[];
  competitor_analysis: string[];
  market_opportunities: string[];
  market_challenges: string[];
  assumptions_and_limitations: string[];
}

export interface BrandPersonaOutput {
  mission: string;
  vision: string;
  core_values: string[];
  brand_personality: string[];
  brand_archetype: string;
  tone_of_voice: string;
  voice_guidelines: string[];
}

export interface PositioningOutput {
  positioning_statement: string;
  unique_value_proposition: string;
  key_differentiators: string[];
  elevator_pitch: string;
  taglines: string[];
  messaging_pillars: string[];
}

export interface CriticOutput {
  overall_score: number;
  strengths: string[];
  weaknesses: string[];
  recommendations: string[];
  approved: boolean;
}

export interface BrandStrategyReport {
  original_brief: BrandBrief;
  market_research?: MarketResearchOutput | null;
  brand_persona?: BrandPersonaOutput | null;
  positioning?: PositioningOutput | null;
  quality_review?: CriticOutput | null;
}

export interface BrandStrategyResponse extends BrandStrategyReport {
  strategy_id: string;
  created_at: string;
}

export interface BrandStrategySummary {
  strategy_id: string;
  brand_name: string;
  industry: string;
  geographic_market: string;
  critic_score: number | null;
  critic_approved: boolean | null;
  created_at: string;
}

export interface BrandStrategyStats {
  total_strategies: number;
  approved_strategies: number;
  average_critic_score: number | null;
  approval_rate: number;
}

export interface DeleteStrategyResponse {
  success: boolean;
  message: string;
  strategy_id: string;
}

export interface StrategyFilterParams {
  search?: string;
  industry?: string;
  approved?: boolean;
  sort_by?: "created_at" | "critic_score";
  sort_order?: "asc" | "desc";
  skip?: number;
  limit?: number;
}

export interface DashboardStats {
  totalStrategies: number;
  strategiesGenerated: number;
  avgQualityScore: number;
  approvalRate: number;
}

export interface ApiClientError {
  message: string;
  status: number;
  detail?: string | Array<{ loc?: string[]; msg?: string; type?: string }>;
}

export interface Automation {
  id: string;
  strategy_id?: string | null;
  social_account_id?: string | null;
  brand_name: string;
  name: string;
  platform: string; // linkedin, instagram, facebook, multi-platform, planning, approval
  platforms?: string[];
  description?: string | null;
  status: "active" | "paused" | "draft" | "completed";
  frequency: string;
  preferred_days: string[];
  preferred_time: string;
  timezone: string;
  posts_per_day?: number;
  publish_mode?: "auto" | "manual" | string;
  retry_count?: number;
  max_retries?: number;
  content_type: string;
  brand_voice: string;
  target_audience: string;
  content_language: string;
  hashtag_preferences: string[];
  approval_required: boolean;
  start_date?: string | null;
  end_date?: string | null;
  next_execution_at?: string | null;
  last_executed_at?: string | null;
  created_at: string;
  updated_at: string;
  posts_count?: number;
  executions_count?: number;
}

export interface AutomationExecution {
  id: string;
  automation_id: string;
  status: "running" | "success" | "failed" | "partial";
  execution_type: "manual" | "scheduled";
  items_generated: number;
  items_published: number;
  logs: string[];
  details?: Record<string, unknown> | null;
  error_message?: string | null;
  started_at: string;
  completed_at?: string | null;
}

export interface AutomationStats {
  total_automations: number;
  active_automations: number;
  paused_automations: number;
  posts_scheduled: number;
  posts_published: number;
  failed_tasks: number;
  upcoming_posts_count: number;
}

export interface ScheduledPost {
  id: string;
  automation_id?: string | null;
  strategy_id?: string | null;
  social_account_id?: string | null;
  brand_name: string;
  platform: string;
  headline?: string | null;
  content: string;
  hashtags: string[];
  call_to_action?: string | null;
  media_urls: string[];
  image_metadata?: Record<string, unknown> | null;
  timezone?: string | null;
  occurrence_key?: string | null;
  retry_count?: number;
  next_retry_at?: string | null;
  scheduled_time: string | null;
  scheduled_at?: string | null;
  publish_mode?: "auto" | "manual";
  publication_method?: "automated" | "manual" | null;
  manual_published_by?: string | null;
  manual_notes?: string | null;
  status: "draft" | "pending_approval" | "approved" | "scheduled" | "publishing" | "published" | "rejected" | "failed";
  approval_status: "pending" | "approved" | "rejected";
  approved_by?: string | null;
  approved_at?: string | null;
  rejection_reason?: string | null;
  published_at?: string | null;
  platform_post_id?: string | null;
  platform_post_url?: string | null;
  error_message?: string | null;
  created_at: string;
  updated_at: string;
}

export interface ContentStats {
  total_posts: number;
  draft_posts: number;
  pending_approvals: number;
  scheduled_posts: number;
  published_posts: number;
  failed_posts: number;
  upcoming_posts: ScheduledPost[];
}

export interface SocialAccount {
  id: string;
  platform: string; // linkedin, instagram, facebook
  account_name: string;
  account_id: string;
  is_active: boolean;
  account_type?: "professional" | "creator" | "personal" | "member" | "page";
  publishing_supported?: boolean;
  verified_scopes?: string[];
  verification_status?: string | null;
  missing_permissions?: string[];
  token_type?: string | null;
  verified_at?: string | null;
  profile_url?: string | null;
  avatar_url?: string | null;
  token_expires_at?: string | null;
  connected_at: string;
}

export interface FacebookOAuthPageOption {
  page_id: string;
  page_name: string;
  profile_url?: string | null;
  avatar_url?: string | null;
  tasks: string[];
  eligible: boolean;
  ineligible_reason?: string | null;
}

export interface FacebookOAuthPendingPagesResponse {
  session_id: string;
  expires_at: string;
  pages: FacebookOAuthPageOption[];
}

export interface ManualPublishPayload {
  platform_post_url?: string;
  published_by?: string;
  manual_notes?: string;
  confirm_published: boolean;
}

export interface ManualPrepResponse {
  id: string;
  platform: string;
  status: string;
  formatted_text: string;
  headline?: string | null;
  content: string;
  hashtags: string[];
  call_to_action?: string | null;
  media_urls: string[];
  platform_url: string;
  message: string;
}

export interface LinkedInStatusResponse {
  configured: boolean;
  oauth_configured?: boolean;
  oauth_enabled?: boolean;
  manual_mode: boolean;
  manual_publishing_available?: boolean;
  publishing_mode?: 'manual' | 'api' | string;
  auth_mode: string;
  status_label?: string;
  status_message?: string | null;
}

export interface MediaAsset {
  id: string;
  strategy_id?: string | null;
  post_id?: string | null;
  brand_name?: string | null;
  filename: string;
  public_url?: string | null;
  preview_url: string;
  public_https_url?: string | null;
  mime_type: string;
  width?: number | null;
  height?: number | null;
  platform_target?: string | null;
  provider: string;
  storage_provider?: string | null;
  storage_key?: string | null;
  public_upload_status?: string | null;
  public_uploaded_at?: string | null;
  last_sync_error?: string | null;
  prompt?: string | null;
  created_at: string;
}

export interface MediaProviderStatus {
  configured: boolean;
  available?: boolean;
  provider: string;
  model?: string | null;
  quality?: string | null;
  output_format?: string | null;
  timeout_seconds?: number;
  auto_generate_enabled?: boolean;
  max_retries?: number;
  configuration_error?: string | null;
  public_media_https_configured: boolean;
  storage_provider?: string | null;
  storage_configured?: boolean;
  storage_public_domain_configured?: boolean;
  storage_configuration_error?: string | null;
  text_model_note: string;
}

export interface MediaGenerateResponse {
  status: "generated" | "unavailable" | "failed" | "error" | "pending" | "processing" | string;
  provider: string;
  model?: string | null;
  error_code?: string | null;
  job_id?: string | null;
  job_status?: string | null;
  reused_existing?: boolean;
  retries_used?: number;
  asset?: MediaAsset | null;
  preview_url?: string | null;
  public_https_url?: string | null;
  storage_provider?: string | null;
  storage_key?: string | null;
  public_upload_status?: string | null;
  public_uploaded_at?: string | null;
  last_sync_error?: string | null;
  dimensions: {
    width: number;
    height: number;
    aspect_ratio: string;
    format: string;
    file_size_bytes?: number;
    validated?: boolean;
  };
  prompt: string;
  visual_style: string;
  message: string;
}

export interface PostImageStatusResponse {
  post_id: string;
  platform: string;
  status: string;
  job_id?: string | null;
  job_status?: string | null;
  provider?: string | null;
  model?: string | null;
  error_code?: string | null;
  preview_url?: string | null;
  public_https_url?: string | null;
  storage_provider?: string | null;
  storage_key?: string | null;
  public_upload_status?: string | null;
  public_uploaded_at?: string | null;
  last_sync_error?: string | null;
  platform_ready_for_auto_publish: boolean;
  dimensions: {
    width?: number;
    height?: number;
    aspect_ratio?: string;
    format?: string;
    file_size_bytes?: number;
    validated?: boolean;
  };
  prompt?: string | null;
  message?: string | null;
  media_urls: string[];
}

export interface ChatMessage {
  id: string;
  session_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  intent?: string | null;
  structured_payload?: Record<string, unknown> | null;
  created_at: string;
}

export interface ChatSession {
  id: string;
  title: string;
  strategy_id?: string | null;
  brand_name?: string | null;
  context_json?: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
}

export interface ChatSessionDetail extends ChatSession {
  messages: ChatMessage[];
}

export interface ChatTimings {
  intent?: string;
  backend_ms?: number;
  ai_ms?: number;
  first_token_ms?: number | null;
}

export interface ChatTurnResponse {
  session: ChatSession;
  user_message: ChatMessage;
  assistant_message: ChatMessage;
  timings?: ChatTimings | null;
}

export interface PostImproveResponse {
  post_id: string;
  headline?: string | null;
  content: string;
  hashtags: string[];
  call_to_action?: string | null;
  summary: string;
  used_ai: boolean;
  applied: boolean;
}

