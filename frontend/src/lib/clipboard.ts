export interface ClipboardWriteResult {
  ok: boolean;
  method: "clipboard" | "execCommand" | "none";
  error?: string;
}

export interface ClipboardEnv {
  clipboard?: {
    writeText?: (text: string) => Promise<void>;
  } | null;
  doc?: Pick<Document, "createElement" | "body" | "execCommand"> | null;
}

/**
 * Normalizes a chat message for plain-text clipboard copying while preserving
 * paragraphs, headings, bullet points, numbered lists, URLs, and Unicode cleanly.
 */
export function formatMessageForCopy(content: string): string {
  return (content || "")
    .replace(/\r\n?/g, "\n")
    .replace(/[ \t]+\n/g, "\n")
    .trim();
}

function readStringField(...candidates: unknown[]): string {
  for (const candidate of candidates) {
    if (typeof candidate === "string") {
      const normalized = formatMessageForCopy(candidate);
      if (normalized) return normalized;
    }
  }
  return "";
}

function normalizeHashtagList(raw: unknown): string[] {
  if (Array.isArray(raw)) {
    return raw
      .map((tag) => String(tag || "").trim())
      .filter(Boolean)
      .map((tag) => (tag.startsWith("#") ? tag : `#${tag}`));
  }
  if (typeof raw === "string" && raw.trim()) {
    return raw
      .split(/[\s,]+/)
      .map((tag) => tag.trim())
      .filter(Boolean)
      .map((tag) => (tag.startsWith("#") ? tag : `#${tag}`));
  }
  return [];
}

/**
 * Extracts only the generated social post copy (headline, full caption, CTA, hashtags)
 * from a chat preview card, excluding UI badges, timestamps, and action labels.
 */
export function formatPostPreviewForCopy(post: {
  headline?: unknown;
  title?: unknown;
  content?: unknown;
  caption?: unknown;
  body?: unknown;
  text?: unknown;
  call_to_action?: unknown;
  cta?: unknown;
  hashtags?: unknown;
}): string {
  const sections: string[] = [];

  const headline = readStringField(post.headline, post.title);
  if (headline) sections.push(headline);

  const body = readStringField(post.content, post.caption, post.body, post.text);
  if (body) sections.push(body);

  const cta = readStringField(post.call_to_action, post.cta);
  if (cta) sections.push(cta);

  const tags = normalizeHashtagList(post.hashtags);
  if (tags.length > 0) {
    sections.push(tags.join(" "));
  }

  return sections.join("\n\n");
}

/**
 * Extracts the complete visual generation prompt from a prompt string or post/image metadata object.
 */
export function formatVisualPromptForCopy(input: unknown): string {
  if (typeof input === "string") {
    return formatMessageForCopy(input);
  }
  if (input && typeof input === "object") {
    const obj = input as Record<string, unknown>;
    const imgMeta =
      obj.image_metadata && typeof obj.image_metadata === "object"
        ? (obj.image_metadata as Record<string, unknown>)
        : null;
    return readStringField(
      obj.prompt,
      obj.visual_prompt,
      obj.visualPrompt,
      imgMeta?.prompt,
      imgMeta?.visual_prompt
    );
  }
  return "";
}

/**
 * Builds the complete plain-text representation of an AI assistant response,
 * combining the main message text with any generated posts, visual prompts,
 * strategy summaries, or schedule summaries rendered inside the same message bubble
 * (excluding UI-only action labels, buttons, and internal IDs).
 */
