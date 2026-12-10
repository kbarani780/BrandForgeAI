import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft, Mail, ShieldCheck, Sparkles } from "lucide-react";

const PRODUCTION_POLICY_URL = "https://brand-forge-ai-weld.vercel.app/privacy-policy";

export const metadata: Metadata = {
  title: "Privacy Policy | BrandForge AI – Automation Suite",
  description:
    "Privacy Policy for BrandForge AI – Automation Suite explaining what information is collected, how social integrations and AI providers are handled, and your privacy choices.",
  alternates: {
    canonical: PRODUCTION_POLICY_URL,
  },
  openGraph: {
    title: "Privacy Policy | BrandForge AI – Automation Suite",
    description:
      "Learn how BrandForge AI handles account data, AI prompts, encrypted social integration credentials, and user privacy requests.",
    url: PRODUCTION_POLICY_URL,
    type: "website",
  },
};

export default function PrivacyPolicyPage() {
  return (
    <div className="min-h-screen flex flex-col bg-[#f8fafc] text-slate-900 dark:bg-[#080c14] dark:text-slate-100">
      {/* Public Header */}
      <header className="sticky top-0 z-40 border-b border-slate-200 bg-white/95 dark:border-slate-800/80 dark:bg-[#080c14]/90 backdrop-blur-md">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4">
          <Link href="/" className="flex items-center gap-3 shrink-0">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-brand-500 to-accent-purple flex items-center justify-center shadow-lg shadow-brand-500/20">
              <Sparkles className="w-4 h-4 text-white" />
            </div>
            <div>
              <span className="font-bold text-sm sm:text-base tracking-tight text-slate-900 dark:text-white block leading-tight">
                BrandForge AI
              </span>
              <span className="text-[10px] text-slate-500 dark:text-slate-400 font-medium block">
                Automation Suite
              </span>
            </div>
          </Link>

          <div className="flex items-center gap-3">
            <Link
              href="/"
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 dark:border-slate-800 dark:hover:border-slate-700 dark:bg-slate-900/70 text-xs font-medium dark:text-slate-300 dark:hover:text-white transition-colors"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              Back to Home
            </Link>
            <Link
              href="/chat"
              className="px-4 py-2 rounded-xl bg-gradient-to-r from-brand-600 to-accent-purple hover:from-brand-500 hover:to-accent-purple/90 text-xs font-semibold text-white shadow-md shadow-brand-500/20 transition-all"
            >
              Open Workspace
            </Link>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1 py-12 sm:py-16">
        <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 space-y-8">
          {/* Title & Metadata Card */}
          <div className="rounded-3xl bg-[#0d1322] border border-slate-800/90 p-6 sm:p-8 space-y-4 shadow-xl shadow-black/25">
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-brand-500/10 border border-brand-500/20 text-brand-300 text-xs font-semibold">
              <ShieldCheck className="w-3.5 h-3.5" />
              Legal &amp; Privacy Disclosure
            </div>

            <h1 className="text-2xl sm:text-4xl font-bold tracking-tight text-white">
              BrandForge AI – Privacy Policy
            </h1>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-2 text-xs">
              <div className="p-3 rounded-2xl bg-slate-900/70 border border-slate-800/80">
                <span className="text-slate-400 block mb-0.5">Effective Date</span>
                <strong className="text-slate-100">December 5, 2026</strong>
              </div>
              <div className="p-3 rounded-2xl bg-slate-900/70 border border-slate-800/80">
                <span className="text-slate-400 block mb-0.5">Website</span>
                <a
                  href="https://brand-forge-ai-weld.vercel.app"
                  target="_blank"
                  rel="noreferrer"
                  className="text-brand-300 hover:underline font-medium break-all"
                >
                  https://brand-forge-ai-weld.vercel.app
                </a>
              </div>
              <div className="p-3 rounded-2xl bg-slate-900/70 border border-slate-800/80">
                <span className="text-slate-400 block mb-0.5">Privacy Contact</span>
                <a
                  href="mailto:kbarani780@gmail.com"
                  className="text-brand-300 hover:underline font-medium break-all"
                >
                  kbarani780@gmail.com
                </a>
              </div>
            </div>
          </div>

          {/* Policy Sections */}
          <article className="rounded-3xl bg-[#0d1322] border border-slate-800/90 p-6 sm:p-10 space-y-8 text-sm text-slate-300 leading-relaxed shadow-xl shadow-black/25">
            <section className="space-y-3">
              <h2 className="text-lg font-bold text-white">1. Introduction</h2>
              <p>
                BrandForge AI – Automation Suite (&ldquo;BrandForge AI&rdquo;, &ldquo;we&rdquo;,
                &ldquo;our&rdquo;, or &ldquo;us&rdquo;) provides AI-powered brand strategy, content
                creation, planning, and social media automation tools.
              </p>
              <p>
                This Privacy Policy explains what information we collect, how we use and protect it,
                and the choices available to you when you use our website and services.
              </p>
            </section>

            <section className="space-y-3 pt-6 border-t border-slate-800/80">
              <h2 className="text-lg font-bold text-white">2. Information We May Collect</h2>
              <p>Depending on the features you use, we may collect:</p>
              <ul className="list-disc pl-5 space-y-2 text-slate-300">
                <li>
                  <strong className="text-white">Account and contact information:</strong> such as
                  your name and email address.
                </li>
                <li>
                  <strong className="text-white">Brand and business information:</strong> such as
                  your brand name, industry, audience, goals, positioning, and content preferences.
                </li>
                <li>
                  <strong className="text-white">Social platform information:</strong> such as
                  account identifiers, profile details, permissions, and connection status when you
                  connect a supported social media account.
                </li>
                <li>
                  <strong className="text-white">Social media content:</strong> captions, drafts,
                  publishing schedules, approval decisions, and publishing results that you create
                  or manage through BrandForge AI.
                </li>
                <li>
                  <strong className="text-white">Technical information:</strong> such as browser,
                  device, diagnostic, and application usage information needed to operate and secure
                  the service.
                </li>
              </ul>
              <p>We only request information relevant to the features you choose to use.</p>
            </section>

            <section className="space-y-3 pt-6 border-t border-slate-800/80">
              <h2 className="text-lg font-bold text-white">3. How We Use Information</h2>
              <p>We may use information to:</p>
              <ul className="list-disc pl-5 space-y-1.5 text-slate-300">
                <li>Generate AI-assisted brand strategies, market insights, and brand positioning suggestions.</li>
                <li>Create, organize, and manage social media content.</li>
                <li>Connect supported social media accounts when you authorize those connections.</li>
                <li>Schedule, publish, and track content when you enable those features.</li>
                <li>Display publishing status, errors, approvals, and automation history.</li>
                <li>Maintain, troubleshoot, and improve the security and reliability of the service.</li>
                <li>Respond to questions and support requests.</li>
              </ul>
              <p>
                AI-generated market insights and recommendations are suggestions and should not be
                treated as independently verified market research.
              </p>
            </section>

            <section className="space-y-3 pt-6 border-t border-slate-800/80">
              <h2 className="text-lg font-bold text-white">4. Social Media Integrations</h2>
              <p>
                If you connect a social media account, BrandForge AI uses the permissions you
                authorize to provide the requested integration features.
              </p>
              <p>
                Depending on the platform and permissions granted, this may involve accessing profile
                or account identifiers, storing access credentials securely, and creating or
                publishing content on your behalf when you explicitly use an enabled publishing
                workflow.
              </p>
              <p>
                You can stop using an integration and disconnect it through the available account
                controls. Disconnecting an account may not automatically remove information already
                stored in publishing history or application records.
              </p>
              <p>
                Your use of LinkedIn, Instagram, Facebook, or another third-party platform is also
                subject to that platform&apos;s own terms and privacy policy.
              </p>
            </section>

            <section className="space-y-3 pt-6 border-t border-slate-800/80">
              <h2 className="text-lg font-bold text-white">5. AI Processing and Service Providers</h2>
              <p>
                BrandForge AI may send relevant prompts and brand or content information to
                third-party AI service providers, including NVIDIA-hosted AI services, to generate
                requested outputs.
              </p>
              <p>
                We use service providers to operate, host, secure, and maintain the application.
                Information shared with providers is limited to what is needed for the relevant
                service, subject to the applicable provider arrangements.
              </p>
            </section>

            <section className="space-y-3 pt-6 border-t border-slate-800/80">
              <h2 className="text-lg font-bold text-white">6. Storage and Security</h2>
              <p>
                We use reasonable technical and organizational measures designed to protect
                information against unauthorized access, loss, misuse, or disclosure.
              </p>
              <p>
                Social integration credentials are encrypted before storage. We also use security
                controls for application configuration, database access, and service communication.
              </p>
              <p>No internet-based service can guarantee absolute security.</p>
            </section>

            <section className="space-y-3 pt-6 border-t border-slate-800/80">
              <h2 className="text-lg font-bold text-white">7. Sharing of Information</h2>
              <p>We do not sell personal information.</p>
              <p>We may share information:</p>
              <ul className="list-disc pl-5 space-y-1.5 text-slate-300">
                <li>With social platforms when necessary to carry out an action you authorize.</li>
                <li>With hosting, infrastructure, AI, and other service providers that support BrandForge AI.</li>
                <li>When required by applicable law or a valid legal process.</li>
                <li>To protect the rights, safety, and security of users, BrandForge AI, or others.</li>
              </ul>
            </section>

            <section className="space-y-3 pt-6 border-t border-slate-800/80">
              <h2 className="text-lg font-bold text-white">8. Retention</h2>
              <p>
                We retain information for as long as reasonably necessary to provide the service,
                maintain relevant records, meet legal obligations, resolve disputes, and enforce our
                agreements.
              </p>
              <p>
                Retention periods may vary depending on the type of information and the feature
                used. You may contact us to ask about information associated with your use of
                BrandForge AI.
              </p>
            </section>

            <section className="space-y-3 pt-6 border-t border-slate-800/80">
              <h2 className="text-lg font-bold text-white">9. Your Choices and Requests</h2>
              <p>
                You may choose whether to connect a social media account or use optional automation
                and publishing features.
              </p>
              <p>
                You may contact us to request access to, correction of, or deletion of personal
                information, subject to applicable law and legitimate recordkeeping requirements.
              </p>
              <p>
                You can also revoke BrandForge AI&apos;s access through the relevant social
                platform&apos;s account or application settings.
              </p>
            </section>

            <section className="space-y-3 pt-6 border-t border-slate-800/80">
              <h2 className="text-lg font-bold text-white">10. Third-Party Websites and Services</h2>
              <p>
                BrandForge AI may connect to or refer you to third-party services. We do not
                control the privacy practices of those services. Please review their privacy policies
                before using them.
              </p>
            </section>

            <section className="space-y-3 pt-6 border-t border-slate-800/80">
              <h2 className="text-lg font-bold text-white">11. Children&apos;s Privacy</h2>
              <p>
                BrandForge AI is not intended for children under the age at which they may
                independently consent to the processing of personal information under applicable law.
                We do not knowingly collect personal information from children in violation of
                applicable requirements.
              </p>
            </section>

            <section className="space-y-3 pt-6 border-t border-slate-800/80">
              <h2 className="text-lg font-bold text-white">12. Changes to This Policy</h2>
              <p>
                We may update this Privacy Policy as the service or applicable requirements change.
                The revised policy will be published on this page with an updated effective date.
              </p>
            </section>

            <section className="space-y-3 pt-6 border-t border-slate-800/80">
              <h2 className="text-lg font-bold text-white">13. Contact Us</h2>
              <p>For privacy questions, requests, or concerns, contact:</p>
              <div className="p-4 rounded-2xl bg-slate-900/70 border border-slate-800/80 space-y-1.5 text-xs sm:text-sm">
                <p className="flex items-center gap-2">
                  <Mail className="w-4 h-4 text-brand-400 shrink-0" />
                  <span>
                    <strong className="text-white">Email:</strong>{" "}
                    <a href="mailto:kbarani780@gmail.com" className="text-brand-300 hover:underline">
                      kbarani780@gmail.com
                    </a>
                  </span>
                </p>
                <p>
                  <strong className="text-white">Service:</strong> BrandForge AI – Automation Suite
                </p>
                <p>
                  <strong className="text-white">Website:</strong>{" "}
                  <a
                    href="https://brand-forge-ai-weld.vercel.app"
                    target="_blank"
                    rel="noreferrer"
                    className="text-brand-300 hover:underline"
                  >
                    https://brand-forge-ai-weld.vercel.app
                  </a>
                </p>
              </div>
            </section>
          </article>
        </div>
      </main>

      {/* Public Footer */}
      <footer className="border-t border-slate-800/80 bg-[#080c14] py-8">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-slate-400">
          <span>
            <strong className="text-slate-200">BrandForge AI – Automation Suite</strong> — Effective
            December 5, 2026
          </span>
          <div className="flex items-center gap-5">
            <Link href="/" className="hover:text-slate-200 transition-colors">
              Home
            </Link>
            <Link href="/dashboard" className="hover:text-slate-200 transition-colors">
              Workspace
            </Link>
            <a href="mailto:kbarani780@gmail.com" className="hover:text-slate-200 transition-colors">
              kbarani780@gmail.com
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
}
