"use client";

import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

const SessionContext = createContext<{
  token: string; setToken: (token: string) => void;
  profile: string; setProfile: (profile: string) => void;
  restoring: boolean;
} | null>(null);

export function WorkspaceSession({ children }: { children: ReactNode }) {
  const [token, setToken] = useState("");
  const [profile, setProfile] = useState("");
  const [restoring, setRestoring] = useState(true);

  useEffect(() => {
    const request = new AbortController();
    async function restore() {
      try {
        const response = await fetch("/api/v1/session/refresh", {
          method: "POST", cache: "no-store",
          signal: AbortSignal.any([request.signal, AbortSignal.timeout(12_000)]),
        });
        if (!response.ok) return;
        const { data } = await response.json() as { data: { access_token?: string } };
        if (!request.signal.aborted && data.access_token) setToken(data.access_token);
      } catch {
        // Keep the normal login path available after a failed restoration.
      } finally {
        if (!request.signal.aborted) setRestoring(false);
      }
    }
    void restore();
    return () => request.abort();
  }, []);

  return <SessionContext.Provider value={{ token, setToken, profile, setProfile, restoring }}>
    {children}
  </SessionContext.Provider>;
}

export function useWorkspaceSession() {
  const session = useContext(SessionContext);
  if (!session) throw new Error("workspace_session_missing");
  return session;
}
