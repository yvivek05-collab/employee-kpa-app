import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Alert, Button, Checkbox, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, MenuItem, TextField } from "@mui/material";
import { ArrowDown, ArrowUp } from "lucide-react";
import { get } from "../../api/client";
import { Card, Empty, Pill } from "./components";
import { ROUTE_COLS, usePmMe, usePmMutate } from "./pm";

const page = (title: string, description: string) => ({ "data-page-eyebrow": "Admin Panel", "data-page-title": title, "data-page-description": description });

type Step = { id: string; key: string; stage_key: string; no: string; name: string; plant: boolean; corporate: boolean; board: boolean; data_field: "Date" | "Amount"; active: boolean; system: boolean };
type StageSteps = { key: string; label: string; steps: Step[] };

/** Admin Panel → Workflow Administration: stage-wise approval processes. */
export function WorkflowAdmin() {
  const { can } = usePmMe();
  const mutate = usePmMutate();
  const { data = [], isLoading, refetch } = useQuery({ queryKey: ["pm", "workflow"], queryFn: () => get<StageSteps[]>("/monitoring/workflow") });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [edit, setEdit] = useState<Partial<Step> | null>(null);
  const editable = can("admin:edit");
  const run = async (fn: () => Promise<{ message: string }>) => {
    setMsg(null);
    try { const r = await fn(); setMsg({ ok: true, text: r.message }); await refetch(); return true; }
    catch (e) { setMsg({ ok: false, text: (e as Error).message }); return false; }
  };
  return (
    <div className="pm-page" {...page("Workflow Administration", "Approval processes of each pre-execution stage, per approval route")}>
      {msg && <Alert severity={msg.ok ? "success" : "error"} onClose={() => setMsg(null)}>{msg.text}</Alert>}
      <Alert severity="info">Saving processes on a project never clears a stage. <b>Clearance</b> is refused until every process that applies to the project's route is recorded. Removed processes stay visible on projects that hold data for them.</Alert>
      {isLoading ? <CircularProgress size={24} /> : data.map((st) => (
        <Card key={st.key} title={st.label} sub={`${st.steps.filter((s) => s.active).length} active processes`}
          actions={editable && <Button size="small" variant="outlined" onClick={() => setEdit({ stage_key: st.key, no: "", name: "", plant: true, corporate: true, board: true, data_field: "Date" })}>Add process</Button>}>
          <div className="pm-table-wrap"><table className="pm-table pm-approval">
            <thead><tr><th>No.</th><th>Process</th>{ROUTE_COLS.map(([k, l]) => <th key={k} className="route">{l}</th>)}<th>Data</th><th /></tr></thead>
            <tbody>{st.steps.map((s, i) => (
              <tr key={s.id} className={s.active ? "" : "na"}>
                <td className="pm-code">{s.no}</td>
                <td>{s.name} {s.system && <Pill tone="blue">system</Pill>} {!s.active && <Pill tone="grey">removed</Pill>}</td>
                {ROUTE_COLS.map(([k]) => <td key={k} className="route">{s[k] ? "●" : "–"}</td>)}
                <td>{s.data_field}</td>
                <td className="actions nowrap">{editable && <>
                  <Button size="small" disabled={i === 0} onClick={() => run(() => mutate("post", `/workflow/${s.id}/move`, { direction: "up" }))}><ArrowUp size={14} /></Button>
                  <Button size="small" disabled={i === st.steps.length - 1} onClick={() => run(() => mutate("post", `/workflow/${s.id}/move`, { direction: "down" }))}><ArrowDown size={14} /></Button>
                  <Button size="small" onClick={() => setEdit(s)}>Edit</Button>
                  {s.active ? !s.system && <Button size="small" color="error" onClick={() => window.confirm(`Remove "${s.name}"?`) && run(() => mutate("delete", `/workflow/${s.id}`))}>Remove</Button>
                    : <Button size="small" onClick={() => run(() => mutate("post", `/workflow/${s.id}/restore`))}>Restore</Button>}
                </>}</td>
              </tr>))}</tbody>
          </table></div>
        </Card>
      ))}
      {edit && <StepDialog step={edit} stages={data} onClose={() => setEdit(null)}
        onSave={async (body) => (await run(() => edit.id ? mutate("put", `/workflow/${edit.id}`, body) : mutate("post", "/workflow", body))) && setEdit(null)} />}
    </div>
  );
}

