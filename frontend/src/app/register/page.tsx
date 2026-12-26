"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  Check,
  CheckCircle2,
  Eye,
  EyeOff,
  KeyRound,
  ShieldCheck,
  Sparkles,
  UserPlus,
  XCircle,
} from "lucide-react";
import { fetchAuthPublicConfig, registerAccount } from "@/lib/api";

export default function RegisterPage() {
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [termsAccepted, setTermsAccepted] = useState(false);
  const [privacyAccepted, setPrivacyAccepted] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState(false);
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

  const passwordChecks = useMemo(() => {
    return [
      { label: "At least 10 characters", met: password.length >= 10 },
      { label: "One uppercase letter", met: /[A-Z]/.test(password) },
      { label: "One lowercase letter", met: /[a-z]/.test(password) },
      { label: "One number", met: /[0-9]/.test(password) },
      { label: "One special character", met: /[^A-Za-z0-9\s]/.test(password) },
    ];
  }, [password]);

  const allPasswordChecksMet = passwordChecks.every((c) => c.met);
  const passwordsMatch = password.length > 0 && password === confirmPassword;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (fullName.trim().length < 2) {
      setError("Please enter your full name (at least 2 characters).");
      return;
    }
    if (!allPasswordChecksMet) {
      setError("Please choose a stronger password that meets all listed requirements.");
      return;
    }
    if (!passwordsMatch) {
      setError("Password and confirmation password do not match.");
      return;
    }
    if (!termsAccepted || !privacyAccepted) {
      setError("You must accept both the Terms of Service and the Privacy Policy to register.");
      return;
    }

    setSubmitting(true);
    try {
      await registerAccount({
        full_name: fullName.trim(),
        email: email.trim(),
        password,
        confirm_password: confirmPassword,
        terms_accepted: termsAccepted,
        privacy_accepted: privacyAccepted,
      });
      setCreated(true);
      setPassword("");
      setConfirmPassword("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Registration failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4 sm:p-6 bg-[#080c14] text-slate-100">
      <div className="w-full max-w-md p-6 sm:p-8 rounded-3xl bg-[#0d1322] border border-slate-800 shadow-2xl space-y-6">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-tr from-brand-600 via-brand-500 to-accent-purple flex items-center justify-center shadow-lg shadow-brand-500/20 shrink-0">
            <Sparkles className="w-5 h-5 text-white" />
          </div>
          <div>
            <h1 className="text-lg font-bold text-white tracking-tight">BrandForge AI</h1>
            <p className="text-xs font-medium text-brand-400">
              Your Brand. Powered by AI. Automated for Growth.
            </p>
          </div>
        </div>

        {error && (
          <div
            role="alert"
            className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 flex items-start gap-2"
          >
            <XCircle className="w-4 h-4 shrink-0 mt-0.5" />
            <span>{error}</span>
          </div>
        )}

        {publicSignupEnabled === null ? (
          <p className="text-xs text-slate-400 py-2">Checking registration availability...</p>
        ) : publicSignupEnabled === false ? (
          <div className="p-4 rounded-2xl bg-slate-900/70 border border-slate-800 space-y-3 text-xs">
            <div className="flex items-center gap-2 text-amber-300 font-semibold">
              <ShieldCheck className="w-4 h-4 shrink-0" />
              <span>Access is currently invitation-only</span>
            </div>
            <p className="text-slate-300 leading-relaxed">
              Public self-registration is disabled on this BrandForge AI workspace. Users need an
              invitation from an authorized administrator to create an account.
            </p>
            <Link
              href="/accept-invite"
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-brand-600 hover:bg-brand-500 text-white font-semibold"
            >
              <KeyRound className="w-3.5 h-3.5" />
              Have an invitation? Accept your invitation
            </Link>
          </div>
        ) : created ? (
          <div className="p-5 rounded-2xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-200 space-y-3">
            <div className="flex items-center gap-2 font-semibold text-emerald-300 text-sm">
              <CheckCircle2 className="w-5 h-5 shrink-0" />
              <span>Verification Required</span>
            </div>
            <p className="leading-relaxed">
              Your account has been created. Please check your email to verify your account before
              signing in.
            </p>
            <div className="pt-2 flex flex-wrap items-center gap-3">
              <Link
                href="/login"
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-brand-600 hover:bg-brand-500 text-white font-semibold"
              >
                Go to Sign In
              </Link>
              <Link
                href="/verify-email"
                className="text-emerald-300 hover:text-emerald-200 underline font-medium"
              >
                Enter verification token
              </Link>
            </div>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-4" noValidate>
            <div>
              <h2 className="text-base font-semibold text-white">Create your account</h2>
              <p className="text-xs text-slate-400 mt-0.5">
                Register for a BrandForge AI workspace account. Email verification is required before
                signing in.
              </p>
            </div>

            <label className="block space-y-1.5 text-xs">
              <span className="text-slate-200 font-medium">Full Name</span>
              <input
                type="text"
                required
                minLength={2}
                maxLength={120}
                autoComplete="name"
                placeholder="Jane Doe"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="w-full px-3.5 py-2.5 rounded-xl bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-brand-500/60 focus:border-brand-500"
              />
            </label>

            <label className="block space-y-1.5 text-xs">
              <span className="text-slate-200 font-medium">Email Address</span>
              <input
                type="email"
                required
                autoComplete="email"
                placeholder="you@company.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full px-3.5 py-2.5 rounded-xl bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-brand-500/60 focus:border-brand-500"
              />
            </label>

            <div className="space-y-1.5 text-xs">
              <label htmlFor="register-password" className="block text-slate-200 font-medium">
                Password
              </label>
              <div className="relative">
                <input
                  id="register-password"
                  type={showPassword ? "text" : "password"}
                  required
                  minLength={10}
                  maxLength={128}
                  autoComplete="new-password"
                  placeholder="Minimum 10 characters"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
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
              <ul className="grid grid-cols-1 sm:grid-cols-2 gap-1 pt-1 text-[11px]" aria-label="Password requirements">
                {passwordChecks.map((check) => (
                  <li
                    key={check.label}
                    className={`flex items-center gap-1.5 ${
                      check.met ? "text-emerald-400" : "text-slate-400"
                    }`}
                  >
                    <Check className={`w-3 h-3 shrink-0 ${check.met ? "opacity-100" : "opacity-40"}`} />
                    <span>{check.label}</span>
                  </li>
                ))}
              </ul>
            </div>

            <div className="space-y-1.5 text-xs">
              <label htmlFor="register-confirm-password" className="block text-slate-200 font-medium">
                Confirm Password
              </label>
              <div className="relative">
                <input
                  id="register-confirm-password"
                  type={showConfirmPassword ? "text" : "password"}
                  required
                  minLength={10}
                  maxLength={128}
                  autoComplete="new-password"
                  placeholder="Re-enter your password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  className="w-full pl-3.5 pr-11 py-2.5 rounded-xl bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-brand-500/60 focus:border-brand-500"
                />
                <button
                  type="button"
                  onClick={() => setShowConfirmPassword((prev) => !prev)}
                  aria-label={showConfirmPassword ? "Hide confirmation password" : "Show confirmation password"}
                  className="absolute inset-y-0 right-0 px-3 flex items-center text-slate-400 hover:text-slate-200 focus:outline-none focus:text-white"
                >
                  {showConfirmPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
              {confirmPassword.length > 0 && !passwordsMatch && (
                <p className="text-[11px] text-rose-400">Passwords do not match.</p>
              )}
            </div>

            <div className="space-y-2.5 pt-1 text-xs">
              <label className="flex items-start gap-2.5 cursor-pointer text-slate-300">
                <input
                  type="checkbox"
                  checked={termsAccepted}
                  onChange={(e) => setTermsAccepted(e.target.checked)}
                  required
                  className="mt-0.5 h-4 w-4 rounded border-slate-600 bg-slate-950 text-brand-500 focus:ring-brand-500"
                />
                <span>
                  I accept the <span className="text-slate-100 font-medium">Terms of Service</span> for
                  using BrandForge AI.
                </span>
              </label>

              <label className="flex items-start gap-2.5 cursor-pointer text-slate-300">
                <input
                  type="checkbox"
                  checked={privacyAccepted}
                  onChange={(e) => setPrivacyAccepted(e.target.checked)}
                  required
                  className="mt-0.5 h-4 w-4 rounded border-slate-600 bg-slate-950 text-brand-500 focus:ring-brand-500"
                />
                <span>
                  I have read and accept the{" "}
                  <Link
                    href="/privacy-policy"
                    className="text-brand-400 hover:text-brand-300 underline font-medium"
                  >
                    Privacy Policy
                  </Link>
                  .
                </span>
              </label>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full py-2.5 px-4 rounded-xl bg-gradient-to-r from-brand-600 to-accent-purple text-white text-sm font-semibold flex items-center justify-center gap-2 hover:opacity-95 focus:outline-none focus:ring-2 focus:ring-brand-400 disabled:opacity-50 transition-opacity"
            >
              <UserPlus className="w-4 h-4" />
              {submitting ? "Creating account..." : "Register"}
            </button>
          </form>
        )}

        <div className="pt-4 border-t border-slate-800 flex items-center justify-between text-xs">
          <Link href="/login" className="text-brand-400 hover:text-brand-300 font-medium">
            Already have an account? Sign In
          </Link>
          <Link href="/accept-invite" className="text-slate-400 hover:text-slate-200">
            Accept invitation
          </Link>
        </div>
      </div>
    </div>
  );
}
