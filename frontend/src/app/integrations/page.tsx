"use client";

import { useEffect, useState, useCallback, Suspense } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  Key,
  Link2,
  Loader2,
  Lock,
  PlusCircle,
  Radio,
  RefreshCw,
  Shield,
  ShieldCheck,
  Trash2,
  Unlink,
  X,
  Zap,
} from "lucide-react";
import { Header } from "@/components/Header";
import {
  cancelFacebookOAuthSession,
  connectSocialAccount,
  disconnectSocialAccount,
  getFacebookOAuthPages,
  getLinkedInStatus,
  listSocialAccounts,
  selectFacebookOAuthPage,
} from "@/lib/api";
import { FacebookOAuthPageOption, SocialAccount } from "@/types";

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";

function IntegrationsContent() {
  const searchParams = useSearchParams();

  const [accounts, setAccounts] = useState<SocialAccount[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notification, setNotification] = useState<string | null>(null);
  const [connectingInstagram, setConnectingInstagram] = useState(false);
  const [connectingFacebook, setConnectingFacebook] = useState(false);
  const [connectingLinkedIn, setConnectingLinkedIn] = useState(false);
  const [linkedinManualMode, setLinkedinManualMode] = useState(true);

  // Facebook OAuth Page Picker modal state
  const [fbSessionId, setFbSessionId] = useState<string | null>(null);
  const [fbPages, setFbPages] = useState<FacebookOAuthPageOption[]>([]);
  const [fbSelectedPageId, setFbSelectedPageId] = useState<string>("");
  const [fbPagesLoading, setFbPagesLoading] = useState(false);
  const [fbSelectingPage, setFbSelectingPage] = useState(false);
  const [fbPickerError, setFbPickerError] = useState<string | null>(null);

  // Connect modal state for LinkedIn / manual personal fallback
  const [isConnectOpen, setIsConnectOpen] = useState(false);
  const [connectPlatform, setConnectPlatform] = useState("linkedin");
  const [accountType, setAccountType] = useState("member"); // member, page, personal
  const [accountName, setAccountName] = useState("");
  const [accountId, setAccountId] = useState("");
  const [accessToken, setAccessToken] = useState("");
  const [profileUrl, setProfileUrl] = useState("");
  const [connecting, setConnecting] = useState(false);
  const [modalError, setModalError] = useState<string | null>(null);

  const loadAccounts = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [data, liStatus] = await Promise.all([
        listSocialAccounts(),
        getLinkedInStatus().catch(() => null),
      ]);
      setAccounts(data);
      if (liStatus && typeof liStatus.manual_mode === "boolean") {
        setLinkedinManualMode(liStatus.manual_mode);
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to load connected accounts.");
    } finally {
      setLoading(false);
    }
  }, []);

  // Handle OAuth callback query parameters from Instagram, Facebook, and LinkedIn
  useEffect(() => {
    const instagramStatus = searchParams.get("instagram");
    const facebookStatus = searchParams.get("facebook");
    const linkedinStatus = searchParams.get("linkedin");
    const sessionIdParam = searchParams.get("session_id");
    const message = searchParams.get("message");

    if (instagramStatus === "success") {
      setNotification(
        message ? decodeURIComponent(message) : "Successfully connected and verified Instagram account!"
      );
      loadAccounts();
      if (typeof window !== "undefined") {
        window.history.replaceState({}, "", "/integrations");
      }
    } else if (instagramStatus === "error") {
      setError(
        message
          ? decodeURIComponent(message)
          : "Instagram connection was canceled or failed during token exchange."
      );
      loadAccounts();
      if (typeof window !== "undefined") {
        window.history.replaceState({}, "", "/integrations");
      }
    } else if (linkedinStatus === "success") {
      setNotification(
        message ? decodeURIComponent(message) : "Successfully linked LinkedIn profile."
      );
      loadAccounts();
      if (typeof window !== "undefined") {
        window.history.replaceState({}, "", "/integrations");
      }
    } else if (linkedinStatus === "manual") {
      setNotification(
        message
          ? decodeURIComponent(message)
          : "LinkedIn is active in Manual Publishing Mode. Use Copy Post & Open LinkedIn."
      );
      loadAccounts();
      if (typeof window !== "undefined") {
        window.history.replaceState({}, "", "/integrations");
      }
    } else if (linkedinStatus === "error") {
      setError(
        message
          ? decodeURIComponent(message)
          : "LinkedIn authorization was canceled or failed. Please try again."
      );
      loadAccounts();
      if (typeof window !== "undefined") {
        window.history.replaceState({}, "", "/integrations");
      }
    } else if (facebookStatus === "select_page" && sessionIdParam) {
      setFbSessionId(sessionIdParam);
      setFbPickerError(null);
      setFbPages([]);
      setFbSelectedPageId("");
      setFbPagesLoading(true);
      if (typeof window !== "undefined") {
        window.history.replaceState({}, "", "/integrations");
      }
      loadAccounts();
      getFacebookOAuthPages(sessionIdParam)
        .then((res) => {
          setFbPages(res.pages || []);
          const firstEligible = (res.pages || []).find((p) => p.eligible);
          if (firstEligible) {
            setFbSelectedPageId(firstEligible.page_id);
          } else if (res.pages && res.pages.length > 0) {
            setFbSelectedPageId(res.pages[0].page_id);
          }
        })
        .catch((err: unknown) => {
          setFbPickerError(
            err instanceof Error
              ? err.message
              : "Failed to load authorized Facebook Pages. Please click Connect Facebook to try again."
          );
        })
        .finally(() => {
          setFbPagesLoading(false);
        });
    } else if (facebookStatus === "error") {
      setError(
        message
          ? decodeURIComponent(message)
          : "Facebook authorization was canceled or failed. Please try again."
      );
      loadAccounts();
      if (typeof window !== "undefined") {
        window.history.replaceState({}, "", "/integrations");
      }
    } else {
      loadAccounts();
    }
  }, [searchParams, loadAccounts]);

  const handleConnectInstagram = () => {
    setConnectingInstagram(true);
    setError(null);
    // Redirect browser to real backend Instagram OAuth authorization URL
    window.location.href = `${API_BASE_URL}/api/v1/integrations/instagram/authorize`;
  };

  const handleConnectFacebook = () => {
    setConnectingFacebook(true);
    setError(null);
    window.location.href = `${API_BASE_URL}/api/v1/integrations/facebook/authorize`;
  };

  const handleConnectLinkedIn = () => {
    setConnectingLinkedIn(true);
    setError(null);
    window.location.href = `${API_BASE_URL}/api/v1/integrations/linkedin/authorize`;
  };

  const getTokenExpiryInfo = (expiresAt?: string | null) => {
    if (!expiresAt) return null;
    const expiryMs = new Date(expiresAt).getTime();
    if (Number.isNaN(expiryMs)) return null;
    const diffMs = expiryMs - Date.now();
    const daysRemaining = Math.ceil(diffMs / (1000 * 60 * 60 * 24));
    const dateLabel = new Date(expiryMs).toISOString().slice(0, 10);
    if (diffMs <= 0) {
      return {
        expired: true,
        expiringSoon: false,
        label: `Token expired (${dateLabel}) — reconnect required`,
      };
    }
    if (daysRemaining <= 7) {
      return {
        expired: false,
        expiringSoon: true,
        label: `Token expires in ${daysRemaining} day${daysRemaining === 1 ? "" : "s"} (${dateLabel})`,
      };
    }
    return {
      expired: false,
      expiringSoon: false,
      label: `Token valid until ${dateLabel} (${daysRemaining}d remaining)`,
    };
  };

  const handleCloseFacebookPicker = async () => {
    const activeSession = fbSessionId;
    setFbSessionId(null);
    setFbPages([]);
    setFbSelectedPageId("");
    setFbPickerError(null);
    if (activeSession) {
      try {
        await cancelFacebookOAuthSession(activeSession);
      } catch {
        // Best-effort cleanup
      }
    }
  };

  const handleConfirmFacebookPage = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!fbSessionId || !fbSelectedPageId) return;

    setFbSelectingPage(true);
    setFbPickerError(null);
    setError(null);
    try {
      const connected = await selectFacebookOAuthPage(fbSessionId, fbSelectedPageId);
      setFbSessionId(null);
      setFbPages([]);
      setFbSelectedPageId("");
      setNotification(
        `Verified and connected Facebook Page "${connected.account_name}" — Connected – Auto-Publishing Ready!`
      );
      setTimeout(() => setNotification(null), 5000);
      await loadAccounts();
    } catch (err: unknown) {
      setFbPickerError(
        err instanceof Error
          ? err.message
          : "Failed to verify and connect the selected Facebook Page."
      );
    } finally {
      setFbSelectingPage(false);
    }
  };

  const handleDisconnect = async (acc: SocialAccount) => {
    if (!window.confirm(`Disconnect ${acc.platform} account "${acc.account_name}"?`)) return;
    try {
      await disconnectSocialAccount(acc.id);
      setNotification(`Disconnected ${acc.platform} account.`);
      setTimeout(() => setNotification(null), 3000);
      await loadAccounts();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to disconnect account.");
    }
  };

  const handleConnectSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const isLinkedInManualConnect = connectPlatform === "linkedin" && linkedinManualMode;
    if (!accountName.trim()) return;
    if (!isLinkedInManualConnect && (!accountId.trim() || !accessToken.trim())) return;

    setConnecting(true);
    setError(null);
    setModalError(null);
    try {
      const isPersonal = accountType === "personal" || isLinkedInManualConnect;
      const slug = accountName.trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "profile";
      const resolvedAccountId = isLinkedInManualConnect
        ? (accountId.trim() || `manual-linkedin-${slug}`)
        : accountId.trim();
      const resolvedAccessToken = isLinkedInManualConnect
        ? "manual_mode_no_token"
        : accessToken.trim();
      const connected = await connectSocialAccount({
        platform: connectPlatform,
        account_name: accountName.trim(),
        account_id: resolvedAccountId,
        access_token: resolvedAccessToken,
        account_type: isLinkedInManualConnect ? "member" : accountType,
        publishing_supported: !isPersonal,
        profile_url: profileUrl.trim() || (isLinkedInManualConnect ? "https://www.linkedin.com/feed/" : undefined),
      });
      setNotification(
        isLinkedInManualConnect
          ? `Linked "${connected.account_name}" for LinkedIn – Manual Publishing.`
          : connected.verification_status === "verified"
          ? `Verified and connected ${connectPlatform} Page "${connected.account_name}"!`
          : `Successfully connected ${connectPlatform} account!`
      );
      setIsConnectOpen(false);
      setAccountName("");
      setAccountId("");
      setAccessToken("");
      setProfileUrl("");
      setTimeout(() => setNotification(null), 4000);
      await loadAccounts();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to connect account.";
      setModalError(msg);
      setError(msg);
    } finally {
      setConnecting(false);
    }
  };

  const openConnectModal = (platform: string) => {
    setConnectPlatform(platform);
    setAccountType(platform === "linkedin" ? "member" : "personal");
    setAccountName("");
    setAccountId("");
    setAccessToken("");
    setProfileUrl("");
    setModalError(null);
    setIsConnectOpen(true);
  };

  const getPlatformAccount = (platform: string) => {
    return accounts.find(
      (a) => a.platform.toLowerCase() === platform.toLowerCase() && a.is_active
    );
  };

  const getAccountStatusBadge = (platformId: string, acc?: SocialAccount) => {
    if (platformId === "linkedin" && linkedinManualMode) {
      if (acc) {
        return (
          <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-sky-500/10 text-sky-300 border border-sky-500/30">
            <span className="w-1.5 h-1.5 rounded-full bg-sky-400" />
            Connected – Manual Publishing
          </span>
        );
      }
      return (
        <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-sky-500/10 text-sky-300 border border-sky-500/30">
          Manual Publishing Available
        </span>
      );
    }
    if (!acc) {
      return (
        <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-slate-800 text-slate-400 border border-slate-700">
          Not Connected
        </span>
      );
    }
    if (acc.account_type === "personal") {
      return (
        <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-amber-500/10 text-amber-400 border border-amber-500/20">
          <span className="w-1.5 h-1.5 rounded-full bg-amber-400" />
          Personal (Manual)
        </span>
      );
    }
    if (!acc.publishing_supported) {
      return (
        <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-purple-500/10 text-purple-400 border border-purple-500/20">
          Manual Only
        </span>
      );
    }
    if (acc.verification_status === "verified" || (acc.verified_scopes && acc.verified_scopes.length > 0)) {
      return (
        <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
          <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
          Connected – Auto-Publishing Ready
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-amber-500/10 text-amber-400 border border-amber-500/20">
        <span className="w-1.5 h-1.5 rounded-full bg-amber-400" />
        Unverified
      </span>
    );
  };

  const platforms = [
    {
      id: "instagram",
      name: "Instagram",
      isOAuth: true,
      iconColor: "text-pink-400 border-pink-500/30 bg-pink-500/10",
      description: "Direct media publishing and reel scheduling for eligible Instagram Professional (Creator or Business) accounts. Personal accounts can freely create and schedule content, using 1-click manual copy & post without converting their accounts.",
      scopes: ["instagram_basic", "instagram_content_publish"],
      badge: "Real OAuth Flow",
      eligibilityNote: "Auto-publishing requires an eligible Instagram Professional account. Personal accounts use 1-click manual copy.",
    },
    {
      id: "linkedin",
      name: "LinkedIn – Manual Publishing",
      isOAuth: false,
      iconColor: "text-sky-400 border-sky-500/30 bg-sky-500/10",
      description:
        "LinkedIn operates in Manual Publishing Mode. Generate, approve, and schedule LinkedIn posts here, then use Copy Post & Open LinkedIn to publish manually. Automatic LinkedIn publishing requires an approved LinkedIn Developer App.",
      scopes: ["Manual Copy & Post"],
      badge: "Manual Publishing Available",
      eligibilityNote:
        "Personal profile publishing uses manual Copy Post & Open LinkedIn. Automatic LinkedIn publishing requires an approved LinkedIn Developer App.",
    },
    {
      id: "facebook",
      name: "Facebook",
      isOAuth: true,
      iconColor: "text-indigo-400 border-indigo-500/30 bg-indigo-500/10",
      description: "Publish Page updates and community announcements. Connects via official Facebook Login OAuth with Page selection and server-side Graph API verification; personal profiles use 1-click manual copy & post.",
      scopes: ["pages_show_list", "pages_read_engagement", "pages_manage_posts"],
      badge: "Real OAuth Flow",
      eligibilityNote: "Auto-publishing requires a Facebook Page connected via Meta OAuth with verified Page permissions.",
    },
  ];

  return (
    <div className="flex-1 flex flex-col min-h-screen">
      <Header
        title="Social Integrations & Account Eligibility"
        subtitle="BrandForge AI – Automation Suite: social connections are 100% optional. Content generation and manual publishing work for everyone."
      />

      <main className="p-4 sm:p-6 lg:p-8 max-w-6xl w-full mx-auto space-y-8">
        {/* Universal Branding Statement Banner */}
        <div className="p-5 rounded-3xl bg-gradient-to-r from-brand-950/40 via-purple-950/20 to-slate-900 border border-brand-500/30 flex items-start gap-4">
          <div className="w-10 h-10 rounded-2xl bg-brand-500/10 border border-brand-500/20 flex items-center justify-center text-brand-400 shrink-0 mt-0.5">
            <ShieldCheck className="w-5 h-5" />
          </div>
          <div className="space-y-1">
            <h4 className="text-sm font-bold text-white tracking-tight">
              BrandForge AI Is For Everyone — Social Connections Are 100% Optional
            </h4>
            <p className="text-xs text-slate-300 leading-relaxed max-w-3xl">
              Social account eligibility only determines which automated publishing features are available, never who can use the platform. Students, job seekers, working professionals, freelancers, creators, and business owners can generate complete brand strategies, craft platform-tailored content, organize their calendar, and publish manually anytime without connecting any account.
            </p>
          </div>
        </div>

        {/* Top Notifications */}
        {notification && (
          <div className="p-3.5 rounded-2xl bg-emerald-950/40 border border-emerald-500/30 flex items-center justify-between gap-2 text-xs text-emerald-300 animate-in fade-in">
            <div className="flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
              <span>{notification}</span>
            </div>
            <button
              onClick={() => setNotification(null)}
              className="text-emerald-400 hover:text-emerald-200 text-xs font-semibold"
            >
              Dismiss
            </button>
          </div>
        )}

        {error && (
          <div className="p-3.5 rounded-2xl bg-red-950/40 border border-red-500/30 flex items-center justify-between text-xs text-red-300 animate-in fade-in">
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

        {/* Security Shield Banner */}
        <div className="p-6 rounded-3xl bg-slate-900/80 border border-slate-800 flex items-start gap-4">
          <div className="w-10 h-10 rounded-2xl bg-brand-500/10 border border-brand-500/20 flex items-center justify-center text-brand-400 shrink-0 mt-0.5">
            <ShieldCheck className="w-5 h-5" />
          </div>
          <div className="space-y-1">
            <h4 className="text-sm font-bold text-white tracking-tight">
              Enterprise-Grade Token Security & OAuth Verification
            </h4>
            <p className="text-xs text-slate-400 leading-relaxed max-w-3xl">
              All Instagram and social tokens are encrypted at rest on the backend server using Fernet AES cryptography. Accounts are only marked as connected after complete code exchange, long-lived token resolution, and profile verification. App secrets and access tokens are never sent to or visible in the frontend.
            </p>
          </div>
        </div>

        {/* Platform Cards Grid */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          {platforms.map((p) => {
            const connectedAcc = getPlatformAccount(p.id);

            return (
              <div
                key={p.id}
                className="rounded-3xl bg-[#0d1322] border border-slate-800 p-6 flex flex-col justify-between space-y-6 hover:border-slate-700 transition-all shadow-lg shadow-black/20"
              >
                <div className="space-y-4">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <span
                        className={`px-3 py-1 rounded-xl text-xs font-bold uppercase tracking-wider border ${p.iconColor}`}
                      >
                        {p.name}
                      </span>
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-slate-800 text-slate-400 border border-slate-700/60">
                        {p.badge}
                      </span>
                    </div>

                    {getAccountStatusBadge(p.id, connectedAcc)}
                  </div>

                  <p className="text-xs text-slate-300 leading-relaxed">{p.description}</p>

                  <div className="p-2.5 rounded-xl bg-slate-900/60 border border-slate-800/80 text-[11px] text-slate-400">
                    <strong className="text-slate-300 block mb-0.5">Eligibility:</strong>
                    {p.eligibilityNote}
                  </div>

                  {connectedAcc && (() => {
                    const expiryInfo = getTokenExpiryInfo(connectedAcc.token_expires_at);
                    return (
                    <div className="p-3.5 rounded-2xl bg-slate-900 border border-slate-800 space-y-2 text-xs">
                      <div className="flex items-center justify-between">
                        <span className="text-slate-400 text-[11px] uppercase font-bold tracking-wider">
                          Active Account
                        </span>
                        <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 font-mono capitalize">
                          {connectedAcc.account_type || "Professional"}
                        </span>
                      </div>
                      <div className="font-semibold text-white truncate">
                        {connectedAcc.account_name}
                      </div>
                      <div className="text-[11px] text-slate-500 font-mono truncate">
                        ID: {connectedAcc.account_id}
                      </div>
                      <div className="flex flex-wrap items-center gap-2 pt-0.5 text-[11px]">
                        <span className="text-slate-400">
                          Auto-Publishing:{" "}
                          <strong className={connectedAcc.publishing_supported ? "text-emerald-400" : "text-amber-400"}>
                            {connectedAcc.publishing_supported ? "Supported" : "Manual Only"}
                          </strong>
                        </span>
                        {connectedAcc.token_type && (
                          <span className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 font-mono text-[10px]">
                            Token: {connectedAcc.token_type}
                          </span>
                        )}
                      </div>
                      {expiryInfo && (
                        <div
                          className={`px-2 py-1 rounded-lg border text-[11px] flex items-center gap-1.5 ${
                            expiryInfo.expired
                              ? "bg-rose-950/40 border-rose-500/40 text-rose-300"
                              : expiryInfo.expiringSoon
                              ? "bg-amber-950/40 border-amber-500/40 text-amber-300"
                              : "bg-slate-950/60 border-slate-800 text-slate-400"
                          }`}
                        >
                          {(expiryInfo.expired || expiryInfo.expiringSoon) && (
                            <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
                          )}
                          <span>{expiryInfo.label}</span>
                        </div>
                      )}
                      {connectedAcc.profile_url && (
                        <a
                          href={connectedAcc.profile_url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 text-[11px] text-brand-400 hover:underline pt-1"
                        >
                          View Profile
                          <ExternalLink className="w-3 h-3" />
                        </a>
                      )}
                    </div>
                    );
                  })()}

                  {p.id === "linkedin" && linkedinManualMode ? (
                    <div className="space-y-1.5">
                      <span className="text-[10px] uppercase font-bold text-slate-500 tracking-wider block">
                        Publishing Workflow
                      </span>
                      <div className="flex flex-wrap gap-1.5">
                        <span className="px-2.5 py-0.5 rounded-md border bg-sky-500/10 border-sky-500/30 text-sky-300 text-[10px] font-semibold">
                          LinkedIn – Manual Publishing
                        </span>
                        <span className="px-2 py-0.5 rounded-md border bg-slate-900 border-slate-800 text-slate-400 text-[10px] font-mono">
                          Copy Post → Open LinkedIn → Confirm
                        </span>
                      </div>
                      <p className="text-[10px] text-slate-400">
                        Automatic LinkedIn publishing requires an approved LinkedIn Developer App.
                      </p>
                    </div>
                  ) : (
                    <div className="space-y-1.5">
                      <span className="text-[10px] uppercase font-bold text-slate-500 tracking-wider block">
                        {connectedAcc ? "Permission Verification Status" : "Required Scope (for Automated Dispatch)"}
                      </span>
                      <div className="flex flex-wrap gap-1">
                        {p.scopes.map((s, idx) => {
                          const verifiedList = connectedAcc?.verified_scopes || [];
                          const isVerified = Boolean(connectedAcc && verifiedList.includes(s));
                          const isMissing = Boolean(connectedAcc && !isVerified && connectedAcc.account_type !== "personal");
                          const pillClass = isVerified
                            ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-300"
                            : isMissing
                            ? "bg-amber-500/10 border-amber-500/30 text-amber-300"
                            : "bg-slate-900 border-slate-800 text-slate-400";
                          return (
                            <span
                              key={idx}
                              className={`px-2 py-0.5 rounded-md border text-[10px] font-mono ${pillClass}`}
                            >
                              {isVerified ? `✓ ${s}` : isMissing ? `Missing: ${s}` : s}
                            </span>
                          );
                        })}
                      </div>
                      {connectedAcc?.missing_permissions && connectedAcc.missing_permissions.length > 0 && (
                        <p className="text-[10px] text-amber-300">
                          Missing permissions: {connectedAcc.missing_permissions.join(", ")}
                        </p>
                      )}
                    </div>
                  )}
                </div>

                <div className="pt-4 border-t border-slate-800/80">
                  {connectedAcc ? (
                    <div className="space-y-2">
                      {p.id === "linkedin" && linkedinManualMode ? (
                        <a
                          href="https://www.linkedin.com/feed/"
                          target="_blank"
                          rel="noopener noreferrer"
                          className="w-full inline-flex items-center justify-center gap-2 px-4 py-2 rounded-xl bg-sky-600/20 hover:bg-sky-600/30 text-xs font-semibold text-sky-200 border border-sky-500/30 transition-colors"
                        >
                          <ExternalLink className="w-3.5 h-3.5 text-sky-400" />
                          <span>Open LinkedIn</span>
                        </a>
                      ) : p.id === "linkedin" && (() => {
                        const exp = getTokenExpiryInfo(connectedAcc.token_expires_at);
                        const needsReconnect = Boolean(
                          exp?.expired ||
                            exp?.expiringSoon ||
                            (connectedAcc.missing_permissions && connectedAcc.missing_permissions.length > 0)
                        );
                        if (!needsReconnect) return null;
                        return (
                          <button
                            onClick={handleConnectLinkedIn}
                            disabled={connectingLinkedIn}
                            className="w-full inline-flex items-center justify-center gap-2 px-4 py-2 rounded-xl bg-sky-600 hover:bg-sky-500 text-xs font-semibold text-white transition-colors disabled:opacity-50"
                          >
                            <RefreshCw className="w-3.5 h-3.5" />
                            <span>Reconnect LinkedIn (OAuth)</span>
                          </button>
                        );
                      })()}
                      <button
                        onClick={() => handleDisconnect(connectedAcc)}
                        className="w-full inline-flex items-center justify-center gap-2 px-4 py-2 rounded-xl bg-slate-900 hover:bg-rose-950/30 text-xs font-semibold text-rose-300 border border-slate-800 hover:border-rose-500/30 transition-colors"
                      >
                        <Unlink className="w-3.5 h-3.5" />
                        Disconnect Account
                      </button>
                    </div>
                  ) : p.id === "linkedin" && linkedinManualMode ? (
                    <div className="space-y-2">
                      <a
                        href="https://www.linkedin.com/feed/"
                        target="_blank"
                        rel="noopener noreferrer"
                        className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-sky-600/20 hover:bg-sky-600/30 border border-sky-500/30 text-xs font-bold text-sky-200 transition-colors"
                      >
                        <ExternalLink className="w-3.5 h-3.5 text-sky-400" />
                        <span>Open LinkedIn</span>
                      </a>
                      <button
                        onClick={() => openConnectModal(p.id)}
                        className="w-full text-center text-[11px] text-slate-400 hover:text-slate-200 underline block"
                      >
                        Link LinkedIn Profile Name (Optional)
                      </button>
                    </div>
                  ) : p.isOAuth ? (
                    <div className="space-y-2">
                      {p.id === "instagram" ? (
                        <button
                          onClick={handleConnectInstagram}
                          disabled={connectingInstagram}
                          className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-gradient-to-r from-pink-600 via-purple-600 to-indigo-600 hover:from-pink-500 hover:to-indigo-500 text-xs font-bold text-white shadow-lg shadow-pink-500/10 transition-all disabled:opacity-50"
                        >
                          {connectingInstagram ? (
                            <>
                              <Loader2 className="w-3.5 h-3.5 animate-spin" />
                              <span>Connecting via Meta OAuth...</span>
                            </>
                          ) : (
                            <>
                              <Link2 className="w-3.5 h-3.5" />
                              <span>Connect Instagram (OAuth)</span>
                            </>
                          )}
                        </button>
                      ) : p.id === "linkedin" ? (
                        <button
                          onClick={handleConnectLinkedIn}
                          disabled={connectingLinkedIn}
                          className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-gradient-to-r from-sky-600 via-blue-600 to-indigo-600 hover:from-sky-500 hover:to-indigo-500 text-xs font-bold text-white shadow-lg shadow-sky-500/10 transition-all disabled:opacity-50"
                        >
                          {connectingLinkedIn ? (
                            <>
                              <Loader2 className="w-3.5 h-3.5 animate-spin" />
                              <span>Connecting via LinkedIn OAuth...</span>
                            </>
                          ) : (
                            <>
                              <Link2 className="w-3.5 h-3.5" />
                              <span>Connect LinkedIn</span>
                            </>
                          )}
                        </button>
                      ) : (
                        <button
                          onClick={handleConnectFacebook}
                          disabled={connectingFacebook}
                          className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-gradient-to-r from-blue-600 via-indigo-600 to-purple-600 hover:from-blue-500 hover:to-purple-500 text-xs font-bold text-white shadow-lg shadow-indigo-500/10 transition-all disabled:opacity-50"
                        >
                          {connectingFacebook ? (
                            <>
                              <Loader2 className="w-3.5 h-3.5 animate-spin" />
                              <span>Connecting via Meta OAuth...</span>
                            </>
                          ) : (
                            <>
                              <Link2 className="w-3.5 h-3.5" />
                              <span>Connect Facebook</span>
                            </>
                          )}
                        </button>
                      )}
                      <button
                        onClick={() => openConnectModal(p.id)}
                        className="w-full text-center text-[11px] text-slate-400 hover:text-slate-200 underline block"
                      >
                        Or link Personal Account (for manual copy & post)
                      </button>
                    </div>
                  ) : (
                    <button
                      onClick={() => openConnectModal(p.id)}
                      className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-gradient-to-r from-brand-600 to-accent-purple hover:from-brand-500 text-xs font-semibold text-white shadow-md transition-all"
                    >
                      <Link2 className="w-3.5 h-3.5" />
                      Connect {p.name}
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </main>

      {/* Facebook OAuth Page Selection Modal */}
      {fbSessionId && (
        <div className="fixed inset-0 bg-black/70 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="bg-[#0d1322] border border-slate-800 rounded-3xl p-6 max-w-lg w-full space-y-5 animate-in fade-in zoom-in-95">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <div>
                <h3 className="text-base font-bold text-white">
                  Select Facebook Page to Connect
                </h3>
                <p className="text-xs text-slate-400">
                  Choose which Facebook Page BrandForge AI should verify and enable for publishing.
                </p>
              </div>
              <button
                onClick={handleCloseFacebookPicker}
                className="text-slate-400 hover:text-white p-1 rounded-lg"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {fbPickerError && (
              <div className="p-3 rounded-xl bg-red-950/50 border border-red-500/40 text-xs text-red-200 flex items-start gap-2">
                <AlertTriangle className="w-4 h-4 text-red-400 shrink-0 mt-0.5" />
                <span>{fbPickerError}</span>
              </div>
            )}

            {fbPagesLoading ? (
              <div className="py-8 flex flex-col items-center justify-center gap-2 text-xs text-slate-400">
                <Loader2 className="w-6 h-6 animate-spin text-brand-400" />
                <span>Loading your Facebook Pages...</span>
              </div>
            ) : fbPages.length === 0 ? (
              <div className="py-6 text-center space-y-3">
                <p className="text-xs text-slate-400">
                  No Facebook Pages are available in this session.
                </p>
                <button
                  type="button"
                  onClick={handleCloseFacebookPicker}
                  className="px-4 py-2 rounded-xl bg-slate-900 text-xs font-medium text-slate-300 hover:bg-slate-800"
                >
                  Close
                </button>
              </div>
            ) : (
              <form onSubmit={handleConfirmFacebookPage} className="space-y-4">
                <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
                  {fbPages.map((page) => {
                    const isSelected = fbSelectedPageId === page.page_id;
                    return (
                      <label
                        key={page.page_id}
                        className={`flex items-start gap-3 p-3.5 rounded-2xl border cursor-pointer transition-colors ${
                          isSelected
                            ? "bg-indigo-950/40 border-indigo-500/60"
                            : "bg-slate-900/70 border-slate-800 hover:border-slate-700"
                        } ${!page.eligible ? "opacity-60" : ""}`}
                      >
                        <input
                          type="radio"
                          name="facebook_page_choice"
                          value={page.page_id}
                          checked={isSelected}
                          disabled={!page.eligible || fbSelectingPage}
                          onChange={() => setFbSelectedPageId(page.page_id)}
                          className="mt-1 accent-indigo-500"
                        />
                        <div className="flex-1 min-w-0 space-y-1">
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-sm font-semibold text-white truncate">
                              {page.page_name}
                            </span>
                            <span
                              className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                                page.eligible
                                  ? "bg-emerald-500/10 text-emerald-400 border border-emerald-500/20"
                                  : "bg-amber-500/10 text-amber-300 border border-amber-500/20"
                              }`}
                            >
                              {page.eligible ? "Eligible" : "Insufficient Access"}
                            </span>
                          </div>
                          <div className="text-[11px] text-slate-400 font-mono">
                            Page ID: {page.page_id}
                          </div>
                          {page.tasks && page.tasks.length > 0 && (
                            <div className="flex flex-wrap gap-1 pt-0.5">
                              {page.tasks.map((t) => (
                                <span
                                  key={t}
                                  className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 text-[10px] font-mono"
                                >
                                  {t}
                                </span>
                              ))}
                            </div>
                          )}
                          {!page.eligible && page.ineligible_reason && (
                            <p className="text-[11px] text-amber-300">
                              {page.ineligible_reason}
                            </p>
                          )}
                        </div>
                      </label>
                    );
                  })}
                </div>

                <div className="flex justify-end gap-3 pt-3 border-t border-slate-800">
                  <button
                    type="button"
                    onClick={handleCloseFacebookPicker}
                    disabled={fbSelectingPage}
                    className="px-4 py-2 rounded-xl bg-slate-900 text-xs font-medium text-slate-300 hover:bg-slate-800 disabled:opacity-50"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={
                      fbSelectingPage ||
                      !fbSelectedPageId ||
                      !fbPages.find((p) => p.page_id === fbSelectedPageId && p.eligible)
                    }
                    className="px-5 py-2 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 text-xs font-semibold text-white shadow-md hover:from-blue-500 disabled:opacity-50 inline-flex items-center gap-2"
                  >
                    {fbSelectingPage ? (
                      <>
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                        <span>Verifying & Connecting...</span>
                      </>
                    ) : (
                      <span>Verify & Connect Page</span>
                    )}
                  </button>
                </div>
              </form>
            )}
          </div>
        </div>
      )}

      {/* Connect Account Modal */}
      {isConnectOpen && (
        <div className="fixed inset-0 bg-black/70 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="bg-[#0d1322] border border-slate-800 rounded-3xl p-6 max-w-md w-full space-y-5 animate-in fade-in zoom-in-95">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <div>
                <h3 className="text-base font-bold text-white capitalize">
                  Connect {connectPlatform} Account
                </h3>
                <p className="text-xs text-slate-400">
                  Select your account type and provide connection credentials
                </p>
              </div>
              <button
                onClick={() => setIsConnectOpen(false)}
                className="text-slate-400 hover:text-white p-1 rounded-lg"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleConnectSubmit} className="space-y-4">
              {modalError && (
                <div className="p-3 rounded-xl bg-red-950/50 border border-red-500/40 text-xs text-red-200 flex items-start gap-2">
                  <AlertTriangle className="w-4 h-4 text-red-400 shrink-0 mt-0.5" />
                  <span>{modalError}</span>
                </div>
              )}

              {/* Account Type Selector */}
              {connectPlatform === "linkedin" && linkedinManualMode ? (
                <div className="p-3 rounded-xl bg-sky-950/30 border border-sky-500/20 text-[11px] text-sky-200">
                  LinkedIn is operating in Manual Publishing Mode. Optionally save your LinkedIn profile name for display; no OAuth app or API token is required.
                </div>
              ) : (
                <div>
                  <label className="text-xs font-medium text-slate-300 block mb-1">
                    Account Type
                  </label>
                  <select
                    value={accountType}
                    onChange={(e) => setAccountType(e.target.value)}
                    className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                  >
                    {connectPlatform === "linkedin" && (
                      <>
                        <option value="member">Individual Member Profile (urn:li:person:...) — Individual Profile</option>
                        <option value="page">Company / Organization Page (urn:li:organization:...)</option>
                      </>
                    )}
                    {connectPlatform === "facebook" && (
                      <option value="personal">Personal Profile (Manual Copy & Post Workflow)</option>
                    )}
                    {connectPlatform === "instagram" && (
                      <>
                        <option value="professional">Professional (Creator or Business Account)</option>
                        <option value="personal">Personal Account (Manual Copy & Post Workflow)</option>
                      </>
                    )}
                  </select>
                  <span className="text-[10px] text-slate-500 mt-1 block">
                    {accountType === "personal"
                      ? "Note: Personal accounts enable AI content generation and 1-click manual copy. Official Meta APIs restrict automated dispatch on personal profiles."
                      : "Automated API publishing supported with verified permissions."}
                  </span>
                </div>
              )}

              <div>
                <label className="text-xs font-medium text-slate-300 block mb-1">
                  Account / Profile Display Name
                </label>
                <input
                  type="text"
                  required
                  placeholder={
                    connectPlatform === "linkedin"
                      ? "e.g. Maya Patel or Alex Chen"
                      : "e.g. My Brand Account"
                  }
                  value={accountName}
                  onChange={(e) => setAccountName(e.target.value)}
                  className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                />
              </div>

              {!(connectPlatform === "linkedin" && linkedinManualMode) && (
                <>
                  <div>
                    <label className="text-xs font-medium text-slate-300 block mb-1">
                      Platform Account / URN ID
                    </label>
                    <input
                      type="text"
                      required
                      placeholder={
                        connectPlatform === "linkedin"
                          ? "e.g. urn:li:person:123456"
                          : "e.g. 1029384756"
                      }
                      value={accountId}
                      onChange={(e) => setAccountId(e.target.value)}
                      className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500 font-mono"
                    />
                  </div>

                  <div>
                    <label className="text-xs font-medium text-slate-300 block mb-1">
                      Access Token
                    </label>
                    <input
                      type="password"
                      required
                      autoComplete="off"
                      placeholder="••••••••••••••••••••••••••••••••"
                      value={accessToken}
                      onChange={(e) => setAccessToken(e.target.value)}
                      className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500 font-mono"
                    />
                    <span className="text-[10px] text-slate-500 mt-1 block">
                      Encrypted with Fernet AES at rest on backend. Never displayed back in UI.
                    </span>
                  </div>
                </>
              )}

              <div>
                <label className="text-xs font-medium text-slate-300 block mb-1">
                  Profile URL (Optional)
                </label>
                <input
                  type="url"
                  placeholder={connectPlatform === "linkedin" ? "https://linkedin.com/in/username" : "https://facebook.com/pagename"}
                  value={profileUrl}
                  onChange={(e) => setProfileUrl(e.target.value)}
                  className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                />
              </div>

              <div className="flex justify-end gap-3 pt-3 border-t border-slate-800">
                <button
                  type="button"
                  onClick={() => setIsConnectOpen(false)}
                  className="px-4 py-2 rounded-xl bg-slate-900 text-xs font-medium text-slate-300 hover:bg-slate-800"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={connecting}
                  className="px-5 py-2 rounded-xl bg-gradient-to-r from-brand-600 to-accent-purple text-xs font-semibold text-white shadow-md hover:from-brand-500 disabled:opacity-50"
                >
                  {connecting ? "Connecting..." : "Authorize & Connect"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}

export default function IntegrationsPage() {
  return (
    <Suspense
      fallback={
        <div className="flex-1 flex items-center justify-center min-h-screen">
          <Loader2 className="w-8 h-8 animate-spin text-brand-500" />
        </div>
      }
    >
      <IntegrationsContent />
    </Suspense>
  );
}
