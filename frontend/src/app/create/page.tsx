"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  AlertCircle,
  CheckCircle2,
  Cpu,
  Layers,
  Loader2,
  Sparkles,
  Target,
  Wand2,
} from "lucide-react";
import { Header } from "@/components/Header";
import { generateBrandStrategy, ApiError } from "@/lib/api";
import { BrandBrief } from "@/types";

interface FormErrors {
  brand_name?: string;
  industry?: string;
  product_or_service?: string;
  target_audience?: string;
  geographic_market?: string;
  business_goals?: string;
  general?: string;
}

const PIPELINE_AGENTS = [
  {
    step: 1,
    name: "Market Research Specialist",
    desc: "Analyzes industry landscape, target demographic insights, and competitor strengths.",
    icon: Target,
  },
  {
    step: 2,
    name: "Brand Persona & Voice",
    desc: "Architects core mission, archetype, humanized traits, and actionable voice guidelines.",
    icon: Sparkles,
  },
  {
    step: 3,
    name: "Positioning & Messaging",
    desc: "Engineers unique value proposition, elevator pitch, key differentiators, and taglines.",
    icon: Layers,
  },
  {
    step: 4,
    name: "Quality Review / Critic",
    desc: "Conducts independent quality audit, score assessment (0-10), and alignment checks.",
    icon: Cpu,
  },
];

const PERSONA_PRESETS = [
  {
    id: "student",
    label: "Student & Job Seeker",
    badge: "Career Launch",
    name: "Alex Chen (Aspiring Software Engineer)",
    industry: "Computer Science & AI",
    offering: "Recent CS graduate portfolio, open-source projects, and systems architecture builds",
    audience: "Tech recruiters, engineering managers, and startup founders",
    market: "Global / Remote & US Tech Hubs",
    goals: "Secure a Full-Time Software Engineer role at an innovative tech company\nEstablish a credible GitHub & LinkedIn presence with 1,000+ developer connections\nShowcase hands-on problem-solving through weekly technical build breakdowns",
    context: "Seeking early career opportunities; tone should be passionate, eager to learn, and technically articulate.",
  },
  {
    id: "professional",
    label: "Working Professional",
    badge: "Career Growth",
    name: "Maya Patel (Senior Product Manager)",
    industry: "Product Management & FinTech",
    offering: "Product strategy insights, user research frameworks, and scalable B2B fintech case studies",
    audience: "Product leaders, VP/C-suite executives, and fellow product managers",
    market: "North America & Global Tech",
    goals: "Position myself as a top 5% thought leader in product management\nGrow LinkedIn follower base to 10k engaged industry peers\nAttract advisory, speaking, or director-level leadership opportunities",
    context: "Professional, analytical, visionary, and actionable leadership perspective.",
  },
  {
    id: "freelancer",
    label: "Freelancer & Consultant",
    badge: "Client Acquisition",
    name: "Marcus Vance (Growth & SEO Consultant)",
    industry: "Digital Marketing & Growth Consulting",
    offering: "Data-driven SEO auditing, content strategy, and customer acquisition systems for B2B SaaS",
    audience: "SaaS founders, CMOs, and marketing directors looking for measurable organic growth",
    market: "Global Remote",
    goals: "Generate 5 inbound qualified client inquiries per month\nBuild case study trust through transparent revenue metrics and SEO wins\nEstablish high-ticket retainer positioning",
    context: "High focus on ROI, case studies, empirical data, and transparent methodology.",
  },
  {
    id: "creator",
    label: "Independent Creator",
    badge: "Audience & Monetization",
    name: "Elena Rostova (Tech & Design Creator)",
    industry: "Digital Design & AI Creative Tools",
    offering: "UI/UX tutorials, design system breakdowns, and creative AI workflow tips",
    audience: "Aspiring designers, indie hackers, and creative technologists",
    market: "Global Online Community",
    goals: "Grow cross-platform audience across LinkedIn, Instagram, and newsletter\nLaunch a curated design system template and digital workshop\nSecure brand sponsorships with leading creative software tools",
    context: "Aesthetic, encouraging, vibrant, and highly visual communication style.",
  },
  {
    id: "entrepreneur",
    label: "Founder & Entrepreneur",
    badge: "Venture & Traction",
    name: "David Kim (Founder, NovaCloud)",
    industry: "Cloud Infrastructure & Developer Tools",
    offering: "Serverless orchestration platform simplifying Kubernetes deployment for fast-moving startups",
    audience: "CTOs, DevOps engineers, tech leads, and venture capital investors",
    market: "Global B2B",
    goals: "Drive 500 early-access signups for our private beta\nAttract seed-stage investor interest and strategic enterprise pilot partners\nChampion the build-in-public journey of our engineering decisions",
    context: "Innovative, transparent build-in-public narrative, deeply technical yet business-conscious.",
  },
];

