import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Tab, Tabs, TextField } from "@mui/material";
import { Download, RefreshCw } from "lucide-react";
import { api, get, errorMessage } from "../../api/client";
import { useReporting } from "../../context/ReportingContext";
import { Heading } from "./EnterprisePage";
import { KpaTargetSheet } from "./KpaTargetSheet";
import { UploadHistory } from "../../components/UploadReconcile";
import "./org-extras.css";

type Person = { id: string; name: string; number: string; department_id: string | null };
type Target = {
  id: string; version: number; status: string; target_type: string; target_value: string; unit: string; frequency: string; weightage: string;
  measurement_method: string; effective_from: string; effective_to: string | null; remarks: string; revision_no: number;
  approved: { target_value: string; weightage: string; frequency: string } | null; approved_by: string | null; approved_at: string | null; updated_by: string | null;
};
type ProjectRow = {
  project_id: string | null; project_code: string; project_name: string; kpa_id: string; kpa_code: string; kpa_name: string; uom: string; role_name: string | null;
  manager: Person | null; assigned: Person | null; link_from: string | null; assignment_status: string; note: string; target: Target | null;
};
type ProjectData = { rows: ProjectRow[]; can_manage: boolean; can_approve: boolean; can_reassign: boolean; sync: { created: number; moved?: number } };
type ConsRow = {
  type: string; source: string; kpa_id: string; kpa_code: string; kpa_name: string; uom: string; role_id: string | null; role_name: string;
  department_id: string | null; department_name: string; project_id: string | null; project_code: string; project_name: string; employees: Person[];
  target_value: string | null; unit: string; frequency: string | null; weightage: string | null; period: string; status: string; sheet_annual: number | null; note: string;
};
type ConsData = { rows: ConsRow[]; departments: { id: string; name: string }[] };
type Alerts = {
  missing_pm: { id: string; code: string; name: string }[]; reassign: { project: { id: string; code: string; name: string }; kpa: string; from: string | null; to: string | null }[];
  out_of_scope: { project: { id: string; code: string; name: string } | null; kpa: string; why: string }[]; no_role: string[]; draft_targets: number;
  uploads: { id: string; module: string; file: string; by: string; errors: number; conflicts: number; at: string }[];
};

const STATUS_COLOR: Record<string, "success" | "warning" | "error" | "default" | "info"> = {
  Active: "success", Approved: "success", Assigned: "success", Draft: "warning", Submitted: "info", "Reassignment required": "error", "No Project Manager": "error",
  "Out of scope": "warning", "KPA has no role": "error", "No role target": "default", "No project target": "default", "No role": "error", Inactive: "default",
};
const chip = (s: string) => <Chip size="small" label={s} color={STATUS_COLOR[s] || "default"} variant={STATUS_COLOR[s] ? "filled" : "outlined"} />;

/** Target Management (2026-11-21): the KPA target sheet, every KPA in one consolidated view, Project-Manager KPAs
 *  (Project Monitoring) with their targets and reassignments, and the upload history. */
export function TargetManagementHub({ employeeWise }: { employeeWise?: ReactNode }) {
  const [tab, setTab] = useState(() => { try { return localStorage.getItem("tm-tab") || "sheet"; } catch { return "sheet"; } });
  useEffect(() => { try { localStorage.setItem("tm-tab", tab); } catch { /* per-viewer convenience only */ } }, [tab]);
  return (
    <>
      <Tabs value={tab} onChange={(_, v) => setTab(v)} variant="scrollable" sx={{ mb: 1 }}>
        <Tab value="sheet" label="KPA Target Sheet" />
        <Tab value="all" label="All KPAs (consolidated)" />
        <Tab value="project" label="Project KPAs (Project Manager)" />
        {employeeWise && <Tab value="employee" label="Employee-wise targets" />}
      </Tabs>
      {tab === "sheet" && <KpaTargetSheet />}
      {tab === "all" && <ConsolidatedTargets />}
      {tab === "project" && <ProjectKpas />}
      {tab === "employee" && employeeWise}
    </>
  );
}

function useCycle() {
  const reporting = useReporting();
  const [cycle, setCycle] = useState(reporting.cycleId);
  useEffect(() => { if (reporting.cycleId && !cycle) setCycle(reporting.cycleId); }, [reporting.cycleId, cycle]);
  const picker = (
    <TextField select size="small" label="Financial Year" value={cycle || ""} onChange={(e) => setCycle(e.target.value)} sx={{ minWidth: 170 }}>
      {reporting.cycles.map((c) => <MenuItem key={c.id} value={c.id}>{c.name}</MenuItem>)}
    </TextField>
  );
  return { cycle, picker };
}

