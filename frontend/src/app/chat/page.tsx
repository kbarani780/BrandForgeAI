"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  Bot,
  CalendarClock,
  Check,
  CheckCircle2,
  Clock,
  Edit3,
  FolderOpen,
  Image as ImageIcon,
  Loader2,
  MessageSquarePlus,
  MessageSquareText,
  Paperclip,
  Send,
  Sparkles,
  Trash2,
  Upload,
  User,
  X,
  XCircle,
} from "lucide-react";
import { CopyButton } from "@/components/CopyButton";
import { Header } from "@/components/Header";
import {
  formatAssistantMessageForCopy,
  formatMessageForCopy,
  formatPostPreviewForCopy,
  formatVisualPromptForCopy,
} from "@/lib/clipboard";
import {
  attachMediaToPost,
  confirmChatAction,
  createChatSession,
  deleteChatSession,
  editPostInChat,
  getChatSession,
  getMediaProviderStatus,
  listBrandStrategies,
  listChatSessions,
  listMediaAssets,
  resolveMediaPreviewUrl,
  setSessionBrand,
  streamChatMessage,
  uploadMediaAsset,
} from "@/lib/api";
import {
  BrandStrategySummary,
  ChatMessage,
  ChatSession,
  MediaAsset,
  MediaProviderStatus,
  ScheduledPost,
} from "@/types";

const STARTER_PROMPTS = [
  "Create a brand strategy for my new business",
  "Generate seven days of social media content",
  "Schedule Instagram posts every day at 9 AM",
  "Create a daily Facebook posting workflow",
  "Show my scheduled posts",
  "Show pending approvals",
  "Show failed publishing attempts",
  "Edit tomorrow's post",
  "Generate an image for tomorrow's post",
];

const TIMEZONES = [
  "Asia/Kolkata",
  "UTC",
  "America/New_York",
  "America/Los_Angeles",
  "Europe/London",
];

