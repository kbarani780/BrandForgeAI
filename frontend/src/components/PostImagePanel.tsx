"use client";

import { useEffect, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Edit3,
  FolderOpen,
  Image as ImageIcon,
  Loader2,
  Maximize2,
  RefreshCw,
  RotateCcw,
  Sparkles,
  Trash2,
  Upload,
  Wand2,
  X,
} from "lucide-react";
import { CopyButton } from "@/components/CopyButton";
import {
  generatePostImage,
  getPostImageStatus,
  removePostImage,
  resolveMediaPreviewUrl,
  syncMediaAssetToPublic,
} from "@/lib/api";
import { formatVisualPromptForCopy } from "@/lib/clipboard";
import { MediaProviderStatus, PostImageStatusResponse } from "@/types";

export interface PostImagePanelProps {
  postId: string;
  platform: string;
  headline?: string | null;
  postStatus?: string;
  mediaUrls?: string[];
  imageMetadata?: Record<string, unknown> | null;
  mediaStatus?: MediaProviderStatus | null;
  onUploadClick?: (postId: string) => void;
  onChooseLibraryClick?: (postId: string) => void;
  onPostImageUpdated?: (postId: string, updated: PostImageStatusResponse) => void;
  onError?: (message: string) => void;
  onCopyError?: (message: string, fallbackText: string) => void;
}

