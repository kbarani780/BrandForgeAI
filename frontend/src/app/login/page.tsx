"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  CheckCircle2,
  Eye,
  EyeOff,
  HelpCircle,
  KeyRound,
  LayoutDashboard,
  Lock,
  LogIn,
  MailCheck,
  Rocket,
  ShieldCheck,
  Sparkles,
  UserPlus,
  XCircle,
} from "lucide-react";
import { useAuth } from "@/components/AuthContext";
import { fetchAuthPublicConfig, loginWithPassword, resendVerificationEmail } from "@/lib/api";

const GETTING_STARTED_STEPS = [
  {
    step: "Step 1 – Create your account",
    description:
      "Enter your name, email address and a strong password on the registration page.",
    icon: UserPlus,
  },
  {
    step: "Step 2 – Verify your email",
    description:
      "If email verification is enabled and configured, check your inbox and follow the verification link.",
    icon: MailCheck,
  },
  {
    step: "Step 3 – Sign in",
    description:
      "Return to the login page and sign in using your registered email address and password.",
    icon: LogIn,
  },
  {
    step: "Step 4 – Access your workspace",
    description:
      "Once authenticated, access your dashboard and the brands assigned to your account.",
    icon: LayoutDashboard,
  },
  {
    step: "Step 5 – Start building your brand",
    description:
      "Explore AI content generation, brand strategies, calendar, media library and available automation features according to your permissions.",
    icon: Rocket,
  },
];

const LOGIN_FAQ = [
  {
    question: "How do I create an account?",
    answer:
      "Use public registration when available, or request an invitation from the BrandForge AI administrator.",
  },
  {
    question: "I forgot my password. What should I do?",
    answer: "Select Forgot Password and follow the password-reset instructions.",
  },
  {
    question: "Why do I need to verify my email?",
    answer:
      "Email verification helps confirm ownership of your email address when verification is enabled.",
  },
  {
    question: "Why can't I see a particular brand?",
    answer:
      "Your access depends on the permissions and brand memberships assigned to your account.",
  },
  {
    question: "I have an invitation. How do I join?",
    answer: "Open the invitation link, accept the invitation and sign in.",
  },
];

