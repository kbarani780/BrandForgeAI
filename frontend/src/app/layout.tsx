import type { Metadata } from "next";
import { AppShell } from "@/components/AppShell";
import "./globals.css";

export const metadata: Metadata = {
  title: "BrandForge AI – Automation Suite",
  description:
    "Your Brand. Powered by AI. Automated for Growth. AI-Powered Automation Suite for strategy, content creation, scheduling, and multi-platform growth.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="bg-[#080c14] text-slate-100 min-h-screen antialiased selection:bg-brand-500/30 selection:text-brand-200">
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}

