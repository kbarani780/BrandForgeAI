"use client";

import { useState } from "react";
import Link from "next/link";
import { ThemeToggleButton } from "@/components/ThemeContext";
import {
  ArrowRight,
  Bot,
  Briefcase,
  CalendarCheck2,
  CheckCircle2,
  Compass,
  FileDown,
  GraduationCap,
  Layers,
  Lock,
  Mail,
  Menu,
  MessageSquareText,
  Rocket,
  Send,
  Share2,
  ShieldCheck,
  Sparkles,
  UserCheck,
  Users,
  X,
  Zap,
} from "lucide-react";

const NAV_LINKS = [
  { label: "Features", href: "#features" },
  { label: "How It Works", href: "#how-it-works" },
  { label: "Who It's For", href: "#who-its-for" },
  { label: "Contact", href: "#contact" },
];

const CORE_FEATURES = [
  {
    title: "Four-Agent Brand Strategy Engine",
    description:
      "A sequential multi-agent pipeline transforms a short brief into market research hypotheses, brand persona and voice guidelines, strategic positioning, and an independent critic audit.",
    highlights: ["Structured 0–10 quality scoring", "PDF, Markdown & JSON report exports"],
    icon: Sparkles,
    accent: "text-brand-600 bg-brand-50 border-brand-200 dark:text-brand-400 dark:bg-brand-500/10 dark:border-brand-500/20",
  },
  {
    title: "Autonomous Content Workflows",
    description:
      "Turn approved positioning pillars into repeatable platform workflows for LinkedIn thought leadership, Instagram visual storytelling, Facebook community posts, and weekly planning.",
    highlights: ["6 configurable growth workflows", "Manual runs & recurring schedules"],
    icon: Zap,
    accent: "text-emerald-700 bg-emerald-50 border-emerald-200 dark:text-accent-emerald dark:bg-emerald-500/10 dark:border-emerald-500/20",
  },
  {
    title: "Editorial Approval Guardrails",
    description:
      "Keep human oversight in control with a strict lifecycle state machine. Every post moves transparently from draft and review to approved calendar scheduling with duplicate protection.",
    highlights: ["Required rejection feedback trail", "Timezone-aware content calendar"],
    icon: ShieldCheck,
    accent: "text-cyan-700 bg-cyan-50 border-cyan-200 dark:text-accent-cyan dark:bg-cyan-500/10 dark:border-cyan-500/20",
  },
  {
    title: "Flexible Social Integrations",
    description:
      "Connect eligible Instagram Professional accounts, Facebook Pages, or LinkedIn profiles for automated dispatch—or use 1-click Copy & Post with zero connected accounts.",
    highlights: ["Official platform publishing adapters", "1-click Copy & Post for personal profiles"],
    icon: Share2,
    accent: "text-purple-700 bg-purple-50 border-purple-200 dark:text-accent-purple dark:bg-purple-500/10 dark:border-purple-500/20",
  },
];

const WORKFLOW_STEPS = [
  {
    step: "01",
    title: "Define Your Brand Brief",
    description:
      "Share your offerings, target audience, geographic focus, and goals—or start faster with built-in presets for students, professionals, freelancers, and creators.",
    icon: Compass,
  },
  {
    step: "02",
    title: "Multi-Agent Strategy Synthesis",
    description:
      "Four specialist AI agents collaborate sequentially—Market Research, Brand Persona, Positioning, and Critic Review—to produce a cohesive, export-ready strategy.",
    icon: Bot,
  },
  {
    step: "03",
    title: "Generate, Review & Approve",
    description:
      "Build tailored content workflows from your strategy, inspect drafts in the editorial queue, approve top posts, or send drafts back with clear revision notes.",
    icon: CalendarCheck2,
  },
  {
    step: "04",
    title: "Schedule & Publish Safely",
    description:
      "Queue approved posts on the calendar for automated publishing on eligible Professional and Page accounts, or prepare formatted captions in one click for manual posting.",
    icon: Send,
  },
];

