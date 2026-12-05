"use client";

import { usePathname } from "next/navigation";
import { MobileNavProvider } from "@/components/MobileNavContext";
import { Sidebar } from "@/components/Sidebar";

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const isPublicPage = pathname === "/" || pathname === "/privacy-policy";

  if (isPublicPage) {
    return <div className="min-h-screen w-full">{children}</div>;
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
