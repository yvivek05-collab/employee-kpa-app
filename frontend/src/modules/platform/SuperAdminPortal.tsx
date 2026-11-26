import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton,
  InputAdornment, LinearProgress, MenuItem, Switch, Tab, Tabs, TextField, Tooltip,
} from "@mui/material";
import { Building2, KeyRound, Plus, Search, ShieldCheck, ShieldOff, Trash2, UserCheck, UserX, Bell, CalendarClock } from "lucide-react";
import { api, get, errorMessage } from "../../api/client";
import { PasswordField, passwordValid } from "../../components/PasswordField";
import { PLATFORM_NAME, PlatformMark } from "./platformBrand";
import { StorageDashboard, size, usageColor } from "./StorageDashboard";
import { BrandingForm } from "../admin/BrandingSettings";
import { BackupCenter } from "../admin/EvidenceBackup";
import { type SupportRow, supportColor, when } from "../admin/SupportAccess";
import { useAuth } from "../../context/AuthContext";
import { setToken } from "../../api/client";
import { download } from "../../api/download";
import "./platform.css";

type Company = {
  id: string; code: string; name: string; status: "Active" | "Suspended" | "Archived"; plan: string; timezone: string;
  subscription_start: string | null; subscription_end: string | null; renewal_status: string; grace_days: number;
  subscription_state: "active" | "grace" | "expired"; grace_ends: string | null;
  user_limit: number | null; active_users: number; users: number; storage_quota_mb: number | null; white_label: boolean;
  modules: Record<string, boolean>; admin_permissions: Record<string, boolean>; evidence_formats: string[]; branding_approval: boolean; version: number;
  backup_settings: { link_hours: number; retention_days: number; password_required: boolean };
};
type Catalog = { modules: Record<string, string>; admin_permissions: Record<string, string>; plans: string[]; evidence_formats: Record<string, { label: string; extensions: string[] }> };
type Admin = { id: string; full_name: string; login: string; active: boolean; must_change_password: boolean; employee_id: string | null; roles: string[] };
type Notice = { id: string; title: string; message: string; created_at: string };

const statusColor = (s: string) => (s === "Active" ? "success" : s === "Suspended" ? "warning" : "default") as "success" | "warning" | "default";
const subscriptionLabel = (c: Company) =>
  !c.subscription_end ? "No expiry" : c.subscription_state === "active" ? `Until ${c.subscription_end}` : c.subscription_state === "grace" ? `Grace until ${c.grace_ends}` : `Expired ${c.subscription_end}`;
const daysLeft = (d: string | null) => (d ? Math.ceil((new Date(d).getTime() - Date.now()) / 864e5) : null);
const gb = (mb: number | null) => (mb === null ? "" : String(Math.round((mb / 1024) * 100) / 100));

/** SutradharPM Super Admin Portal: every client company, its subscription, limits, modules,
 *  Company Admin controls and Company Admin accounts. Visible only to the platform Super Admin. */
export function SuperAdminPortal() {
  const cache = useQueryClient();
  const companies = useQuery({ queryKey: ["platform-companies"], queryFn: () => get<Company[]>("/platform/companies") });
  const catalog = useQuery({ queryKey: ["platform-catalog"], queryFn: () => get<Catalog>("/platform/catalog") });
  const notices = useQuery({ queryKey: ["platform-notices"], queryFn: () => get<Notice[]>("/platform/notifications") });
  const [search, setSearch] = useState(""), [statusFilter, setStatusFilter] = useState("all");
  const [creating, setCreating] = useState(false), [selected, setSelected] = useState<string | null>(null), [notice, setNotice] = useState("");
  const [view, setView] = useState<"companies" | "storage" | "support" | "audit" | "backups">("companies");
  const list = companies.data || [];
  const shown = list.filter(c => (statusFilter === "all" || c.status === statusFilter) && (!search.trim() || `${c.name} ${c.code}`.toLowerCase().includes(search.trim().toLowerCase())));
  const expiring = list.filter(c => { const d = daysLeft(c.subscription_end); return c.status === "Active" && d !== null && d <= 30; });
  const refresh = () => cache.invalidateQueries({ queryKey: ["platform-companies"] });
  return (
    <section className="platform-portal">
      <header className="platform-hero">
        <PlatformMark />
        <div><span className="eyebrow">{PLATFORM_NAME} · SUPER ADMIN PORTAL</span><h1>Client Companies</h1>
          <p className="muted">Companies, subscriptions, user limits, modules, Company Admin controls and Company Admin accounts.</p></div>
        <Button variant="contained" startIcon={<Plus size={18} />} onClick={() => setCreating(true)}>Add Company</Button>
      </header>
      <div className="platform-views">
        <Button variant={view === "companies" ? "contained" : "outlined"} onClick={() => setView("companies")}>Companies</Button>
        <Button variant={view === "storage" ? "contained" : "outlined"} onClick={() => setView("storage")}>Storage</Button>
        <Button variant={view === "support" ? "contained" : "outlined"} onClick={() => setView("support")}>Support access</Button>
        <Button variant={view === "audit" ? "contained" : "outlined"} onClick={() => setView("audit")}>Audit log</Button>
        <Button variant={view === "backups" ? "contained" : "outlined"} onClick={() => setView("backups")}>Evidence backup</Button>
      </div>
      {view === "storage" ? <StorageOverview /> : view === "backups" ? <PlatformBackups companies={list} /> :view === "support" ? <SupportConsole companies={list} /> : view === "audit" ? <PlatformAudit companies={list} /> : <>
      {notice && <Alert severity="success" onClose={() => setNotice("")} sx={{ mb: 2 }}>{notice}</Alert>}
      {companies.error && <Alert severity="error">{errorMessage(companies.error)}</Alert>}
      <div className="platform-stats">
        {[
          { label: "Companies", value: list.length, icon: <Building2 /> },
          { label: "Active", value: list.filter(c => c.status === "Active").length, icon: <ShieldCheck /> },
          { label: "Suspended / Archived", value: list.filter(c => c.status !== "Active").length, icon: <ShieldOff /> },
          { label: "Expiring in 30 days / in grace", value: expiring.length + list.filter(c => c.subscription_state !== "active").length, icon: <CalendarClock /> },
        ].map(s => <div className="platform-stat" key={s.label}><span>{s.icon}</span><div><small>{s.label}</small><strong>{s.value}</strong></div></div>)}
      </div>
      {!!notices.data?.length && (
        <section className="content-card platform-notices">
          <h3><Bell size={16} /> Notifications</h3>
          {notices.data.slice(0, 5).map(n => <p key={n.id}><strong>{n.title}</strong> · {n.message} <small className="muted">{new Date(n.created_at).toLocaleString("en-IN")}</small></p>)}
        </section>
      )}
      <section className="content-card">
        <div className="platform-toolbar">
          <TextField size="small" placeholder="Search company name or code…" value={search} onChange={e => setSearch(e.target.value)}
            slotProps={{ input: { startAdornment: <InputAdornment position="start"><Search size={16} /></InputAdornment> }, htmlInput: { "aria-label": "Search companies" } }} />
          <TextField size="small" select value={statusFilter} onChange={e => setStatusFilter(e.target.value)} aria-label="Status filter">
            <MenuItem value="all">All statuses</MenuItem><MenuItem value="Active">Active</MenuItem><MenuItem value="Suspended">Suspended</MenuItem><MenuItem value="Archived">Archived</MenuItem>
          </TextField>
        </div>
        {companies.isLoading && <LinearProgress />}
        <div className="table-scroll"><table className="preview-table platform-table"><thead><tr>
          <th>Company</th><th>Status</th><th>Plan</th><th>Subscription</th><th>Active users / limit</th><th>Modules</th><th>Action</th>
        </tr></thead><tbody>
          {shown.map(c => {
            const used = c.user_limit ? Math.min(100, (c.active_users / c.user_limit) * 100) : 0;
            const modulesOn = Object.values(c.modules).filter(Boolean).length;
            return <tr key={c.id}>
              <td><strong>{c.name}</strong><br /><small className="muted">{c.code}</small></td>
              <td><Chip size="small" color={statusColor(c.status)} label={c.status} /></td>
              <td>{c.plan}{c.white_label && <Chip size="small" variant="outlined" label="White-label" sx={{ ml: .5 }} />}</td>
              <td className={c.subscription_state !== "active" ? "platform-warn" : undefined}>{subscriptionLabel(c)}</td>
              <td style={{ minWidth: 150 }}>{c.active_users} / {c.user_limit ?? "Unlimited"}
                {c.user_limit !== null && <LinearProgress variant="determinate" value={used} color={used >= 100 ? "error" : used >= 80 ? "warning" : "primary"} />}</td>
              <td>{modulesOn} of {Object.keys(c.modules).length}</td>
              <td><Button size="small" variant="outlined" onClick={() => setSelected(c.id)}>Manage</Button></td>
            </tr>;
          })}
        </tbody></table></div>
        {!companies.isLoading && !shown.length && <p className="muted">No companies match.</p>}
      </section>
      </>}
      {creating && catalog.data && <CreateCompany catalog={catalog.data} onClose={() => setCreating(false)} onCreated={async (c) => { setCreating(false); setNotice(`Company ${c.name} (${c.code}) created. Add its Company Admin next.`); await refresh(); setSelected(c.id); }} />}
      {selected && catalog.data && <CompanyDialog id={selected} catalog={catalog.data} onClose={() => setSelected(null)} onChanged={refresh} />}
    </section>
  );
}