export function PostImagePanel({
  postId,
  platform,
  headline,
  postStatus,
  mediaUrls = [],
  imageMetadata,
  mediaStatus,
  onUploadClick,
  onChooseLibraryClick,
  onPostImageUpdated,
  onError,
  onCopyError,
}: PostImagePanelProps) {
  const [liveState, setLiveState] = useState<PostImageStatusResponse | null>(null);
  const [busyAction, setBusyAction] = useState<"generate" | "regenerate" | "modify" | "variation" | "remove" | "sync" | null>(null);
  const [editingPromptOpen, setEditingPromptOpen] = useState(false);
  const [imgError, setImgError] = useState(false);
  const [promptDraft, setPromptDraft] = useState("");
  const [modificationInput, setModificationInput] = useState("");
  const [aspectVariant, setAspectVariant] = useState<string>("");
  const [previewOpen, setPreviewOpen] = useState(false);

  const meta = (imageMetadata || {}) as Record<string, unknown>;
  const currentUrls = liveState ? liveState.media_urls : mediaUrls;
  const firstImage = currentUrls[0] || liveState?.preview_url || "";
  const status = (liveState?.status || String(meta.status || (firstImage ? "attached" : "unavailable"))).toLowerCase();
  const jobStatus = (liveState?.job_status || String(meta.job_status || "")).toLowerCase();
  const isInFlight = status === "pending" || status === "processing" || jobStatus === "pending" || jobStatus === "processing";
  const provider = liveState?.provider || String(meta.provider || mediaStatus?.provider || "none");
  const model = liveState?.model || (typeof meta.model === "string" ? meta.model : mediaStatus?.model);
  const dims = (liveState?.dimensions || (meta.dimensions as Record<string, unknown> | undefined) || {}) as Record<string, unknown>;
  const statusMessage = liveState?.message || (typeof meta.message === "string" ? meta.message : "");
  const visualPrompt = formatVisualPromptForCopy(liveState?.prompt || meta);
  const isPublished = (postStatus || "").toLowerCase() === "published";
  const providerConfigured = Boolean(mediaStatus?.configured);
  const isAutoReady = Boolean(
    liveState?.platform_ready_for_auto_publish ?? meta.platform_ready_for_auto_publish
  );
  const hostingStatus = (
    liveState?.public_upload_status ||
    (typeof meta.public_upload_status === "string" ? meta.public_upload_status : "") ||
    (isAutoReady ? "public_ready" : firstImage ? "local_only" : "")
  ).toLowerCase();
  const hostingError =
    liveState?.last_sync_error ||
    (typeof meta.last_sync_error === "string" ? meta.last_sync_error : "");
  const isMetaPlatform = platform.toLowerCase() === "instagram" || platform.toLowerCase() === "facebook";
  const isPostApproved = (postStatus || "").toLowerCase() === "approved" || (postStatus || "").toLowerCase() === "scheduled";
  const assetId = typeof meta.asset_id === "string" ? meta.asset_id : null;
  const storageConfigured = Boolean(mediaStatus?.storage_configured);

  const handleSyncToPublic = async () => {
    if (!assetId || busyAction || isPublished) return;
    setBusyAction("sync");
    try {
      const synced = await syncMediaAssetToPublic(assetId);
      const refreshed = await getPostImageStatus(postId);
      const mapped: PostImageStatusResponse = {
        ...refreshed,
        public_https_url: synced.public_https_url || refreshed.public_https_url,
        public_upload_status: synced.public_upload_status || refreshed.public_upload_status,
        last_sync_error: synced.last_sync_error || refreshed.last_sync_error,
      };
      setLiveState(mapped);
      onPostImageUpdated?.(postId, mapped);
    } catch (err) {
      onError?.(err instanceof Error ? err.message : "Failed to upload image to Get Pronto.");
    } finally {
      setBusyAction(null);
    }
  };

  // Sync liveState reset when parent post metadata updates externally (e.g. upload or library attach)
  const parentPrimaryUrl = mediaUrls?.[0] || "";
  const parentMetaStatus = meta.status;
  const parentMetaJobId = meta.job_id;
  useEffect(() => {
    setLiveState(null);
  }, [postId, parentPrimaryUrl, parentMetaStatus, parentMetaJobId]);

  // Poll background image generation job while pending or processing
  useEffect(() => {
    if (!isInFlight || !postId) return;
    let cancelled = false;
    const timer = setInterval(async () => {
      try {
        const res = await getPostImageStatus(postId);
        if (cancelled) return;
        setLiveState(res);
        const settled =
          res.job_status !== "pending" &&
          res.job_status !== "processing" &&
          res.status !== "pending" &&
          res.status !== "processing";
        if (settled) {
          onPostImageUpdated?.(postId, res);
        }
      } catch {
        // transient polling failure; next interval retries cleanly
      }
    }, 2000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [isInFlight, postId, onPostImageUpdated]);

  const handleGenerate = async (
    forceRegenerate: boolean,
    options?: {
      action?: "generate" | "regenerate" | "modify" | "variation";
      promptOverride?: string;
      modificationRequest?: string;
      variant?: string;
    }
  ) => {
    if (busyAction || isPublished) return;
    const actionName = options?.action || (forceRegenerate ? "regenerate" : "generate");
    setBusyAction(actionName);
    try {
      const res = await generatePostImage(postId, {
        force_regenerate: forceRegenerate,
        prompt_override: options?.promptOverride || undefined,
        modification_request: options?.modificationRequest || undefined,
        aspect_variant: options?.variant || aspectVariant || undefined,
        async_mode: false,
      });
      const mapped: PostImageStatusResponse = {
        post_id: postId,
        platform,
        status: res.status,
        job_id: res.job_id,
        job_status: res.job_status,
        provider: res.provider,
        model: res.model,
        error_code: res.error_code,
        preview_url: res.preview_url,
        public_https_url: res.public_https_url,
        platform_ready_for_auto_publish: Boolean(res.public_https_url && res.dimensions?.validated),
        dimensions: res.dimensions,
        prompt: res.prompt,
        message: res.message,
        media_urls: res.preview_url ? [res.public_https_url || res.preview_url] : currentUrls,
      };
      setLiveState(mapped);
      onPostImageUpdated?.(postId, mapped);
      if (res.status === "generated") {
        setEditingPromptOpen(false);
        setModificationInput("");
      } else if (res.message) {
        onError?.(res.message);
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Image generation request failed.";
      onError?.(msg);
    } finally {
      setBusyAction(null);
    }
  };

  const handleRemove = async () => {
    if (busyAction || isPublished) return;
    setBusyAction("remove");
    try {
      const res = await removePostImage(postId);
      setLiveState(res);
      onPostImageUpdated?.(postId, res);
    } catch (err) {
      onError?.(err instanceof Error ? err.message : "Could not remove image.");
    } finally {
      setBusyAction(null);
    }
  };

  const dimLabel =
    dims.width && dims.height
      ? `${String(dims.width)}x${String(dims.height)}${dims.format ? ` · ${String(dims.format).toUpperCase()}` : ""}`
      : null;

  return (
    <div className="space-y-2 pt-1">
      {/* Status Banner */}
      {isInFlight ? (
        <div className="p-2.5 rounded-lg bg-brand-500/10 border border-brand-500/30 text-brand-700 dark:text-brand-300 text-[11px] flex items-center gap-2">
          <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
          <span>{statusMessage || "Generating AI visual creative..."}</span>
        </div>
      ) : firstImage ? (
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center justify-between gap-1.5">
            <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-emerald-700 dark:text-emerald-300">
              <CheckCircle2 className="w-3 h-3" />
              {status === "generated" ? "Branded card generated" : "Image Attached"}
            </span>
            <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
              {dimLabel && (
                <span className="px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 font-mono">
                  {dimLabel}
                </span>
              )}
              {isMetaPlatform && (
                <>
                  {hostingStatus === "uploading" ? (
                    <span className="px-2 py-0.5 rounded font-medium bg-sky-500/10 text-sky-700 dark:text-sky-300 inline-flex items-center gap-1">
                      <Loader2 className="w-2.5 h-2.5 animate-spin" />
                      Uploading
                    </span>
                  ) : hostingStatus === "pending" ? (
                    <span className="px-2 py-0.5 rounded font-medium bg-amber-500/10 text-amber-700 dark:text-amber-300">
                      Upload Pending
                    </span>
                  ) : hostingStatus === "failed" ? (
                    <span className="px-2 py-0.5 rounded font-medium bg-rose-500/10 text-rose-700 dark:text-rose-300">
                      Upload Failed
                    </span>
                  ) : isAutoReady || hostingStatus === "public_ready" ? (
                    <>
                      <span className="px-2 py-0.5 rounded font-medium bg-emerald-500/10 text-emerald-700 dark:text-emerald-300">
                        Public Image Ready
                      </span>
                      {isPostApproved && isAutoReady && (
                        <span className="px-2 py-0.5 rounded font-semibold bg-emerald-600/15 text-emerald-700 dark:text-emerald-200 border border-emerald-500/30">
                          Ready to publish
                        </span>
                      )}
                    </>
                  ) : (
                    <span className="px-2 py-0.5 rounded font-medium bg-amber-500/10 text-amber-700 dark:text-amber-300">
                      Local Only
                    </span>
                  )}
                </>
              )}
            </div>
          </div>
          <div className="relative inline-block group">
            {imgError ? (
              <div className="p-3 rounded-lg border border-dashed border-slate-300 dark:border-slate-700 text-[11px] text-slate-500 flex items-center gap-2">
                <ImageIcon className="w-4 h-4 shrink-0" />
                <span>Preview unavailable on disk. Click Regenerate or Upload to attach a fresh image.</span>
              </div>
            ) : (
              <>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={resolveMediaPreviewUrl(firstImage)}
                  alt={headline || `${platform} post visual`}
                  onError={() => setImgError(true)}
                  onLoad={() => setImgError(false)}
                  onClick={() => setPreviewOpen(true)}
                  className="max-h-56 w-auto rounded-lg border border-slate-200 dark:border-slate-700 object-cover cursor-zoom-in"
                />
              </>
            )}
            <button
              type="button"
              onClick={() => setPreviewOpen(true)}
              title="Preview full image"
              className="absolute bottom-2 right-2 p-1.5 rounded-md bg-black/70 text-white opacity-80 hover:opacity-100 transition-opacity"
            >
              <Maximize2 className="w-3.5 h-3.5" />
            </button>
          </div>
          {isMetaPlatform && !isAutoReady && !isPublished && (
            <div className="p-2 rounded-lg bg-amber-500/10 border border-amber-500/30 text-amber-700 dark:text-amber-300 text-[11px] flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-start gap-2 flex-1 min-w-[200px]">
                <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                <span>
                  {hostingStatus === "failed"
                    ? `Upload failed: ${hostingError || "Check Get Pronto configuration and retry upload."}`
                    : `Auto-publishing to ${platform} is blocked until a publicly accessible HTTPS image URL is ready. Configure Get Pronto (MEDIA_STORAGE_PROVIDER=getpronto) or MEDIA_PUBLIC_BASE_URL, or attach a public HTTPS image URL.`}
                </span>
              </div>
              {assetId && storageConfigured && (
                <button
                  type="button"
                  disabled={busyAction !== null}
                  onClick={handleSyncToPublic}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-brand-600 hover:bg-brand-500 text-white text-[11px] font-semibold disabled:opacity-50"
                >
                  {busyAction === "sync" ? (
                    <Loader2 className="w-3 h-3 animate-spin" />
                  ) : (
                    <Upload className="w-3 h-3" />
                  )}
                  {hostingStatus === "failed" ? "Retry Upload" : "Upload to Get Pronto"}
                </button>
              )}
            </div>
          )}
        </div>
      ) : status === "failed" || status === "error" ? (
        <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-700 dark:text-rose-300 text-[11px] flex items-start gap-2">
          <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
          <span>{statusMessage || "Image generation failed. Retry or upload an image manually."}</span>
        </div>
      ) : (
        <div className="text-[11px] text-amber-700 dark:text-amber-300 bg-amber-500/10 border border-amber-500/20 rounded-lg px-2.5 py-1.5 flex items-center gap-1.5">
          <ImageIcon className="w-3.5 h-3.5 shrink-0" />
          <span>
            {statusMessage ||
              (providerConfigured
                ? `No image attached yet — generate a branded card, upload an image, or pick from Content Library.`
                : "No image attached (image generation is turned off — upload or select from Content Library).")}
          </span>
        </div>
      )}

      {/* Visual Prompt Preview + Edit + Copy */}
      {(visualPrompt || (!isPublished && providerConfigured)) && (
        <div className="p-2.5 rounded-lg bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700/70 space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
              Visual Prompt
            </span>
            <div className="flex items-center gap-1.5">
              {!isPublished && providerConfigured && !isInFlight && (
                <button
                  type="button"
                  onClick={() => {
                    if (!editingPromptOpen) {
                      setPromptDraft(visualPrompt || "");
                    }
                    setEditingPromptOpen((prev) => !prev);
                  }}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-200/70 dark:bg-slate-700/70 hover:bg-slate-200 dark:hover:bg-slate-700 text-[10px] font-medium text-slate-700 dark:text-slate-200"
                >
                  <Edit3 className="w-2.5 h-2.5" />
                  {editingPromptOpen ? "Cancel Edit" : "Edit Prompt"}
                </button>
              )}
              {visualPrompt && (
                <CopyButton
                  variant="card"
                  text={visualPrompt}
                  label="Copy Prompt"
                  ariaLabel="Copy visual concept prompt"
                  tooltip="Copy visual concept prompt"
                  onCopyError={onCopyError}
                />
              )}
            </div>
          </div>

          {editingPromptOpen ? (
            <div className="space-y-2 pt-1">
              <textarea
                rows={3}
                value={promptDraft}
                onChange={(e) => setPromptDraft(e.target.value)}
                placeholder="Edit the image generation prompt..."
                className="w-full rounded-md border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-900 px-2.5 py-1.5 text-[11px] text-slate-800 dark:text-slate-100 focus:outline-none focus:border-brand-500"
              />
              <div className="flex flex-wrap items-center justify-between gap-2">
                <select
                  value={aspectVariant}
                  onChange={(e) => setAspectVariant(e.target.value)}
                  className="rounded border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-900 px-2 py-1 text-[10px] text-slate-700 dark:text-slate-200"
                >
                  <option value="">Default Aspect Ratio</option>
                  {platform.toLowerCase() === "instagram" ? (
                    <>
                      <option value="square">1:1 Square (1024x1024)</option>
                      <option value="portrait">4:5 Portrait (1024x1280)</option>
                    </>
                  ) : (
                    <>
                      <option value="landscape">3:2 Landscape (1536x1024)</option>
                      <option value="square">1:1 Square (1024x1024)</option>
                    </>
                  )}
                </select>
                <button
                  type="button"
                  disabled={busyAction !== null || !promptDraft.trim()}
                  onClick={() =>
                    handleGenerate(true, {
                      action: "regenerate",
                      promptOverride: promptDraft.trim(),
                      variant: aspectVariant || undefined,
                    })
                  }
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-brand-600 hover:bg-brand-500 text-white text-[11px] font-semibold disabled:opacity-50"
                >
                  {busyAction === "regenerate" ? (
                    <Loader2 className="w-3 h-3 animate-spin" />
                  ) : (
                    <Sparkles className="w-3 h-3" />
                  )}
                  Regenerate with Prompt
                </button>
              </div>
            </div>
          ) : (
            visualPrompt && (
              <p className="text-[11px] text-slate-600 dark:text-slate-300 whitespace-pre-line">
                {visualPrompt}
              </p>
            )
          )}
        </div>
      )}

      {/* Specific Image Modification Input */}
      {!isPublished && providerConfigured && firstImage && !isInFlight && (
        <div className="flex flex-wrap items-center gap-1.5">
          <input
            type="text"
            value={modificationInput}
            onChange={(e) => setModificationInput(e.target.value)}
            placeholder="Request image modification (e.g. warmer lighting, cleaner background)..."
            className="flex-1 min-w-[180px] rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-1 text-[11px] text-slate-800 dark:text-slate-100 focus:outline-none focus:border-brand-500"
          />
          <button
            type="button"
            disabled={busyAction !== null || !modificationInput.trim()}
            onClick={() =>
              handleGenerate(true, {
                action: "modify",
                modificationRequest: modificationInput.trim(),
              })
            }
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-purple-400/50 bg-purple-500/10 text-purple-700 dark:text-purple-300 hover:bg-purple-500/20 text-[11px] font-semibold disabled:opacity-50"
          >
            {busyAction === "modify" ? (
              <Loader2 className="w-3 h-3 animate-spin" />
            ) : (
              <Wand2 className="w-3 h-3" />
            )}
            Modify Image
          </button>
        </div>
      )}

      {/* Image Management Actions */}
      {!isPublished && (
        <div className="flex flex-wrap items-center gap-1.5">
          {providerConfigured && !firstImage && !isInFlight && (
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={() => handleGenerate(false)}
              title={`Draws one branded card image for this post`}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-brand-600 hover:bg-brand-500 text-white text-[11px] font-semibold disabled:opacity-50"
            >
              {busyAction === "generate" ? (
                <Loader2 className="w-3 h-3 animate-spin" />
              ) : status === "failed" || status === "error" ? (
                <RotateCcw className="w-3 h-3" />
              ) : (
                <Sparkles className="w-3 h-3" />
              )}
              {status === "failed" || status === "error" ? "Retry Generation" : "Generate Image"}
            </button>
          )}

          {providerConfigured && firstImage && !isInFlight && (
            <>
              <button
                type="button"
                disabled={busyAction !== null}
                onClick={() => handleGenerate(true, { action: "regenerate" })}
                title={`Replaces current image with a newly drawn branded card`}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-brand-300 bg-brand-50/70 text-brand-700 hover:bg-brand-100 dark:border-brand-500/40 dark:bg-brand-500/10 dark:text-brand-300 dark:hover:bg-brand-500/20 text-[11px] font-semibold disabled:opacity-50"
              >
                {busyAction === "regenerate" ? (
                  <Loader2 className="w-3 h-3 animate-spin" />
                ) : (
                  <RefreshCw className="w-3 h-3" />
                )}
                Regenerate
              </button>
              <button
                type="button"
                disabled={busyAction !== null}
                onClick={() =>
                  handleGenerate(true, {
                    action: "variation",
                    variant: platform.toLowerCase() === "instagram" ? "portrait" : "square",
                  })
                }
                title="Create an alternative aspect ratio variation"
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 text-[11px] font-medium disabled:opacity-50"
              >
                {busyAction === "variation" ? (
                  <Loader2 className="w-3 h-3 animate-spin" />
                ) : (
                  <Sparkles className="w-3 h-3" />
                )}
                {platform.toLowerCase() === "instagram" ? "4:5 Variation" : "1:1 Variation"}
              </button>
            </>
          )}

          {onUploadClick && (
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={() => onUploadClick(postId)}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 text-[11px] font-medium"
            >
              <Upload className="w-3 h-3" />
              {firstImage ? "Replace Image" : "Upload Image"}
            </button>
          )}

          {onChooseLibraryClick && (
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={() => onChooseLibraryClick(postId)}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 text-[11px] font-medium"
            >
              <FolderOpen className="w-3 h-3" />
              Library
            </button>
          )}

          {firstImage && (
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={handleRemove}
              title="Detach image from this draft (keeps post text)"
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-rose-300/70 text-rose-700 hover:bg-rose-50 dark:border-rose-500/30 dark:text-rose-300 dark:hover:bg-rose-500/10 text-[11px] font-medium disabled:opacity-50"
            >
              {busyAction === "remove" ? (
                <Loader2 className="w-3 h-3 animate-spin" />
              ) : (
                <Trash2 className="w-3 h-3" />
              )}
              Remove
            </button>
          )}
        </div>
      )}

      {/* Full-Size Image Preview Lightbox */}
      {previewOpen && firstImage && (
        <div
          className="fixed inset-0 z-[70] bg-black/85 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setPreviewOpen(false)}
        >
          <div
            className="relative max-w-4xl max-h-[90vh] flex flex-col items-center gap-3"
            onClick={(e) => e.stopPropagation()}
          >
            <button
              type="button"
              onClick={() => setPreviewOpen(false)}
              className="self-end p-2 rounded-full bg-slate-900/90 text-white hover:bg-slate-800"
              aria-label="Close image preview"
            >
              <X className="w-4 h-4" />
            </button>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={resolveMediaPreviewUrl(firstImage)}
              alt={headline || `${platform} post visual preview`}
              className="max-h-[78vh] w-auto rounded-xl border border-slate-700 object-contain shadow-2xl"
            />
            {dimLabel && (
              <span className="text-xs text-slate-300 font-mono">
                {platform.toUpperCase()} · {dimLabel}
              </span>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
