import { LucideIcon } from "lucide-react";

interface StatCardProps {
  label?: string;
  title?: string;
  value: string | number;
  description?: string;
  change?: string;
  isPositive?: boolean;
  icon: LucideIcon;
  badge?: string;
}

export function StatCard({
  label,
  title,
  value,
  description,
  change,
  isPositive = true,
  icon: Icon,
  badge,
}: StatCardProps) {
  const displayLabel = label || title || "";

  return (
    <div className="p-5 rounded-2xl bg-white border border-slate-200 shadow-sm hover:border-slate-300 dark:bg-[#0d1322] dark:border-slate-800/80 relative overflow-hidden group dark:hover:border-slate-700/80 transition-colors">
      <div className="flex items-start justify-between">
        <div>
          <p className="text-xs font-medium text-slate-600 dark:text-slate-400 mb-1">{displayLabel}</p>
          <div className="flex items-baseline gap-2">
            <h3 className="text-2xl font-bold text-slate-900 dark:text-slate-100 tracking-tight">{value}</h3>
            {badge && (
              <span className="text-[11px] font-semibold text-brand-700 bg-brand-50 border-brand-200 dark:text-brand-400 dark:bg-brand-500/10 px-2 py-0.5 rounded-full border dark:border-brand-500/20">
                {badge}
              </span>
            )}
          </div>
          {description && (
            <p className="mt-1.5 text-xs text-slate-500">
              {description}
            </p>
          )}
          {change && (
            <p className="mt-2 text-xs text-slate-600 dark:text-slate-400 flex items-center gap-1">
              <span className={isPositive ? "text-emerald-700 dark:text-emerald-400 font-semibold" : "text-rose-700 dark:text-rose-400 font-semibold"}>
                {change}
              </span>
              <span>vs last month</span>
            </p>
          )}
        </div>

        <div className="w-10 h-10 rounded-xl bg-slate-100 border border-slate-200 text-slate-700 dark:bg-slate-800/60 dark:border-slate-700/50 flex items-center justify-center dark:text-slate-300 group-hover:text-brand-600 dark:group-hover:text-brand-400 transition-colors shrink-0">
          <Icon className="w-5 h-5" />
        </div>
      </div>
    </div>
  );
}
