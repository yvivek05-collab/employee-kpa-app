import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Alert, Button, TextField, CircularProgress, IconButton, InputAdornment } from "@mui/material";
import { ArrowRight, BadgeCheck, Eye, EyeOff, FileCheck2, ShieldCheck, Target } from "lucide-react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useAuth } from "../../context/AuthContext";
import { api, errorMessage } from "../../api/client";
import { PlantBrand } from "../../components/PlantBrand";
import { PasswordField, passwordValid } from "../../components/PasswordField";
import { useBranding } from "../../context/branding";
import "./login.css";
const schema = z.object({
  identifier: z.string().min(1, "Enter your SAIL Personal Number (Login ID)"),
  password: z.string().min(1, "Enter your password"),
});
/** The sign-in page itself is in SignIn.tsx; this file keeps the password pages. */
export function PasswordPage({
  mode,
}: {
  mode: "forgot" | "reset" | "change";
}) {
  const [error, setError] = useState(""),
    [message, setMessage] = useState(""),
    [busy, setBusy] = useState(false),
    [newPassword, setNewPassword] = useState("");
  const auth = useAuth();
  const [token] = useState(
    () => new URLSearchParams(window.location.hash.slice(1)).get("token") || "",
  );
  return (
    <>
      {mode !== "change" && (
        <PlantBrand to="/login" className="public-page-brand" />
      )}
      <div className="password-page">
        <h1>
          {mode === "forgot"
            ? "Reset your password"
            : mode === "reset"
              ? "Choose a new password"
              : "Change password"}
        </h1>
        <p className="muted">
          {mode === "forgot"
            ? "We’ll email a reset link if an active account matches."
            : "Use at least 12 characters, uppercase, lowercase, a number and a symbol."}
        </p>
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            const values = Object.fromEntries(new FormData(e.currentTarget));
            setBusy(true);
            setError("");
            try {
              const result = await api.post(
                `/auth/${mode === "forgot" ? "forgot-password" : mode === "reset" ? "reset-password" : "change-password"}`,
                mode === "reset" ? { ...values, token } : values,
              );
              setMessage(result.data.message);
              if (mode === "change") {
                try {
                  sessionStorage.setItem("kpa-password-changed", "1");
                } catch {
                  // The sign-in page simply shows no confirmation.
                }
                auth.clear();
              }
            } catch (e) {
              setError(errorMessage(e));
            } finally {
              setBusy(false);
            }
          }}
        >
          {mode === "change" && auth.user?.must_change_password && (
            <Alert severity="info">
              Your first password is your SAIL Personal Number. Set your own
              password to start using the system.
            </Alert>
          )}
          {error && <Alert severity="error">{error}</Alert>}
          {message && <Alert severity="success">{message}</Alert>}
          {mode === "forgot" ? (
            <TextField name="email" type="email" label="Email" required />
          ) : (
            <>
              {mode === "change" && (
                <PasswordField
                  name="current_password"
                  label="Current password"
                  required
                  autoComplete="current-password"
                />
              )}
              <PasswordField
                name="password"
                label="New password"
                required
                autoComplete="new-password"
                value={newPassword}
                onChange={setNewPassword}
                showRules
                slotProps={{ htmlInput: { maxLength: 256 } }}
              />
            </>
          )}
          <Button variant="contained" type="submit" disabled={busy || (mode !== "forgot" && !passwordValid(newPassword))}>
            Continue
          </Button>
          <Link to="/login">Back to sign in</Link>
        </form>
      </div>
    </>
  );
}
