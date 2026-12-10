/** حالة الجلسة من ``GET /auth/session`` (Q-21). لا شيء منها يُخزَّن خارج الذاكرة. */
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { ApiError, setCsrfToken } from "./api/client";
import { identity } from "./api/identity";
import type { SessionInfo } from "./api/identity";

export type SessionState =
  | { status: "loading" }
  | { status: "anonymous"; error?: unknown }
  | { status: "authenticated"; info: SessionInfo };

interface SessionApi {
  state: SessionState;
  refresh: () => Promise<boolean>;
  clear: () => void;
  logout: () => Promise<void>;
}

async function load(): Promise<SessionState> {
  try {
    return { status: "authenticated", info: await identity.session() };
  } catch (error) {
    return error instanceof ApiError && error.status === 401
      ? { status: "anonymous" }
      : { status: "anonymous", error };
  }
}

const SessionContext = createContext<SessionApi | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<SessionState>({ status: "loading" });
  // آخر طلب يحكم: رد قديم (مثل التحميل الأول قبل إكمال SSO) لا يكتب فوق رد أحدث.
  const latest = useRef(0);
  const apply = useCallback(async () => {
    const ticket = ++latest.current;
    const next = await load();
    if (ticket === latest.current) setState(next);
    return next;
  }, []);

  const refresh = useCallback(
    async () => (await apply()).status === "authenticated",
    [apply],
  );

  const clear = useCallback(() => {
    latest.current++;
    setCsrfToken(null);
    setState({ status: "anonymous" });
  }, []);

  const logout = useCallback(async () => {
    try {
      await identity.logout();
    } catch {
      // جلسة منتهية أصلاً: يكفي المسح المحلي.
    }
    clear();
  }, [clear]);

  useEffect(() => {
    void apply();
  }, [apply]);

  const value = useMemo(() => ({ state, refresh, clear, logout }), [state, refresh, clear, logout]);
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): SessionApi {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSession خارج SessionProvider");
  return value;
}

export function isSystemAdmin(info: SessionInfo): boolean {
  return info.roles.some((g) => g.role === "system_admin" && g.scope_kind === "tenant");
}