export default function LoginPage() {
  const router = useRouter();
  const { refreshAuth } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [needsVerification, setNeedsVerification] = useState(false);
  const [resending, setResending] = useState(false);
  const [resendMessage, setResendMessage] = useState<string | null>(null);
  const [publicSignupEnabled, setPublicSignupEnabled] = useState<boolean | null>(null);

  useEffect(() => {
    let active = true;
    fetchAuthPublicConfig()
      .then((cfg) => {
        if (active) setPublicSignupEnabled(Boolean(cfg.public_signup_enabled));
      })
      .catch(() => {
        if (active) setPublicSignupEnabled(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    setNeedsVerification(false);
    setResendMessage(null);
    try {
      await loginWithPassword(email.trim(), password);
      await refreshAuth();
      router.replace("/chat");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Unable to sign in.";
      setError(msg);
      if (msg.toLowerCase().includes("verify your email")) {
        setNeedsVerification(true);
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleResendVerification = async () => {
    const cleanEmail = email.trim();
    if (!cleanEmail) {
      setError("Enter your email address above first, then select Resend verification email.");
      return;
    }
    setResending(true);
    setResendMessage(null);
    try {
      const res = await resendVerificationEmail(cleanEmail);
      setResendMessage(res.message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to resend verification email.");
    } finally {
      setResending(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#080c14] text-slate-100 py-8 px-4 sm:px-6 lg:px-8 flex items-center justify-center">
      <div className="w-full max-w-6xl space-y-8">
        {/* Top Grid: Prominent Login Card + Onboarding Guide */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          {/* Left Column: Prominent Sign-In Form */}
          <section
            aria-labelledby="login-heading"
            className="lg:col-span-5 p-6 sm:p-8 rounded-3xl bg-[#0d1322] border border-slate-800 shadow-2xl space-y-6"
          >
            <div className="space-y-2">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-gradient-to-tr from-brand-600 via-brand-500 to-accent-purple flex items-center justify-center shadow-lg shadow-brand-500/20 shrink-0">
                  <Sparkles className="w-5 h-5 text-white" />
                </div>
                <div>
                  <h1 id="login-heading" className="text-xl font-bold text-white tracking-tight">
                    Welcome to BrandForge AI
                  </h1>
                  <p className="text-xs font-medium text-brand-400">
                    Your Brand. Powered by AI. Automated for Growth.
                  </p>
                </div>
              </div>
              <p className="text-xs text-slate-300 leading-relaxed pt-1">
                Sign in to manage your brands, create AI-powered content, organize your publishing
                calendar and automate your brand growth.
              </p>
            </div>

            {error && (
              <div
                role="alert"
                className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 space-y-2"
              >
                <div className="flex items-start gap-2">
                  <XCircle className="w-4 h-4 shrink-0 mt-0.5" />
                  <span>{error}</span>
                </div>
                {needsVerification && (
                  <div className="pl-6">
                    <button
                      type="button"
                      onClick={handleResendVerification}
                      disabled={resending}
                      className="text-brand-400 hover:text-brand-300 underline font-semibold disabled:opacity-50"
                    >
                      {resending ? "Sending verification email..." : "Resend verification email"}
                    </button>
                  </div>
                )}
              </div>
            )}

            {resendMessage && (
              <div
                role="status"
                className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-300 flex items-start gap-2"
              >
                <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{resendMessage}</span>
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-4">
              <label className="block space-y-1.5 text-xs">
                <span className="text-slate-200 font-medium">Email Address</span>
                <input
                  type="email"
                  required
                  autoComplete="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@company.com"
                  className="w-full px-3.5 py-2.5 rounded-xl bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-brand-500/60 focus:border-brand-500"
                />
              </label>

              <div className="space-y-1.5 text-xs">
                <div className="flex items-center justify-between">
                  <label htmlFor="login-password" className="text-slate-200 font-medium">
                    Password
                  </label>
                  <Link
                    href="/forgot-password"
                    className="text-brand-400 hover:text-brand-300 font-medium focus:outline-none focus:underline"
                  >
                    Forgot password?
                  </Link>
                </div>
                <div className="relative">
                  <input
                    id="login-password"
                    type={showPassword ? "text" : "password"}
                    required
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="••••••••••••"
                    className="w-full pl-3.5 pr-11 py-2.5 rounded-xl bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-brand-500/60 focus:border-brand-500"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    className="absolute inset-y-0 right-0 px-3 flex items-center text-slate-400 hover:text-slate-200 focus:outline-none focus:text-white"
                  >
                    {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>

              <button
                type="submit"
                disabled={submitting}
                className="w-full py-2.5 px-4 rounded-xl bg-gradient-to-r from-brand-600 to-accent-purple text-white text-sm font-semibold flex items-center justify-center gap-2 hover:opacity-95 focus:outline-none focus:ring-2 focus:ring-brand-400 disabled:opacity-50 transition-opacity"
              >
                <LogIn className="w-4 h-4" />
                {submitting ? "Signing in..." : "Sign In"}
              </button>
            </form>

            {/* Registration Availability Notice */}
            <div className="p-4 rounded-2xl bg-slate-900/70 border border-slate-800 space-y-2.5 text-xs">
              {publicSignupEnabled === true ? (
                <>
                  <div className="flex items-center gap-2 text-emerald-300 font-semibold">
                    <CheckCircle2 className="w-4 h-4 shrink-0" />
                    <span>Public registration is open</span>
                  </div>
                  <p className="text-slate-300 leading-relaxed">
                    New users can create an account and verify their email before signing in.
                  </p>
                  <div className="flex flex-wrap items-center gap-3 pt-1">
                    <Link
                      href="/register"
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-brand-600 hover:bg-brand-500 text-white font-semibold"
                    >
                      <UserPlus className="w-3.5 h-3.5" />
                      Create Account
                    </Link>
                    <Link
                      href="/accept-invite"
                      className="text-brand-400 hover:text-brand-300 font-medium"
                    >
                      Have an invitation? Accept your invitation
                    </Link>
                  </div>
                </>
              ) : (
                <>
                  <div className="flex items-center gap-2 text-amber-300 font-semibold">
                    <ShieldCheck className="w-4 h-4 shrink-0" />
                    <span>Invitation-Only Access</span>
                  </div>
                  <p className="text-slate-300 leading-relaxed">
                    Public registration is currently disabled. You need an invitation from an
                    authorized BrandForge AI administrator to join.
                  </p>
                  <div className="pt-1">
                    <Link
                      href="/accept-invite"
                      className="inline-flex items-center gap-1.5 text-brand-400 hover:text-brand-300 font-semibold focus:outline-none focus:underline"
                    >
                      <KeyRound className="w-3.5 h-3.5" />
                      Have an invitation? Accept your invitation
                    </Link>
                  </div>
                </>
              )}
            </div>

            {/* Footer Utility Links */}
            <div className="pt-3 border-t border-slate-800 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
              <span className="inline-flex items-center gap-1.5">
                <Lock className="w-3.5 h-3.5 text-slate-500" />
                Protected by HttpOnly cookie sessions
              </span>
              <div className="flex flex-wrap items-center gap-3">
                <Link href="/reset-password" className="hover:text-slate-200">
                  Reset password
                </Link>
                <Link href="/verify-email" className="hover:text-slate-200">
                  Verify email
                </Link>
              </div>
            </div>
          </section>

          {/* Right Column: Visually Separate Getting Started & FAQ */}
          <div className="lg:col-span-7 space-y-6">
            <section
              aria-labelledby="getting-started-heading"
              className="p-6 sm:p-8 rounded-3xl bg-[#0d1322]/80 border border-slate-800/90 space-y-5"
            >
              <div>
                <h2
                  id="getting-started-heading"
                  className="text-base sm:text-lg font-semibold text-white"
                >
                  New to BrandForge AI? How to get started
                </h2>
                <p className="text-xs text-slate-400 mt-1">
                  Follow these steps to activate your account and enter your brand workspace.
                </p>
              </div>

              <ol className="space-y-3.5">
                {GETTING_STARTED_STEPS.map((item) => {
                  const Icon = item.icon;
                  return (
                    <li
                      key={item.step}
                      className="p-3.5 rounded-2xl bg-slate-900/60 border border-slate-800/80 flex items-start gap-3.5"
                    >
                      <div className="w-8 h-8 rounded-xl bg-brand-500/10 border border-brand-500/20 flex items-center justify-center text-brand-400 shrink-0 mt-0.5">
                        <Icon className="w-4 h-4" />
                      </div>
                      <div className="space-y-0.5">
                        <h3 className="text-xs sm:text-sm font-semibold text-slate-100">
                          {item.step}
                        </h3>
                        <p className="text-xs text-slate-300 leading-relaxed">{item.description}</p>
                      </div>
                    </li>
                  );
                })}
              </ol>
            </section>

            {/* Login Help / FAQ Section */}
            <section
              aria-labelledby="login-faq-heading"
              className="p-6 sm:p-7 rounded-3xl bg-[#0d1322]/80 border border-slate-800/90 space-y-4"
            >
              <div className="flex items-center gap-2">
                <HelpCircle className="w-4 h-4 text-brand-400" />
                <h2 id="login-faq-heading" className="text-sm sm:text-base font-semibold text-white">
                  Login &amp; Account Help
                </h2>
              </div>

              <dl className="grid grid-cols-1 sm:grid-cols-2 gap-3.5 text-xs">
                {LOGIN_FAQ.map((faq) => (
                  <div
                    key={faq.question}
                    className="p-3.5 rounded-2xl bg-slate-900/50 border border-slate-800/70 space-y-1"
                  >
                    <dt className="font-semibold text-slate-100">{faq.question}</dt>
                    <dd className="text-slate-300 leading-relaxed">{faq.answer}</dd>
                  </div>
                ))}
              </dl>
            </section>
          </div>
        </div>
      </div>
    </div>
  );
}
