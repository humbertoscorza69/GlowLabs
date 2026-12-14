"use client";

import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { ApiError, type Me, type Membership, api, setCsrfToken } from "./api";
import { isPublicPath } from "./client-link";

interface SessionValue {
  me: Me | null;
  loading: boolean;
  membership: Membership | null;
  setOrganization(id: string): void;
  can(permission: string): boolean;
  signIn(me: Me): void;
  /** Reload the signed-in user (e.g. after accepting an invitation). */
  refresh(): Promise<void>;
  /** Forget the client-side session when the server already ended it. */
  endSession(): void;
  signOut(): Promise<void>;
}

const SessionContext = createContext<SessionValue | null>(null);
const ORG_KEY = "glowlabs_org";

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const [orgId, setOrgId] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api<Me>("/auth/me")
      .then((data) => {
        if (cancelled) return;
        setCsrfToken(data.csrf_token);
        setMe(data);
        setOrgId(window.localStorage.getItem(ORG_KEY));
      })
      .catch((error) => {
        if (!cancelled && !(error instanceof ApiError && error.status === 401)) console.error(error);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // Pages other than /login, /invite and the public /connect pages need a session.
  useEffect(() => {
    if (!loading && !me && pathname !== "/login" && pathname !== "/invite" && !isPublicPath(pathname)) {
      router.replace("/login");
    }
  }, [loading, me, pathname, router]);

  const membership = useMemo(() => {
    if (!me) return null;
    return me.memberships.find((m) => m.organization_id === orgId) ?? me.memberships[0] ?? null;
  }, [me, orgId]);

  const setOrganization = useCallback((id: string) => {
    window.localStorage.setItem(ORG_KEY, id);
    setOrgId(id);
  }, []);

  const signIn = useCallback((data: Me) => {
    setCsrfToken(data.csrf_token);
    setMe(data);
  }, []);

  const refresh = useCallback(async () => {
    const data = await api<Me>("/auth/me");
    setCsrfToken(data.csrf_token);
    setMe(data);
  }, []);

  const endSession = useCallback(() => {
    setCsrfToken("");
    setMe(null);
  }, []);

  const signOut = useCallback(async () => {
    try {
      await api("/auth/logout", { method: "POST" });
    } finally {
      setCsrfToken("");
      setMe(null);
      router.replace("/login");
    }
  }, [router]);

  const value = useMemo<SessionValue>(
    () => ({
      me,
      loading,
      membership,
      setOrganization,
      can: (permission) => membership?.permissions.includes(permission) ?? false,
      signIn,
      refresh,
      endSession,
      signOut,
    }),
    [me, loading, membership, setOrganization, signIn, refresh, endSession, signOut],
  );

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): SessionValue {
  const context = useContext(SessionContext);
  if (!context) throw new Error("useSession must be used inside SessionProvider");
  return context;
}
