import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert, Autocomplete, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton,
  LinearProgress, MenuItem, Switch, TextField, ToggleButton, ToggleButtonGroup, Tooltip,
} from "@mui/material";
import { Download, FileArchive, Lock, RefreshCw, Trash2 } from "lucide-react";
import { api, get, errorMessage } from "../../api/client";
import { size } from "../platform/StorageDashboard";

type Person = { id: string; number: string; name: string; department: string; designation: string };
type Named = { id: string; name: string };
type Options = {
  employees: Person[]; managers: Person[]; departments: Named[]; designations: Named[]; cycles: Named[];
  kpas: { id: string; code: string; name: string }[]; modules: Record<string, string>;
  settings: { link_hours: number; retention_days: number; password_required: boolean };
  controls: Record<"backup_generate" | "backup_download" | "backup_personal" | "backup_deleted" | "backup_videos", boolean>;
};
export type BackupJob = {
  id: string; company: string; kind: "employee" | "kpa"; requested_by: string; status: string; filters: Record<string, unknown>;
  options: Record<string, boolean>; total_files: number; done_files: number; failed_files: number; estimated_bytes: number;
  size_bytes: number; encrypted: boolean; error: string | null; created_at: string; finished_at: string | null;
  expires_at: string | null; delete_after: string | null; downloads: number;
};

const STATUS_COLOR: Record<string, "default" | "info" | "success" | "warning" | "error"> = {
  Queued: "info", Running: "info", Ready: "success", "Link expired": "warning", Failed: "error", Removed: "default", Deleted: "default",
};
const STATUSES = [["all", "All evidence"], ["submitted", "Submitted"], ["approved", "Approved"], ["rejected", "Rejected"], ["pending", "Pending review"]];
const when = (d: string | null) => (d ? new Date(d).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "—");
const person = (p: Person) => `${p.number} · ${p.name}`;

/** Evidence backup: choose employee-wise or KPA-wise, filter, generate a ZIP in the background,
 *  then download it while its link is valid. The Super Admin passes companyId. */