function StepDialog({ step, stages, onClose, onSave }: { step: Partial<Step>; stages: StageSteps[]; onClose: () => void; onSave: (b: object) => void }) {
  const [f, setF] = useState({ stage_key: step.stage_key || "formulation", no: step.no || "", name: step.name || "", plant: step.plant ?? true, corporate: step.corporate ?? true, board: step.board ?? true, data_field: step.data_field || "Date" });
  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>{step.id ? "Edit approval process" : "Add approval process"}</DialogTitle>
      <DialogContent>
        <div className="pm-form-grid">
          <TextField select label="Stage" value={f.stage_key} disabled={step.system} onChange={(e) => setF({ ...f, stage_key: e.target.value })}>
            {stages.map((s) => <MenuItem key={s.key} value={s.key}>{s.label}</MenuItem>)}
          </TextField>
          <TextField label="No." value={f.no} onChange={(e) => setF({ ...f, no: e.target.value })} />
          <TextField className="full" label="Process name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
          <TextField select label="Data field" value={f.data_field} disabled={step.system} onChange={(e) => setF({ ...f, data_field: e.target.value as "Date" | "Amount" })}>
            <MenuItem value="Date">Date</MenuItem><MenuItem value="Amount">Amount (₹ Cr, gross / net of ITC)</MenuItem>
          </TextField>
          <div className="full">Applies to route:{" "}
            {ROUTE_COLS.map(([k, l]) => <FormControlLabel key={k} control={<Checkbox checked={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.checked })} />} label={l === "Corp." ? "Corporate" : l} />)}</div>
        </div>
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Cancel</Button><Button variant="contained" onClick={() => onSave(f)}>Save</Button></DialogActions>
    </Dialog>
  );
}

