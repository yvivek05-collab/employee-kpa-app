import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert, Autocomplete, Button, Checkbox, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel,
  IconButton, MenuItem, Radio, RadioGroup, Tab, Tabs, TextField, Tooltip,
} from "@mui/material";
import { CheckCircle2, Download, History, Pencil, Plus, Power, RotateCcw, Send, Upload, Zap } from "lucide-react";
import { api, get, errorMessage } from "../../api/client";
import { download } from "../../api/download";
import { Lookup } from "../../components/ResourcePage";
import { Heading } from "./EnterprisePage";
import "./role-targets.css";

export type Cycle = { id: string; name: string; start: string; end: string; status: string };
type Kpa = { id: string; code: string; name: string; category: string; unit: string; description: string; evidence_required: boolean };
export type Meta = {
  cycles: Cycle[]; current_cycle_id: string | null; frequencies: string[]; target_types: string[]; evidence: string[];
  access: { manage: boolean; approve: boolean; override: boolean; admin: boolean; hr: boolean; manager: boolean };
  roles?: { id: string; name: string }[]; departments?: { id: string; name: string; code: string }[]; kpas?: Kpa[];
};
type Line = {
  id: string; version: number; cycle_id: string; department_key: string; department: string; role_id: string; role: string; kpa_id: string;
  kpa_code: string; kpa_name: string; kpa_category: string; target_description: string; frequency: string; target_type: string;
  target_value: string; unit: string; weightage: string; measurement_method: string; evidence_requirement: string; evidence_note: string;
  effective_from: string; effective_to: string | null; status: string; revision_no: number; approval_remarks: string | null;
  duplicate_override: string | null; weightage_override: string | null; pending_revision: boolean; approved_by: string | null; updated_by: string | null;
};
type Group = { role_id: string; role: string; department_key: string; department: string; lines: number; total: string; ok: boolean;
  statuses: Record<string, number>; incomplete: number; override: string | null };
type Revision = { id: string; line_id: string; kpa_code: string; kpa_name: string; role: string; department: string; changes: Record<string, [unknown, unknown]>;
  apply_mode: string; effective_from: string; reason: string; status: string; requested_by: string; requested_at: string; decided_by: string | null;
  decision_remarks: string | null; affected_employees: number };
export type Exception = { id: string; employee_id: string; employee_number: string; employee_name: string; kpa_code: string; kpa_name: string;
  original_target: string; original_weightage: string; revised_target: string; revised_weightage: string | null; effective_from: string;
  effective_to: string | null; reason: string; status: string; requested_by: string; recommended_by: string | null; approved_by: string | null;
  approval_ref: string | null; decision_remarks: string | null; recommendation_remarks: string | null; version: number;
  can_recommend: boolean; can_approve: boolean };
type AuditRow = { id: string; at: string; user: string; role: string; action: string; entity: string; old: unknown; new: unknown; reason: string | null; approval_ref: string | null };

export const STATUS_COLOR: Record<string, "default" | "info" | "warning" | "success" | "error" | "primary"> = {
  Draft: "default", Submitted: "warning", Approved: "info", Active: "success", Inactive: "error",
  "Pending Recommendation": "warning", Recommended: "info", Rejected: "error", Withdrawn: "default", Pending: "warning",
  Role: "success", Exception: "warning", Legacy: "info",
};
const ALL = "ALL";
const flat = (v: unknown): string => v == null ? "" : typeof v === "object" ? Object.entries(v as Record<string, unknown>).map(([k, x]) => `${k}: ${typeof x === "object" ? JSON.stringify(x) : x}`).join("; ") : String(v);
const fmtDate = (s?: string | null) => (s ? new Date(s.length <= 10 ? s + "T00:00:00" : s).toLocaleDateString("en-IN") : "—");
const fmtTime = (s?: string | null) => (s ? new Date(s).toLocaleString("en-IN") : "—");

export function useNotice() {
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const cache = useQueryClient();
  const run = async (fn: () => Promise<string | void>, after?: () => void) => {
    setBusy(true); setNotice(null);
    try {
      const text = await fn();
      if (text) setNotice({ ok: true, text });
      await cache.invalidateQueries({ queryKey: ["role-targets"] });
      after?.();
      return true;
    } catch (e) { setNotice({ ok: false, text: errorMessage(e) }); return false; } finally { setBusy(false); }
  };
  const view = notice && <Alert severity={notice.ok ? "success" : "error"} onClose={() => setNotice(null)} sx={{ mb: 2, whiteSpace: "pre-line" }}>{notice.text}</Alert>;
  return { run, busy, view, setNotice };
}

/** HR / Admin: the central Role–KPA–Target Master with activation, revisions, exceptions, bulk upload, dashboards and audit. */
export function RoleTargetMaster() {
  const meta = useQuery({ queryKey: ["role-targets", "meta"], queryFn: () => get<Meta>("/performance/targets/role/meta") });
  const [tab, setTab] = useState(0);
  const [cycle, setCycle] = useState("");
  useEffect(() => { if (!cycle && meta.data?.current_cycle_id) setCycle(meta.data.current_cycle_id); }, [meta.data, cycle]);
  if (meta.isLoading) return <CircularProgress />;
  if (meta.error) return <Alert severity="error">{errorMessage(meta.error)}</Alert>;
  const m = meta.data!;
  if (!m.access.hr) return <Alert severity="warning">Only HR / Admin can open the Role–KPA–Target Master. Your own targets are under Key Performance Area → My Targets.</Alert>;
  const tabs = ["Dashboard", "Role–KPA–Target Master", "Target Revisions", "Employee Exceptions", "Bulk Upload / Download", "Audit Trail", ...(m.access.admin ? ["HR Access"] : [])];
  return (
    <>
      <Heading title="Role–KPA–Target Master" description="KPAs, weightages and targets are set once per Role and Financial Year; every employee holding the role inherits them automatically." />
      <div className="content-card">
        <div className="rt-filters">
          <TextField select size="small" label="Financial Year" value={cycle} onChange={(e) => setCycle(e.target.value)}>
            {m.cycles.map((c) => <MenuItem key={c.id} value={c.id}>{c.name}</MenuItem>)}
          </TextField>
          {!m.cycles.length && <Alert severity="info">Create the financial year in System Settings first.</Alert>}
        </div>
        <Tabs value={tab} onChange={(_, v: number) => setTab(v)} variant="scrollable" scrollButtons="auto" sx={{ mb: 2 }}>
          {tabs.map((t) => <Tab key={t} label={t} />)}
        </Tabs>
        {cycle && tab === 0 && <Dashboard cycle={cycle} />}
        {cycle && tab === 1 && <Master meta={m} cycle={cycle} />}
        {cycle && tab === 2 && <Revisions meta={m} cycle={cycle} />}
        {cycle && tab === 3 && <Exceptions meta={m} cycle={cycle} />}
        {cycle && tab === 4 && <Bulk meta={m} cycle={cycle} />}
        {tab === 5 && <AuditTrail />}
        {tab === 6 && m.access.admin && <HrAccess />}
      </div>
    </>
  );
}
export default RoleTargetMaster;

// ------------------------------------------------------------------ master
const emptyForm = (m: Meta, cycle: string) => ({
  cycle_id: cycle, department_id: "", role_id: "", kpa_id: "", target_description: "", frequency: "Monthly", target_type: "Number",
  target_value: "", unit: "", weightage: "", measurement_method: "", evidence_requirement: "", evidence_note: "",
  effective_from: m.cycles.find((c) => c.id === cycle)?.start || "", effective_to: "", override_reason: "",
});
type Form = ReturnType<typeof emptyForm>;

