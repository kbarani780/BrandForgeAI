import assert from "node:assert/strict";
import test from "node:test";
import {
  copyTextToClipboard,
  formatAssistantMessageForCopy,
  formatMessageForCopy,
  formatPostPreviewForCopy,
  formatVisualPromptForCopy,
} from "../src/lib/clipboard.ts";

test("formatMessageForCopy preserves headings, bullets, numbered lists, URLs, and paragraphs", () => {
  const input =
    "# Brand Launch Summary\r\n\r\n" +
    "- Clear positioning hook\r\n" +
    "- Consistent tone of voice\r\n\r\n" +
    "1. Approve the draft\r\n" +
    "2. Schedule via https://brandforge.example.com/calendar   \r\n\r\n" +
    "Ready for review.\n\n";

  const expected =
    "# Brand Launch Summary\n\n" +
    "- Clear positioning hook\n" +
    "- Consistent tone of voice\n\n" +
    "1. Approve the draft\n" +
    "2. Schedule via https://brandforge.example.com/calendar\n\n" +
    "Ready for review.";

  assert.equal(formatMessageForCopy(input), expected);
});

test("formatMessageForCopy handles long multi-paragraph AI responses with Unicode completely", () => {
  const paragraphs = Array.from(
    { length: 20 },
    (_, idx) =>
      `Paragraph ${idx + 1} — Strategy detail with Unicode ✨🚀 café & bullets:\n• Action item ${idx + 1}a\n• Action item ${idx + 1}b`
  );
  const longText = `# Complete Growth Blueprint\n\n${paragraphs.join("\n\n")}\n\nhttps://example.com/guide`;
  const formatted = formatMessageForCopy(longText);

  assert.equal(formatted, longText);
  assert.ok(formatted.startsWith("# Complete Growth Blueprint"));
  assert.ok(formatted.includes("Paragraph 10 — Strategy detail with Unicode ✨🚀 café"));
  assert.ok(formatted.endsWith("https://example.com/guide"));
});

test("formatAssistantMessageForCopy copies complete AI response including structured posts and visual prompts, not just the heading", () => {
  const aiMessage = {
    content: "Created **2 Draft** post(s) for **Instagram, Facebook** (Brand: **EcoPulse**).",
    structured_payload: {
      type: "post_list",
      posts: [
        {
          id: "post-uuid-1",
          platform: "instagram",
          status: "draft",
          headline: "Solar Precision Headline",
          content: "First paragraph of the Instagram caption.\n\nSecond paragraph with deeper insight.",
          call_to_action: "Save this post for your team.",
          hashtags: ["#EcoPulse", "#CleanTech"],
          image_metadata: {
            prompt: "Sunlit editorial scene of an autonomous solar robot among green rows, crisp studio lighting.",
          },
        },
        {
          id: "post-uuid-2",
          platform: "facebook",
          status: "draft",
          headline: "Community Farm Update",
          content: "Conversational Facebook story paragraph.\n\nQuestion for organic growers.",
          call_to_action: "Share your thoughts in the comments!",
          hashtags: ["#OrganicFarming", "#SolarTech"],
        },
      ],
    },
  };

  const fullCopied = formatAssistantMessageForCopy(aiMessage);
  assert.ok(fullCopied.includes("Created **2 Draft** post(s)"));
  assert.ok(fullCopied.includes("Solar Precision Headline"));
  assert.ok(fullCopied.includes("First paragraph of the Instagram caption.\n\nSecond paragraph with deeper insight."));
  assert.ok(fullCopied.includes("Save this post for your team."));
  assert.ok(fullCopied.includes("#EcoPulse #CleanTech"));
  assert.ok(fullCopied.includes("Visual Prompt: Sunlit editorial scene of an autonomous solar robot"));
  assert.ok(fullCopied.includes("Community Farm Update"));
  assert.ok(fullCopied.includes("Conversational Facebook story paragraph."));
  assert.ok(fullCopied.includes("Share your thoughts in the comments!"));
  assert.ok(!fullCopied.includes("post-uuid-1"));
});

