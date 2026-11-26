import {
  createContext,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, get, refreshSession, setToken } from "../api/client";
import type { User } from "../types";
interface Auth {
  user: User | null;
  loading: boolean;
  login: (identifier: string, password: string, company?: string) => Promise<void>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
  clear: () => void;
  can: (permission: string, organization?: boolean) => boolean;
  /** Module enabled for the user's company (platform Super Admin switch). */
  moduleOn: (key: string) => boolean;
  /** Company Admin control allowed for the user's company (platform Super Admin switch). */
  control: (key: string) => boolean;
}
const Context = createContext<Auth | null>(null);
export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const queryClient = useQueryClient();
  const clear = () => {
    setToken(null);
    setUser(null);
    queryClient.clear();
  };
  useEffect(() => {
    let active = true;
    refreshSession()
      .then(() => get<User>("/auth/me"))
      .then((u) => {
        if (active) setUser(u);
      })
      .catch(() => setToken(null))
      .finally(() => {
        if (active) setLoading(false);
      });
    const expired = () => clear();
    window.addEventListener("session-expired", expired);
    return () => {
      active = false;
      window.removeEventListener("session-expired", expired);
    };
  }, []);
  const login = async (identifier: string, password: string, company?: string) => {
    const response = await api.post("/auth/login", { identifier, password, ...(company ? { company } : {}) });
    setToken(response.data.data.access_token);
    queryClient.clear();
    setUser(await get<User>("/auth/me"));
  };
  // After a sign-in made outside login() (one-time code, security check), load the user.
  const refreshUser = async () => {
    queryClient.clear();
    setUser(await get<User>("/auth/me"));
  };
  const logout = async () => {
    // Clear local state even if the server session already expired.
    try {
      await api.post("/auth/logout");
    } finally {
      clear();
    }
  };
  const can = (permission: string, organization = false) =>
    !!user?.grants.some(
      (g) =>
        g.permissions.includes(permission) &&
        (!organization || g.scope === "organization"),
    );
  const moduleOn = (key: string) => user?.company?.modules?.[key] !== false;
  const control = (key: string) => user?.company?.admin_permissions?.[key] !== false;
  return (
    <Context.Provider value={{ user, loading, login, logout, clear, can, moduleOn, control, refreshUser }}>
      {children}
    </Context.Provider>
  );
}
export function useAuth() {
  const value = useContext(Context);
  if (!value) throw new Error("AuthProvider missing");
  return value;
}
