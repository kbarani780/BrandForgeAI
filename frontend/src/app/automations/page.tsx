"use client";

import { useEffect, useState, useCallback, Suspense } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  AlertTriangle,
  Bot,
  Calendar,
  CheckCircle2,
  Clock,
  Cpu,
  Edit2,
  History,
  Layers,
  Loader2,
  Play,
  PlusCircle,
  Radio,
  RefreshCw,
  Sparkles,
  ToggleLeft,
  ToggleRight,
  Trash2,
  X,
  XCircle,
  Zap,
} from "lucide-react";
import { Header } from "@/components/Header";
import {
  createAutomation,
  deleteAutomation,
  getAutomationExecutions,
  getAutomationStats,
  getLinkedInStatus,
  listAutomations,
  listBrandStrategies,
  runAutomationNow,
  toggleAutomation,
  updateAutomation,
} from "@/lib/api";
import { Automation, AutomationExecution, AutomationStats, BrandStrategySummary } from "@/types";

const SCHEDULE_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const SCHEDULE_TIMEZONES = ["Asia/Kolkata", "UTC", "America/New_York", "America/Los_Angeles", "Europe/London"];

function AutomationsContent() {
  const searchParams = useSearchParams();
  const filterStrategyId = searchParams.get("strategy_id") || undefined;

  const [stats, setStats] = useState<AutomationStats | null>(null);
  const [linkedinManualMode, setLinkedinManualMode] = useState(true);

  useEffect(() => {
    getLinkedInStatus()
      .then((res) => setLinkedinManualMode(res.manual_mode ?? true))
      .catch(() => setLinkedinManualMode(true));
  }, []);
  const [automations, setAutomations] = useState<Automation[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notification, setNotification] = useState<string | null>(null);

  // Filters
  const [platformFilter, setPlatformFilter] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<string>("all");

  // Running action state
  const [runningId, setRunningId] = useState<string | null>(null);

  // Edit modal
  const [editingAutomation, setEditingAutomation] = useState<Automation | null>(null);
  const [editSaving, setEditSaving] = useState(false);

  // Create recurring automation modal
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [strategies, setStrategies] = useState<BrandStrategySummary[]>([]);
  const [createSaving, setCreateSaving] = useState(false);
  const [newForm, setNewForm] = useState({
    strategy_id: "",
    brand_name: "",
    name: "",
    platforms: ["instagram"] as string[],
    frequency: "daily",
    preferred_days: ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"] as string[],
    preferred_time: "09:00",
    timezone: "Asia/Kolkata",
    posts_per_day: 1,
    content_type: "Brand Storytelling",
    brand_voice: "Professional & Engaging",
    target_audience: "Primary Brand Audience",
    publish_mode: "manual",
    approval_required: true,
    start_date: "",
    end_date: "",
  });

  useEffect(() => {
    listBrandStrategies(0, 30)
      .then((list) => {
        setStrategies(list);
        if (list[0]) {
          setNewForm((prev) => ({
            ...prev,
            strategy_id: prev.strategy_id || list[0].strategy_id,
            brand_name: prev.brand_name || list[0].brand_name,
          }));
        }
      })
      .catch(() => {});
  }, []);

  // History modal
  const [historyAutomation, setHistoryAutomation] = useState<Automation | null>(null);
  const [executions, setExecutions] = useState<AutomationExecution[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [statsRes, listRes] = await Promise.all([
        getAutomationStats(),
        listAutomations({
          strategy_id: filterStrategyId,
          platform: platformFilter === "all" ? undefined : platformFilter,
          status: statusFilter === "all" ? undefined : statusFilter,
        }),
      ]);
      setStats(statsRes);
      setAutomations(listRes);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to load automations.");
    } finally {
      setLoading(false);
    }
  }, [filterStrategyId, platformFilter, statusFilter]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleToggle = async (auto: Automation) => {
    try {
      const updated = await toggleAutomation(auto.id);
      setAutomations((prev) => prev.map((a) => (a.id === auto.id ? updated : a)));
      setNotification(`Automation "${auto.name}" is now ${updated.status}.`);
      setTimeout(() => setNotification(null), 3000);
      const newStats = await getAutomationStats();
      setStats(newStats);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to toggle automation status.");
    }
  };

  const handleRunNow = async (auto: Automation) => {
    if (runningId) return;
    setRunningId(auto.id);
    try {
      const exec = await runAutomationNow(auto.id);
      setNotification(`Execution completed successfully! Generated ${exec.items_generated} item(s).`);
      setTimeout(() => setNotification(null), 4000);
      await loadData();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to run automation.");
    } finally {
      setRunningId(null);
    }
  };

  const handleDelete = async (auto: Automation) => {
    if (!window.confirm(`Are you sure you want to delete "${auto.name}"?`)) return;
    try {
      await deleteAutomation(auto.id);
      setAutomations((prev) => prev.filter((a) => a.id !== auto.id));
      setNotification(`Deleted automation "${auto.name}".`);
      setTimeout(() => setNotification(null), 3000);
      const newStats = await getAutomationStats();
      setStats(newStats);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to delete automation.");
    }
  };

  const openHistory = async (auto: Automation) => {
    setHistoryAutomation(auto);
    setLoadingHistory(true);
    try {
      const history = await getAutomationExecutions(auto.id);
      setExecutions(history);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to load execution logs.");
    } finally {
      setLoadingHistory(false);
    }
  };

  const handleSaveEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingAutomation) return;
    setEditSaving(true);
    try {
      const updated = await updateAutomation(editingAutomation.id, editingAutomation);
      setAutomations((prev) => prev.map((a) => (a.id === updated.id ? updated : a)));
      setEditingAutomation(null);
      setNotification("Automation settings saved successfully.");
      setTimeout(() => setNotification(null), 3000);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to update automation.");
    } finally {
      setEditSaving(false);
    }
  };

  const handleCreateSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (newForm.platforms.length === 0) {
      setError("Select at least one platform for the recurring workflow.");
      return;
    }
    setCreateSaving(true);
    setError(null);
    try {
      const created = await createAutomation({
        strategy_id: newForm.strategy_id || null,
        brand_name: newForm.brand_name || "BrandForge AI",
        name: newForm.name || `${newForm.brand_name || "Brand"} ${newForm.frequency} Workflow`,
        platform: newForm.platforms[0],
        platforms: newForm.platforms,
        frequency: newForm.frequency,
        preferred_days: newForm.preferred_days,
        preferred_time: newForm.preferred_time,
        timezone: newForm.timezone,
        posts_per_day: newForm.posts_per_day,
        content_type: newForm.content_type,
        brand_voice: newForm.brand_voice,
        target_audience: newForm.target_audience,
        publish_mode: newForm.publish_mode,
        approval_required: newForm.approval_required,
        start_date: newForm.start_date ? new Date(newForm.start_date).toISOString() : null,
        end_date: newForm.end_date ? new Date(newForm.end_date).toISOString() : null,
      });
      setAutomations((prev) => [created, ...prev]);
      setShowCreateModal(false);
      setNotification(`Created recurring automation "${created.name}".`);
      setTimeout(() => setNotification(null), 4000);
      const newStats = await getAutomationStats();
      setStats(newStats);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to create recurring automation.");
    } finally {
      setCreateSaving(false);
    }
  };

  const getPlatformBadge = (platform: string) => {
    const p = platform.toLowerCase();
    if (p === "linkedin") {
      return (
        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-sky-500/10 text-sky-400 border border-sky-500/20">
          LinkedIn
        </span>
      );
    }
    if (p === "instagram") {
      return (
        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-pink-500/10 text-pink-400 border border-pink-500/20">
          Instagram
        </span>
      );
    }
    if (p === "facebook") {
      return (
        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-indigo-500/10 text-indigo-400 border border-indigo-500/20">
          Facebook
        </span>
      );
    }
    if (p === "approval") {
      return (
        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-500/10 text-amber-400 border border-amber-500/20">
          Editorial Review
        </span>
      );
    }
    if (p === "planning") {
      return (
        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-purple-500/10 text-purple-400 border border-purple-500/20">
          Strategic Planning
        </span>
      );
    }
    return (
      <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
        Multi-Platform
      </span>
    );
  };

  return (
    <div className="flex-1 flex flex-col min-h-screen">
      <Header
        title="Automation Center"
        subtitle="Autonomous brand workflows, scheduling engines, and growth automation telemetry"
      />

      <main className="p-4 sm:p-6 lg:p-8 max-w-7xl w-full mx-auto space-y-8">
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

        {/* Real-time Metrics Dashboard Bar */}
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-4">
          <div className="p-4 rounded-2xl bg-[#0d1322] border border-slate-800 space-y-1">
            <span className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
              Total Automations
            </span>
            <div className="text-xl font-bold text-white">
              {stats ? stats.total_automations : "-"}
            </div>
          </div>
          <div className="p-4 rounded-2xl bg-[#0d1322] border border-slate-800 space-y-1">
            <span className="text-[10px] font-medium uppercase tracking-wider text-emerald-400">
              Active Engines
            </span>
            <div className="text-xl font-bold text-emerald-400">
              {stats ? stats.active_automations : "-"}
            </div>
          </div>
          <div className="p-4 rounded-2xl bg-[#0d1322] border border-slate-800 space-y-1">
            <span className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
              Paused Engines
            </span>
            <div className="text-xl font-bold text-slate-300">
              {stats ? stats.paused_automations : "-"}
            </div>
          </div>
          <div className="p-4 rounded-2xl bg-[#0d1322] border border-slate-800 space-y-1">
            <span className="text-[10px] font-medium uppercase tracking-wider text-brand-400">
              Posts Scheduled
            </span>
            <div className="text-xl font-bold text-brand-300">
              {stats ? stats.posts_scheduled : "-"}
            </div>
          </div>
          <div className="p-4 rounded-2xl bg-[#0d1322] border border-slate-800 space-y-1">
            <span className="text-[10px] font-medium uppercase tracking-wider text-teal-400">
              Posts Published
            </span>
            <div className="text-xl font-bold text-teal-300">
              {stats ? stats.posts_published : "-"}
            </div>
          </div>
          <div className="p-4 rounded-2xl bg-[#0d1322] border border-slate-800 space-y-1">
            <span className="text-[10px] font-medium uppercase tracking-wider text-rose-400">
              Failed Tasks
            </span>
            <div className="text-xl font-bold text-rose-400">
              {stats ? stats.failed_tasks : "-"}
            </div>
          </div>
        </div>

        {/* Filter Bar & Quick Actions */}
        <div className="flex flex-wrap items-center justify-between gap-4 p-4 rounded-2xl bg-[#0d1322] border border-slate-800">
          <div className="flex flex-wrap items-center gap-3">
            <div>
              <label className="text-[10px] uppercase font-bold text-slate-400 tracking-wider block mb-1">
                Platform
              </label>
              <select
                value={platformFilter}
                onChange={(e) => setPlatformFilter(e.target.value)}
                className="bg-slate-900 border border-slate-800 rounded-xl px-3 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-brand-500"
              >
                <option value="all">All Platforms</option>
                <option value="linkedin">LinkedIn</option>
                <option value="instagram">Instagram</option>
                <option value="facebook">Facebook</option>
                <option value="multi-platform">Multi-Platform</option>
                <option value="approval">Editorial Approval</option>
                <option value="planning">Weekly Planning</option>
              </select>
            </div>

            <div>
              <label className="text-[10px] uppercase font-bold text-slate-400 tracking-wider block mb-1">
                Status
              </label>
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="bg-slate-900 border border-slate-800 rounded-xl px-3 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-brand-500"
              >
                <option value="all">All Statuses</option>
                <option value="active">Active Only</option>
                <option value="paused">Paused Only</option>
              </select>
            </div>

            {filterStrategyId && (
              <div className="self-end pb-1">
                <Link
                  href="/automations"
                  className="text-xs text-brand-400 hover:text-brand-300 underline"
                >
                  Clear strategy filter
                </Link>
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => setShowCreateModal(true)}
              className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-xl bg-gradient-to-r from-brand-600 to-accent-purple text-xs font-semibold text-white shadow-md"
            >
              <PlusCircle className="w-3.5 h-3.5" />
              New Recurring Schedule
            </button>
            <Link
              href="/calendar"
              className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-xs font-medium text-slate-200 border border-slate-800 transition-colors"
            >
              <Calendar className="w-3.5 h-3.5 text-brand-400" />
              Content Calendar
            </Link>
            <Link
              href="/integrations"
              className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-xs font-medium text-slate-200 border border-slate-800 transition-colors"
            >
              <Radio className="w-3.5 h-3.5 text-emerald-400" />
              Connected Accounts
            </Link>
            <button
              onClick={loadData}
              disabled={loading}
              className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-xs font-medium text-slate-200 border border-slate-800 transition-colors disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
        </div>

        {/* Loading State */}
        {loading && (
          <div className="p-16 rounded-3xl bg-[#0d1322] border border-slate-800 text-center space-y-4">
            <div className="w-10 h-10 border-2 border-brand-500 border-t-transparent rounded-full animate-spin mx-auto" />
            <h3 className="text-sm font-semibold text-slate-200">
              Loading Automation Workflows...
            </h3>
          </div>
        )}

        {/* Empty State */}
        {!loading && automations.length === 0 && (
          <div className="p-16 rounded-3xl bg-[#0d1322] border border-slate-800 text-center space-y-4">
            <div className="w-12 h-12 rounded-2xl bg-brand-500/10 border border-brand-500/20 flex items-center justify-center mx-auto text-brand-400">
              <Zap className="w-6 h-6" />
            </div>
            <div className="space-y-1">
              <h3 className="text-base font-semibold text-white">No Automations Configured</h3>
              <p className="text-xs text-slate-400 max-w-md mx-auto">
                Generate a brand strategy first, then click &quot;Build My Automations&quot; to deploy 6 automated brand growth workflows.
              </p>
            </div>
            <Link
              href="/strategies"
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-gradient-to-r from-brand-600 to-accent-purple text-xs font-semibold text-white shadow-md hover:from-brand-500 hover:to-accent-purple/90"
            >
              <PlusCircle className="w-4 h-4" />
              View Strategies
            </Link>
          </div>
        )}

        {/* Automation Cards Grid */}
        {!loading && automations.length > 0 && (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
            {automations.map((auto) => {
              const isRunning = runningId === auto.id;
              const isActive = auto.status === "active";

              return (
                <div
                  key={auto.id}
                  className="rounded-3xl bg-[#0d1322] border border-slate-800 p-6 flex flex-col justify-between space-y-6 hover:border-slate-700 transition-all shadow-lg shadow-black/20"
                >
                  {/* Top Bar: Platform Badge & Status Switch */}
                  <div className="space-y-3">
                    <div className="flex items-center justify-between gap-3">
                      {getPlatformBadge(auto.platform)}
                      <button
                        onClick={() => handleToggle(auto)}
                        className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold border transition-all ${
                          isActive
                            ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/20 hover:bg-emerald-500/20"
                            : "bg-slate-800 text-slate-400 border-slate-700 hover:bg-slate-700"
                        }`}
                      >
                        {isActive ? (
                          <>
                            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
                            <span>Active</span>
                          </>
                        ) : (
                          <>
                            <span className="w-1.5 h-1.5 rounded-full bg-slate-500" />
                            <span>Paused</span>
                          </>
                        )}
                      </button>
                    </div>

                    {/* Automation Title & Brand */}
                    <div>
                      <span className="text-[10px] uppercase font-bold text-slate-500 tracking-wider">
                        {auto.brand_name}
                      </span>
                      <h4 className="text-base font-bold text-white tracking-tight leading-snug">
                        {auto.name}
                      </h4>
                    </div>

                    <p className="text-xs text-slate-400 leading-relaxed line-clamp-2">
                      {auto.description || "Automated brand workflow schedule."}
                    </p>
                  </div>

                  {/* Schedule & Timing Info */}
                  <div className="p-3.5 rounded-2xl bg-slate-900/80 border border-slate-800/80 space-y-2 text-xs">
                    <div className="flex items-center justify-between text-slate-300">
                      <span className="text-slate-500 flex items-center gap-1.5">
                        <Clock className="w-3.5 h-3.5 text-brand-400" />
                        Frequency
                      </span>
                      <span className="font-medium capitalize">{auto.frequency}</span>
                    </div>

                    <div className="flex items-center justify-between text-slate-300">
                      <span className="text-slate-500 flex items-center gap-1.5">
                        <Calendar className="w-3.5 h-3.5 text-brand-400" />
                        Preferred Days
                      </span>
                      <span className="font-medium text-[11px] truncate max-w-[150px]">
                        {auto.preferred_days && auto.preferred_days.length > 0
                          ? auto.preferred_days.slice(0, 3).join(", ") +
                            (auto.preferred_days.length > 3 ? "..." : "")
                          : "Everyday"}
                      </span>
                    </div>

                    <div className="flex items-center justify-between text-slate-300">
                      <span className="text-slate-500 flex items-center gap-1.5">
                        <CheckCircle2 className="w-3.5 h-3.5 text-teal-400" />
                        Approval Required
                      </span>
                      <span className="font-medium">
                        {auto.approval_required ? "Yes (Review Queue)" : "No (Auto-Schedule)"}
                      </span>
                    </div>

                    {(auto.platform === "linkedin" || auto.platform === "multi-platform") && linkedinManualMode && (
                      <div className="flex items-center justify-between text-slate-300 pt-1 border-t border-slate-800/70">
                        <span className="text-slate-500 flex items-center gap-1.5">
                          <Radio className="w-3.5 h-3.5 text-sky-400" />
                          Publishing
                        </span>
                        <span className="font-semibold text-sky-300 text-[11px]">
                          LinkedIn – Manual Publishing
                        </span>
                      </div>
                    )}
                  </div>

                  {/* Actions Footer */}
                  <div className="pt-2 border-t border-slate-800/80 flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1">
                      <button
                        onClick={() => handleRunNow(auto)}
                        disabled={isRunning}
                        title="Run this automation immediately"
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-brand-600/20 hover:bg-brand-600/30 text-brand-300 border border-brand-500/30 text-xs font-semibold transition-all disabled:opacity-50"
                      >
                        {isRunning ? (
                          <>
                            <Loader2 className="w-3.5 h-3.5 animate-spin" />
                            <span>Running...</span>
                          </>
                        ) : (
                          <>
                            <Play className="w-3.5 h-3.5 fill-current" />
                            <span>Run Now</span>
                          </>
                        )}
                      </button>

                      <button
                        onClick={() => openHistory(auto)}
                        title="View Execution Logs"
                        className="p-2 rounded-xl text-slate-400 hover:text-white hover:bg-slate-800 transition-colors"
                      >
                        <History className="w-4 h-4" />
                      </button>

                      <button
                        onClick={() => setEditingAutomation(auto)}
                        title="Edit Configuration"
                        className="p-2 rounded-xl text-slate-400 hover:text-white hover:bg-slate-800 transition-colors"
                      >
                        <Edit2 className="w-4 h-4" />
                      </button>
                    </div>

                    <button
                      onClick={() => handleDelete(auto)}
                      title="Delete Automation"
                      className="p-2 rounded-xl text-slate-500 hover:text-rose-400 hover:bg-rose-950/20 transition-colors"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </main>

      {/* Edit Configuration Modal */}
      {editingAutomation && (
        <div className="fixed inset-0 bg-black/70 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="bg-[#0d1322] border border-slate-800 rounded-3xl p-6 max-w-xl w-full max-h-[90vh] overflow-y-auto space-y-5 animate-in fade-in zoom-in-95">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <div>
                <h3 className="text-base font-bold text-white">Configure Automation</h3>
                <p className="text-xs text-slate-400">{editingAutomation.name}</p>
              </div>
              <button
                onClick={() => setEditingAutomation(null)}
                className="text-slate-400 hover:text-white p-1 rounded-lg"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleSaveEdit} className="space-y-4">
              <div>
                <label className="text-xs font-medium text-slate-300 block mb-1">
                  Workflow Name
                </label>
                <input
                  type="text"
                  value={editingAutomation.name}
                  onChange={(e) =>
                    setEditingAutomation({ ...editingAutomation, name: e.target.value })
                  }
                  required
                  className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-medium text-slate-300 block mb-1">
                    Frequency
                  </label>
                  <select
                    value={editingAutomation.frequency}
                    onChange={(e) =>
                      setEditingAutomation({ ...editingAutomation, frequency: e.target.value })
                    }
                    className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                  >
                    <option value="daily">Daily</option>
                    <option value="weekdays">Weekdays (Mon-Fri)</option>
                    <option value="weekly">Weekly</option>
                    <option value="bi-weekly">Bi-Weekly</option>
                    <option value="monthly">Monthly</option>
                    <option value="custom">Custom Days</option>
                  </select>
                </div>

                <div>
                  <label className="text-xs font-medium text-slate-300 block mb-1">
                    Posting Time (HH:MM)
                  </label>
                  <input
                    type="time"
                    value={editingAutomation.preferred_time}
                    onChange={(e) =>
                      setEditingAutomation({ ...editingAutomation, preferred_time: e.target.value })
                    }
                    className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                <div>
                  <label className="text-xs font-medium text-slate-300 block mb-1">
                    Timezone
                  </label>
                  <select
                    value={editingAutomation.timezone}
                    onChange={(e) =>
                      setEditingAutomation({ ...editingAutomation, timezone: e.target.value })
                    }
                    className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                  >
                    {SCHEDULE_TIMEZONES.map((tz) => (
                      <option key={tz} value={tz}>
                        {tz}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="text-xs font-medium text-slate-300 block mb-1">
                    Posts / Day
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={10}
                    value={editingAutomation.posts_per_day ?? 1}
                    onChange={(e) =>
                      setEditingAutomation({
                        ...editingAutomation,
                        posts_per_day: Math.max(1, Math.min(10, Number(e.target.value) || 1)),
                      })
                    }
                    className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                  />
                </div>
                <div>
                  <label className="text-xs font-medium text-slate-300 block mb-1">
                    Publish Mode
                  </label>
                  <select
                    value={editingAutomation.publish_mode || "manual"}
                    onChange={(e) =>
                      setEditingAutomation({ ...editingAutomation, publish_mode: e.target.value })
                    }
                    className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                  >
                    <option value="manual">Manual Approval / Copy & Post</option>
                    <option value="auto">Auto (Connected Eligible Only)</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="text-xs font-medium text-slate-300 block mb-1">
                  Brand Voice & Tone
                </label>
                <input
                  type="text"
                  value={editingAutomation.brand_voice}
                  onChange={(e) =>
                    setEditingAutomation({ ...editingAutomation, brand_voice: e.target.value })
                  }
                  className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                />
              </div>

              <div>
                <label className="text-xs font-medium text-slate-300 block mb-1">
                  Target Audience
                </label>
                <textarea
                  rows={2}
                  value={editingAutomation.target_audience}
                  onChange={(e) =>
                    setEditingAutomation({ ...editingAutomation, target_audience: e.target.value })
                  }
                  className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500 resize-none"
                />
              </div>

              <div className="flex items-center gap-2 pt-2">
                <input
                  type="checkbox"
                  id="approval_req"
                  checked={editingAutomation.approval_required}
                  onChange={(e) =>
                    setEditingAutomation({
                      ...editingAutomation,
                      approval_required: e.target.checked,
                    })
                  }
                  className="rounded border-slate-800 bg-slate-900 text-brand-500 focus:ring-0"
                />
                <label htmlFor="approval_req" className="text-xs font-medium text-slate-300">
                  Require human editorial review before publishing to calendar
                </label>
              </div>

              <div className="pt-4 border-t border-slate-800 flex justify-end gap-3">
                <button
                  type="button"
                  onClick={() => setEditingAutomation(null)}
                  className="px-4 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-xs font-medium text-slate-300 border border-slate-800"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={editSaving}
                  className="px-5 py-2 rounded-xl bg-gradient-to-r from-brand-600 to-accent-purple text-xs font-semibold text-white shadow-md hover:from-brand-500 disabled:opacity-50"
                >
                  {editSaving ? "Saving..." : "Save Settings"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Create Recurring Schedule Modal */}
      {showCreateModal && (
        <div className="fixed inset-0 bg-black/70 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="bg-[#0d1322] border border-slate-800 rounded-3xl p-6 max-w-2xl w-full max-h-[90vh] overflow-y-auto space-y-5">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <div>
                <h3 className="text-base font-bold text-white">Create Recurring Content Schedule</h3>
                <p className="text-xs text-slate-400">
                  Configure platform(s), frequency, timezone, posts per day, and approval safeguards
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowCreateModal(false)}
                className="text-slate-400 hover:text-white p-1 rounded-lg"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleCreateSubmit} className="space-y-4 text-xs">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="font-medium text-slate-300 block mb-1">Brand Strategy</label>
                  <select
                    value={newForm.strategy_id}
                    onChange={(e) => {
                      const chosen = strategies.find((s) => s.strategy_id === e.target.value);
                      setNewForm({
                        ...newForm,
                        strategy_id: e.target.value,
                        brand_name: chosen?.brand_name || newForm.brand_name,
                      });
                    }}
                    className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-white"
                  >
                    <option value="">Custom Brand Name</option>
                    {strategies.map((s) => (
                      <option key={s.strategy_id} value={s.strategy_id}>
                        {s.brand_name} ({s.industry})
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="font-medium text-slate-300 block mb-1">Workflow Name</label>
                  <input
                    type="text"
                    required
                    value={newForm.name}
                    onChange={(e) => setNewForm({ ...newForm, name: e.target.value })}
                    placeholder="e.g. Daily Instagram Brand Engine"
                    className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-white"
                  />
                </div>
              </div>

              <div>
                <label className="font-medium text-slate-300 block mb-1.5">Target Platforms</label>
                <div className="flex flex-wrap gap-2">
                  {["instagram", "facebook", "linkedin"].map((plat) => {
                    const checked = newForm.platforms.includes(plat);
                    return (
                      <button
                        key={plat}
                        type="button"
                        onClick={() => {
                          const next = checked
                            ? newForm.platforms.filter((p) => p !== plat)
                            : [...newForm.platforms, plat];
                          setNewForm({ ...newForm, platforms: next });
                        }}
                        className={`px-3 py-1.5 rounded-lg border font-semibold capitalize ${
                          checked
                            ? "bg-brand-600/20 border-brand-500 text-brand-300"
                            : "bg-slate-900 border-slate-800 text-slate-400"
                        }`}
                      >
                        {plat}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <div>
                  <label className="font-medium text-slate-300 block mb-1">Frequency</label>
                  <select
                    value={newForm.frequency}
                    onChange={(e) => setNewForm({ ...newForm, frequency: e.target.value })}
                    className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-white"
                  >
                    <option value="daily">Daily</option>
                    <option value="weekdays">Weekdays</option>
                    <option value="weekly">Weekly</option>
                    <option value="bi-weekly">Bi-Weekly</option>
                    <option value="monthly">Monthly</option>
                    <option value="custom">Custom Days</option>
                  </select>
                </div>
                <div>
                  <label className="font-medium text-slate-300 block mb-1">Preferred Time</label>
                  <input
                    type="time"
                    value={newForm.preferred_time}
                    onChange={(e) => setNewForm({ ...newForm, preferred_time: e.target.value })}
                    className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-white"
                  />
                </div>
                <div>
                  <label className="font-medium text-slate-300 block mb-1">Timezone</label>
                  <select
                    value={newForm.timezone}
                    onChange={(e) => setNewForm({ ...newForm, timezone: e.target.value })}
                    className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-white"
                  >
                    {SCHEDULE_TIMEZONES.map((tz) => (
                      <option key={tz} value={tz}>
                        {tz}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="font-medium text-slate-300 block mb-1">Posts / Day</label>
                  <input
                    type="number"
                    min={1}
                    max={10}
                    value={newForm.posts_per_day}
                    onChange={(e) =>
                      setNewForm({ ...newForm, posts_per_day: Math.max(1, Math.min(10, Number(e.target.value) || 1)) })
                    }
                    className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-white"
                  />
                </div>
              </div>

              {(newForm.frequency === "weekly" || newForm.frequency === "custom" || newForm.frequency === "bi-weekly") && (
                <div>
                  <label className="font-medium text-slate-300 block mb-1.5">Selected Weekdays</label>
                  <div className="flex flex-wrap gap-1.5">
                    {SCHEDULE_DAYS.map((day) => {
                      const active = newForm.preferred_days.includes(day);
                      return (
                        <button
                          key={day}
                          type="button"
                          onClick={() => {
                            const next = active
                              ? newForm.preferred_days.filter((d) => d !== day)
                              : [...newForm.preferred_days, day];
                            setNewForm({ ...newForm, preferred_days: next });
                          }}
                          className={`px-2.5 py-1 rounded-md border text-[11px] ${
                            active
                              ? "bg-brand-600/20 border-brand-500 text-brand-300"
                              : "bg-slate-900 border-slate-800 text-slate-400"
                          }`}
                        >
                          {day.slice(0, 3)}
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="font-medium text-slate-300 block mb-1">Start Date</label>
                  <input
                    type="datetime-local"
                    value={newForm.start_date}
                    onChange={(e) => setNewForm({ ...newForm, start_date: e.target.value })}
                    className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-white"
                  />
                </div>
                <div>
                  <label className="font-medium text-slate-300 block mb-1">Optional End Date</label>
                  <input
                    type="datetime-local"
                    value={newForm.end_date}
                    onChange={(e) => setNewForm({ ...newForm, end_date: e.target.value })}
                    className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-white"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="font-medium text-slate-300 block mb-1">Content Category</label>
                  <input
                    type="text"
                    value={newForm.content_type}
                    onChange={(e) => setNewForm({ ...newForm, content_type: e.target.value })}
                    className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-white"
                  />
                </div>
                <div>
                  <label className="font-medium text-slate-300 block mb-1">Brand Tone</label>
                  <input
                    type="text"
                    value={newForm.brand_voice}
                    onChange={(e) => setNewForm({ ...newForm, brand_voice: e.target.value })}
                    className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-white"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 items-center">
                <div>
                  <label className="font-medium text-slate-300 block mb-1">Publishing Mode</label>
                  <select
                    value={newForm.publish_mode}
                    onChange={(e) => setNewForm({ ...newForm, publish_mode: e.target.value })}
                    className="w-full bg-slate-900 border border-slate-800 rounded-xl px-3 py-2 text-white"
                  >
                    <option value="manual">Manual Mode (Copy & Post / Reminder)</option>
                    <option value="auto">Automatic (Connected Eligible Accounts Only)</option>
                  </select>
                </div>
                <label className="flex items-center gap-2 pt-4 text-slate-300">
                  <input
                    type="checkbox"
                    checked={newForm.approval_required}
                    onChange={(e) => setNewForm({ ...newForm, approval_required: e.target.checked })}
                    className="rounded border-slate-800 bg-slate-900 text-brand-500"
                  />
                  <span>Require human editorial approval before queuing</span>
                </label>
              </div>

              <div className="pt-3 border-t border-slate-800 flex justify-end gap-3">
                <button
                  type="button"
                  onClick={() => setShowCreateModal(false)}
                  className="px-4 py-2 rounded-xl bg-slate-900 border border-slate-800 text-slate-300"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={createSaving}
                  className="px-5 py-2 rounded-xl bg-gradient-to-r from-brand-600 to-accent-purple text-white font-semibold disabled:opacity-50"
                >
                  {createSaving ? "Creating..." : "Create Recurring Workflow"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Execution History Modal */}
      {historyAutomation && (
        <div className="fixed inset-0 bg-black/70 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="bg-[#0d1322] border border-slate-800 rounded-3xl p-6 max-w-2xl w-full max-h-[85vh] overflow-y-auto space-y-5 animate-in fade-in zoom-in-95">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <div>
                <h3 className="text-base font-bold text-white">Execution History</h3>
                <p className="text-xs text-slate-400">{historyAutomation.name}</p>
              </div>
              <button
                onClick={() => setHistoryAutomation(null)}
                className="text-slate-400 hover:text-white p-1 rounded-lg"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {loadingHistory && (
              <div className="py-12 text-center">
                <Loader2 className="w-6 h-6 animate-spin text-brand-400 mx-auto" />
                <span className="text-xs text-slate-400 mt-2 block">Loading run history...</span>
              </div>
            )}

            {!loadingHistory && executions.length === 0 && (
              <div className="py-12 text-center text-xs text-slate-400">
                No executions recorded yet. Click &quot;Run Now&quot; to trigger a run.
              </div>
            )}

            {!loadingHistory && executions.length > 0 && (
              <div className="space-y-3">
                {executions.map((exec) => (
                  <div
                    key={exec.id}
                    className="p-4 rounded-2xl bg-slate-900 border border-slate-800 space-y-2 text-xs"
                  >
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase ${
                            exec.status === "success"
                              ? "bg-emerald-500/10 text-emerald-400 border border-emerald-500/20"
                              : "bg-rose-500/10 text-rose-400 border border-rose-500/20"
                          }`}
                        >
                          {exec.status}
                        </span>
                        <span className="text-slate-400 capitalize">
                          Type: {exec.execution_type}
                        </span>
                      </div>
                      <span className="text-slate-500 text-[11px]">
                        {new Date(exec.started_at).toLocaleString()}
                      </span>
                    </div>

                    <div className="text-slate-300 text-[11px]">
                      Items Generated: <span className="font-bold text-white">{exec.items_generated}</span>
                    </div>

                    {exec.logs && exec.logs.length > 0 && (
                      <div className="p-2.5 rounded-xl bg-black/50 border border-slate-800/80 font-mono text-[11px] text-slate-400 space-y-1">
                        {exec.logs.map((log, idx) => (
                          <div key={idx}>&gt; {log}</div>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

export default function AutomationsPage() {
  return (
    <Suspense
      fallback={
        <div className="flex-1 flex items-center justify-center min-h-screen">
          <Loader2 className="w-8 h-8 animate-spin text-brand-500" />
        </div>
      }
    >
      <AutomationsContent />
    </Suspense>
  );
}

