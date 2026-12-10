import Link from "next/link";
import { Plus, Sparkles } from "lucide-react";

interface EmptyStateProps {
  title?: string;
  description?: string;
  actionText?: string;
  actionHref?: string;
}

export function EmptyState({
  title = "No Brand Strategies Yet",
  description = "Kickstart your first autonomous strategy session. The Market Research, Persona, Positioning, and Critic agents will synthesize a complete brand roadmap.",
  actionText = "Create First Strategy",
  actionHref = "/create",
}: EmptyStateProps = {}) {
  return (
    <div className="py-16 px-6 text-center rounded-2xl bg-white border border-dashed border-slate-300 dark:bg-[#0d1322]/50 dark:border-slate-800 flex flex-col items-center justify-center">
      <div className="w-14 h-14 rounded-2xl bg-brand-50 border border-brand-200 text-brand-600 dark:bg-brand-500/10 dark:border-brand-500/20 flex items-center justify-center dark:text-brand-400 mb-4 shadow-inner">
        <Sparkles className="w-7 h-7" />
      </div>
      <h3 className="text-base font-semibold text-slate-900 dark:text-slate-100 mb-1">{title}</h3>
      <p className="text-xs text-slate-600 dark:text-slate-400 max-w-sm mb-6 leading-relaxed">
        {description}
      </p>
      <Link
        href={actionHref}
        className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-gradient-to-r from-brand-600 to-accent-purple text-white text-xs font-semibold shadow-lg shadow-brand-500/25 hover:opacity-95 transition-opacity"
      >
        <Plus className="w-4 h-4" />
        {actionText}
      </Link>
    </div>
  );
}