const AUDIENCE_SEGMENTS = [
  {
    title: "Students & Job Seekers",
    description:
      "Craft compelling career positioning, showcase technical or creative projects clearly, and maintain a consistent professional presence without paid tools.",
    badge: "Career Launch",
    icon: GraduationCap,
  },
  {
    title: "Working Professionals",
    description:
      "Transform domain expertise into clear thought-leadership pillars, structured articles, and steady industry visibility alongside a full-time schedule.",
    badge: "Executive Voice",
    icon: Briefcase,
  },
  {
    title: "Freelancers & Consultants",
    description:
      "Define sharp service differentiation, articulate your unique value proposition, and run repeatable client-attraction content calendars.",
    badge: "Client Growth",
    icon: UserCheck,
  },
  {
    title: "Creators, Startups & Businesses",
    description:
      "Unify brand voice, editorial sign-offs, multi-platform scheduling, and eligible Instagram, Facebook Page, and LinkedIn publishing in one suite.",
    badge: "Team & Brand Scale",
    icon: Rocket,
  },
];

const PLATFORM_CAPABILITIES = [
  {
    platform: "Instagram",
    autoMode: "Professional (Business / Creator) accounts",
    manualMode: "Personal accounts via 1-click Copy & Post",
    details:
      "Supports verified container creation, media status verification, and permalink tracking for eligible Professional accounts while keeping personal accounts productive manually.",
  },
  {
    platform: "LinkedIn",
    autoMode: "Member profiles & Organization Pages",
    manualMode: "Available anytime without connecting",
    details:
      "Generates executive frameworks and industry commentary tailored to individual professionals and company pages with explicit editorial sign-off.",
  },
  {
    platform: "Facebook",
    autoMode: "Eligible Facebook Pages",
    manualMode: "Personal profiles via 1-click Copy & Post",
    details:
      "Crafts community prompts and case-study updates aligned with platform policies—supporting Page automation and friction-free personal posting.",
  },
];