function csv(rows: (string | number | null | undefined)[][], name: string) {
  const text = rows.map((r) => r.map((v) => `"${String(v ?? "").replace(/"/g, '""')}"`).join(",")).join("\r\n");
  const url = URL.createObjectURL(new Blob(["﻿" + text], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a"); a.href = url; a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Every KPA in one list: role-based, department-based and project-based lines, plus unassigned KPAs. */
function ConsolidatedTargets() {
  const { cycle, picker } = useCycle();
  const q = useQuery({ queryKey: ["tm-consolidated", cycle], enabled: !!cycle, queryFn: () => get<ConsData>("/performance/project-kpas/consolidated", { cycle_id: cycle }) });
  const [f, setF] = useState<Record<string, string>>({});
  const rows = q.data?.rows || [];
  const opts = (pick: (r: ConsRow) => [string, string][]) => [...new Map(rows.flatMap(pick).filter(([k]) => k)).entries()].sort((a, b) => a[1].localeCompare(b[1]));
  const roles = useMemo(() => opts((r) => [[r.role_id || "", r.role_name]]), [rows]);
  const projects = useMemo(() => opts((r) => [[r.project_id || "", `${r.project_code} · ${r.project_name}`]]), [rows]);
  const people = useMemo(() => opts((r) => r.employees.map((e) => [e.id, `${e.name} (${e.number})`] as [string, string])), [rows]);
  const statuses = useMemo(() => [...new Set(rows.map((r) => r.status))].sort(), [rows]);
  const shown = rows.filter((r) => (!f.type || r.type === f.type) && (!f.dept || r.department_id === f.dept || r.employees.some((e) => e.department_id === f.dept)) &&
    (!f.role || r.role_id === f.role) && (!f.project || r.project_id === f.project) && (!f.emp || r.employees.some((e) => e.id === f.emp)) &&
    (!f.status || r.status === f.status) && (!f.q || `${r.kpa_code} ${r.kpa_name}`.toLowerCase().includes(f.q.toLowerCase())));
  const sel = (key: string, label: string, items: [string, string][], width = 170) => (
    <TextField select size="small" label={label} value={f[key] || ""} onChange={(e) => setF((x) => ({ ...x, [key]: e.target.value }))} sx={{ minWidth: width }}>
      <MenuItem value="">All</MenuItem>{items.map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}
    </TextField>);
  const exportCsv = () => csv([["Type", "KPA Code", "KPA", "Role", "Department", "Project ID", "Project", "Employee(s)", "UOM", "Target", "Frequency", "Weightage", "Period", "Status", "KPA sheet annual", "Source", "Note"],
    ...shown.map((r) => [r.type, r.kpa_code, r.kpa_name, r.role_name, r.department_name, r.project_code, r.project_name, r.employees.map((e) => `${e.name} (${e.number})`).join("; "),
      r.uom, r.target_value, r.frequency, r.weightage, r.period, r.status, r.sheet_annual, r.source, r.note])], "all-kpa-targets.csv");
  return (
    <>
      <Heading title="All KPAs" description="Every KPA for the financial year in one view: role-based and department-based lines from the Role–KPA–Target Master, role mappings without a target, project-based KPAs of each Project Manager (Project Monitoring) and KPAs without a role." />
      <div className="content-card">
        <div className="target-filters" style={{ flexWrap: "wrap" }}>
          {picker}
          {sel("type", "Type", [["Role", "Role"], ["Department", "Department"], ["Project", "Project"], ["Unassigned", "Unassigned"]], 140)}
          {sel("dept", "Department", (q.data?.departments || []).map((d) => [d.id, d.name]))}
          {sel("role", "Role", roles)}
          {sel("emp", "Employee", people, 200)}
          {sel("project", "Project", projects, 200)}
          {sel("status", "Status", statuses.map((s) => [s, s]), 150)}
          <TextField size="small" label="Search KPA" value={f.q || ""} onChange={(e) => setF((x) => ({ ...x, q: e.target.value }))} />
          <span style={{ flex: 1 }} />
          {Object.values(f).some(Boolean) && <Button onClick={() => setF({})}>Clear</Button>}
          <Button startIcon={<Download size={16} />} disabled={!shown.length} onClick={exportCsv}>Download (CSV)</Button>
        </div>
        {q.isLoading ? <CircularProgress size={24} /> : q.error ? <Alert severity="error">{errorMessage(q.error)}</Alert> : (
          <>
            <p className="muted" style={{ margin: "8px 0" }}>{shown.length} of {rows.length} line(s) · Role {rows.filter((r) => r.type === "Role").length} · Department {rows.filter((r) => r.type === "Department").length} · Project {rows.filter((r) => r.type === "Project").length} · Unassigned {rows.filter((r) => r.type === "Unassigned").length}. Role and department targets are set in the Role–KPA–Target Master; project targets on the Project KPAs tab.</p>
            <div className="table-scroll" style={{ maxHeight: "62vh" }}><table className="preview-table">
              <thead><tr><th>Type</th><th style={{ minWidth: 220 }}>KPA</th><th>Role</th><th>Department</th><th>Project</th><th style={{ minWidth: 180 }}>Employee(s)</th><th>Target</th><th>Frequency</th><th>Weightage</th><th>Period</th><th>Status</th><th>KPA sheet annual</th></tr></thead>
              <tbody>{shown.map((r, i) => (
                <tr key={`${r.type}-${r.kpa_id}-${r.role_id}-${r.project_id}-${r.department_id}-${i}`}>
                  <td><Chip size="small" variant="outlined" label={r.type} /></td>
                  <td><strong>{r.kpa_code}</strong> · {r.kpa_name}<div className="muted" style={{ fontSize: 11 }}>{r.source}{r.note ? ` · ${r.note}` : ""}</div></td>
                  <td>{r.role_name || "—"}</td><td>{r.department_name || "—"}</td>
                  <td>{r.project_name ? <>{r.project_code}<div className="muted" style={{ fontSize: 12 }}>{r.project_name}</div></> : "—"}</td>
                  <td>{r.employees.length ? (r.employees.length > 3 ? `${r.employees.slice(0, 3).map((e) => e.name).join(", ")} +${r.employees.length - 3}` : r.employees.map((e) => e.name).join(", ")) : "—"}</td>
                  <td>{r.target_value ? `${r.target_value} ${r.unit || ""}` : "—"}</td><td>{r.frequency || "—"}</td><td>{r.weightage != null ? `${r.weightage}%` : "—"}</td>
                  <td style={{ fontSize: 12 }}>{r.period || "—"}</td><td>{chip(r.status)}</td><td>{r.sheet_annual ?? "—"}</td>
                </tr>))}
                {!shown.length && <tr><td colSpan={12} className="muted">No KPA matches the filters.</td></tr>}
              </tbody></table></div>
          </>)}
      </div>
    </>
  );
}

type MatchItem = { kpa_id: string; code: string; name: string; suffix: string; assigned_to_pm: boolean; current_project_id: string | null; project_id: string | null; project: string | null; manager: string | null; score: number };

/** KPAs named after one project ("… (Caster-IV)"): the system proposes the project; the user confirms. Each confirmed
 *  KPA then goes only to that project's Project Manager (Project Monitoring), not to every holder of a role. */
function MatchProjectKpas({ onClose, onDone }: { onClose: () => void; onDone: (message: string) => void }) {
  const q = useQuery({ queryKey: ["tm-match"], queryFn: () => get<{ items: MatchItem[] }>("/performance/project-kpas/match") });
  const projects = useQuery({ queryKey: ["pm-kpa-projects"], queryFn: () => get<{ id: string; code: string; name: string; manager: string | null }[]>("/performance/project-kpas/projects") });
  const [pick, setPick] = useState<Record<string, string>>({}), [on, setOn] = useState<Record<string, boolean>>({});
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [show, setShow] = useState("todo");
  const items = q.data?.items || [];
  const proj = (id: string) => projects.data?.find((p) => p.id === id);
  const chosen = (i: MatchItem) => pick[i.kpa_id] ?? i.project_id ?? "";
  const done = (i: MatchItem) => !!i.current_project_id && i.current_project_id === chosen(i);
  const checked = (i: MatchItem) => on[i.kpa_id] ?? (!!chosen(i) && !done(i));
  const rows = items.filter((i) => show === "all" || (show === "todo" ? !done(i) && !!chosen(i) : show === "nomatch" ? !chosen(i) || (!i.project_id && !done(i)) : done(i)));
  // Choosing a project for one KPA fills every KPA with the same project text in brackets (not set by hand yet).
  const choose = (i: MatchItem, projectId: string) => {
    const same = items.filter((x) => x.suffix.toLowerCase() === i.suffix.toLowerCase() && (x.kpa_id === i.kpa_id || pick[x.kpa_id] === undefined) && !done(x));
    setPick((p) => ({ ...p, ...Object.fromEntries(same.map((x) => [x.kpa_id, projectId])) }));
    setOn((o) => ({ ...o, ...Object.fromEntries(same.map((x) => [x.kpa_id, !!projectId])) }));
  };
  const selected = items.filter((i) => checked(i) && chosen(i));
  const apply = async () => {
    setBusy(true); setError("");
    try { const r = await api.post("/performance/project-kpas/match", { items: selected.map((i) => ({ kpa_id: i.kpa_id, project_id: chosen(i) })) }); onDone(r.data.message); }
    catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
  return (
    <Dialog open onClose={() => !busy && onClose()} fullWidth maxWidth="lg">
      <DialogTitle>Match project KPAs to their project</DialogTitle>
      <DialogContent>
        <p className="muted" style={{ marginTop: 0 }}>Brackets that are not a project (e.g. “(Project Finance)”, “(Target =100%)”) stay under “No match found” — leave them unticked. KPAs whose name ends with a project in brackets, e.g. “% of DPMS updates on monthly basis (Caster-IV)”. Check the proposed project, change it if needed, and confirm. Each confirmed KPA goes only to that project’s Project Manager in Project Monitoring — not to everyone with the Project Manager role.</p>
        <div className="target-filters" style={{ marginBottom: 8 }}>
          <TextField select size="small" label="Show" value={show} onChange={(e) => setShow(e.target.value)} sx={{ minWidth: 200 }}>
            <MenuItem value="todo">Project found — not linked yet ({items.filter((i) => !done(i) && !!chosen(i)).length})</MenuItem>
            <MenuItem value="nomatch">No match found — choose project ({items.filter((i) => !chosen(i) || (!i.project_id && !done(i))).length})</MenuItem>
            <MenuItem value="done">Already linked ({items.filter(done).length})</MenuItem><MenuItem value="all">All ({items.length})</MenuItem>
          </TextField>
        </div>
        {q.isLoading ? <CircularProgress size={24} /> : q.error ? <Alert severity="error">{errorMessage(q.error)}</Alert> : (
          <div className="table-scroll" style={{ maxHeight: "55vh" }}><table className="preview-table">
            <thead><tr><th><input type="checkbox" aria-label="Select all" checked={rows.length > 0 && rows.every(checked)} onChange={(e) => setOn((o) => ({ ...o, ...Object.fromEntries(rows.map((i) => [i.kpa_id, e.target.checked])) }))} /></th>
              <th>KPA</th><th>Project in the name</th><th style={{ minWidth: 280 }}>Project (Project List)</th><th>Project Manager</th></tr></thead>
            <tbody>{rows.map((i) => {
              const p = proj(chosen(i));
              return (
                <tr key={i.kpa_id}>
                  <td><input type="checkbox" aria-label={`Link ${i.code}`} checked={checked(i)} disabled={!chosen(i)} onChange={(e) => setOn((o) => ({ ...o, [i.kpa_id]: e.target.checked }))} /></td>
                  <td><strong>{i.code}</strong><div style={{ fontSize: 12 }}>{i.name}</div></td>
                  <td>{i.suffix}</td>
                  <td><TextField select size="small" fullWidth value={chosen(i)} onChange={(e) => choose(i, e.target.value)}
                    error={!chosen(i)} helperText={!chosen(i) ? "No match found: choose the project" : done(i) ? "Already linked" : i.project_id === chosen(i) ? `Proposed (${Math.round(i.score * 100)}% match)` : "Chosen by you"} SelectProps={{ displayEmpty: true, MenuProps: { PaperProps: { style: { maxHeight: 360 } } } }}>
                    <MenuItem value=""><em>Choose project</em></MenuItem>
                    {(projects.data || []).map((x) => <MenuItem key={x.id} value={x.id}>{x.code} · {x.name}</MenuItem>)}
                  </TextField></td>
                  <td>{p ? (p.manager || <span style={{ color: "#c62828" }}>Not set in Project Monitoring</span>) : "—"}</td>
                </tr>);
            })}
              {!rows.length && <tr><td colSpan={5} className="muted">Nothing in this view.</td></tr>}
            </tbody></table></div>)}
        {error && <Alert severity="error" sx={{ mt: 1 }}>{error}</Alert>}
      </DialogContent>
      <DialogActions><Button onClick={onClose} disabled={busy}>Cancel</Button>
        <Button variant="contained" disabled={busy || !selected.length} onClick={apply}>Link {selected.length} KPA(s) to their Project Manager</Button></DialogActions>
    </Dialog>
  );
}

type TargetForm = { target_type: string; target_value: string; unit: string; frequency: string; weightage: string; measurement_method: string; effective_from: string; effective_to: string; remarks: string; reason: string };

/** Project → Project Manager (from Project Monitoring) → KPA → target. Reassignments are applied here. */
function ProjectKpas() {
  const { cycle, picker } = useCycle();
  const cache = useQueryClient();
  const q = useQuery({ queryKey: ["tm-project-kpas", cycle], enabled: !!cycle, queryFn: () => get<ProjectData>("/performance/project-kpas", { cycle_id: cycle }) });
  const alerts = useQuery({ queryKey: ["tm-project-alerts", cycle], enabled: !!cycle, queryFn: () => get<Alerts>("/performance/project-kpas/alerts") });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null), [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState<{ row: ProjectRow; form: TargetForm } | null>(null);
  const [moving, setMoving] = useState<{ project_id: string; name: string; date: string; reason: string } | null>(null);
  const [history, setHistory] = useState<{ title: string; rows: { action?: string; by: string | null; at?: string | null; reason: string | null; old?: unknown; new?: Record<string, string> | null }[] } | null>(null);
  const [showLinks, setShowLinks] = useState(false), [matching, setMatching] = useState(false);
  const links = useQuery({ queryKey: ["tm-project-links"], enabled: showLinks, queryFn: () => get<{ id: string; project: string; kpa: string; employee: string; from: string; to: string | null; status: string; reason: string; ended_reason: string | null; by: string | null }[]>("/performance/project-kpas/history") });
  const [f, setF] = useState<Record<string, string>>({});
  const refresh = () => cache.invalidateQueries({ predicate: (x) => String(x.queryKey[0]).startsWith("tm-") });
  const run = async (fn: () => Promise<{ data: { message: string } }>) => {
    setBusy(true); setMsg(null);
    try { const r = await fn(); setMsg({ ok: true, text: r.data.message }); await refresh(); return true; } catch (e) { setMsg({ ok: false, text: errorMessage(e) }); return false; } finally { setBusy(false); }
  };
  const d = q.data, rows = d?.rows || [], a = alerts.data;
  const shown = rows.filter((r) => (!f.status || r.assignment_status === f.status) && (!f.q || `${r.project_code} ${r.project_name} ${r.kpa_code} ${r.kpa_name} ${r.manager?.name || ""}`.toLowerCase().includes(f.q.toLowerCase())));
  const openTarget = (row: ProjectRow) => {
    const t = row.target;
    setEditing({ row, form: { target_type: t?.target_type || "Number", target_value: t?.target_value || "", unit: t?.unit || row.uom, frequency: t?.frequency || "Monthly", weightage: t?.weightage || "",
      measurement_method: t?.measurement_method || "", effective_from: t?.effective_from || "", effective_to: t?.effective_to || "", remarks: t?.remarks || "", reason: "" } });
  };
  const saveTarget = async () => {
    if (!editing || !cycle) return;
    const { row, form } = editing;
    const body = { ...form, cycle_id: cycle, project_id: row.project_id, kpa_id: row.kpa_id, effective_from: form.effective_from || null, effective_to: form.effective_to || null, version: row.target?.version };
    if (await run(() => row.target ? api.put(`/performance/project-kpas/targets/${row.target.id}`, body) : api.post("/performance/project-kpas/targets", body))) setEditing(null);
  };
  const showHistory = async (row: ProjectRow) => {
    if (!row.target) return;
    try { setHistory({ title: `${row.kpa_code} · ${row.project_name}`, rows: await get(`/performance/project-kpas/targets/${row.target.id}/history`) }); } catch (e) { setMsg({ ok: false, text: errorMessage(e) }); }
  };
  const pendingProjects = [...new Map((a?.reassign || []).concat((a?.out_of_scope || []).filter((x) => x.project).map((x) => ({ project: x.project!, kpa: x.kpa, from: null, to: null }))).map((x) => [x.project.id, x.project])).values()];
  return (
    <>
      <Heading title="Project KPAs" description="Project-wise KPAs ticked “Assign to the Project Manager” in the KPA Library go to the Project Manager of each project in Project Monitoring (matched by project, not name). One line per project; targets are set here per project and applied to the manager’s KPA line. When a project gets or changes its Project Manager, the KPA moves to that person automatically from that day; earlier months stay with the previous manager." />
      <div className="content-card">
        <div className="target-filters" style={{ flexWrap: "wrap" }}>
          {picker}
          <TextField select size="small" label="Assignment" value={f.status || ""} onChange={(e) => setF((x) => ({ ...x, status: e.target.value }))} sx={{ minWidth: 190 }}>
            <MenuItem value="">All</MenuItem>{[...new Set(rows.map((r) => r.assignment_status))].sort().map((s) => <MenuItem key={s} value={s}>{s}</MenuItem>)}
          </TextField>
          <TextField size="small" label="Search project / KPA / manager" value={f.q || ""} onChange={(e) => setF((x) => ({ ...x, q: e.target.value }))} sx={{ minWidth: 240 }} />
          <span style={{ flex: 1 }} />
          <Button startIcon={<RefreshCw size={16} />} onClick={() => refresh()}>Refresh from Project Monitoring</Button>
          {d?.can_manage && <Button variant="outlined" onClick={() => setMatching(true)}>Match project KPAs</Button>}
          <Button onClick={() => setShowLinks(true)}>Assignment history</Button>
          <UploadHistory module="kpa_library" title="KPA upload history" />
        </div>
        {msg && <Alert severity={msg.ok ? "success" : "error"} onClose={() => setMsg(null)} sx={{ my: 1 }}>{msg.text}</Alert>}
        {!!(d?.sync.created || d?.sync.moved) && <Alert severity="info" sx={{ my: 1 }}>From Project Monitoring: {d.sync.created || 0} new Project Manager assignment(s){d.sync.moved ? `, ${d.sync.moved} moved to a new Project Manager` : ""}.</Alert>}
        {a && <div style={{ display: "grid", gap: 6, margin: "8px 0" }}>
          {!!a.missing_pm.length && <Alert severity="error"><strong>Projects without a Project Manager ({a.missing_pm.length}):</strong> {a.missing_pm.map((p) => `${p.code} · ${p.name}`).join(", ")}. Set the Project Manager in Project Monitoring; the KPA is assigned automatically.</Alert>}
          {!!a.reassign.length && <Alert severity="warning"><strong>Project Manager removed ({a.reassign.length}) — set a new one in Project Monitoring (the KPA then moves automatically) or end the assignment:</strong> {a.reassign.map((x) => `${x.project.name} — ${x.kpa}: ${x.from || "?"} → ${x.to || "no Project Manager"}`).join("; ")}.
            {d?.can_reassign && <div style={{ marginTop: 6, display: "flex", gap: 6, flexWrap: "wrap" }}>{pendingProjects.map((p) => <Button key={p.id} size="small" variant="outlined" onClick={() => setMoving({ project_id: p.id, name: p.name, date: new Date().toISOString().slice(0, 10), reason: "" })}>Apply for {p.name}</Button>)}</div>}</Alert>}
          {!a.reassign.length && !!a.out_of_scope.length && <Alert severity="warning"><strong>Out of scope ({a.out_of_scope.length}):</strong> {a.out_of_scope.map((x) => `${x.project?.name || "?"} — ${x.kpa} (${x.why})`).join("; ")}.
            {d?.can_reassign && <div style={{ marginTop: 6, display: "flex", gap: 6, flexWrap: "wrap" }}>{pendingProjects.map((p) => <Button key={p.id} size="small" variant="outlined" onClick={() => setMoving({ project_id: p.id, name: p.name, date: new Date().toISOString().slice(0, 10), reason: "" })}>End for {p.name}</Button>)}</div>}</Alert>}
          {!!a.no_role.length && <Alert severity="error"><strong>KPAs without a role:</strong> {a.no_role.join(", ")}. Give each a role in the KPA Library (its classification on the manager’s line).</Alert>}
          {!!a.draft_targets && <Alert severity="info">{a.draft_targets} project target(s) are waiting for approval.</Alert>}
          {!!a.uploads.length && <Alert severity="warning"><strong>Uploads waiting for correction:</strong> {a.uploads.map((u) => `${u.module} · ${u.file} by ${u.by} (${u.errors} errors, ${u.conflicts} conflicts)`).join("; ")}.</Alert>}
        </div>}
        {q.isLoading ? <CircularProgress size={24} /> : q.error ? <Alert severity="error">{errorMessage(q.error)}</Alert> : (
          <div className="table-scroll" style={{ maxHeight: "60vh" }}><table className="preview-table">
            <thead><tr><th>Project ID</th><th>Project</th><th style={{ minWidth: 200 }}>KPA</th><th>Role</th><th>Project Manager (Project Monitoring)</th><th>KPA assigned to</th><th>Assignment</th><th style={{ minWidth: 190 }}>Target ({rows.length ? "selected year" : ""})</th><th /></tr></thead>
            <tbody>{shown.map((r) => {
              const t = r.target;
              return (
                <tr key={`${r.project_id}-${r.kpa_id}`}>
                  <td>{r.project_code || "—"}</td><td>{r.project_name || "—"}</td>
                  <td><strong>{r.kpa_code}</strong> · {r.kpa_name}<div className="muted" style={{ fontSize: 11 }}>{r.uom}</div></td>
                  <td>{r.role_name || "—"}</td>
                  <td>{r.manager ? `${r.manager.name} (${r.manager.number})` : <span style={{ color: "var(--mui-palette-error-main, #c62828)" }}>Not set</span>}</td>
                  <td>{r.assigned ? <>{r.assigned.name}<div className="muted" style={{ fontSize: 11 }}>since {r.link_from}</div></> : "—"}</td>
                  <td>{chip(r.assignment_status)}{r.note && <div className="muted" style={{ fontSize: 11 }}>{r.note}</div>}</td>
                  <td>{t ? <>
                    <div>{t.approved ? <><strong>{t.approved.target_value}</strong> {t.unit} · {t.approved.frequency} · {t.approved.weightage}%</> : <><strong>{t.target_value}</strong> {t.unit} · {t.frequency} · {t.weightage}%</>}</div>
                    {chip(t.status)}{t.approved && t.status === "Draft" && <div className="muted" style={{ fontSize: 11 }}>Change pending: {t.target_value} · {t.weightage}%</div>}
                    <div className="muted" style={{ fontSize: 11 }}>{t.approved_by ? `Approved by ${t.approved_by}` : t.updated_by ? `Set by ${t.updated_by}` : ""}</div></> : <span className="muted">No target</span>}</td>
                  <td style={{ whiteSpace: "nowrap" }}>
                    {r.project_id && d?.can_manage && <Button size="small" disabled={busy} onClick={() => openTarget(r)}>{t ? "Change" : "Set target"}</Button>}
                    {t && t.status === "Draft" && d?.can_approve && <Button size="small" disabled={busy} onClick={() => run(() => api.post(`/performance/project-kpas/targets/${t.id}/approve`, { version: t.version }))}>Approve</Button>}
                    {t && t.status !== "Inactive" && d?.can_approve && <Button size="small" color="warning" disabled={busy} onClick={() => { const reason = window.prompt("Reason for deactivating this target"); if (reason) void run(() => api.post(`/performance/project-kpas/targets/${t.id}/deactivate`, { remarks: reason })); }}>Deactivate</Button>}
                    {t && <Button size="small" onClick={() => showHistory(r)}>History</Button>}
                  </td>
                </tr>);
            })}
              {!shown.length && <tr><td colSpan={9} className="muted">No project KPAs. In the KPA Library, tick “Project-wise KPA” and “Assign to the Project Manager” on a KPA.</td></tr>}
            </tbody></table></div>)}
      </div>
      <Dialog open={!!editing} onClose={() => !busy && setEditing(null)} fullWidth maxWidth="sm">
        <DialogTitle>{editing?.row.target ? "Change" : "Set"} target · {editing?.row.kpa_code} · {editing?.row.project_name}</DialogTitle>
        <DialogContent>
          {editing && <div className="form-grid" style={{ marginTop: 8 }}>
            {([["target_type", "Target type", ["Number", "Percentage", "Amount", "Text", "Milestone", "Formula"]], ["frequency", "Measurement frequency", ["Monthly", "Quarterly", "Half-Yearly", "Annual"]]] as const).map(([k, label, list]) =>
              <TextField key={k} select size="small" label={label} value={editing.form[k]} onChange={(e) => setEditing({ ...editing, form: { ...editing.form, [k]: e.target.value } })}>{list.map((x) => <MenuItem key={x} value={x}>{x}</MenuItem>)}</TextField>)}
            <TextField size="small" required label="Target value" value={editing.form.target_value} onChange={(e) => setEditing({ ...editing, form: { ...editing.form, target_value: e.target.value } })} />
            <TextField size="small" label="Unit" value={editing.form.unit} onChange={(e) => setEditing({ ...editing, form: { ...editing.form, unit: e.target.value } })} />
            <TextField size="small" required label="Weightage (%)" value={editing.form.weightage} onChange={(e) => setEditing({ ...editing, form: { ...editing.form, weightage: e.target.value } })} />
            <TextField size="small" type="date" label="Applicable from" InputLabelProps={{ shrink: true }} value={editing.form.effective_from} onChange={(e) => setEditing({ ...editing, form: { ...editing.form, effective_from: e.target.value } })} helperText="Blank = start of the year" />
            <TextField size="small" type="date" label="Applicable to" InputLabelProps={{ shrink: true }} value={editing.form.effective_to} onChange={(e) => setEditing({ ...editing, form: { ...editing.form, effective_to: e.target.value } })} helperText="Blank = end of the year" />
            <TextField size="small" label="Measurement method / formula" value={editing.form.measurement_method} onChange={(e) => setEditing({ ...editing, form: { ...editing.form, measurement_method: e.target.value } })} />
            <TextField size="small" label="Remarks" value={editing.form.remarks} onChange={(e) => setEditing({ ...editing, form: { ...editing.form, remarks: e.target.value } })} />
            <TextField size="small" label="Reason for the change" value={editing.form.reason} onChange={(e) => setEditing({ ...editing, form: { ...editing.form, reason: e.target.value } })} />
          </div>}
          <p className="muted">Saved as a draft. After approval it is applied to the Project Manager’s KPA line (weightage, approved annual target and locked monthly targets) and follows the line to a new manager on reassignment.</p>
          {msg && !msg.ok && <Alert severity="error">{msg.text}</Alert>}
        </DialogContent>
        <DialogActions><Button onClick={() => setEditing(null)} disabled={busy}>Cancel</Button><Button variant="contained" disabled={busy || !editing?.form.target_value || !editing?.form.weightage} onClick={saveTarget}>Save draft</Button></DialogActions>
      </Dialog>
      <Dialog open={!!moving} onClose={() => !busy && setMoving(null)} fullWidth maxWidth="sm">
        <DialogTitle>Apply reassignment · {moving?.name}</DialogTitle>
        <DialogContent>
          <p>The current assignment ends the day before the effective date: its targets, actuals and evidence stay with the previous Project Manager. The Project Manager now set in Project Monitoring gets the KPA line from the effective date (out-of-scope assignments are only ended).</p>
          {moving && <div className="form-grid">
            <TextField size="small" type="date" label="Effective date" InputLabelProps={{ shrink: true }} value={moving.date} onChange={(e) => setMoving({ ...moving, date: e.target.value })} />
            <TextField size="small" required label="Reason / office order" value={moving.reason} onChange={(e) => setMoving({ ...moving, reason: e.target.value })} />
          </div>}
          {msg && !msg.ok && <Alert severity="error" sx={{ mt: 1 }}>{msg.text}</Alert>}
        </DialogContent>
        <DialogActions><Button onClick={() => setMoving(null)} disabled={busy}>Cancel</Button>
          <Button variant="contained" disabled={busy || !moving?.date || (moving?.reason || "").trim().length < 3} onClick={async () => { if (moving && await run(() => api.post("/performance/project-kpas/reassign", { project_id: moving.project_id, effective_date: moving.date, reason: moving.reason }))) setMoving(null); }}>Apply</Button></DialogActions>
      </Dialog>
      <Dialog open={!!history} onClose={() => setHistory(null)} fullWidth maxWidth="md">
        <DialogTitle>Target history · {history?.title}</DialogTitle>
        <DialogContent><div className="table-scroll"><table className="preview-table"><thead><tr><th>When</th><th>Action</th><th>By</th><th>Values</th><th>Reason</th></tr></thead>
          <tbody>{(history?.rows || []).map((h, i) => <tr key={i}><td>{h.at ? new Date(h.at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : ""}</td><td>{h.action}</td><td>{h.by}</td>
            <td style={{ fontSize: 12 }}>{h.new ? `${h.new.target_value} ${h.new.unit || ""} · ${h.new.frequency} · ${h.new.weightage}% · ${h.new.status}` : ""}</td><td>{h.reason || ""}</td></tr>)}</tbody></table></div></DialogContent>
        <DialogActions><Button onClick={() => setHistory(null)}>Close</Button></DialogActions>
      </Dialog>
      {matching && <MatchProjectKpas onClose={() => setMatching(false)} onDone={async (m) => { setMatching(false); setMsg({ ok: true, text: m }); await refresh(); }} />}
      <Dialog open={showLinks} onClose={() => setShowLinks(false)} fullWidth maxWidth="lg">
        <DialogTitle>Project Manager assignment history</DialogTitle>
        <DialogContent>{links.isLoading ? <CircularProgress size={24} /> : links.error ? <Alert severity="error">{errorMessage(links.error)}</Alert> :
          <div className="table-scroll"><table className="preview-table"><thead><tr><th>Project</th><th>KPA</th><th>Project Manager</th><th>From</th><th>To</th><th>Status</th><th>Reason</th></tr></thead>
            <tbody>{(links.data || []).map((l) => <tr key={l.id}><td>{l.project}</td><td>{l.kpa}</td><td>{l.employee}</td><td>{l.from}</td><td>{l.to || "—"}</td><td>{chip(l.status === "Active" ? "Active" : "Inactive")}</td>
              <td style={{ fontSize: 12 }}>{l.reason}{l.ended_reason ? <div className="muted">{l.ended_reason}</div> : null}</td></tr>)}
              {!(links.data || []).length && <tr><td colSpan={7} className="muted">No assignments yet.</td></tr>}</tbody></table></div>}</DialogContent>
        <DialogActions><Button onClick={() => setShowLinks(false)}>Close</Button></DialogActions>
      </Dialog>
    </>
  );
}
