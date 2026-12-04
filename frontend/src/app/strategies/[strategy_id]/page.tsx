"use client";

import { useEffect, useState, useCallback } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  ArrowLeft,
  Calendar,
  CheckCircle2,
  AlertTriangle,
  Clock,
  Code2,
  Copy,
  Cpu,
  Download,
  ChevronDown,
  Layers,
  Sparkles,
  Target,
  FileCode,
  FileText,
  Loader2,
  RefreshCw,
  ExternalLink,
  ShieldCheck,
  XCircle,
  Zap,
} from "lucide-react";
import { Header } from "@/components/Header";
import { getBrandStrategy, downloadStrategyExport, buildAutomations, ApiError } from "@/lib/api";
import { BrandStrategyResponse } from "@/types";

export default function StrategyDetailPage() {
  const router = useRouter();
  const params = useParams();
  const strategyId = params?.strategy_id as string;

  const [strategy, setStrategy] = useState<BrandStrategyResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [is404, setIs404] = useState(false);
  const [copied, setCopied] = useState(false);
  const [exportingFormat, setExportingFormat] = useState<"json" | "markdown" | "pdf" | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);
  const [isExportOpen, setIsExportOpen] = useState(false);
  const [buildingAutomations, setBuildingAutomations] = useState(false);
  const [automationError, setAutomationError] = useState<string | null>(null);

  const handleBuildAutomations = async () => {
    if (!strategyId || buildingAutomations) return;
    setBuildingAutomations(true);
    setAutomationError(null);
    try {
      await buildAutomations(strategyId);
      router.push(`/automations?strategy_id=${strategyId}`);
    } catch (err: unknown) {
      const msg =
        err instanceof ApiError
          ? err.message
          : err instanceof Error
          ? err.message
          : "Failed to build automations for this strategy.";
      setAutomationError(msg);
      setBuildingAutomations(false);
    }
  };

  const handleExport = async (format: "json" | "markdown" | "pdf") => {
    if (!strategyId || exportingFormat) return;
    setExportingFormat(format);
    setExportError(null);
    setIsExportOpen(false);
    try {
      await downloadStrategyExport(strategyId, format);
    } catch (err: unknown) {
      const msg =
        err instanceof ApiError
          ? err.message
          : err instanceof Error
          ? err.message
          : `Failed to export strategy as ${format.toUpperCase()}.`;
      setExportError(msg);
    } finally {
      setExportingFormat(null);
    }
  };

  const fetchStrategy = useCallback(async () => {
    if (!strategyId) return;

    setLoading(true);
    setError(null);
    setIs404(false);

    try {
      const data = await getBrandStrategy(strategyId);
      setStrategy(data);
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.status === 404) {
          setIs404(true);
        }
        setError(err.message);
      } else if (err instanceof Error) {
        setError(err.message);
      } else {
        setError("An unexpected error occurred while loading the strategy.");
      }
    } finally {
      setLoading(false);
    }
  }, [strategyId]);

  useEffect(() => {
    fetchStrategy();
  }, [fetchStrategy]);

  const copyIdToClipboard = () => {
    if (strategyId) {
      navigator.clipboard.writeText(strategyId);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  const formatDate = (dateStr: string) => {
    try {
      const d = new Date(dateStr);
      return d.toLocaleDateString("en-US", {
        month: "short",
        day: "numeric",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        timeZoneName: "short",
      });
    } catch {
      return dateStr;
    }
  };

  return (
    <div className="flex-1 flex flex-col min-h-screen">
      <Header
        title={strategy?.original_brief.brand_name || "Strategy Deliverables"}
        subtitle="Autonomous multi-agent strategy report and executive critique"
      />

      <main className="p-4 sm:p-6 lg:p-8 max-w-5xl w-full mx-auto space-y-8">
        {/* Breadcrumb Navigation and Actions */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Link
            href="/strategies"
            className="inline-flex items-center gap-2 text-xs font-medium text-slate-400 hover:text-white transition-colors"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            Back to Strategy History
          </Link>

          {strategyId && !loading && !error && (
            <div className="flex flex-wrap items-center gap-2.5">
              <button
                onClick={copyIdToClipboard}
                className="inline-flex items-center gap-1.5 text-xs text-slate-400 hover:text-slate-200 bg-slate-900 px-3 py-1.5 rounded-xl border border-slate-800 transition-colors font-mono"
              >
                <Copy className="w-3 h-3" />
                {copied ? "Copied ID!" : `ID: ${strategyId.slice(0, 8)}...`}
              </button>

              {/* Build My Automations Button */}
              <button
                type="button"
                onClick={handleBuildAutomations}
                disabled={buildingAutomations}
                className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-xl bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-500 hover:to-teal-500 text-white text-xs font-semibold shadow-sm shadow-emerald-500/10 transition-all disabled:opacity-50"
              >
                {buildingAutomations ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    <span>Building Automations...</span>
                  </>
                ) : (
                  <>
                    <Zap className="w-3.5 h-3.5" />
                    <span>Build My Automations</span>
                  </>
                )}
              </button>

              {/* Export Dropdown */}
              <div className="relative">
                <button
                  type="button"
                  onClick={() => setIsExportOpen(!isExportOpen)}
                  disabled={Boolean(exportingFormat)}
                  className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-xl bg-gradient-to-r from-brand-600 to-accent-purple hover:from-brand-500 hover:to-accent-purple/90 text-white text-xs font-semibold shadow-sm transition-all disabled:opacity-50"
                >
                  {exportingFormat ? (
                    <>
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      <span>Exporting {exportingFormat.toUpperCase()}...</span>
                    </>
                  ) : (
                    <>
                      <Download className="w-3.5 h-3.5" />
                      <span>Export</span>
                      <ChevronDown className="w-3 h-3 opacity-80" />
                    </>
                  )}
                </button>

                {isExportOpen && (
                  <div className="absolute right-0 mt-2 w-56 rounded-2xl bg-[#0d1322] border border-slate-800 shadow-2xl p-1.5 z-40 space-y-1 animate-in fade-in zoom-in-95">
                    <button
                      type="button"
                      onClick={() => handleExport("pdf")}
                      className="w-full text-left px-3 py-2 rounded-xl text-xs text-slate-200 hover:text-white hover:bg-slate-800/80 flex items-center gap-2.5 transition-colors"
                    >
                      <FileText className="w-4 h-4 text-rose-400 shrink-0" />
                      <div>
                        <span className="font-medium block">Export as PDF</span>
                        <span className="text-[10px] text-slate-500">Styled document with page numbers</span>
                      </div>
                    </button>
                    <button
                      type="button"
                      onClick={() => handleExport("markdown")}
                      className="w-full text-left px-3 py-2 rounded-xl text-xs text-slate-200 hover:text-white hover:bg-slate-800/80 flex items-center gap-2.5 transition-colors"
                    >
                      <FileCode className="w-4 h-4 text-blue-400 shrink-0" />
                      <div>
                        <span className="font-medium block">Export as Markdown</span>
                        <span className="text-[10px] text-slate-500">GitHub Flavored Markdown</span>
                      </div>
                    </button>
                    <button
                      type="button"
                      onClick={() => handleExport("json")}
                      className="w-full text-left px-3 py-2 rounded-xl text-xs text-slate-200 hover:text-white hover:bg-slate-800/80 flex items-center gap-2.5 transition-colors"
                    >
                      <Code2 className="w-4 h-4 text-amber-400 shrink-0" />
                      <div>
                        <span className="font-medium block">Export as JSON</span>
                        <span className="text-[10px] text-slate-500">Raw structured data payload</span>
                      </div>
                    </button>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>

        {/* Export Error Alert */}
        {exportError && (
          <div className="p-3.5 rounded-2xl bg-red-950/40 border border-red-500/30 flex items-center justify-between text-xs text-red-300">
            <div className="flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-red-400 shrink-0" />
              <span>{exportError}</span>
            </div>
            <button
              onClick={() => setExportError(null)}
              className="text-red-400 hover:text-red-200 text-xs font-semibold"
            >
              Dismiss
            </button>
          </div>
        )}

        {/* Automation Error Alert */}
        {automationError && (
          <div className="p-3.5 rounded-2xl bg-red-950/40 border border-red-500/30 flex items-center justify-between text-xs text-red-300">
            <div className="flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-red-400 shrink-0" />
              <span>{automationError}</span>
            </div>
            <button
              onClick={() => setAutomationError(null)}
              className="text-red-400 hover:text-red-200 text-xs font-semibold"
            >
              Dismiss
            </button>
          </div>
        )}

        {/* Loading State */}
        {loading && (
          <div className="p-16 rounded-3xl bg-[#0d1322] border border-slate-800 text-center space-y-4">
            <div className="w-10 h-10 border-2 border-brand-500 border-t-transparent rounded-full animate-spin mx-auto" />
            <div className="space-y-1">
              <h3 className="text-sm font-semibold text-slate-200">
                Loading Brand Strategy Report...
              </h3>
              <p className="text-xs text-slate-400">
                Retrieving verified deliverables from the database.
              </p>
            </div>
          </div>
        )}

        {/* 404 Not Found State */}
        {!loading && is404 && (
          <div className="p-12 rounded-3xl bg-[#0d1322] border border-slate-800 text-center space-y-5">
            <div className="w-12 h-12 rounded-2xl bg-amber-500/10 border border-amber-500/20 flex items-center justify-center mx-auto text-amber-400">
              <AlertTriangle className="w-6 h-6" />
            </div>
            <div className="max-w-md mx-auto space-y-2">
              <h3 className="text-base font-semibold text-slate-100">
                Brand Strategy Not Found
              </h3>
              <p className="text-xs text-slate-400 leading-relaxed">
                No saved brand strategy was found matching the ID:
                <br />
                <code className="text-slate-300 font-mono text-[11px] bg-slate-900 px-2 py-0.5 rounded border border-slate-800 mt-1 inline-block">
                  {strategyId}
                </code>
              </p>
            </div>
            <div className="pt-2 flex items-center justify-center gap-3">
              <Link
                href="/strategies"
                className="px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs font-medium text-slate-200 transition-colors"
              >
                View Saved Strategies
              </Link>
              <Link
                href="/create"
                className="px-4 py-2 rounded-xl bg-brand-600 hover:bg-brand-500 text-xs font-semibold text-white transition-colors"
              >
                Create Strategy
              </Link>
            </div>
          </div>
        )}

        {/* Error State */}
        {!loading && !is404 && error && (
          <div className="p-10 rounded-3xl bg-red-950/20 border border-red-500/30 text-center space-y-4">
            <div className="w-12 h-12 rounded-2xl bg-red-500/10 border border-red-500/20 flex items-center justify-center mx-auto text-red-400">
              <XCircle className="w-6 h-6" />
            </div>
            <div className="max-w-md mx-auto space-y-1">
              <h3 className="text-base font-semibold text-red-200">
                Failed to Load Strategy
              </h3>
              <p className="text-xs text-red-300/80 leading-relaxed">
                {error}
              </p>
            </div>
            <button
              onClick={fetchStrategy}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-red-900/60 hover:bg-red-900 text-xs font-medium text-red-200 border border-red-700/50 transition-colors"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              Retry Request
            </button>
          </div>
        )}

        {/* Strategy Deliverables Content */}
        {!loading && strategy && (
          <div className="space-y-8">
            {/* Automation Conversion Callout Card */}
            <div className="p-6 rounded-3xl bg-gradient-to-r from-emerald-950/40 via-brand-950/40 to-purple-950/30 border border-emerald-500/30 flex flex-col md:flex-row items-start md:items-center justify-between gap-5">
              <div className="space-y-1.5">
                <div className="inline-flex items-center gap-2 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-500/10 text-emerald-300 border border-emerald-500/20">
                  <Zap className="w-3.5 h-3.5 text-emerald-400" />
                  <span>Automation Suite Workflows</span>
                </div>
                <h3 className="text-base font-bold text-white tracking-tight">
                  Convert this strategy into 6 live automated workflows
                </h3>
                <p className="text-xs text-slate-300 max-w-xl leading-relaxed">
                  Turn this strategic blueprint into autonomous LinkedIn articles, Instagram carousels, Facebook community updates, daily drafting queues, and editorial reviews.
                </p>
              </div>
              <button
                type="button"
                onClick={handleBuildAutomations}
                disabled={buildingAutomations}
                className="inline-flex items-center gap-2 px-5 py-3 rounded-2xl bg-gradient-to-r from-emerald-600 via-teal-600 to-emerald-500 hover:from-emerald-500 hover:to-teal-400 text-white text-xs font-bold shadow-lg shadow-emerald-500/20 transition-all shrink-0 disabled:opacity-50"
              >
                {buildingAutomations ? (
                  <>
                    <Loader2 className="w-4 h-4 animate-spin" />
                    <span>Deploying Automations...</span>
                  </>
                ) : (
                  <>
                    <Zap className="w-4 h-4" />
                    <span>Build My Automations</span>
                  </>
                )}
              </button>
            </div>

            {/* Header / Summary Banner */}
            <div className="p-8 rounded-3xl bg-[#0d1322] border border-slate-800 space-y-6">
              <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-brand-500/10 text-brand-300 border border-brand-500/20">
                      {strategy.original_brief.industry}
                    </span>
                    <span className="px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-slate-800 text-slate-300 border border-slate-700/50">
                      {strategy.original_brief.geographic_market}
                    </span>
                    <span className="text-[11px] text-slate-500 flex items-center gap-1 ml-1">
                      <Clock className="w-3 h-3" />
                      {formatDate(strategy.created_at)}
                    </span>
                  </div>
                  <h1 className="text-2xl font-bold text-white tracking-tight">
                    {strategy.original_brief.brand_name}
                  </h1>
                  <p className="text-xs text-slate-300 max-w-2xl leading-relaxed">
                    {strategy.original_brief.product_or_service}
                  </p>
                </div>

                {/* Critic Badge */}
                {strategy.quality_review && (
                  <div className="p-4 rounded-2xl bg-slate-900/90 border border-slate-800 flex items-center gap-4 shrink-0">
                    <div>
                      <span className="text-[10px] uppercase font-bold tracking-wider text-slate-400 block">
                        Critic Score
                      </span>
                      <div className="text-xl font-bold text-white flex items-baseline gap-1 mt-0.5">
                        {strategy.quality_review.overall_score.toFixed(1)}
                        <span className="text-xs text-slate-500 font-normal">/ 10</span>
                      </div>
                    </div>
                    <div className="h-8 w-px bg-slate-800" />
                    <div>
                      {strategy.quality_review.approved ? (
                        <div className="flex items-center gap-1.5 text-xs font-semibold text-emerald-400 bg-emerald-500/10 px-2.5 py-1 rounded-full border border-emerald-500/20">
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          Approved
                        </div>
                      ) : (
                        <div className="flex items-center gap-1.5 text-xs font-semibold text-amber-400 bg-amber-500/10 px-2.5 py-1 rounded-full border border-amber-500/20">
                          <AlertTriangle className="w-3.5 h-3.5" />
                          Revisions Recommended
                        </div>
                      )}
                    </div>
                  </div>
                )}
              </div>

              {/* Original Brief Details */}
              <div className="pt-6 border-t border-slate-800/80 grid grid-cols-1 md:grid-cols-3 gap-6">
                <div>
                  <h4 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    Target Audience
                  </h4>
                  <p className="text-xs text-slate-300 mt-1 leading-relaxed">
                    {strategy.original_brief.target_audience}
                  </p>
                </div>
                <div>
                  <h4 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    Business Goals
                  </h4>
                  <ul className="text-xs text-slate-300 mt-1 space-y-1 list-disc list-inside">
                    {strategy.original_brief.business_goals.map((g, idx) => (
                      <li key={idx}>{g}</li>
                    ))}
                  </ul>
                </div>
                <div>
                  <h4 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    Competitors
                  </h4>
                  <p className="text-xs text-slate-300 mt-1 leading-relaxed">
                    {strategy.original_brief.competitors &&
                    strategy.original_brief.competitors.length > 0
                      ? strategy.original_brief.competitors.join(", ")
                      : "None specified"}
                  </p>
                </div>
              </div>
            </div>

            {/* 1. Market Research Section */}
            {strategy.market_research && (
              <section className="p-8 rounded-3xl bg-[#0d1322] border border-slate-800 space-y-6">
                <div className="flex items-center gap-3 border-b border-slate-800 pb-4">
                  <div className="w-8 h-8 rounded-xl bg-blue-500/10 border border-blue-500/20 flex items-center justify-center text-blue-400">
                    <Target className="w-4 h-4" />
                  </div>
                  <div>
                    <h3 className="text-base font-semibold text-slate-100">
                      1. Market Research & Intelligence
                    </h3>
                    <p className="text-xs text-slate-400">
                      Market dynamics, audience insights, opportunities, and competitive challenges
                    </p>
                  </div>
                </div>

                <div className="space-y-4">
                  <div>
                    <h4 className="text-xs font-semibold text-slate-300 uppercase tracking-wider">
                      Market Overview
                    </h4>
                    <p className="text-xs text-slate-300/90 mt-1 leading-relaxed bg-slate-900/60 p-4 rounded-xl border border-slate-800">
                      {strategy.market_research.market_overview}
                    </p>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2">
                      <h4 className="text-xs font-semibold text-emerald-400 uppercase tracking-wider">
                        Market Opportunities
                      </h4>
                      <ul className="text-xs text-slate-300 space-y-1.5 list-disc list-inside">
                        {strategy.market_research.market_opportunities.map((item, idx) => (
                          <li key={idx} className="leading-relaxed">{item}</li>
                        ))}
                      </ul>
                    </div>

                    <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2">
                      <h4 className="text-xs font-semibold text-amber-400 uppercase tracking-wider">
                        Market Challenges & Headwinds
                      </h4>
                      <ul className="text-xs text-slate-300 space-y-1.5 list-disc list-inside">
                        {strategy.market_research.market_challenges.map((item, idx) => (
                          <li key={idx} className="leading-relaxed">{item}</li>
                        ))}
                      </ul>
                    </div>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2">
                      <h4 className="text-xs font-semibold text-slate-300 uppercase tracking-wider">
                        Target Audience Insights
                      </h4>
                      <ul className="text-xs text-slate-300 space-y-1.5 list-disc list-inside">
                        {strategy.market_research.target_audience_insights.map((item, idx) => (
                          <li key={idx} className="leading-relaxed">{item}</li>
                        ))}
                      </ul>
                    </div>

                    <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2">
                      <h4 className="text-xs font-semibold text-slate-300 uppercase tracking-wider">
                        Competitor Analysis
                      </h4>
                      <ul className="text-xs text-slate-300 space-y-1.5 list-disc list-inside">
                        {strategy.market_research.competitor_analysis.map((item, idx) => (
                          <li key={idx} className="leading-relaxed">{item}</li>
                        ))}
                      </ul>
                    </div>
                  </div>
                </div>
              </section>
            )}

            {/* 2. Brand Persona & Voice Section */}
            {strategy.brand_persona && (
              <section className="p-8 rounded-3xl bg-[#0d1322] border border-slate-800 space-y-6">
                <div className="flex items-center gap-3 border-b border-slate-800 pb-4">
                  <div className="w-8 h-8 rounded-xl bg-purple-500/10 border border-purple-500/20 flex items-center justify-center text-purple-400">
                    <Sparkles className="w-4 h-4" />
                  </div>
                  <div>
                    <h3 className="text-base font-semibold text-slate-100">
                      2. Brand Persona & Voice Architecture
                    </h3>
                    <p className="text-xs text-slate-400">
                      Mission, vision, core archetype, and actionable tone guidelines
                    </p>
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="p-5 rounded-2xl bg-slate-900/60 border border-slate-800 space-y-2">
                    <span className="text-[10px] font-bold uppercase tracking-wider text-brand-400">
                      Brand Mission
                    </span>
                    <p className="text-xs text-slate-200 leading-relaxed font-medium">
                      &ldquo;{strategy.brand_persona.mission}&rdquo;
                    </p>
                  </div>

                  <div className="p-5 rounded-2xl bg-slate-900/60 border border-slate-800 space-y-2">
                    <span className="text-[10px] font-bold uppercase tracking-wider text-accent-purple">
                      Brand Vision
                    </span>
                    <p className="text-xs text-slate-200 leading-relaxed font-medium">
                      &ldquo;{strategy.brand_persona.vision}&rdquo;
                    </p>
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                  <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2">
                    <h4 className="text-xs font-semibold text-slate-300">Brand Archetype</h4>
                    <span className="inline-block px-3 py-1 rounded-lg bg-brand-500/20 text-brand-300 text-xs font-semibold border border-brand-500/30">
                      {strategy.brand_persona.brand_archetype}
                    </span>
                  </div>

                  <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2">
                    <h4 className="text-xs font-semibold text-slate-300">Tone of Voice</h4>
                    <p className="text-xs text-slate-300 leading-relaxed">
                      {strategy.brand_persona.tone_of_voice}
                    </p>
                  </div>

                  <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2">
                    <h4 className="text-xs font-semibold text-slate-300">Personality Traits</h4>
                    <div className="flex flex-wrap gap-1.5">
                      {strategy.brand_persona.brand_personality.map((trait, idx) => (
                        <span key={idx} className="px-2 py-0.5 rounded-md bg-slate-800 text-[11px] text-slate-300">
                          {trait}
                        </span>
                      ))}
                    </div>
                  </div>
                </div>

                {/* Core Values & Voice Guidelines */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2">
                    <h4 className="text-xs font-semibold text-slate-300 uppercase tracking-wider">
                      Core Values
                    </h4>
                    <ul className="text-xs text-slate-300 space-y-1.5 list-disc list-inside">
                      {strategy.brand_persona.core_values.map((v, idx) => (
                        <li key={idx} className="leading-relaxed">{v}</li>
                      ))}
                    </ul>
                  </div>

                  <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2">
                    <h4 className="text-xs font-semibold text-slate-300 uppercase tracking-wider">
                      Voice Guidelines
                    </h4>
                    <ul className="text-xs text-slate-300 space-y-1.5 list-disc list-inside">
                      {strategy.brand_persona.voice_guidelines.map((g, idx) => (
                        <li key={idx} className="leading-relaxed">{g}</li>
                      ))}
                    </ul>
                  </div>
                </div>
              </section>
            )}

            {/* 3. Positioning & Messaging Section */}
            {strategy.positioning && (
              <section className="p-8 rounded-3xl bg-[#0d1322] border border-slate-800 space-y-6">
                <div className="flex items-center gap-3 border-b border-slate-800 pb-4">
                  <div className="w-8 h-8 rounded-xl bg-indigo-500/10 border border-indigo-500/20 flex items-center justify-center text-indigo-400">
                    <Layers className="w-4 h-4" />
                  </div>
                  <div>
                    <h3 className="text-base font-semibold text-slate-100">
                      3. Strategic Positioning & Messaging
                    </h3>
                    <p className="text-xs text-slate-400">
                      Value proposition, positioning statement, differentiators, and taglines
                    </p>
                  </div>
                </div>

                <div className="p-5 rounded-2xl bg-gradient-to-r from-brand-950/40 to-slate-900/80 border border-brand-500/20 space-y-2">
                  <span className="text-[10px] font-bold uppercase tracking-wider text-brand-400">
                    Unique Value Proposition (UVP)
                  </span>
                  <p className="text-sm font-semibold text-white leading-relaxed">
                    {strategy.positioning.unique_value_proposition}
                  </p>
                </div>

                <div className="p-5 rounded-2xl bg-slate-900/60 border border-slate-800 space-y-2">
                  <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                    Positioning Statement
                  </span>
                  <p className="text-xs text-slate-300 leading-relaxed font-mono">
                    {strategy.positioning.positioning_statement}
                  </p>
                </div>

                <div className="p-5 rounded-2xl bg-slate-900/60 border border-slate-800 space-y-2">
                  <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                    Elevator Pitch
                  </span>
                  <p className="text-xs text-slate-300 leading-relaxed">
                    {strategy.positioning.elevator_pitch}
                  </p>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2">
                    <h4 className="text-xs font-semibold text-slate-300 uppercase tracking-wider">
                      Key Differentiators
                    </h4>
                    <ul className="text-xs text-slate-300 space-y-1.5 list-disc list-inside">
                      {strategy.positioning.key_differentiators.map((diff, idx) => (
                        <li key={idx} className="leading-relaxed">{diff}</li>
                      ))}
                    </ul>
                  </div>

                  <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2">
                    <h4 className="text-xs font-semibold text-slate-300 uppercase tracking-wider">
                      Proposed Taglines
                    </h4>
                    <div className="space-y-2">
                      {strategy.positioning.taglines.map((tagline, idx) => (
                        <div
                          key={idx}
                          className="px-3 py-2 rounded-lg bg-slate-950/80 border border-slate-800 text-xs font-medium text-slate-200"
                        >
                          &ldquo;{tagline}&rdquo;
                        </div>
                      ))}
                    </div>
                  </div>
                </div>

                {/* Messaging Pillars */}
                <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2">
                  <h4 className="text-xs font-semibold text-slate-300 uppercase tracking-wider">
                    Core Messaging Pillars
                  </h4>
                  <ul className="text-xs text-slate-300 space-y-1.5 list-disc list-inside">
                    {strategy.positioning.messaging_pillars.map((pillar, idx) => (
                      <li key={idx} className="leading-relaxed">{pillar}</li>
                    ))}
                  </ul>
                </div>
              </section>
            )}

            {/* 4. Quality Review / Critic Audit Section */}
            {strategy.quality_review && (
              <section className="p-8 rounded-3xl bg-[#0d1322] border border-slate-800 space-y-6">
                <div className="flex items-center gap-3 border-b border-slate-800 pb-4">
                  <div className="w-8 h-8 rounded-xl bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center text-emerald-400">
                    <ShieldCheck className="w-4 h-4" />
                  </div>
                  <div>
                    <h3 className="text-base font-semibold text-slate-100">
                      4. Executive Quality Review & Alignment Audit
                    </h3>
                    <p className="text-xs text-slate-400">
                      Independent critique of coherence, completeness, and strategic feasibility
                    </p>
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2">
                    <h4 className="text-xs font-semibold text-emerald-400 uppercase tracking-wider">
                      Identified Strengths
                    </h4>
                    <ul className="text-xs text-slate-300 space-y-1.5 list-disc list-inside">
                      {strategy.quality_review.strengths.map((str, idx) => (
                        <li key={idx} className="leading-relaxed">{str}</li>
                      ))}
                    </ul>
                  </div>

                  <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2">
                    <h4 className="text-xs font-semibold text-amber-400 uppercase tracking-wider">
                      Weaknesses / Gaps
                    </h4>
                    <ul className="text-xs text-slate-300 space-y-1.5 list-disc list-inside">
                      {strategy.quality_review.weaknesses.length > 0 ? (
                        strategy.quality_review.weaknesses.map((w, idx) => (
                          <li key={idx} className="leading-relaxed">{w}</li>
                        ))
                      ) : (
                        <li className="text-slate-500 italic">None flagged</li>
                      )}
                    </ul>
                  </div>

                  <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2">
                    <h4 className="text-xs font-semibold text-brand-400 uppercase tracking-wider">
                      Actionable Recommendations
                    </h4>
                    <ul className="text-xs text-slate-300 space-y-1.5 list-disc list-inside">
                      {strategy.quality_review.recommendations.length > 0 ? (
                        strategy.quality_review.recommendations.map((rec, idx) => (
                          <li key={idx} className="leading-relaxed">{rec}</li>
                        ))
                      ) : (
                        <li className="text-slate-500 italic">No revisions necessary</li>
                      )}
                    </ul>
                  </div>
                </div>
              </section>
            )}
          </div>
        )}
      </main>
    </div>
  );
}

