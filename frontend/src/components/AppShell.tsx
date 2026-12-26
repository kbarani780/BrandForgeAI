"use client";

import { usePathname } from "next/navigation";
import { useAuth } from "@/components/AuthContext";
import { MobileNavProvider } from "@/components/MobileNavContext";
import { Sidebar } from "@/components/Sidebar";

const PUBLIC_ROUTES = new Set([
  "/",
  "/privacy-policy",
  "/login",
  "/register",
  "/accept-invite",
  "/forgot-password",
  "/reset-password",
  "/verify-email",
]);

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { user, loading } = useAuth();
  const isPublicPage = PUBLIC_ROUTES.has(pathname || "/");

  if (isPublicPage) {
    return <div className="min-h-screen w-full">{children}</div>;
  }

  if (loading || !user) {
    return (
      <div className="min-h-screen w-full flex items-center justify-center bg-[#080c14] text-xs text-slate-400">
        Verifying session...
      </div>
    );
  }

  return (
    <MobileNavProvider>
      <div className="flex min-h-screen w-full">
        <Sidebar />
        <div className="flex-1 flex flex-col min-w-0">{children}</div>
      </div>
    </MobileNavProvider>
  );
}