export default function CreateStrategyPage() {
  const router = useRouter();

  const [formData, setFormData] = useState({
    brand_name: "",
    industry: "",
    product_or_service: "",
    target_audience: "",
    geographic_market: "",
    business_goals_raw: "",
    competitors_raw: "",
    additional_context: "",
  });

  const [errors, setErrors] = useState<FormErrors>({});
  const [isSubmitting, setIsSubmitting] = useState(false);

  const validate = (): boolean => {
    const newErrors: FormErrors = {};

    if (!formData.brand_name.trim()) {
      newErrors.brand_name = "Brand name is required.";
    }
    if (!formData.industry.trim()) {
      newErrors.industry = "Industry / domain is required.";
    }
    if (!formData.product_or_service.trim()) {
      newErrors.product_or_service = "Product or service description is required.";
    }
    if (!formData.target_audience.trim()) {
      newErrors.target_audience = "Target audience description is required.";
    }
    if (!formData.geographic_market.trim()) {
      newErrors.geographic_market = "Geographic market is required.";
    }

    const goals = formData.business_goals_raw
      .split("\n")
      .map((g) => g.trim())
      .filter(Boolean);

    if (goals.length === 0) {
      newErrors.business_goals = "At least one business goal is required (one per line).";
    }

    setErrors(newErrors);
    return Object.keys(newErrors).length === 0;
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isSubmitting) return;

    if (!validate()) {
      return;
    }

    setIsSubmitting(true);
    setErrors({});

    try {
      const goals = formData.business_goals_raw
        .split("\n")
        .map((g) => g.trim())
        .filter(Boolean);

      const comps = formData.competitors_raw
        .split("\n")
        .flatMap((line) => line.split(","))
        .map((c) => c.trim())
        .filter(Boolean);

      const brief: BrandBrief = {
        brand_name: formData.brand_name.trim(),
        industry: formData.industry.trim(),
        product_or_service: formData.product_or_service.trim(),
        target_audience: formData.target_audience.trim(),
        geographic_market: formData.geographic_market.trim(),
        business_goals: goals,
        competitors: comps,
        additional_context: formData.additional_context.trim() || undefined,
      };

      const result = await generateBrandStrategy(brief);

      if (result && result.strategy_id) {
        router.push(`/strategies/${result.strategy_id}`);
      } else {
        throw new Error("Strategy generation completed but no ID was returned.");
      }
    } catch (err: unknown) {
      setIsSubmitting(false);
      let message = "An error occurred while generating the brand strategy.";
      if (err instanceof ApiError) {
        message = err.message;
      } else if (err instanceof Error) {
        message = err.message;
      }
      setErrors({ general: message });
    }
  };

  return (
    <div className="flex-1 flex flex-col min-h-screen">
      <Header
        title="Create New Strategy"
        subtitle="Configure your brand brief for the autonomous multi-agent AI swarm"
      />

      <main className="p-4 sm:p-6 lg:p-8 max-w-4xl w-full mx-auto space-y-6">
        <Link
          href="/dashboard"
          className="inline-flex items-center gap-2 text-xs font-medium text-slate-400 hover:text-white transition-colors"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          Back to Dashboard
        </Link>

        {/* Global Error Banner */}
        {errors.general && (
          <div className="p-4 rounded-2xl bg-red-950/40 border border-red-500/30 flex items-start gap-3">
            <AlertCircle className="w-5 h-5 text-red-400 shrink-0 mt-0.5" />
            <div className="space-y-1">
              <h4 className="text-xs font-semibold text-red-200">
                Strategy Generation Failed
              </h4>
              <p className="text-xs text-red-300/90 leading-relaxed">
                {errors.general}
              </p>
            </div>
          </div>
        )}

        {/* Execution In Progress Modal / Overlay */}
        {isSubmitting && (
          <div className="p-8 rounded-3xl bg-[#0d1322] border border-brand-500/30 shadow-2xl space-y-6">
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-xl bg-brand-500/10 border border-brand-500/20 flex items-center justify-center">
                <Loader2 className="w-5 h-5 text-brand-400 animate-spin" />
              </div>
              <div>
                <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                  Autonomous Multi-Agent Swarm In Progress
                </h3>
                <p className="text-xs text-slate-400 mt-0.5">
                  Orchestrating agents sequentially to analyze, build persona, position, and critique your brand.
                </p>
              </div>
            </div>

            {/* Pipeline Agents Display */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2">
              {PIPELINE_AGENTS.map((agent) => {
                const Icon = agent.icon;
                return (
                  <div
                    key={agent.step}
                    className="p-3.5 rounded-2xl bg-slate-900/80 border border-slate-800/80 flex items-start gap-3"
                  >
                    <div className="w-7 h-7 rounded-lg bg-slate-800 flex items-center justify-center shrink-0 mt-0.5">
                      <Icon className="w-4 h-4 text-brand-400" />
                    </div>
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-800 text-slate-300">
                          Stage {agent.step}
                        </span>
                        <h4 className="text-xs font-medium text-slate-200">
                          {agent.name}
                        </h4>
                      </div>
                      <p className="text-[11px] text-slate-400 mt-1 leading-relaxed">
                        {agent.desc}
                      </p>
                    </div>
                  </div>
                );
              })}
            </div>

            <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800 text-[11px] text-slate-400 text-center">
              Please wait while all four specialists complete and verify the deliverables. This typically takes 15–30 seconds.
            </div>
          </div>
        )}

        {/* Input Form */}
        <form
          onSubmit={handleSubmit}
          className={`p-8 rounded-3xl bg-[#0d1322] border border-slate-800/80 shadow-sm space-y-6 ${
            isSubmitting ? "opacity-40 pointer-events-none" : ""
          }`}
        >
          <div className="border-b border-slate-800 pb-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-lg font-semibold text-slate-100">
                  Brand & Persona Brief Setup
                </h2>
                <p className="text-xs text-slate-400 mt-1">
                  BrandForge AI is for everyone. Tailor your positioning for career acceleration, independent creation, consulting, or your venture.
                </p>
              </div>
              <span className="text-[11px] font-medium text-brand-400 bg-brand-500/10 px-2.5 py-1 rounded-full border border-brand-500/20">
                Automation Suite
              </span>
            </div>

            {/* Quick Persona Preset Selector */}
            <div className="mt-4 pt-4 border-t border-slate-800/60 space-y-2">
              <span className="text-[11px] font-semibold text-slate-400 block">
                Quick Start: Choose a profile preset to preview realistic examples
              </span>
              <div className="flex flex-wrap gap-2">
                {PERSONA_PRESETS.map((preset) => (
                  <button
                    key={preset.id}
                    type="button"
                    onClick={() => {
                      setFormData({
                        brand_name: preset.name,
                        industry: preset.industry,
                        product_or_service: preset.offering,
                        target_audience: preset.audience,
                        geographic_market: preset.market,
                        business_goals_raw: preset.goals,
                        competitors_raw: "",
                        additional_context: preset.context,
                      });
                      setErrors({});
                    }}
                    className="px-3 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 hover:border-brand-500/50 text-[11px] text-slate-300 hover:text-white transition-all flex items-center gap-1.5 shadow-sm"
                  >
                    <span className="font-medium">{preset.label}</span>
                    <span className="text-[9px] px-1.5 py-0.5 rounded bg-brand-950 text-brand-300 font-mono">
                      {preset.badge}
                    </span>
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Row 1: Name and Industry */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-300">
                Personal or Brand Name <span className="text-brand-400">*</span>
              </label>
              <input
                type="text"
                value={formData.brand_name}
                onChange={(e) =>
                  setFormData({ ...formData, brand_name: e.target.value })
                }
                placeholder="e.g. Maya Patel (Senior PM), Alex Chen, DevPortfolio, or NovaCloud AI"
                className={`w-full px-3.5 py-2.5 rounded-xl bg-slate-900 border text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:ring-1 focus:ring-brand-500 transition-colors ${
                  errors.brand_name ? "border-red-500/80" : "border-slate-800"
                }`}
              />
              {errors.brand_name && (
                <p className="text-[11px] text-red-400">{errors.brand_name}</p>
              )}
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-300">
                Industry, Field, or Domain <span className="text-brand-400">*</span>
              </label>
              <input
                type="text"
                value={formData.industry}
                onChange={(e) =>
                  setFormData({ ...formData, industry: e.target.value })
                }
                placeholder="e.g. Software Engineering & AI, Product Management, UI/UX Design, Growth Marketing"
                className={`w-full px-3.5 py-2.5 rounded-xl bg-slate-900 border text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:ring-1 focus:ring-brand-500 transition-colors ${
                  errors.industry ? "border-red-500/80" : "border-slate-800"
                }`}
              />
              {errors.industry && (
                <p className="text-[11px] text-red-400">{errors.industry}</p>
              )}
            </div>
          </div>

          {/* Row 2: Offering / Expertise / Focus */}
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-slate-300">
              Core Offering, Expertise, or Background <span className="text-brand-400">*</span>
            </label>
            <input
              type="text"
              value={formData.product_or_service}
              onChange={(e) =>
                setFormData({ ...formData, product_or_service: e.target.value })
              }
              placeholder="e.g. Full-stack cloud architecture builds, B2B SaaS growth frameworks, freelance copy strategy, or clinical AI diagnostic co-pilot"
              className={`w-full px-3.5 py-2.5 rounded-xl bg-slate-900 border text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:ring-1 focus:ring-brand-500 transition-colors ${
                errors.product_or_service
                  ? "border-red-500/80"
                  : "border-slate-800"
              }`}
            />
            {errors.product_or_service && (
              <p className="text-[11px] text-red-400">
                {errors.product_or_service}
              </p>
            )}
          </div>

          {/* Row 3: Target Audience & Geographic Scope */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-300">
                Target Audience or Professional Network <span className="text-brand-400">*</span>
              </label>
              <input
                type="text"
                value={formData.target_audience}
                onChange={(e) =>
                  setFormData({ ...formData, target_audience: e.target.value })
                }
                placeholder="e.g. Tech recruiters & hiring managers, startup founders, design peers, or B2B enterprise buyers"
                className={`w-full px-3.5 py-2.5 rounded-xl bg-slate-900 border text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:ring-1 focus:ring-brand-500 transition-colors ${
                  errors.target_audience
                    ? "border-red-500/80"
                    : "border-slate-800"
                }`}
              />
              {errors.target_audience && (
                <p className="text-[11px] text-red-400">
                  {errors.target_audience}
                </p>
              )}
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-300">
                Geographic Focus / Market Scope <span className="text-brand-400">*</span>
              </label>
              <input
                type="text"
                value={formData.geographic_market}
                onChange={(e) =>
                  setFormData({ ...formData, geographic_market: e.target.value })
                }
                placeholder="e.g. Global Remote, North America, India & APAC, or Local Regional"
                className={`w-full px-3.5 py-2.5 rounded-xl bg-slate-900 border text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:ring-1 focus:ring-brand-500 transition-colors ${
                  errors.geographic_market
                    ? "border-red-500/80"
                    : "border-slate-800"
                }`}
              />
              {errors.geographic_market && (
                <p className="text-[11px] text-red-400">
                  {errors.geographic_market}
                </p>
              )}
            </div>
          </div>

          {/* Row 4: Strategic & Career Goals */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <label className="text-xs font-medium text-slate-300">
                Strategic & Career Goals <span className="text-brand-400">*</span>
              </label>
              <span className="text-[11px] text-slate-500">
                Enter one goal per line
              </span>
            </div>
            <textarea
              rows={3}
              value={formData.business_goals_raw}
              onChange={(e) =>
                setFormData({ ...formData, business_goals_raw: e.target.value })
              }
              placeholder="e.g. Land a Senior Engineering role at an innovative AI lab&#10;Grow personal LinkedIn following to 10k engaged industry peers&#10;Attract 3 high-ticket freelance consulting retainers"
              className={`w-full px-3.5 py-2.5 rounded-xl bg-slate-900 border text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:ring-1 focus:ring-brand-500 transition-colors ${
                errors.business_goals
                  ? "border-red-500/80"
                  : "border-slate-800"
              }`}
            />
            {errors.business_goals && (
              <p className="text-[11px] text-red-400">
                {errors.business_goals}
              </p>
            )}
          </div>

          {/* Row 5: Peer Voices, Inspirations, or Competitors (Optional) */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <label className="text-xs font-medium text-slate-300">
                Inspirations, Peer Voices, or Competitors <span className="text-slate-500 text-[11px] font-normal">(Optional)</span>
              </label>
              <span className="text-[11px] text-slate-500">
                Separated by commas or new lines
              </span>
            </div>
            <input
              type="text"
              value={formData.competitors_raw}
              onChange={(e) =>
                setFormData({ ...formData, competitors_raw: e.target.value })
              }
              placeholder="e.g. Top industry creators, notable authors, or competing brands you look up to"
              className="w-full px-3.5 py-2.5 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:ring-1 focus:ring-brand-500 transition-colors"
            />
          </div>

          {/* Row 6: Additional Context & Tone Preferences (Optional) */}
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-slate-300">
              Additional Context or Tone Preferences <span className="text-slate-500 text-[11px] font-normal">(Optional)</span>
            </label>
            <textarea
              rows={3}
              value={formData.additional_context}
              onChange={(e) =>
                setFormData({
                  ...formData,
                  additional_context: e.target.value,
                })
              }
              placeholder="e.g. Focus on actionable insights, transparent build-in-public reflections, and authentic technical depth."
              className="w-full px-3.5 py-2.5 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:ring-1 focus:ring-brand-500 transition-colors"
            />
          </div>

          {/* Actions */}
          <div className="pt-4 border-t border-slate-800 flex items-center justify-end gap-3">
            <Link
              href="/dashboard"
              className="px-4 py-2 rounded-xl border border-slate-800 text-xs font-medium text-slate-400 hover:text-white hover:border-slate-700 transition-colors"
            >
              Cancel
            </Link>
            <button
              type="submit"
              disabled={isSubmitting}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-gradient-to-r from-brand-600 to-accent-purple hover:from-brand-500 hover:to-accent-purple/90 text-white text-xs font-semibold shadow-md shadow-brand-500/20 transition-all disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {isSubmitting ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  Generating Strategy...
                </>
              ) : (
                <>
                  <Wand2 className="w-4 h-4" />
                  Generate Brand Strategy
                </>
              )}
            </button>
          </div>
        </form>
      </main>
    </div>
  );
}
