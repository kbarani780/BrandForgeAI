"use client";

import Link from "next/link";
import { ArrowLeft, CheckCircle2, Cpu, Database, Image as ImageIcon, Shield, Sparkles } from "lucide-react";
import { Header } from "@/components/Header";
import { ThemeToggleButton } from "@/components/ThemeContext";
import { UserProfileCard } from "@/components/UserProfileCard";
import { WhatsAppApprovalCenter } from "@/components/WhatsAppApprovalCenter";

export default function SettingsPage() {
  return (
    <div className="flex-1 flex flex-col min-h-screen">
      <Header
        title="Settings"
        subtitle="View engine status, model provider parameters, and persistence rules"
      />

      <main className="p-4 sm:p-6 lg:p-8 max-w-4xl w-full mx-auto space-y-6">
        <Link
          href="/dashboard"
          className="inline-flex items-center gap-2 text-xs font-medium text-slate-400 hover:text-white transition-colors"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          Back to Dashboard
        </Link>

        {/* Theme & Appearance Section */}
        <div className="p-6 rounded-3xl bg-[#0d1322] border border-slate-800/80 shadow-sm flex items-center justify-between gap-4">
          <div>
            <h3 className="text-base font-semibold text-slate-100">Theme & Appearance</h3>
            <p className="text-xs text-slate-400">
              Switch seamlessly between Light and Dark themes (persisted across sessions without page-load flash)
            </p>
          </div>
          <ThemeToggleButton />
        </div>

        {/* AI Provider Section */}
        <div className="p-6 rounded-3xl bg-[#0d1322] border border-slate-800/80 shadow-sm space-y-5">
          <div className="flex items-center gap-3 pb-4 border-b border-slate-800">
            <div className="w-9 h-9 rounded-xl bg-brand-500/10 border border-brand-500/20 flex items-center justify-center text-brand-400">
              <Cpu className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-base font-semibold text-slate-100">AI Provider & Inference</h3>
              <p className="text-xs text-slate-400">Backend NVIDIA NIM connection settings</p>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
            <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800/80">
              <span className="text-slate-500 font-medium">Active Provider</span>
              <p className="text-sm font-semibold text-slate-200 mt-1 flex items-center gap-2">
                <span className="w-2 h-2 rounded-full bg-emerald-400" />
                NVIDIA NIM (integrate.api.nvidia.com)
              </p>
            </div>

            <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800/80">
              <span className="text-slate-500 font-medium">Selected Model</span>
              <p className="text-sm font-semibold text-slate-200 mt-1">
                nvidia/nemotron-3.5-lightning-30b-a3b
              </p>
            </div>
          </div>
        </div>

        {/* Multi-Agent Swarm Section */}
        <div className="p-6 rounded-3xl bg-[#0d1322] border border-slate-800/80 shadow-sm space-y-5">
          <div className="flex items-center gap-3 pb-4 border-b border-slate-800">
            <div className="w-9 h-9 rounded-xl bg-purple-500/10 border border-purple-500/20 flex items-center justify-center text-purple-400">
              <Sparkles className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-base font-semibold text-slate-100">Specialist Agents (Phase 2)</h3>
              <p className="text-xs text-slate-400">Autonomous workflow orchestration pipeline</p>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
            <div className="p-3.5 rounded-xl bg-slate-900/60 border border-slate-800 flex items-center justify-between">
              <span className="text-slate-300 font-medium">Market Research Agent</span>
              <span className="text-[11px] font-semibold text-emerald-400 bg-emerald-500/10 px-2 py-0.5 rounded border border-emerald-500/20">Active</span>
            </div>
            <div className="p-3.5 rounded-xl bg-slate-900/60 border border-slate-800 flex items-center justify-between">
              <span className="text-slate-300 font-medium">Brand Persona Agent</span>
              <span className="text-[11px] font-semibold text-emerald-400 bg-emerald-500/10 px-2 py-0.5 rounded border border-emerald-500/20">Active</span>
            </div>
            <div className="p-3.5 rounded-xl bg-slate-900/60 border border-slate-800 flex items-center justify-between">
              <span className="text-slate-300 font-medium">Positioning & Messaging Agent</span>
              <span className="text-[11px] font-semibold text-emerald-400 bg-emerald-500/10 px-2 py-0.5 rounded border border-emerald-500/20">Active</span>
            </div>
            <div className="p-3.5 rounded-xl bg-slate-900/60 border border-slate-800 flex items-center justify-between">
              <span className="text-slate-300 font-medium">Critic & Quality Reviewer</span>
              <span className="text-[11px] font-semibold text-emerald-400 bg-emerald-500/10 px-2 py-0.5 rounded border border-emerald-500/20">Active</span>
            </div>
          </div>
        </div>

        {/* Database Foundation Section */}
        <div className="p-6 rounded-3xl bg-[#0d1322] border border-slate-800/80 shadow-sm space-y-5">
          <div className="flex items-center gap-3 pb-4 border-b border-slate-800">
            <div className="w-9 h-9 rounded-xl bg-cyan-500/10 border border-cyan-500/20 flex items-center justify-center text-cyan-400">
              <Database className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-base font-semibold text-slate-100">Database & Persistence (Phase 4)</h3>
              <p className="text-xs text-slate-400">Storage engine and schema migration configuration</p>
            </div>
          </div>

          <div className="space-y-3 text-xs">
            <div className="p-3.5 rounded-xl bg-slate-900/60 border border-slate-800 flex items-center justify-between">
              <div>
                <span className="text-slate-200 font-medium block">PostgreSQL / SQLite ORM</span>
                <span className="text-slate-500 text-[11px]">SQLAlchemy 2.x with Alembic migrations</span>
              </div>
              <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
            </div>
          </div>
        </div>

        {/* Account & Active Session (Phase 6E) */}
        <UserProfileCard />

        {/* Brand-Based WhatsApp Approval Center (Phase 5) */}
        <WhatsAppApprovalCenter />
      </main>
    </div>
  );
}

