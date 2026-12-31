import { CompletionCertificate } from "./CompletionCertificate";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, TextField } from "@mui/material";
import { useNavigate } from "react-router-dom";
import { ST, ROUTE_COLS, cr, fmtDate, num, pct, todayIso, useLookups, usePmMe, usePmMutate, useProjects, type PmProject } from "./pm";
import "./pm.css";

export function Card({ title, sub, actions, children }: { title?: ReactNode; sub?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  return (
    <section className="pm-card">
      {(title || actions) && <header className="pm-card-head"><div>{title && <h2>{title}</h2>}{sub && <p>{sub}</p>}</div>{actions && <div className="pm-actions">{actions}</div>}</header>}
      {children}
    </section>
  );
}
export function Kpi({ label, value, foot, tone = "" }: { label: string; value: ReactNode; foot?: ReactNode; tone?: string }) {
  return <div className={`pm-kpi ${tone}`}><span>{label}</span><strong>{value}</strong>{foot && <small>{foot}</small>}</div>;
}
const STATUS_TONE: Record<string, string> = {
  "On Time": "green", "Delay < 1 Yr.": "amber", "Delay > 1 Yr.": "red", "Project Dropped": "grey", "Expected Finish Missing": "amber",
  "Yet To Start": "blue", Completed: "green", Commissioned: "green", Archived: "grey", "Pre-Execution": "blue",
};
export const Pill = ({ tone = "grey", children }: { tone?: string; children: ReactNode }) => <span className={`pm-pill ${tone}`}>{children}</span>;
export const StatusBadge = ({ s }: { s: string }) => <Pill tone={STATUS_TONE[s] || "grey"}>{s}</Pill>;
export const CatBadge = ({ c }: { c: string }) => <Pill tone={c === "Corporate AMR" ? "navy" : "teal"}>{c}</Pill>;
export const StageBadge = ({ p }: { p: PmProject }) => <Pill tone={p.dropped ? "grey" : p.stage >= ST.ONGOING ? "green" : "blue"}>{p.dropped ? "Dropped" : p.stageName}</Pill>;
export const FyBadge = ({ fy }: { fy: PmProject["fyClass"] }) => <Pill tone={fy.color === "green" ? "green" : fy.color === "orange" ? "amber" : "grey"}>{fy.label}</Pill>;
export function Progress({ v }: { v: number }) {
  return <div className="pm-progress" title={pct(v)}><i style={{ width: `${Math.max(0, Math.min(100, v))}%` }} /><span>{pct(v)}</span></div>;
}
export const Empty = ({ children }: { children: ReactNode }) => <div className="pm-empty">{children}</div>;

/** Register or edit a project (the shared Project List record plus its monitoring data). */
export function ProjectFormDialog({ project, open, onClose, onSaved }: { project?: PmProject; open: boolean; onClose: () => void; onSaved?: (p: PmProject) => void }) {
  const { me } = usePmMe();
  const { data: lk } = useLookups();
  const { data: projects = [] } = useProjects();
  const mutate = usePmMutate();
  const [completionDate, setCompletionDate] = useState("");
  const [plant, setPlant] = useState({ at_no: "", at_date: "", executing_agency: "", implementation_period: "", implementation_unit: "" });
  const blank = { name: "", department_id: "", cost: "", start: "", finish: "", pm: "", route: "", expected_finish: "", parent_id: "", description: "", delay_reason: "" };
  const [f, setF] = useState(blank);
  const [error, setError] = useState(""), [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!open) return;
    setError("");
    setCompletionDate(project?.completedOn || "");
    setPlant({ at_no: project?.atNo || "", at_date: project?.loaDate || "", executing_agency: project?.executingAgency || "", implementation_period: project?.implementationPeriod?.toString() || "", implementation_unit: project?.implementationUnit || "" });
    setF(project ? {
      name: project.name, department_id: project.departmentId || "", cost: String(project.cost || ""), start: project.start || "", finish: project.finish || "",
      pm: project.pm || "", route: project.route, expected_finish: project.expectedFinish || project.finish || "", parent_id: project.parentId || "",
      description: project.description, delay_reason: project.delayReason,
    } : { ...blank, pm: lk?.ownEmployee || "" });
  }, [open, project?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k: keyof typeof blank) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value, ...(k === "finish" && (!x.expected_finish || x.expected_finish === x.finish) ? { expected_finish: e.target.value } : {}) }));
  const parents = projects.filter((x) => !x.dropped && x.id !== project?.id);
  const save = async () => {
    if (f.finish && f.expected_finish && f.expected_finish > f.finish && !f.delay_reason.trim()) {
      setError("Enter a reason for delay when expected completion is after scheduled completion."); return;
    }
    setBusy(true); setError("");
    try {
      // Empty department / cost / dates stay "to follow" when editing (Admin-added Ongoing projects).
      const body = { ...f, ...(project?.category === "Plant Level AMR" ? { ...plant, at_date: plant.at_date || null, implementation_period: plant.implementation_period ? Number(plant.implementation_period) : null, implementation_unit: plant.implementation_unit || null } : {}), ...(project?.canRecordCompletion && completionDate ? {actual_completion_date: completionDate} : {}), cost: f.cost ? Number(f.cost) : null, department_id: f.department_id || null, start: f.start || null, finish: f.finish || null, pm: f.pm || null, route: f.route || null, expected_finish: f.expected_finish || null,
        parent_id: f.parent_id || null, ...(project ? { version: project.version } : {}) };
      const r = project ? await mutate("put", `/projects/${project.id}`, body) : await mutate("post", "/projects", body);
      onSaved?.(r.data); onClose();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>{project ? `Edit ${project.code}` : "Register a new project"}</DialogTitle>
      <DialogContent>
        {!project && <Alert severity="info" sx={{ mb: 2 }}>A unique Project ID is generated on save; the project starts at the Registration stage and is added to the company Project List.</Alert>}
        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
        <ProjectFields f={f} set={set} lk={lk} parents={parents} admin={!!me?.admin} threshold={me?.settings.amr_threshold} project={project} />
        {project?.category === "Plant Level AMR" && <div className="pm-form-grid" style={{marginTop: 12}}>
          <TextField label="A/T No." value={plant.at_no} onChange={e => setPlant({...plant, at_no:e.target.value})} />
          <TextField type="date" label="A/T date" value={plant.at_date} onChange={e => setPlant({...plant, at_date:e.target.value})} InputLabelProps={{shrink:true}} />
          <TextField label="Executing agency" value={plant.executing_agency} onChange={e => setPlant({...plant, executing_agency:e.target.value})} inputProps={{maxLength:160}} />
          <TextField type="number" label="Implementation period" value={plant.implementation_period} onChange={e => setPlant({...plant, implementation_period:e.target.value})} inputProps={{min:1,max:1200,step:1}} />
          <TextField select label="Period unit" value={plant.implementation_unit} onChange={e => setPlant({...plant, implementation_unit:e.target.value})}><MenuItem value="">—</MenuItem><MenuItem value="Month">Months</MenuItem><MenuItem value="Week">Weeks</MenuItem></TextField>
        </div>}
        {project && project.stage >= ST.ONGOING && <TextField fullWidth sx={{mt: 1.5}} type="date" label="Actual completion date"
          value={completionDate} disabled={!project.canRecordCompletion} onChange={e => setCompletionDate(e.target.value)}
          InputLabelProps={{shrink:true}} inputProps={{min:f.start || undefined,max:me?.today}}
          helperText={project.canRecordCompletion ? "Saving this date marks the project completed across the application." : undefined} />}
        {project && completionDate && project.category === "Corporate AMR" && <CompletionCertificate pid={project.id} />}
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Cancel</Button><Button variant="contained" disabled={busy} onClick={save}>{project ? "Save changes" : "Register project"}</Button></DialogActions>
    </Dialog>
  );
}