test("formatPostPreviewForCopy extracts complete headline, multi-paragraph caption, CTA, hashtags, and Unicode", () => {
  const postCard = {
    id: "abc-123",
    platform: "instagram",
    status: "pending_approval",
    publish_mode: "manual",
    scheduled_time: "2026-12-10T09:00:00Z",
    headline: "Farming Powered by Sun ☀️",
    content: "Line one of caption — clear hook.\n\nLine two with bullet points:\n- Benefit A\n- Benefit B",
    call_to_action: "Save this post for your next season →",
    hashtags: ["#EcoPulse", "CleanTech", "#SolarFarming"],
  };

  const formatted = formatPostPreviewForCopy(postCard);
  assert.equal(
    formatted,
    "Farming Powered by Sun ☀️\n\nLine one of caption — clear hook.\n\nLine two with bullet points:\n- Benefit A\n- Benefit B\n\nSave this post for your next season →\n\n#EcoPulse #CleanTech #SolarFarming"
  );
  assert.ok(!formatted.includes("pending_approval"));
  assert.ok(!formatted.includes("Manual Copy & Post"));
});

test("formatPostPreviewForCopy supports caption fallback and string hashtags", () => {
  const formatted = formatPostPreviewForCopy({
    title: "Launch Headline",
    caption: "Full body from caption field.\n\nSecond paragraph.",
    cta: "Visit https://brandforge.example.com",
    hashtags: "BrandForge, AIAutomation #Growth",
  });

  assert.equal(
    formatted,
    "Launch Headline\n\nFull body from caption field.\n\nSecond paragraph.\n\nVisit https://brandforge.example.com\n\n#BrandForge #AIAutomation #Growth"
  );
});

test("formatVisualPromptForCopy copies complete long visual prompt from start to end", () => {
  const longPrompt =
    "Editorial studio photograph for BrandForge AI ✨ featuring clean minimalist geometric lighting, " +
    "warm amber accents over crisp slate surfaces, high-contrast depth of field, botanical foreground framing, " +
    "balanced 1:1 composition with generous breathing room for visual storytelling — zero text overlays, " +
    "ultra-sharp focus from edge to edge, natural sunlight streaming from top-left across brushed titanium hardware " +
    "and organic textures. End of complete visual prompt token 999.";

  const copied = formatVisualPromptForCopy({
    image_metadata: {
      prompt: longPrompt,
    },
  });

  assert.equal(copied, longPrompt);
  assert.ok(copied.startsWith("Editorial studio photograph"));
  assert.ok(copied.endsWith("End of complete visual prompt token 999."));
});

test("copyTextToClipboard uses navigator.clipboard.writeText for complete text when available", async () => {
  const multiParagraph = "Heading ✨\n\n- Bullet 1\n- Bullet 2\n\nClosing paragraph.";
  let captured = "";
  const result = await copyTextToClipboard(multiParagraph, {
    clipboard: {
      writeText: async (text) => {
        captured = text;
      },
    },
    doc: null,
  });

  assert.equal(result.ok, true);
  assert.equal(result.method, "clipboard");
  assert.equal(captured, multiParagraph);
});

test("copyTextToClipboard fallback copies complete long multi-paragraph Unicode content cleanly", async () => {
  const longFallbackText =
    "Complete AI Strategy Headline ✨\n\n" +
    Array.from({ length: 15 }, (_, i) => `Section ${i + 1}: Café telemetry & bullets — ✔ item ${i + 1}`).join("\n\n") +
    "\n\nFinal CTA & #Hashtag";
  let removed = false;
  const fakeTextarea = {
    value: "",
    style: {},
    parentNode: {
      removeChild: () => {
        removed = true;
      },
    },
    setAttribute: () => {},
    focus: () => {},
    select: () => {},
    setSelectionRange: () => {},
  };

  const result = await copyTextToClipboard(longFallbackText, {
    clipboard: {
      writeText: async () => {
        throw new Error("Permission denied");
      },
    },
    doc: {
      createElement: () => fakeTextarea,
      body: {
        appendChild: () => fakeTextarea,
      },
      execCommand: (cmd) => cmd === "copy",
    },
  });

  assert.equal(result.ok, true);
  assert.equal(result.method, "execCommand");
  assert.equal(fakeTextarea.value, longFallbackText);
  assert.equal(removed, true);
});

test("copyTextToClipboard returns clear error when both Clipboard API and fallback fail", async () => {
  const result = await copyTextToClipboard("Blocked text", {
    clipboard: {
      writeText: async () => {
        throw new Error("NotAllowedError");
      },
    },
    doc: null,
  });

  assert.equal(result.ok, false);
  assert.equal(result.method, "none");
  assert.match(result.error || "", /NotAllowedError/);
});

test("copyTextToClipboard rejects empty text safely", async () => {
  const result = await copyTextToClipboard("", { clipboard: null, doc: null });
  assert.equal(result.ok, false);
  assert.equal(result.method, "none");
});