function SubscriptionFields({ value, set }: { value: Record<string, string>; set: (k: string, v: string) => void }) {
  return <>
    <TextField select label="Plan" value={value.plan} onChange={e => set("plan", e.target.value)} helperText="Basic shows the full Powered-by footer; Premium may be white-labelled.">
      {["Basic", "Standard", "Premium"].map(p => <MenuItem key={p} value={p}>{p}</MenuItem>)}
    </TextField>
    <TextField type="date" label="Subscription start" value={value.subscription_start} onChange={e => set("subscription_start", e.target.value)} slotProps={{ inputLabel: { shrink: true } }} />
    <TextField type="date" label="Subscription expiry" value={value.subscription_end} onChange={e => set("subscription_end", e.target.value)} slotProps={{ inputLabel: { shrink: true } }} helperText="Blank = no expiry" />
    <TextField select label="Renewal status" value={value.renewal_status} onChange={e => set("renewal_status", e.target.value)}>
      {["Auto", "Manual", "Not renewing"].map(p => <MenuItem key={p} value={p}>{p}</MenuItem>)}
    </TextField>
    <TextField type="number" label="Grace period (days)" value={value.grace_days} onChange={e => set("grace_days", e.target.value)} slotProps={{ htmlInput: { min: 0, max: 365 } }} helperText="Sign-in continues this many days after expiry" />
    <TextField type="number" label="Maximum active users" value={value.user_limit} onChange={e => set("user_limit", e.target.value)} slotProps={{ htmlInput: { min: 0 } }} helperText="Blank = unlimited" />
    <TextField type="number" label="Storage quota (GB)" value={value.storage_gb} onChange={e => set("storage_gb", e.target.value)} slotProps={{ htmlInput: { min: 0, step: "0.5" } }} helperText="Blank = unlimited. Enforced from the storage phase." />
  </>;
}

const subscriptionPayload = (v: Record<string, string>) => ({
  plan: v.plan, subscription_start: v.subscription_start || null, subscription_end: v.subscription_end || null,
  renewal_status: v.renewal_status, grace_days: Number(v.grace_days || 0),
  user_limit: v.user_limit === "" ? null : Number(v.user_limit),
  storage_quota_mb: v.storage_gb === "" ? null : Math.round(Number(v.storage_gb) * 1024),
});

