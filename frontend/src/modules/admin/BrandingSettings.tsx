import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, InputAdornment, LinearProgress, MenuItem, Switch, FormControlLabel, TextField } from "@mui/material";
import { Eye, EyeOff, ImageUp, ShieldCheck, Trash2 } from "lucide-react";
import { api, get, errorMessage } from "../../api/client";
import { DEFAULT_LOGO, type Branding } from "../../context/branding";
import { useAuth } from "../../context/AuthContext";

type Supers = {
  accounts: { id: string; login: string; name: string; active: boolean; you: boolean; owner: boolean }[];
};
type Notice = { ok: boolean; text: string } | null;
type Settings = Branding & {
  hide_powered_by: boolean; approval_required: boolean; plan: string; white_label_allowed: boolean;
  pending: { id: string; submitted_at: string } | null;
  last_decision: { status: string; decided_at: string; remarks: string | null } | null;
};
const TEXT = ["organization_name", "short_name", "application_name", "primary_color", "accent_color", "welcome_heading",
  "welcome_message", "support_email", "helpdesk", "privacy_url", "terms_url", "powered_by_placement"] as const;
type Form = Record<(typeof TEXT)[number], string> & { hide_powered_by: boolean };
const IMAGES = [
  { key: "logo", label: "Company logo", accept: "image/png,image/jpeg,image/webp", max: 1024, hint: "PNG, JPG or WEBP up to 1 MB; about 400 × 300 px." },
  { key: "favicon", label: "Favicon (browser tab icon)", accept: "image/png,image/x-icon,.ico", max: 256, hint: "PNG or ICO up to 256 KB; square, e.g. 64 × 64 px." },
  { key: "login_image", label: "Sign-in background / banner", accept: "image/png,image/jpeg,image/webp", max: 3072, hint: "PNG, JPG or WEBP up to 3 MB; wide, e.g. 1600 × 1000 px." },
] as const;
type ImageKey = (typeof IMAGES)[number]["key"];
const read = (file: File) => new Promise<string>((resolve, reject) => { const r = new FileReader(); r.onload = () => resolve(String(r.result)); r.onerror = reject; r.readAsDataURL(file); });

