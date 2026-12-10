"use client";

import { useEffect, useState, useCallback } from "react";
import Link from "next/link";
import {
  ArrowRight,
  BarChart3,
  Calendar,
  CheckCircle2,
  Clock,
  FileText,
  Loader2,
  Plus,
  RefreshCw,
  Send,
  Sparkles,
  Star,
  Trash2,
  TrendingUp,
  XCircle,
  Zap,
} from "lucide-react";

import { Header } from "@/components/Header";
import { StatCard } from "@/components/StatCard";
import { StrategyCard } from "@/components/StrategyCard";
import { EmptyState } from "@/components/EmptyState";
import {
  getBrandStats,
  getContentStats,
  listBrandStrategies,
  deleteBrandStrategy,
  ApiError,
} from "@/lib/api";
import { BrandStrategyStats, BrandStrategySummary, ContentStats } from "@/types";

interface DeleteModalState {
  isOpen: boolean;
  strategyId: string;
  brandName: string;
  isDeleting: boolean;
  error: string | null;
}

export default function DashboardPage() {
  const [stats, setStats] = useState<BrandStrategyStats | null>(null);
  const [statsLoading, setStatsLoading] = useState(true);
  const [statsError, setStatsError] = useState<string | null>(null);

  const [contentStats, setContentStats] = useState<ContentStats | null>(null);
  const [contentStatsLoading, setContentStatsLoading] = useState(true);

  const [strategies, setStrategies] = useState<BrandStrategySummary[]>([]);
  const [strategiesLoading, setStrategiesLoading] = useState(true);
  const [strategiesError, setStrategiesError] = useState<string | null>(null);

  const [deleteModal, setDeleteModal] = useState<DeleteModalState>({
    isOpen: false,
    strategyId: "",
    brandName: "",
    isDeleting: false,
    error: null,
  });

  const fetchStats = useCallback(async () => {
    setStatsLoading(true);
    setStatsError(null);
    try {
      const data = await getBrandStats();
      setStats(data);
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setStatsError(err.message);
      } else if (err instanceof Error) {
        setStatsError(err.message);
      } else {
        setStatsError("Failed to load platform statistics.");
      }
      setStats(null);
    } finally {
      setStatsLoading(false);
    }
  }, []);

  const fetchContentStats = useCallback(async () => {
    setContentStatsLoading(true);
    try {
      const data = await getContentStats();
      setContentStats(data);
    } catch {
      setContentStats(null);
    } finally {
      setContentStatsLoading(false);
    }
  }, []);

  const fetchRecentStrategies = useCallback(async () => {
    setStrategiesLoading(true);
    setStrategiesError(null);
    try {
      const data = await listBrandStrategies(0, 6);
      setStrategies(data);
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setStrategiesError(err.message);
      } else if (err instanceof Error) {
        setStrategiesError(err.message);
      } else {
        setStrategiesError("Failed to connect to the BrandForge AI backend.");
      }
      setStrategies([]);
    } finally {
      setStrategiesLoading(false);
    }
  }, []);

  const refreshAll = useCallback(() => {
    fetchStats();
    fetchContentStats();
    fetchRecentStrategies();
  }, [fetchStats, fetchContentStats, fetchRecentStrategies]);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  const promptDelete = (strategyId: string, brandName: string) => {
    setDeleteModal({
      isOpen: true,
      strategyId,
      brandName,
      isDeleting: false,
      error: null,
    });
  };

  const confirmDelete = async () => {
    if (!deleteModal.strategyId || deleteModal.isDeleting) return;

    setDeleteModal((prev) => ({ ...prev, isDeleting: true, error: null }));
    try {
      await deleteBrandStrategy(deleteModal.strategyId);
      setDeleteModal({
        isOpen: false,
        strategyId: "",
        brandName: "",
        isDeleting: false,
        error: null,
      });
      // Refresh both list and dashboard statistics
      refreshAll();
    } catch (err: unknown) {
      const msg =
        err instanceof ApiError
          ? err.message
          : err instanceof Error
          ? err.message
          : "Failed to delete strategy.";
      setDeleteModal((prev) => ({ ...prev, isDeleting: false, error: msg }));
    }
  };

  const hasError = statsError || strategiesError;

  return (
    <div className="flex-1 flex flex-col min-h-screen">
      <Header
        title="Dashboard"
        subtitle="BrandForge AI – Automation Suite | Your Brand. Powered by AI. Automated for Growth."
      />

      <main className="p-4 sm:p-6 lg:p-8 max-w-7xl w-full mx-auto space-y-8">
        {/* Welcome Hero / Banner */}
        <div className="p-5 sm:p-8 rounded-3xl bg-gradient-to-r from-white via-indigo-50/40 to-purple-50/60 border border-slate-200 dark:from-surface-100 dark:via-surface-100/90 dark:to-brand-950/30 dark:border-slate-800/80 relative overflow-hidden shadow-sm">
          <div className="relative z-10 max-w-2xl">
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-brand-50 border border-brand-200 text-brand-700 dark:bg-brand-500/10 dark:border-brand-500/20 dark:text-brand-400 text-xs font-semibold mb-4">
              <Sparkles className="w-3.5 h-3.5" />
              AI-Powered Automation Suite
            </div>
            <h2 className="text-2xl sm:text-3xl font-bold text-slate-900 dark:text-white tracking-tight leading-tight">
              Your Brand. Powered by AI. Automated for Growth.
            </h2>
            <p className="mt-2.5 text-slate-600 dark:text-slate-400 text-sm leading-relaxed">
              Synthesize market intelligence, core positioning, multi-platform content creation,
              and autonomous growth workflows in minutes, audited by an independent executive reviewer.
            </p>
            <div className="mt-6 flex flex-wrap items-center gap-3">
              <Link
                href="/create"
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-gradient-to-r from-brand-600 to-accent-purple hover:from-brand-500 hover:to-accent-purple/90 text-white text-xs font-semibold shadow-md shadow-brand-500/20 transition-all hover:scale-[1.02]"
              >
                <Plus className="w-4 h-4" />
                Create New Strategy
              </Link>
              <Link
                href="/strategies"
                className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-white hover:bg-slate-50 border border-slate-300 text-slate-700 hover:text-slate-900 dark:bg-slate-900 dark:hover:bg-slate-800 dark:border-slate-800 dark:text-slate-300 dark:hover:text-white text-xs font-medium transition-colors"
              >
                Browse History
                <ArrowRight className="w-3.5 h-3.5" />
              </Link>
              <Link
                href="/automations"
                className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-emerald-50 hover:bg-emerald-100 border border-emerald-200 text-emerald-700 dark:bg-emerald-950/40 dark:hover:bg-emerald-900/50 dark:border-emerald-500/30 dark:text-emerald-300 text-xs font-semibold transition-all"
              >
                <Zap className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
                Automation Center
              </Link>
            </div>
          </div>
        </div>

        {/* Backend Error Banner */}
        {hasError && (
          <div className="p-4 rounded-2xl bg-red-950/30 border border-red-500/30 flex items-center justify-between gap-4">
            <div className="flex items-center gap-3 text-xs text-red-300">
              <XCircle className="w-4 h-4 text-red-400 shrink-0" />
              <span>{statsError || strategiesError}</span>
            </div>
            <button
              onClick={refreshAll}
              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-red-900/60 hover:bg-red-900 text-xs text-red-200 border border-red-700/50 transition-colors shrink-0"
            >
              <RefreshCw className="w-3 h-3" />
              Retry
            </button>
          </div>
        )}

        {/* Database Aggregate Analytics Section */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
          <StatCard
            title="Total Strategies"
            value={
              statsLoading
                ? "--"
                : stats
                ? stats.total_strategies.toLocaleString()
                : "--"
            }
            description="Complete database archive"
            icon={FileText}
          />
          <StatCard
            title="Approved Strategies"
            value={
              statsLoading
                ? "--"
                : stats
                ? stats.approved_strategies.toLocaleString()
                : "--"
            }
            description="Executive critic verified"
            icon={CheckCircle2}
          />
          <StatCard
            title="Average Quality Score"
            value={
              statsLoading
                ? "--"
                : stats?.average_critic_score !== null && stats?.average_critic_score !== undefined
                ? `${stats.average_critic_score.toFixed(1)} / 10`
                : "--"
            }
            description="Overall alignment metric"
            icon={Star}
          />
          <StatCard
            title="Critic Approval Rate"
            value={
              statsLoading
                ? "--"
                : stats
                ? `${stats.approval_rate.toFixed(1)}%`
                : "--"
            }
            description="Passed quality threshold"
            icon={TrendingUp}
          />
        </div>

        {/* Content Publishing & Scheduling Pipeline Section */}
        <section className="space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-base font-semibold text-slate-100 flex items-center gap-2">
                <Calendar className="w-4 h-4 text-brand-400" />
                Content Publishing Pipeline
              </h3>
              <p className="text-xs text-slate-400 mt-0.5">
                Real-time automation queue across draft, editorial approval, scheduling, and live publication
              </p>
            </div>
            <Link
              href="/calendar"
              className="inline-flex items-center gap-1.5 text-xs text-brand-400 hover:text-brand-300 font-medium transition-colors"
            >
              Open Calendar
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-4">
            <div className="p-4 rounded-2xl bg-[#0d1322] border border-slate-800 space-y-1">
              <span className="text-[10px] uppercase font-bold text-slate-500 tracking-wider">
                Total Generated
              </span>
              <p className="text-xl font-bold text-white">
                {contentStatsLoading ? "--" : contentStats?.total_posts ?? 0}
              </p>
              <span className="text-[10px] text-slate-500">Across all platforms</span>
            </div>

            <div className="p-4 rounded-2xl bg-[#0d1322] border border-slate-800 space-y-1">
              <span className="text-[10px] uppercase font-bold text-slate-500 tracking-wider">
                Drafts
              </span>
              <p className="text-xl font-bold text-slate-300">
                {contentStatsLoading ? "--" : contentStats?.draft_posts ?? 0}
              </p>
              <span className="text-[10px] text-slate-500">In draft state</span>
            </div>

            <div className="p-4 rounded-2xl bg-[#0d1322] border border-amber-500/20 bg-amber-500/5 space-y-1">
              <span className="text-[10px] uppercase font-bold text-amber-400 tracking-wider">
                Pending Review
              </span>
              <p className="text-xl font-bold text-amber-300">
                {contentStatsLoading ? "--" : contentStats?.pending_approvals ?? 0}
              </p>
              <span className="text-[10px] text-amber-400/70">Awaiting approval</span>
            </div>

            <div className="p-4 rounded-2xl bg-[#0d1322] border border-sky-500/20 bg-sky-500/5 space-y-1">
              <span className="text-[10px] uppercase font-bold text-sky-400 tracking-wider">
                Scheduled
              </span>
              <p className="text-xl font-bold text-sky-300">
                {contentStatsLoading ? "--" : contentStats?.scheduled_posts ?? 0}
              </p>
              <span className="text-[10px] text-sky-400/70">Verified future queue</span>
            </div>

            <div className="p-4 rounded-2xl bg-[#0d1322] border border-emerald-500/20 bg-emerald-500/5 space-y-1">
              <span className="text-[10px] uppercase font-bold text-emerald-400 tracking-wider">
                Published Live
              </span>
              <p className="text-xl font-bold text-emerald-300">
                {contentStatsLoading ? "--" : contentStats?.published_posts ?? 0}
              </p>
              <span className="text-[10px] text-emerald-400/70">API confirmed</span>
            </div>

            <div className="p-4 rounded-2xl bg-[#0d1322] border border-rose-500/20 bg-rose-500/5 space-y-1">
              <span className="text-[10px] uppercase font-bold text-rose-400 tracking-wider">
                Failed Tasks
              </span>
              <p className="text-xl font-bold text-rose-300">
                {contentStatsLoading ? "--" : contentStats?.failed_posts ?? 0}
              </p>
              <span className="text-[10px] text-rose-400/70">Requires retry</span>
            </div>
          </div>

          {/* Upcoming Scheduled Content Preview */}
          {contentStats && contentStats.upcoming_posts.length > 0 && (
            <div className="p-5 rounded-2xl bg-[#0d1322] border border-slate-800 space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold text-slate-300 uppercase tracking-wider">
                  Upcoming Scheduled Content (Asia/Kolkata)
                </span>
                <span className="text-[11px] text-slate-500">
                  Auto-dispatched by background scheduler
                </span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                {contentStats.upcoming_posts.slice(0, 3).map((post) => (
                  <div
                    key={post.id}
                    className="p-3.5 rounded-xl bg-slate-900 border border-slate-800 space-y-2 hover:border-slate-700 transition-colors"
                  >
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-bold uppercase text-[10px] text-brand-400 bg-brand-500/10 border border-brand-500/20 px-2 py-0.5 rounded-lg">
                        {post.platform}
                      </span>
                      <span className="text-[11px] text-slate-400 flex items-center gap-1 font-mono">
                        <Clock className="w-3 h-3 text-brand-400" />
                        {post.scheduled_time
                          ? new Date(post.scheduled_time).toLocaleDateString([], {
                              month: "short",
                              day: "numeric",
                            })
                          : "Draft"}
                      </span>
                    </div>
                    <p className="text-xs text-slate-200 line-clamp-2 font-medium">
                      {post.headline || post.content}
                    </p>
                    <div className="pt-1 flex items-center justify-between text-[11px]">
                      <span className="text-slate-500 capitalize">{post.brand_name}</span>
                      <Link
                        href="/calendar"
                        className="text-brand-400 hover:text-brand-300 font-semibold"
                      >
                        Manage →
                      </Link>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>

        {/* Recent Strategies Section */}
        <section className="space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-base font-semibold text-slate-100">
                Recent Brand Strategies
              </h3>
              <p className="text-xs text-slate-400 mt-0.5">
                Saved deliverables from the autonomous pipeline
              </p>
            </div>

            {strategies.length > 0 && (
              <Link
                href="/strategies"
                className="inline-flex items-center gap-1.5 text-xs text-slate-400 hover:text-brand-400 font-medium transition-colors"
              >
                View all
                <ArrowRight className="w-3.5 h-3.5" />
              </Link>
            )}
          </div>

          {/* Loading State */}
          {strategiesLoading && (
            <div className="p-12 rounded-3xl bg-[#0d1322] border border-slate-800 text-center space-y-3">
              <div className="w-8 h-8 border-2 border-brand-500 border-t-transparent rounded-full animate-spin mx-auto" />
              <p className="text-xs text-slate-400">Loading recent strategies...</p>
            </div>
          )}

          {/* Empty State */}
          {!strategiesLoading && !strategiesError && strategies.length === 0 && (
            <EmptyState
              title="No Brand Strategies Yet"
              description="Get started by submitting your first brand brief. The autonomous agent swarm will generate a comprehensive strategy report."
              actionText="Create New Strategy"
              actionHref="/create"
            />
          )}

          {/* Real Strategies Cards */}
          {!strategiesLoading && !strategiesError && strategies.length > 0 && (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
              {strategies.map((strategy) => (
                <StrategyCard
                  key={strategy.strategy_id}
                  strategy={strategy}
                  onDelete={promptDelete}
                />
              ))}
            </div>
          )}
        </section>
      </main>

      {/* Confirmation Dialog Modal for Deletion */}
      {deleteModal.isOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm animate-in fade-in duration-150">
          <div
            className="w-full max-w-md p-6 rounded-3xl bg-[#0d1322] border border-slate-800 shadow-2xl space-y-5"
            role="dialog"
            aria-modal="true"
          >
            <div className="flex items-start gap-4">
              <div className="w-10 h-10 rounded-2xl bg-rose-500/10 border border-rose-500/20 flex items-center justify-center text-rose-400 shrink-0">
                <Trash2 className="w-5 h-5" />
              </div>
              <div className="space-y-1">
                <h3 className="text-base font-semibold text-white">
                  Delete Brand Strategy?
                </h3>
                <p className="text-xs text-slate-400 leading-relaxed">
                  Are you sure you want to permanently delete{" "}
                  <strong className="text-slate-200">
                    &ldquo;{deleteModal.brandName}&rdquo;
                  </strong>
                  ? All synthesized specialist deliverables and quality reviews will be removed from the database.
                </p>
              </div>
            </div>

            {deleteModal.error && (
              <div className="p-3 rounded-xl bg-red-950/40 border border-red-500/30 text-xs text-red-300 flex items-center gap-2">
                <XCircle className="w-4 h-4 shrink-0" />
                <span>{deleteModal.error}</span>
              </div>
            )}

            <div className="flex items-center justify-end gap-3 pt-2">
              <button
                type="button"
                disabled={deleteModal.isDeleting}
                onClick={() =>
                  setDeleteModal({
                    isOpen: false,
                    strategyId: "",
                    brandName: "",
                    isDeleting: false,
                    error: null,
                  })
                }
                className="px-4 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs font-medium text-slate-300 hover:text-white transition-colors disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={deleteModal.isDeleting}
                onClick={confirmDelete}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-500 text-xs font-semibold text-white shadow-md shadow-rose-600/20 transition-all disabled:opacity-50"
              >
                {deleteModal.isDeleting ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    Deleting...
                  </>
                ) : (
                  <>
                    <Trash2 className="w-3.5 h-3.5" />
                    Confirm Delete
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
