"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { usePathname, useRouter } from "next/navigation";
import {
  AuthUser,
  BrandMembershipItem,
  fetchCurrentUser,
  listMyMemberships,
  logoutSession,
} from "@/lib/api";

interface AuthContextValue {
  user: AuthUser | null;
  memberships: BrandMembershipItem[];
  loading: boolean;
  isOwner: boolean;
  isAnyBrandAdmin: boolean;
  refreshAuth: () => Promise<AuthUser | null>;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue>({
  user: null,
  memberships: [],
  loading: true,
  isOwner: false,
  isAnyBrandAdmin: false,
  refreshAuth: async () => null,
  signOut: async () => {},
});

const PUBLIC_PATHS = new Set([
  "/",
  "/privacy-policy",
  "/login",
  "/register",
  "/accept-invite",
  "/forgot-password",
  "/reset-password",
  "/verify-email",
]);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [user, setUser] = useState<AuthUser | null>(null);
  const [memberships, setMemberships] = useState<BrandMembershipItem[]>([]);
  const [loading, setLoading] = useState(true);

  const isPublic = PUBLIC_PATHS.has(pathname || "/");

  const refreshAuth = useCallback(async (): Promise<AuthUser | null> => {
    try {
      const me = await fetchCurrentUser();
      setUser(me);
      try {
        const mems = await listMyMemberships();
        setMemberships(mems);
      } catch {
        setMemberships([]);
      }
      return me;
    } catch {
      setUser(null);
      setMemberships([]);
      return null;
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (isPublic) {
      setLoading(false);
      return;
    }
    void refreshAuth();
  }, [isPublic, refreshAuth]);

  useEffect(() => {
    if (!loading && !user && !isPublic) {
      router.replace("/login");
    }
  }, [loading, user, isPublic, router]);

  useEffect(() => {
    const onUnauthorized = () => {
      setUser(null);
      setMemberships([]);
      if (!PUBLIC_PATHS.has(window.location.pathname)) {
        router.replace("/login");
      }
    };
    window.addEventListener("brandforge:unauthorized", onUnauthorized);
    return () => window.removeEventListener("brandforge:unauthorized", onUnauthorized);
  }, [router]);

  const signOut = useCallback(async () => {
    try {
      await logoutSession();
    } catch {
      // Ignore network errors on sign out
    } finally {
      setUser(null);
      setMemberships([]);
      router.replace("/login");
    }
  }, [router]);

  const value = useMemo<AuthContextValue>(() => {
    const ownerFlag = user?.global_role === "owner";
    const adminFlag = ownerFlag || memberships.some((m) => m.role === "admin");
    return {
      user,
      memberships,
      loading,
      isOwner: ownerFlag,
      isAnyBrandAdmin: adminFlag,
      refreshAuth,
      signOut,
    };
  }, [user, memberships, loading, refreshAuth, signOut]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  return useContext(AuthContext);
}