/** Company branding form. url = "/branding" (own company) or the portal's company URL. */
export function BrandingForm({ url, ownCompany = true }: { url: string; ownCompany?: boolean }) {
  const cache = useQueryClient();
  const settingsUrl = ownCompany ? "/branding/settings" : url;
  const query = useQuery({ queryKey: ["branding-settings", settingsUrl], queryFn: () => get<Settings>(settingsUrl) });
  const s = query.data;
  const [form, setForm] = useState<Form | null>(null), [images, setImages] = useState<Partial<Record<ImageKey, string>>>({});
  const [busy, setBusy] = useState(false), [notice, setNotice] = useState<Notice>(null);
  useEffect(() => {
    if (!s) return;
    setForm({ ...Object.fromEntries(TEXT.map((k) => [k, String(s[k as keyof Settings] ?? "")])), hide_powered_by: s.hide_powered_by } as Form);
    setImages({});
  }, [s]);
  if (query.isLoading || !form) return <LinearProgress />;
  if (query.error) return <Alert severity="error">{errorMessage(query.error)}</Alert>;
  const set = (key: keyof Form, value: string | boolean) => setForm({ ...form, [key]: value } as Form);
  const current = (key: ImageKey) => images[key] === "" ? null : images[key] || (s ? (key === "logo" ? s.logo_url : key === "favicon" ? s.favicon_url : s.login_image_url) : null);
  const problems = [
    ["organization_name", "short_name", "application_name"].some((k) => form[k as keyof Form].toString().trim().length < 2) && "Organisation, short and product names need at least 2 characters.",
    ["primary_color", "accent_color"].some((k) => form[k as keyof Form] && !/^#[0-9a-f]{6}$/i.test(String(form[k as keyof Form]))) && "Colours must look like #1B4F9C.",
    ["privacy_url", "terms_url"].some((k) => form[k as keyof Form] && !/^https?:\/\//.test(String(form[k as keyof Form]))) && "Links must start with http:// or https://.",
    form.support_email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(form.support_email) && "Enter a valid support email.",
  ].filter(Boolean) as string[];
  const save = async () => {
    setBusy(true); setNotice(null);
    try {
      const body: Record<string, unknown> = { ...Object.fromEntries(TEXT.map((k) => [k, form[k]?.toString().trim() || null])), hide_powered_by: form.hide_powered_by, ...images };
      const r = await api.put(url, body);
      setNotice(r.data.data.status === "pending"
        ? { ok: true, text: "Submitted to the platform administrator for approval. The current branding stays live until it is approved." }
        : { ok: true, text: "Branding saved. Everyone sees it on their next page load." });
      await cache.invalidateQueries({ queryKey: ["branding-settings"] });
      await cache.invalidateQueries({ queryKey: ["branding"] });
    } catch (e) { setNotice({ ok: false, text: errorMessage(e) }); } finally { setBusy(false); }
  };
  const withdraw = async () => {
    setBusy(true);
    try { await api.delete("/branding/request"); setNotice({ ok: true, text: "Request withdrawn." }); await cache.invalidateQueries({ queryKey: ["branding-settings"] }); }
    catch (e) { setNotice({ ok: false, text: errorMessage(e) }); } finally { setBusy(false); }
  };
  const field = (key: keyof Form, label: string, helper?: string, extra: object = {}) =>
    <TextField label={label} value={String(form[key] ?? "")} onChange={(e) => set(key, e.target.value)} helperText={helper} {...extra} />;
  const color = (key: "primary_color" | "accent_color", label: string) => (
    <div className="branding-color">
      <input type="color" aria-label={label} value={/^#[0-9a-f]{6}$/i.test(form[key]) ? form[key] : key === "primary_color" ? "#1b4f9c" : "#0f2a4a"} onChange={(e) => set(key, e.target.value)} />
      <TextField label={label} value={form[key]} onChange={(e) => set(key, e.target.value)} placeholder={key === "primary_color" ? "#1B4F9C" : "#0F2A4A"} helperText="Leave empty for the default" />
    </div>
  );
  const previewBg = current("login_image");
  return (
    <div className="branding-form">
      {s?.approval_required && ownCompany && <Alert severity="info">Approval mode is on: your changes go to the platform administrator (SutradharPM) and become live once approved.</Alert>}
      {s?.pending && <Alert severity="warning" action={ownCompany ? <Button color="inherit" size="small" disabled={busy} onClick={withdraw}>Withdraw</Button> : undefined}>
        A branding change submitted on {new Date(s.pending.submitted_at).toLocaleString("en-IN")} is waiting for approval.</Alert>}
      {s?.last_decision && !s.pending && <Alert severity={s.last_decision.status === "Approved" ? "success" : "error"}>
        Last request {s.last_decision.status.toLowerCase()} on {new Date(s.last_decision.decided_at).toLocaleString("en-IN")}{s.last_decision.remarks ? `: ${s.last_decision.remarks}` : "."}</Alert>}
      {notice && <Alert severity={notice.ok ? "success" : "error"} onClose={() => setNotice(null)}>{notice.text}</Alert>}
      <div className="branding-layout">
        <div className="branding-fields">
          <h3>Names</h3>
          <div className="form-grid">
            {field("organization_name", "Company name", "Shown beside the logo")}
            {field("short_name", "Short name", "Browser tab and footer, e.g. SAIL RSP")}
            {field("application_name", "Product display name", "e.g. ABC Performance Management System")}
          </div>
          <h3>Sign-in page</h3>
          <div className="form-grid">
            {field("welcome_heading", "Welcome heading", "e.g. Welcome to ABC Performance Management Portal", { inputProps: { maxLength: 160 } })}
            {field("welcome_message", "Welcome message", "One short sentence under the heading", { inputProps: { maxLength: 400 }, multiline: true, minRows: 2 })}
          </div>
          <h3>Colours</h3>
          <div className="form-grid">{color("primary_color", "Primary colour")}{color("accent_color", "Accent colour")}</div>
          <h3>Images</h3>
          {IMAGES.map((img) => (
            <div className="branding-image" key={img.key}>
              <div className="branding-image-preview">{current(img.key) ? <img src={current(img.key)!} alt={img.label} /> : <span className="muted">{img.key === "logo" && s?.legacy_default_logo ? <img src={DEFAULT_LOGO} alt="Default logo" /> : "Not set"}</span>}</div>
              <div><strong>{img.label}</strong><br /><small className="muted">{img.hint}</small><br />
                <Button size="small" component="label" startIcon={<ImageUp size={16} />} disabled={busy}>Choose
                  <input hidden type="file" accept={img.accept} onChange={async (e) => {
                    const file = e.target.files?.[0]; e.target.value = "";
                    if (!file) return;
                    if (file.size > img.max * 1024) { setNotice({ ok: false, text: `${img.label} must be ${img.max >= 1024 ? img.max / 1024 + " MB" : img.max + " KB"} or smaller.` }); return; }
                    setImages({ ...images, [img.key]: await read(file) });
                  }} />
                </Button>
                {current(img.key) && <Button size="small" color="inherit" startIcon={<Trash2 size={16} />} disabled={busy} onClick={() => setImages({ ...images, [img.key]: "" })}>Remove</Button>}
              </div>
            </div>
          ))}
          <h3>Support links</h3>
          <div className="form-grid">
            {field("support_email", "Company support email")}
            {field("helpdesk", "Helpdesk phone or link", "e.g. 0661-2510000 or https://helpdesk.example.com")}
            {field("privacy_url", "Privacy policy link", "https://…")}
            {field("terms_url", "Terms and conditions link", "https://…")}
          </div>
          <h3>“Powered by” footer</h3>
          <p className="muted">Plan: <Chip size="small" label={s?.plan} /> {s?.plan === "Basic" ? "Basic shows the full “Powered by Sutradhar PM” footer." : s?.plan === "Standard" ? "Standard shows a smaller footer; choose where it sits." : s?.white_label_allowed ? "Premium with white-label: the footer can be removed." : "Premium: a smaller footer; removal needs white-label eligibility from the platform administrator."}</p>
          <div className="form-grid">
            <TextField select label="Placement" value={form.powered_by_placement || "center"} disabled={s?.plan === "Basic" || form.hide_powered_by} onChange={(e) => set("powered_by_placement", e.target.value)}>
              <MenuItem value="left">Left</MenuItem><MenuItem value="center">Centre</MenuItem><MenuItem value="right">Right</MenuItem>
            </TextField>
            <FormControlLabel control={<Switch checked={form.hide_powered_by} disabled={!s?.white_label_allowed} onChange={(_, v) => set("hide_powered_by", v)} />} label="Remove the Powered-by footer (white-label)" />
          </div>
          {problems.length > 0 && <Alert severity="warning" sx={{ mt: 2 }}>{problems.join(" ")}</Alert>}
          <div style={{ display: "flex", justifyContent: "flex-end", marginTop: 12 }}>
            <Button variant="contained" disabled={busy || problems.length > 0} onClick={save}>{s?.approval_required && ownCompany ? "Submit for approval" : "Save branding"}</Button>
          </div>
        </div>
        <aside className="branding-preview" aria-label="Sign-in preview">
          <small className="muted">Sign-in preview</small>
          <div className="branding-preview-panel" style={{ background: previewBg ? `linear-gradient(160deg, rgba(10,25,45,.78), rgba(10,25,45,.55)), url(${previewBg}) center/cover` : `linear-gradient(150deg, ${form.accent_color || "#0f2a4a"}, ${form.primary_color || "#1b4f9c"})` }}>
            <div className="branding-preview-logo">{current("logo") || s?.legacy_default_logo ? <img src={current("logo") || DEFAULT_LOGO} alt="" /> : <strong style={{ color: "#0f2a4a" }}>{form.short_name}</strong>}</div>
            <span>{form.application_name}</span>
            <strong>{form.welcome_heading || `Welcome to ${form.organization_name}`}</strong>
            <p>{form.welcome_message || "Monitor projects from registration to commissioning, and manage performance and appraisals, in one secure platform."}</p>
          </div>
          <button type="button" className="branding-preview-button" style={{ background: form.primary_color || "#1b4f9c" }}>Sign in</button>
        </aside>
      </div>
    </div>
  );
}

/** System Settings → Branding: the company's branding; Super Admin accounts for the Super Admin. */
export function BrandingSettings() {
  const superAdmin = !!useAuth().user?.super_admin;
  return (
    <>
      <div className="content-card">
        <h2 style={{ marginTop: 0 }}>Company branding</h2>
        <p className="muted" style={{ marginTop: 0 }}>Your company's logo, colours, sign-in page and support links. They appear on the sign-in page, the sidebar, the browser tab and the footer.</p>
        <BrandingForm url="/branding" />
      </div>
      {superAdmin && <SuperAdmins />}
    </>
  );
}
/** Super Admin accounts (managed only by a Super Admin). */
function SuperAdmins() {
  const cache = useQueryClient();
  const { data } = useQuery({ queryKey: ["super-admins"], queryFn: () => get<Supers>("/super-admins") });
  const [notice, setNotice] = useState<Notice>(null), [busy, setBusy] = useState(false);
  const [renaming, setRenaming] = useState<Supers["accounts"][number] | null>(null);
  const [newLogin, setNewLogin] = useState(""), [password, setPassword] = useState("");
  const closeRename = () => { setRenaming(null); setNewLogin(""); setPassword(""); };
  const rename = async () => {
    if (!renaming) return;
    setBusy(true);
    try {
      const r = await api.put<{ data: { login: string } }>(`/super-admins/${renaming.id}/login`, { login: newLogin.trim(), current_password: password });
      setNotice({ ok: true, text: renaming.you
        ? `Your login ID is now ${r.data.data.login}. Use it the next time you sign in.`
        : `${renaming.login} changed to ${r.data.data.login}. They were signed out and must sign in with the new login ID.` });
      closeRename();
      await cache.invalidateQueries({ queryKey: ["super-admins"] });
    } catch (e) {
      setNotice({ ok: false, text: errorMessage(e) });
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="content-card" style={{ maxWidth: 760, marginTop: 16 }}>
      <Dialog open={!!renaming} onClose={() => !busy && closeRename()} fullWidth maxWidth="xs">
        <DialogTitle>Change login ID{renaming ? ` — ${renaming.name}` : ""}</DialogTitle>
        <DialogContent>
          <p className="muted" style={{ marginTop: 0 }}>Current login ID: <strong>{renaming?.login}</strong>. The password does not change.</p>
          <div className="dialog-fields">
            <TextField label="New login ID" value={newLogin} onChange={(e) => setNewLogin(e.target.value)} autoComplete="off" autoFocus
              helperText="3–60 letters, digits, dot, dash, underscore or @ (not case-sensitive)" />
            <TextField label="Your password (to confirm)" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
          </div>
        </DialogContent>
        <DialogActions>
          <Button disabled={busy} onClick={closeRename}>Cancel</Button>
          <Button variant="contained" disabled={busy || newLogin.trim().length < 3 || !password} onClick={() => void rename()}>Change login ID</Button>
        </DialogActions>
      </Dialog>
      <h2 style={{ marginTop: 0 }}>Super Admins</h2>
      <p className="muted" style={{ marginTop: 0 }}>
        Super Admins are the software owner level: they can do anything in the
        portal. Administrators work at the software level below them and cannot
        see, change or reset Super Admin accounts. The built-in owner account
        cannot be removed, and only the owner can change the owner's login ID.
        Change your own password with Change password in the account menu.
      </p>
      {notice && <Alert severity={notice.ok ? "success" : "error"} sx={{ mb: 2 }}>{notice.text}</Alert>}
      <table className="preview-table" style={{ width: "100%", marginBottom: 16 }}>
        <thead><tr><th>Login</th><th>Name</th><th>Status</th><th></th></tr></thead>
        <tbody>
          {(data?.accounts || []).map((a) => (
            <tr key={a.id}>
              <td>{a.login}</td>
              <td>{a.name}{a.owner ? " · Software owner" : ""}{a.you ? " (you)" : ""}</td>
              <td>{a.active ? "Active" : "Removed"}</td>
              <td style={{ whiteSpace: "nowrap" }}>
                {a.active && (a.you || !a.owner) && (
                  <Button size="small" disabled={busy} onClick={() => { setNotice(null); setRenaming(a); }}>Change login ID</Button>
                )}
                {!a.you && !a.owner && a.active && (
                  <Button color="error" size="small" disabled={busy} onClick={async () => {
                    if (!window.confirm(`Remove Super Admin ${a.login}? Their account will be switched off.`)) return;
                    setBusy(true);
                    try {
                      await api.delete(`/super-admins/${a.id}`);
                      setNotice({ ok: true, text: `${a.login} removed.` });
                      await cache.invalidateQueries({ queryKey: ["super-admins"] });
                    } catch (e) {
                      setNotice({ ok: false, text: errorMessage(e) });
                    } finally {
                      setBusy(false);
                    }
                  }}>Remove</Button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <CreateSuperAdmin title="Add another Super Admin" onDone={() => cache.invalidateQueries({ queryKey: ["super-admins"] })} />
    </div>
  );
}

/** Login name, full name and password for a new Super Admin. */
export function CreateSuperAdmin({ title, onDone }: { title: string; onDone: () => void }) {
  const [login, setLogin] = useState(""), [name, setName] = useState(""), [password, setPassword] = useState(""),
    [show, setShow] = useState(false), [busy, setBusy] = useState(false), [notice, setNotice] = useState<Notice>(null);
  return (
    <>
      <h3 style={{ margin: "8px 0" }}>{title}</h3>
      {notice && <Alert severity={notice.ok ? "success" : "error"} sx={{ mb: 2 }}>{notice.text}</Alert>}
      <div className="dialog-fields">
        <TextField label="Login name" value={login} onChange={(e) => setLogin(e.target.value)} helperText="Used to sign in, e.g. Ayansh (not case-sensitive)" autoComplete="off" />
        <TextField label="Full name" value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" />
        <TextField
          label="Password"
          type={show ? "text" : "password"}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoComplete="new-password"
          helperText="12+ characters with uppercase, lowercase, a number and a symbol."
          slotProps={{ input: { endAdornment: (
            <InputAdornment position="end">
              <IconButton aria-label={show ? "Hide password" : "Show password"} onClick={() => setShow(!show)} edge="end">
                {show ? <EyeOff size={20} /> : <Eye size={20} />}
              </IconButton>
            </InputAdornment>
          ) } }}
        />
      </div>
      <Button sx={{ mt: 2 }} variant="contained" startIcon={<ShieldCheck size={18} />}
        disabled={busy || login.trim().length < 3 || name.trim().length < 2 || !password}
        onClick={async () => {
          setBusy(true);
          setNotice(null);
          try {
            await api.post("/super-admins", { login: login.trim(), full_name: name.trim(), password });
            setNotice({ ok: true, text: `Super Admin ${login.trim()} created. Sign in with that login name and password.` });
            setLogin(""); setName(""); setPassword("");
            onDone();
          } catch (e) {
            setNotice({ ok: false, text: errorMessage(e) });
          } finally {
            setBusy(false);
          }
        }}>
        Create Super Admin
      </Button>
    </>
  );
}