export function formatAssistantMessageForCopy(msg: {
  content?: unknown;
  structured_payload?: Record<string, unknown> | null;
}): string {
  const sections: string[] = [];
  const mainText = typeof msg.content === "string" ? formatMessageForCopy(msg.content) : "";
  if (mainText) {
    sections.push(mainText);
  }

  const p = msg.structured_payload;
  if (!p || typeof p !== "object") {
    return sections.join("\n\n");
  }

  const type = String(p.type || "");

  if (type === "strategy_created") {
    const lines: string[] = [];
    if (p.brand_name) lines.push(`Brand: ${String(p.brand_name)}`);
    if (p.industry) lines.push(`Industry: ${String(p.industry)}`);
    if (p.critic_score !== undefined && p.critic_score !== null) {
      lines.push(`Critic Score: ${String(p.critic_score)}/10`);
    }
    if (p.tagline) lines.push(`Tagline: ${String(p.tagline)}`);
    if (p.tone_of_voice) lines.push(`Tone of Voice: ${String(p.tone_of_voice)}`);
    if (lines.length > 0) sections.push(lines.join("\n"));
    return sections.join("\n\n");
  }

  if (type === "schedule_confirmation" && p.schedule && typeof p.schedule === "object") {
    const sched = p.schedule as Record<string, unknown>;
    const platformsLabel = Array.isArray(sched.platforms)
      ? sched.platforms.map((item) => String(item)).join(", ")
      : String(sched.platform || "");
    const lines = [
      "Recurring Schedule Summary",
      platformsLabel ? `- Platform(s): ${platformsLabel}` : "",
      sched.frequency ? `- Frequency: ${String(sched.frequency)}` : "",
      sched.preferred_time
        ? `- Time & Timezone: ${String(sched.preferred_time)} (${String(sched.timezone || "UTC")})`
        : "",
    ].filter(Boolean);
    if (lines.length > 0) sections.push(lines.join("\n"));
    return sections.join("\n\n");
  }

  if (type === "image_generation_result") {
    const imgResult =
      p.image_result && typeof p.image_result === "object"
        ? (p.image_result as Record<string, unknown>)
        : null;
    const promptText = formatVisualPromptForCopy(imgResult || p.post);
    if (promptText) {
      sections.push(`Visual Prompt:\n${promptText}`);
    }
    if (p.post && typeof p.post === "object") {
      const postCopy = formatPostPreviewForCopy(p.post as Record<string, unknown>);
      if (postCopy) sections.push(postCopy);
    }
    return sections.join("\n\n");
  }

  const rawPosts = Array.isArray(p.posts)
    ? (p.posts as Array<Record<string, unknown>>)
    : p.post && typeof p.post === "object"
      ? [p.post as Record<string, unknown>]
      : [];

  if (rawPosts.length > 0) {
    const postBlocks: string[] = [];
    rawPosts.forEach((post, idx) => {
      const postText = formatPostPreviewForCopy(post);
      const visualPrompt = formatVisualPromptForCopy(post);
      const platformName = typeof post.platform === "string" ? post.platform.toUpperCase() : "";
      const header =
        type === "content_batch_preview"
          ? `[Day ${idx + 1}${platformName ? ` · ${platformName}` : ""}]`
          : platformName && rawPosts.length > 1
            ? `[${platformName}]`
            : "";

      const parts: string[] = [];
      if (header) parts.push(header);
      if (postText) parts.push(postText);
      if (visualPrompt) parts.push(`Visual Prompt: ${visualPrompt}`);
      if (typeof post.platform_post_url === "string" && post.platform_post_url.trim()) {
        parts.push(`URL: ${post.platform_post_url.trim()}`);
      }
      if (parts.length > 0) {
        postBlocks.push(parts.join("\n\n"));
      }
    });
    if (postBlocks.length > 0) {
      sections.push(postBlocks.join("\n\n---\n\n"));
    }
    return sections.join("\n\n");
  }

  if (type === "action_confirmation" && p.confirmation && typeof p.confirmation === "object") {
    const summary = readStringField((p.confirmation as Record<string, unknown>).summary);
    if (summary && !mainText.includes(summary)) {
      sections.push(summary);
    }
  }

  return sections.join("\n\n");
}

function tryExecCommandFallback(
  text: string,
  doc?: Pick<Document, "createElement" | "body" | "execCommand"> | null
): boolean {
  if (!doc || !doc.body || typeof doc.createElement !== "function") {
    return false;
  }

  const textarea = doc.createElement("textarea");
  textarea.value = text;
  textarea.setAttribute("readonly", "");
  textarea.style.position = "fixed";
  textarea.style.top = "0";
  textarea.style.left = "0";
  textarea.style.width = "1px";
  textarea.style.height = "1px";
  textarea.style.padding = "0";
  textarea.style.border = "none";
  textarea.style.outline = "none";
  textarea.style.boxShadow = "none";
  textarea.style.background = "transparent";
  textarea.style.opacity = "0";

  doc.body.appendChild(textarea);
  try {
    textarea.focus();
    textarea.select();
    if (typeof textarea.setSelectionRange === "function") {
      textarea.setSelectionRange(0, text.length);
    }
    if (typeof doc.execCommand !== "function") {
      return false;
    }
    return Boolean(doc.execCommand("copy"));
  } catch {
    return false;
  } finally {
    if (textarea.parentNode) {
      textarea.parentNode.removeChild(textarea);
    }
  }
}

/**
 * Copies plain text using navigator.clipboard.writeText when available and permitted,
 * falling back cleanly to document.execCommand('copy') when unsupported or blocked.
 */
export async function copyTextToClipboard(
  text: string,
  env?: ClipboardEnv
): Promise<ClipboardWriteResult> {
  if (!text) {
    return {
      ok: false,
      method: "none",
      error: "Nothing available to copy.",
    };
  }

  const clipboardApi =
    env && "clipboard" in env
      ? env.clipboard
      : typeof navigator !== "undefined"
        ? navigator.clipboard
        : null;

  const docObj =
    env && "doc" in env
      ? env.doc
      : typeof document !== "undefined"
        ? document
        : null;

  let clipboardErrorDetail = "";

  if (clipboardApi && typeof clipboardApi.writeText === "function") {
    try {
      await clipboardApi.writeText(text);
      return { ok: true, method: "clipboard" };
    } catch (err) {
      clipboardErrorDetail =
        err instanceof Error && err.message ? err.message : "Clipboard permission denied";
    }
  }

  if (tryExecCommandFallback(text, docObj)) {
    return { ok: true, method: "execCommand" };
  }

  return {
    ok: false,
    method: "none",
    error: clipboardErrorDetail
      ? `Clipboard access failed (${clipboardErrorDetail}). Copy the text manually using the fallback box.`
      : "Clipboard access is unavailable in this browser. Copy the text manually using the fallback box.",
  };
}
