import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { get } from "../api/client";
import { useAuth } from "./AuthContext";

export type PoweredBy = { show: boolean; text?: string; size?: "full" | "small"; placement?: "left" | "center" | "right" };
export type Branding = {
  organization_name: string;
  short_name: string;
  application_name: string;
  logo_url: string | null;
  custom_logo: boolean;
  favicon_url?: string | null;
  login_image_url?: string | null;
  primary_color?: string | null;
  accent_color?: string | null;
  welcome_heading?: string | null;
  welcome_message?: string | null;
  support_email?: string | null;
  helpdesk?: string | null;
  privacy_url?: string | null;
  terms_url?: string | null;
  company_code?: string;
  powered_by?: PoweredBy;
  otp_available?: boolean;
  password_reset_email?: boolean;
  sso_providers?: string[];
  /** The original company shows the SAIL logo until it uploads its own. */
  legacy_default_logo?: boolean;
};

/** Shown until the server answers, and whenever nothing has been customised. */
export const DEFAULT_BRANDING: Branding = {
  organization_name: "Rourkela Steel Plant",
  short_name: "SAIL RSP",
  application_name: "Integrated Project Management & Performance",
  logo_url: null,
  custom_logo: false,
  legacy_default_logo: true,
  powered_by: { show: true, text: "Powered by Sutradhar PM", size: "full", placement: "center" },
};
export const DEFAULT_LOGO = "/branding/sail-logo.jpg";
/** What a platform Super Admin sees: only the owner company, SutradharPM. */
export const OWNER_BRANDING: Branding = {
  organization_name: "SutradharPM",
  short_name: "SutradharPM",
  application_name: "Integrated Project Intelligence Platform",
  logo_url: "/branding/sutradharpm-logo.png",
  favicon_url: null,
  custom_logo: true,
  legacy_default_logo: false,
  powered_by: { show: false },
};
/** Logo to show: the company's own, the original SAIL logo for the original company, else none. */
export const logoOf = (b: Branding) => b.logo_url || (b.legacy_default_logo !== false ? DEFAULT_LOGO : null);
const COMPANY_KEY = "kpa-company";

/** The company whose sign-in page this browser shows: ?company=CODE, else the one remembered here. */
export function rememberedCompany(): string {
  const fromUrl = new URLSearchParams(window.location.search).get("company");
  if (fromUrl) return fromUrl.trim().toUpperCase();
  try {
    return localStorage.getItem(COMPANY_KEY) || "";
  } catch {
    return "";
  }
}
export function rememberCompany(code: string | null) {
  try {
    if (code) localStorage.setItem(COMPANY_KEY, code.toUpperCase());
    else localStorage.removeItem(COMPANY_KEY);
  } catch {
    // Private windows may refuse storage; the company is then asked for again.
  }
}

/** The company's branding: the signed-in user's company, else the remembered / linked one. */
export function useBranding(): Branding {
  const auth = useAuth();
  // An explicit ?company= link wins; then the signed-in user's company; then this device's.
  const fromUrl = new URLSearchParams(window.location.search).get("company")?.trim().toUpperCase();
  const code = fromUrl || auth.user?.company?.code || rememberedCompany();
  const { data, error } = useQuery({
    queryKey: ["branding", code],
    queryFn: () => get<Branding>("/branding", code ? { company: code } : {}),
    staleTime: 5 * 60 * 1000,
    retry: false,
  });
  useEffect(() => {
    if (error && code && !auth.user) rememberCompany(null); // an old or mistyped company code
  }, [error, code, auth.user]);
  // Signed in with a Super Admin ID: the owner company's identity only (no client branding).
  const owner = !!auth.user?.super_admin && !auth.user?.support;
  const branding = owner ? OWNER_BRANDING : data || DEFAULT_BRANDING;
  useEffect(() => {
    document.title = `${branding.application_name} | ${branding.short_name}`;
    let icon = document.querySelector<HTMLLinkElement>("link[rel~='icon']");
    if (!icon) {
      icon = document.createElement("link");
      icon.rel = "icon";
      document.head.appendChild(icon);
    }
    if (branding.favicon_url) icon.href = branding.favicon_url;
    const root = document.documentElement.style;
    root.setProperty("--brand-primary", branding.primary_color || "#1b4f9c");
    root.setProperty("--brand-accent", branding.accent_color || "#0f2a4a");
  }, [branding.application_name, branding.short_name, branding.favicon_url, branding.primary_color, branding.accent_color]);
  return branding;
}
