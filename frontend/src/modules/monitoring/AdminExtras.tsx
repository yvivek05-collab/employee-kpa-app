import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Autocomplete, Button, Checkbox, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, TextField } from "@mui/material";
import { api, get, errorMessage } from "../../api/client";
import { Card, Empty, Pill } from "./components";
import { usePmMutate, useLookups, useProjects, usePmMe, cr, fmtDate, type PmProject } from "./pm";

/** Admin: add a project straight to Project Monitoring as Ongoing. Only the name is required;
 *  department, Project Manager, cost and schedule can be filled in later when available. */
export function QuickProjectDialog({ open, onClose, onSaved, plantLevel = false }: { plantLevel?: boolean; open: boolean; onClose: () => void; onSaved: (p: PmProject, msg: string) => void }) {
  const { data: lk } = useLookups();
  const mutate = usePmMutate();
  const empty = { name: "", department_id: "", pm: "", cost: "", start: "", finish: "", description: "", note: "", at_no: "", at_date: "", party: "", period: "", unit: "Month", anticipated: "", completed: "" };
  const [f, setF] = useState(empty), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const set = (k: keyof typeof empty) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));
  const scheduled = (() => {
    if (!f.start || !f.period || Number(f.period) < 1) return "";
    const [year, month, day] = f.start.split("-").map(Number);
    const n = Number(f.period);
    const d = f.unit === "Week" ? new Date(Date.UTC(year, month - 1, day + n * 7)) : new Date(Date.UTC(year, month - 1 + n, 1));
    if (f.unit === "Month") d.setUTCDate(Math.min(day, new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0)).getUTCDate()));
    return d.toISOString().slice(0, 10);
  })();
  const save = async () => {
    setBusy(true); setError("");
    try {
      const r = await mutate("post", "/projects/quick", { name: f.name, department_id: f.department_id || null, pm: f.pm || null, cost: f.cost ? Number(f.cost) : null,
        start: f.start || null, finish: plantLevel ? scheduled || null : f.finish || null,
        ...(plantLevel ? {plant_level:true, at_no:f.at_no, at_date:f.at_date || null, party:f.party, implementation_period:Number(f.period) || null, implementation_unit:f.unit, anticipated_finish:f.anticipated || scheduled || null, actual_completion_date:f.completed || null} : {}), description: f.description, note: f.note });
      setF(empty); onSaved(r.data, r.message);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onClose={() => !busy && onClose()} maxWidth="sm" fullWidth>
      <DialogTitle>{plantLevel ? "Add Plant Level AMR project" : "Add ongoing project"}<div className="pm-small pm-muted">Goes straight to Project Monitoring as Ongoing. Complete the available project details.</div></DialogTitle>
      <DialogContent sx={{ display: "grid", gap: 2, pt: "8px !important" }}>
        {error && <Alert severity="error">{error}</Alert>}
        <TextField required label="Project name" value={f.name} onChange={set("name")} inputProps={{ maxLength: 120 }} />
        <Autocomplete options={lk?.departments || []} getOptionLabel={(d) => d.name} value={lk?.departments.find((d) => d.id === f.department_id) || null}
          onChange={(_, d) => setF((x) => ({ ...x, department_id: d?.id || "" }))} renderInput={(p) => <TextField {...p} label="Department (optional)" />} />
        {plantLevel && <>
          <TextField label="A/T No." value={f.at_no} onChange={set("at_no")} />
          <TextField type="date" label="A/T date" value={f.at_date} onChange={set("at_date")} InputLabelProps={{shrink:true}} />
          <TextField label="Executing agency" value={f.party} onChange={set("party")} />
          <TextField required type="number" label="Implementation period" value={f.period} onChange={set("period")} inputProps={{min:1,max:1200,step:1}} />
          <TextField select label="Period unit" value={f.unit} onChange={set("unit")}><MenuItem value="Month">Months</MenuItem><MenuItem value="Week">Weeks</MenuItem></TextField>
          <TextField type="date" label="Anticipated finish" value={f.anticipated || scheduled} onChange={set("anticipated")} InputLabelProps={{shrink:true}} />
          <TextField type="date" label="Actual completion date" value={f.completed} onChange={set("completed")} InputLabelProps={{shrink:true}} />
        </>}
        <Autocomplete options={lk?.employees || []} getOptionLabel={(e) => `${e.name} · ${e.number}`} value={lk?.employees.find((e) => e.id === f.pm) || null}
          onChange={(_, e) => setF((x) => ({ ...x, pm: e?.id || "" }))} renderInput={(p) => <TextField {...p} label="Project Manager (optional)" helperText="The Project Manager can create the project's S-Curve and CAPEX" />} />
        <TextField type="number" label="Estimated cost, ₹ crore (optional)" value={f.cost} onChange={set("cost")} inputProps={{ min: 0, step: "0.01" }} />
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
          <TextField required={plantLevel} type="date" label={plantLevel ? "Schedule start" : "Start (optional)"} value={f.start} onChange={set("start")} InputLabelProps={{ shrink: true }} />
          <TextField required={plantLevel} type="date" label={plantLevel ? "Scheduled completion" : "Scheduled completion (optional)"} value={plantLevel ? scheduled : f.finish} onChange={set("finish")} InputProps={{readOnly:plantLevel}} InputLabelProps={{ shrink: true }} />
        </div>
        <TextField multiline minRows={2} label="Scope / description (optional)" value={f.description} onChange={set("description")} />
        <TextField label="Note (recorded in the project history)" value={f.note} onChange={set("note")} inputProps={{ maxLength: 1000 }} />
      </DialogContent>
      <DialogActions><Button onClick={onClose} disabled={busy}>Cancel</Button><Button variant="contained" onClick={save} disabled={busy || f.name.trim().length < 3 || (plantLevel && (!f.department_id || !f.start || !scheduled))}>Add as Ongoing</Button></DialogActions>
    </Dialog>
  );
}

