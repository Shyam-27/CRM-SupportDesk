import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  loginRequest,
  logoutRequest,
  refreshSession,
  setAccessToken,
} from "../services/api";
import { updateMyAvailability } from "../services/crm";
import type { LoginPayload, UserProfile } from "../types/auth";

export interface AuthContextValue {
  user: UserProfile | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  login: (payload: LoginPayload) => Promise<UserProfile>;
  logout: () => Promise<void>;
  setAvailability: (isAvailable: boolean) => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

interface AuthProviderProps {
  children: ReactNode;
  initialUser?: UserProfile | null;
  skipInitialRefresh?: boolean;
}

export function AuthProvider({
  children,
  initialUser = null,
  skipInitialRefresh = false,
}: AuthProviderProps) {
  const [user, setUser] = useState<UserProfile | null>(initialUser);
  const [isLoading, setIsLoading] = useState<boolean>(!skipInitialRefresh && !initialUser);

  useEffect(() => {
    if (skipInitialRefresh || initialUser) {
      setIsLoading(false);
      return;
    }

    let cancelled = false;
    async function restoreSession() {
      try {
        const data = await refreshSession();
        if (!cancelled) {
          setUser(data.user);
        }
      } catch {
        if (!cancelled) {
          setAccessToken(null);
          setUser(null);
        }
      } finally {
        if (!cancelled) {
          setIsLoading(false);
        }
      }
    }

    void restoreSession();
    return () => {
      cancelled = true;
    };
  }, [initialUser, skipInitialRefresh]);

  const login = useCallback(async (payload: LoginPayload): Promise<UserProfile> => {
    const data = await loginRequest(payload);
    setUser(data.user);
    return data.user;
  }, []);

  const logout = useCallback(async () => {
    await logoutRequest();
    setUser(null);
  }, []);

  const setAvailability = useCallback(async (isAvailable: boolean) => {
    const updated = await updateMyAvailability(isAvailable);
    setUser(updated);
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      isAuthenticated: user !== null,
      isLoading,
      login,
      logout,
      setAvailability,
    }),
    [user, isLoading, login, logout, setAvailability]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider.");
  }
  return ctx;
}