function CreateCompany({ catalog, onClose, onCreated }: { catalog: Catalog; onClose: () => void; onCreated: (c: Company) => void }) {
  const [v, setV] = useState<Record<string, string>>({ code: "", name: "", timezone: "Asia/Kolkata", plan: "Basic", subscription_start: new Date().toLocaleDateString("en-CA"), subscription_end: "", renewal_status: "Manual", grace_days: "15", user_limit: "", storage_gb: "5" });
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  const set = (k: string, val: string) => setV(o => ({ ...o, [k]: val }));
  void catalog;
  const save = async () => {
    setBusy(true); setError("");
    try { const r = await api.post("/platform/companies", { code: v.code.trim(), name: v.name.trim(), timezone: v.timezone, ...subscriptionPayload(v) }); onCreated(r.data.data); }
    catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
  return <Dialog open onClose={() => !busy && onClose()} fullWidth maxWidth="md">
    <DialogTitle>Add Company</DialogTitle>
    <DialogContent>
      {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
      <div className="form-grid" style={{ paddingTop: 8 }}>
        <TextField required label="Company code" value={v.code} onChange={e => set("code", e.target.value.toUpperCase())} slotProps={{ htmlInput: { maxLength: 30 } }} helperText="Letters, numbers, - or _. Used as the Company Code at sign-in." />
        <TextField required label="Company name" value={v.name} onChange={e => set("name", e.target.value)} slotProps={{ htmlInput: { maxLength: 160 } }} />
        <TextField label="Timezone" value={v.timezone} onChange={e => set("timezone", e.target.value)} helperText="IANA name, e.g. Asia/Kolkata" />
        <SubscriptionFields value={v} set={set} />
      </div>
      <p className="muted">Every module and Company Admin control starts enabled; adjust them after creating the company.</p>
    </DialogContent>
    <DialogActions><Button disabled={busy} onClick={onClose}>Cancel</Button>
      <Button variant="contained" disabled={busy || !/^[A-Za-z0-9_-]{2,30}$/.test(v.code) || v.name.trim().length < 2} onClick={save}>{busy ? "Creating…" : "Create company"}</Button></DialogActions>
  </Dialog>;
}

function CompanyDialog({ id, catalog, onClose, onChanged }: { id: string; catalog: Catalog; onClose: () => void; onChanged: () => void }) {
  const cache = useQueryClient();
  const query = useQuery({ queryKey: ["platform-company", id], queryFn: () => get<Company>(`/platform/companies/${id}`) });
  const c = query.data;
  const [tab, setTab] = useState(0), [error, setError] = useState(""), [notice, setNotice] = useState(""), [busy, setBusy] = useState(false);
  const [form, setForm] = useState<Record<string, string>>({}), [modules, setModules] = useState<Record<string, boolean>>({}), [controls, setControls] = useState<Record<string, boolean>>({}), [whiteLabel, setWhiteLabel] = useState(false), [formats, setFormats] = useState<string[]>([]);
  useEffect(() => {
    if (!c) return;
    setForm({ plan: c.plan, subscription_start: c.subscription_start || "", subscription_end: c.subscription_end || "", renewal_status: c.renewal_status, grace_days: String(c.grace_days), user_limit: c.user_limit === null ? "" : String(c.user_limit), storage_gb: gb(c.storage_quota_mb) });
    setModules(c.modules); setControls(c.admin_permissions); setWhiteLabel(c.white_label); setFormats(c.evidence_formats);
  }, [c?.version]);
  const save = async (body: Record<string, unknown>, message: string) => {
    if (!c) return;
    setBusy(true); setError(""); setNotice("");
    try { await api.put(`/platform/companies/${id}`, { version: c.version, ...body }); setNotice(message); await cache.invalidateQueries({ queryKey: ["platform-company", id] }); onChanged(); }
    catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
  const switches = (items: Record<string, string>, value: Record<string, boolean>, set: (v: Record<string, boolean>) => void) =>
    <div className="platform-switches">{Object.entries(items).map(([key, label]) =>
      <FormControlLabel key={key} control={<Switch checked={value[key] !== false} onChange={(_, on) => set({ ...value, [key]: on })} />} label={label} />)}</div>;
  return <Dialog open onClose={() => !busy && onClose()} fullWidth maxWidth="lg">
    <DialogTitle>{c ? <>{c.name} <small className="muted">· {c.code}</small> <Chip size="small" color={statusColor(c.status)} label={c.status} /></> : "Company"}</DialogTitle>
    <DialogContent>
      {query.isLoading && <LinearProgress />}
      {error && <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError("")}>{error}</Alert>}
      {notice && <Alert severity="success" sx={{ mb: 2 }} onClose={() => setNotice("")}>{notice}</Alert>}
      {c && <>
        <Tabs value={tab} onChange={(_, t: number) => { setTab(t); setError(""); setNotice(""); }} variant="scrollable" sx={{ mb: 2 }}>
          <Tab label="Subscription & limits" /><Tab label="Modules" /><Tab label="Company Admin controls" /><Tab label="Company Admins" /><Tab label="Status" /><Tab label="Evidence formats" /><Tab label="Branding" /><Tab label="Backups" />
        </Tabs>
        {tab === 0 && <>
          <p className="muted">Active users {c.active_users} of {c.user_limit ?? "unlimited"} · logins {c.users} · {subscriptionLabel(c)}</p>
          <div className="form-grid"><SubscriptionFields value={form} set={(k, v) => setForm(o => ({ ...o, [k]: v }))} /></div>
          <FormControlLabel sx={{ mt: 1 }} control={<Switch checked={whiteLabel} onChange={(_, on) => setWhiteLabel(on)} />} label="Eligible for white-label (remove Powered-by branding)" />
          {form.user_limit !== "" && Number(form.user_limit) < c.active_users && <Alert severity="warning" sx={{ mt: 1 }}>The new limit is below the {c.active_users} active users: existing employees stay, but no new employee can be added.</Alert>}
          <DialogActions><Button variant="contained" disabled={busy} onClick={() => save({ ...subscriptionPayload(form), white_label: whiteLabel }, "Subscription and limits saved.")}>Save subscription & limits</Button></DialogActions>
        </>}
        {tab === 1 && <>
          <p className="muted">A disabled module is hidden from this company's users and administrators, and its pages and actions are refused.</p>
          {switches(catalog.modules, modules, setModules)}
          <DialogActions><Button variant="contained" disabled={busy} onClick={() => save({ modules }, "Module access saved. Users see the change at their next page load.")}>Save modules</Button></DialogActions>
        </>}
        {tab === 2 && <>
          <p className="muted">Controls switched off here are hidden from this company's administrators and refused by the server.</p>
          {switches(catalog.admin_permissions, controls, setControls)}
          <DialogActions><Button variant="contained" disabled={busy} onClick={() => save({ admin_permissions: controls }, "Company Admin controls saved.")}>Save controls</Button></DialogActions>
        </>}
        {tab === 5 && <>
          <p className="muted">Formats this company may use for evidence. Its Company Admin can enable only these, per module and per KPA; anything else is refused at upload.</p>
          {Object.entries(catalog.evidence_formats).map(([key, group]) => <div key={key} className="evidence-rule-row"><strong>{group.label}</strong>{group.extensions.map(ext => <FormControlLabel key={ext} control={<Switch size="small" checked={formats.includes(ext)} onChange={(_, on) => setFormats(f => on ? [...f, ext].sort() : f.filter(x => x !== ext))} />} label={ext.toUpperCase()} />)}</div>)}
          <DialogActions><Button variant="contained" disabled={busy || !formats.length} onClick={() => save({ evidence_formats: formats }, "Permitted evidence formats saved.")}>Save evidence formats</Button></DialogActions>
        </>}
        {tab === 6 && <CompanyBranding company={c} onSaved={(m) => setNotice(m)} />}
        {tab === 7 && <BackupSettings company={c} busy={busy} save={save} />}
        {tab === 3 && <CompanyAdmins company={c} />}
        {tab === 4 && <CompanyStatus company={c} onDone={async (m) => { setNotice(m); await cache.invalidateQueries({ queryKey: ["platform-company", id] }); onChanged(); }} />}
      </>}
    </DialogContent>
    <DialogActions><Button disabled={busy} onClick={onClose}>Close</Button></DialogActions>
  </Dialog>;
}

/** Backup link period, retention and password rule for one company. What the Company Admin may
 *  include (personal details, deleted evidence, videos) is in Company Admin controls. */
function BackupSettings({ company, busy, save }: { company: Company; busy: boolean; save: (body: Record<string, unknown>, message: string) => Promise<void> }) {
  const s = company.backup_settings;
  const [hours, setHours] = useState(String(s.link_hours)), [days, setDays] = useState(String(s.retention_days)), [required, setRequired] = useState(s.password_required);
  const badHours = !(Number(hours) >= 1 && Number(hours) <= 720), badDays = !(Number(days) >= 1 && Number(days) <= 365);
  return <>
    <p className="muted">Evidence backups of this company. Generating, downloading and what a backup may include are switched in Company Admin controls; you can back up this company from Evidence backup in the portal.</p>
    <div className="form-grid">
      <TextField type="number" label="Download link valid for (hours)" value={hours} onChange={e => setHours(e.target.value)} error={badHours} helperText="1 to 720" slotProps={{ htmlInput: { min: 1, max: 720 } }} />
      <TextField type="number" label="Keep backups for (days)" value={days} onChange={e => setDays(e.target.value)} error={badDays} helperText="Then removed automatically (1 to 365)" slotProps={{ htmlInput: { min: 1, max: 365 } }} />
    </div>
    <FormControlLabel control={<Switch checked={required} onChange={(_, v) => setRequired(v)} />} label="Require a ZIP password (AES-256) for every backup" />
    <DialogActions><Button variant="contained" disabled={busy || badHours || badDays}
      onClick={() => save({ backup_settings: { link_hours: Number(hours), retention_days: Number(days), password_required: required } }, "Backup settings saved.")}>Save backup settings</Button></DialogActions>
  </>;
}

/** Super Admin: back up any company. */
function PlatformBackups({ companies }: { companies: Company[] }) {
  const [companyId, setCompanyId] = useState(companies[0]?.id || "");
  return <section>
    <section className="content-card">
      <TextField select size="small" label="Company" value={companyId} onChange={e => setCompanyId(e.target.value)} sx={{ minWidth: 280 }}>
        {companies.map(c => <MenuItem key={c.id} value={c.id}>{c.name} ({c.code})</MenuItem>)}
      </TextField>
    </section>
    {companyId && <BackupCenter key={companyId} companyId={companyId} />}
  </section>;
}

function CompanyAdmins({ company }: { company: Company }) {
  const cache = useQueryClient();
  const key = ["platform-admins", company.id];
  const admins = useQuery({ queryKey: key, queryFn: () => get<Admin[]>(`/platform/companies/${company.id}/admins`) });
  const [name, setName] = useState(""), [login, setLogin] = useState(""), [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [notice, setNotice] = useState("");
  const [action, setAction] = useState<{ kind: "suspend" | "activate" | "reset" | "remove"; admin: Admin } | null>(null), [reason, setReason] = useState(""), [newPassword, setNewPassword] = useState("");
  const run = async (fn: () => Promise<unknown>, message: string) => {
    setBusy(true); setError(""); setNotice("");
    try { await fn(); setNotice(message); setAction(null); setReason(""); setNewPassword(""); await cache.invalidateQueries({ queryKey: key }); }
    catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
  const base = `/platform/companies/${company.id}/admins`;
  return <>
    {error && !action && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
    {notice && <Alert severity="success" sx={{ mb: 2 }}>{notice}</Alert>}
    <div className="table-scroll"><table className="preview-table"><thead><tr><th>Name</th><th>Login</th><th>Status</th><th>Actions</th></tr></thead><tbody>
      {admins.data?.map(a => <tr key={a.id}>
        <td>{a.full_name}{a.employee_id && <small className="muted"> · employee</small>}</td>
        <td>{a.login || "—"}</td>
        <td><Chip size="small" color={a.active ? "success" : "warning"} label={a.active ? (a.must_change_password ? "Active · must set password" : "Active") : "Suspended"} /></td>
        <td>
          {a.active ? <Tooltip title="Suspend"><IconButton aria-label={`Suspend ${a.full_name}`} onClick={() => setAction({ kind: "suspend", admin: a })}><UserX size={16} /></IconButton></Tooltip>
            : <Tooltip title="Reactivate"><IconButton aria-label={`Reactivate ${a.full_name}`} onClick={() => setAction({ kind: "activate", admin: a })}><UserCheck size={16} /></IconButton></Tooltip>}
          <Tooltip title="Reset password"><IconButton aria-label={`Reset password of ${a.full_name}`} onClick={() => setAction({ kind: "reset", admin: a })}><KeyRound size={16} /></IconButton></Tooltip>
          <Tooltip title="Remove Company Admin access"><IconButton color="error" aria-label={`Remove ${a.full_name}`} onClick={() => setAction({ kind: "remove", admin: a })}><Trash2 size={16} /></IconButton></Tooltip>
        </td>
      </tr>)}
    </tbody></table></div>
    {admins.data && !admins.data.length && <Alert severity="info" sx={{ my: 1 }}>This company has no Company Admin yet. Add one below.</Alert>}
    <h4>Add Company Admin</h4>
    <div className="form-grid">
      <TextField label="Full name" value={name} onChange={e => setName(e.target.value)} />
      <TextField label="Login (username or email)" value={login} onChange={e => setLogin(e.target.value)} helperText="Letters, numbers and . _ @ + -" />
      <PasswordField label="Initial password" value={password} onChange={setPassword} showRules autoComplete="new-password" helperText="Shared with the admin privately; they must set their own at first sign-in." />
    </div>
    <DialogActions><Button variant="contained" startIcon={<Plus size={16} />} disabled={busy || name.trim().length < 2 || login.trim().length < 3 || !passwordValid(password)}
      onClick={() => run(() => api.post(base, { full_name: name.trim(), login: login.trim(), password }), `Company Admin ${login.trim().toLowerCase()} created.`).then(() => { setName(""); setLogin(""); setPassword(""); })}>Add Company Admin</Button></DialogActions>
    <Dialog open={!!action} onClose={() => !busy && setAction(null)} fullWidth maxWidth="sm">
      <DialogTitle>{action?.kind === "suspend" ? "Suspend" : action?.kind === "activate" ? "Reactivate" : action?.kind === "reset" ? "Reset password of" : "Remove Company Admin access for"} {action?.admin.full_name}</DialogTitle>
      <DialogContent>
        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
        {(action?.kind === "suspend" || action?.kind === "activate") && <TextField fullWidth sx={{ mt: 1 }} label="Reason" value={reason} onChange={e => setReason(e.target.value)} helperText="Recorded in the company's audit log." />}
        {action?.kind === "reset" && <PasswordField label="New password" value={newPassword} onChange={setNewPassword} showRules autoComplete="new-password" helperText="The admin must set their own at next sign-in. All their sessions end now." />}
        {action?.kind === "remove" && <p>Their organisation-wide administration roles are removed and all sessions end. {action.admin.employee_id ? "As an employee they keep their own employee access." : "This admin-only login is deactivated."}</p>}
        {action?.kind === "suspend" && <p className="muted">They are signed out at once and cannot sign in until reactivated.</p>}
      </DialogContent>
      <DialogActions><Button disabled={busy} onClick={() => setAction(null)}>Cancel</Button>
        <Button variant="contained" color={action?.kind === "remove" || action?.kind === "suspend" ? "error" : "primary"}
          disabled={busy || ((action?.kind === "suspend" || action?.kind === "activate") && reason.trim().length < 3) || (action?.kind === "reset" && !passwordValid(newPassword))}
          onClick={() => {
            if (!action) return;
            const a = action.admin;
            if (action.kind === "reset") void run(() => api.post(`${base}/${a.id}/reset-password`, { password: newPassword }), `Password reset for ${a.full_name}.`);
            else if (action.kind === "remove") void run(() => api.delete(`${base}/${a.id}`), `Company Admin access removed for ${a.full_name}.`);
            else void run(() => api.put(`${base}/${a.id}/status`, { active: action.kind === "activate", reason: reason.trim() }), `${a.full_name} ${action.kind === "activate" ? "reactivated" : "suspended"}.`);
          }}>Confirm</Button></DialogActions>
    </Dialog>
  </>;
}

function CompanyStatus({ company, onDone }: { company: Company; onDone: (message: string) => void }) {
  const [reason, setReason] = useState(""), [action, setAction] = useState(""), [busy, setBusy] = useState(false), [error, setError] = useState("");
  const actions = useMemo(() => ({
    Active: [["suspend", "Suspend company"], ["archive", "Archive company"]],
    Suspended: [["reactivate", "Reactivate company"], ["archive", "Archive company"]],
    Archived: [["activate", "Activate company"]],
  } as Record<string, string[][]>)[company.status] || [], [company.status]);
  const describe: Record<string, string> = {
    suspend: "All of the company's users are signed out and cannot sign in. Data is kept unchanged.",
    archive: "The company is closed: users cannot sign in. Data is kept and the company can be activated again.",
    reactivate: "Users can sign in again.", activate: "The archived company becomes active again; users can sign in.",
  };
  const confirm = async () => {
    setBusy(true); setError("");
    try { await api.post(`/platform/companies/${company.id}/status`, { action, reason: reason.trim() }); onDone(`Company ${action}d.`); setAction(""); setReason(""); }
    catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
  return <>
    <p>Current status: <Chip size="small" color={statusColor(company.status)} label={company.status} /></p>
    <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>{actions.map(([key, label]) =>
      <Button key={key} variant="outlined" color={key === "suspend" || key === "archive" ? "error" : "primary"} onClick={() => { setAction(key); setError(""); }}>{label}</Button>)}</div>
    <Dialog open={!!action} onClose={() => !busy && setAction("")} fullWidth maxWidth="sm">
      <DialogTitle>Confirm: {action} {company.name}</DialogTitle>
      <DialogContent>
        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
        <p>{describe[action]}</p>
        <TextField fullWidth multiline minRows={2} label="Reason" value={reason} onChange={e => setReason(e.target.value)} helperText="Required. Recorded in the company's audit log and sent to its administrators." />
      </DialogContent>
      <DialogActions><Button disabled={busy} onClick={() => setAction("")}>Cancel</Button>
        <Button variant="contained" color={action === "suspend" || action === "archive" ? "error" : "primary"} disabled={busy || reason.trim().length < 3} onClick={confirm}>Confirm</Button></DialogActions>
    </Dialog>
  </>;
}

type StorageRow = { company_id: string; company: string; code: string; status: string; allocated_bytes: number | null; used_bytes: number;
  available_bytes: number | null; percent: number | null; files: number; last_upload: string | null; blocked: boolean;
  alert_levels: number[]; storage_quota_mb: number | null; version: number };

/** Consolidated storage of every company, with quota / block control and per-company detail. */
function StorageOverview() {
  const cache = useQueryClient();
  const rows = useQuery({ queryKey: ["platform-storage"], queryFn: () => get<StorageRow[]>("/platform/storage") });
  const [editing, setEditing] = useState<StorageRow | null>(null), [detail, setDetail] = useState<StorageRow | null>(null);
  const [quota, setQuota] = useState(""), [blocked, setBlocked] = useState(false), [levels, setLevels] = useState(""), [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [notice, setNotice] = useState("");
  const open = (r: StorageRow) => { setEditing(r); setQuota(r.storage_quota_mb === null ? "" : String(Math.round((r.storage_quota_mb / 1024) * 100) / 100)); setBlocked(r.blocked); setLevels(r.alert_levels.join(", ")); setReason(""); setError(""); };
  const save = async () => {
    if (!editing) return;
    setBusy(true); setError("");
    try {
      await api.put(`/platform/companies/${editing.company_id}/storage`, {
        version: editing.version, reason: reason.trim(), blocked,
        storage_quota_mb: quota === "" ? null : Math.round(Number(quota) * 1024),
        alert_levels: levels.split(/[ ,]+/).filter(Boolean).map(Number),
      });
      setNotice(`Storage for ${editing.company} saved.`); setEditing(null);
      await cache.invalidateQueries({ queryKey: ["platform-storage"] }); await cache.invalidateQueries({ queryKey: ["platform-companies"] });
    } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
  const total = (rows.data || []).reduce((s, r) => s + r.used_bytes, 0);
  return <>
    {notice && <Alert severity="success" onClose={() => setNotice("")}>{notice}</Alert>}
    {rows.error && <Alert severity="error">{errorMessage(rows.error)}</Alert>}
    <section className="content-card">
      <h3 style={{ marginTop: 0 }}>Storage by company <small className="muted">· {size(total)} used in total</small></h3>
      {rows.isLoading && <LinearProgress />}
      <div className="table-scroll"><table className="preview-table"><thead><tr>
        <th>Company</th><th>Allocated</th><th>Consumed</th><th>Available</th><th>Usage</th><th>Files</th><th>Last upload</th><th>Actions</th>
      </tr></thead><tbody>
        {rows.data?.map(r => <tr key={r.company_id}>
          <td><strong>{r.company}</strong><br /><small className="muted">{r.code}</small>{r.blocked && <Chip size="small" color="error" label="Uploads blocked" sx={{ ml: .5 }} />}</td>
          <td>{size(r.allocated_bytes)}</td><td>{size(r.used_bytes)}</td><td>{size(r.available_bytes)}</td>
          <td style={{ minWidth: 130 }}>{r.percent === null ? "—" : `${r.percent}%`}{r.percent !== null && <LinearProgress variant="determinate" value={Math.min(100, r.percent)} color={usageColor(r.percent)} />}</td>
          <td>{r.files}</td><td>{r.last_upload ? new Date(r.last_upload).toLocaleDateString("en-IN") : "—"}</td>
          <td style={{ whiteSpace: "nowrap" }}><Button size="small" onClick={() => open(r)}>Manage</Button><Button size="small" onClick={() => setDetail(r)}>Details</Button></td>
        </tr>)}
      </tbody></table></div>
    </section>
    <Dialog open={!!editing} onClose={() => !busy && setEditing(null)} fullWidth maxWidth="sm">
      <DialogTitle>Storage · {editing?.company}</DialogTitle>
      <DialogContent>
        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
        <p className="muted">Currently using {editing && size(editing.used_bytes)}. Reducing the quota never deletes evidence; uploads stop once usage reaches the quota.</p>
        <div className="form-grid">
          <TextField type="number" label="Storage quota (GB)" value={quota} onChange={e => setQuota(e.target.value)} slotProps={{ htmlInput: { min: 0, step: "0.5" } }} helperText="Blank = unlimited. Example: 5, 20, 100" />
          <TextField label="Alert levels (%)" value={levels} onChange={e => setLevels(e.target.value)} helperText="Up to 5 values, e.g. 80, 90, 100" />
        </div>
        <FormControlLabel sx={{ mt: 1 }} control={<Switch checked={blocked} onChange={(_, on) => setBlocked(on)} />} label="Block new evidence uploads (existing evidence stays viewable)" />
        <TextField fullWidth sx={{ mt: 2 }} label="Reason" value={reason} onChange={e => setReason(e.target.value)} helperText="Required. Recorded in the company's audit log." />
      </DialogContent>
      <DialogActions><Button disabled={busy} onClick={() => setEditing(null)}>Cancel</Button>
        <Button variant="contained" disabled={busy || reason.trim().length < 3} onClick={save}>Save storage</Button></DialogActions>
    </Dialog>
    <Dialog open={!!detail} onClose={() => setDetail(null)} fullWidth maxWidth="lg">
      <DialogTitle>Storage details · {detail?.company}</DialogTitle>
      <DialogContent>{detail && <StorageDashboard url={`/platform/companies/${detail.company_id}/storage`} />}</DialogContent>
      <DialogActions><Button onClick={() => setDetail(null)}>Close</Button></DialogActions>
    </Dialog>
  </>;
}

type BrandingRequestRow = { id: string; company_id: string; company: string; submitted_by: string; submitted_at: string; data: { values: Record<string, unknown>; images: Record<string, string> } };

/** A company's branding: approval mode, requests waiting for approval, and direct editing. */
function CompanyBranding({ company, onSaved }: { company: Company; onSaved: (message: string) => void }) {
  const cache = useQueryClient();
  const requests = useQuery({ queryKey: ["branding-requests"], queryFn: () => get<BrandingRequestRow[]>("/platform/branding-requests") });
  const mine = (requests.data || []).filter((r) => r.company_id === company.id);
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [remarks, setRemarks] = useState("");
  const decide = async (id: string, approve: boolean) => {
    setBusy(true); setError("");
    try {
      await api.post(`/platform/branding-requests/${id}/decision`, { approve, remarks: remarks.trim() });
      setRemarks(""); onSaved(approve ? "Branding approved and now live." : "Branding request rejected.");
      await cache.invalidateQueries({ queryKey: ["branding-requests"] });
      await cache.invalidateQueries({ queryKey: ["branding-settings"] });
    } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
  const toggleApproval = async (on: boolean) => {
    setBusy(true); setError("");
    try {
      await api.put(`/platform/companies/${company.id}`, { version: company.version, branding_approval: on });
      onSaved(on ? "Approval mode on: the Company Admin's branding changes now wait for your approval." : "Approval mode off.");
      await cache.invalidateQueries({ queryKey: ["platform-company", company.id] });
    } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
  const labels: Record<string, string> = { organization_name: "Company name", short_name: "Short name", application_name: "Product name", welcome_heading: "Welcome heading",
    welcome_message: "Welcome message", primary_color: "Primary colour", accent_color: "Accent colour", support_email: "Support email", helpdesk: "Helpdesk",
    privacy_url: "Privacy link", terms_url: "Terms link", powered_by_placement: "Footer placement", hide_powered_by: "Hide Powered-by" };
  return <>
    {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
    <FormControlLabel control={<Switch checked={company.branding_approval} disabled={busy} onChange={(_, on) => void toggleApproval(on)} />}
      label="Approval mode: the Company Admin's branding changes need my approval" />
    {mine.map((r) => (
      <section className="content-card" key={r.id} style={{ margin: "12px 0" }}>
        <h3 style={{ marginTop: 0 }}>Waiting for approval · submitted by {r.submitted_by} on {new Date(r.submitted_at).toLocaleString("en-IN")}</h3>
        <div className="table-scroll"><table className="preview-table"><tbody>
          {Object.entries(r.data.values).filter(([, v]) => v !== null && v !== "").map(([k, v]) => <tr key={k}><th>{labels[k] || k}</th><td>{String(v)}{k.endsWith("_color") && <span style={{ display: "inline-block", width: 14, height: 14, background: String(v), marginLeft: 8, border: "1px solid #ccc", verticalAlign: "middle" }} />}</td></tr>)}
          {Object.entries(r.data.images).map(([k, v]) => <tr key={k}><th>{k.replace("_", " ")}</th><td>{v === "remove" ? "Remove" : <AuthImage url={`/platform/branding-requests/${r.id}/image/${k}`} alt={k} />}</td></tr>)}
        </tbody></table></div>
        <TextField fullWidth sx={{ mt: 1 }} label="Remarks (required to reject)" value={remarks} onChange={(e) => setRemarks(e.target.value)} />
        <DialogActions>
          <Button color="error" disabled={busy || remarks.trim().length < 3} onClick={() => void decide(r.id, false)}>Reject</Button>
          <Button variant="contained" disabled={busy} onClick={() => void decide(r.id, true)}>Approve and publish</Button>
        </DialogActions>
      </section>
    ))}
    {!mine.length && <p className="muted">No branding request waiting for approval.</p>}
    <h3>Edit branding directly</h3>
    <BrandingForm url={`/platform/companies/${company.id}/branding`} ownCompany={false} />
  </>;
}
/** An image from an endpoint that needs the sign-in token (img tags do not send it). */
function AuthImage({ url, alt }: { url: string; alt: string }) {
  const [src, setSrc] = useState("");
  useEffect(() => {
    let objectUrl = "";
    api.get(url, { responseType: "blob" }).then((r) => { objectUrl = URL.createObjectURL(r.data); setSrc(objectUrl); }).catch(() => setSrc(""));
    return () => { if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [url]);
  return src ? <img alt={alt} src={src} style={{ maxHeight: 60, maxWidth: 220 }} /> : <span className="muted">Loading…</span>;
}
type UserChoice = { id: string; name: string; login: string; roles: string[] };

/** Support access: request (with consent), start, cancel, and the full history. */
function SupportConsole({ companies }: { companies: Company[] }) {
  const cache = useQueryClient();
  const auth = useAuth();
  const sessions = useQuery({ queryKey: ["support-sessions"], queryFn: () => get<SupportRow[]>("/platform/support-sessions") });
  const [open, setOpen] = useState(false), [companyId, setCompanyId] = useState(""), [search, setSearch] = useState(""), [target, setTarget] = useState("");
  const [reason, setReason] = useState(""), [method, setMethod] = useState<"company_admin" | "attested">("company_admin"), [reference, setReference] = useState(""), [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [notice, setNotice] = useState("");
  const users = useQuery({ queryKey: ["platform-users", companyId, search], queryFn: () => get<UserChoice[]>(`/platform/companies/${companyId}/users`, { search }), enabled: !!companyId });
  const run = async (fn: () => Promise<unknown>, message: string) => {
    setBusy(true); setError(""); setNotice("");
    try { await fn(); setNotice(message); await cache.invalidateQueries({ queryKey: ["support-sessions"] }); return true; }
    catch (e) { setError(errorMessage(e)); return false; } finally { setBusy(false); }
  };
  const submit = async () => {
    const done = await run(() => api.post("/platform/support-sessions", { company_id: companyId, target_user_id: target, reason: reason.trim(), consent_method: method, consent_reference: reference.trim() || null, confirm }),
      method === "company_admin" ? "Request sent. The Company Admin must approve it before you can start." : "Consent recorded. You can start the session now.");
    if (done) { setOpen(false); setReason(""); setReference(""); setConfirm(false); setTarget(""); }
  };
  const start = async (row: SupportRow) => {
    if (!window.confirm(`Start support access as ${row.target_user} (${row.company})?\n\nThis browser will act as that user for up to 60 minutes; every action is logged. Afterwards sign in again with your own account.`)) return;
    setBusy(true); setError("");
    try {
      const r = await api.post(`/platform/support-sessions/${row.id}/start`);
      setToken(r.data.data.access_token);
      await auth.refreshUser();
      window.location.assign("/");
    } catch (e) { setError(errorMessage(e)); setBusy(false); }
  };
  return <>
    {notice && <Alert severity="success" onClose={() => setNotice("")}>{notice}</Alert>}
    {error && !open && <Alert severity="error" onClose={() => setError("")}>{error}</Alert>}
    <section className="content-card">
      <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap", alignItems: "center" }}>
        <div><h3 style={{ margin: 0 }}>Support access</h3><p className="muted" style={{ margin: "4px 0 0" }}>Sign in as a company user only with consent. A red banner shows during the session and every action is logged with your name.</p></div>
        <Button variant="contained" startIcon={<Plus size={16} />} onClick={() => { setOpen(true); setError(""); }}>Request support access</Button>
      </div>
      {sessions.isLoading && <LinearProgress sx={{ mt: 2 }} />}
      <div className="table-scroll" style={{ marginTop: 12 }}><table className="preview-table"><thead><tr>
        <th>Requested</th><th>Company</th><th>User</th><th>Reason</th><th>Consent</th><th>Status</th><th>Login / logout</th><th>Action</th>
      </tr></thead><tbody>
        {sessions.data?.map((r) => <tr key={r.id}>
          <td>{when(r.requested_at)}</td><td>{r.company}</td><td>{r.target_user}</td><td style={{ maxWidth: 260 }}>{r.reason}</td>
          <td><small>{r.consent_method === "attested" ? `Recorded: ${r.consent_reference}` : r.consent_by ? `Approved by ${r.consent_by}` : "Waiting for Company Admin"}</small></td>
          <td><Chip size="small" color={supportColor(r.status)} label={r.status} />{r.decision_remarks && <><br /><small className="muted">{r.decision_remarks}</small></>}</td>
          <td><small>{r.started_at ? `${when(r.started_at)} → ${when(r.ended_at)}` : "—"}</small></td>
          <td style={{ whiteSpace: "nowrap" }}>
            {r.status === "Approved" && <Button size="small" variant="outlined" color="error" disabled={busy} onClick={() => void start(r)}>Start session</Button>}
            {(r.status === "Requested" || r.status === "Approved") && <Button size="small" disabled={busy} onClick={() => void run(() => api.post(`/platform/support-sessions/${r.id}/cancel`), "Request cancelled.")}>Cancel</Button>}
          </td>
        </tr>)}
      </tbody></table></div>
      {sessions.data && !sessions.data.length && <p className="muted">No support access yet.</p>}
    </section>
    <Dialog open={open} onClose={() => !busy && setOpen(false)} fullWidth maxWidth="sm">
      <DialogTitle>Request support access</DialogTitle>
      <DialogContent>
        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
        <div style={{ display: "grid", gap: 14, paddingTop: 8 }}>
          <TextField select label="Company" value={companyId} onChange={(e) => { setCompanyId(e.target.value); setTarget(""); }}>
            {companies.filter((c) => c.status === "Active").map((c) => <MenuItem key={c.id} value={c.id}>{c.name} ({c.code})</MenuItem>)}
          </TextField>
          <TextField label="Find user" value={search} onChange={(e) => setSearch(e.target.value)} disabled={!companyId} />
          <TextField select label="Sign in as" value={target} onChange={(e) => setTarget(e.target.value)} disabled={!companyId} helperText="Super Admin accounts cannot be used.">
            {(users.data || []).map((u) => <MenuItem key={u.id} value={u.id}>{u.name} · {u.login}{u.roles.length ? ` · ${u.roles.join(", ")}` : ""}</MenuItem>)}
          </TextField>
          <TextField label="Reason" multiline minRows={2} value={reason} onChange={(e) => setReason(e.target.value)} helperText="At least 10 characters. Shown to the company and kept in its audit log." />
          <TextField select label="Consent" value={method} onChange={(e) => setMethod(e.target.value as "company_admin" | "attested")}>
            <MenuItem value="company_admin">Company Admin approves in the app (recommended)</MenuItem>
            <MenuItem value="attested">Consent already obtained outside the app</MenuItem>
          </TextField>
          {method === "attested" && <>
            <TextField label="Consent reference" value={reference} onChange={(e) => setReference(e.target.value)} helperText="Ticket number, email (sender and time) or letter reference." />
            <FormControlLabel control={<Switch checked={confirm} onChange={(_, v) => setConfirm(v)} />} label="I confirm the company gave consent for this support access." />
          </>}
        </div>
      </DialogContent>
      <DialogActions><Button disabled={busy} onClick={() => setOpen(false)}>Cancel</Button>
        <Button variant="contained" disabled={busy || !companyId || !target || reason.trim().length < 10 || (method === "attested" && (!confirm || reference.trim().length < 5))} onClick={() => void submit()}>
          {method === "company_admin" ? "Send request" : "Record consent"}</Button></DialogActions>
    </Dialog>
  </>;
}

type AuditRow = { id: string; created_at: string; company: string; actor: string; action: string; entity_type: string; ip_address: string | null; support_session_id: string | null; sealed: boolean };
type Verify = { company_id: string; company: string; ok: boolean; checked: number; unsealed?: number; problem?: string; at_seq?: number; head?: string };

/** Audit log across companies, and the tamper check. */
function PlatformAudit({ companies }: { companies: Company[] }) {
  const [companyId, setCompanyId] = useState(""), [action, setAction] = useState(""), [page, setPage] = useState(1), [showArchived, setShowArchived] = useState(false);
  const query = useQuery({ queryKey: ["platform-audit", companyId, action, page, showArchived], queryFn: () => get<{ total: number; items: AuditRow[] }>("/platform/audit", { company_id: companyId || undefined, action: action || undefined, include_archived: showArchived || undefined, page, page_size: 50 }) });
  const [report, setReport] = useState<Verify[] | null>(null), [busy, setBusy] = useState(false), [error, setError] = useState("");
  const verify = async () => {
    setBusy(true); setError("");
    try { const r = await api.post("/platform/audit/verify", null, { params: companyId ? { company_id: companyId } : {} }); setReport(r.data.data); }
    catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
  return <>
    <section className="content-card">
      <div className="platform-toolbar">
        <TextField size="small" select value={companyId} onChange={(e) => { setCompanyId(e.target.value); setPage(1); }} label="Company" sx={{ minWidth: 220 }}>
          <MenuItem value="">All companies</MenuItem>{companies.map((c) => <MenuItem key={c.id} value={c.id}>{c.name}</MenuItem>)}
        </TextField>
        <TextField size="small" label="Action contains" value={action} onChange={(e) => { setAction(e.target.value); setPage(1); }} placeholder="e.g. login, evidence, support" />
        <Button variant="outlined" disabled={busy} onClick={() => void verify()}>Verify integrity</Button>
        <FormControlLabel control={<Switch checked={showArchived} onChange={(_, v) => { setShowArchived(v); setPage(1); }} />} label="Show archived entries" />
      </div>
      {error && <Alert severity="error">{error}</Alert>}
      {report && report.map((r) => <Alert key={r.company_id} severity={r.ok ? "success" : "error"} sx={{ mb: 1 }}>
        <strong>{r.company}:</strong> {r.ok ? `intact — ${r.checked} entries verified. Chain head ${r.head ? r.head.slice(0, 16) + "…" : "—"}` : `problem at entry ${r.at_seq ?? "?"}: ${r.problem}`}
      </Alert>)}
      {query.isLoading && <LinearProgress />}
      <div className="table-scroll"><table className="preview-table"><thead><tr><th>Time</th><th>Company</th><th>Actor</th><th>Action</th><th>Entity</th><th>IP</th><th>Sealed</th></tr></thead><tbody>
        {query.data?.items.map((r) => <tr key={r.id} className={r.support_session_id ? "audit-support-row" : undefined}>
          <td>{when(r.created_at)}</td><td>{r.company}</td><td>{r.actor}{r.support_session_id && <Chip size="small" color="error" label="Support session" sx={{ ml: .5 }} />}</td>
          <td>{r.action}</td><td>{r.entity_type}</td><td>{r.ip_address || "—"}</td><td>{r.sealed ? "Yes" : "Pending"}</td>
        </tr>)}
      </tbody></table></div>
      <div style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 8 }}>
        <Button disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</Button>
        <span>Page {page} of {Math.max(1, Math.ceil((query.data?.total || 0) / 50))}</span>
        <Button disabled={page * 50 >= (query.data?.total || 0)} onClick={() => setPage(page + 1)}>Next</Button>
      </div>
    </section>
    <AuditArchive companies={companies} />
  </>;
}

type ArchiveRow = { company_id: string; company: string; archived_before: string | null; hidden: number };

/** Archive (not delete): download a company's entries before a date, then hide them from
 *  the audit screens. Entries stay in the database so the tamper check keeps passing. */
function AuditArchive({ companies }: { companies: Company[] }) {
  const cache = useQueryClient();
  const status = useQuery({ queryKey: ["audit-archives"], queryFn: () => get<ArchiveRow[]>("/platform/audit/archives") });
  const [companyId, setCompanyId] = useState(""), [before, setBefore] = useState("");
  const [busy, setBusy] = useState(false), [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const company = companies.find((c) => c.id === companyId);
  const refresh = () => Promise.all([cache.invalidateQueries({ queryKey: ["audit-archives"] }), cache.invalidateQueries({ queryKey: ["platform-audit"] })]);
  const archive = async () => {
    if (!company || !before) return;
    if (!window.confirm(`Download ${company.name}'s audit entries before ${before} and hide them from the audit screens? Nothing is deleted; you can show them again later.`)) return;
    setBusy(true); setNotice(null);
    try {
      await download("/platform/audit/archive/download", `audit-archive-${company.code}-before-${before}.xlsx`, { company_id: companyId, before });
      const r = await api.post<{ data: { hidden: number } }>("/platform/audit/archive", { company_id: companyId, before });
      setNotice({ ok: true, text: `Downloaded and archived ${r.data.data.hidden} entr${r.data.data.hidden === 1 ? "y" : "ies"} of ${company.name} before ${before}.` });
      await refresh();
    } catch (e) { setNotice({ ok: false, text: errorMessage(e) }); } finally { setBusy(false); }
  };
  const restore = async (row: ArchiveRow) => {
    if (!window.confirm(`Show all archived audit entries of ${row.company} again?`)) return;
    setBusy(true); setNotice(null);
    try { await api.post("/platform/audit/archive", { company_id: row.company_id, before: null }); setNotice({ ok: true, text: `${row.company}: archived entries are visible again.` }); await refresh(); }
    catch (e) { setNotice({ ok: false, text: errorMessage(e) }); } finally { setBusy(false); }
  };
  const archived = (status.data || []).filter((r) => r.archived_before);
  return <section className="content-card" style={{ marginTop: 16 }}>
    <h2 style={{ marginTop: 0 }}>Archive old audit entries</h2>
    <p className="muted" style={{ marginTop: 0 }}>
      The audit log is tamper-proof, so entries are never deleted. Archiving downloads a company's entries
      before a date as Excel and hides them from the audit screens (Super Admin and Company Admin).
      The integrity check still covers them, and you can show them again at any time.
    </p>
    {notice && <Alert severity={notice.ok ? "success" : "error"} sx={{ mb: 2 }}>{notice.text}</Alert>}
    <div className="platform-toolbar">
      <TextField size="small" select value={companyId} onChange={(e) => setCompanyId(e.target.value)} label="Company" sx={{ minWidth: 220 }}>
        {companies.map((c) => <MenuItem key={c.id} value={c.id}>{c.name}</MenuItem>)}
      </TextField>
      <TextField size="small" type="date" label="Archive entries before" value={before} onChange={(e) => setBefore(e.target.value)} slotProps={{ inputLabel: { shrink: true } }} />
      <Button variant="contained" disabled={busy || !companyId || !before} onClick={() => void archive()}>Download &amp; archive</Button>
      <Button disabled={busy || !companyId || !before} onClick={() => company && download("/platform/audit/archive/download", `audit-archive-${company.code}-before-${before}.xlsx`, { company_id: companyId, before }).catch((e) => setNotice({ ok: false, text: errorMessage(e) }))}>Download only</Button>
    </div>
    {archived.length > 0 && <div className="table-scroll"><table className="preview-table"><thead><tr><th>Company</th><th>Archived before</th><th>Hidden entries</th><th></th></tr></thead><tbody>
      {archived.map((r) => <tr key={r.company_id}><td>{r.company}</td><td>{when(r.archived_before!)}</td><td>{r.hidden}</td>
        <td><Button size="small" disabled={busy} onClick={() => void restore(r)}>Show again</Button></td></tr>)}
    </tbody></table></div>}
  </section>;
}