const selPage = { "data-page-eyebrow": "Admin Panel", "data-page-title": "Plant Level AMR Selection", "data-page-description": "Choose which projects below the AMR threshold are monitored" };

/** Admin Panel → Plant Level AMR Selection (2026-11-20). Projects with a saved contract effective date and a
 *  gross cost (Base cost + Net of ITC) below the AMR threshold are monitored only when ticked here. */
export function MonitorSelection() {
  const cache = useQueryClient();
  const { data: projects = [], isLoading, error } = useProjects();
  const { me } = usePmMe();
  const [q, setQ] = useState(""), [show, setShow] = useState("all"), [busy, setBusy] = useState(""), [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const threshold = me?.settings?.amr_threshold ?? 30;
  const list = projects.filter((p) => !p.dropped && !!p.effectiveDate && p.needsSelection && !p.adminReleased)
    .filter((p) => !q || `${p.displayNo} ${p.code} ${p.name}`.toLowerCase().includes(q.toLowerCase()))
    .filter((p) => show === "all" || (show === "selected") === p.monitorSelected);
  const toggle = async (p: PmProject, selected: boolean) => {
    setBusy(p.id); setMsg(null);
    try { const r = await api.put(`/monitoring/projects/${p.id}/monitor-selection`, { selected }); setMsg({ ok: true, text: r.data.message }); await cache.invalidateQueries({ queryKey: ["pm"] }); }
    catch (e) { setMsg({ ok: false, text: errorMessage(e) }); } finally { setBusy(""); }
  };
  if (error) return <Alert severity="warning">{errorMessage(error)}</Alert>;
  return (
    <div className="pm-page" {...selPage}>
      {msg && <Alert severity={msg.ok ? "success" : "error"} onClose={() => setMsg(null)}>{msg.text}</Alert>}
      <Card title={`Plant Level AMR projects (${list.length})`}
        sub={`Gross cost (Base cost + Net of ITC) below ${threshold} Cr, contract effective date saved. Ticked projects show in Project Monitoring; projects of ${threshold} Cr or more (Corporate AMR) are monitored automatically.`}
        actions={<>
          <TextField size="small" label="Search" value={q} onChange={(e) => setQ(e.target.value)} />
          <TextField size="small" select label="Show" value={show} onChange={(e) => setShow(e.target.value)} sx={{ minWidth: 150 }}>
            <MenuItem value="all">All</MenuItem><MenuItem value="selected">Monitored</MenuItem><MenuItem value="not">Not monitored</MenuItem>
          </TextField></>}>
        {isLoading ? <CircularProgress size={24} /> : (
          <div className="pm-table-wrap"><table className="pm-table">
            <thead><tr><th>Monitor</th><th>Project</th><th className="num">Gross cost</th><th>Contract effective</th><th>Department</th><th>Decided by</th></tr></thead>
            <tbody>{list.map((p) => (
              <tr key={p.id}>
                <td><Checkbox checked={p.monitorSelected} disabled={busy === p.id || !me?.admin} onChange={(_, c) => void toggle(p, c)} inputProps={{ "aria-label": `Monitor ${p.name}` }} /></td>
                <td><b>{p.name}</b><div className="pm-code">{p.displayNo} · {p.pmName}</div></td>
                <td className="num nowrap">{cr(p.grossCost)}</td>
                <td className="nowrap">{fmtDate(p.effectiveDate)}</td>
                <td>{p.dept || "—"}</td>
                <td className="pm-small">{p.selectedBy ? `${p.selectedBy} · ${fmtDate(p.selectedAt)}` : "—"}</td>
              </tr>))}</tbody>
          </table>{!list.length && <Empty>No Plant Level AMR projects with a contract effective date.</Empty>}</div>
        )}
      </Card>
    </div>
  );
}

type Grant = { id: string; user: string; project: string; reason: string; is_active: boolean; granted_by: string; granted_at: string; revoked_by: string | null; revoked_at: string | null };
type Data = { grants: Grant[]; managers: { project: string; manager: string }[]; users: { id: string; name: string }[]; projects: { id: string; label: string }[] };
const page = { "data-page-eyebrow": "Admin Panel", "data-page-title": "Planning Access", "data-page-description": "Who can create CAPEX and S-Curve plans to monitor a project" };

/** Admin Panel → Planning Access: Project Managers plan their own projects; Admin gives the same right to anyone, per project or for all. */
export function PlanningAccess() {
  const cache = useQueryClient();
  const { data, error } = useQuery({ queryKey: ["pm", "planning-access"], queryFn: () => get<Data>("/monitoring/planning-access") });
  const [user, setUser] = useState<{ id: string; name: string } | null>(null), [project, setProject] = useState<{ id: string; label: string } | null>(null);
  const [reason, setReason] = useState(""), [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null), [busy, setBusy] = useState(false);
  const run = async (fn: () => Promise<{ data: { message: string } }>) => {
    setBusy(true);
    try { const r = await fn(); setMsg({ ok: true, text: r.data.message }); setUser(null); setProject(null); setReason(""); await cache.invalidateQueries({ queryKey: ["pm"] }); }
    catch (e) { setMsg({ ok: false, text: errorMessage(e) }); } finally { setBusy(false); }
  };
  if (error) return <Alert severity="warning">{errorMessage(error)}</Alert>;
  if (!data) return <CircularProgress size={24} />;
  return (
    <div className="pm-page" {...page}>
      {msg && <Alert severity={msg.ok ? "success" : "error"} onClose={() => setMsg(null)}>{msg.text}</Alert>}
      <Card title="Give planning access" sub="The person can open the project in Project Monitoring, create and edit its S-Curve plans, create draft CAPEX plans and fill in the project's CAPEX rows and actuals. Approving / locking CAPEX plans stays with CAPEX approvers.">
        <div className="pm-form-grid">
          <Autocomplete options={data.users} getOptionLabel={(u) => u.name} value={user} onChange={(_, u) => setUser(u)} renderInput={(p) => <TextField {...p} required label="Person" />} />
          <Autocomplete options={data.projects} getOptionLabel={(p) => p.label} value={project} onChange={(_, p) => setProject(p)} renderInput={(p) => <TextField {...p} label="Project" helperText="Leave empty for every project" />} />
          <TextField label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} inputProps={{ maxLength: 1000 }} />
        </div>
        <Button variant="contained" sx={{ mt: 1 }} disabled={busy || !user} onClick={() => run(() => api.post("/monitoring/planning-access", { user_id: user!.id, project_id: project?.id || null, reason }))}>Give access</Button>
      </Card>
      <Card title={`Granted by Admin (${data.grants.filter((g) => g.is_active).length} active)`}>
        <div className="pm-table-wrap"><table className="pm-table">
          <thead><tr><th>Person</th><th>Project</th><th>Reason</th><th>Given by</th><th>Status</th><th /></tr></thead>
          <tbody>{data.grants.map((g) => <tr key={g.id}><td>{g.user}</td><td>{g.project}</td><td>{g.reason || "—"}</td><td className="pm-small">{g.granted_by} · {fmtDate(g.granted_at)}</td>
            <td>{g.is_active ? <Pill tone="green">Active</Pill> : <><Pill>Withdrawn</Pill><div className="pm-small pm-muted">{g.revoked_by} · {fmtDate(g.revoked_at)}</div></>}</td>
            <td>{g.is_active && <Button size="small" color="error" disabled={busy} onClick={() => { const note = window.prompt(`Withdraw ${g.user}'s planning access (${g.project})? Note (optional):`); if (note !== null) void run(() => api.post(`/monitoring/planning-access/${g.id}/revoke`, { note })); }}>Withdraw</Button>}</td></tr>)}</tbody>
        </table>{!data.grants.length && <Empty>No planning access given yet.</Empty>}</div>
      </Card>
      <Card title="Project Managers (automatic)" sub="The Project Manager of a project always has planning access to it. Change the manager in the project's details.">
        <div className="pm-table-wrap"><table className="pm-table"><thead><tr><th>Project</th><th>Project Manager</th></tr></thead>
          <tbody>{data.managers.map((m) => <tr key={m.project}><td>{m.project}</td><td>{m.manager}</td></tr>)}</tbody></table>
          {!data.managers.length && <Empty>No project has a Project Manager yet.</Empty>}</div>
      </Card>
    </div>
  );
}
