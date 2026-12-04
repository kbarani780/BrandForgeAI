"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Calendar,
  History,
  LayoutDashboard,
  PlusCircle,
  Radio,
  Settings,
  Sparkles,
  X,
  Zap,
} from "lucide-react";
import { useMobileNav } from "@/components/MobileNavContext";

const NAV_ITEMS = [
  { label: "Dashboard", href: "/dashboard", icon: LayoutDashboard },
  { label: "Create Strategy", href: "/create", icon: PlusCircle },
  { label: "Strategy History", href: "/strategies", icon: History },
  { label: "Automations", href: "/automations", icon: Zap },
  { label: "Content Calendar", href: "/calendar", icon: Calendar },
  { label: "Integrations", href: "/integrations", icon: Radio },
  { label: "Settings", href: "/settings", icon: Settings },
];

export function Sidebar() {
  const pathname = usePathname();
  const { isOpen, close } = useMobileNav();

  return (
    <>
      {isOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/70 backdrop-blur-sm lg:hidden"
          onClick={close}
          aria-hidden="true"
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-50 w-64 border-r border-slate-800/80 bg-[#0a0e17] flex flex-col justify-between shrink-0 min-h-screen transform transition-transform duration-200 ease-in-out lg:static lg:translate-x-0 ${
          isOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        {/* Brand Logo & Header */}
        <div>
          <div className="h-16 px-6 flex items-center justify-between border-b border-slate-800/60">
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-xl bg-gradient-to-tr from-brand-600 via-brand-500 to-accent-purple flex items-center justify-center shadow-lg shadow-brand-500/20">
                <Sparkles className="w-5 h-5 text-white" />
              </div>
              <div>
                <div className="flex items-center">
                  <span className="font-bold text-base tracking-tight bg-gradient-to-r from-white via-slate-200 to-slate-400 bg-clip-text text-transparent">
                    BrandForge
                  </span>
                  <span className="text-brand-400 text-xs font-semibold ml-1.5 px-1.5 py-0.5 rounded bg-brand-500/10 border border-brand-500/20">
                    AI
                  </span>
                </div>
                <div className="text-[10px] font-medium text-slate-400 tracking-wide uppercase">
                  Automation Suite
                </div>
              </div>
            </div>

            <button
              type="button"
              onClick={close}
              className="lg:hidden p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800/60"
              aria-label="Close navigation menu"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          {/* Navigation Links */}
          <nav className="p-4 space-y-1.5">
            <div className="text-[11px] font-medium tracking-wider text-slate-500 uppercase px-3 mb-2">
              Platform
            </div>
            {NAV_ITEMS.map((item) => {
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
                      ? "bg-brand-600/15 text-brand-300 border border-brand-500/30 shadow-sm shadow-brand-500/5"
                      : "text-slate-400 hover:text-slate-200 hover:bg-slate-800/40"
                  }`}
                >
                  <Icon
                    className={`w-4 h-4 transition-colors ${
                      isActive ? "text-brand-400" : "text-slate-500"
                    }`}
                  />
                  {item.label}
                </Link>
              );
            })}
          </nav>
        </div>

        {/* Footer Info Box */}
        <div className="p-4 border-t border-slate-800/60">
          <div className="p-3.5 rounded-xl bg-surface-100/60 border border-slate-800/80">
            <div className="flex items-center gap-2 mb-1.5">
              <div className="w-2 h-2 rounded-full bg-accent-emerald animate-pulse" />
              <span className="text-xs font-medium text-slate-300">NVIDIA Nemotron NIM</span>
            </div>
            <p className="text-[11px] text-slate-500 leading-relaxed">
              AI-Powered Automation Suite v0.1.0
            </p>
          </div>
        </div>
      </aside>
    </>
  );
}