/** Admin Panel → Application Settings */
export function MonitoringSettings() {
  const { can } = usePmMe();
  const mutate = usePmMutate();
  const { me } = usePmMe();
  const { data } = useQuery({ queryKey: ["pm", "settings"], queryFn: () => get<{ amr_threshold: number; id_prefix: string; lock_backdated: boolean; appendix_lock_after_publish: boolean; dpr_backdate_days: number; fy_open: string[]; lock_be: boolean; lock_re: boolean; notesheet_retention_days: number; plant_contracts_enabled: boolean; plant_dpr_enabled: boolean; plant_scurve_enabled: boolean; tv_activity_seconds: number }>("/monitoring/settings") });
  const [f, setF] = useState({ amr_threshold: "30", id_prefix: "RSP", lock_backdated: true, appendix_lock_after_publish: true, dpr_backdate_days: "3", fy_open: [] as string[], lock_be: false, lock_re: false, plant_contracts_enabled: false, plant_dpr_enabled: false, plant_scurve_enabled: false, notesheet_retention_days: "30", tv_activity_seconds: "5" }), [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => { if (data) setF({ amr_threshold: String(data.amr_threshold), id_prefix: data.id_prefix, lock_backdated: data.lock_backdated, appendix_lock_after_publish: data.appendix_lock_after_publish, dpr_backdate_days: String(data.dpr_backdate_days), fy_open: data.fy_open, lock_be: data.lock_be, lock_re: data.lock_re, plant_contracts_enabled: data.plant_contracts_enabled, plant_dpr_enabled: data.plant_dpr_enabled, plant_scurve_enabled: data.plant_scurve_enabled, notesheet_retention_days: String(data.notesheet_retention_days), tv_activity_seconds: String(data.tv_activity_seconds ?? 5) }); }, [data]);
  const fys = me ? [-3, -2, -1, 0, 1, 2].map((d) => { const y = Number(me.fy.slice(0, 4)) + d; return `${y}-${String((y + 1) % 100).padStart(2, "0")}`; }) : [];
  const save = async () => {
    try { const r = await mutate("put", "/settings", { ...f, tv_activity_seconds: Number(f.tv_activity_seconds), amr_threshold: Number(f.amr_threshold), dpr_backdate_days: Number(f.dpr_backdate_days) || 0, notesheet_retention_days: Number(f.notesheet_retention_days) || 30 }); setMsg({ ok: true, text: r.message }); }
    catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
  };
  return (
    <div className="pm-page" {...page("Application Settings", "Classification and Project ID rules")}>
      <Card title="Cost, classification and Project ID" sub="Report cost = Stage-2 gross cost, else Stage-1, else Formulation amount, else the registered estimate.">
        {msg && <Alert severity={msg.ok ? "success" : "error"} sx={{ mb: 2 }} onClose={() => setMsg(null)}>{msg.text}</Alert>}
        <div className="pm-form-grid">
          <TextField type="number" label="Corporate AMR threshold (₹ Cr, 0–50)" value={f.amr_threshold} onChange={(e) => setF({ ...f, amr_threshold: e.target.value })}
            helperText="Projects whose report cost exceeds this are Corporate AMR; others are Plant Level AMR. New registrations default to the Corporate route above it." inputProps={{ min: 0, max: 50, step: 0.5 }} disabled={!can("admin:edit")} />
          <TextField label="Project ID prefix" value={f.id_prefix} onChange={(e) => setF({ ...f, id_prefix: e.target.value })}
            helperText={`New Project IDs: ${f.id_prefix || "RSP"}/Proj/<YYYY-YYYY>/<NNN>`} disabled={!can("admin:edit")} />
          <FormControlLabel className="full" control={<Checkbox checked={f.lock_backdated} disabled={!can("admin:edit")} onChange={(e) => setF({ ...f, lock_backdated: e.target.checked })} />}
            label="Lock backdated months in the Plant Level AMR Scheme and Plant Level AMR CAPEX actuals (Admin is exempt)" />
          <FormControlLabel className="full" control={<Checkbox checked={f.lock_be} disabled={!can("admin:edit")} onChange={(e) => setF({ ...f, lock_be: e.target.checked })} />}
            label="Lock BE entries of Plant Level AMR projects in CAPEX plans (Admin is exempt)" />
          <FormControlLabel className="full" control={<Checkbox checked={f.lock_re} disabled={!can("admin:edit")} onChange={(e) => setF({ ...f, lock_re: e.target.checked })} />}
            label="Lock RE entries of Plant Level AMR projects in CAPEX plans (Admin is exempt)" />
          {([['plant_contracts_enabled', 'Contract Details & Appendix-2'], ['plant_dpr_enabled', 'DPR'], ['plant_scurve_enabled', 'S-Curve Planning']] as const).map(([key, label]) => <FormControlLabel key={key} className="full" control={<Checkbox checked={f[key]} disabled={!can("admin:edit")} onChange={e => setF({...f, [key]:e.target.checked})}/>} label={`Enable ${label} for Plant Level AMR projects`} />)}
          <FormControlLabel className="full" control={<Checkbox checked={f.appendix_lock_after_publish} disabled={!can("admin:edit")} onChange={(e) => setF({ ...f, appendix_lock_after_publish: e.target.checked })} />}
            label="Lock Appendix-2 once an S-Curve plan is published (Admin override)" />
          <TextField type="number" label="Display Unit activity duration (seconds)" value={f.tv_activity_seconds} onChange={(e) => setF({ ...f, tv_activity_seconds: e.target.value })}
            helperText="Each activity is shown for this many seconds (1–300). Running displays update within five minutes." inputProps={{ min: 1, max: 300, step: 1 }} disabled={!can("admin:edit")} />
          <TextField type="number" label="DPR backdating allowed (days)" value={f.dpr_backdate_days} onChange={(e) => setF({ ...f, dpr_backdate_days: e.target.value })}
            helperText="Users with DPR access can update daily progress and manpower within this many days; administrators can update older entries." inputProps={{ min: 0, max: 365 }} disabled={!can("admin:edit")} />
          <TextField type="number" label="NoteSheet trash retention (days)" value={f.notesheet_retention_days} onChange={(e) => setF({ ...f, notesheet_retention_days: e.target.value })}
            helperText="Items in a user's NoteSheet trash are purged after this many days" inputProps={{ min: 1, max: 3650 }} disabled={!can("admin:edit")} />
          <div className="full"><div className="pm-small pm-muted">Financial years open for S-Curve planning and DPR entry (administrators are exempt)</div>
            {fys.map((y) => <FormControlLabel key={y} label={y} disabled={!can("admin:edit")} control={<Checkbox checked={f.fy_open.includes(y)}
              onChange={(e) => setF({ ...f, fy_open: e.target.checked ? [...f.fy_open, y] : f.fy_open.filter((x) => x !== y) })} />} />)}</div>
        </div>
        {can("admin:edit") && <Button variant="contained" sx={{ mt: 2 }} onClick={save}>Save settings</Button>}
      </Card>
      <NoteSheetFormats />
    </div>
  );
}

