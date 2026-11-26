import { useState } from "react";
import { Button } from "@mui/material";
import { ShieldAlert } from "lucide-react";
import { api, errorMessage } from "../api/client";
import { useAuth } from "../context/AuthContext";

/** Shown on every page while the platform Super Admin uses a consented support session. */
export function SupportBanner() {
  const auth = useAuth();
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  const s = auth.user?.support;
  if (!s) return null;
  const end = async () => {
    setBusy(true); setError("");
    try {
      await api.post("/auth/support/end");
      auth.clear();
      window.location.assign("/login");
    } catch (e) { setError(errorMessage(e)); setBusy(false); }
  };
  return (
    <div className="support-banner" role="alert">
      <ShieldAlert size={20} />
      <div>
        <strong>Support Access Active — All actions are being logged.</strong>
        <small>{s.super_admin} is signed in as {auth.user?.full_name} · reason: {s.reason} · ends {new Date(s.ends_at).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" })}{error ? ` · ${error}` : ""}</small>
      </div>
      <Button variant="contained" color="inherit" size="small" disabled={busy} onClick={end}>End support session</Button>
    </div>
  );
}
