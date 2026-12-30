"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { api, type AuthUser } from "@/lib/api";

const TOKEN_KEY = "goalos_access_token";
const USER_KEY = "goalos_user";

type AuthState = {
  user: AuthUser | null;
  token: string | null;
  ready: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, name: string) => Promise<void>;
  logout: () => Promise<void>;
  refreshMe: (next?: AuthUser) => Promise<void>;
};

const AuthContext = createContext<AuthState | null>(null);

function readStored(): { token: string | null; user: AuthUser | null } {
  if (typeof window === "undefined") return { token: null, user: null };
  const token = localStorage.getItem(TOKEN_KEY);
  let user: AuthUser | null = null;
  try {
    const raw = localStorage.getItem(USER_KEY);
    if (raw) user = JSON.parse(raw) as AuthUser;
  } catch {
    user = null;
  }
  return { token, user };
}

function persist(token: string | null, user: AuthUser | null) {
  if (typeof window === "undefined") return;
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
  if (user) localStorage.setItem(USER_KEY, JSON.stringify(user));
  else localStorage.removeItem(USER_KEY);
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<AuthUser | null>(null);
  const [ready, setReady] = useState(false);

  const applySession = useCallback((nextToken: string | null, nextUser: AuthUser | null) => {
    setToken(nextToken);
    setUser(nextUser);
    persist(nextToken, nextUser);
    api.setToken(nextToken);
  }, []);

  useEffect(() => {
    const stored = readStored();
    api.setToken(stored.token);
    setToken(stored.token);
    setUser(stored.user);
    if (!stored.token) {
      setReady(true);
      return;
    }
    api
      .me()
      .then((me) => {
        applySession(stored.token, me);
      })
      .catch(() => {
        applySession(null, null);
      })
      .finally(() => setReady(true));
  }, [applySession]);

  const login = useCallback(
    async (email: string, password: string) => {
      const res = await api.login(email, password);
      applySession(res.access_token, res.user);
    },
    [applySession]
  );

  const register = useCallback(
    async (email: string, password: string, name: string) => {
      const res = await api.register(email, password, name);
      applySession(res.access_token, res.user);
    },
    [applySession]
  );

  const logout = useCallback(async () => {
    try {
      await api.logout();
    } catch {
      /* 本地也要清掉 */
    }
    applySession(null, null);
  }, [applySession]);

  const refreshMe = useCallback(async (next?: AuthUser) => {
    const me = next ?? (await api.me());
    setUser(me);
    setToken((current) => {
      const kept = current || (typeof window !== "undefined" ? localStorage.getItem(TOKEN_KEY) : null);
      persist(kept, me);
      return kept;
    });
  }, []);

  const value = useMemo(
    () => ({ user, token, ready, login, register, logout, refreshMe }),
    [user, token, ready, login, register, logout, refreshMe]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth 必须在 AuthProvider 内使用");
  return ctx;
}

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(TOKEN_KEY);
}
