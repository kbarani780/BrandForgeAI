import { useState } from "react";
import Link from "next/link";
import {
  CheckCircle2,
  ChevronRight,
  Globe,
  AlertTriangle,
  Download,
  Loader2,
  Trash2,
} from "lucide-react";
import { BrandStrategySummary } from "@/types";
import { downloadStrategyExport } from "@/lib/api";

interface StrategyCardProps {
  strategy: BrandStrategySummary;
  onDelete?: (strategyId: string, brandName: string) => void;
}

export function StrategyCard({ strategy, onDelete }: StrategyCardProps) {
  const [downloading, setDownloading] = useState(false);

  let formattedDate = strategy.created_at;
  try {
    formattedDate = new Date(strategy.created_at).toLocaleDateString("en-US", {
      month: "short",
      day: "numeric",
      year: "numeric",
    });
  } catch {
    // fallback to raw string
  }

  const handleQuickDownload = async (e: React.MouseEvent) => {
    e.preventDefault();
    e.stopPropagation();
    if (downloading) return;
    setDownloading(true);
    try {
      await downloadStrategyExport(strategy.strategy_id, "pdf");
    } catch {
      // non-blocking fallback
    } finally {
      setDownloading(false);
    }
  };

  return (
    <Link
      href={`/strategies/${strategy.strategy_id}`}
      className="block p-5 rounded-2xl bg-white border border-slate-200 hover:border-brand-300 hover:bg-slate-50/70 dark:bg-[#0d1322] dark:border-slate-800/80 dark:hover:border-brand-500/40 dark:hover:bg-[#11192e] transition-all group shadow-sm focus:outline-none focus:ring-1 focus:ring-brand-500"
    >
      <div className="flex items-start justify-between gap-4 mb-3">
        <div className="min-w-0 flex-1">
          <h4 className="text-base font-semibold text-slate-900 group-hover:text-brand-600 dark:text-slate-100 dark:group-hover:text-brand-300 transition-colors truncate">
            {strategy.brand_name}
          </h4>
          <p className="text-xs text-slate-600 dark:text-slate-400 mt-0.5 truncate">{strategy.industry}</p>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          {strategy.critic_score !== null && (
            <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-slate-100 border border-slate-200 dark:bg-slate-900 dark:border-slate-800 shrink-0">
              <span className="text-xs font-bold text-emerald-700 dark:text-emerald-400">
                {strategy.critic_score.toFixed(1)}
              </span>
              <span className="text-[10px] text-slate-500">/10</span>
            </div>
          )}

          <button
            type="button"
            title="Download PDF deliverable"
            disabled={downloading}
            onClick={handleQuickDownload}
            className="p-1.5 rounded-lg text-slate-500 hover:text-brand-400 hover:bg-brand-500/10 transition-colors disabled:opacity-50"
          >
            {downloading ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin text-brand-400" />
            ) : (
              <Download className="w-3.5 h-3.5" />
            )}
          </button>

          {onDelete && (
            <button
              type="button"
              aria-label={`Delete ${strategy.brand_name}`}
              title="Delete strategy"
              onClick={(e) => {
                e.preventDefault();
                e.stopPropagation();
                onDelete(strategy.strategy_id, strategy.brand_name);
              }}
              className="p-1.5 rounded-lg text-slate-500 hover:text-rose-400 hover:bg-rose-500/10 transition-colors"
            >
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2 mb-4 text-xs text-slate-400">
        <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-100 border border-slate-200 text-slate-700 dark:bg-slate-900/80 dark:border-slate-800 dark:text-slate-400">
          <Globe className="w-3 h-3 text-slate-500" />
          {strategy.geographic_market}
        </span>
        {strategy.critic_approved ? (
          <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
            <CheckCircle2 className="w-3 h-3" />
            Approved
          </span>
        ) : (
          <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-amber-500/10 text-amber-400 border border-amber-500/20">
            <AlertTriangle className="w-3 h-3" />
            Revisions
          </span>
        )}
      </div>

      <div className="flex items-center justify-between pt-3 border-t border-slate-800/60 text-xs">
        <span className="text-slate-500">{formattedDate}</span>
        <span className="inline-flex items-center gap-1 text-slate-400 group-hover:text-brand-400 font-medium transition-colors">
          View Deliverables
          <ChevronRight className="w-3.5 h-3.5 group-hover:translate-x-0.5 transition-transform" />
        </span>
      </div>
    </Link>
  );
}
