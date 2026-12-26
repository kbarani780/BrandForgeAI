"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  BarChart3,
  Calendar,
  FolderOpen,
  History,
  MessageSquareText,
  PlusCircle,
  Radio,
  Settings,
  Sparkles,
  Users,
  X,
  Zap,
} from "lucide-react";
import { useAuth } from "@/components/AuthContext";
import { useMobileNav } from "@/components/MobileNavContext";
import { ThemeToggleButton } from "@/components/ThemeContext";

const NAV_ITEMS = [
  { label: "AI Chat Workspace", href: "/chat", icon: MessageSquareText },
  { label: "Automations", href: "/automations", icon: Zap },
  { label: "Content Calendar", href: "/calendar", icon: Calendar },
  { label: "Content Library", href: "/library", icon: FolderOpen },
  { label: "Analytics", href: "/dashboard", icon: BarChart3 },
  { label: "Brand Strategies", href: "/strategies", icon: History },
  { label: "Create Strategy", href: "/create", icon: PlusCircle },
  { label: "Integrations", href: "/integrations", icon: Radio },
  { label: "Team & Roles", href: "/users", icon: Users },
  { label: "Settings", href: "/settings", icon: Settings },
];

export function Sidebar() {
  const pathname = usePathname();
  const { isOpen, close } = useMobileNav();
  const { isAnyBrandAdmin } = useAuth();
  const visibleNavItems = NAV_ITEMS.filter((item) => {
    if ((item.href === "/users" || item.href === "/create") && !isAnyBrandAdmin) {
      return false;
    }
    return true;
  });

  return (
    <>
      {isOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/60 backdrop-blur-sm lg:hidden"
          onClick={close}
          aria-hidden="true"
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-50 w-64 border-r border-slate-200 bg-white dark:border-slate-800/80 dark:bg-[#0a0e17] flex flex-col justify-between shrink-0 min-h-screen transform transition-transform duration-200 ease-in-out lg:static lg:translate-x-0 ${
          isOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        {/* Brand Logo & Header */}
        <div>
          <div className="h-16 px-5 flex items-center justify-between border-b border-slate-200 dark:border-slate-800/60">
            <Link href="/chat" onClick={close} className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-xl bg-gradient-to-tr from-brand-600 via-brand-500 to-accent-purple flex items-center justify-center shadow-lg shadow-brand-500/20">
                <Sparkles className="w-5 h-5 text-white" />
              </div>
              <div>
                <div className="flex items-center">
                  <span className="font-bold text-base tracking-tight text-slate-900 dark:text-white">
                    BrandForge
                  </span>
                  <span className="text-brand-600 dark:text-brand-400 text-xs font-semibold ml-1.5 px-1.5 py-0.5 rounded bg-brand-500/10 border border-brand-500/20">
                    AI
                  </span>
                </div>
                <div className="text-[10px] font-medium text-slate-500 dark:text-slate-400 tracking-wide uppercase">
                  Automation Suite
                </div>
              </div>
            </Link>

            <button
              type="button"
              onClick={close}
              className="lg:hidden p-1.5 rounded-lg text-slate-500 hover:text-slate-900 hover:bg-slate-100 dark:text-slate-400 dark:hover:text-white dark:hover:bg-slate-800/60"
              aria-label="Close navigation menu"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          {/* Navigation Links */}
          <nav className="p-4 space-y-1" aria-label="Main Navigation">
            <div className="text-[11px] font-medium tracking-wider text-slate-500 uppercase px-3 mb-2">
              Workspace
            </div>
            {visibleNavItems.map((item) => {
              const Icon = item.icon;
              const isActive =
                pathname === item.href ||
                (item.href === "/strategies" && pathname.startsWith("/strategies"));

              return (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={close}
                  className={`flex items-center gap-3 px-3.5 py-2.5 rounded-lg text-sm font-medium transition-all duration-150 ${
                    isActive
                      ? "bg-brand-50 text-brand-700 border border-brand-200 dark:bg-brand-600/15 dark:text-brand-300 dark:border-brand-500/30 shadow-sm"
                      : "text-slate-600 hover:text-slate-900 hover:bg-slate-100 dark:text-slate-400 dark:hover:text-slate-200 dark:hover:bg-slate-800/40"
                  }`}
                >
                  <Icon
                    className={`w-4 h-4 transition-colors ${
                      isActive ? "text-brand-600 dark:text-brand-400" : "text-slate-400 dark:text-slate-500"
                    }`}
                  />
                  <span>{item.label}</span>
                </Link>
              );
            })}
          </nav>
        </div>

        {/* Footer Info & Theme Switcher */}
        <div className="p-4 border-t border-slate-200 dark:border-slate-800/60 space-y-3">
          <div className="flex items-center justify-between px-1">
            <span className="text-xs font-medium text-slate-600 dark:text-slate-400">Appearance</span>
            <ThemeToggleButton />
          </div>
          <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200 dark:bg-surface-100/60 dark:border-slate-800/80">
            <div className="flex items-center gap-2 mb-1">
              <div className="w-2 h-2 rounded-full bg-accent-emerald animate-pulse" />
              <span className="text-xs font-medium text-slate-800 dark:text-slate-300">
                NVIDIA Nemotron NIM
              </span>
            </div>
            <p className="text-[11px] text-slate-500 leading-relaxed">
              Chat-First Automation Suite
            </p>
          </div>
        </div>
      </aside>
    </>
  );
}