type Format = { id: string | null; name: string; template: string; active: boolean };

/** NoteSheet formats (templates offered when composing; {subject} and {project} are filled in). */
function NoteSheetFormats() {
  const { can } = usePmMe();
  const mutate = usePmMutate();
  const { data = [], refetch } = useQuery({ queryKey: ["pm", "ns-formats-admin"], queryFn: () => get<Format[]>("/monitoring/notesheet-formats") });
  const [edit, setEdit] = useState<Format | null>(null), [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const save = async () => {
    if (!edit) return;
    try { await mutate("put", "/notesheet-formats", edit); setEdit(null); setMsg({ ok: true, text: "Format saved" }); await refetch(); }
    catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
  };
  return (
    <Card title="NoteSheet formats" sub="Templates offered when composing a NoteSheet; {subject} and {project} are filled in automatically"
      actions={can("admin:edit") && <Button size="small" variant="outlined" onClick={() => setEdit({ id: null, name: "", template: "", active: true })}>Add format</Button>}>
      {msg && <Alert severity={msg.ok ? "success" : "error"} sx={{ mb: 1 }} onClose={() => setMsg(null)}>{msg.text}</Alert>}
      <table className="pm-table"><thead><tr><th>Format</th><th>Status</th><th /></tr></thead>
        <tbody>{data.map((f) => <tr key={f.id}><td>{f.name}</td><td>{f.active ? <Pill tone="green">active</Pill> : <Pill>inactive</Pill>}</td>
          <td className="actions">{can("admin:edit") && <Button size="small" onClick={() => setEdit(f)}>Edit</Button>}</td></tr>)}</tbody></table>
      {edit && (
        <Dialog open onClose={() => setEdit(null)} maxWidth="md" fullWidth>
          <DialogTitle>{edit.id ? "Edit format" : "Add format"}</DialogTitle>
          <DialogContent>
            <div className="pm-form-grid">
              <TextField className="full" label="Name" value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} />
              <TextField className="full" multiline minRows={8} label="Template" value={edit.template} onChange={(e) => setEdit({ ...edit, template: e.target.value })} />
              <FormControlLabel control={<Checkbox checked={edit.active} onChange={(e) => setEdit({ ...edit, active: e.target.checked })} />} label="Active" />
            </div>
          </DialogContent>
          <DialogActions><Button onClick={() => setEdit(null)}>Cancel</Button><Button variant="contained" disabled={edit.name.trim().length < 2} onClick={save}>Save</Button></DialogActions>
        </Dialog>
      )}
    </Card>
  );
}

