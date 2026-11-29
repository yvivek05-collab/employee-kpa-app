import { useEffect, useState, type CSSProperties } from "react";
import { useNavigate } from "react-router-dom";
import { Alert, Button, Checkbox, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton, InputAdornment, TextField, Tooltip } from "@mui/material";
import { ArrowRight, BarChart3, ClipboardCheck, Eye, EyeOff, KeyRound, LockKeyhole, RefreshCw, Rocket, Settings, ShieldCheck, UserRound } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { api, errorMessage, get, setToken } from "../../api/client";
import { useBranding, rememberCompany, rememberedCompany, logoOf } from "../../context/branding";
import { AppFooter } from "../../components/AppFooter";
import "./signin.css";

const LOGIN_KEY = "kpa-remember-login";
const recall = () => { try { return localStorage.getItem(LOGIN_KEY) || ""; } catch { return ""; } };
const store = (value: string) => { try { if (value) localStorage.setItem(LOGIN_KEY, value); else localStorage.removeItem(LOGIN_KEY); } catch { /* storage refused */ } };
const status = (e: unknown) => (e as { response?: { status?: number } })?.response?.status;

/** Two-panel sign-in: the company's own experience on the left, secure sign-in on the right. */
export function LoginPage() {
  const auth = useAuth(), navigate = useNavigate(), brand = useBranding();
  const [identifier, setIdentifier] = useState(recall), [password, setPassword] = useState(""), [show, setShow] = useState(false);
  const [remember, setRemember] = useState(!!recall()), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const [company, setCompany] = useState(rememberedCompany), [needCompany, setNeedCompany] = useState(false);
  const [captcha, setCaptcha] = useState<{ token: string; image: string } | null>(null), [answer, setAnswer] = useState("");
  const [mode, setMode] = useState<"password" | "otp">("password"), [otpSent, setOtpSent] = useState(false), [code, setCode] = useState("");
  const [forgot, setForgot] = useState(false), [notice, setNotice] = useState("");
  const [passwordChanged] = useState(() => { try { const f = sessionStorage.getItem("kpa-password-changed"); sessionStorage.removeItem("kpa-password-changed"); return !!f; } catch { return false; } });
  useEffect(() => { if (brand.company_code && !rememberedCompany()) setCompany(""); }, [brand.company_code]);
  const loadCaptcha = async () => { setAnswer(""); setCaptcha(await get<{ token: string; image: string }>("/auth/captcha")); };
  const companyCode = (needCompany ? company : rememberedCompany()).trim() || undefined;
  const finish = async (token: string) => {
    store(remember ? identifier.trim() : "");
    if (companyCode) rememberCompany(companyCode);
    setToken(token);
    await auth.refreshUser();
    navigate("/home");
  };
  const handleError = async (e: unknown) => {
    const code = status(e);
    if (code === 409) setNeedCompany(true);
    if (code === 428 || code === 400 || (code === 401 && /security check/i.test(errorMessage(e)))) await loadCaptcha().catch(() => undefined);
    setError(errorMessage(e));
  };
  const signIn = async () => {
    setBusy(true); setError(""); setNotice("");
    try {
      const r = await api.post("/auth/login", {
        identifier: identifier.trim(), password, company: companyCode,
        ...(captcha ? { captcha_token: captcha.token, captcha_answer: answer.trim() } : {}),
      });
      setCaptcha(null);
      await finish(r.data.data.access_token);
    } catch (e) { setPassword(""); await handleError(e); } finally { setBusy(false); }
  };
  const sendOtp = async () => {
    setBusy(true); setError(""); setNotice("");
    try { const r = await api.post("/auth/otp/request", { identifier: identifier.trim(), company: companyCode }); setOtpSent(true); setNotice(r.data.message); }
    catch (e) { await handleError(e); } finally { setBusy(false); }
  };
  const verifyOtp = async () => {
    setBusy(true); setError("");
    try { const r = await api.post("/auth/otp/verify", { identifier: identifier.trim(), code: code.trim(), company: companyCode }); await finish(r.data.data.access_token); }
    catch (e) { await handleError(e); } finally { setBusy(false); }
  };
  const panelStyle = {
    "--login-primary": brand.primary_color || "#1b4f9c",
    "--login-accent": brand.accent_color || "#0f2a4a",
    "--login-image": `url("${brand.login_image_url || "/branding/signin-industrial.png"}")`,
  } as CSSProperties;
  const heading = brand.welcome_heading || (brand.legacy_default_logo !== false ? "Welcome to Sutradhar PM" : `Welcome to ${brand.organization_name}`);
  const statement = brand.welcome_message || "Monitor projects from registration to commissioning, and manage performance and appraisals, in one secure platform.";
  const canSubmit = identifier.trim() && (mode === "password" ? password : otpSent ? /^\d{6}$/.test(code.trim()) : true) && (!captcha || answer.trim().length >= 4) && (!needCompany || company.trim());
  return (
    <div className="signin">
      <aside className="signin-brand" style={panelStyle}>
        <div className="signin-brand-scene" aria-hidden="true" />
        <div className="signin-brand-logo">
          {logoOf(brand) ? <img src={logoOf(brand)!} alt={`${brand.short_name} logo`} /> : <span className="signin-brand-initials">{brand.short_name}</span>}
          <div className="signin-brand-identity"><strong>{brand.legacy_default_logo !== false ? "Steel Authority of India Limited" : brand.short_name}</strong><span>{brand.organization_name}</span></div>
        </div>
        <div className="signin-brand-text">
          <span className="signin-product">{brand.application_name}</span>
          <h1>{heading}</h1>
          <p>{statement}</p>
          <div className="signin-brand-steps" aria-label="Plan, monitor, control and deliver">
            <span><ClipboardCheck size={21} />Plan</span><span><BarChart3 size={21} />Monitor</span><span><Settings size={21} />Control</span><span><Rocket size={21} />Deliver</span>
          </div>
        </div>
        <span className="signin-brand-org">{brand.organization_name}</span>
      </aside>
      <main className="signin-panel">
        <div className="signin-card">
          <h2>Sign in</h2>
          <p className="muted">Use your Employee ID{brand.legacy_default_logo !== false ? " (SAIL Personal Number)" : ""} or email.</p>
          <form onSubmit={(e) => { e.preventDefault(); if (!canSubmit || busy) return; void (mode === "password" ? signIn() : otpSent ? verifyOtp() : sendOtp()); }}>
            {passwordChanged && !error && <Alert severity="success">Password changed. Sign in with your new password.</Alert>}
            {error && <Alert severity="error">{error}</Alert>}
            {notice && !error && <Alert severity="info">{notice}</Alert>}
            {needCompany && <TextField label="Company Code" value={company} onChange={(e) => setCompany(e.target.value.toUpperCase())} required
              helperText="Your login ID is used in more than one company. Ask your administrator for your Company Code." slotProps={{ htmlInput: { maxLength: 30 } }} />}
            <TextField label="Employee ID or Email" value={identifier} onChange={(e) => setIdentifier(e.target.value)} autoComplete="username" autoFocus={!identifier} required slotProps={{ input: { startAdornment: <InputAdornment position="start"><UserRound size={19} /></InputAdornment> } }} />
            {mode === "password" ? (
              <TextField label="Password" type={show ? "text" : "password"} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" autoFocus={!!identifier} required
                helperText={`First-time password: your ${brand.legacy_default_logo !== false ? "SAIL Personal Number" : "Employee ID"}.`}
                slotProps={{ input: { startAdornment: <InputAdornment position="start"><LockKeyhole size={19} /></InputAdornment>, endAdornment: <InputAdornment position="end"><IconButton aria-label={show ? "Hide password" : "Show password"} aria-pressed={show} onMouseDown={(e) => e.preventDefault()} onClick={() => setShow((v) => !v)} edge="end">{show ? <EyeOff size={20} /> : <Eye size={20} />}</IconButton></InputAdornment> } }} />
            ) : otpSent ? (
              <TextField label="6-digit code from your email" value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))} inputMode="numeric" autoComplete="one-time-code" required />
            ) : null}
            {captcha && (
              <div className="signin-captcha">
                <img src={captcha.image} alt="Security check: type the characters shown" />
                <Tooltip title="New image"><IconButton aria-label="Load a new security image" onClick={() => void loadCaptcha()}><RefreshCw size={18} /></IconButton></Tooltip>
                <TextField label="Type the characters" value={answer} onChange={(e) => setAnswer(e.target.value.toUpperCase())} slotProps={{ htmlInput: { maxLength: 8, autoCapitalize: "characters" } }} required />
              </div>
            )}
            <div className="signin-row">
              <FormControlLabel control={<Checkbox size="small" checked={remember} onChange={(_, v) => setRemember(v)} />} label="Remember me" />
              <Button size="small" onClick={() => setForgot(true)}>Forgot password?</Button>
            </div>
            <Button type="submit" variant="contained" size="large" disabled={busy || !canSubmit}
              endIcon={busy ? <CircularProgress size={16} /> : <ArrowRight size={18} />}>
              {mode === "password" ? "Sign in" : otpSent ? "Verify code and sign in" : "Email me a sign-in code"}
            </Button>
            {brand.otp_available && (
              <Button startIcon={<KeyRound size={16} />} onClick={() => { setMode(mode === "password" ? "otp" : "password"); setOtpSent(false); setCode(""); setError(""); setNotice(""); }}>
                {mode === "password" ? "Sign in with a one-time code (OTP)" : "Sign in with password"}
              </Button>
            )}
          </form>
          <p className="signin-secure"><ShieldCheck size={15} /> Accounts lock for 15 minutes after repeated failed attempts. A security check is added after three.</p>
          {needCompany || !rememberedCompany() ? null : (
            <p className="signin-company">Company: <strong>{rememberedCompany()}</strong> · <Button size="small" onClick={() => { rememberCompany(null); window.location.assign("/login"); }}>Not your company?</Button></p>
          )}
        </div>
        <AppFooter brand={brand} compact />
      </main>
      <Dialog open={forgot} onClose={() => setForgot(false)} maxWidth="xs" fullWidth>
        <DialogTitle>Forgot password</DialogTitle>
        <DialogContent>
          {brand.password_reset_email
            ? <ForgotByEmail />
            : <p>Ask your Company Admin to reset your password. It will be reset to your SAIL Personal Number, and you will choose a new one at your next sign-in.{brand.support_email ? <> Support: <a href={`mailto:${brand.support_email}`}>{brand.support_email}</a></> : null}{brand.helpdesk ? <> · Helpdesk: {brand.helpdesk}</> : null}</p>}
        </DialogContent>
        <DialogActions><Button onClick={() => setForgot(false)}>Close</Button></DialogActions>
      </Dialog>
    </div>
  );
}

function ForgotByEmail() {
  const [email, setEmail] = useState(""), [message, setMessage] = useState(""), [busy, setBusy] = useState(false);
  return <>
    {message && <Alert severity="info" sx={{ mb: 2 }}>{message}</Alert>}
    <TextField label="Your email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
    <Button sx={{ mt: 2 }} variant="contained" disabled={busy || !email.includes("@")} onClick={async () => {
      setBusy(true);
      try { const r = await api.post("/auth/forgot-password", { email }); setMessage(r.data.message); } catch (e) { setMessage(errorMessage(e)); } finally { setBusy(false); }
    }}>Send reset link</Button>
  </>;
}
