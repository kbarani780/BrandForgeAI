"use client";

import { useEffect, useRef, useState } from "react";
import { AlertCircle, Check, Copy } from "lucide-react";
import { copyTextToClipboard } from "@/lib/clipboard";

export type CopyButtonVariant = "assistant" | "user" | "card";

export interface CopyButtonProps {
  text: string;
  label?: string;
  copiedLabel?: string;
  ariaLabel?: string;
  tooltip?: string;
  resetDelayMs?: number;
  variant?: CopyButtonVariant;
  className?: string;
  onCopyError?: (errorMessage: string, fallbackText: string) => void;
}

export function CopyButton({
  text,
  label = "Copy",
  copiedLabel = "Copied!",
  ariaLabel = "Copy text to clipboard",
  tooltip = "Copy to clipboard",
  resetDelayMs = 2000,
  variant = "assistant",
  className = "",
  onCopyError,
}: CopyButtonProps) {
  const [status, setStatus] = useState<"idle" | "copied" | "error">("idle");
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    return () => {
      if (timerRef.current) {
        clearTimeout(timerRef.current);
      }
    };
  }, []);

  const handleClick = async () => {
    if (timerRef.current) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }

    const result = await copyTextToClipboard(text);
    if (result.ok) {
      setStatus("copied");
      timerRef.current = setTimeout(() => {
        setStatus("idle");
        timerRef.current = null;
      }, resetDelayMs);
    } else {
      setStatus("error");
      onCopyError?.(result.error || "Unable to copy text to clipboard.", text);
      timerRef.current = setTimeout(() => {
        setStatus("idle");
        timerRef.current = null;
      }, resetDelayMs);
    }
  };

  const baseStyles: Record<CopyButtonVariant, string> = {
    assistant:
      "px-2.5 py-1 rounded-md border border-slate-200 bg-slate-50/90 text-slate-600 hover:text-slate-900 hover:bg-slate-100 dark:border-slate-700/80 dark:bg-slate-900/70 dark:text-slate-300 dark:hover:text-white dark:hover:bg-slate-800 text-[11px]",
    user:
      "px-2 py-0.5 rounded-md bg-white/15 hover:bg-white/25 text-white/90 hover:text-white border border-white/20 text-[11px]",
    card:
      "px-2.5 py-1 rounded-md border border-slate-300 bg-white text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800 text-[11px]",
  };

  const statusOverride =
    status === "copied"
      ? variant === "user"
        ? "bg-emerald-500/30 border-emerald-200/60 text-white"
        : "border-emerald-300 bg-emerald-50 text-emerald-700 dark:border-emerald-500/40 dark:bg-emerald-500/15 dark:text-emerald-300"
      : status === "error"
        ? variant === "user"
          ? "bg-rose-500/35 border-rose-200/70 text-white"
          : "border-rose-300 bg-rose-50 text-rose-700 dark:border-rose-500/40 dark:bg-rose-500/15 dark:text-rose-300"
        : "";

  const displayLabel =
    status === "copied" ? copiedLabel : status === "error" ? "Failed" : label;

  return (
    <button
      type="button"
      onClick={handleClick}
      aria-label={ariaLabel}
      title={status === "copied" ? copiedLabel : tooltip}
      className={`inline-flex items-center gap-1 font-medium transition-colors select-none ${baseStyles[variant]} ${statusOverride} ${className}`}
    >
      {status === "copied" ? (
        <Check className="w-3 h-3 shrink-0" aria-hidden="true" />
      ) : status === "error" ? (
        <AlertCircle className="w-3 h-3 shrink-0" aria-hidden="true" />
      ) : (
        <Copy className="w-3 h-3 shrink-0" aria-hidden="true" />
      )}
      <span>{displayLabel}</span>
    </button>
  );
}