type Matrix = { sections: { key: string; label: string; windows: { key: string; label: string }[] }[]; actions: string[]; allProjects: string; roles: { id: string; name: string; codes: string[] }[]; templates: Record<string, string[]> };

/** Admin Panel → Roles & Permissions: Project Monitoring rights of the company's roles (from Users & Roles). */
export function MonitoringPermissions() {
  const { me } = usePmMe();
  const mutate = usePmMutate();
  const { data, isLoading, refetch } = useQuery({ queryKey: ["pm", "permissions"], queryFn: () => get<Matrix>("/monitoring/permissions") });
  const [roleId, setRoleId] = useState(""), [codes, setCodes] = useState<Set<string>>(new Set()), [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const role = data?.roles.find((r) => r.id === roleId);
  useEffect(() => { if (data && !roleId && data.roles[0]) setRoleId(data.roles[0].id); }, [data, roleId]);
  useEffect(() => { setCodes(new Set(role?.codes || [])); }, [role]);
  if (isLoading || !data) return <CircularProgress size={24} />;
  const toggle = (c: string) => setCodes((s) => { const n = new Set(s); n.has(c) ? n.delete(c) : n.add(c); return n; });
  const save = async () => {
    try { const r = await mutate("put", `/permissions/${roleId}`, { codes: [...codes] }); setMsg({ ok: true, text: r.message }); await refetch(); }
    catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
  };
  return (
    <div className="pm-page" {...page("Roles & Permissions", "Project Monitoring rights for the roles created in Users & Roles")}>
      <Card title="Permission matrix" sub="Roles come from Users & Roles. Company administrators always have every Project Monitoring right."
        actions={<>
          <TextField select size="small" label="Role" value={roleId} onChange={(e) => setRoleId(e.target.value)} sx={{ minWidth: 220 }}>
            {data.roles.map((r) => <MenuItem key={r.id} value={r.id}>{r.name}</MenuItem>)}
          </TextField>
          {me?.admin && <TextField select size="small" label="Apply template" value="" onChange={(e) => setCodes(new Set(data.templates[e.target.value]))} sx={{ minWidth: 180 }}>
            {Object.keys(data.templates).map((t) => <MenuItem key={t} value={t}>{t}</MenuItem>)}
          </TextField>}
        </>}>
        {msg && <Alert severity={msg.ok ? "success" : "error"} sx={{ mb: 2 }} onClose={() => setMsg(null)}>{msg.text}</Alert>}
        {!data.roles.length ? <Empty>No roles yet. Create roles in Users & Roles first.</Empty> : (
          <>
            <FormControlLabel control={<Checkbox checked={codes.has(data.allProjects)} disabled={!me?.admin} onChange={() => toggle(data.allProjects)} />}
              label="Access to all projects (otherwise only projects the employee manages or is assigned to)" />
            <div className="pm-table-wrap"><table className="pm-table">
              <thead><tr><th>Module</th><th>Window</th>{data.actions.map((a) => <th key={a} className="route">{a[0].toUpperCase() + a.slice(1)}</th>)}</tr></thead>
              <tbody>{data.sections.flatMap((s) => s.windows.map((w, i) => (
                <tr key={w.key}>
                  <td>{i === 0 ? <b>{s.label}</b> : ""}</td><td>{w.label}</td>
                  {data.actions.map((a) => { const c = `pm.${w.key}.${a}`; return <td key={a} className="route"><Checkbox size="small" checked={codes.has(c)} disabled={!me?.admin} onChange={() => toggle(c)} /></td>; })}
                </tr>)))}</tbody>
            </table></div>
            {me?.admin && <Button variant="contained" sx={{ mt: 2 }} onClick={save}>Save permissions for {role?.name}</Button>}
          </>
        )}
      </Card>
    </div>
  );
}
