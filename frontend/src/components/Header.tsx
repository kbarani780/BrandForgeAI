"use client";

import Link from "next/link";
import { LogOut, Menu, MessageSquareText, Plus, ShieldCheck } from "lucide-react";
import { useAuth } from "@/components/AuthContext";
import { useMobileNav } from "@/components/MobileNavContext";
import { ThemeToggleButton } from "@/components/ThemeContext";

interface HeaderProps {
  title?: string;
  subtitle?: string;
}

export function Header({
  title = "Overview",
  subtitle = "Autonomous multi-agent brand strategy & chat workspace",
}: HeaderProps) {
  const { open } = useMobileNav();
  const { user, signOut } = useAuth();

  return (
    <header className="min-h-[4rem] px-4 sm:px-6 lg:px-8 py-2 border-b border-slate-200 bg-white/90 dark:border-slate-800/80 dark:bg-[#080c14]/80 backdrop-blur-md sticky top-0 z-30 flex items-center justify-between gap-3">
      <div className="flex items-center gap-3 min-w-0 flex-1">
        <button
          type="button"
          onClick={open}
          className="lg:hidden p-2 rounded-lg bg-slate-100 border border-slate-300 text-slate-700 hover:text-slate-900 dark:bg-slate-900 dark:border-slate-800 dark:text-slate-300 dark:hover:text-white shrink-0"
          aria-label="Open navigation menu"
        >
          <Menu className="w-4 h-4" />
        </button>

        <div className="min-w-0">
          <h1 className="text-base sm:text-lg font-semibold text-slate-900 dark:text-slate-100 tracking-tight truncate">
            {title}
          </h1>
          <p className="hidden sm:block text-xs text-slate-500 dark:text-slate-400 truncate">
            {subtitle}
          </p>
        </div>
      </div>

      <div className="flex items-center gap-2 sm:gap-3 shrink-0">
        <div className="hidden xl:flex items-center gap-2 px-3 py-1.5 rounded-full bg-slate-100 border border-slate-200 text-xs text-slate-600 dark:bg-slate-900 dark:border-slate-800 dark:text-slate-400">
          <ShieldCheck className="w-3.5 h-3.5 text-accent-emerald" />
          <span>System Healthy</span>
        </div>

        <ThemeToggleButton />

        <Link
          href="/chat"
          className="hidden sm:inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800 text-xs font-medium transition-colors"
        >
          <MessageSquareText className="w-3.5 h-3.5 text-brand-500 dark:text-brand-400" />
          <span>AI Chat</span>
        </Link>

        <Link
          href="/create"
          className="inline-flex items-center gap-1.5 sm:gap-2 px-3 sm:px-3.5 py-1.5 rounded-lg bg-gradient-to-r from-brand-600 to-accent-purple text-white text-xs font-semibold shadow-md shadow-brand-500/20 hover:opacity-95 transition-opacity"
        >
          <Plus className="w-3.5 h-3.5" />
          <span className="hidden sm:inline">New Strategy</span>
          <span className="sm:hidden">Create</span>
        </Link>

        {user && (
          <button
            type="button"
            onClick={() => void signOut()}
            title={`Signed in as ${user.email} (${user.global_role})`}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800 text-xs font-medium transition-colors"
          >
            <LogOut className="w-3.5 h-3.5" />
            <span className="hidden md:inline">Sign Out</span>
          </button>
        )}
      </div>
    </header>
  );
}
