"use client";

import { useEffect, useState, useCallback, useMemo, useRef } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Calendar as CalendarIcon,
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Copy,
  Edit2,
  ExternalLink,
  Filter,
  Grid,
  Info,
  List as ListIcon,
  Loader2,
  MessageSquare,
  PlusCircle,
  Radio,
  RefreshCw,
  RotateCcw,
  Send,
  Sparkles,
  Tag,
  Trash2,
  X,
  XCircle,
  Zap,
} from "lucide-react";
import { Header } from "@/components/Header";
import { PostImagePanel } from "@/components/PostImagePanel";
import {
  approveScheduledPost,
  attachMediaToPost,
  confirmManualPublish,
  createScheduledPost,
  deleteScheduledPost,
  getLinkedInStatus,
  getMediaProviderStatus,
  improvePostContent,
  listMediaAssets,
  listScheduledPosts,
  prepareManualPublish,
  publishScheduledPost,
  rejectScheduledPost,
  resolveMediaPreviewUrl,
  retryFailedPost,
  schedulePost,
  updateScheduledPost,
  uploadMediaAsset,
} from "@/lib/api";
import { MediaAsset, MediaProviderStatus, PostImageStatusResponse, ScheduledPost } from "@/types";

type ViewMode = "month" | "week" | "list";

const IST_TIMEZONE = "Asia/Kolkata";

function formatISTDateTime(utcIsoString: string | Date | null | undefined): string {
  if (!utcIsoString) return "Not scheduled";
  const d = typeof utcIsoString === "string" ? new Date(utcIsoString) : utcIsoString;
  return d.toLocaleString("en-IN", {
    timeZone: IST_TIMEZONE,
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  });
}

function formatISTTime(utcIsoString: string | Date | null | undefined): string {
  if (!utcIsoString) return "Draft";
  const d = typeof utcIsoString === "string" ? new Date(utcIsoString) : utcIsoString;
  return d.toLocaleTimeString("en-IN", {
    timeZone: IST_TIMEZONE,
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  });
}

function getISTDateKey(utcIsoString: string | Date | null | undefined): string {
  if (!utcIsoString) return "";
  const d = typeof utcIsoString === "string" ? new Date(utcIsoString) : utcIsoString;
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: IST_TIMEZONE,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(d);
  const map = Object.fromEntries(parts.map((p) => [p.type, p.value]));
  return `${map.year}-${map.month}-${map.day}`;
}

function toISTInputDatetime(utcIsoString: string | Date | null | undefined): string {
  if (!utcIsoString) return "";
  const d = typeof utcIsoString === "string" ? new Date(utcIsoString) : utcIsoString;
  if (Number.isNaN(d.getTime())) return "";
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: IST_TIMEZONE,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(d);
  const map = Object.fromEntries(parts.map((p) => [p.type, p.value]));
  return `${map.year}-${map.month}-${map.day}T${map.hour}:${map.minute}`;
}

function parseISTInputToISO(localStr: string | null | undefined): string | null {
  if (!localStr || !localStr.trim()) return null;
  const trimmed = localStr.trim();
  const isoWithOffset = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?$/.test(trimmed)
    ? `${trimmed.length === 16 ? `${trimmed}:00` : trimmed}+05:30`
    : trimmed;
  const parsed = new Date(isoWithOffset);
  if (Number.isNaN(parsed.getTime())) return null;
  return parsed.toISOString();
}