export function BackupCenter({ companyId, showCompany = false }: { companyId?: string; showCompany?: boolean }) {
  const cache = useQueryClient();
  const params = companyId ? { company_id: companyId } : undefined;
  const options = useQuery({ queryKey: ["backup-options", companyId], queryFn: () => get<Options>("/backups/options", params) });
  const jobs = useQuery({
    queryKey: ["backups", companyId], queryFn: () => get<BackupJob[]>("/backups", params),
    refetchInterval: (q) => ((q.state.data as BackupJob[] | undefined)?.some(j => j.status === "Queued" || j.status === "Running") ? 3000 : false),
  });
  const [kind, setKind] = useState<"employee" | "kpa">("employee");
  const [employees, setEmployees] = useState<Person[]>([]), [departments, setDepartments] = useState<Named[]>([]), [designations, setDesignations] = useState<Named[]>([]);
  const [manager, setManager] = useState<Person | null>(null), [kpas, setKpas] = useState<Options["kpas"]>([]);
  const [cycle, setCycle] = useState(""), [from, setFrom] = useState(""), [to, setTo] = useState(""), [module, setModule] = useState("all"), [status, setStatus] = useState("all");
  const [personal, setPersonal] = useState(false), [deleted, setDeleted] = useState(false), [videos, setVideos] = useState(true), [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [notice, setNotice] = useState("");
  const [removing, setRemoving] = useState<BackupJob | null>(null);
  const o = options.data;
  if (options.isLoading) return <LinearProgress />;
  if (options.error || !o) return <Alert severity="error">{errorMessage(options.error)}</Alert>;
  const c = o.controls;
  const generate = async () => {
    setBusy(true); setError(""); setNotice("");
    try {
      const filters = {
        employee_ids: employees.map(e => e.id), department_ids: departments.map(d => d.id), designation_ids: designations.map(d => d.id),
        manager_id: manager?.id || null, cycle_id: cycle || null, date_from: from || null, date_to: to || null,
        ...(kind === "employee" ? { module } : { kpa_ids: kpas.map(k => k.id) }), status,
      };
      const r = await api.post("/backups", { company_id: companyId, kind, filters, include_personal: personal, include_deleted: deleted, include_videos: videos, password: password || null });
      const job: BackupJob = r.data.data;
      setNotice(job.total_files ? `Backup started: ${job.total_files} file${job.total_files === 1 ? "" : "s"}, about ${size(job.estimated_bytes)}. You will be notified when it is ready.` : "No evidence matched these filters; an empty backup with its index was prepared.");
      setPassword("");
      await cache.invalidateQueries({ queryKey: ["backups", companyId] });
    } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
  const download = async (job: BackupJob) => {
    setError("");
    try { const r = await api.post(`/backups/${job.id}/link`); window.location.assign(r.data.data.url); setTimeout(() => void cache.invalidateQueries({ queryKey: ["backups", companyId] }), 1500); }
    catch (e) { setError(errorMessage(e)); await cache.invalidateQueries({ queryKey: ["backups", companyId] }); }
  };
  const remove = async () => {
    if (!removing) return;
    setBusy(true); setError("");
    try { await api.delete(`/backups/${removing.id}`); setNotice("Backup deleted."); setRemoving(null); await cache.invalidateQueries({ queryKey: ["backups", companyId] }); }
    catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
  const multi = <T,>(label: string, items: T[], value: T[], set: (v: T[]) => void, text: (v: T) => string) =>
    <Autocomplete multiple size="small" options={items} value={value} onChange={(_, v) => set(v)} getOptionLabel={text}
      isOptionEqualToValue={(a, b) => (a as { id: string }).id === (b as { id: string }).id} limitTags={3}
      renderInput={(p) => <TextField {...p} label={label} placeholder={value.length ? "" : "All"} />} />;
  const dateWrong = !!(from && to && to < from);
  const passwordShort = !!password && password.length < 8;
  return <div className="backup-center">
    {error && <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError("")}>{error}</Alert>}
    {notice && <Alert severity="success" sx={{ mb: 2 }} onClose={() => setNotice("")}>{notice}</Alert>}
    <section className="content-card">
      <h3 style={{ marginTop: 0 }}>New backup</h3>
      {!c.backup_generate && <Alert severity="info" sx={{ mb: 2 }}>Generating backups is not enabled for your company. Ask the platform administrator.</Alert>}
      <ToggleButtonGroup exclusive color="primary" value={kind} onChange={(_, v) => v && setKind(v)} sx={{ mb: 2, flexWrap: "wrap" }}>
        <ToggleButton value="employee">Employee-wise</ToggleButton><ToggleButton value="kpa">KPA-wise</ToggleButton>
      </ToggleButtonGroup>
      <p className="muted" style={{ marginTop: 0 }}>{kind === "employee"
        ? "Folders: Company / Employee ID - Name / Financial Year / KPA / Month / files, with an Evidence Details PDF in each folder and an Evidence Index (Excel and PDF)."
        : "Folders: Company / Financial Year / KPA / Employee ID - Name / files, with an Evidence Details PDF in each folder and a consolidated KPA Evidence Register (Excel and PDF)."}</p>
      <div className="form-grid">
        {kind === "kpa" && multi("KPAs", o.kpas, kpas, setKpas, k => `${k.code} · ${k.name}`)}
        {multi("Employees", o.employees, employees, setEmployees, person)}
        {multi("Departments", o.departments, departments, setDepartments, d => d.name)}
        {multi(kind === "kpa" ? "Roles / designations" : "Designations", o.designations, designations, setDesignations, d => d.name)}
        <Autocomplete size="small" options={o.managers} value={manager} onChange={(_, v) => setManager(v)} getOptionLabel={person}
          renderInput={(p) => <TextField {...p} label="Reporting manager" placeholder="Any" />} />
        <TextField size="small" select label="Financial year" value={cycle} onChange={e => setCycle(e.target.value)}
          slotProps={{ inputLabel: { shrink: true }, select: { displayEmpty: true } }}>
          <MenuItem value="">All years</MenuItem>{o.cycles.map(y => <MenuItem key={y.id} value={y.id}>{y.name}</MenuItem>)}
        </TextField>
        <TextField size="small" type="date" label="Month from" value={from} onChange={e => setFrom(e.target.value)} slotProps={{ inputLabel: { shrink: true } }} />
        <TextField size="small" type="date" label="Month to" value={to} onChange={e => setTo(e.target.value)} slotProps={{ inputLabel: { shrink: true } }}
          error={dateWrong} helperText={dateWrong ? "Must be after the start" : " "} />
        {kind === "employee" && <TextField size="small" select label="Module" value={module} onChange={e => setModule(e.target.value)}>
          {Object.entries(o.modules).map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}
        </TextField>}
        <TextField size="small" select label="Evidence status" value={status} onChange={e => setStatus(e.target.value)}>
          {STATUSES.map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}
        </TextField>
      </div>
      <div className="platform-switches">
        <FormControlLabel disabled={!c.backup_personal} control={<Switch checked={personal && c.backup_personal} onChange={(_, v) => setPersonal(v)} />} label="Include employee personal details (email, mobile, department, designation)" />
        <FormControlLabel disabled={!c.backup_deleted} control={<Switch checked={deleted && c.backup_deleted} onChange={(_, v) => setDeleted(v)} />} label="Include deleted / archived evidence" />
        <FormControlLabel disabled={!c.backup_videos} control={<Switch checked={videos && c.backup_videos} onChange={(_, v) => setVideos(v)} />} label="Include videos" />
      </div>
      <TextField size="small" type="password" label={o.settings.password_required ? "ZIP password (required)" : "ZIP password (optional)"} value={password} onChange={e => setPassword(e.target.value)}
        autoComplete="new-password" error={passwordShort} sx={{ minWidth: 280 }}
        helperText={passwordShort ? "At least 8 characters" : "AES-256 encryption. The password is not stored: keep it safe to open the ZIP (use 7-Zip or WinRAR)."} />
      <p className="muted">Download links are valid for {o.settings.link_hours} hours; backups are removed after {o.settings.retention_days} days.</p>
      <Button variant="contained" startIcon={<FileArchive size={18} />} onClick={generate}
        disabled={busy || !c.backup_generate || dateWrong || passwordShort || (o.settings.password_required && !password)}>{busy ? "Starting…" : "Generate backup"}</Button>
    </section>
    <section className="content-card">
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}><h3 style={{ margin: 0, flex: 1 }}>Backups</h3>
        <Tooltip title="Refresh"><IconButton aria-label="Refresh backups" onClick={() => void jobs.refetch()}><RefreshCw size={16} /></IconButton></Tooltip></div>
      {jobs.isLoading && <LinearProgress />}
      {jobs.error && <Alert severity="error">{errorMessage(jobs.error)}</Alert>}
      {jobs.data && !jobs.data.length && <p className="muted">No backups yet.</p>}
      {!!jobs.data?.length && <div className="table-scroll"><table className="preview-table"><thead><tr>
        <th>Requested</th>{showCompany && <th>Company</th>}<th>Type</th><th>Status</th><th>Files · size</th><th>Download until</th><th>Actions</th>
      </tr></thead><tbody>
        {jobs.data.map(j => {
          const working = j.status === "Queued" || j.status === "Running";
          return <tr key={j.id}>
            <td style={{ whiteSpace: "nowrap" }}>{when(j.created_at)}<br /><small className="muted">{j.requested_by}</small></td>
            {showCompany && <td>{j.company}</td>}
            <td style={{ whiteSpace: "nowrap" }}>{j.kind === "employee" ? "Employee-wise" : "KPA-wise"}{(j.encrypted || j.options.password) && <Tooltip title="Password protected"><Lock size={14} style={{ marginLeft: 4, verticalAlign: "middle" }} /></Tooltip>}</td>
            <td><Chip size="small" color={STATUS_COLOR[j.status] || "default"} label={j.status} />
              {j.downloads > 0 && <><br /><small className="muted">Downloaded {j.downloads}×</small></>}
              {j.error && <><br /><small className="platform-warn">{j.error}</small></>}</td>
            <td style={{ minWidth: 120 }}>{j.done_files} of {j.total_files}{j.failed_files > 0 && <small className="platform-warn"> · {j.failed_files} failed</small>}
              <br /><small className="muted">{j.size_bytes ? size(j.size_bytes) : `≈ ${size(j.estimated_bytes)}`}</small>
              {working && <LinearProgress variant={j.total_files ? "determinate" : "indeterminate"} value={j.total_files ? (j.done_files * 100) / j.total_files : 0} />}</td>
            <td style={{ whiteSpace: "nowrap" }}>{j.status === "Ready" ? when(j.expires_at) : "—"}</td>
            <td style={{ whiteSpace: "nowrap" }}>
              <Tooltip title={c.backup_download ? "Download" : "Downloading is not enabled for your company"}><span>
                <IconButton aria-label="Download backup" disabled={j.status !== "Ready" || !c.backup_download} onClick={() => void download(j)}><Download size={16} /></IconButton></span></Tooltip>
              <Tooltip title="Delete backup"><span>
                <IconButton color="error" aria-label="Delete backup" disabled={working || j.status === "Deleted" || j.status === "Removed"} onClick={() => setRemoving(j)}><Trash2 size={16} /></IconButton></span></Tooltip>
            </td>
          </tr>;
        })}
      </tbody></table></div>}
    </section>
    <Dialog open={!!removing} onClose={() => !busy && setRemoving(null)} maxWidth="xs" fullWidth>
      <DialogTitle>Delete this backup?</DialogTitle>
      <DialogContent><p>The ZIP file is removed from the server now and cannot be downloaded again. The evidence itself is not affected. This is recorded in the audit log.</p></DialogContent>
      <DialogActions><Button disabled={busy} onClick={() => setRemoving(null)}>Cancel</Button><Button color="error" variant="contained" disabled={busy} onClick={remove}>Delete backup</Button></DialogActions>
    </Dialog>
  </div>;
}

/** Company Admin page: this company's evidence backups only. */
export function EvidenceBackupPage() {
  return <>
    <div className="page-heading"><div><span className="eyebrow">ADMIN</span><h1>Evidence Backup</h1>
      <p className="muted">Export evidence as a ZIP, employee-wise or KPA-wise, with an index. Backups are prepared in the background.</p></div></div>
    <BackupCenter />
  </>;
}
export default EvidenceBackupPage;
