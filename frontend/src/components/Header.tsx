"use client";

import Link from "next/link";
import { Menu, Plus, ShieldCheck } from "lucide-react";
import { useMobileNav } from "@/components/MobileNavContext";

interface HeaderProps {
  title?: string;
  subtitle?: string;
}

export function Header({
  title = "Overview",
  subtitle = "Autonomous multi-agent brand strategy dashboard",
}: HeaderProps) {
  const { open } = useMobileNav();

  return (
    <header className="min-h-[4rem] px-4 sm:px-6 lg:px-8 py-2 border-b border-slate-800/80 bg-[#080c14]/80 backdrop-blur-md sticky top-0 z-30 flex items-center justify-between gap-3">
      <div className="flex items-center gap-3 min-w-0 flex-1">
        <button
          type="button"
          onClick={open}
          className="lg:hidden p-2 rounded-lg bg-slate-900 border border-slate-800 text-slate-300 hover:text-white shrink-0"
          aria-label="Open navigation menu"
        >
          <Menu className="w-4 h-4" />
        </button>

        <div className="min-w-0">
          <h1 className="text-base sm:text-lg font-semibold text-slate-100 tracking-tight truncate">
            {title}
          </h1>
          <p className="hidden sm:block text-xs text-slate-400 truncate">{subtitle}</p>
        </div>
      </div>

      <div className="flex items-center gap-2 sm:gap-3 shrink-0">
        <div className="hidden md:flex items-center gap-2 px-3 py-1.5 rounded-full bg-slate-900 border border-slate-800 text-xs text-slate-400">
          <ShieldCheck className="w-3.5 h-3.5 text-accent-emerald" />
          <span>System Healthy</span>
        </div>

        <Link
          href="/create"
          className="inline-flex items-center gap-1.5 sm:gap-2 px-3 sm:px-3.5 py-1.5 rounded-lg bg-gradient-to-r from-brand-600 to-accent-purple text-white text-xs font-semibold shadow-md shadow-brand-500/20 hover:opacity-95 transition-opacity"
        >
          <Plus className="w-3.5 h-3.5" />
          <span className="hidden sm:inline">New Strategy</span>
          <span className="sm:hidden">Create</span>
        </Link>
      </div>
    </header>
  );
}