export default function CalendarPage() {
  const [posts, setPosts] = useState<ScheduledPost[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notification, setNotification] = useState<string | null>(null);

  // View state
  const [viewMode, setViewMode] = useState<ViewMode>("month");
  const [currentDate, setCurrentDate] = useState<Date>(() => new Date());

  // Filters
  const [platformFilter, setPlatformFilter] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<string>("all");

  // Post Actions State
  const [actionLoadingId, setActionLoadingId] = useState<string | null>(null);

  // Detail Modal / Drawer
  const [selectedPost, setSelectedPost] = useState<ScheduledPost | null>(null);

  // Rejection Modal
  const [rejectingPost, setRejectingPost] = useState<ScheduledPost | null>(null);
  const [rejectionReason, setRejectionReason] = useState("");

  // Reschedule Modal
  const [reschedulingPost, setReschedulingPost] = useState<ScheduledPost | null>(null);
  const [newScheduleDateTime, setNewScheduleDateTime] = useState("");
  const [rescheduleSaving, setRescheduleSaving] = useState(false);
  const [rescheduleError, setRescheduleError] = useState<string | null>(null);

  // Create / Edit Modal
  const [isEditorOpen, setIsEditorOpen] = useState(false);
  const [editingPost, setEditingPost] = useState<Partial<ScheduledPost> | null>(null);
  const [editorOriginalStatus, setEditorOriginalStatus] = useState<string | null>(null);
  const [editorSaving, setEditorSaving] = useState(false);
  const [editorError, setEditorError] = useState<string | null>(null);
  const [improveFocus, setImproveFocus] = useState<"all" | "grammar" | "clarity" | "engagement" | "brand_voice">("all");
  const [improvingContent, setImprovingContent] = useState(false);
  const [improveSummary, setImproveSummary] = useState<string | null>(null);

  // Manual Publishing Confirmation Modal
  const [manualConfirmPost, setManualConfirmPost] = useState<ScheduledPost | null>(null);
  const [manualPostUrl, setManualPostUrl] = useState("");
  const [manualPublishedBy, setManualPublishedBy] = useState("Self");
  const [manualPublishing, setManualPublishing] = useState(false);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [linkedinManualMode, setLinkedinManualMode] = useState(true);
  const [mediaStatus, setMediaStatus] = useState<MediaProviderStatus | null>(null);
  const [calendarLibraryPostId, setCalendarLibraryPostId] = useState<string | null>(null);
  const [calendarLibraryAssets, setCalendarLibraryAssets] = useState<MediaAsset[]>([]);
  const calendarImageUploadRef = useRef<HTMLInputElement | null>(null);
  const [calendarUploadTargetPostId, setCalendarUploadTargetPostId] = useState<string | null>(null);

  const isLinkedInManualPost = (post: { platform?: string; publish_mode?: string }) => {
    const plat = (post.platform || "").toLowerCase();
    return plat === "linkedin" && (linkedinManualMode || post.publish_mode === "manual");
  };

  useEffect(() => {
    getLinkedInStatus()
      .then((res) => setLinkedinManualMode(res.manual_mode ?? true))
      .catch(() => setLinkedinManualMode(true));
    getMediaProviderStatus()
      .then((res) => setMediaStatus(res))
      .catch(() => setMediaStatus(null));
  }, []);

  const syncUpdatedPostImage = useCallback((postId: string, updated: PostImageStatusResponse) => {
    const patchPost = (item: ScheduledPost): ScheduledPost => {
      if (item.id !== postId) return item;
      return {
        ...item,
        media_urls: updated.media_urls,
        image_metadata: {
          ...(item.image_metadata || {}),
          status: updated.status,
          job_status: updated.job_status,
          job_id: updated.job_id,
          provider: updated.provider,
          model: updated.model,
          error_code: updated.error_code,
          preview_url: updated.preview_url,
          public_https_url: updated.public_https_url,
          platform_ready_for_auto_publish: updated.platform_ready_for_auto_publish,
          dimensions: updated.dimensions,
          prompt: updated.prompt,
          message: updated.message,
        },
      };
    };
    setPosts((prev) => prev.map(patchPost));
    setSelectedPost((prev) => (prev && prev.id === postId ? patchPost(prev) : prev));
  }, []);

  const handleCalendarImageUpload = async (file: File, postId: string) => {
    try {
      const dataUrl = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ""));
        reader.onerror = () => reject(new Error("Could not read file."));
        reader.readAsDataURL(file);
      });
      const target = posts.find((p) => p.id === postId) || selectedPost;
      const asset = await uploadMediaAsset({
        filename: file.name,
        mime_type: file.type || "image/png",
        data_base64: dataUrl,
        brand_name: target?.brand_name,
        platform_target: target?.platform,
        strategy_id: target?.strategy_id || undefined,
        post_id: postId,
      });
      const chosenUrl = asset.public_https_url || asset.preview_url;
      syncUpdatedPostImage(postId, {
        post_id: postId,
        platform: target?.platform || "instagram",
        status: "attached",
        job_status: "completed",
        provider: asset.provider,
        preview_url: asset.preview_url,
        public_https_url: asset.public_https_url,
        platform_ready_for_auto_publish: Boolean(asset.public_https_url),
        dimensions: {
          width: asset.width || undefined,
          height: asset.height || undefined,
          format: asset.mime_type.split("/")[1],
          validated: Boolean(asset.width && asset.height),
        },
        prompt: asset.prompt,
        message: "Custom image uploaded and attached.",
        media_urls: [chosenUrl],
      });
      setNotification("Image uploaded and attached to post.");
      setTimeout(() => setNotification(null), 3500);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Image upload failed.");
    }
  };

  const openCalendarLibrary = async (postId: string) => {
    setCalendarLibraryPostId(postId);
    try {
      const list = await listMediaAssets();
      setCalendarLibraryAssets(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Content Library.");
    }
  };

  const attachCalendarLibraryAsset = async (assetId: string) => {
    if (!calendarLibraryPostId) return;
    const postId = calendarLibraryPostId;
    try {
      const asset = await attachMediaToPost(assetId, postId);
      setCalendarLibraryPostId(null);
      const chosenUrl = asset.public_https_url || asset.preview_url;
      syncUpdatedPostImage(postId, {
        post_id: postId,
        platform: selectedPost?.platform || "instagram",
        status: "attached",
        job_status: "completed",
        provider: asset.provider,
        preview_url: asset.preview_url,
        public_https_url: asset.public_https_url,
        platform_ready_for_auto_publish: Boolean(asset.public_https_url),
        dimensions: {
          width: asset.width || undefined,
          height: asset.height || undefined,
          format: asset.mime_type.split("/")[1],
          validated: Boolean(asset.width && asset.height),
        },
        prompt: asset.prompt,
        message: "Asset attached from Content Library.",
        media_urls: [chosenUrl],
      });
      setNotification("Image attached from Content Library.");
      setTimeout(() => setNotification(null), 3500);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not attach media asset.");
    }
  };

  const formatPostCopyText = (post: ScheduledPost) => {
    const parts: string[] = [];
    if (post.headline && post.headline.trim()) parts.push(post.headline.trim());
    if (post.content && post.content.trim()) parts.push(post.content.trim());
    if (post.call_to_action && post.call_to_action.trim()) parts.push(post.call_to_action.trim());
    if (post.hashtags && post.hashtags.length > 0) {
      const tags = post.hashtags.map((t) => (t.startsWith("#") ? t : `#${t}`));
      parts.push(tags.join(" "));
    }
    return parts.join("\n\n");
  };

  const handleCopyPostText = async (post: ScheduledPost) => {
    const fullText = formatPostCopyText(post);
    try {
      await prepareManualPublish(post.id);
    } catch {
      // Fall back to client-formatted post text cleanly; never blocks copy.
    }
    if (typeof navigator !== "undefined" && navigator.clipboard) {
      await navigator.clipboard.writeText(fullText);
    }
    setCopiedId(post.id);
    setTimeout(() => setCopiedId(null), 3000);
    setNotification(
      "Post copied to clipboard! Status unchanged — paste into LinkedIn and confirm once published."
    );
    setTimeout(() => setNotification(null), 4000);
  };

  const handleOpenPlatformFeed = (post: ScheduledPost) => {
    const platformUrls: Record<string, string> = {
      linkedin: "https://www.linkedin.com/feed/",
      instagram: "https://www.instagram.com/",
      facebook: "https://www.facebook.com/",
    };
    const targetUrl = platformUrls[post.platform.toLowerCase()] || "https://www.linkedin.com/feed/";
    if (typeof window !== "undefined") {
      window.open(targetUrl, "_blank", "noopener,noreferrer");
    }
    setNotification(
      `Opened ${post.platform} in a new tab. Click "I Have Published This Post" once it is live.`
    );
    setTimeout(() => setNotification(null), 4000);
  };

  const handleOpenManualConfirm = (post: ScheduledPost) => {
    setManualConfirmPost(post);
    setManualPostUrl("");
    setManualPublishedBy("Self");
  };

  const handleManualPrepAndOpen = (post: ScheduledPost) => {
    const fullText = formatPostCopyText(post);
    if (typeof navigator !== "undefined" && navigator.clipboard) {
      navigator.clipboard.writeText(fullText);
    }
    setCopiedId(post.id);
    setTimeout(() => setCopiedId(null), 3000);

    const platformUrls: Record<string, string> = {
      linkedin: "https://www.linkedin.com/feed/",
      instagram: "https://www.instagram.com/",
      facebook: "https://www.facebook.com/",
    };
    const targetUrl = platformUrls[post.platform.toLowerCase()] || "https://www.linkedin.com/feed/";
    if (typeof window !== "undefined") {
      window.open(targetUrl, "_blank", "noopener,noreferrer");
    }

    // Open confirmation modal — note: copying content never changes status to published
    setManualConfirmPost(post);
    setManualPostUrl("");
    setManualPublishedBy("Self");
    setNotification(`Caption & hashtags copied! ${post.platform} opened in a new tab.`);
    setTimeout(() => setNotification(null), 4000);
  };

  const handleConfirmManualPublishSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!manualConfirmPost) return;
    setManualPublishing(true);
    try {
      const published = await confirmManualPublish(manualConfirmPost.id, {
        confirm_published: true,
        platform_post_url: manualPostUrl.trim() || undefined,
        published_by: manualPublishedBy.trim() || "Self",
      });
      setPosts((prev) => prev.map((p) => (p.id === published.id ? published : p)));
      if (selectedPost?.id === published.id) setSelectedPost(published);
      setManualConfirmPost(null);
      setManualPostUrl("");
      setNotification("Manual publication successfully recorded!");
      setTimeout(() => setNotification(null), 3500);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to record manual publication.");
    } finally {
      setManualPublishing(false);
    }
  };

  const loadPosts = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listScheduledPosts({
        platform: platformFilter === "all" ? undefined : platformFilter,
        status: statusFilter === "all" ? undefined : statusFilter,
      });
      setPosts(data);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to load scheduled posts.");
    } finally {
      setLoading(false);
    }
  }, [platformFilter, statusFilter]);

  useEffect(() => {
    loadPosts();
  }, [loadPosts]);

  // Handle post approval
  const handleApprove = async (post: ScheduledPost) => {
    setActionLoadingId(post.id);
    try {
      const updated = await approveScheduledPost(post.id, "Content Lead");
      setPosts((prev) => prev.map((p) => (p.id === post.id ? updated : p)));
      if (selectedPost?.id === post.id) setSelectedPost(updated);
      setNotification(`Post for ${post.platform} approved and scheduled.`);
      setTimeout(() => setNotification(null), 3000);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to approve post.");
    } finally {
      setActionLoadingId(null);
    }
  };

  // Handle post rejection
  const handleConfirmReject = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!rejectingPost || !rejectionReason.trim()) return;
    setActionLoadingId(rejectingPost.id);
    try {
      const updated = await rejectScheduledPost(rejectingPost.id, rejectionReason.trim());
      setPosts((prev) => prev.map((p) => (p.id === rejectingPost.id ? updated : p)));
      if (selectedPost?.id === rejectingPost.id) setSelectedPost(updated);
      setRejectingPost(null);
      setRejectionReason("");
      setNotification(`Post marked as rejected.`);
      setTimeout(() => setNotification(null), 3000);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to reject post.");
    } finally {
      setActionLoadingId(null);
    }
  };

  // Handle live publishing
  const handlePublish = async (post: ScheduledPost) => {
    setActionLoadingId(post.id);
    try {
      const published = await publishScheduledPost(post.id);
      setPosts((prev) => prev.map((p) => (p.id === post.id ? published : p)));
      if (selectedPost?.id === post.id) setSelectedPost(published);
      setNotification(`Post published successfully to ${post.platform}!`);
      setTimeout(() => setNotification(null), 3000);
    } catch (err: unknown) {
      setError(
        err instanceof Error
          ? err.message
          : "Failed to publish post. Ensure social account is connected in Integrations."
      );
    } finally {
      setActionLoadingId(null);
    }
  };

  // Handle retry of failed post
  const handleRetry = async (post: ScheduledPost) => {
    setActionLoadingId(post.id);
    try {
      const retried = await retryFailedPost(post.id);
      setPosts((prev) => prev.map((p) => (p.id === post.id ? retried : p)));
      if (selectedPost?.id === post.id) setSelectedPost(retried);
      setNotification(`Failed post reset to scheduled state.`);
      setTimeout(() => setNotification(null), 3000);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to retry post.");
    } finally {
      setActionLoadingId(null);
    }
  };

  // Handle post reschedule
  const openRescheduleModal = (post: ScheduledPost) => {
    setRescheduleError(null);
    setReschedulingPost(post);
    const defaultDt = post.scheduled_time
      ? toISTInputDatetime(post.scheduled_time)
      : toISTInputDatetime(new Date(Date.now() + 60 * 60 * 1000));
    setNewScheduleDateTime(defaultDt);
  };

  const handleSaveReschedule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reschedulingPost || rescheduleSaving) return;
    setRescheduleError(null);

    const parsedIso = parseISTInputToISO(newScheduleDateTime);
    if (!parsedIso) {
      setRescheduleError("Please select a valid date and time.");
      return;
    }
    if (new Date(parsedIso).getTime() < Date.now() - 120_000) {
      setRescheduleError("Scheduled time must be in the future (Asia/Kolkata).");
      return;
    }

    setRescheduleSaving(true);
    try {
      const updated = await schedulePost(reschedulingPost.id, newScheduleDateTime, IST_TIMEZONE);
      setPosts((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
      if (selectedPost?.id === updated.id) setSelectedPost(updated);
      setReschedulingPost(null);
      setNotification(`Post rescheduled to ${formatISTDateTime(updated.scheduled_time)} IST.`);
      setTimeout(() => setNotification(null), 4000);
      loadPosts();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to reschedule post.";
      setRescheduleError(msg);
      setError(msg);
    } finally {
      setRescheduleSaving(false);
    }
  };

  // Handle post deletion
  const handleDelete = async (post: ScheduledPost) => {
    if (!window.confirm("Are you sure you want to delete this post from the calendar?")) return;
    try {
      await deleteScheduledPost(post.id);
      setPosts((prev) => prev.filter((p) => p.id !== post.id));
      if (selectedPost?.id === post.id) setSelectedPost(null);
      setNotification("Post deleted from calendar.");
      setTimeout(() => setNotification(null), 3000);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to delete post.");
    }
  };

  const openNewPostModal = (defaultDate?: Date) => {
    const nextDate = defaultDate ? new Date(defaultDate) : new Date();
    if (!defaultDate) nextDate.setDate(nextDate.getDate() + 1);
    nextDate.setHours(10, 0, 0, 0);

    setEditorError(null);
    setImproveSummary(null);
    setEditorOriginalStatus(null);
    setEditingPost({
      brand_name: "BrandForge AI",
      platform: "linkedin",
      headline: "",
      content: "",
      hashtags: ["#PersonalBranding", "#Growth"],
      call_to_action: "Share your perspective below.",
      scheduled_time: toISTInputDatetime(nextDate),
      publish_mode: linkedinManualMode ? "manual" : "auto",
      status: "scheduled",
      approval_status: "approved",
    });
    setIsEditorOpen(true);
  };

  const openEditModal = (post: ScheduledPost) => {
    setEditorError(null);
    setImproveSummary(null);
    setEditorOriginalStatus(post.status);
    setEditingPost({
      ...post,
      scheduled_time: toISTInputDatetime(post.scheduled_time),
    });
    setIsEditorOpen(true);
  };

  const handleImproveInEditor = async () => {
    if (!editingPost?.id || improvingContent) return;
    setImprovingContent(true);
    setEditorError(null);
    setImproveSummary(null);
    try {
      const improved = await improvePostContent(editingPost.id, {
        focus: improveFocus,
        apply_changes: false,
      });
      setEditingPost((prev) =>
        prev
          ? {
              ...prev,
              headline: improved.headline ?? prev.headline,
              content: improved.content,
              hashtags: improved.hashtags,
              call_to_action: improved.call_to_action ?? prev.call_to_action,
            }
          : prev
      );
      setImproveSummary(improved.summary);
    } catch (err: unknown) {
      setEditorError(err instanceof Error ? err.message : "Failed to improve content with AI.");
    } finally {
      setImprovingContent(false);
    }
  };

  const handleSaveEditor = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingPost || editorSaving) return;
    setEditorError(null);

    const parsedIso = editingPost.scheduled_time
      ? parseISTInputToISO(editingPost.scheduled_time)
      : null;

    if (editingPost.status === "scheduled" && !parsedIso) {
      setEditorError("A scheduled post requires a valid future date and time (Asia/Kolkata).");
      return;
    }
    if (editingPost.status === "scheduled" && parsedIso && new Date(parsedIso).getTime() < Date.now() - 120_000) {
      setEditorError("Scheduled time must be in the future (Asia/Kolkata).");
      return;
    }

    setEditorSaving(true);
    try {
      if (editingPost.id) {
        const updatePayload: Partial<ScheduledPost> = {
          platform: editingPost.platform,
          headline: editingPost.headline || null,
          content: editingPost.content,
          hashtags: editingPost.hashtags || [],
          call_to_action: editingPost.call_to_action || null,
          timezone: IST_TIMEZONE,
          scheduled_time: parsedIso,
          publish_mode: editingPost.publish_mode,
        };
        if (editingPost.status && editingPost.status !== editorOriginalStatus) {
          updatePayload.status = editingPost.status;
        }
        const updated = await updateScheduledPost(editingPost.id, updatePayload);
        setPosts((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
        if (selectedPost?.id === updated.id) setSelectedPost(updated);
        setNotification("Post updated successfully.");
      } else {
        const created = await createScheduledPost({
          brand_name: editingPost.brand_name || "BrandForge AI",
          platform: editingPost.platform || "linkedin",
          headline: editingPost.headline || null,
          content: editingPost.content || "",
          hashtags: editingPost.hashtags || [],
          call_to_action: editingPost.call_to_action || null,
          timezone: IST_TIMEZONE,
          scheduled_time: parsedIso,
          publish_mode: editingPost.publish_mode || "auto",
          status: editingPost.status || "scheduled",
          approval_status: editingPost.approval_status || "approved",
        });
        setPosts((prev) => [created, ...prev]);
        setNotification("New post created successfully.");
      }
      setIsEditorOpen(false);
      setEditingPost(null);
      setTimeout(() => setNotification(null), 3000);
      loadPosts();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to save post.";
      setEditorError(msg);
      setError(msg);
    } finally {
      setEditorSaving(false);
    }
  };

  // Status badge helper supporting all lifecycle + image generation states
  const getStatusBadge = (
    status: string,
    imageMetadata?: Record<string, unknown> | null,
    mediaUrls?: string[] | null
  ) => {
    const imgMeta = (imageMetadata || {}) as Record<string, unknown>;
    const imgStatus = String(imgMeta.status || "").toLowerCase();
    const imgJobStatus = String(imgMeta.job_status || "").toLowerCase();
    const hasImage = Boolean(mediaUrls && mediaUrls.length > 0);
    const isGeneratingImg =
      imgStatus === "pending" ||
      imgStatus === "processing" ||
      imgJobStatus === "pending" ||
      imgJobStatus === "processing";
    const isFailedImg =
      (imgStatus === "failed" || imgStatus === "error" || imgJobStatus === "failed" || imgJobStatus === "error") &&
      !hasImage;

    const imageBadge = isGeneratingImg ? (
      <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-500/10 text-amber-300 border border-amber-500/20 inline-flex items-center gap-1">
        <Loader2 className="w-2.5 h-2.5 animate-spin" />
        Generating Image
      </span>
    ) : isFailedImg ? (
      <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-rose-500/10 text-rose-300 border border-rose-500/20">
        Image Failed
      </span>
    ) : null;

    let mainBadge: JSX.Element;
    switch (status) {
      case "published":
        mainBadge = (
          <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
            Published
          </span>
        );
        break;
      case "publishing":
        mainBadge = (
          <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold bg-purple-500/10 text-purple-400 border border-purple-500/20 inline-flex items-center gap-1">
            <Loader2 className="w-2.5 h-2.5 animate-spin" />
            Publishing
          </span>
        );
        break;
      case "scheduled":
        mainBadge = (
          <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold bg-sky-500/10 text-sky-400 border border-sky-500/20">
            Scheduled
          </span>
        );
        break;
      case "approved":
        mainBadge = (
          <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold bg-blue-500/10 text-blue-400 border border-blue-500/20">
            Approved
          </span>
        );
        break;
      case "pending_approval":
        mainBadge = (
          <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold bg-amber-500/10 text-amber-400 border border-amber-500/20">
            Pending Approval
          </span>
        );
        break;
      case "failed":
        mainBadge = (
          <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold bg-rose-500/10 text-rose-400 border border-rose-500/20">
            Failed
          </span>
        );
        break;
      case "rejected":
        mainBadge = (
          <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold bg-red-500/10 text-red-400 border border-red-500/20">
            Rejected
          </span>
        );
        break;
      default:
        mainBadge = (
          <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold bg-slate-800 text-slate-400 border border-slate-700">
            Draft
          </span>
        );
        break;
    }

    if (!imageBadge) return mainBadge;
    return (
      <span className="inline-flex flex-wrap items-center gap-1.5">
        {mainBadge}
        {imageBadge}
      </span>
    );
  };

  const getStatusDotColor = (status: string) => {
    switch (status) {
      case "published":
        return "bg-emerald-400";
      case "publishing":
        return "bg-purple-400 animate-pulse";
      case "scheduled":
        return "bg-sky-400";
      case "approved":
        return "bg-blue-400";
      case "pending_approval":
        return "bg-amber-400";
      case "failed":
        return "bg-rose-400";
      case "rejected":
        return "bg-red-400";
      default:
        return "bg-slate-500";
    }
  };

  const getPlatformIconColor = (platform: string) => {
    const p = platform.toLowerCase();
    if (p === "linkedin") return "text-sky-400 border-sky-500/30 bg-sky-500/10";
    if (p === "instagram") return "text-pink-400 border-pink-500/30 bg-pink-500/10";
    if (p === "facebook") return "text-indigo-400 border-indigo-500/30 bg-indigo-500/10";
    return "text-teal-400 border-teal-500/30 bg-teal-500/10";
  };

  // Month navigation helpers
  const nextMonth = () => {
    setCurrentDate((prev) => new Date(prev.getFullYear(), prev.getMonth() + 1, 1));
  };

  const prevMonth = () => {
    setCurrentDate((prev) => new Date(prev.getFullYear(), prev.getMonth() - 1, 1));
  };

  const nextWeek = () => {
    setCurrentDate((prev) => new Date(prev.getFullYear(), prev.getMonth(), prev.getDate() + 7));
  };

  const prevWeek = () => {
    setCurrentDate((prev) => new Date(prev.getFullYear(), prev.getMonth(), prev.getDate() - 7));
  };

  const goToToday = () => {
    setCurrentDate(new Date());
  };

  // Calendar Month Matrix Generation
  const calendarDays = useMemo(() => {
    const year = currentDate.getFullYear();
    const month = currentDate.getMonth();

    const firstDayIndex = new Date(year, month, 1).getDay(); // 0 is Sunday
    const daysInCurrentMonth = new Date(year, month + 1, 0).getDate();
    const daysInPrevMonth = new Date(year, month, 0).getDate();

    const days = [];

    // Previous month padding
    for (let i = firstDayIndex - 1; i >= 0; i--) {
      const d = new Date(year, month - 1, daysInPrevMonth - i);
      days.push({
        date: d,
        isCurrentMonth: false,
        dateKey: `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`,
      });
    }

    // Current month days
    for (let i = 1; i <= daysInCurrentMonth; i++) {
      const d = new Date(year, month, i);
      days.push({
        date: d,
        isCurrentMonth: true,
        dateKey: `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`,
      });
    }

    // Next month padding to fill complete weeks (up to 35 or 42 cells)
    const remaining = (7 - (days.length % 7)) % 7;
    for (let i = 1; i <= remaining; i++) {
      const d = new Date(year, month + 1, i);
      days.push({
        date: d,
        isCurrentMonth: false,
        dateKey: `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`,
      });
    }

    return days;
  }, [currentDate]);

  // Week View Days
  const weekDays = useMemo(() => {
    const d = new Date(currentDate);
    const day = d.getDay();
    const startOfWeek = new Date(d);
    startOfWeek.setDate(d.getDate() - day);

    const days = [];
    for (let i = 0; i < 7; i++) {
      const cur = new Date(startOfWeek);
      cur.setDate(startOfWeek.getDate() + i);
      days.push({
        date: cur,
        dateKey: `${cur.getFullYear()}-${String(cur.getMonth() + 1).padStart(2, "0")}-${String(cur.getDate()).padStart(2, "0")}`,
      });
    }
    return days;
  }, [currentDate]);

  // Map posts by date key (YYYY-MM-DD in Asia/Kolkata)
  const postsByDate = useMemo(() => {
    const map = new Map<string, ScheduledPost[]>();
    for (const post of posts) {
      const key = getISTDateKey(post.scheduled_time || post.created_at);
      if (!key) continue;
      const list = map.get(key) || [];
      list.push(post);
      map.set(key, list);
    }
    return map;
  }, [posts]);

  const todayKey = useMemo(() => {
    return getISTDateKey(new Date());
  }, []);

  const monthYearLabel = currentDate.toLocaleDateString("en-US", {
    month: "long",
    year: "numeric",
  });

  return (
    <div className="flex-1 flex flex-col min-h-screen">
      <Header
        title="Content Calendar"
        subtitle="Visual editorial calendar, lifecycle management, and social automation queue"
      />

      <main className="p-4 sm:p-6 lg:p-8 max-w-7xl w-full mx-auto space-y-6">
        {/* Top Notifications */}
        {notification && (
          <div className="p-3.5 rounded-2xl bg-emerald-950/40 border border-emerald-500/30 flex items-center gap-2 text-xs text-emerald-300 animate-in fade-in">
            <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
            <span>{notification}</span>
          </div>
        )}

        {error && (
          <div className="p-3.5 rounded-2xl bg-red-950/40 border border-red-500/30 flex items-center justify-between text-xs text-red-300">
            <div className="flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-red-400 shrink-0" />
              <span>{error}</span>
            </div>
            <button
              onClick={() => setError(null)}
              className="text-red-400 hover:text-red-200 text-xs font-semibold"
            >
              Dismiss
            </button>
          </div>
        )}

        {/* Calendar Controls & Navigation Bar */}
        <div className="p-4 rounded-3xl bg-[#0d1322] border border-slate-800 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-4">
            {/* View switcher & Navigation */}
            <div className="flex items-center gap-3">
              <div className="p-1 rounded-xl bg-slate-900 border border-slate-800 flex items-center gap-1">
                <button
                  onClick={() => setViewMode("month")}
                  className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all ${
                    viewMode === "month"
                      ? "bg-brand-600 text-white shadow-sm"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  <Grid className="w-3.5 h-3.5 inline mr-1.5" />
                  Month
                </button>
                <button
                  onClick={() => setViewMode("week")}
                  className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all ${
                    viewMode === "week"
                      ? "bg-brand-600 text-white shadow-sm"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  <CalendarIcon className="w-3.5 h-3.5 inline mr-1.5" />
                  Week
                </button>
                <button
                  onClick={() => setViewMode("list")}
                  className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all ${
                    viewMode === "list"
                      ? "bg-brand-600 text-white shadow-sm"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  <ListIcon className="w-3.5 h-3.5 inline mr-1.5" />
                  List
                </button>
              </div>

              {/* Month/Week Navigation */}
              <div className="flex items-center gap-1.5 bg-slate-900 border border-slate-800 rounded-xl px-2 py-1">
                <button
                  onClick={viewMode === "week" ? prevWeek : prevMonth}
                  className="p-1 text-slate-400 hover:text-white rounded-lg hover:bg-slate-800 transition-colors"
                  title="Previous"
                >
                  <ChevronLeft className="w-4 h-4" />
                </button>
                <span className="text-xs font-bold text-slate-200 px-2 min-w-[130px] text-center">
                  {monthYearLabel}
                </span>
                <button
                  onClick={viewMode === "week" ? nextWeek : nextMonth}
                  className="p-1 text-slate-400 hover:text-white rounded-lg hover:bg-slate-800 transition-colors"
                  title="Next"
                >
                  <ChevronRight className="w-4 h-4" />
                </button>
              </div>

              <button
                onClick={goToToday}
                className="px-3 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-xs font-medium text-slate-300 hover:text-white transition-colors"
              >
                Today
              </button>
            </div>

            {/* Quick Actions */}
            <div className="flex items-center gap-3">
              <button
                onClick={() => openNewPostModal()}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-gradient-to-r from-brand-600 to-accent-purple text-xs font-semibold text-white shadow-md hover:from-brand-500 hover:to-accent-purple/90 transition-all"
              >
                <PlusCircle className="w-4 h-4" />
                Schedule Post
              </button>

              <button
                onClick={loadPosts}
                disabled={loading}
                className="inline-flex items-center gap-2 px-3 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-xs font-medium text-slate-200 border border-slate-800 transition-colors disabled:opacity-50"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
                Refresh
              </button>
            </div>
          </div>

          {/* Filter Bar */}
          <div className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-slate-800/80 text-xs text-slate-400">
            <div className="flex flex-wrap items-center gap-4">
              <div className="flex items-center gap-2">
                <span className="text-[10px] uppercase font-bold text-slate-500 tracking-wider">
                  Platform:
                </span>
                <select
                  value={platformFilter}
                  onChange={(e) => setPlatformFilter(e.target.value)}
                  className="bg-slate-900 border border-slate-800 rounded-lg px-2.5 py-1 text-xs text-slate-200 focus:outline-none focus:border-brand-500"
                >
                  <option value="all">All Platforms</option>
                  <option value="linkedin">LinkedIn</option>
                  <option value="instagram">Instagram</option>
                  <option value="facebook">Facebook</option>
                </select>
              </div>

              <div className="flex items-center gap-2">
                <span className="text-[10px] uppercase font-bold text-slate-500 tracking-wider">
                  Status:
                </span>
                <select
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  className="bg-slate-900 border border-slate-800 rounded-lg px-2.5 py-1 text-xs text-slate-200 focus:outline-none focus:border-brand-500"
                >
                  <option value="all">All Statuses</option>
                  <option value="pending_approval">Pending Approval</option>
                  <option value="approved">Approved</option>
                  <option value="scheduled">Scheduled</option>
                  <option value="published">Published</option>
                  <option value="failed">Failed</option>
                  <option value="rejected">Rejected</option>
                  <option value="draft">Draft</option>
                </select>
              </div>
            </div>

            {/* Timezone label */}
            <div className="text-[11px] text-slate-500 flex items-center gap-1.5">
              <Clock className="w-3.5 h-3.5 text-brand-400" />
              <span>Timezone: <strong className="text-slate-300">Asia/Kolkata (IST)</strong></span>
            </div>
          </div>
        </div>

        {/* Loading State */}
        {loading && (
          <div className="p-16 rounded-3xl bg-[#0d1322] border border-slate-800 text-center space-y-4">
            <div className="w-10 h-10 border-2 border-brand-500 border-t-transparent rounded-full animate-spin mx-auto" />
            <h3 className="text-sm font-semibold text-slate-200">
              Loading Scheduled Calendar Queue...
            </h3>
          </div>
        )}

        {/* MONTH VIEW */}
        {!loading && viewMode === "month" && (
          <div className="rounded-3xl bg-[#0d1322] border border-slate-800 overflow-x-auto shadow-xl shadow-black/20">
            <div className="min-w-[700px]">
              {/* Weekday headers */}
              <div className="grid grid-cols-7 border-b border-slate-800 bg-slate-900/60 text-center text-xs font-bold text-slate-400 uppercase tracking-wider py-3">
              <div>Sun</div>
              <div>Mon</div>
              <div>Tue</div>
              <div>Wed</div>
              <div>Thu</div>
              <div>Fri</div>
              <div>Sat</div>
            </div>

            {/* Calendar grid cells */}
            <div className="grid grid-cols-7 auto-rows-fr divide-x divide-y divide-slate-800/80">
              {calendarDays.map((dayObj, idx) => {
                const dayPosts = postsByDate.get(dayObj.dateKey) || [];
                const isToday = dayObj.dateKey === todayKey;

                return (
                  <div
                    key={idx}
                    className={`min-h-[120px] p-2 flex flex-col justify-between transition-colors ${
                      dayObj.isCurrentMonth
                        ? "bg-[#0b101d] hover:bg-slate-900/40"
                        : "bg-[#080c16]/60 text-slate-600"
                    }`}
                  >
                    {/* Day number header */}
                    <div className="flex items-center justify-between mb-1.5">
                      <span
                        className={`text-xs font-semibold px-2 py-0.5 rounded-full ${
                          isToday
                            ? "bg-brand-600 text-white font-bold shadow-sm"
                            : dayObj.isCurrentMonth
                            ? "text-slate-300"
                            : "text-slate-600"
                        }`}
                      >
                        {dayObj.date.getDate()}
                      </span>

                      {dayObj.isCurrentMonth && (
                        <button
                          onClick={() => openNewPostModal(dayObj.date)}
                          className="text-slate-600 hover:text-brand-400 p-0.5 rounded transition-colors text-[10px]"
                          title="Add post for this day"
                        >
                          <PlusCircle className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>

                    {/* Posts for this day */}
                    <div className="space-y-1 overflow-y-auto max-h-[85px] pr-0.5">
                      {dayPosts.map((post) => {
                        const timeStr = formatISTTime(post.scheduled_time);

                        return (
                          <div
                            key={post.id}
                            onClick={() => setSelectedPost(post)}
                            className="group p-1.5 rounded-lg bg-slate-900/90 hover:bg-slate-800 border border-slate-800/90 hover:border-brand-500/50 cursor-pointer transition-all text-[11px] space-y-0.5"
                          >
                            <div className="flex items-center justify-between gap-1">
                              <span className="flex items-center gap-1 font-semibold text-slate-200 truncate">
                                <span className={`w-1.5 h-1.5 rounded-full ${getStatusDotColor(post.status)}`} />
                                <span className="uppercase text-[9px] text-slate-400 font-bold">
                                  {post.platform.slice(0, 2)}
                                </span>
                              </span>
                              <span className="text-[9px] text-slate-500">{timeStr}</span>
                            </div>
                            <p className="text-[10px] text-slate-300 truncate font-medium">
                              {post.headline || post.content.slice(0, 24)}
                            </p>
                          </div>
                        );
                      })}
                    </div>

                    {dayPosts.length === 0 && dayObj.isCurrentMonth && (
                      <div className="text-[10px] text-slate-700 italic select-none">No posts</div>
                    )}
                  </div>
                );
              })}
            </div>
            </div>
          </div>
        )}

        {/* WEEK VIEW */}
        {!loading && viewMode === "week" && (
          <div className="rounded-3xl bg-[#0d1322] border border-slate-800 p-6 space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-7 gap-3">
              {weekDays.map((dayObj, idx) => {
                const dayPosts = postsByDate.get(dayObj.dateKey) || [];
                const isToday = dayObj.dateKey === todayKey;

                return (
                  <div
                    key={idx}
                    className={`rounded-2xl border p-3 flex flex-col space-y-3 min-h-[320px] ${
                      isToday
                        ? "bg-brand-950/20 border-brand-500/40"
                        : "bg-slate-900/50 border-slate-800"
                    }`}
                  >
                    <div className="flex items-center justify-between border-b border-slate-800 pb-2">
                      <div>
                        <span className="text-[10px] uppercase font-bold text-slate-400 block">
                          {dayObj.date.toLocaleDateString("en-US", { weekday: "short" })}
                        </span>
                        <span
                          className={`text-sm font-bold ${
                            isToday ? "text-brand-400" : "text-white"
                          }`}
                        >
                          {dayObj.date.toLocaleDateString("en-US", { month: "short", day: "numeric" })}
                        </span>
                      </div>
                      <button
                        onClick={() => openNewPostModal(dayObj.date)}
                        className="text-slate-500 hover:text-brand-400 p-1"
                        title="Add post"
                      >
                        <PlusCircle className="w-4 h-4" />
                      </button>
                    </div>

                    <div className="space-y-2 flex-1 overflow-y-auto">
                      {dayPosts.map((post) => (
                        <div
                          key={post.id}
                          onClick={() => setSelectedPost(post)}
                          className="p-2.5 rounded-xl bg-slate-900 border border-slate-800 hover:border-brand-500/50 cursor-pointer space-y-1.5 transition-all text-xs"
                        >
                          <div className="flex items-center justify-between">
                            <span
                              className={`px-1.5 py-0.5 rounded text-[9px] font-bold uppercase ${getPlatformIconColor(
                                post.platform
                              )}`}
                            >
                              {post.platform}
                            </span>
                            {getStatusBadge(post.status, post.image_metadata, post.media_urls)}
                          </div>
                          <p className="text-slate-200 font-semibold line-clamp-1">
                            {post.headline || post.content.slice(0, 30)}
                          </p>
                          <span className="text-[10px] text-slate-400 flex items-center gap-1 font-mono">
                            <Clock className="w-3 h-3 text-brand-400" />
                            {formatISTTime(post.scheduled_time)}
                          </span>
                        </div>
                      ))}

                      {dayPosts.length === 0 && (
                        <div className="h-full flex items-center justify-center text-center text-slate-600 text-[11px] italic">
                          No posts
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* LIST VIEW */}
        {!loading && viewMode === "list" && (
          <div className="space-y-4">
            {posts.length === 0 ? (
              <div className="p-16 rounded-3xl bg-[#0d1322] border border-slate-800 text-center space-y-4">
                <div className="w-12 h-12 rounded-2xl bg-brand-500/10 border border-brand-500/20 flex items-center justify-center mx-auto text-brand-400">
                  <CalendarIcon className="w-6 h-6" />
                </div>
                <div className="space-y-1">
                  <h3 className="text-base font-semibold text-white">No Posts In Queue</h3>
                  <p className="text-xs text-slate-400 max-w-md mx-auto">
                    No posts matched your current platform or status filters.
                  </p>
                </div>
              </div>
            ) : (
              posts.map((post) => {
                const isLoading = actionLoadingId === post.id;
                const isPending = post.status === "pending_approval";
                const isScheduled = post.status === "scheduled" || post.status === "approved";
                const isFailed = post.status === "failed";
                const isRejected = post.status === "rejected";
                const isPublished = post.status === "published";

                return (
                  <div
                    key={post.id}
                    className="rounded-3xl bg-[#0d1322] border border-slate-800 p-6 space-y-4 hover:border-slate-700 transition-all shadow-lg shadow-black/10"
                  >
                    {/* Top Bar: Platform, Time, Status */}
                    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800/80 pb-3">
                      <div className="flex items-center gap-3">
                        <span
                          className={`px-3 py-1 rounded-xl text-xs font-bold uppercase tracking-wider border ${getPlatformIconColor(
                            post.platform
                          )}`}
                        >
                          {post.platform}
                        </span>
                        <span className="text-xs text-slate-400 flex items-center gap-1.5 font-medium">
                          <Clock className="w-3.5 h-3.5 text-brand-400" />
                          {formatISTDateTime(post.scheduled_time)} (IST)
                        </span>
                      </div>

                      <div className="flex items-center gap-2.5">
                        {post.status === "published" && post.publication_method === "manual" ? (
                          <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-950/60 text-emerald-300 border border-emerald-500/30">
                            Published Manually
                          </span>
                        ) : isLinkedInManualPost(post) ? (
                          <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-sky-950/60 text-sky-300 border border-sky-500/30">
                            LinkedIn – Manual Publishing
                          </span>
                        ) : post.publish_mode === "manual" ? (
                          <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-slate-800 text-slate-300 border border-slate-700">
                            Manual Reminder
                          </span>
                        ) : (
                          <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-brand-950/60 text-brand-400 border border-brand-500/30">
                            Auto-Publish
                          </span>
                        )}
                        {getStatusBadge(post.status, post.image_metadata, post.media_urls)}
                      </div>
                    </div>

                    {/* Post Content & Headline */}
                    <div className="space-y-2">
                      {post.headline && (
                        <h4 className="text-base font-bold text-white tracking-tight">
                          {post.headline}
                        </h4>
                      )}
                      <p className="text-xs text-slate-300 whitespace-pre-wrap leading-relaxed line-clamp-3">
                        {post.content}
                      </p>
                    </div>

                    {/* Hashtags & CTA */}
                    <div className="flex flex-wrap items-center justify-between gap-3 text-xs pt-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        {post.hashtags &&
                          post.hashtags.map((tag, idx) => (
                            <span
                              key={idx}
                              className="px-2 py-0.5 rounded-lg bg-slate-900 border border-slate-800 text-[11px] text-brand-400 font-mono"
                            >
                              {tag.startsWith("#") ? tag : `#${tag}`}
                            </span>
                          ))}
                      </div>

                      {post.call_to_action && (
                        <span className="text-slate-400 text-[11px] italic">
                          CTA: {post.call_to_action}
                        </span>
                      )}
                    </div>

                    {/* Rejection Note */}
                    {post.rejection_reason && (
                      <div className="p-3 rounded-2xl bg-rose-950/30 border border-rose-500/20 text-xs text-rose-300 space-y-1">
                        <span className="font-semibold block">Editorial Rejection Reason:</span>
                        <span>{post.rejection_reason}</span>
                      </div>
                    )}

                    {/* Error Note */}
                    {post.error_message && (
                      <div className="p-3 rounded-2xl bg-rose-950/40 border border-rose-500/30 text-xs text-rose-300 flex items-center justify-between gap-2">
                        <div>
                          <strong className="block">Publishing Execution Error:</strong>
                          <span>{post.error_message}</span>
                        </div>
                        {isFailed && !isLinkedInManualPost(post) && (
                          <button
                            onClick={() => handleRetry(post)}
                            disabled={isLoading}
                            className="px-3 py-1.5 rounded-xl bg-rose-600/30 hover:bg-rose-600/50 text-rose-200 border border-rose-500/40 text-xs font-semibold shrink-0"
                          >
                            <RotateCcw className="w-3.5 h-3.5 inline mr-1" />
                            Retry
                          </button>
                        )}
                      </div>
                    )}

                    {/* Action Buttons Footer */}
                    <div className="pt-3 border-t border-slate-800/80 flex flex-wrap items-center justify-between gap-3">
                      <div className="flex items-center gap-2">
                        {isPending && (
                          <>
                            <button
                              onClick={() => handleApprove(post)}
                              disabled={isLoading}
                              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-emerald-600/20 hover:bg-emerald-600/30 text-emerald-300 border border-emerald-500/30 text-xs font-semibold transition-colors disabled:opacity-50"
                            >
                              {isLoading ? (
                                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                              ) : (
                                <CheckCircle2 className="w-3.5 h-3.5" />
                              )}
                              Approve
                            </button>
                            <button
                              onClick={() => setRejectingPost(post)}
                              disabled={isLoading}
                              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-rose-600/20 hover:bg-rose-600/30 text-rose-300 border border-rose-500/30 text-xs font-semibold transition-colors disabled:opacity-50"
                            >
                              <XCircle className="w-3.5 h-3.5" />
                              Reject
                            </button>
                          </>
                        )}

                        {(isScheduled || (isFailed && isLinkedInManualPost(post))) && (
                          <>
                            {isLinkedInManualPost(post) ? (
                              <>
                                <button
                                  onClick={() => handleCopyPostText(post)}
                                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-sky-600/20 hover:bg-sky-600/30 text-sky-200 border border-sky-500/30 text-xs font-semibold"
                                  title="Copy caption & hashtags for manual LinkedIn posting"
                                >
                                  {copiedId === post.id ? (
                                    <Check className="w-3.5 h-3.5 text-emerald-400" />
                                  ) : (
                                    <Copy className="w-3.5 h-3.5 text-sky-400" />
                                  )}
                                  {copiedId === post.id ? "Copied" : "Copy Post"}
                                </button>
                                <button
                                  onClick={() => handleOpenPlatformFeed(post)}
                                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 text-xs font-semibold"
                                  title="Open official LinkedIn feed in a new tab"
                                >
                                  <ExternalLink className="w-3.5 h-3.5 text-sky-400" />
                                  Open LinkedIn
                                </button>
                                <button
                                  onClick={() => handleOpenManualConfirm(post)}
                                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-emerald-600/20 hover:bg-emerald-600/30 text-emerald-300 border border-emerald-500/30 text-xs font-semibold"
                                  title="Confirm only after publishing the post manually on LinkedIn"
                                >
                                  <CheckCircle2 className="w-3.5 h-3.5" />
                                  I Have Published This Post
                                </button>
                              </>
                            ) : (
                              <>
                                <button
                                  onClick={() => handlePublish(post)}
                                  disabled={isLoading}
                                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-gradient-to-r from-teal-600 to-emerald-600 hover:from-teal-500 text-white text-xs font-semibold shadow-sm transition-all disabled:opacity-50"
                                  title="Dispatches to platform API if eligible account is connected"
                                >
                                  {isLoading ? (
                                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                                  ) : (
                                    <Send className="w-3.5 h-3.5" />
                                  )}
                                  Auto-Publish Now
                                </button>
                                <button
                                  onClick={() => handleManualPrepAndOpen(post)}
                                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 text-xs font-semibold"
                                  title="Copy content and open platform"
                                >
                                  <Copy className="w-3.5 h-3.5 text-brand-400" />
                                  Copy & Post Manually
                                </button>
                              </>
                            )}
                            <button
                              onClick={() => openRescheduleModal(post)}
                              className="px-3 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-xs font-medium text-slate-300 border border-slate-800"
                            >
                              <Clock className="w-3.5 h-3.5 inline mr-1 text-brand-400" />
                              Reschedule
                            </button>
                          </>
                        )}

                        {isRejected && (
                          <button
                            onClick={() => openEditModal({ ...post, status: "draft" })}
                            className="px-3 py-1.5 rounded-xl bg-brand-600/20 hover:bg-brand-600/30 text-brand-300 border border-brand-500/30 text-xs font-semibold"
                          >
                            <Edit2 className="w-3.5 h-3.5 inline mr-1" />
                            Edit Draft & Resubmit
                          </button>
                        )}

                        <button
                          onClick={() => setSelectedPost(post)}
                          className="px-3 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-xs font-medium text-slate-300 border border-slate-800"
                        >
                          View Details
                        </button>

                        {!isPublished && (
                          <button
                            onClick={() => openEditModal(post)}
                            className="p-1.5 rounded-xl text-slate-400 hover:text-white hover:bg-slate-800 transition-colors"
                            title="Edit Post"
                          >
                            <Edit2 className="w-4 h-4" />
                          </button>
                        )}
                      </div>

                      {!isPublished && (
                        <button
                          onClick={() => handleDelete(post)}
                          className="p-1.5 rounded-xl text-slate-500 hover:text-rose-400 hover:bg-rose-950/20 transition-colors"
                          title="Delete Post"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      )}
                    </div>
                  </div>
                );
              })
            )}
          </div>
        )}
      </main>

      {/* POST DETAIL MODAL / DRAWER */}
      {selectedPost && (
        <div className="fixed inset-0 bg-black/75 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="bg-[#0d1322] border border-slate-800 rounded-3xl p-6 max-w-2xl w-full max-h-[90vh] overflow-y-auto space-y-5 animate-in fade-in zoom-in-95">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <div className="flex items-center gap-3">
                <span
                  className={`px-3 py-1 rounded-xl text-xs font-bold uppercase tracking-wider border ${getPlatformIconColor(
                    selectedPost.platform
                  )}`}
                >
                  {selectedPost.platform}
                </span>
                {getStatusBadge(selectedPost.status, selectedPost.image_metadata, selectedPost.media_urls)}
              </div>
              <button
                onClick={() => setSelectedPost(null)}
                className="text-slate-400 hover:text-white p-1 rounded-lg"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* Post Information */}
            <div className="space-y-3">
              <div>
                <span className="text-[10px] uppercase font-bold text-slate-500 tracking-wider block">
                  Scheduled Execution (Asia/Kolkata)
                </span>
                <span className="text-sm font-semibold text-white flex items-center gap-1.5 mt-0.5">
                  <Clock className="w-4 h-4 text-brand-400" />
                  {formatISTDateTime(selectedPost.scheduled_time)} (IST)
                </span>
              </div>

              {selectedPost.headline && (
                <div>
                  <span className="text-[10px] uppercase font-bold text-slate-500 tracking-wider block">
                    Headline
                  </span>
                  <h3 className="text-base font-bold text-white mt-0.5">
                    {selectedPost.headline}
                  </h3>
                </div>
              )}

              <div>
                <span className="text-[10px] uppercase font-bold text-slate-500 tracking-wider block mb-1">
                  Full Content Caption
                </span>
                <div className="p-4 rounded-2xl bg-slate-900/80 border border-slate-800 text-xs text-slate-200 whitespace-pre-wrap leading-relaxed">
                  {selectedPost.content}
                </div>
              </div>

              {selectedPost.hashtags && selectedPost.hashtags.length > 0 && (
                <div>
                  <span className="text-[10px] uppercase font-bold text-slate-500 tracking-wider block mb-1">
                    Hashtags
                  </span>
                  <div className="flex flex-wrap gap-1.5">
                    {selectedPost.hashtags.map((tag, idx) => (
                      <span
                        key={idx}
                        className="px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-800 text-xs text-brand-400 font-mono"
                      >
                        {tag.startsWith("#") ? tag : `#${tag}`}
                      </span>
                    ))}
                  </div>
                </div>
              )}

              {selectedPost.call_to_action && (
                <div className="text-xs text-slate-400">
                  <strong className="text-slate-300">Call to action:</strong> {selectedPost.call_to_action}
                </div>
              )}

              {/* Image Preview & Management */}
              <div className="p-3.5 rounded-2xl bg-slate-900/70 border border-slate-800 space-y-2">
                <span className="text-[10px] uppercase font-bold text-slate-500 tracking-wider block">
                  Post Media & AI Visuals
                </span>
                <PostImagePanel
                  postId={selectedPost.id}
                  platform={selectedPost.platform}
                  headline={selectedPost.headline}
                  postStatus={selectedPost.status}
                  mediaUrls={selectedPost.media_urls}
                  imageMetadata={selectedPost.image_metadata || null}
                  mediaStatus={mediaStatus}
                  onUploadClick={(id) => {
                    setCalendarUploadTargetPostId(id);
                    calendarImageUploadRef.current?.click();
                  }}
                  onChooseLibraryClick={(id) => openCalendarLibrary(id)}
                  onPostImageUpdated={syncUpdatedPostImage}
                  onError={(msgErr) => setError(msgErr)}
                />
              </div>

              {/* Rejection / Error Notices */}
              {selectedPost.rejection_reason && (
                <div className="p-3.5 rounded-2xl bg-rose-950/40 border border-rose-500/30 text-xs text-rose-300 space-y-1">
                  <span className="font-bold block">Editorial Rejection Reason:</span>
                  <span>{selectedPost.rejection_reason}</span>
                </div>
              )}

              {selectedPost.error_message && (
                <div className="p-3.5 rounded-2xl bg-rose-950/40 border border-rose-500/30 text-xs text-rose-300 space-y-1">
                  <span className="font-bold block">Publishing API Error:</span>
                  <span>{selectedPost.error_message}</span>
                </div>
              )}

              {selectedPost.platform_post_url && (
                <div className="p-3 rounded-2xl bg-emerald-950/30 border border-emerald-500/30 text-xs text-emerald-300 flex items-center justify-between">
                  <span>Live Platform Post URL Available</span>
                  <a
                    href={selectedPost.platform_post_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 font-semibold text-emerald-400 hover:underline"
                  >
                    View Post <ExternalLink className="w-3.5 h-3.5" />
                  </a>
                </div>
              )}

              {/* Publication Method & Audit Information */}
              {selectedPost.status === "published" && (
                <div className="p-3 rounded-2xl bg-slate-900 border border-slate-800 text-xs space-y-1.5">
                  <div className="flex items-center justify-between text-slate-400">
                    <span className="font-semibold text-slate-300">Publication Method:</span>
                    <span className="font-mono uppercase text-[10px] px-2 py-0.5 rounded bg-slate-800 text-slate-200">
                      {selectedPost.publication_method === "manual" ? "Published Manually" : "Automated API Dispatch"}
                    </span>
                  </div>
                  {selectedPost.manual_published_by && (
                    <div className="text-[11px] text-slate-400">
                      Confirmed by: <span className="text-slate-200 font-medium">{selectedPost.manual_published_by}</span>
                    </div>
                  )}
                  {selectedPost.manual_notes && (
                    <div className="text-[11px] text-slate-400">
                      Notes: <span className="text-slate-300">{selectedPost.manual_notes}</span>
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Modal Actions */}
            <div className="pt-4 border-t border-slate-800 flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2">
                {selectedPost.status === "pending_approval" && (
                  <>
                    <button
                      onClick={() => handleApprove(selectedPost)}
                      disabled={actionLoadingId === selectedPost.id}
                      className="px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-xs font-semibold text-white shadow-md"
                    >
                      Approve & Schedule
                    </button>
                    <button
                      onClick={() => {
                        setRejectingPost(selectedPost);
                      }}
                      className="px-4 py-2 rounded-xl bg-rose-600/20 hover:bg-rose-600/30 text-rose-300 border border-rose-500/30 text-xs font-semibold"
                    >
                      Reject with Reason
                    </button>
                  </>
                )}

                {(selectedPost.status === "scheduled" || selectedPost.status === "approved") && (
                  <>
                    {isLinkedInManualPost(selectedPost) ? (
                      <>
                        <button
                          onClick={() => handleCopyPostText(selectedPost)}
                          className="px-4 py-2 rounded-xl bg-sky-600/20 hover:bg-sky-600/30 border border-sky-500/30 text-xs font-semibold text-sky-200 inline-flex items-center gap-1.5 shadow-sm"
                          title="Copies caption & hashtags for manual LinkedIn posting"
                        >
                          {copiedId === selectedPost.id ? (
                            <Check className="w-3.5 h-3.5 text-emerald-400" />
                          ) : (
                            <Copy className="w-3.5 h-3.5 text-sky-400" />
                          )}
                          {copiedId === selectedPost.id ? "Copied" : "Copy Post"}
                        </button>
                        <button
                          onClick={() => handleOpenPlatformFeed(selectedPost)}
                          className="px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-200 inline-flex items-center gap-1.5 shadow-sm"
                          title="Open LinkedIn feed to paste and publish manually"
                        >
                          <ExternalLink className="w-3.5 h-3.5 text-sky-400" />
                          Open LinkedIn
                        </button>
                        <button
                          onClick={() => handleOpenManualConfirm(selectedPost)}
                          className="px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-xs font-semibold text-white inline-flex items-center gap-1.5 shadow-md"
                        >
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          I Have Published This Post
                        </button>
                      </>
                    ) : (
                      <>
                        <button
                          onClick={() => handlePublish(selectedPost)}
                          disabled={actionLoadingId === selectedPost.id}
                          className="px-4 py-2 rounded-xl bg-gradient-to-r from-teal-600 to-emerald-600 hover:from-teal-500 text-xs font-semibold text-white shadow-md inline-flex items-center gap-1.5"
                          title="Dispatches to platform API if eligible account is connected"
                        >
                          <Send className="w-3.5 h-3.5" />
                          Auto-Publish Now
                        </button>
                        <button
                          onClick={() => handleManualPrepAndOpen(selectedPost)}
                          className="px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-200 inline-flex items-center gap-1.5 shadow-sm"
                          title="Copies caption & hashtags and opens platform for manual posting"
                        >
                          <Copy className="w-3.5 h-3.5 text-brand-400" />
                          Copy & Post Manually
                        </button>
                      </>
                    )}
                    <button
                      onClick={() => openRescheduleModal(selectedPost)}
                      className="px-4 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-xs font-medium text-slate-200"
                    >
                      Reschedule
                    </button>
                  </>
                )}

                {selectedPost.status === "failed" && (
                  <>
                    {isLinkedInManualPost(selectedPost) ? (
                      <>
                        <button
                          onClick={() => handleCopyPostText(selectedPost)}
                          className="px-4 py-2 rounded-xl bg-sky-600/20 hover:bg-sky-600/30 border border-sky-500/30 text-xs font-semibold text-sky-200 inline-flex items-center gap-1.5"
                        >
                          <Copy className="w-3.5 h-3.5 text-sky-400" />
                          Copy Post
                        </button>
                        <button
                          onClick={() => handleOpenPlatformFeed(selectedPost)}
                          className="px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-200 inline-flex items-center gap-1.5"
                        >
                          <ExternalLink className="w-3.5 h-3.5 text-sky-400" />
                          Open LinkedIn
                        </button>
                        <button
                          onClick={() => handleOpenManualConfirm(selectedPost)}
                          className="px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-xs font-semibold text-white inline-flex items-center gap-1.5"
                        >
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          I Have Published This Post
                        </button>
                      </>
                    ) : (
                      <>
                        <button
                          onClick={() => handleRetry(selectedPost)}
                          disabled={actionLoadingId === selectedPost.id}
                          className="px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-500 text-xs font-semibold text-white shadow-md inline-flex items-center gap-1.5"
                        >
                          <RotateCcw className="w-3.5 h-3.5" />
                          Retry Auto-Publishing
                        </button>
                        <button
                          onClick={() => handleManualPrepAndOpen(selectedPost)}
                          className="px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-200 inline-flex items-center gap-1.5"
                        >
                          <Copy className="w-3.5 h-3.5 text-brand-400" />
                          Publish Manually
                        </button>
                      </>
                    )}
                  </>
                )}

                {selectedPost.status === "rejected" && (
                  <button
                    onClick={() => {
                      setSelectedPost(null);
                      openEditModal({ ...selectedPost, status: "draft" });
                    }}
                    className="px-4 py-2 rounded-xl bg-brand-600 hover:bg-brand-500 text-xs font-semibold text-white shadow-md"
                  >
                    Edit Draft & Resubmit
                  </button>
                )}
              </div>

              <div className="flex items-center gap-2">
                {selectedPost.status !== "published" && (
                  <>
                    <button
                      onClick={() => {
                        setSelectedPost(null);
                        openEditModal(selectedPost);
                      }}
                      className="p-2 rounded-xl text-slate-400 hover:text-white hover:bg-slate-800"
                      title="Edit"
                    >
                      <Edit2 className="w-4 h-4" />
                    </button>
                    <button
                      onClick={() => handleDelete(selectedPost)}
                      className="p-2 rounded-xl text-slate-400 hover:text-rose-400 hover:bg-rose-950/20"
                      title="Delete"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* REJECTION MODAL */}
      {rejectingPost && (
        <div className="fixed inset-0 bg-black/75 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="bg-[#0d1322] border border-slate-800 rounded-3xl p-6 max-w-md w-full space-y-4 animate-in fade-in zoom-in-95">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <h3 className="text-base font-bold text-white">Reject Content Post</h3>
              <button
                onClick={() => setRejectingPost(null)}
                className="text-slate-400 hover:text-white p-1 rounded-lg"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleConfirmReject} className="space-y-4">
              <div>
                <label className="text-xs font-medium text-slate-300 block mb-1">
                  Reason for Rejection <span className="text-rose-400">*</span>
                </label>
                <textarea
                  rows={3}
                  required
                  placeholder="e.g. Tone does not match brand authority guidelines; adjust call to action."
                  value={rejectionReason}
                  onChange={(e) => setRejectionReason(e.target.value)}
                  className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500 resize-none"
                />
              </div>

              <div className="flex justify-end gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => setRejectingPost(null)}
                  className="px-4 py-2 rounded-xl bg-slate-900 text-xs font-medium text-slate-300 hover:bg-slate-800"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-5 py-2 rounded-xl bg-rose-600 hover:bg-rose-500 text-xs font-semibold text-white shadow-md"
                >
                  Confirm Rejection
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* RESCHEDULE MODAL */}
      {reschedulingPost && (
        <div className="fixed inset-0 bg-black/75 backdrop-blur-sm z-[60] flex items-center justify-center p-4">
          <div className="bg-[#0d1322] border border-slate-800 rounded-3xl p-6 max-w-md w-full space-y-4 animate-in fade-in zoom-in-95">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <div>
                <h3 className="text-base font-bold text-white">Reschedule Post</h3>
                <p className="text-[11px] text-slate-400 capitalize">
                  {reschedulingPost.platform} · {reschedulingPost.brand_name}
                </p>
              </div>
              <button
                type="button"
                onClick={() => {
                  setReschedulingPost(null);
                  setRescheduleError(null);
                }}
                className="text-slate-400 hover:text-white p-1 rounded-lg"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {rescheduleError && (
              <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs flex items-start gap-2">
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{rescheduleError}</span>
              </div>
            )}

            <form onSubmit={handleSaveReschedule} className="space-y-4">
              {reschedulingPost.scheduled_time && (
                <div className="text-[11px] text-slate-400 bg-slate-900/70 border border-slate-800 rounded-xl px-3 py-2">
                  Current schedule: <span className="text-slate-200 font-medium">{formatISTDateTime(reschedulingPost.scheduled_time)} IST</span>
                </div>
              )}
              <div>
                <label className="text-xs font-medium text-slate-300 block mb-1">
                  New Scheduled Time (Asia/Kolkata)
                </label>
                <input
                  type="datetime-local"
                  required
                  min={toISTInputDatetime(new Date())}
                  value={newScheduleDateTime}
                  onChange={(e) => {
                    setNewScheduleDateTime(e.target.value);
                    setRescheduleError(null);
                  }}
                  className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                />
              </div>

              <div className="flex justify-end gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => {
                    setReschedulingPost(null);
                    setRescheduleError(null);
                  }}
                  className="px-4 py-2 rounded-xl bg-slate-900 text-xs font-medium text-slate-300 hover:bg-slate-800"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={rescheduleSaving}
                  className="px-5 py-2 rounded-xl bg-brand-600 hover:bg-brand-500 text-xs font-semibold text-white shadow-md disabled:opacity-50 inline-flex items-center gap-1.5"
                >
                  {rescheduleSaving && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                  {rescheduleSaving ? "Saving..." : "Update Schedule"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* EXPLICIT MANUAL PUBLICATION CONFIRMATION MODAL */}
      {manualConfirmPost && (
        <div className="fixed inset-0 bg-black/75 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="bg-[#0d1322] border border-slate-800 rounded-3xl p-6 max-w-md w-full space-y-4 animate-in fade-in zoom-in-95">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <h3 className="text-base font-bold text-white flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                Confirm Manual Publication
              </h3>
              <button
                onClick={() => setManualConfirmPost(null)}
                className="text-slate-400 hover:text-white p-1 rounded-lg"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-3.5 rounded-2xl bg-brand-950/30 border border-brand-500/20 text-xs text-slate-300 space-y-1.5">
              <p className="font-medium text-white">
                {isLinkedInManualPost(manualConfirmPost)
                  ? "Publish your LinkedIn post manually first via Copy Post & Open LinkedIn."
                  : `Caption & hashtags were copied to your clipboard, and ${manualConfirmPost.platform} was opened in a new tab.`}
              </p>
              <p className="text-[11px] text-slate-400">
                Paste and publish your post on {manualConfirmPost.platform}. Only once published live, click below to mark it as Published Manually.
              </p>
            </div>

            <form onSubmit={handleConfirmManualPublishSubmit} className="space-y-3">
              <div>
                <label className="text-xs font-medium text-slate-300 block mb-1">
                  Live Post URL <span className="text-slate-500 font-normal">(Optional)</span>
                </label>
                <input
                  type="url"
                  placeholder="e.g. https://www.linkedin.com/feed/update/..."
                  value={manualPostUrl}
                  onChange={(e) => setManualPostUrl(e.target.value)}
                  className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                />
              </div>

              <div>
                <label className="text-xs font-medium text-slate-300 block mb-1">
                  Confirmed By
                </label>
                <input
                  type="text"
                  value={manualPublishedBy}
                  onChange={(e) => setManualPublishedBy(e.target.value)}
                  className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                />
              </div>

              <div className="flex justify-end gap-3 pt-3 border-t border-slate-800">
                <button
                  type="button"
                  onClick={() => setManualConfirmPost(null)}
                  className="px-4 py-2 rounded-xl bg-slate-900 text-xs font-medium text-slate-400 hover:text-white hover:bg-slate-800"
                >
                  Keep as Scheduled
                </button>
                <button
                  type="submit"
                  disabled={manualPublishing}
                  className="px-5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-xs font-semibold text-white shadow-md disabled:opacity-50 inline-flex items-center gap-1.5"
                >
                  {manualPublishing ? (
                    <>
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      <span>Recording...</span>
                    </>
                  ) : (
                    <>
                      <Check className="w-3.5 h-3.5" />
                      <span>I Have Published This Post</span>
                    </>
                  )}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* CREATE / EDIT POST MODAL */}
      {isEditorOpen && editingPost && (
        <div className="fixed inset-0 bg-black/75 backdrop-blur-sm z-[60] flex items-center justify-center p-4">
          <div className="bg-[#0d1322] border border-slate-800 rounded-3xl p-6 max-w-xl w-full max-h-[90vh] overflow-y-auto space-y-5 animate-in fade-in zoom-in-95">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <h3 className="text-base font-bold text-white">
                {editingPost.id ? "Edit Post" : "Schedule New Post"}
              </h3>
              <button
                type="button"
                onClick={() => setIsEditorOpen(false)}
                className="text-slate-400 hover:text-white p-1 rounded-lg"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {editorError && (
              <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs flex items-start gap-2">
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{editorError}</span>
              </div>
            )}

            {improveSummary && (
              <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-xs flex items-start gap-2">
                <Sparkles className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{improveSummary}</span>
              </div>
            )}

            <form onSubmit={handleSaveEditor} className="space-y-4">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-medium text-slate-300 block mb-1">
                    Platform
                  </label>
                  <select
                    value={editingPost.platform}
                    onChange={(e) =>
                      setEditingPost({ ...editingPost, platform: e.target.value })
                    }
                    className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                  >
                    <option value="linkedin">LinkedIn</option>
                    <option value="instagram">Instagram</option>
                    <option value="facebook">Facebook</option>
                  </select>
                </div>

                <div>
                  <label className="text-xs font-medium text-slate-300 block mb-1">
                    Scheduled Time (Asia/Kolkata)
                  </label>
                  <input
                    type="datetime-local"
                    value={editingPost.scheduled_time || ""}
                    onChange={(e) =>
                      setEditingPost({ ...editingPost, scheduled_time: e.target.value })
                    }
                    required={editingPost.status === "scheduled"}
                    className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                  />
                </div>
              </div>

              {editingPost.id && (
                <div className="p-3 rounded-xl bg-slate-900/80 border border-slate-800 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Sparkles className="w-3.5 h-3.5 text-brand-400" />
                    <span className="text-[11px] font-medium text-slate-300">AI Writing Assistant</span>
                    <select
                      value={improveFocus}
                      onChange={(e) => setImproveFocus(e.target.value as typeof improveFocus)}
                      className="bg-slate-950 border border-slate-700 rounded-lg px-2 py-1 text-[11px] text-slate-200"
                    >
                      <option value="all">All (Grammar, Clarity & Voice)</option>
                      <option value="grammar">Grammar & Spelling</option>
                      <option value="clarity">Clarity & Conciseness</option>
                      <option value="engagement">Engagement & Hook</option>
                      <option value="brand_voice">Brand Voice</option>
                    </select>
                  </div>
                  <button
                    type="button"
                    disabled={improvingContent}
                    onClick={handleImproveInEditor}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-brand-600/20 border border-brand-500/40 text-brand-300 hover:bg-brand-600/30 text-[11px] font-semibold disabled:opacity-50"
                  >
                    {improvingContent ? <Loader2 className="w-3 h-3 animate-spin" /> : <Sparkles className="w-3 h-3" />}
                    {improvingContent ? "Improving..." : "Improve with AI"}
                  </button>
                </div>
              )}

              <div>
                <label className="text-xs font-medium text-slate-300 block mb-1">
                  Publishing Mode
                </label>
                {(editingPost.platform || "").toLowerCase() === "linkedin" && linkedinManualMode ? (
                  <div className="w-full bg-slate-900 border border-sky-500/30 rounded-xl px-3 py-2 text-xs text-sky-200">
                    LinkedIn – Manual Publishing (Copy Post &amp; Open LinkedIn)
                  </div>
                ) : (
                  <select
                    value={editingPost.publish_mode || "auto"}
                    onChange={(e) =>
                      setEditingPost({ ...editingPost, publish_mode: e.target.value as "auto" | "manual" })
                    }
                    className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                  >
                    <option value="auto">Automated Dispatch (Requires eligible connected account)</option>
                    <option value="manual">Manual Reminder (Copy & Post yourself)</option>
                  </select>
                )}
                <span className="text-[10px] text-slate-500 mt-1 block">
                  {(editingPost.platform || "").toLowerCase() === "linkedin" && linkedinManualMode
                    ? "LinkedIn Manual Publishing Mode is active. Automatic LinkedIn publishing requires an approved LinkedIn Developer App."
                    : editingPost.publish_mode === "manual"
                      ? "Acts as a calendar reminder. The background scheduler will never attempt to dispatch this to external APIs."
                      : "If an eligible social account is connected, the background scheduler will automatically publish at this time."}
                </span>
              </div>

              <div>
                <label className="text-xs font-medium text-slate-300 block mb-1">
                  Headline (Optional)
                </label>
                <input
                  type="text"
                  placeholder="e.g. 3 Strategic Rules for Multi-Agent Systems"
                  value={editingPost.headline || ""}
                  onChange={(e) =>
                    setEditingPost({ ...editingPost, headline: e.target.value })
                  }
                  className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                />
              </div>

              <div>
                <label className="text-xs font-medium text-slate-300 block mb-1">
                  Content Text / Caption <span className="text-rose-400">*</span>
                </label>
                <textarea
                  rows={5}
                  required
                  placeholder="Write the full post text here..."
                  value={editingPost.content || ""}
                  onChange={(e) =>
                    setEditingPost({ ...editingPost, content: e.target.value })
                  }
                  className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500 resize-none font-sans"
                />
              </div>

              <div>
                <label className="text-xs font-medium text-slate-300 block mb-1">
                  Hashtags (comma or space separated)
                </label>
                <input
                  type="text"
                  placeholder="#BrandStrategy, #AI, #Growth"
                  value={(editingPost.hashtags || []).join(" ")}
                  onChange={(e) => {
                    const tags = e.target.value
                      .split(/[\s,]+/)
                      .map((t) => t.trim())
                      .filter(Boolean)
                      .map((t) => (t.startsWith("#") ? t : `#${t}`));
                    setEditingPost({ ...editingPost, hashtags: tags });
                  }}
                  className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-medium text-slate-300 block mb-1">
                    Call to Action
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. Leave your thoughts below"
                    value={editingPost.call_to_action || ""}
                    onChange={(e) =>
                      setEditingPost({ ...editingPost, call_to_action: e.target.value })
                    }
                    className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                  />
                </div>

                <div>
                  <label className="text-xs font-medium text-slate-300 block mb-1">
                    Status
                  </label>
                  <select
                    value={editingPost.status || "scheduled"}
                    onChange={(e) =>
                      setEditingPost({
                        ...editingPost,
                        status: e.target.value as ScheduledPost["status"],
                      })
                    }
                    className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                  >
                    <option value="scheduled">Scheduled</option>
                    <option value="approved">Approved</option>
                    <option value="pending_approval">Pending Approval</option>
                    <option value="draft">Draft</option>
                  </select>
                </div>
              </div>

              <div className="flex justify-end gap-3 pt-4 border-t border-slate-800">
                <button
                  type="button"
                  onClick={() => setIsEditorOpen(false)}
                  className="px-4 py-2 rounded-xl bg-slate-900 text-xs font-medium text-slate-300 hover:bg-slate-800"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={editorSaving}
                  className="px-5 py-2 rounded-xl bg-gradient-to-r from-brand-600 to-accent-purple text-xs font-semibold text-white shadow-md hover:from-brand-500 disabled:opacity-50"
                >
                  {editorSaving ? "Saving..." : "Save Post"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      <input
        ref={calendarImageUploadRef}
        type="file"
        accept="image/png,image/jpeg,image/webp"
        className="hidden"
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file && calendarUploadTargetPostId) {
            handleCalendarImageUpload(file, calendarUploadTargetPostId);
          }
          setCalendarUploadTargetPostId(null);
          e.target.value = "";
        }}
      />

      {calendarLibraryPostId && (
        <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="w-full max-w-lg rounded-2xl bg-white dark:bg-[#0d1322] border border-slate-200 dark:border-slate-800 p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold">Select Asset from Content Library</h3>
              <button type="button" onClick={() => setCalendarLibraryPostId(null)}>
                <X className="w-4 h-4" />
              </button>
            </div>
            {calendarLibraryAssets.length === 0 ? (
              <p className="text-xs text-slate-500 py-6 text-center">
                No assets in Content Library yet. Upload an image first or add one on the Content Library page.
              </p>
            ) : (
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 max-h-72 overflow-y-auto">
                {calendarLibraryAssets.map((asset) => (
                  <button
                    key={asset.id}
                    type="button"
                    onClick={() => attachCalendarLibraryAsset(asset.id)}
                    className="p-2 rounded-xl border border-slate-200 dark:border-slate-800 hover:border-brand-500 text-left space-y-1.5"
                  >
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={resolveMediaPreviewUrl(asset.preview_url)}
                      alt={asset.filename}
                      className="w-full h-24 object-cover rounded-lg"
                    />
                    <div className="text-[11px] font-medium truncate">{asset.filename}</div>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