export default function LandingPage() {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  // Self-contained client-side inquiry state (no backend dependency)
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("Creator / Founder");
  const [message, setMessage] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [submitted, setSubmitted] = useState(false);

  const handleContactSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);

    if (!name.trim() || !email.trim() || !message.trim()) {
      setFormError("Please complete your name, email address, and message.");
      return;
    }

    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
      setFormError("Please enter a valid email address.");
      return;
    }

    setSubmitted(true);
  };

  const resetContactForm = () => {
    setName("");
    setEmail("");
    setRole("Creator / Founder");
    setMessage("");
    setFormError(null);
    setSubmitted(false);
  };

  return (
    <div className="min-h-screen bg-[#f8fafc] text-slate-900 dark:bg-[#080c14] dark:text-slate-100 flex flex-col">
      {/* Public Top Navigation */}
      <header className="sticky top-0 z-40 border-b border-slate-200 bg-white/95 dark:border-slate-800/80 dark:bg-[#080c14]/85 backdrop-blur-md">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4">
          <Link href="/" className="flex items-center gap-3 min-w-0">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-tr from-brand-600 via-brand-500 to-accent-purple flex items-center justify-center shadow-lg shadow-brand-500/20 shrink-0">
              <Sparkles className="w-5 h-5 text-white" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center">
                <span className="font-bold text-base tracking-tight text-slate-900 dark:bg-gradient-to-r dark:from-white dark:via-slate-200 dark:to-slate-400 dark:bg-clip-text dark:text-transparent">
                  BrandForge
                </span>
                <span className="text-brand-700 dark:text-brand-400 text-xs font-semibold ml-1.5 px-1.5 py-0.5 rounded bg-brand-50 border border-brand-200 dark:bg-brand-500/10 dark:border-brand-500/20">
                  AI
                </span>
              </div>
              <p className="text-[10px] font-medium text-slate-500 dark:text-slate-400 tracking-wide uppercase truncate">
                Automation Suite
              </p>
            </div>
          </Link>

          {/* Desktop Navigation */}
          <nav className="hidden md:flex items-center gap-7 text-xs font-medium text-slate-600 dark:text-slate-300">
            {NAV_LINKS.map((item) => (
              <a
                key={item.href}
                href={item.href}
                className="hover:text-slate-900 dark:hover:text-white transition-colors"
              >
                {item.label}
              </a>
            ))}
          </nav>

          {/* Desktop CTAs */}
          <div className="hidden md:flex items-center gap-3">
            <ThemeToggleButton />
            <a
              href="#contact"
              className="px-3.5 py-2 rounded-xl border border-slate-300 bg-white hover:bg-slate-50 text-xs font-medium text-slate-700 dark:border-slate-800 dark:bg-slate-900/70 dark:hover:bg-slate-800 dark:text-slate-200 transition-colors"
            >
              Request Demo
            </a>
            <Link
              href="/chat"
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-gradient-to-r from-brand-600 to-accent-purple hover:from-brand-500 hover:to-accent-purple/90 text-white text-xs font-semibold shadow-md shadow-brand-500/20 transition-all"
            >
              Open AI Workspace
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>

          {/* Mobile Controls */}
          <div className="md:hidden flex items-center gap-2">
            <ThemeToggleButton compact />
            <button
              type="button"
              onClick={() => setMobileMenuOpen((prev) => !prev)}
              className="p-2 rounded-lg bg-slate-100 border border-slate-300 text-slate-700 hover:text-slate-900 dark:bg-slate-900 dark:border-slate-800 dark:text-slate-300 dark:hover:text-white"
              aria-label={mobileMenuOpen ? "Close menu" : "Open menu"}
            >
              {mobileMenuOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
            </button>
          </div>
        </div>

        {/* Mobile Menu Dropdown */}
        {mobileMenuOpen && (
          <div className="md:hidden border-t border-slate-200 bg-white dark:border-slate-800/80 dark:bg-[#0a0e17] px-4 py-4 space-y-3">
            <div className="flex flex-col space-y-2">
              {NAV_LINKS.map((item) => (
                <a
                  key={item.href}
                  href={item.href}
                  onClick={() => setMobileMenuOpen(false)}
                  className="px-3 py-2 rounded-lg text-sm font-medium text-slate-700 hover:text-slate-900 hover:bg-slate-100 dark:text-slate-300 dark:hover:text-white dark:hover:bg-slate-800/50 transition-colors"
                >
                  {item.label}
                </a>
              ))}
            </div>
            <div className="pt-2 border-t border-slate-200 dark:border-slate-800 flex flex-col gap-2">
              <a
                href="#contact"
                onClick={() => setMobileMenuOpen(false)}
                className="w-full text-center px-4 py-2.5 rounded-xl border border-slate-300 bg-slate-50 text-xs font-medium text-slate-700 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-200"
              >
                Request Demo
              </a>
              <Link
                href="/chat"
                onClick={() => setMobileMenuOpen(false)}
                className="w-full inline-flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-xl bg-gradient-to-r from-brand-600 to-accent-purple text-white text-xs font-semibold"
              >
                Open AI Workspace
                <ArrowRight className="w-3.5 h-3.5" />
              </Link>
            </div>
          </div>
        )}
      </header>

      <main className="flex-1">
        {/* Hero Section */}
        <section className="relative overflow-hidden border-b border-slate-200 dark:border-slate-800/60 bg-white dark:bg-[#080c14]">
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top_right,rgba(99,102,241,0.10),transparent_55%),radial-gradient(ellipse_at_bottom_left,rgba(168,85,247,0.08),transparent_55%)] dark:bg-[radial-gradient(ellipse_at_top_right,rgba(99,102,241,0.18),transparent_50%),radial-gradient(ellipse_at_bottom_left,rgba(168,85,247,0.12),transparent_50%)]"
          />

          <div className="relative max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-16 sm:py-24">
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-12 items-center">
              <div className="lg:col-span-7 space-y-6">
                <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-brand-50 border border-brand-200 text-brand-700 dark:bg-brand-500/10 dark:border-brand-500/25 dark:text-brand-300 text-xs font-semibold">
                  <Sparkles className="w-3.5 h-3.5 text-brand-600 dark:text-brand-400" />
                  <span>BrandForge AI – Automation Suite</span>
                </div>

                <h1 className="text-3xl sm:text-5xl font-bold tracking-tight text-slate-900 dark:text-white leading-[1.12]">
                  Your Brand. Powered by AI. Automated for Growth.
                </h1>

                <p className="text-sm sm:text-base text-slate-600 dark:text-slate-300 leading-relaxed max-w-2xl">
                  An AI-Powered Automation Suite that transforms a simple brief into structured
                  brand strategy, multi-platform content workflows, human-reviewed approval
                  pipelines, and reliable publishing across Instagram, LinkedIn, and Facebook—built
                  to empower everyone, with or without connected social accounts.
                </p>

                <div className="flex flex-wrap items-center gap-3 pt-1">
                  <a
                    href="#features"
                    className="inline-flex items-center gap-2 px-5 py-3 rounded-xl bg-gradient-to-r from-brand-600 to-accent-purple hover:from-brand-500 hover:to-accent-purple/90 text-white text-xs sm:text-sm font-semibold shadow-lg shadow-brand-500/25 transition-all"
                  >
                    Explore Features
                    <ArrowRight className="w-4 h-4" />
                  </a>
                  <a
                    href="#how-it-works"
                    className="inline-flex items-center gap-2 px-5 py-3 rounded-xl bg-white hover:bg-slate-50 border border-slate-300 text-slate-800 shadow-sm dark:bg-slate-900 dark:hover:bg-slate-800 dark:border-slate-700/80 dark:text-slate-200 text-xs sm:text-sm font-medium transition-colors"
                  >
                    See How It Works
                  </a>
                  <Link
                    href="/chat"
                    className="inline-flex items-center gap-2 px-4 py-3 rounded-xl text-brand-600 hover:text-brand-700 dark:text-brand-300 dark:hover:text-white text-xs sm:text-sm font-semibold transition-colors"
                  >
                    Launch Suite →
                  </Link>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-3 gap-4 pt-4 border-t border-slate-200 dark:border-slate-800/80 max-w-xl">
                  <div>
                    <p className="text-lg font-bold text-slate-900 dark:text-white">4 Agents</p>
                    <p className="text-xs text-slate-600 dark:text-slate-400">Sequential strategy synthesis</p>
                  </div>
                  <div>
                    <p className="text-lg font-bold text-slate-900 dark:text-white">6 Workflows</p>
                    <p className="text-xs text-slate-600 dark:text-slate-400">Platform-ready automation</p>
                  </div>
                  <div className="col-span-2 sm:col-span-1">
                    <p className="text-lg font-bold text-emerald-700 dark:text-emerald-400">100% Optional</p>
                    <p className="text-xs text-slate-600 dark:text-slate-400">Works without linked accounts</p>
                  </div>
                </div>
              </div>

              {/* Illustrative Suite Showcase Card (Static, Zero Backend Dependency) */}
              <div className="lg:col-span-5">
                <div className="rounded-3xl bg-white border border-slate-200 shadow-xl shadow-slate-200/70 dark:bg-[#0d1322] dark:border-slate-800/90 p-6 dark:shadow-2xl dark:shadow-black/40 space-y-5">
                  <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 pb-4">
                    <div className="flex items-center gap-2.5">
                      <div className="w-8 h-8 rounded-xl bg-brand-50 border border-brand-200 text-brand-600 dark:bg-brand-500/15 dark:border-brand-500/30 flex items-center justify-center dark:text-brand-400">
                        <Layers className="w-4 h-4" />
                      </div>
                      <div>
                        <p className="text-xs font-semibold text-slate-900 dark:text-white">Automation Pipeline</p>
                        <p className="text-[11px] text-slate-500 dark:text-slate-400">Strategy to Approved Delivery</p>
                      </div>
                    </div>
                    <span className="px-2.5 py-1 rounded-full text-[10px] font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200 dark:bg-emerald-500/10 dark:text-emerald-400 dark:border-emerald-500/20">
                      Human-Gated
                    </span>
                  </div>

                  {/* Multi-Agent Preview */}
                  <div className="space-y-2.5">
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                      Specialist AI Orchestration
                    </p>
                    <div className="grid grid-cols-2 gap-2.5 text-xs">
                      {[
                        { label: "Market Research", status: "Insights & Gaps" },
                        { label: "Brand Persona", status: "Archetype & Voice" },
                        { label: "Positioning", status: "UVP & Pillars" },
                        { label: "Critic Review", status: "Quality Audit" },
                      ].map((agent) => (
                        <div
                          key={agent.label}
                          className="p-3 rounded-xl bg-slate-50 border border-slate-200 dark:bg-slate-900/80 dark:border-slate-800/80 space-y-1"
                        >
                          <div className="flex items-center gap-1.5 text-slate-900 dark:text-slate-200 font-semibold">
                            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400 shrink-0" />
                            <span className="truncate">{agent.label}</span>
                          </div>
                          <p className="text-[11px] text-slate-600 dark:text-slate-400 pl-5">{agent.status}</p>
                        </div>
                      ))}
                    </div>
                  </div>

                  {/* Content Lifecycle Preview */}
                  <div className="p-3.5 rounded-2xl bg-slate-50 border border-slate-200 dark:bg-slate-900/70 dark:border-slate-800/80 space-y-2.5">
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="font-semibold text-slate-800 dark:text-slate-300">Content Lifecycle State Machine</span>
                      <span className="text-brand-600 dark:text-brand-400 font-medium">Duplicate-Safe</span>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-semibold">
                      <span className="px-2 py-0.5 rounded-md bg-slate-200 text-slate-800 dark:bg-slate-800 dark:text-slate-300">Draft</span>
                      <span className="text-slate-400 dark:text-slate-600">→</span>
                      <span className="px-2 py-0.5 rounded-md bg-amber-50 text-amber-800 border border-amber-200 dark:bg-amber-500/10 dark:text-amber-300 dark:border-amber-500/20">
                        Pending Review
                      </span>
                      <span className="text-slate-400 dark:text-slate-600">→</span>
                      <span className="px-2 py-0.5 rounded-md bg-sky-50 text-sky-800 border border-sky-200 dark:bg-sky-500/10 dark:text-sky-300 dark:border-sky-500/20">
                        Scheduled
                      </span>
                      <span className="text-slate-400 dark:text-slate-600">→</span>
                      <span className="px-2 py-0.5 rounded-md bg-emerald-50 text-emerald-800 border border-emerald-200 dark:bg-emerald-500/10 dark:text-emerald-300 dark:border-emerald-500/20">
                        Published
                      </span>
                    </div>
                  </div>

                  {/* Exports & Safeguards */}
                  <div className="flex items-center justify-between gap-3 pt-1 text-[11px] text-slate-600 dark:text-slate-400">
                    <span className="inline-flex items-center gap-1.5">
                      <FileDown className="w-3.5 h-3.5 text-brand-600 dark:text-brand-400" />
                      PDF, Markdown & JSON Exports
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <Lock className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
                      Encrypted Tokens
                    </span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Features Section */}
        <section id="features" className="py-16 sm:py-24 border-b border-slate-200 dark:border-slate-800/60 bg-[#f8fafc] dark:bg-[#080c14]">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 space-y-12">
            <div className="max-w-2xl space-y-3">
              <span className="text-xs font-semibold uppercase tracking-wider text-brand-600 dark:text-brand-400">
                Core Capabilities
              </span>
              <h2 className="text-2xl sm:text-3xl font-bold text-slate-900 dark:text-white tracking-tight">
                Everything needed to move from brand idea to consistent execution
              </h2>
              <p className="text-sm text-slate-600 dark:text-slate-400 leading-relaxed">
                Designed to pair structured AI reasoning with deterministic editorial guardrails
                so strategy, content creation, and publishing stay cohesive.
              </p>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
              {CORE_FEATURES.map((feature) => {
                const Icon = feature.icon;
                return (
                  <div
                    key={feature.title}
                    className="p-6 sm:p-7 rounded-3xl bg-white border border-slate-200 shadow-sm hover:border-brand-300 dark:bg-[#0d1322] dark:border-slate-800/90 dark:hover:border-slate-700 transition-colors space-y-4"
                  >
                    <div
                      className={`w-11 h-11 rounded-2xl border flex items-center justify-center ${feature.accent}`}
                    >
                      <Icon className="w-5 h-5" />
                    </div>
                    <div className="space-y-2">
                      <h3 className="text-lg font-semibold text-slate-900 dark:text-white">{feature.title}</h3>
                      <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-400 leading-relaxed">
                        {feature.description}
                      </p>
                    </div>
                    <ul className="space-y-1.5 pt-2 border-t border-slate-100 dark:border-slate-800/70">
                      {feature.highlights.map((item) => (
                        <li
                          key={item}
                          className="flex items-center gap-2 text-xs text-slate-700 dark:text-slate-300"
                        >
                          <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400 shrink-0" />
                          <span>{item}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                );
              })}
            </div>
          </div>
        </section>

        {/* How It Works Section */}
        <section
          id="how-it-works"
          className="py-16 sm:py-24 bg-white dark:bg-[#0a0e17]/70 border-b border-slate-200 dark:border-slate-800/60"
        >
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 space-y-12">
            <div className="max-w-2xl space-y-3">
              <span className="text-xs font-semibold uppercase tracking-wider text-cyan-700 dark:text-accent-cyan">
                How It Works
              </span>
              <h2 className="text-2xl sm:text-3xl font-bold text-slate-900 dark:text-white tracking-tight">
                Four structured stages from brief to published post
              </h2>
              <p className="text-sm text-slate-600 dark:text-slate-400 leading-relaxed">
                Instead of unguided chat responses, BrandForge AI orchestrates specialized steps
                with clear quality checkpoints before any content reaches your audience.
              </p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
              {WORKFLOW_STEPS.map((item) => {
                const Icon = item.icon;
                return (
                  <div
                    key={item.step}
                    className="p-6 rounded-3xl bg-[#f8fafc] border border-slate-200 dark:bg-[#0d1322] dark:border-slate-800/90 flex flex-col justify-between space-y-5"
                  >
                    <div className="space-y-4">
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-mono font-bold px-2.5 py-1 rounded-lg bg-brand-50 text-brand-700 border border-brand-200 dark:bg-brand-500/10 dark:text-brand-400 dark:border-brand-500/20">
                          Step {item.step}
                        </span>
                        <Icon className="w-5 h-5 text-slate-500 dark:text-slate-400" />
                      </div>
                      <h3 className="text-base font-semibold text-slate-900 dark:text-white">{item.title}</h3>
                      <p className="text-xs text-slate-600 dark:text-slate-400 leading-relaxed">{item.description}</p>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </section>

        {/* Who It's For Section */}
        <section id="who-its-for" className="py-16 sm:py-24 border-b border-slate-200 dark:border-slate-800/60 bg-[#f8fafc] dark:bg-[#080c14]">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 space-y-12">
            <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
              <div className="max-w-2xl space-y-3">
                <span className="text-xs font-semibold uppercase tracking-wider text-purple-700 dark:text-accent-purple">
                  Who It&apos;s For
                </span>
                <h2 className="text-2xl sm:text-3xl font-bold text-slate-900 dark:text-white tracking-tight">
                  Built for individuals and organizations alike
                </h2>
                <p className="text-sm text-slate-600 dark:text-slate-400 leading-relaxed">
                  Strategy creation, content generation, calendar organization, and manual Copy &amp;
                  Post work for everyone—whether or not you have a corporate social page.
                </p>
              </div>
              <div className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl bg-white border border-slate-200 text-xs text-slate-700 shadow-sm dark:bg-slate-900 dark:border-slate-800 dark:text-slate-300 shrink-0">
                <Users className="w-4 h-4 text-brand-600 dark:text-brand-400" />
                <span>Zero Mandatory Social Connections</span>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
              {AUDIENCE_SEGMENTS.map((segment) => {
                const Icon = segment.icon;
                return (
                  <div
                    key={segment.title}
                    className="p-6 rounded-3xl bg-white border border-slate-200 shadow-sm hover:border-brand-300 dark:bg-[#0d1322] dark:border-slate-800/90 space-y-4 dark:hover:border-slate-700 transition-colors"
                  >
                    <div className="flex items-center justify-between">
                      <div className="w-10 h-10 rounded-2xl bg-brand-50 border border-brand-200 text-brand-600 dark:bg-brand-500/10 dark:border-brand-500/20 flex items-center justify-center dark:text-brand-400">
                        <Icon className="w-5 h-5" />
                      </div>
                      <span className="text-[10px] font-semibold px-2.5 py-0.5 rounded-full bg-slate-100 border border-slate-200 text-slate-700 dark:bg-slate-900 dark:border-slate-800 dark:text-slate-300">
                        {segment.badge}
                      </span>
                    </div>
                    <h3 className="text-base font-semibold text-slate-900 dark:text-white">{segment.title}</h3>
                    <p className="text-xs text-slate-600 dark:text-slate-400 leading-relaxed">{segment.description}</p>
                  </div>
                );
              })}
            </div>

            {/* Social Integrations Compatibility Summary */}
            <div className="p-6 sm:p-8 rounded-3xl bg-white border border-slate-200 shadow-sm dark:bg-[#0d1322] dark:border-slate-800 space-y-6">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-200 dark:border-slate-800 pb-4">
                <div>
                  <h3 className="text-lg font-semibold text-slate-900 dark:text-white">
                    Platform-Aware Social Integrations
                  </h3>
                  <p className="text-xs text-slate-600 dark:text-slate-400 mt-1">
                    Aligned with official platform policies for automated dispatch and safe manual publishing
                  </p>
                </div>
                <span className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-700 dark:text-emerald-400">
                  <ShieldCheck className="w-4 h-4" />
                  Encrypted Credentials &amp; Approval Gates
                </span>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
                {PLATFORM_CAPABILITIES.map((item) => (
                  <div
                    key={item.platform}
                    className="p-4 rounded-2xl bg-slate-50 border border-slate-200 dark:bg-slate-900/70 dark:border-slate-800/80 space-y-2.5"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-sm font-bold text-slate-900 dark:text-white">{item.platform}</span>
                      <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-brand-50 text-brand-700 border border-brand-200 dark:bg-brand-500/10 dark:text-brand-300 dark:border-brand-500/20">
                        Supported
                      </span>
                    </div>
                    <p className="text-xs text-slate-600 dark:text-slate-400 leading-relaxed">{item.details}</p>
                    <div className="pt-2 border-t border-slate-200 dark:border-slate-800/80 space-y-1 text-[11px]">
                      <p className="text-slate-700 dark:text-slate-300">
                        <span className="text-slate-500">Auto-Publish:</span> {item.autoMode}
                      </p>
                      <p className="text-slate-700 dark:text-slate-300">
                        <span className="text-slate-500">Manual Mode:</span> {item.manualMode}
                      </p>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </section>

        {/* Contact Section */}
        <section
          id="contact"
          className="py-16 sm:py-24 bg-white dark:bg-[#0a0e17]/70"
        >
          <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8">
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
              <div className="lg:col-span-5 space-y-4">
                <span className="text-xs font-semibold uppercase tracking-wider text-brand-600 dark:text-brand-400">
                  Contact
                </span>
                <h2 className="text-2xl sm:text-3xl font-bold text-slate-900 dark:text-white tracking-tight">
                  Get in touch with the BrandForge AI team
                </h2>
                <p className="text-sm text-slate-600 dark:text-slate-400 leading-relaxed">
                  Interested in a live walkthrough, academic review, or private deployment of{" "}
                  <strong className="text-slate-900 dark:text-slate-200">BrandForge AI – Automation Suite</strong>?
                  Send a note using the form.
                </p>

                <div className="p-4 rounded-2xl bg-[#f8fafc] border border-slate-200 dark:bg-[#0d1322] dark:border-slate-800 space-y-2.5 text-xs">
                  <div className="flex items-center gap-2.5 text-slate-900 dark:text-slate-200 font-medium">
                    <Mail className="w-4 h-4 text-brand-600 dark:text-brand-400 shrink-0" />
                    <span>Demo &amp; Technical Inquiries</span>
                  </div>
                  <p className="text-slate-600 dark:text-slate-400 leading-relaxed">
                    Private workspace deployment supports containerized PostgreSQL persistence,
                    encrypted OAuth storage, and configurable origin protection.
                  </p>
                </div>
              </div>

              <div className="lg:col-span-7">
                <div className="p-6 sm:p-8 rounded-3xl bg-[#f8fafc] border border-slate-200 shadow-lg shadow-slate-200/50 dark:bg-[#0d1322] dark:border-slate-800 dark:shadow-xl">
                  {submitted ? (
                    <div className="py-6 text-center space-y-4">
                      <div className="w-12 h-12 rounded-2xl bg-emerald-50 border border-emerald-200 dark:bg-emerald-500/10 dark:border-emerald-500/20 flex items-center justify-center mx-auto text-emerald-600 dark:text-emerald-400">
                        <CheckCircle2 className="w-6 h-6" />
                      </div>
                      <div className="space-y-1.5">
                        <h3 className="text-lg font-semibold text-slate-900 dark:text-white">
                          Inquiry Prepared Successfully
                        </h3>
                        <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-400 max-w-md mx-auto leading-relaxed">
                          Thank you, <span className="text-slate-900 dark:text-slate-200 font-medium">{name}</span>.
                          Your inquiry for <span className="text-slate-900 dark:text-slate-200 font-medium">{role}</span>{" "}
                          has been validated locally without transmitting private data to external
                          endpoints.
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={resetContactForm}
                        className="px-4 py-2 rounded-xl bg-white hover:bg-slate-100 border border-slate-300 text-xs font-medium text-slate-700 dark:bg-slate-900 dark:hover:bg-slate-800 dark:border-slate-700 dark:text-slate-200 transition-colors"
                      >
                        Send Another Message
                      </button>
                    </div>
                  ) : (
                    <form onSubmit={handleContactSubmit} className="space-y-4" noValidate>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                        <div>
                          <label
                            htmlFor="contact-name"
                            className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1.5"
                          >
                            Your Name
                          </label>
                          <input
                            id="contact-name"
                            type="text"
                            required
                            value={name}
                            onChange={(e) => setName(e.target.value)}
                            placeholder="Alex Rivera"
                            className="w-full px-3.5 py-2.5 rounded-xl bg-white border border-slate-300 text-xs text-slate-900 placeholder-slate-400 dark:bg-slate-900 dark:border-slate-800 dark:text-slate-100 dark:placeholder-slate-500 focus:outline-none focus:border-brand-500"
                          />
                        </div>

                        <div>
                          <label
                            htmlFor="contact-email"
                            className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1.5"
                          >
                            Email Address
                          </label>
                          <input
                            id="contact-email"
                            type="email"
                            required
                            value={email}
                            onChange={(e) => setEmail(e.target.value)}
                            placeholder="alex@example.com"
                            className="w-full px-3.5 py-2.5 rounded-xl bg-white border border-slate-300 text-xs text-slate-900 placeholder-slate-400 dark:bg-slate-900 dark:border-slate-800 dark:text-slate-100 dark:placeholder-slate-500 focus:outline-none focus:border-brand-500"
                          />
                        </div>
                      </div>

                      <div>
                        <label
                          htmlFor="contact-role"
                          className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1.5"
                        >
                          Primary Use Case
                        </label>
                        <select
                          id="contact-role"
                          value={role}
                          onChange={(e) => setRole(e.target.value)}
                          className="w-full px-3.5 py-2.5 rounded-xl bg-white border border-slate-300 text-xs text-slate-900 dark:bg-slate-900 dark:border-slate-800 dark:text-slate-100 focus:outline-none focus:border-brand-500"
                        >
                          <option value="Student / Job Seeker">Student / Job Seeker</option>
                          <option value="Working Professional">Working Professional</option>
                          <option value="Freelancer / Consultant">Freelancer / Consultant</option>
                          <option value="Creator / Founder">Creator / Founder</option>
                          <option value="Academic / Technical Reviewer">Academic / Technical Reviewer</option>
                        </select>
                      </div>

                      <div>
                        <label
                          htmlFor="contact-message"
                          className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1.5"
                        >
                          Message
                        </label>
                        <textarea
                          id="contact-message"
                          rows={4}
                          required
                          value={message}
                          onChange={(e) => setMessage(e.target.value)}
                          placeholder="Tell us about your brand goals or demonstration request..."
                          className="w-full px-3.5 py-2.5 rounded-xl bg-white border border-slate-300 text-xs text-slate-900 placeholder-slate-400 dark:bg-slate-900 dark:border-slate-800 dark:text-slate-100 dark:placeholder-slate-500 focus:outline-none focus:border-brand-500"
                        />
                      </div>

                      {formError && (
                        <p className="text-xs text-rose-600 dark:text-rose-400">{formError}</p>
                      )}

                      <button
                        type="submit"
                        className="w-full inline-flex items-center justify-center gap-2 px-5 py-2.5 rounded-xl bg-gradient-to-r from-brand-600 to-accent-purple hover:from-brand-500 hover:to-accent-purple/90 text-white text-xs font-semibold shadow-md shadow-brand-500/20 transition-all"
                      >
                        <MessageSquareText className="w-4 h-4" />
                        Send Inquiry
                      </button>
                    </form>
                  )}
                </div>
              </div>
            </div>
          </div>
        </section>
      </main>

      {/* Public Footer */}
      <footer className="border-t border-slate-200 bg-[#f8fafc] dark:border-slate-800/80 dark:bg-[#080c14] py-8">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-slate-600 dark:text-slate-400">
          <div className="flex items-center gap-2.5 text-center sm:text-left">
            <Sparkles className="w-4 h-4 text-brand-600 dark:text-brand-400 shrink-0" />
            <span>
              <strong className="text-slate-900 dark:text-slate-200">BrandForge AI – Automation Suite</strong> —
              &ldquo;Your Brand. Powered by AI. Automated for Growth.&rdquo;
            </span>
          </div>

          <div className="flex items-center gap-5">
            <a href="#features" className="hover:text-slate-900 dark:hover:text-slate-200 transition-colors">
              Features
            </a>
            <a href="#how-it-works" className="hover:text-slate-900 dark:hover:text-slate-200 transition-colors">
              How It Works
            </a>
            <a href="#who-its-for" className="hover:text-slate-900 dark:hover:text-slate-200 transition-colors">
              Who It&apos;s For
            </a>
            <a href="#contact" className="hover:text-slate-900 dark:hover:text-slate-200 transition-colors">
              Contact
            </a>
            <Link href="/privacy-policy" className="hover:text-slate-900 dark:hover:text-slate-200 transition-colors">
              Privacy Policy
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