type Fields = Record<"name" | "department_id" | "cost" | "start" | "finish" | "pm" | "route" | "expected_finish" | "parent_id" | "description" | "delay_reason", string>;
export function ProjectFields({ f, set, lk, parents, admin, threshold, project }: {
  f: Fields; set: (k: keyof Fields) => (e: { target: { value: string } }) => void;
  lk?: { departments: { id: string; name: string }[]; employees: { id: string; name: string; number: string }[] };
  parents: PmProject[]; admin: boolean; threshold?: number; project?: PmProject;
}) {
  return (
    <div className="pm-form-grid">
      <TextField className="full" required label="Project name" value={f.name} onChange={set("name")} inputProps={{ maxLength: 120 }} />
      <TextField select required={!project} label="Department" value={f.department_id} onChange={set("department_id")}>
        {(lk?.departments || []).map((d) => <MenuItem key={d.id} value={d.id}>{d.name}</MenuItem>)}
      </TextField>
      <TextField required={!project} type="number" label="Estimated cost (₹ Cr)" value={f.cost} onChange={set("cost")} inputProps={{ min: 0.01, step: 0.01 }}
        helperText={project && !f.cost ? "Not yet available: fill in when known" : " "} />
      <TextField required={!project} type="date" label="Schedule start" value={f.start} onChange={set("start")} InputLabelProps={{ shrink: true }} />
      <TextField required={!project} type="date" label="Schedule completion" value={f.finish} onChange={set("finish")} InputLabelProps={{ shrink: true }} />
      <TextField select label="Approval route" value={f.route} onChange={set("route")} SelectProps={{ displayEmpty: true }} InputLabelProps={{ shrink: true }}>
        {!project && <MenuItem value="">Auto (Corporate when cost exceeds ₹{threshold ?? 30} Cr)</MenuItem>}
        <MenuItem value="plant">Plant Level</MenuItem><MenuItem value="corporate">Corporate</MenuItem><MenuItem value="board">Board</MenuItem>
      </TextField>
      <TextField select label="Project Manager" value={f.pm} onChange={set("pm")} disabled={!admin} helperText={project?.category === "Plant Level AMR" ? "Optional for Plant Level AMR projects" : admin ? "" : "You are the project manager of projects you register"}>
        {(lk?.employees || []).map((e) => <MenuItem key={e.id} value={e.id}>{e.name} · {e.number}</MenuItem>)}
      </TextField>
      <TextField select className="full" label="Parent project (makes this a child / package project)" value={f.parent_id} onChange={set("parent_id")} SelectProps={{ displayEmpty: true }} InputLabelProps={{ shrink: true }}>
        <MenuItem value="">— none —</MenuItem>
        {parents.map((x) => <MenuItem key={x.id} value={x.id}>{x.code} · {x.name}</MenuItem>)}
      </TextField>
      {project && project.stage === ST.ONGOING && <TextField className="full" type="date" label="Expected completion" value={f.expected_finish} onChange={set("expected_finish")} InputLabelProps={{ shrink: true }} />}
      {project && project.stage >= ST.ONGOING && <TextField className="full" required={!!f.finish && !!f.expected_finish && f.expected_finish > f.finish} label="Reason for delay (Board Note)" value={f.delay_reason} onChange={set("delay_reason")} inputProps={{ maxLength: 500 }} helperText={f.finish && f.expected_finish && f.expected_finish > f.finish ? "Required when expected completion is after scheduled completion." : undefined} />}
      <TextField className="full" multiline minRows={3} label="Scope / description" value={f.description} onChange={set("description")} />
    </div>
  );
}

