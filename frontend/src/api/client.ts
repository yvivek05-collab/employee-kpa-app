import axios from "axios";
import type { Envelope } from "../types";
export const api = axios.create({ baseURL: "/api/v1", withCredentials: true });
let accessToken: string | null = null;
let refreshing: Promise<string> | null = null;
export function setToken(value: string | null) {
  accessToken = value;
}
export async function refreshSession(): Promise<string> {
  if (!refreshing)
    refreshing = api
      .post<Envelope<{ access_token: string }>>("/auth/refresh")
      .then((r) => {
        setToken(r.data.data.access_token);
        return r.data.data.access_token;
      })
      .finally(() => {
        refreshing = null;
      });
  return refreshing;
}
api.interceptors.request.use((config) => {
  if (accessToken) config.headers.Authorization = `Bearer ${accessToken}`;
  return config;
});
api.interceptors.response.use(
  (r) => r,
  async (error) => {
    const config = error.config;
    if (
      error.response?.status === 401 &&
      config &&
      !config._retried &&
      !config.url.startsWith("/auth/")
    ) {
      config._retried = true;
      try {
        await refreshSession();
        return api(config);
      } catch {
        setToken(null);
        window.dispatchEvent(new Event("session-expired"));
      }
    }
    return Promise.reject(error);
  },
);
export function errorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const data = error.response?.data;
    const fields = data?.errors
      ? Object.values(data.errors).flat().join("; ")
      : "";
    return (
      fields ||
      data?.message ||
      "Could not connect to the server. Please try again."
    );
  }
  return "Something went wrong. Please try again.";
}
export async function get<T>(url: string, params = {}): Promise<T> {
  return (await api.get<Envelope<T>>(url, { params })).data.data;
}