function StatusBadge({ status }: { status?: string }) {
  const s = (status || "draft").toLowerCase();
  const styles: Record<string, string> = {
    published: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30",
    scheduled: "bg-blue-500/15 text-blue-700 dark:text-blue-300 border-blue-500/30",
    pending_approval: "bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30",
    publishing: "bg-brand-500/15 text-brand-700 dark:text-brand-300 border-brand-500/30",
    failed: "bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/30",
    rejected: "bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/30",
  };
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-semibold border capitalize ${
        styles[s] || "bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300 border-slate-300 dark:border-slate-700"
      }`}
    >
      {s.replace("_", " ")}
    </span>
  );
}

interface InlinePostEditorProps {
  post: Record<string, unknown>;
  onSave: (updates: {
    post_id: string;
    headline: string;
    content: string;
    hashtags: string[];
    call_to_action: string;
    scheduled_time?: string;
  }) => Promise<void>;
}

function InlinePostEditor({ post, onSave }: InlinePostEditorProps) {
  const [headline, setHeadline] = useState(String(post.headline || ""));
  const [content, setContent] = useState(String(post.content || ""));
  const [hashtagsText, setHashtagsText] = useState(
    Array.isArray(post.hashtags) ? post.hashtags.join(", ") : ""
  );
  const [cta, setCta] = useState(String(post.call_to_action || ""));
  const [scheduledTime, setScheduledTime] = useState(() => {
    const raw = post.scheduled_time ? String(post.scheduled_time) : "";
    return raw ? raw.slice(0, 16) : "";
  });
  const [saving, setSaving] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await onSave({
        post_id: String(post.id),
        headline,
        content,
        hashtags: hashtagsText
          .split(/[,\s]+/)
          .map((t) => t.trim())
          .filter(Boolean),
        call_to_action: cta,
        scheduled_time: scheduledTime ? new Date(scheduledTime).toISOString() : undefined,
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <form
      onSubmit={handleSubmit}
      className="mt-3 p-4 rounded-xl border border-slate-200 bg-slate-50 dark:border-slate-700 dark:bg-slate-900/70 space-y-3"
    >
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold uppercase tracking-wide text-brand-600 dark:text-brand-400">
          Inline Post Editor ({String(post.platform || "").toUpperCase()})
        </span>
        <StatusBadge status={String(post.status || "")} />
      </div>

      <div>
        <label className="block text-[11px] font-medium text-slate-600 dark:text-slate-400 mb-1">
          Headline
        </label>
        <input
          type="text"
          value={headline}
          onChange={(e) => setHeadline(e.target.value)}
          className="w-full px-3 py-1.5 rounded-lg border border-slate-300 bg-white dark:border-slate-700 dark:bg-slate-950 text-xs"
        />
      </div>

      <div>
        <label className="block text-[11px] font-medium text-slate-600 dark:text-slate-400 mb-1">
          Caption / Post Body
        </label>
        <textarea
          rows={4}
          value={content}
          onChange={(e) => setContent(e.target.value)}
          className="w-full px-3 py-2 rounded-lg border border-slate-300 bg-white dark:border-slate-700 dark:bg-slate-950 text-xs"
        />
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label className="block text-[11px] font-medium text-slate-600 dark:text-slate-400 mb-1">
            Hashtags
          </label>
          <input
            type="text"
            value={hashtagsText}
            onChange={(e) => setHashtagsText(e.target.value)}
            className="w-full px-3 py-1.5 rounded-lg border border-slate-300 bg-white dark:border-slate-700 dark:bg-slate-950 text-xs"
          />
        </div>
        <div>
          <label className="block text-[11px] font-medium text-slate-600 dark:text-slate-400 mb-1">
            Scheduled Date & Time
          </label>
          <input
            type="datetime-local"
            value={scheduledTime}
            onChange={(e) => setScheduledTime(e.target.value)}
            className="w-full px-3 py-1.5 rounded-lg border border-slate-300 bg-white dark:border-slate-700 dark:bg-slate-950 text-xs"
          />
        </div>
      </div>

      <div className="flex items-center justify-between gap-2">
        <CopyButton
          variant="card"
          text={formatPostPreviewForCopy({
            headline,
            content,
            call_to_action: cta,
            hashtags: hashtagsText,
          })}
          label="Copy Post"
          ariaLabel="Copy edited post headline, caption, CTA and hashtags"
          tooltip="Copy full post content"
        />
        <button
          type="submit"
          disabled={saving}
          className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-brand-600 hover:bg-brand-500 text-white text-xs font-semibold disabled:opacity-60"
        >
          {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Check className="w-3.5 h-3.5" />}
          Save Post Edits
        </button>
      </div>
    </form>
  );
}

export default function ChatWorkspacePage() {
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [strategies, setStrategies] = useState<BrandStrategySummary[]>([]);
  const [selectedStrategyId, setSelectedStrategyId] = useState<string>("");
  const [selectedPlatforms, setSelectedPlatforms] = useState<string[]>([]);
  const [timezone, setTimezone] = useState<string>("Asia/Kolkata");
  const [mediaStatus, setMediaStatus] = useState<MediaProviderStatus | null>(null);

  const [inputText, setInputText] = useState("");
  const [sending, setSending] = useState(false);
  const [streamingStatus, setStreamingStatus] = useState<string>("Thinking...");
  const [streamingText, setStreamingText] = useState<string>("");
  const [loadingSession, setLoadingSession] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showHistoryMobile, setShowHistoryMobile] = useState(false);

  // Attachment & Content Library picker state
  const [attachedAsset, setAttachedAsset] = useState<MediaAsset | null>(null);
  const [uploadingImage, setUploadingImage] = useState(false);
  const [libraryPickerPostId, setLibraryPickerPostId] = useState<string | null>(null);
  const [libraryAssets, setLibraryAssets] = useState<MediaAsset[]>([]);
  const [clipboardFallback, setClipboardFallback] = useState<{ message: string; text: string } | null>(null);

  const handleCopyError = useCallback((message: string, text: string) => {
    setError(message);
    setClipboardFallback({ message, text });
  }, []);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const postImageUploadRef = useRef<HTMLInputElement | null>(null);
  const [uploadTargetPostId, setUploadTargetPostId] = useState<string | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages, streamingText, sending]);

  const loadSessionDetail = useCallback(async (sessionId: string) => {
    setLoadingSession(true);
    try {
      const detail = await getChatSession(sessionId);
      setActiveSessionId(detail.id);
      setMessages(detail.messages || []);
      if (detail.strategy_id) setSelectedStrategyId(detail.strategy_id);
      const ctxTz = detail.context_json?.timezone;
      if (typeof ctxTz === "string" && ctxTz) setTimezone(ctxTz);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load chat session.");
    } finally {
      setLoadingSession(false);
    }
  }, []);

  const bootstrap = useCallback(async () => {
    setLoadingSession(true);
    try {
      const [sessList, stratList, imgStat] = await Promise.all([
        listChatSessions(),
        listBrandStrategies(0, 30),
        getMediaProviderStatus().catch(() => null),
      ]);
      setStrategies(stratList);
      setMediaStatus(imgStat);
      if (sessList.length > 0) {
        setSessions(sessList);
        await loadSessionDetail(sessList[0].id);
      } else {
        const defaultStrat = stratList[0];
        const created = await createChatSession({
          title: defaultStrat ? `${defaultStrat.brand_name} Workspace` : "New Brand Workspace Chat",
          strategy_id: defaultStrat?.strategy_id || null,
          brand_name: defaultStrat?.brand_name || null,
          timezone: "Asia/Kolkata",
        });
        setSessions([created]);
        setActiveSessionId(created.id);
        setMessages([]);
        if (defaultStrat) setSelectedStrategyId(defaultStrat.strategy_id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to initialize chat workspace.");
    } finally {
      setLoadingSession(false);
    }
  }, [loadSessionDetail]);

  useEffect(() => {
    bootstrap();
  }, [bootstrap]);

  const handleNewChat = async () => {
    setError(null);
    try {
      const created = await createChatSession({
        title: "New Brand Workspace Chat",
        strategy_id: selectedStrategyId || null,
        timezone,
      });
      setSessions((prev) => [created, ...prev]);
      setActiveSessionId(created.id);
      setMessages([]);
      setShowHistoryMobile(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create chat session.");
    }
  };

  const handleDeleteSession = async (id: string) => {
    try {
      await deleteChatSession(id);
      const remaining = sessions.filter((s) => s.id !== id);
      setSessions(remaining);
      if (activeSessionId === id) {
        if (remaining.length > 0) {
          await loadSessionDetail(remaining[0].id);
        } else {
          await handleNewChat();
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete chat session.");
    }
  };

  const handleBrandChange = async (newStratId: string) => {
    setSelectedStrategyId(newStratId);
    if (!activeSessionId) return;
    try {
      const updated = await setSessionBrand(activeSessionId, {
        strategy_id: newStratId || null,
        timezone,
      });
      setSessions((prev) => prev.map((s) => (s.id === updated.id ? updated : s)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to switch brand context.");
    }
  };

  const handleTimezoneChange = async (nextTz: string) => {
    setTimezone(nextTz);
    if (!activeSessionId) return;
    try {
      await setSessionBrand(activeSessionId, { timezone: nextTz });
    } catch {
      // non-blocking
    }
  };

  const handleSend = async (overrideText?: string) => {
    const text = (overrideText ?? inputText).trim();
    if (!text || sending) return;
    setError(null);
    setSending(true);
    setStreamingStatus("Thinking...");
    setStreamingText("");
    if (!overrideText) setInputText("");

    const tempUserId = `pending-user-${Date.now()}`;
    const optimisticUserMsg: ChatMessage = {
      id: tempUserId,
      session_id: activeSessionId || "pending",
      role: "user",
      content: text,
      structured_payload: attachedAsset ? { attachment_asset_id: attachedAsset.id } : null,
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimisticUserMsg]);

    let swappedTempUser = false;

    try {
      const res = await streamChatMessage(
        {
          session_id: activeSessionId,
          strategy_id: selectedStrategyId || null,
          message: text,
          platforms: selectedPlatforms.length > 0 ? selectedPlatforms : undefined,
          attachment_asset_id: attachedAsset?.id || null,
        },
        {
          onUserMessage: (sess, persistedUser) => {
            swappedTempUser = true;
            setActiveSessionId(sess.id);
            setSessions((prev) => {
              const exists = prev.some((s) => s.id === sess.id);
              return exists
                ? [sess, ...prev.filter((s) => s.id !== sess.id)]
                : [sess, ...prev];
            });
            setMessages((prev) =>
              prev.map((m) => (m.id === tempUserId ? persistedUser : m))
            );
          },
          onStatus: (label) => {
            setStreamingStatus(label || "Generating response...");
          },
          onDelta: (_delta, accumulated) => {
            setStreamingStatus("Generating response...");
            setStreamingText(accumulated);
          },
        }
      );

      setActiveSessionId(res.session.id);
      setAttachedAsset(null);
      setSessions((prev) => {
        const exists = prev.some((s) => s.id === res.session.id);
        return exists
          ? [res.session, ...prev.filter((s) => s.id !== res.session.id)]
          : [res.session, ...prev];
      });
      setMessages((prev) => {
        const next = swappedTempUser
          ? prev.map((m) => (m.id === res.user_message.id ? res.user_message : m))
          : prev.map((m) => (m.id === tempUserId ? res.user_message : m));
        return [...next, res.assistant_message];
      });
      if (res.session.strategy_id) {
        setSelectedStrategyId(res.session.strategy_id);
      }
    } catch (err) {
      if (!swappedTempUser) {
        setMessages((prev) => prev.filter((m) => m.id !== tempUserId));
        if (!overrideText) setInputText(text);
      }
      setError(err instanceof Error ? err.message : "Failed to send message.");
    } finally {
      setSending(false);
      setStreamingStatus("Thinking...");
      setStreamingText("");
    }
  };

  const handleConfirm = async (confirmationId: string | undefined, confirm: boolean) => {
    if (!activeSessionId || sending) return;
    setSending(true);
    setError(null);
    try {
      const reply = await confirmChatAction({
        session_id: activeSessionId,
        confirmation_id: confirmationId,
        confirm,
      });
      setMessages((prev) => [...prev, reply]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to process confirmation.");
    } finally {
      setSending(false);
    }
  };

  const handleInlineEditSave = async (updates: {
    post_id: string;
    headline: string;
    content: string;
    hashtags: string[];
    call_to_action: string;
    scheduled_time?: string;
  }) => {
    if (!activeSessionId) return;
    setError(null);
    try {
      const msg = await editPostInChat({
        session_id: activeSessionId,
        ...updates,
      });
      setMessages((prev) => [...prev, msg]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save post edits.");
    }
  };

  const uploadFileHelper = async (file: File, postId?: string) => {
    setUploadingImage(true);
    setError(null);
    try {
      const dataUrl = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ""));
        reader.onerror = () => reject(new Error("Could not read file."));
        reader.readAsDataURL(file);
      });
      const activeBrand = strategies.find((s) => s.strategy_id === selectedStrategyId)?.brand_name;
      const asset = await uploadMediaAsset({
        filename: file.name,
        mime_type: file.type || "image/png",
        data_base64: dataUrl,
        brand_name: activeBrand,
        strategy_id: selectedStrategyId || undefined,
        post_id: postId,
      });
      if (postId) {
        await handleSend(`Show my scheduled posts`);
      } else {
        setAttachedAsset(asset);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Image upload failed.");
    } finally {
      setUploadingImage(false);
    }
  };

  const openLibraryForPost = async (postId: string) => {
    setLibraryPickerPostId(postId);
    try {
      const list = await listMediaAssets();
      setLibraryAssets(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Content Library.");
    }
  };

  const attachLibraryAsset = async (assetId: string) => {
    if (!libraryPickerPostId) return;
    try {
      await attachMediaToPost(assetId, libraryPickerPostId);
      setLibraryPickerPostId(null);
      await handleSend("Show pending approvals");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to attach asset.");
    }
  };

  const renderStructuredPayload = (msg: ChatMessage) => {
    const p = msg.structured_payload;
    if (!p) return null;
    const type = String(p.type || "");

    if (type === "strategy_created") {
      return (
        <div className="mt-3 p-4 rounded-xl border border-emerald-300 bg-emerald-50 dark:border-emerald-500/30 dark:bg-emerald-500/10 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-emerald-700 dark:text-emerald-300">
              Brand Strategy Saved: {String(p.brand_name || "")}
            </span>
            <span className="text-xs font-semibold px-2 py-0.5 rounded bg-emerald-600 text-white">
              Score {String(p.critic_score ?? "-")}/10
            </span>
          </div>
          {Boolean(p.tagline) && (
            <p className="text-xs italic text-slate-700 dark:text-slate-300">
              Tagline: &ldquo;{String(p.tagline)}&rdquo;
            </p>
          )}
          <div className="pt-1 flex gap-2">
            <Link
              href={`/strategies/${String(p.strategy_id)}`}
              className="text-xs font-semibold text-brand-600 dark:text-brand-400 hover:underline"
            >
              View Full Strategy Report &rarr;
            </Link>
          </div>
        </div>
      );
    }

    if (type === "schedule_confirmation" && p.schedule && p.confirmation) {
      const sched = p.schedule as Record<string, unknown>;
      const conf = p.confirmation as Record<string, unknown>;
      return (
        <div className="mt-3 p-4 rounded-xl border border-brand-300 bg-brand-50/70 dark:border-brand-500/30 dark:bg-brand-500/10 space-y-3">
          <div className="flex items-center gap-2 text-xs font-semibold text-brand-700 dark:text-brand-300">
            <CalendarClock className="w-4 h-4" />
            <span>Recurring Schedule Summary</span>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs">
            <div className="p-2 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800">
              <span className="text-[10px] text-slate-500 block">Platform(s)</span>
              <span className="font-semibold capitalize">
                {Array.isArray(sched.platforms) ? sched.platforms.join(", ") : String(sched.platform)}
              </span>
            </div>
            <div className="p-2 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800">
              <span className="text-[10px] text-slate-500 block">Frequency</span>
              <span className="font-semibold capitalize">{String(sched.frequency)}</span>
            </div>
            <div className="p-2 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800">
              <span className="text-[10px] text-slate-500 block">Time & Timezone</span>
              <span className="font-semibold">
                {String(sched.preferred_time)} ({String(sched.timezone)})
              </span>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={sending}
              onClick={() => handleConfirm(String(conf.confirmation_id || ""), true)}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-brand-600 hover:bg-brand-500 text-white text-xs font-semibold"
            >
              <Check className="w-3.5 h-3.5" />
              Confirm & Save Schedule
            </button>
            <button
              type="button"
              disabled={sending}
              onClick={() => handleConfirm(String(conf.confirmation_id || ""), false)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 text-xs font-medium"
            >
              <X className="w-3.5 h-3.5" />
              Cancel
            </button>
          </div>
        </div>
      );
    }

    if (type === "content_batch_preview" && Array.isArray(p.posts)) {
      const conf = (p.confirmation || {}) as Record<string, unknown>;
      return (
        <div className="mt-3 space-y-3">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
            {(p.posts as Array<Record<string, unknown>>).slice(0, 7).map((item, idx) => (
              <div
                key={idx}
                className="p-3 rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900/70 space-y-1.5 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-bold uppercase text-brand-600 dark:text-brand-400">
                    Day {idx + 1} · {String(item.platform || "")}
                  </span>
                  <span className="text-[10px] text-slate-500">
                    {new Date(String(item.scheduled_time)).toLocaleDateString()}
                  </span>
                </div>
                {Boolean(item.headline) && (
                  <p className="font-semibold text-slate-900 dark:text-slate-100 line-clamp-1">
                    {String(item.headline)}
                  </p>
                )}
                <p className="text-slate-600 dark:text-slate-300 line-clamp-3 whitespace-pre-line">
                  {String(item.content || "")}
                </p>
                {Array.isArray(item.hashtags) && item.hashtags.length > 0 && (
                  <p className="text-[11px] text-brand-600 dark:text-brand-400 truncate">
                    {item.hashtags.map((t) => String(t)).join(" ")}
                  </p>
                )}
                <div className="pt-1 flex flex-wrap justify-end gap-1.5">
                  {formatVisualPromptForCopy(item) && (
                    <CopyButton
                      variant="card"
                      text={formatVisualPromptForCopy(item)}
                      label="Copy Prompt"
                      ariaLabel={`Copy Day ${idx + 1} visual prompt`}
                      tooltip="Copy complete visual generation prompt"
                      onCopyError={handleCopyError}
                    />
                  )}
                  <CopyButton
                    variant="card"
                    text={formatPostPreviewForCopy(item)}
                    label="Copy Caption"
                    ariaLabel={`Copy Day ${idx + 1} generated caption and hashtags`}
                    tooltip="Copy generated headline, caption, CTA & hashtags"
                    onCopyError={handleCopyError}
                  />
                </div>
              </div>
            ))}
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={sending}
              onClick={() => handleConfirm(String(conf.confirmation_id || ""), true)}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-brand-600 hover:bg-brand-500 text-white text-xs font-semibold"
            >
              <CheckCircle2 className="w-3.5 h-3.5" />
              Save {(p.posts as unknown[]).length} Posts to Approval Queue
            </button>
            <button
              type="button"
              disabled={sending}
              onClick={() => handleConfirm(String(conf.confirmation_id || ""), false)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 text-xs font-medium"
            >
              Discard Preview
            </button>
          </div>
        </div>
      );
    }

    if ((type === "post_list" || type === "post_card" || type === "post_card_confirm") && (Array.isArray(p.posts) || p.post)) {
      const list = Array.isArray(p.posts)
        ? (p.posts as Array<Record<string, unknown>>)
        : [p.post as Record<string, unknown>];
      const conf = (p.confirmation || null) as Record<string, unknown> | null;

      return (
        <div className="mt-3 space-y-2.5">
          {list.map((post) => {
            const mediaUrls = Array.isArray(post.media_urls) ? (post.media_urls as string[]) : [];
            const firstImage = mediaUrls[0];
            const visualPrompt = formatVisualPromptForCopy(post);
            return (
              <div
                key={String(post.id)}
                className="p-3.5 rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900/70 space-y-2 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="font-bold uppercase text-brand-600 dark:text-brand-400">
                      {String(post.platform || "")}
                    </span>
                    <StatusBadge status={String(post.status || "")} />
                    {post.publish_mode === "manual" && (
                      <span className="text-[10px] px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                        Manual Copy & Post
                      </span>
                    )}
                  </div>
                  <div className="flex flex-col sm:flex-row sm:items-center gap-1 sm:gap-3 text-[11px] text-slate-500">
                    {Boolean(post.created_at) && (
                      <span className="flex items-center gap-1">
                        <Clock className="w-3 h-3" />
                        Created: {new Date(String(post.created_at)).toLocaleString()}
                      </span>
                    )}
                    <span className="flex items-center gap-1">
                      <CalendarClock className="w-3 h-3" />
                      Scheduled:{" "}
                      {post.scheduled_time
                        ? new Date(String(post.scheduled_time)).toLocaleString()
                        : "Not scheduled"}
                    </span>
                  </div>
                </div>

                {Boolean(post.headline) && (
                  <p className="font-semibold text-slate-900 dark:text-slate-100">
                    {String(post.headline)}
                  </p>
                )}
                <p className="text-slate-700 dark:text-slate-300 whitespace-pre-line">
                  {String(post.content || "")}
                </p>
                {Boolean(post.call_to_action) && (
                  <p className="text-[11px] font-medium text-slate-600 dark:text-slate-400">
                    CTA: {String(post.call_to_action)}
                  </p>
                )}
                {Array.isArray(post.hashtags) && post.hashtags.length > 0 && (
                  <p className="text-[11px] text-brand-600 dark:text-brand-400 break-words">
                    {post.hashtags.map((t) => String(t)).join(" ")}
                  </p>
                )}

                {visualPrompt && (
                  <div className="p-2.5 rounded-lg bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700/70 space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                        Visual Concept
                      </span>
                      <CopyButton
                        variant="card"
                        text={visualPrompt}
                        label="Copy Prompt"
                        ariaLabel="Copy visual concept prompt"
                        tooltip="Copy visual concept prompt"
                        onCopyError={handleCopyError}
                      />
                    </div>
                    <p className="text-[11px] text-slate-600 dark:text-slate-300">{visualPrompt}</p>
                  </div>
                )}

                {firstImage ? (
                  <div className="pt-1 space-y-1">
                    <span className="text-[10px] font-semibold text-emerald-700 dark:text-emerald-300 block">
                      Image Attached
                    </span>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={resolveMediaPreviewUrl(firstImage)}
                      alt={String(post.headline || "Post visual")}
                      className="max-h-40 rounded-lg border border-slate-200 dark:border-slate-700 object-cover"
                    />
                  </div>
                ) : (
                  <div className="text-[11px] text-amber-700 dark:text-amber-300 bg-amber-500/10 border border-amber-500/20 rounded-lg px-2.5 py-1.5 flex items-center gap-1.5">
                    <ImageIcon className="w-3.5 h-3.5 shrink-0" />
                    <span>
                      No image attached
                      {mediaStatus && !mediaStatus.configured
                        ? " (image provider not configured — upload or select from Content Library later)"
                        : " — upload an image or select from Content Library"}
                    </span>
                  </div>
                )}

                <div className="text-[10px] text-slate-400 dark:text-slate-500 font-mono">
                  Post ID: {String(post.id)}
                </div>

                {Boolean(post.error_message) && (
                  <div className="p-2 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-700 dark:text-rose-300 flex items-start gap-2">
                    <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                    <span>{String(post.error_message)}</span>
                  </div>
                )}

                <div className="flex flex-wrap gap-2 pt-1">
                  <CopyButton
                    variant="card"
                    text={formatPostPreviewForCopy(post)}
                    label="Copy Post"
                    ariaLabel="Copy post caption and hashtags"
                    tooltip="Copy generated headline, caption, CTA & hashtags"
                    onCopyError={handleCopyError}
                  />
                  {post.status !== "published" && (
                    <>
                      <button
                        type="button"
                        onClick={() => handleSend(`Edit post ${String(post.id)}`)}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 text-[11px] font-medium"
                      >
                        <Edit3 className="w-3 h-3" />
                        Edit
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setUploadTargetPostId(String(post.id));
                          postImageUploadRef.current?.click();
                        }}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 text-[11px] font-medium"
                      >
                        <Upload className="w-3 h-3" />
                        Upload Image
                      </button>
                      <button
                        type="button"
                        onClick={() => openLibraryForPost(String(post.id))}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 text-[11px] font-medium"
                      >
                        <FolderOpen className="w-3 h-3" />
                        Library
                      </button>
                    </>
                  )}
                  {post.status === "pending_approval" && (
                    <button
                      type="button"
                      onClick={() => handleSend(`Approve post ${String(post.id)}`)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white text-[11px] font-semibold"
                    >
                      <Check className="w-3 h-3" />
                      Approve
                    </button>
                  )}
                </div>
              </div>
            );
          })}

          {conf && (
            <div className="flex flex-wrap gap-2 pt-1">
              <button
                type="button"
                disabled={sending}
                onClick={() => handleConfirm(String(conf.confirmation_id || ""), true)}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-brand-600 hover:bg-brand-500 text-white text-xs font-semibold"
              >
                <Check className="w-3.5 h-3.5" />
                Confirm Action
              </button>
              <button
                type="button"
                disabled={sending}
                onClick={() => handleConfirm(String(conf.confirmation_id || ""), false)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 text-xs font-medium"
              >
                Cancel
              </button>
            </div>
          )}
        </div>
      );
    }

    if (type === "post_editor" && p.post) {
      return (
        <InlinePostEditor
          post={p.post as Record<string, unknown>}
          onSave={handleInlineEditSave}
        />
      );
    }

    if (type === "image_generation_result" && p.image_result && p.post) {
      const img = p.image_result as Record<string, unknown>;
      const post = p.post as Record<string, unknown>;
      const preview = String(img.preview_url || "");
      const fullPrompt = formatVisualPromptForCopy(img) || formatVisualPromptForCopy(post);
      return (
        <div className="mt-3 p-4 rounded-xl border border-slate-200 bg-white dark:border-slate-700 dark:bg-slate-900/70 space-y-3 text-xs">
          {preview && (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={resolveMediaPreviewUrl(preview)}
              alt="Generated asset preview"
              className="max-h-56 rounded-lg border border-slate-200 dark:border-slate-700 object-cover"
            />
          )}
          {fullPrompt && (
            <div className="p-3 rounded-lg bg-amber-500/10 border border-amber-500/30 text-amber-800 dark:text-amber-300 space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <div className="font-semibold flex items-center gap-1.5">
                  <ImageIcon className="w-4 h-4" />
                  {preview
                    ? "Visual Generation Prompt"
                    : "Visual Prompt Ready (Upload or Select Existing Asset)"}
                </div>
                <CopyButton
                  variant="card"
                  text={fullPrompt}
                  label="Copy Prompt"
                  ariaLabel="Copy complete visual prompt"
                  tooltip="Copy complete visual prompt"
                  onCopyError={handleCopyError}
                />
              </div>
              <p className="text-[11px] opacity-90 whitespace-pre-line">{fullPrompt}</p>
            </div>
          )}
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => {
                setUploadTargetPostId(String(post.id));
                postImageUploadRef.current?.click();
              }}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-brand-600 hover:bg-brand-500 text-white text-xs font-semibold"
            >
              <Upload className="w-3.5 h-3.5" />
              Upload Image
            </button>
            <button
              type="button"
              onClick={() => openLibraryForPost(String(post.id))}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 text-xs font-medium"
            >
              <FolderOpen className="w-3.5 h-3.5" />
              Choose from Content Library
            </button>
          </div>
        </div>
      );
    }

    if (type === "action_confirmation" && p.confirmation) {
      const conf = p.confirmation as Record<string, unknown>;
      return (
        <div className="mt-3 p-3.5 rounded-xl border border-amber-300 bg-amber-50/70 dark:border-amber-500/30 dark:bg-amber-500/10 space-y-2.5">
          <p className="text-xs font-medium text-slate-800 dark:text-slate-200">
            {String(conf.summary || "")}
          </p>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={sending}
              onClick={() => handleConfirm(String(conf.confirmation_id || ""), true)}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-brand-600 hover:bg-brand-500 text-white text-xs font-semibold"
            >
              <Check className="w-3.5 h-3.5" />
              Confirm
            </button>
            <button
              type="button"
              disabled={sending}
              onClick={() => handleConfirm(String(conf.confirmation_id || ""), false)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 text-xs font-medium"
            >
              Cancel
            </button>
          </div>
        </div>
      );
    }

    return null;
  };

  return (
    <div className="flex-1 flex flex-col h-screen max-h-screen overflow-hidden">
      <Header
        title="AI Chat Workspace"
        subtitle="Manage brand strategy, recurring schedules, approvals, and content with natural language"
      />

      {/* Top Context Controls Bar */}
      <div className="px-4 sm:px-6 py-2.5 border-b border-slate-200 bg-slate-50 dark:border-slate-800/80 dark:bg-[#0b101b] flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setShowHistoryMobile((v) => !v)}
            className="md:hidden inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white dark:border-slate-700 dark:bg-slate-900 text-xs font-medium"
          >
            <MessageSquareText className="w-3.5 h-3.5" />
            Chats ({sessions.length})
          </button>

          <select
            aria-label="Active Brand Context"
            value={selectedStrategyId}
            onChange={(e) => handleBrandChange(e.target.value)}
            className="px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white dark:border-slate-700 dark:bg-slate-900 text-xs font-medium max-w-[210px]"
          >
            <option value="">All / Select Active Brand...</option>
            {strategies.map((s) => (
              <option key={s.strategy_id} value={s.strategy_id}>
                {s.brand_name} ({s.industry})
              </option>
            ))}
          </select>

          <select
            aria-label="Workspace Timezone"
            value={timezone}
            onChange={(e) => handleTimezoneChange(e.target.value)}
            className="px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white dark:border-slate-700 dark:bg-slate-900 text-xs font-medium"
          >
            {TIMEZONES.map((tz) => (
              <option key={tz} value={tz}>
                {tz}
              </option>
            ))}
          </select>

          <div className="flex items-center gap-1" role="group" aria-label="Target platform filter">
            {(["instagram", "facebook", "linkedin"] as const).map((plat) => {
              const active = selectedPlatforms.includes(plat);
              return (
                <button
                  key={plat}
                  type="button"
                  onClick={() =>
                    setSelectedPlatforms((prev) =>
                      prev.includes(plat) ? prev.filter((p) => p !== plat) : [...prev, plat]
                    )
                  }
                  aria-pressed={active}
                  title={`Toggle ${plat} target`}
                  className={`px-2 py-1 rounded-lg border text-[11px] font-semibold capitalize transition-colors ${
                    active
                      ? "bg-brand-600 text-white border-brand-600"
                      : "border-slate-300 bg-white text-slate-600 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300"
                  }`}
                >
                  {plat}
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex items-center gap-2 text-[11px] text-slate-500 dark:text-slate-400">
          {mediaStatus && !mediaStatus.configured && (
            <span className="hidden lg:inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-amber-500/10 text-amber-700 dark:text-amber-300 border border-amber-500/20">
              <ImageIcon className="w-3 h-3" />
              Image AI key not configured (upload/library active)
            </span>
          )}
          <button
            type="button"
            onClick={handleNewChat}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-brand-600 hover:bg-brand-500 text-white text-xs font-semibold"
          >
            <MessageSquarePlus className="w-3.5 h-3.5" />
            New Chat
          </button>
        </div>
      </div>

      {/* Main Split: Chat History Panel + Conversation Area */}
      <div className="flex-1 flex min-h-0 overflow-hidden relative">
        {/* Chat History Panel */}
        <aside
          className={`${
            showHistoryMobile ? "absolute inset-y-0 left-0 z-20 w-64 shadow-xl" : "hidden"
          } md:static md:block md:w-64 shrink-0 border-r border-slate-200 bg-white dark:border-slate-800/80 dark:bg-[#0a0e17] overflow-y-auto p-3 space-y-2`}
        >
          <div className="flex items-center justify-between px-2 py-1">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Chat History
            </span>
            {showHistoryMobile && (
              <button
                type="button"
                onClick={() => setShowHistoryMobile(false)}
                className="md:hidden p-1 text-slate-400"
              >
                <X className="w-4 h-4" />
              </button>
            )}
          </div>
          {sessions.map((sess) => {
            const active = sess.id === activeSessionId;
            return (
              <div
                key={sess.id}
                className={`group flex items-center justify-between gap-2 px-3 py-2 rounded-lg text-xs cursor-pointer transition-colors ${
                  active
                    ? "bg-brand-50 text-brand-700 border border-brand-200 dark:bg-brand-600/15 dark:text-brand-300 dark:border-brand-500/30"
                    : "text-slate-700 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800/50"
                }`}
                onClick={() => {
                  loadSessionDetail(sess.id);
                  setShowHistoryMobile(false);
                }}
              >
                <div className="min-w-0 flex-1">
                  <div className="font-medium truncate">{sess.title}</div>
                  {sess.brand_name && (
                    <div className="text-[10px] text-slate-500 truncate">{sess.brand_name}</div>
                  )}
                </div>
                <button
                  type="button"
                  aria-label="Delete chat session"
                  onClick={(e) => {
                    e.stopPropagation();
                    handleDeleteSession(sess.id);
                  }}
                  className="opacity-60 group-hover:opacity-100 p-1 rounded hover:text-rose-500"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            );
          })}
        </aside>

        {/* Conversation Workspace */}
        <div className="flex-1 flex flex-col min-w-0 bg-[#f8fafc] dark:bg-[#080c14]">
          {error && (
            <div className="mx-4 mt-3 p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-700 dark:text-rose-300 text-xs flex items-center justify-between">
              <div className="flex items-center gap-2">
                <XCircle className="w-4 h-4 shrink-0" />
                <span>{error}</span>
              </div>
              <button type="button" onClick={() => setError(null)} className="p-1">
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          )}

          {/* Message Feed */}
          <div className="flex-1 overflow-y-auto px-4 sm:px-6 py-5 space-y-5">
            {loadingSession ? (
              <div className="flex items-center justify-center py-20 text-slate-500 text-sm gap-2">
                <Loader2 className="w-4 h-4 animate-spin" />
                Loading workspace conversation...
              </div>
            ) : messages.length === 0 ? (
              <div className="max-w-3xl mx-auto py-8 space-y-6">
                <div className="p-6 rounded-2xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-[#0d1322] space-y-3">
                  <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-brand-500/10 text-brand-600 dark:text-brand-400 text-xs font-semibold">
                    <Sparkles className="w-3.5 h-3.5" />
                    BrandForge AI – Chat-First Automation Suite
                  </div>
                  <h2 className="text-xl font-bold text-slate-900 dark:text-white">
                    What would you like to build, schedule, or review today?
                  </h2>
                  <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-400 leading-relaxed">
                    Manage your entire brand strategy, daily recurring schedules, image assets,
                    approvals, and edits conversationally. Consequential actions always pause for
                    your confirmation.
                  </p>
                </div>

                <div>
                  <p className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2.5">
                    Try a command
                  </p>
                  <div className="flex flex-wrap gap-2">
                    {STARTER_PROMPTS.map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        onClick={() => handleSend(prompt)}
                        className="px-3.5 py-2 rounded-xl border border-slate-200 bg-white hover:border-brand-400 hover:bg-brand-50/40 dark:border-slate-800 dark:bg-[#0d1322] dark:hover:border-brand-500/50 text-xs font-medium text-slate-700 dark:text-slate-200 text-left transition-colors"
                      >
                        {prompt}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            ) : (
              <div className="max-w-4xl mx-auto space-y-5">
                {messages.map((msg) => {
                  const isUser = msg.role === "user";
                  return (
                    <div
                      key={msg.id}
                      className={`flex items-start gap-3 ${isUser ? "justify-end" : "justify-start"}`}
                    >
                      {!isUser && (
                        <div className="w-8 h-8 rounded-xl bg-gradient-to-tr from-brand-600 to-accent-purple flex items-center justify-center text-white shrink-0 shadow-sm">
                          <Bot className="w-4 h-4" />
                        </div>
                      )}

                      <div
                        className={`max-w-[88%] sm:max-w-[80%] rounded-2xl px-4 py-3 text-xs sm:text-sm leading-relaxed ${
                          isUser
                            ? "bg-brand-600 text-white shadow-sm"
                            : "bg-white border border-slate-200 text-slate-800 dark:bg-[#0d1322] dark:border-slate-800 dark:text-slate-100"
                        }`}
                      >
                        <div className="whitespace-pre-line">{msg.content}</div>
                        {!isUser && renderStructuredPayload(msg)}
                        <div
                          className={`mt-2 pt-1.5 flex justify-end ${
                            isUser ? "" : "border-t border-slate-100 dark:border-slate-800/70"
                          }`}
                        >
                          <CopyButton
                            text={
                              isUser
                                ? formatMessageForCopy(msg.content)
                                : formatAssistantMessageForCopy(msg)
                            }
                            variant={isUser ? "user" : "assistant"}
                            ariaLabel={isUser ? "Copy your message" : "Copy complete AI response"}
                            tooltip={
                              isUser
                                ? "Copy your prompt to clipboard"
                                : "Copy complete AI response"
                            }
                            onCopyError={handleCopyError}
                          />
                        </div>
                      </div>

                      {isUser && (
                        <div className="w-8 h-8 rounded-xl bg-slate-200 dark:bg-slate-800 flex items-center justify-center text-slate-700 dark:text-slate-200 shrink-0">
                          <User className="w-4 h-4" />
                        </div>
                      )}
                    </div>
                  );
                })}
                {sending && (
                  <div
                    className="flex items-start gap-3 justify-start"
                    role="status"
                    aria-live="polite"
                    aria-label={streamingStatus}
                  >
                    <div className="w-8 h-8 rounded-xl bg-gradient-to-tr from-brand-600 to-accent-purple flex items-center justify-center text-white shrink-0 shadow-sm">
                      <Bot className="w-4 h-4" />
                    </div>
                    <div className="max-w-[88%] sm:max-w-[80%] rounded-2xl px-4 py-3 text-xs sm:text-sm leading-relaxed bg-white border border-slate-200 text-slate-800 dark:bg-[#0d1322] dark:border-slate-800 dark:text-slate-100 space-y-2">
                      {streamingText ? (
                        <>
                          <div className="whitespace-pre-line">{streamingText}</div>
                          <div className="flex items-center gap-1.5 text-[11px] text-brand-600 dark:text-brand-400 font-medium">
                            <Loader2 className="w-3 h-3 animate-spin" />
                            <span>{streamingStatus}</span>
                          </div>
                        </>
                      ) : (
                        <div className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300 font-medium">
                          <Loader2 className="w-3.5 h-3.5 animate-spin text-brand-500" />
                          <span>{streamingStatus}</span>
                        </div>
                      )}
                    </div>
                  </div>
                )}
                <div ref={messagesEndRef} />
              </div>
            )}
          </div>

          {/* Composer Footer */}
          <div className="border-t border-slate-200 bg-white dark:border-slate-800/80 dark:bg-[#0a0e17] p-3 sm:p-4">
            <div className="max-w-4xl mx-auto space-y-2">
              {attachedAsset && (
                <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-brand-50 dark:bg-brand-500/15 border border-brand-200 dark:border-brand-500/30 text-xs">
                  <ImageIcon className="w-3.5 h-3.5 text-brand-600 dark:text-brand-400" />
                  <span className="truncate max-w-[200px]">{attachedAsset.filename}</span>
                  <button
                    type="button"
                    onClick={() => setAttachedAsset(null)}
                    aria-label="Remove attachment"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
              )}

              <div className="flex items-end gap-2">
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="image/png,image/jpeg,image/webp"
                  className="hidden"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file) uploadFileHelper(file);
                    e.target.value = "";
                  }}
                />
                <input
                  ref={postImageUploadRef}
                  type="file"
                  accept="image/png,image/jpeg,image/webp"
                  className="hidden"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file && uploadTargetPostId) {
                      uploadFileHelper(file, uploadTargetPostId);
                    }
                    setUploadTargetPostId(null);
                    e.target.value = "";
                  }}
                />

                <button
                  type="button"
                  disabled={uploadingImage}
                  onClick={() => fileInputRef.current?.click()}
                  title="Upload image attachment"
                  aria-label="Attach or upload image"
                  className="p-2.5 rounded-xl border border-slate-300 bg-slate-50 hover:bg-slate-100 text-slate-700 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 dark:hover:text-white shrink-0"
                >
                  {uploadingImage ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <Paperclip className="w-4 h-4" />
                  )}
                </button>

                <textarea
                  rows={1}
                  value={inputText}
                  onChange={(e) => setInputText(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      handleSend();
                    }
                  }}
                  placeholder="Ask BrandForge AI: e.g. 'Schedule Instagram posts every day at 9 AM' or 'Show pending approvals'..."
                  className="flex-1 resize-none px-3.5 py-2.5 rounded-xl border border-slate-300 bg-white dark:border-slate-700 dark:bg-slate-900 text-xs sm:text-sm focus:outline-none focus:ring-2 focus:ring-brand-500/40"
                />

                <button
                  type="button"
                  disabled={sending || !inputText.trim()}
                  onClick={() => handleSend()}
                  aria-label="Send message"
                  className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl bg-gradient-to-r from-brand-600 to-accent-purple text-white text-xs sm:text-sm font-semibold shadow-md shadow-brand-500/20 disabled:opacity-50 shrink-0"
                >
                  {sending ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <Send className="w-4 h-4" />
                  )}
                  <span className="hidden sm:inline">Send</span>
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Manual Copy Fallback Modal */}
      {clipboardFallback && (
        <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="w-full max-w-lg rounded-2xl bg-white dark:bg-[#0d1322] border border-slate-200 dark:border-slate-800 p-5 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100">
                Manual Copy Fallback
              </h3>
              <button
                type="button"
                aria-label="Close manual copy fallback"
                onClick={() => setClipboardFallback(null)}
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-xs text-rose-600 dark:text-rose-400">
              {clipboardFallback.message}
            </p>
            <textarea
              readOnly
              rows={6}
              value={clipboardFallback.text}
              onFocus={(e) => e.currentTarget.select()}
              className="w-full px-3 py-2 rounded-xl border border-slate-300 bg-slate-50 dark:border-slate-700 dark:bg-slate-900 text-xs font-mono"
            />
            <div className="flex justify-end">
              <button
                type="button"
                onClick={() => setClipboardFallback(null)}
                className="px-3.5 py-1.5 rounded-lg bg-brand-600 hover:bg-brand-500 text-white text-xs font-semibold"
              >
                Done
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Content Library Picker Modal */}
      {libraryPickerPostId && (
        <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="w-full max-w-lg rounded-2xl bg-white dark:bg-[#0d1322] border border-slate-200 dark:border-slate-800 p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold">Select Asset from Content Library</h3>
              <button type="button" onClick={() => setLibraryPickerPostId(null)}>
                <X className="w-4 h-4" />
              </button>
            </div>
            {libraryAssets.length === 0 ? (
              <p className="text-xs text-slate-500 py-6 text-center">
                No assets in Content Library yet. Upload an image first or add one on the Content Library page.
              </p>
            ) : (
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 max-h-72 overflow-y-auto">
                {libraryAssets.map((asset) => (
                  <button
                    key={asset.id}
                    type="button"
                    onClick={() => attachLibraryAsset(asset.id)}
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