/** kind: advance | sendback | drop */
export function WorkflowDialog({ project, kind, onClose }: { project: PmProject; kind: "advance" | "sendback" | "drop" | null; onClose: () => void }) {
  const mutate = usePmMutate();
  const [remark, setRemark] = useState(""), [to, setTo] = useState<number | "">(""), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  useEffect(() => { setRemark(""); setError(""); setTo(project.sendBackTargets.at(-1)?.stage ?? ""); }, [kind, project.id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!kind) return null;
  const act = project.nextAction;
  const cfg = {
    advance: { url: "advance", title: act?.label || "", label: "Confirm", required: false, note: `${project.stageName} → next stage`, field: "Remarks (optional)" },
    sendback: { url: "send-back", title: "Send Back", label: "Send back", required: true, note: "Existing approval data and history are retained.", field: "Reason for sending back" },
    drop: { url: "drop", title: "Drop Project", label: "Drop project", required: true, note: "The project will show as “Project Dropped”; no further workflow actions are possible.", field: "Reason for dropping" },
  }[kind];
  const go = async () => {
    setBusy(true); setError("");
    try { await mutate("post", `/projects/${project.id}/${cfg.url}`, { remark, ...(kind === "sendback" ? { to_stage: to } : {}) }); onClose(); }
    catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>{cfg.title}</DialogTitle>
      <DialogContent>
        <p><b>{project.name}</b><br /><span className="pm-muted">{cfg.note}</span></p>
        {kind === "advance" && project.stageName === "Ongoing" && project.category === "Corporate AMR" && <CompletionCertificate pid={project.id} />}
        {kind === "advance" && act && act.pending > 0 && <Alert severity="warning" sx={{ mb: 2 }}>{act.pending} approval process(es) of this stage are still blank. Clearance will be refused until they are recorded.</Alert>}
        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
        {kind === "sendback" && (
          <TextField select fullWidth label="Send back to" value={to} onChange={(e) => setTo(Number(e.target.value))} sx={{ mb: 2 }}>
            {project.sendBackTargets.map((t) => <MenuItem key={t.stage} value={t.stage}>{t.name}</MenuItem>)}
          </TextField>
        )}
        <TextField fullWidth multiline minRows={3} required={cfg.required} label={cfg.field} value={remark} onChange={(e) => setRemark(e.target.value)} />
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" color={kind === "advance" ? "primary" : "error"} disabled={busy || (cfg.required && !remark.trim())} onClick={go}>{cfg.label}</Button></DialogActions>
    </Dialog>
  );
}

export function ProgressDialog({ project, open, onClose }: { project: PmProject; open: boolean; onClose: () => void }) {
  const mutate = usePmMutate();
  const [v, setV] = useState({ pct: "", on: todayIso(), expected_finish: "", delay_reason: "" }), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  useEffect(() => { if (open) { setError(""); setV({ pct: String(project.progress), on: todayIso(), expected_finish: project.expectedFinish || project.finish || "", delay_reason:project.delayReason || "" }); } }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const save = async () => {
    if (project.finish && v.expected_finish && v.expected_finish > project.finish && !v.delay_reason.trim()) { setError("Enter a reason for delay when expected completion is after scheduled completion."); return; }
    setBusy(true); setError("");
    try { await mutate("post", `/projects/${project.id}/progress`, { pct: Number(v.pct), on: v.on, expected_finish: v.expected_finish || null, delay_reason:v.delay_reason }); onClose(); }
    catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>Update Physical Progress</DialogTitle>
      <DialogContent>
        <p className="pm-muted">Planned: <b>{pct(project.planned)}</b> · Actual: <b>{pct(project.progress)}</b> · {project.progressSource}</p>
        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
        <div className="pm-form-grid">
          <TextField required type="number" label="Cumulative progress (%)" value={v.pct} onChange={(e) => setV({ ...v, pct: e.target.value })} inputProps={{ min: 0, max: 100, step: 0.1 }} />
          <TextField required type="date" label="As on date" value={v.on} onChange={(e) => setV({ ...v, on: e.target.value })} InputLabelProps={{ shrink: true }} inputProps={{ max: todayIso() }} />
          <TextField className="full" type="date" label="Expected completion (drives the delay status)" value={v.expected_finish} onChange={(e) => setV({ ...v, expected_finish: e.target.value })} InputLabelProps={{ shrink: true }} />
          {project.finish && v.expected_finish && v.expected_finish > project.finish && <TextField className="full" required label="Reason for delay" value={v.delay_reason} onChange={e => setV({...v, delay_reason:e.target.value})} inputProps={{maxLength:500}} />}
        </div>
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Cancel</Button><Button variant="contained" disabled={busy} onClick={save}>Save</Button></DialogActions>
    </Dialog>
  );
}

/** Next-action / send-back buttons of a project row or header. */
export function WorkflowActions({ p, onOpen }: { p: PmProject; onOpen: (kind: "advance" | "sendback") => void }) {
  const a = p.nextAction;
  return (
    <span className="pm-actions-inline">
      {p.canSendBack && <Button size="small" color="error" variant="outlined" onClick={(e) => { e.stopPropagation(); onOpen("sendback"); }}>Send back</Button>}
      {a && <span title={a.reason}><Button size="small" variant={a.approval ? "contained" : "outlined"} color={a.approval ? "secondary" : "primary"} disabled={!a.allowed}
        onClick={(e) => { e.stopPropagation(); onOpen("advance"); }}>{a.label}{a.pending ? ` (${a.pending})` : ""}</Button></span>}
    </span>
  );
}

/** Stage-wise approval processes of one project. Saving never clears a stage. */
type StageValue = { key: string; on: string | null; gross: number | null; net_itc: number | null; remark: string };
/** onSave: Project MM → Approval & Contract Data saves through its own endpoint (same records). */
export function ApprovalPanel({ project, onlyStage, onSave, stage2Suggestion }: {
  project: Pick<PmProject, "id" | "stage" | "route" | "routeName" | "approvalStages">; onlyStage?: number; onSave?: (values: StageValue[]) => Promise<void>; stage2Suggestion?: { gross: number; net: number };
}) {
  const mutate = usePmMutate();
  const stages = project.approvalStages || [];
  const clampStage = Math.min(Math.max(onlyStage ?? project.stage, ST.FORMULATION), ST.STAGE2);
  const initial = Math.max(0, stages.findIndex((s) => s.stage === clampStage));
  const [tab, setTab] = useState(initial);
  const [draft, setDraft] = useState<Record<string, { on: string; gross: string; net_itc: string; remark: string }>>({});
  const [dirty, setDirty] = useState(false), [busy, setBusy] = useState(false), [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const st = stages[tab];
  const sig = useMemo(() => JSON.stringify(st?.steps.map((s) => s.value)), [st]);
  useEffect(() => { setTab(initial); }, [project.id, initial]);
  useEffect(() => {
    if (dirty || !st) return;
    const d: typeof draft = {};
    st.steps.forEach((s) => { d[s.key] = { on: s.value?.date || "", gross: s.value?.gross != null ? String(s.value.gross) : "", net_itc: s.value?.net_itc != null ? String(s.value.net_itc) : "", remark: s.value?.remark || "" }; });
    if (st.editable && stage2Suggestion && d.stage2_cost && !d.stage2_cost.gross) {
      d.stage2_cost.gross = String(Number(stage2Suggestion.gross.toFixed(4)));
      d.stage2_cost.net_itc = String(Number(stage2Suggestion.net.toFixed(4)));
    }
    setDraft(d);
  }, [sig, tab, stage2Suggestion?.gross, stage2Suggestion?.net]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!st) return null;
  const set = (key: string, field: "on" | "gross" | "net_itc" | "remark", v: string) => { setDirty(true); setDraft((d) => ({ ...d, [key]: { ...d[key], [field]: v } })); };
  const applicable = st.steps.filter((s) => s.applicable);
  const done = applicable.filter((s) => s.done).length;
  const save = async () => {
    setBusy(true); setMsg(null);
    const values = st.steps.filter((s) => s.applicable || s.value).map((s) => {
      const v = draft[s.key] || { on: "", gross: "", net_itc: "", remark: "" };
      return { key: s.key, on: v.on || null, gross: v.gross === "" ? null : Number(v.gross), net_itc: v.net_itc === "" ? null : Number(v.net_itc), remark: v.remark || "" };
    });
    try { if (onSave) await onSave(values); else await mutate("put", `/projects/${project.id}/approvals`, { values }); setDirty(false); setMsg({ ok: true, text: `${st.label} saved` }); }
    catch (e) { setMsg({ ok: false, text: (e as Error).message }); } finally { setBusy(false); }
  };
  const switchTab = (i: number) => { if (dirty && !window.confirm("Discard unsaved changes on this stage?")) return; setDirty(false); setTab(i); };
  return (
    <Card title="Approval Processes" sub={`${project.routeName} route · saving does not clear a stage; clearance checks every applicable process`}
      actions={st.editable && <Button size="small" variant="contained" onClick={save} disabled={busy}>{busy ? "Saving…" : `Save ${st.label}${dirty ? " *" : ""}`}</Button>}>
      {onlyStage === undefined && (
        <div className="pm-tabs">
          {stages.map((s, i) => {
            const ap = s.steps.filter((x) => x.applicable);
            const state = s.stage < project.stage ? "cleared" : s.stage === project.stage ? "current" : "future";
            return <button key={s.key} type="button" className={`pm-tab ${i === tab ? "active" : ""} ${state}`} onClick={() => switchTab(i)}>{s.label}<span className="pm-tab-count">{ap.filter((x) => x.done).length}/{ap.length}</span></button>;
          })}
        </div>
      )}
      {msg && <Alert severity={msg.ok ? "success" : "error"} sx={{ my: 1 }} onClose={() => setMsg(null)}>{msg.text}</Alert>}
      <div className="pm-muted pm-small" style={{ margin: "8px 0 10px" }}>{done} of {applicable.length} applicable processes recorded{!st.editable && " · read-only for your role at this stage"}</div>
      <div className="pm-table-wrap">
        <table className="pm-table pm-approval">
          <thead><tr><th>No.</th><th>Process</th>{ROUTE_COLS.map(([k, l]) => <th key={k} className={`route ${k === project.route ? "on" : ""}`}>{l}</th>)}<th>Date</th><th>Gross / Net of ITC (₹ Cr)</th><th>Remark</th><th /></tr></thead>
          <tbody>
            {st.steps.map((s) => {
              const v = draft[s.key] || { on: "", gross: "", net_itc: "", remark: "" };
              const edit = st.editable && (s.applicable || (!s.active && !!s.value));
              return (
                <tr key={s.key} className={s.applicable ? "" : "na"}>
                  <td className="pm-code">{s.no}</td>
                  <td>{s.name}
                    {!s.active && <div className="pm-small" style={{ color: "#a8600c" }}>Removed process – retained for history</div>}
                    {s.active && !s.applicable && <div className="pm-small pm-muted">Not applicable for {project.routeName} route</div>}
                    {s.value?.updated_by && <div className="pm-small pm-muted">by {s.value.updated_by}</div>}</td>
                  {ROUTE_COLS.map(([k]) => <td key={k} className={`route ${k === project.route ? "on" : ""}`}>{s[k] ? "●" : "–"}</td>)}
                  <td>{edit ? <input type="date" value={v.on} max={todayIso()} onChange={(e) => set(s.key, "on", e.target.value)} /> : fmtDate(s.value?.date)}</td>
                  <td>{s.dataField === "Amount" ? (edit ? (
                    <div className="pm-amount"><input type="number" min="0" step="0.01" placeholder="Gross" value={v.gross} onChange={(e) => set(s.key, "gross", e.target.value)} />
                      <input type="number" min="0" step="0.01" placeholder="Net ITC" value={v.net_itc} onChange={(e) => set(s.key, "net_itc", e.target.value)} /></div>
                  ) : (s.value?.gross != null ? `${num(s.value.gross)} / ${s.value.net_itc != null ? num(s.value.net_itc) : "—"}` : "—")) : ""}</td>
                  <td>{edit ? <textarea rows={1} value={v.remark} onChange={(e) => set(s.key, "remark", e.target.value)} placeholder="Remark" /> : s.value?.remark || ""}</td>
                  <td className="done">{s.applicable ? (s.done ? <span className="ok">✓</span> : <span className="pending">•</span>) : ""}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

/** Header card of a project with its workflow buttons (used by Project Details and stage windows). */
export function ProjectHeader({ p, compact }: { p: PmProject; compact?: boolean }) {
  const nav = useNavigate();
  const [wf, setWf] = useState<"advance" | "sendback" | "drop" | null>(null);
  const [edit, setEdit] = useState(false), [prog, setProg] = useState(false);
  return (
    <Card>
      <div className="pm-detail-head">
        <div>
          <div className="pm-code">{p.code} · {p.dept || "—"} · {p.routeName} route · PM {p.pmName}</div>
          <h3>{p.name}</h3>
          <div className="pm-badges"><StageBadge p={p} /> <CatBadge c={p.category} /> <StatusBadge s={p.status} /> <Pill>{cr(p.effectiveCost)} · {p.costSource}</Pill></div>
        </div>
        <div className="pm-actions">
          {compact && <Button size="small" onClick={() => nav(`/monitoring/details?id=${p.id}`)}>Open project record</Button>}
          {!compact && p.canEdit && <Button size="small" variant="outlined" onClick={() => setEdit(true)}>Edit</Button>}
          {!compact && p.canUpdateProgress && <Button size="small" variant="outlined" onClick={() => setProg(true)}>Progress</Button>}
          {!compact && p.canDrop && <Button size="small" color="error" onClick={() => setWf("drop")}>Drop</Button>}
          <WorkflowActions p={p} onOpen={setWf} />
        </div>
      </div>
      <WorkflowDialog project={p} kind={wf} onClose={() => setWf(null)} />
      {!compact && <ProjectFormDialog project={p} open={edit} onClose={() => setEdit(false)} />}
      {!compact && <ProgressDialog project={p} open={prog} onClose={() => setProg(false)} />}
    </Card>
  );
}