function Master({ meta, cycle }: { meta: Meta; cycle: string }) {
  const [role, setRole] = useState(""), [dept, setDept] = useState(""), [status, setStatus] = useState(""), [q, setQ] = useState("");
  const params = { cycle_id: cycle, role_id: role || undefined, department_key: dept || undefined, status: status || undefined, q: q || undefined };
  const data = useQuery({ queryKey: ["role-targets", "lines", params], queryFn: () => get<{ rows: Line[]; groups: Group[] }>("/performance/targets/role/lines", params) });
  const { run, busy, view } = useNotice();
  const [editing, setEditing] = useState<{ line: Line | null; form: Form } | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [decision, setDecision] = useState<{ line: Line; action: string; remarks: string } | null>(null);
  const [revising, setRevising] = useState<{ line: Line; form: Record<string, string> } | null>(null);
  const [activating, setActivating] = useState<{ group: Group; reason: string } | null>(null);
  const [history, setHistory] = useState<Line | null>(null);
  const a = meta.access;
  const openNew = () => { setWarnings([]); setEditing({ line: null, form: emptyForm(meta, cycle) }); };
  const openEdit = (l: Line) => {
    setWarnings([]);
    setEditing({ line: l, form: { cycle_id: l.cycle_id, department_id: l.department_key === ALL ? "" : l.department_key, role_id: l.role_id, kpa_id: l.kpa_id,
      target_description: l.target_description, frequency: l.frequency, target_type: l.target_type, target_value: l.target_value, unit: l.unit,
      weightage: l.weightage, measurement_method: l.measurement_method, evidence_requirement: l.evidence_requirement, evidence_note: l.evidence_note,
      effective_from: l.effective_from, effective_to: l.effective_to || "", override_reason: "" } });
  };
  const payload = (f: Form, l: Line | null) => ({ ...f, department_id: f.department_id || null, effective_to: f.effective_to || null,
    effective_from: f.effective_from || null, unit: f.unit || null, evidence_requirement: f.evidence_requirement || null,
    override_reason: f.override_reason || null, version: l?.version ?? null });
  const save = async () => {
    if (!editing) return;
    const body = payload(editing.form, editing.line);
    // Duplicate / similar KPA check first; an override reason is needed to save despite warnings.
    try {
      const check = (await api.post("/performance/targets/role/lines/check", body, { params: editing.line ? { line_id: editing.line.id } : {} })).data.data;
      setWarnings(check.warnings);
      if (check.warnings.length && !editing.form.override_reason.trim()) return;
    } catch (e) { setWarnings([]); return run(async () => { throw e; }); }
    await run(async () => {
      const r = editing.line ? await api.put(`/performance/targets/role/lines/${editing.line.id}`, body) : await api.post("/performance/targets/role/lines", body);
      return r.data.message;
    }, () => setEditing(null));
  };
  const lineAction = (l: Line, action: string, remarks = "") => run(async () => (await api.post(`/performance/targets/role/lines/${l.id}/action/${action}`, { remarks: remarks || null, version: l.version })).data.message, () => setDecision(null));
  const rows = data.data?.rows || [];
  const groups = data.data?.groups || [];
  const kpaOptions = meta.kpas || [];
  const f = editing?.form;
  const setF = (patch: Partial<Form>) => setEditing((e) => e && { ...e, form: { ...e.form, ...patch } });
  const chosenKpa = kpaOptions.find((k) => k.id === f?.kpa_id) || null;
  return (
    <>
      {view}
      <div className="rt-filters">
        <TextField select size="small" label="Role" value={role} onChange={(e) => setRole(e.target.value)}>
          <MenuItem value="">All roles</MenuItem>{meta.roles?.map((r) => <MenuItem key={r.id} value={r.id}>{r.name}</MenuItem>)}
        </TextField>
        <TextField select size="small" label="Department" value={dept} onChange={(e) => setDept(e.target.value)}>
          <MenuItem value="">Any</MenuItem><MenuItem value={ALL}>All departments (common)</MenuItem>
          {meta.departments?.map((d) => <MenuItem key={d.id} value={d.id}>{d.name}</MenuItem>)}
        </TextField>
        <TextField select size="small" label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
          <MenuItem value="">All statuses</MenuItem>{["Draft", "Submitted", "Approved", "Active", "Inactive"].map((s) => <MenuItem key={s} value={s}>{s}</MenuItem>)}
        </TextField>
        <TextField size="small" label="Search KPA / role" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="rt-actions">
          <Button variant="outlined" startIcon={<Download size={16} />} onClick={() => run(() => download("/performance/targets/role/export.xlsx", "role-kpa-target-master.xlsx", { cycle_id: cycle }))}>Download</Button>
          {a.manage && <Button variant="contained" startIcon={<Plus size={16} />} onClick={openNew}>Add KPA to role</Button>}
        </div>
      </div>
      {groups.length > 0 && <>
        <div className="rt-muted" style={{ marginBottom: 6 }}>Weightage per Role + Department (department lines plus common lines). A role mapping is activated only at 100% unless an authorised Admin overrides.</div>
        <div className="rt-groups">
          {groups.map((g) => (
            <div key={g.role_id + g.department_key} className={"rt-group " + (g.ok ? "good" : "bad")}>
              <strong>{g.role}</strong>
              <span className="rt-muted">{g.department} · {g.lines} KPA(s)</span>
              <span>Total weightage <b>{g.total}%</b> {g.ok ? <Chip size="small" color="success" label="OK" /> : <Chip size="small" color="error" label={Number(g.total) < 100 ? "Below 100%" : "Above 100%"} />}</span>
              <span className="rt-muted">{Object.entries(g.statuses).map(([k, v]) => `${k}: ${v}`).join(" · ")}{g.incomplete ? ` · ${g.incomplete} incomplete` : ""}</span>
              {a.approve && (g.statuses.Approved || 0) > 0 && <Button size="small" variant="contained" startIcon={<Zap size={14} />} onClick={() => setActivating({ group: g, reason: "" })}>Activate</Button>}
            </div>
          ))}
        </div>
      </>}
      {data.isLoading ? <CircularProgress size={24} /> : data.error ? <Alert severity="error">{errorMessage(data.error)}</Alert> : (
        <div className="rt-table-wrap">
          <table className="rt-table">
            <thead><tr><th>Role</th><th>Department</th><th>KPA</th><th>Target</th><th className="num">Weightage</th><th>Frequency</th><th>Evidence</th><th>Effective</th><th>Status</th><th>Actions</th></tr></thead>
            <tbody>
              {rows.length === 0 && <tr><td colSpan={10} className="rt-muted">No KPAs mapped yet for this selection.</td></tr>}
              {rows.map((l) => (
                <tr key={l.id}>
                  <td>{l.role}</td>
                  <td>{l.department}</td>
                  <td><b>{l.kpa_code}</b> {l.kpa_name}<div className="rt-muted">{l.kpa_category}{l.target_description ? ` · ${l.target_description}` : ""}</div>
                    {l.duplicate_override && <Tooltip title={l.duplicate_override}><Chip size="small" color="warning" variant="outlined" label="Duplicate override" /></Tooltip>}</td>
                  <td>{l.target_value} {l.unit}<div className="rt-muted">{l.target_type}{l.measurement_method ? ` · ${l.measurement_method}` : ""}</div></td>
                  <td className="num">{l.weightage}%</td>
                  <td>{l.frequency}</td>
                  <td>{l.evidence_requirement}</td>
                  <td>{fmtDate(l.effective_from)} – {l.effective_to ? fmtDate(l.effective_to) : "year end"}</td>
                  <td><Chip size="small" color={STATUS_COLOR[l.status]} label={l.status} /> <span className="rt-muted">v{l.revision_no}</span>
                    {l.pending_revision && <div><Chip size="small" variant="outlined" color="warning" label="Revision pending" /></div>}
                    {l.approval_remarks && <div className="rt-muted">{l.approval_remarks}</div>}</td>
                  <td style={{ whiteSpace: "nowrap" }}>
                    {a.manage && l.status === "Draft" && <><Tooltip title="Edit"><IconButton size="small" onClick={() => openEdit(l)}><Pencil size={15} /></IconButton></Tooltip>
                      <Tooltip title="Submit for approval"><IconButton size="small" disabled={busy} onClick={() => lineAction(l, "submit")}><Send size={15} /></IconButton></Tooltip></>}
                    {a.approve && l.status === "Submitted" && <><Tooltip title="Approve"><IconButton size="small" color="success" onClick={() => setDecision({ line: l, action: "approve", remarks: "" })}><CheckCircle2 size={15} /></IconButton></Tooltip></>}
                    {a.approve && (l.status === "Submitted" || l.status === "Approved") && <Tooltip title="Return to draft"><IconButton size="small" onClick={() => setDecision({ line: l, action: "return", remarks: "" })}><RotateCcw size={15} /></IconButton></Tooltip>}
                    {a.manage && (l.status === "Approved" || l.status === "Active") && !l.pending_revision && <Tooltip title="Revise target"><IconButton size="small" onClick={() => setRevising({ line: l, form: { target_value: l.target_value, weightage: l.weightage, frequency: l.frequency, target_type: l.target_type, unit: l.unit, target_description: l.target_description, measurement_method: l.measurement_method, evidence_requirement: l.evidence_requirement, apply_mode: "new", effective_from: new Date().toISOString().slice(0, 10), reason: "" } })}><Pencil size={15} /></IconButton></Tooltip>}
                    {a.manage && l.status !== "Inactive" && <Tooltip title="Deactivate"><IconButton size="small" color="error" onClick={() => setDecision({ line: l, action: "deactivate", remarks: "" })}><Power size={15} /></IconButton></Tooltip>}
                    {a.manage && l.status === "Inactive" && <Tooltip title="Reactivate (needs approval)"><IconButton size="small" onClick={() => lineAction(l, "reactivate")}><RotateCcw size={15} /></IconButton></Tooltip>}
                    <Tooltip title="Versions and audit"><IconButton size="small" onClick={() => setHistory(l)}><History size={15} /></IconButton></Tooltip>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Dialog open={!!editing} onClose={() => setEditing(null)} maxWidth="md" fullWidth>
        <DialogTitle>{editing?.line ? "Edit draft line" : "Add KPA to role"}</DialogTitle>
        {f && <DialogContent>
          {view}
          <div className="rt-form">
            <TextField select label="Financial Year" required value={f.cycle_id} onChange={(e) => setF({ cycle_id: e.target.value })}>
              {meta.cycles.map((c) => <MenuItem key={c.id} value={c.id}>{c.name}</MenuItem>)}</TextField>
            <TextField select label="Department / Function" value={f.department_id} onChange={(e) => setF({ department_id: e.target.value })}>
              <MenuItem value="">All departments</MenuItem>{meta.departments?.map((d) => <MenuItem key={d.id} value={d.id}>{d.name}</MenuItem>)}</TextField>
            <TextField select label="Role / Designation" required value={f.role_id} onChange={(e) => setF({ role_id: e.target.value })}
              helperText="Roles created in Users & Roles">{meta.roles?.map((r) => <MenuItem key={r.id} value={r.id}>{r.name}</MenuItem>)}</TextField>
            <Autocomplete className="wide" options={kpaOptions} value={chosenKpa} getOptionLabel={(k) => `${k.code} — ${k.name}`}
              onChange={(_, k) => setF({ kpa_id: k?.id || "", unit: f.unit || k?.unit || "", evidence_requirement: f.evidence_requirement || (k ? (k.evidence_required ? "Mandatory" : "Optional") : "") })}
              renderInput={(p) => <TextField {...p} required label="KPA (from the KPA Library)" helperText={chosenKpa ? `Category: ${chosenKpa.category} · Unit: ${chosenKpa.unit}` : "KPA Code, Name and Category come from the KPA Library"} />} />
            <TextField className="wide" label="Target Description" value={f.target_description} onChange={(e) => setF({ target_description: e.target.value })} multiline />
            <TextField select label="Target Frequency" required value={f.frequency} onChange={(e) => setF({ frequency: e.target.value })}>{meta.frequencies.map((x) => <MenuItem key={x} value={x}>{x}</MenuItem>)}</TextField>
            <TextField select label="Target Type" required value={f.target_type} onChange={(e) => setF({ target_type: e.target.value })}>{meta.target_types.map((x) => <MenuItem key={x} value={x}>{x}</MenuItem>)}</TextField>
            <TextField label="Target Value" required value={f.target_value} onChange={(e) => setF({ target_value: e.target.value })}
              helperText={["Number", "Percentage", "Amount"].includes(f.target_type) ? "A number" : f.target_type === "Milestone" ? "Milestone to achieve" : ""} />
            <TextField label="Unit of Measurement" value={f.unit} onChange={(e) => setF({ unit: e.target.value })} />
            <TextField label="Weightage (%)" required value={f.weightage} onChange={(e) => setF({ weightage: e.target.value })} inputProps={{ inputMode: "decimal" }} />
            <TextField select label="Evidence Requirement" value={f.evidence_requirement} onChange={(e) => setF({ evidence_requirement: e.target.value })}>
              <MenuItem value="">From the KPA Library</MenuItem>{meta.evidence.map((x) => <MenuItem key={x} value={x}>{x}</MenuItem>)}</TextField>
            <TextField className="wide" label={f.target_type === "Formula" ? "Calculation Formula (required)" : "Measurement Method / Calculation Formula"} value={f.measurement_method}
              onChange={(e) => setF({ measurement_method: e.target.value })} helperText={f.target_type === "Formula" ? "e.g. [Actual] / [Target] * 100 — variables: [Actual], [Target], [Previous], [Plan], [Baseline]" : ""} />
            <TextField className="wide" label="Evidence note" value={f.evidence_note} onChange={(e) => setF({ evidence_note: e.target.value })} />
            <TextField type="date" label="Effective From" InputLabelProps={{ shrink: true }} value={f.effective_from} onChange={(e) => setF({ effective_from: e.target.value })} />
            <TextField type="date" label="Effective To" InputLabelProps={{ shrink: true }} value={f.effective_to} onChange={(e) => setF({ effective_to: e.target.value })} />
          </div>
          {warnings.length > 0 && <Alert severity="warning" sx={{ mt: 2 }}>
            Possible duplicate — please check:
            <ul className="rt-warn-list">{warnings.map((w) => <li key={w}>{w}</li>)}</ul>
            {a.override ? <TextField fullWidth size="small" sx={{ mt: 1 }} label="Override reason (authorised Admin)" value={f.override_reason} onChange={(e) => setF({ override_reason: e.target.value })} />
              : <div>Change the entry, or ask an authorised Admin to save it with an override reason.</div>}
          </Alert>}
        </DialogContent>}
        <DialogActions>
          <Button onClick={() => setEditing(null)}>Cancel</Button>
          <Button variant="contained" disabled={busy || !f?.role_id || !f?.kpa_id || !f?.target_value || !f?.weightage} onClick={save}>Save as draft</Button>
        </DialogActions>
      </Dialog>

      <Dialog open={!!decision} onClose={() => setDecision(null)} maxWidth="sm" fullWidth>
        <DialogTitle>{decision && { approve: "Approve line", return: "Return to draft", deactivate: "Deactivate line" }[decision.action]}</DialogTitle>
        <DialogContent>
          {view}
          {decision && <p><b>{decision.line.kpa_code}</b> {decision.line.kpa_name} — {decision.line.role}, {decision.line.department}</p>}
          {decision?.action === "deactivate" && <Alert severity="info" sx={{ mb: 1 }}>New role holders stop receiving this KPA. Existing targets, actuals and evidence are kept.</Alert>}
          <TextField fullWidth multiline minRows={2} label={decision?.action === "approve" ? "Approval remarks (optional)" : "Reason (required)"} value={decision?.remarks || ""}
            onChange={(e) => setDecision((d) => d && { ...d, remarks: e.target.value })} />
        </DialogContent>
        <DialogActions><Button onClick={() => setDecision(null)}>Cancel</Button>
          <Button variant="contained" disabled={busy || (decision?.action !== "approve" && !decision?.remarks.trim())} onClick={() => decision && lineAction(decision.line, decision.action, decision.remarks)}>Confirm</Button></DialogActions>
      </Dialog>

      <Dialog open={!!activating} onClose={() => setActivating(null)} maxWidth="sm" fullWidth>
        <DialogTitle>Activate role mapping</DialogTitle>
        <DialogContent>
          {view}
          {activating && <>
            <p><b>{activating.group.role}</b> — {activating.group.department}. Total weightage <b>{activating.group.total}%</b>.</p>
            <p className="rt-muted">Approved lines become active. Every employee holding this role inherits the KPAs, weightages and targets (monthly targets are locked); employees assigned later inherit automatically.</p>
            {!activating.group.ok && (a.override
              ? <TextField fullWidth multiline label="Override reason (weightage is not 100%)" value={activating.reason} onChange={(e) => setActivating({ ...activating, reason: e.target.value })} />
              : <Alert severity="error">The weightage must total 100%. Only an authorised Admin can activate with an override.</Alert>)}
          </>}
        </DialogContent>
        <DialogActions><Button onClick={() => setActivating(null)}>Cancel</Button>
          <Button variant="contained" disabled={busy || (!!activating && !activating.group.ok && (!a.override || activating.reason.trim().length < 10))}
            onClick={() => activating && run(async () => (await api.post("/performance/targets/role/activate", { cycle_id: cycle, role_id: activating.group.role_id, department_key: activating.group.department_key, override_reason: activating.reason || null })).data.message, () => setActivating(null))}>Activate</Button></DialogActions>
      </Dialog>

      <Dialog open={!!revising} onClose={() => setRevising(null)} maxWidth="md" fullWidth>
        <DialogTitle>Revise target — {revising?.line.kpa_code} {revising?.line.kpa_name}</DialogTitle>
        {revising && <DialogContent>
          {view}
          <Alert severity="info" sx={{ mb: 2 }}>The revision is applied after approval. The previous version, historical targets, actuals, evidence and appraisal records are preserved.</Alert>
          <div className="rt-form">
            {["target_value", "weightage", "unit", "target_description", "measurement_method"].map((k) => (
              <TextField key={k} label={{ target_value: "Target Value", weightage: "Weightage (%)", unit: "Unit", target_description: "Target Description", measurement_method: "Measurement Method / Formula" }[k]}
                className={k === "target_description" || k === "measurement_method" ? "wide" : ""} value={revising.form[k] ?? ""}
                onChange={(e) => setRevising({ ...revising, form: { ...revising.form, [k]: e.target.value } })} />))}
            <TextField select label="Frequency" value={revising.form.frequency} onChange={(e) => setRevising({ ...revising, form: { ...revising.form, frequency: e.target.value } })}>{meta.frequencies.map((x) => <MenuItem key={x} value={x}>{x}</MenuItem>)}</TextField>
            <TextField select label="Target Type" value={revising.form.target_type} onChange={(e) => setRevising({ ...revising, form: { ...revising.form, target_type: e.target.value } })}>{meta.target_types.map((x) => <MenuItem key={x} value={x}>{x}</MenuItem>)}</TextField>
            <TextField type="date" label="Revision effective from" InputLabelProps={{ shrink: true }} value={revising.form.effective_from} onChange={(e) => setRevising({ ...revising, form: { ...revising.form, effective_from: e.target.value } })} />
            <div className="wide">
              <RadioGroup value={revising.form.apply_mode} onChange={(e) => setRevising({ ...revising, form: { ...revising.form, apply_mode: e.target.value } })}>
                <FormControlLabel value="new" control={<Radio />} label="Apply only to employees assigned to the role after the revision date" />
                <FormControlLabel value="all" control={<Radio />} label="Apply to all currently mapped employees (after authorised approval; approved / submitted months are not changed)" />
              </RadioGroup>
            </div>
            <TextField className="wide" required multiline minRows={2} label="Reason for revision" value={revising.form.reason} onChange={(e) => setRevising({ ...revising, form: { ...revising.form, reason: e.target.value } })} helperText="At least 10 characters" />
          </div>
        </DialogContent>}
        <DialogActions><Button onClick={() => setRevising(null)}>Cancel</Button>
          <Button variant="contained" disabled={busy || (revising?.form.reason.trim().length || 0) < 10} onClick={() => revising && run(async () => {
            const { apply_mode, effective_from, reason, ...rest } = revising.form;
            return (await api.post(`/performance/targets/role/lines/${revising.line.id}/revisions`, { ...rest, apply_mode, effective_from, reason })).data.message;
          }, () => setRevising(null))}>Send for approval</Button></DialogActions>
      </Dialog>
      {history && <LineHistory line={history} onClose={() => setHistory(null)} />}
    </>
  );
}

function LineHistory({ line, onClose }: { line: Line; onClose: () => void }) {
  const q = useQuery({ queryKey: ["role-targets", "history", line.id], queryFn: () => get<{ versions: { revision_no: number; snapshot: Record<string, unknown>; apply_mode: string; effective_from: string; reason: string; approved_by: string; approved_at: string }[]; audit: AuditRow[] }>(`/performance/targets/role/lines/${line.id}/history`) });
  return (
    <Dialog open onClose={onClose} maxWidth="lg" fullWidth>
      <DialogTitle>History — {line.kpa_code} {line.kpa_name} ({line.role})</DialogTitle>
      <DialogContent>
        {q.isLoading && <CircularProgress size={22} />}
        {q.data && <>
          <h4>Versions</h4>
          <div className="rt-table-wrap"><table className="rt-table"><thead><tr><th>Version</th><th>Target</th><th className="num">Weightage</th><th>Frequency</th><th>Applies to</th><th>From</th><th>Reason</th><th>Approved</th></tr></thead>
            <tbody>{q.data.versions.map((v) => <tr key={v.revision_no}><td>v{v.revision_no}</td><td>{String(v.snapshot.target_value)} {String(v.snapshot.unit || "")}</td><td className="num">{String(v.snapshot.weightage)}%</td>
              <td>{String(v.snapshot.frequency)}</td><td>{v.apply_mode === "all" ? "All mapped employees" : "New assignments"}</td><td>{fmtDate(v.effective_from)}</td><td>{v.reason}</td><td>{v.approved_by} · {fmtTime(v.approved_at)}</td></tr>)}</tbody></table></div>
          <h4>Audit trail</h4>
          <AuditTable rows={q.data.audit} />
        </>}
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Close</Button></DialogActions>
    </Dialog>
  );
}

function AuditTable({ rows }: { rows: AuditRow[] }) {
  return (
    <div className="rt-table-wrap"><table className="rt-table"><thead><tr><th>Date / time</th><th>User</th><th>Role</th><th>Action</th><th>Old value</th><th>New value</th><th>Reason</th><th>Approval ref</th></tr></thead>
      <tbody>{rows.length === 0 && <tr><td colSpan={8} className="rt-muted">No entries.</td></tr>}
        {rows.map((r) => <tr key={r.id}><td style={{ whiteSpace: "nowrap" }}>{fmtTime(r.at)}</td><td>{r.user}</td><td>{r.role}</td><td>{r.action}</td>
          <td className="rt-muted">{flat(r.old)}</td><td className="rt-muted">{flat(r.new)}</td><td>{r.reason}</td><td>{r.approval_ref}</td></tr>)}</tbody></table></div>
  );
}

// ------------------------------------------------------------------ revisions
function Revisions({ meta, cycle }: { meta: Meta; cycle: string }) {
  const [status, setStatus] = useState("Pending");
  const q = useQuery({ queryKey: ["role-targets", "revisions", cycle, status], queryFn: () => get<Revision[]>("/performance/targets/role/revisions", { cycle_id: cycle, status: status || undefined }) });
  const { run, busy, view } = useNotice();
  const [deciding, setDeciding] = useState<{ r: Revision; action: string; remarks: string; override: string } | null>(null);
  return (
    <>
      {view}
      <div className="rt-filters">
        <TextField select size="small" label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
          <MenuItem value="">All</MenuItem>{["Pending", "Approved", "Rejected", "Withdrawn"].map((s) => <MenuItem key={s} value={s}>{s}</MenuItem>)}
        </TextField>
        <div className="rt-actions"><Button variant="outlined" startIcon={<Download size={16} />} onClick={() => run(() => download("/performance/targets/role/reports/revisions.xlsx", "target-revisions.xlsx", { cycle_id: cycle }))}>Revision history</Button></div>
      </div>
      <div className="rt-table-wrap"><table className="rt-table"><thead><tr><th>KPA</th><th>Role / Department</th><th>Changes</th><th>Applies to</th><th>From</th><th>Reason</th><th>Status</th><th>Actions</th></tr></thead>
        <tbody>{(q.data || []).length === 0 && <tr><td colSpan={8} className="rt-muted">No revisions.</td></tr>}
          {(q.data || []).map((r) => <tr key={r.id}>
            <td><b>{r.kpa_code}</b> {r.kpa_name}</td><td>{r.role}<div className="rt-muted">{r.department}</div></td>
            <td>{Object.entries(r.changes).map(([k, [o, n]]) => <div key={k}>{k.replace(/_/g, " ")}: <s>{String(o ?? "")}</s> → <b>{String(n ?? "")}</b></div>)}</td>
            <td>{r.apply_mode === "all" ? "All mapped employees" : "New assignments only"}</td><td>{fmtDate(r.effective_from)}</td>
            <td>{r.reason}<div className="rt-muted">{r.requested_by} · {fmtTime(r.requested_at)}</div></td>
            <td><Chip size="small" color={STATUS_COLOR[r.status]} label={r.status} />{r.status === "Approved" && r.apply_mode === "all" && <div className="rt-muted">{r.affected_employees} employee(s)</div>}
              {r.decision_remarks && <div className="rt-muted">{r.decision_remarks}</div>}</td>
            <td style={{ whiteSpace: "nowrap" }}>{r.status === "Pending" && <>
              {meta.access.approve && <Button size="small" onClick={() => setDeciding({ r, action: "approve", remarks: "", override: "" })}>Approve</Button>}
              {meta.access.approve && <Button size="small" color="error" onClick={() => setDeciding({ r, action: "reject", remarks: "", override: "" })}>Reject</Button>}
              <Button size="small" onClick={() => run(async () => (await api.post(`/performance/targets/role/revisions/${r.id}/withdraw`, {})).data.message)}>Withdraw</Button></>}</td>
          </tr>)}</tbody></table></div>
      <Dialog open={!!deciding} onClose={() => setDeciding(null)} maxWidth="sm" fullWidth>
        <DialogTitle>{deciding?.action === "approve" ? "Approve revision" : "Reject revision"}</DialogTitle>
        <DialogContent>
          {view}
          <TextField fullWidth multiline sx={{ mt: 1 }} label={deciding?.action === "approve" ? "Remarks (optional)" : "Reason (required)"} value={deciding?.remarks || ""} onChange={(e) => setDeciding((d) => d && { ...d, remarks: e.target.value })} />
          {deciding?.action === "approve" && meta.access.override && <TextField fullWidth sx={{ mt: 2 }} label="Override reason (only if the role's weightage will not total 100%)" value={deciding.override} onChange={(e) => setDeciding((d) => d && { ...d, override: e.target.value })} />}
        </DialogContent>
        <DialogActions><Button onClick={() => setDeciding(null)}>Cancel</Button>
          <Button variant="contained" disabled={busy || (deciding?.action === "reject" && !deciding.remarks.trim())} onClick={() => deciding && run(async () => (await api.post(`/performance/targets/role/revisions/${deciding.r.id}/${deciding.action}`, { remarks: deciding.remarks || null, override_reason: deciding.override || null })).data.message, () => setDeciding(null))}>Confirm</Button></DialogActions>
      </Dialog>
    </>
  );
}

// ------------------------------------------------------------------ exceptions
export function Exceptions({ meta, cycle, employeeId }: { meta: Meta; cycle: string; employeeId?: string }) {
  const [status, setStatus] = useState("");
  const q = useQuery({ queryKey: ["role-targets", "exceptions", cycle, status, employeeId], queryFn: () => get<Exception[]>("/performance/targets/role/exceptions", { cycle_id: cycle, status: status || undefined, employee_id: employeeId }) });
  const { run, busy, view } = useNotice();
  const [raising, setRaising] = useState(false);
  const [deciding, setDeciding] = useState<{ x: Exception; action: string; remarks: string; override: string } | null>(null);
  return (
    <>
      {view}
      <div className="rt-filters">
        <TextField select size="small" label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
          <MenuItem value="">All</MenuItem>{["Pending Recommendation", "Recommended", "Approved", "Rejected", "Withdrawn"].map((s) => <MenuItem key={s} value={s}>{s}</MenuItem>)}
        </TextField>
        <div className="rt-actions">
          {meta.access.hr && <Button variant="outlined" startIcon={<Download size={16} />} onClick={() => run(() => download("/performance/targets/role/reports/exceptions.xlsx", "target-exceptions.xlsx", { cycle_id: cycle }))}>Download</Button>}
          {(meta.access.manage || meta.access.manager) && <Button variant="contained" startIcon={<Plus size={16} />} onClick={() => setRaising(true)}>Raise exception</Button>}
        </div>
      </div>
      <div className="rt-table-wrap"><table className="rt-table"><thead><tr><th>Employee</th><th>KPA</th><th>Original</th><th>Revised</th><th>Period</th><th>Reason</th><th>Status</th><th>Actions</th></tr></thead>
        <tbody>{(q.data || []).length === 0 && <tr><td colSpan={8} className="rt-muted">No exceptions.</td></tr>}
          {(q.data || []).map((x) => <tr key={x.id}>
            <td>{x.employee_name}<div className="rt-muted">{x.employee_number}</div></td><td><b>{x.kpa_code}</b> {x.kpa_name}</td>
            <td>{x.original_target}<div className="rt-muted">{x.original_weightage}%</div></td>
            <td><b>{x.revised_target}</b>{x.revised_weightage && <div className="rt-muted">{x.revised_weightage}%</div>}</td>
            <td>{fmtDate(x.effective_from)} – {x.effective_to ? fmtDate(x.effective_to) : "year end"}</td>
            <td>{x.reason}<div className="rt-muted">Raised by {x.requested_by}</div></td>
            <td><Chip size="small" color={STATUS_COLOR[x.status]} label={x.status} />
              {x.recommended_by && <div className="rt-muted">Recommended: {x.recommended_by}</div>}
              {x.approved_by && <div className="rt-muted">{x.status === "Approved" ? "Approved" : "Decided"}: {x.approved_by}</div>}
              {x.approval_ref && <div className="rt-muted">Ref {x.approval_ref}</div>}
              {(x.decision_remarks || x.recommendation_remarks) && <div className="rt-muted">{x.decision_remarks || x.recommendation_remarks}</div>}</td>
            <td style={{ whiteSpace: "nowrap" }}>
              {x.can_recommend && <Button size="small" onClick={() => setDeciding({ x, action: "recommend", remarks: "", override: "" })}>Recommend</Button>}
              {x.can_approve && <Button size="small" color="success" onClick={() => setDeciding({ x, action: "approve", remarks: "", override: "" })}>Approve</Button>}
              {(x.can_approve || x.can_recommend) && <Button size="small" color="error" onClick={() => setDeciding({ x, action: "reject", remarks: "", override: "" })}>Reject</Button>}
            </td></tr>)}</tbody></table></div>
      {raising && <RaiseException meta={meta} cycle={cycle} employeeId={employeeId} onClose={() => setRaising(false)} />}
      <Dialog open={!!deciding} onClose={() => setDeciding(null)} maxWidth="sm" fullWidth>
        <DialogTitle>{deciding && { recommend: "Recommend exception", approve: "Approve exception", reject: "Reject exception" }[deciding.action]}</DialogTitle>
        <DialogContent>
          {view}
          {deciding && <p>{deciding.x.employee_name} ({deciding.x.employee_number}) — {deciding.x.kpa_code}: {deciding.x.original_target} → <b>{deciding.x.revised_target}</b></p>}
          {deciding?.action === "approve" && deciding.x.status === "Pending Recommendation" && <Alert severity="warning" sx={{ mb: 1 }}>The Reporting Manager has not recommended this yet. Approval needs an authorised override reason.</Alert>}
          <TextField fullWidth multiline label={deciding?.action === "reject" ? "Reason (required)" : "Remarks"} value={deciding?.remarks || ""} onChange={(e) => setDeciding((d) => d && { ...d, remarks: e.target.value })} />
          {deciding?.action === "approve" && deciding.x.status === "Pending Recommendation" && <TextField fullWidth sx={{ mt: 2 }} label="Override reason" value={deciding.override} onChange={(e) => setDeciding((d) => d && { ...d, override: e.target.value })} />}
        </DialogContent>
        <DialogActions><Button onClick={() => setDeciding(null)}>Cancel</Button>
          <Button variant="contained" disabled={busy || (deciding?.action === "reject" && !deciding.remarks.trim())}
            onClick={() => deciding && run(async () => (await api.post(`/performance/targets/role/exceptions/${deciding.x.id}/${deciding.action}`, { remarks: deciding.remarks || null, override_reason: deciding.override || null, version: deciding.x.version })).data.message, () => setDeciding(null))}>Confirm</Button></DialogActions>
      </Dialog>
    </>
  );
}

type EmpRow = { plan_id: string; kpa_code: string; kpa_name: string; target: string | null; weightage: string | null; source: string; line_id: string | null; pending_exception: string | null; unit: string; frequency: string | null };

function RaiseException({ meta, cycle, employeeId, onClose }: { meta: Meta; cycle: string; employeeId?: string; onClose: () => void }) {
  const [employee, setEmployee] = useState(employeeId || "");
  const lines = useQuery({ queryKey: ["role-targets", "emp", employee, cycle], enabled: !!employee,
    queryFn: () => get<{ rows: EmpRow[] }>(`/performance/targets/role/employee/${employee}`, { cycle_id: cycle }) });
  const yearStart = meta.cycles.find((c) => c.id === cycle)?.start || "";
  const [form, setForm] = useState({ plan_id: "", revised_target: "", revised_weightage: "", effective_from: new Date().toISOString().slice(0, 10) < yearStart ? yearStart : new Date().toISOString().slice(0, 10), effective_to: "", reason: "" });
  const { run, busy, view } = useNotice();
  const options = (lines.data?.rows || []).filter((r) => r.line_id && !r.pending_exception);
  const chosen = options.find((r) => r.plan_id === form.plan_id);
  return (
    <Dialog open onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>Raise employee-specific target exception</DialogTitle>
      <DialogContent>
        {view}
        <Alert severity="info" sx={{ mb: 2 }}>An exception changes only this employee's target for the chosen dates. The Role–KPA–Target Master is not modified. The Reporting Manager recommends it and HR / Admin approves it.</Alert>
        <div className="rt-form">
          {!employeeId && <div className="wide"><Lookup field={{ key: "employee", label: "Employee", lookup: "/employees", required: true }} value={employee} onChange={(v) => { setEmployee(v); setForm((f) => ({ ...f, plan_id: "" })); }} /></div>}
          <TextField select className="wide" label="KPA (inherited from the master)" value={form.plan_id} onChange={(e) => setForm({ ...form, plan_id: e.target.value })}
            helperText={employee && lines.data && !options.length ? "This employee has no inherited KPA without a pending exception in this year" : ""}>
            {options.map((r) => <MenuItem key={r.plan_id} value={r.plan_id}>{r.kpa_code} — {r.kpa_name} (target {r.target} {r.unit}, {r.weightage}%)</MenuItem>)}
          </TextField>
          {chosen && <TextField label="Original role target" value={`${chosen.target} ${chosen.unit} · ${chosen.weightage}%`} disabled />}
          <TextField label="Revised target" required value={form.revised_target} onChange={(e) => setForm({ ...form, revised_target: e.target.value })} />
          <TextField label="Revised weightage % (optional)" value={form.revised_weightage} onChange={(e) => setForm({ ...form, revised_weightage: e.target.value })} />
          <TextField type="date" label="Effective From" InputLabelProps={{ shrink: true }} value={form.effective_from} onChange={(e) => setForm({ ...form, effective_from: e.target.value })} />
          <TextField type="date" label="Effective To (optional)" InputLabelProps={{ shrink: true }} value={form.effective_to} onChange={(e) => setForm({ ...form, effective_to: e.target.value })} />
          <TextField className="wide" required multiline minRows={2} label="Reason for change" value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} helperText="At least 10 characters" />
        </div>
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={busy || !form.plan_id || !form.revised_target || form.reason.trim().length < 10}
          onClick={() => run(async () => (await api.post("/performance/targets/role/exceptions", { employee_id: employee, cycle_id: cycle, plan_id: form.plan_id,
            revised_target: form.revised_target, revised_weightage: form.revised_weightage || null, effective_from: form.effective_from, effective_to: form.effective_to || null, reason: form.reason })).data.message, onClose)}>Submit</Button></DialogActions>
    </Dialog>
  );
}

// ------------------------------------------------------------------ bulk upload / download
type UploadResult = { id: string; total: number; success: number; errors: number; dry_run: boolean; results: { row: number; status: string; errors: string[]; values: Record<string, unknown> }[] };

function Bulk({ meta, cycle }: { meta: Meta; cycle: string }) {
  const { run, busy, view } = useNotice();
  const file = useRef<HTMLInputElement>(null);
  const [chosen, setChosen] = useState<File | null>(null);
  const [result, setResult] = useState<UploadResult | null>(null);
  const history = useQuery({ queryKey: ["role-targets", "uploads"], queryFn: () => get<{ id: string; file_name: string; total: number; success: number; errors: number; by: string; at: string }[]>("/performance/targets/role/uploads") });
  const send = (dry: boolean) => chosen && run(async () => {
    const r = await api.post("/performance/targets/role/upload", chosen, { params: { filename: chosen.name, dry_run: dry }, headers: { "Content-Type": "application/octet-stream" } });
    setResult(r.data.data);
    return r.data.message;
  });
  const errorRows = useMemo(() => (result?.results || []).filter((r) => r.status === "Error"), [result]);
  return (
    <>
      {view}
      <p className="rt-muted">Download the template (red headers are mandatory), fill one row per Financial Year + Department + Role + KPA, then validate and upload. Valid rows are saved as Draft; rows with errors are listed with the reason and can be downloaded as an error report.</p>
      <div className="rt-filters">
        <Button variant="outlined" startIcon={<Download size={16} />} onClick={() => run(() => download("/performance/targets/role/template.xlsx", "role-kpa-target-template.xlsx"))}>Download template</Button>
        <Button variant="outlined" startIcon={<Download size={16} />} onClick={() => run(() => download("/performance/targets/role/export.xlsx", "role-kpa-target-master.xlsx", { cycle_id: cycle }))}>Download current master</Button>
        <input ref={file} type="file" accept=".xlsx" hidden onChange={(e) => { setChosen(e.target.files?.[0] || null); setResult(null); }} />
        {meta.access.manage && <>
          <Button variant="outlined" startIcon={<Upload size={16} />} onClick={() => file.current?.click()}>{chosen ? chosen.name : "Choose Excel file"}</Button>
          <Button disabled={!chosen || busy} onClick={() => send(true)}>Validate only</Button>
          <Button variant="contained" disabled={!chosen || busy} onClick={() => send(false)}>Upload</Button>
        </>}
      </div>
      {result && <div className="rt-section">
        <h3>Result {result.dry_run ? "(validation only — nothing saved)" : ""}
          <Chip size="small" label={`${result.total} rows`} /><Chip size="small" color="success" label={`${result.success} OK`} /><Chip size="small" color={result.errors ? "error" : "default"} label={`${result.errors} errors`} />
          {result.errors > 0 && <Button size="small" startIcon={<Download size={14} />} onClick={() => run(() => download(`/performance/targets/role/uploads/${result.id}/report.xlsx`, "upload-errors.xlsx"))}>Error report</Button>}
        </h3>
        <div className="rt-table-wrap"><table className="rt-table"><thead><tr><th>Row</th><th>Status</th><th>Role</th><th>Department</th><th>KPA Code</th><th>Target</th><th className="num">Weightage</th><th>Errors</th></tr></thead>
          <tbody>{result.results.map((r) => <tr key={r.row}><td>{r.row}</td><td><Chip size="small" color={r.status === "Error" ? "error" : "success"} label={r.status} /></td>
            <td>{String(r.values["Role"] ?? "")}</td><td>{String(r.values["Department"] ?? "")}</td><td>{String(r.values["KPA Code"] ?? "")}</td><td>{String(r.values["Target Value"] ?? "")}</td>
            <td className="num">{String(r.values["Weightage"] ?? "")}</td><td style={{ color: "#b91c1c" }}>{r.errors.join("; ")}</td></tr>)}</tbody></table></div>
        {!errorRows.length && !result.dry_run && <Alert severity="success" sx={{ mt: 1 }}>All rows saved as draft. Submit and approve them on the Role–KPA–Target Master tab, then activate each role.</Alert>}
      </div>}
      <div className="rt-section"><h3>Previous uploads</h3>
        <div className="rt-table-wrap"><table className="rt-table"><thead><tr><th>File</th><th>When</th><th>By</th><th className="num">Rows</th><th className="num">OK</th><th className="num">Errors</th><th /></tr></thead>
          <tbody>{(history.data || []).map((u) => <tr key={u.id}><td>{u.file_name}</td><td>{fmtTime(u.at)}</td><td>{u.by}</td><td className="num">{u.total}</td><td className="num">{u.success}</td><td className="num">{u.errors}</td>
            <td>{u.errors > 0 && <Button size="small" onClick={() => run(() => download(`/performance/targets/role/uploads/${u.id}/report.xlsx`, `errors-${u.file_name}`))}>Error report</Button>}</td></tr>)}</tbody></table></div>
      </div>
    </>
  );
}

// ------------------------------------------------------------------ dashboard
type Dash = {
  totals: Record<string, number>;
  role_status: { role_id: string; role: string; lines: number; statuses: Record<string, number>; groups: { department: string; total: string; ok: boolean }[]; holders: number; covered: number; flags: string[] }[];
  department_coverage: { department: string; roles: number; roles_mapped: number; roles_missing: string[]; employees: number; employees_covered: number }[];
  duplicates: { kind: string; detail: string }[]; pending: Record<string, number>;
  achievement_employee: { employee_id: string; employee_number: string; name: string; department: string; roles: string; kpas: number; exceptions: number; achievement_pct: number | null }[];
  achievement_department: { name: string; employees: number; achievement_pct: number | null }[];
  achievement_role: { name: string; employees: number; achievement_pct: number | null }[];
};

function Dashboard({ cycle }: { cycle: string }) {
  const q = useQuery({ queryKey: ["role-targets", "dashboard", cycle], queryFn: () => get<Dash>("/performance/targets/role/dashboard", { cycle_id: cycle }) });
  const { run, view } = useNotice();
  const [coverageRole, setCoverageRole] = useState<{ id: string; name: string } | null>(null);
  if (q.isLoading) return <CircularProgress size={24} />;
  if (q.error) return <Alert severity="error">{errorMessage(q.error)}</Alert>;
  const d = q.data!;
  const xl = (kind: string) => <Tooltip title="Download Excel"><IconButton size="small" onClick={() => run(() => download(`/performance/targets/role/reports/${kind}.xlsx`, `${kind}.xlsx`, { cycle_id: cycle }))}><Download size={15} /></IconButton></Tooltip>;
  const pct = (v: number | null) => (v == null ? "—" : `${v}%`);
  const tiles: [string, string, string][] = [
    ["active", "Active master lines", ""], ["roles", "Roles", ""], ["roles_no_kpa", "Roles with no KPA", d.totals.roles_no_kpa ? "warn" : ""],
    ["roles_weightage_issue", "Weightage ≠ 100%", d.totals.roles_weightage_issue ? "bad" : ""], ["employees_covered", "Employees covered", ""],
    ["exceptions", "Approved exceptions", ""], ["duplicates", "Duplicate alerts", d.totals.duplicates ? "warn" : ""], ["pending", "Pending approvals", d.totals.pending ? "warn" : ""],
  ];
  return (
    <>
      {view}
      <div className="rt-tiles">{tiles.map(([k, label, cls]) => <div key={k} className={"rt-tile " + cls}><b>{d.totals[k] ?? 0}</b><span>{label}</span></div>)}</div>
      <div className="rt-section"><h3>Role-wise mapping status {xl("role_status")}</h3>
        <div className="rt-table-wrap"><table className="rt-table"><thead><tr><th>Role</th><th className="num">KPAs</th><th>Status</th><th>Weightage</th><th className="num">Role holders</th><th className="num">Covered automatically</th><th>Flags</th></tr></thead>
          <tbody>{d.role_status.map((r) => <tr key={r.role_id}><td>{r.role}</td><td className="num">{r.lines}</td><td className="rt-muted">{Object.entries(r.statuses).map(([k, v]) => `${k} ${v}`).join(" · ") || "—"}</td>
            <td>{r.groups.map((g) => <div key={g.department}>{g.department}: <b style={{ color: g.ok ? "#15803d" : "#b91c1c" }}>{g.total}%</b></div>)}</td>
            <td className="num">{r.holders}</td><td className="num">{r.covered > 0 ? <Button size="small" onClick={() => setCoverageRole({ id: r.role_id, name: r.role })}>{r.covered}</Button> : 0}</td>
            <td>{r.flags.map((f) => <Chip key={f} size="small" sx={{ mr: .5 }} color={f === "OK" ? "success" : f === "No KPA" ? "warning" : "error"} label={f} />)}</td></tr>)}</tbody></table></div></div>
      <div className="rt-section"><h3>Department-wise role coverage {xl("department_coverage")}</h3>
        <div className="rt-table-wrap"><table className="rt-table"><thead><tr><th>Department</th><th className="num">Roles held</th><th className="num">Roles mapped</th><th>Roles without a mapping</th><th className="num">Employees</th><th className="num">Covered</th></tr></thead>
          <tbody>{d.department_coverage.length === 0 && <tr><td colSpan={6} className="rt-muted">No role holders yet.</td></tr>}
            {d.department_coverage.map((r) => <tr key={r.department}><td>{r.department}</td><td className="num">{r.roles}</td><td className="num">{r.roles_mapped}</td><td>{r.roles_missing.join(", ") || "—"}</td><td className="num">{r.employees}</td><td className="num">{r.employees_covered}</td></tr>)}</tbody></table></div></div>
      <div className="rt-section"><h3>Pending approvals {xl("pending")}</h3>
        <div className="rt-tiles">{Object.entries(d.pending).map(([k, v]) => <div key={k} className={"rt-tile " + (v ? "warn" : "")}><b>{v}</b><span>{({ lines_submitted: "Lines submitted", lines_approved_not_active: "Approved, not yet active", revisions: "Target revisions", exceptions_recommendation: "Exceptions awaiting RM", exceptions_approval: "Exceptions awaiting HR" } as Record<string, string>)[k] || k}</span></div>)}</div></div>
      <div className="rt-section"><h3>Duplicate KPA alerts {xl("duplicates")}</h3>
        {d.duplicates.length === 0 ? <div className="rt-muted">No duplicates found.</div> : <ul>{d.duplicates.map((x, i) => <li key={i}><Chip size="small" label={x.kind} sx={{ mr: 1 }} />{x.detail}</li>)}</ul>}</div>
      <div className="rt-section"><h3>Target achievement — role-wise {xl("achievement_role")} · department-wise {xl("achievement_department")}</h3>
        <div className="rt-groups">
          {d.achievement_role.map((r) => <div key={"r" + r.name} className="rt-group"><strong>{r.name}</strong><span className="rt-muted">Role · {r.employees} employee(s)</span><span>Average achievement <b>{pct(r.achievement_pct)}</b></span></div>)}
          {d.achievement_department.map((r) => <div key={"d" + r.name} className="rt-group"><strong>{r.name}</strong><span className="rt-muted">Department · {r.employees} employee(s)</span><span>Average achievement <b>{pct(r.achievement_pct)}</b></span></div>)}
        </div></div>
      <div className="rt-section"><h3>Employee-wise achievement {xl("achievement_employee")}</h3>
        <div className="rt-table-wrap"><table className="rt-table"><thead><tr><th>Employee</th><th>Department</th><th>Role(s)</th><th className="num">KPAs</th><th className="num">Exceptions</th><th className="num">Weighted achievement</th></tr></thead>
          <tbody>{d.achievement_employee.map((r) => <tr key={r.employee_id}><td>{r.name}<div className="rt-muted">{r.employee_number}</div></td><td>{r.department}</td><td>{r.roles}</td><td className="num">{r.kpas}</td><td className="num">{r.exceptions}</td><td className="num">{pct(r.achievement_pct)}</td></tr>)}</tbody></table></div></div>
      {coverageRole && <Coverage role={coverageRole} cycle={cycle} onClose={() => setCoverageRole(null)} />}
    </>
  );
}

function Coverage({ role, cycle, onClose }: { role: { id: string; name: string }; cycle: string; onClose: () => void }) {
  const q = useQuery({ queryKey: ["role-targets", "coverage", role.id, cycle], queryFn: () => get<{ employee_id: string; employee_number: string; name: string; department: string; kpas: number; exceptions: number }[]>(`/performance/targets/role/coverage/${role.id}`, { cycle_id: cycle }) });
  return (
    <Dialog open onClose={onClose} maxWidth="md" fullWidth><DialogTitle>Employees covered automatically — {role.name}</DialogTitle>
      <DialogContent>{q.isLoading ? <CircularProgress size={22} /> : <div className="rt-table-wrap"><table className="rt-table"><thead><tr><th>Employee No.</th><th>Name</th><th>Department</th><th className="num">KPAs</th><th className="num">Exceptions</th></tr></thead>
        <tbody>{(q.data || []).map((r) => <tr key={r.employee_id}><td>{r.employee_number}</td><td>{r.name}</td><td>{r.department}</td><td className="num">{r.kpas}</td><td className="num">{r.exceptions}</td></tr>)}</tbody></table></div>}</DialogContent>
      <DialogActions><Button onClick={onClose}>Close</Button></DialogActions></Dialog>
  );
}

// ------------------------------------------------------------------ audit / access
function AuditTrail() {
  const [action, setAction] = useState("");
  const q = useQuery({ queryKey: ["role-targets", "audit", action], queryFn: () => get<AuditRow[]>("/performance/targets/role/audit", { action: action || undefined, limit: 1000 }) });
  const { run, view } = useNotice();
  const cycles = useQuery({ queryKey: ["role-targets", "meta"], queryFn: () => get<Meta>("/performance/targets/role/meta") });
  return (
    <>
      {view}
      <div className="rt-filters">
        <TextField select size="small" label="Action" value={action} onChange={(e) => setAction(e.target.value)}>
          <MenuItem value="">All actions</MenuItem>
          {["line", "role.activated", "revision", "exception", "employee", "upload", "access", "report"].map((x) => <MenuItem key={x} value={x}>{x}</MenuItem>)}
        </TextField>
        <span className="rt-muted">Non-editable record of every create, update, approval, activation, bulk upload, exception, override and revision.</span>
        <div className="rt-actions">{cycles.data?.current_cycle_id && <Button variant="outlined" startIcon={<Download size={16} />} onClick={() => run(() => download("/performance/targets/role/reports/audit.xlsx", "role-target-audit.xlsx", { cycle_id: cycles.data!.current_cycle_id }))}>Download</Button>}</div>
      </div>
      {q.isLoading ? <CircularProgress size={22} /> : <AuditTable rows={q.data || []} />}
    </>
  );
}

function HrAccess() {
  const q = useQuery({ queryKey: ["role-targets", "access"], queryFn: () => get<{ codes: { code: string; label: string }[]; roles: { id: string; name: string; codes: string[] }[] }>("/performance/targets/role/access") });
  const { run, busy, view } = useNotice();
  if (!q.data) return <CircularProgress size={22} />;
  return (
    <>
      {view}
      <p className="rt-muted">Give an HR role (created in Users & Roles) the rights below. Company administrators and the Super Admin always have all of them. Reporting Managers are recognised from the organisation chart.</p>
      <div className="rt-table-wrap"><table className="rt-table"><thead><tr><th>Role</th>{q.data.codes.map((c) => <th key={c.code}>{c.label}</th>)}</tr></thead>
        <tbody>{q.data.roles.map((r) => <tr key={r.id}><td>{r.name}</td>{q.data!.codes.map((c) => <td key={c.code}>
          <Checkbox disabled={busy} checked={r.codes.includes(c.code)} onChange={(e) => run(async () => (await api.put(`/performance/targets/role/access/${r.id}`, { codes: e.target.checked ? [...r.codes, c.code] : r.codes.filter((x) => x !== c.code) })).data.message)} /></td>)}</tr>)}</tbody></table></div>
    </>
  );
}
