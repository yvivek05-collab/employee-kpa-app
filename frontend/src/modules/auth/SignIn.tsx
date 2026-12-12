import { useEffect, useState, type CSSProperties } from "react";
import { useNavigate } from "react-router-dom";
import { Alert, Button, Checkbox, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton, InputAdornment, TextField, Tooltip } from "@mui/material";
import { ArrowRight, BarChart3, ClipboardCheck, Eye, EyeOff, KeyRound, LockKeyhole, RefreshCw, Rocket, Settings, UserRound } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { api, errorMessage, get, setToken } from "../../api/client";
import { useBranding, rememberCompany, rememberedCompany, logoOf } from "../../context/branding";
import "./signin.css";

const LOGIN_KEY = "kpa-remember-login";
const recall = () => { try { return localStorage.getItem(LOGIN_KEY) || ""; } catch { return ""; } };
const store = (value: string) => { try { if (value) localStorage.setItem(LOGIN_KEY, value); else localStorage.removeItem(LOGIN_KEY); } catch { /* storage refused */ } };
const status = (e: unknown) => (e as { response?: { status?: number } })?.response?.status;

/** Two-panel sign-in: the company's own experience on the left, secure sign-in on the right. */
export function LoginPage() {
  const auth = useAuth(), navigate = useNavigate(), brand = useBranding();
  const [identifier, setIdentifier] = useState(recall), [password, setPassword] = useState(""), [show, setShow] = useState(false);
  const tvLogin = identifier.trim().toLowerCase() === "tv";
  const [remember, setRemember] = useState(!!recall()), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const [company, setCompany] = useState(rememberedCompany), [needCompany, setNeedCompany] = useState(false);
  const [captcha, setCaptcha] = useState<{ token: string; image: string } | null>(null), [answer, setAnswer] = useState("");
  const [captchaLoading, setCaptchaLoading] = useState(true), [captchaError, setCaptchaError] = useState(false);
  const [mode, setMode] = useState<"password" | "otp">("password"), [otpSent, setOtpSent] = useState(false), [code, setCode] = useState("");
  const [forgot, setForgot] = useState(false), [notice, setNotice] = useState("");
  const [passwordChanged] = useState(() => { try { const f = sessionStorage.getItem("kpa-password-changed"); sessionStorage.removeItem("kpa-password-changed"); return !!f; } catch { return false; } });
  useEffect(() => { if (brand.company_code && !rememberedCompany()) setCompany(""); }, [brand.company_code]);
  const loadCaptcha = async () => {
    setAnswer(""); setCaptcha(null); setCaptchaLoading(true); setCaptchaError(false);
    try { setCaptcha(await get<{ token: string; image: string }>("/auth/captcha")); }
    catch { setCaptchaError(true); }
    finally { setCaptchaLoading(false); }
  };
  useEffect(() => {
    let active = true;
    get<{ token: string; image: string }>("/auth/captcha")
      .then(value => { if (active) setCaptcha(value); })
      .catch(() => { if (active) setCaptchaError(true); })
      .finally(() => { if (active) setCaptchaLoading(false); });
    return () => { active = false; };
  }, []);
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
    setError(errorMessage(e));
  };
  const signIn = async () => {
    setBusy(true); setError(""); setNotice("");
    try {
      const r = await api.post("/auth/login", {
        identifier: identifier.trim(), password, company: companyCode,
        ...(!tvLogin && captcha ? { captcha_token: captcha.token, captcha_answer: answer.trim() } : {}),
      });
      setCaptcha(null);
      await finish(r.data.data.access_token);
    } catch (e) { setPassword(""); await handleError(e); await loadCaptcha(); } finally { setBusy(false); }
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
    "--login-image": `url("${brand.login_image_url || "/branding/appraisal-login-industrial.webp"}")`,
  } as CSSProperties;
  const statement = "Monitor projects from formulation to commissioning, and manage performance and appraisals, in one secure platform.";
  const canSubmit = identifier.trim() && (mode === "password" ? password && (tvLogin || (captcha && answer.trim().length >= 4)) : otpSent ? /^\d{6}$/.test(code.trim()) : true) && (!needCompany || company.trim());
  return (
    <div className="signin">
      <aside className="signin-brand" style={panelStyle}>
        <div className="signin-brand-scene" aria-hidden="true">
          {!brand.login_image_url && <div className="signin-glass-board"><BarChart3 size={42}/><div><strong>Sutradhar <em>PM</em></strong><span>Project Management Platform</span></div></div>}
        </div>
        <svg className="signin-decoration" viewBox="0 0 1000 864" preserveAspectRatio="none" aria-hidden="true">
          <defs><clipPath id="signin-brand-clip" clipPathUnits="objectBoundingBox"><path d="M0 0 H1 C.85 .12 .88 .30 .92 .5 C.96 .7 .95 .87 .92 1 H0 Z" /></clipPath></defs>
          <path d="M1000 0 C850 104 880 259 920 432 C960 605 950 752 920 864" fill="none" stroke="#ffb338" strokeWidth="8" vectorEffect="non-scaling-stroke" />
          <path d="M0 710 C160 830 370 866 590 864 L0 864 Z" fill="#0067ca"/><path d="M0 720 C170 835 355 865 560 864" fill="none" stroke="#ffb137" strokeWidth="6"/><path d="M0 745 C150 835 315 861 485 864" fill="none" stroke="#19c3ff" strokeWidth="6"/>
        </svg>
        <div className="signin-brand-logo">
          {logoOf(brand) ? <img src={logoOf(brand)!} alt={`${brand.short_name} logo`} /> : <span className="signin-brand-initials">{brand.short_name}</span>}
          <div className="signin-brand-identity">{brand.legacy_default_logo !== false && <strong lang="hi">स्टील अथॉरिटी ऑफ इंडिया लिमिटेड</strong>}<strong>{brand.legacy_default_logo !== false ? "Steel Authority of India Limited" : brand.organization_name}</strong></div>
          <span className="signin-plant-name">{brand.organization_name}</span>
        </div>
        <div className="signin-brand-text">
          <span className="signin-product">INTEGRATED PROJECT MANAGEMENT &amp; PERFORMANCE</span>
          <div className="signin-welcome"><BarChart3 size={72} strokeWidth={2.7} aria-hidden="true" /><h1><span>Welcome to</span><strong>Sutradhar <em>PM</em></strong></h1></div>
          <p>{statement}</p>
          <div className="signin-brand-steps" aria-label="Application features">
            <span><ClipboardCheck size={24} />Plan</span><span><BarChart3 size={24} />Monitor</span><span><Settings size={24} />Control</span><span><Rocket size={24} />Deliver</span>
          </div>
        </div>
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
                slotProps={{ input: { startAdornment: <InputAdornment position="start"><LockKeyhole size={19} /></InputAdornment>, endAdornment: <InputAdornment position="end"><IconButton aria-label={show ? "Hide password" : "Show password"} aria-pressed={show} onMouseDown={(e) => e.preventDefault()} onClick={() => setShow((v) => !v)} edge="end">{show ? <EyeOff size={20} /> : <Eye size={20} />}</IconButton></InputAdornment> } }} />
            ) : otpSent ? (
              <TextField label="6-digit code from your email" value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))} inputMode="numeric" autoComplete="one-time-code" required />
            ) : null}
            {mode === "password" && !tvLogin && <div className="signin-captcha">
              {captcha ? <img src={captcha.image} alt="Security check: type the characters shown" /> : <span className="signin-captcha-status">{captchaLoading ? "Loading security check…" : "Security check unavailable"}</span>}
              <Tooltip title="New image"><span><IconButton aria-label="Load a new security image" disabled={captchaLoading} onClick={() => void loadCaptcha()}><RefreshCw size={18} /></IconButton></span></Tooltip>
              <TextField label="Security code" value={answer} onChange={(e) => setAnswer(e.target.value.toUpperCase())} slotProps={{ htmlInput: { maxLength: 8, autoCapitalize: "characters" } }} disabled={!captcha} required />
              {captchaError && <span className="signin-captcha-help">Could not load the security check. Select refresh to try again.</span>}
            </div>}
            <div className="signin-row">
              <FormControlLabel control={<Checkbox size="small" checked={remember} onChange={(_, v) => setRemember(v)} />} label="Remember me" />
              <Button size="small" onClick={() => setForgot(true)}>Forgot password?</Button>
            </div>
            <Button type="submit" variant="contained" size="large" disabled={busy || !canSubmit}
              endIcon={busy ? <CircularProgress size={16} /> : <ArrowRight size={18} />}>
              {mode === "password" ? "Sign in" : otpSent ? "Verify code and sign in" : "Email me a sign-in code"}
            </Button>
            {brand.otp_available && <>
              <div className="signin-divider"><span>or</span></div>
              <Button startIcon={<KeyRound size={16} />} onClick={() => { setMode(mode === "password" ? "otp" : "password"); setOtpSent(false); setCode(""); setError(""); setNotice(""); }}>
                {mode === "password" ? "Sign in with a one-time code (OTP)" : "Sign in with password"}
              </Button>
            </>}
          </form>
          {needCompany || !rememberedCompany() ? null : (
            <p className="signin-company">Company: <strong>{rememberedCompany()}</strong> · <Button size="small" onClick={() => { rememberCompany(null); window.location.assign("/login"); }}>Not your company?</Button></p>
          )}
        </div>
        <div className="signin-version">Version : {__APP_VERSION__.replace(" · ", "  |  ")}</div>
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
