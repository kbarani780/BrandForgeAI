"use client";

import { Suspense, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { CheckCircle2, LogIn, ShieldCheck, Sparkles, XCircle } from "lucide-react";
import { verifyEmailToken } from "@/lib/api";

function VerifyEmailContent() {
  const searchParams = useSearchParams();
  const [token, setToken] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [verifiedMessage, setVerifiedMessage] = useState<string | null>(null);
  const autoSubmittedRef = useRef(false);

  const submitToken = async (rawToken: string) => {
    const cleanToken = rawToken.trim();
    if (!cleanToken) {
      setError("Please enter a valid verification token.");
      return;
    }
    setSubmitting(true);
    setError(null);
    setVerifiedMessage(null);
    try {
      const res = await verifyEmailToken(cleanToken);
      setVerifiedMessage(res.message || "Email verified successfully.");
      setToken("");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Verification failed. The link may be invalid or expired."
      );
    } finally {
      setSubmitting(false);
    }
  };

  useEffect(() => {
    const urlToken = searchParams.get("token");
    if (urlToken && !autoSubmittedRef.current) {
      autoSubmittedRef.current = true;
      if (typeof window !== "undefined") {
        window.history.replaceState(null, "", "/verify-email");
      }
      void submitToken(urlToken);
    }
  }, [searchParams]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting || verifiedMessage) return;
    await submitToken(token);
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-[#080c14] text-slate-100">
      <div className="w-full max-w-md p-6 sm:p-8 rounded-3xl bg-[#0d1322] border border-slate-800 shadow-2xl space-y-6">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-tr from-brand-600 via-brand-500 to-accent-purple flex items-center justify-center shrink-0">
            <Sparkles className="w-5 h-5 text-white" />
          </div>
          <div>
            <h1 className="text-lg font-bold text-white">Verify Email</h1>
            <p className="text-xs text-slate-400">
              BrandForge AI single-use email verification
            </p>
          </div>
        </div>

        {error && (
          <div
            role="alert"
            className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 flex items-start gap-2"
          >
            <XCircle className="w-4 h-4 shrink-0 mt-0.5" />
            <div className="space-y-1">
              <p>{error}</p>
              <p className="text-slate-400">
                If your token has expired, return to the{" "}
                <Link href="/login" className="text-brand-400 hover:text-brand-300 underline">
                  Sign In page
                </Link>{" "}
                to request a new verification email.
              </p>
            </div>
          </div>
        )}

        {verifiedMessage ? (
          <div
            role="status"
            className="p-4 rounded-2xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-200 space-y-3"
          >
            <div className="flex items-center gap-2 font-semibold text-emerald-300 text-sm">
              <CheckCircle2 className="w-5 h-5 shrink-0" />
              <span>Email Verified</span>
            </div>
            <p className="leading-relaxed">
              {verifiedMessage} You can now sign in to your BrandForge AI account.
            </p>
            <Link
              href="/login"
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-brand-600 hover:bg-brand-500 text-white font-semibold"
            >
              <LogIn className="w-4 h-4" />
              Continue to Sign In
            </Link>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-4">
            <label className="block space-y-1.5 text-xs">
              <span className="text-slate-300 font-medium">Verification Token</span>
              <input
                type="text"
                required
                value={token}
                onChange={(e) => setToken(e.target.value)}
                placeholder="Paste your verification token"
                className="w-full px-3.5 py-2.5 rounded-xl bg-slate-950 border border-slate-700 text-slate-100 font-mono placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-brand-500/60 focus:border-brand-500"
              />
            </label>
            <button
              type="submit"
              disabled={submitting}
              className="w-full py-2.5 px-4 rounded-xl bg-brand-600 hover:bg-brand-500 text-white text-sm font-semibold flex items-center justify-center gap-2 disabled:opacity-50"
            >
              <ShieldCheck className="w-4 h-4" />
              {submitting ? "Verifying..." : "Verify Email"}
            </button>
          </form>
        )}

        <div className="pt-4 border-t border-slate-800 text-center text-xs">
          <Link href="/login" className="text-brand-400 hover:text-brand-300 font-medium">
            Back to Sign In
          </Link>
        </div>
      </div>
    </div>
  );
}

export default function VerifyEmailPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen flex items-center justify-center p-4 bg-[#080c14] text-slate-400 text-xs">
          Loading email verification...
        </div>
      }
    >
      <VerifyEmailContent />
    </Suspense>
  );
}
