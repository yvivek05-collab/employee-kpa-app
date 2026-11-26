import { Fragment, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, TextField } from "@mui/material";
import { api, get, errorMessage } from "../../api/client";
import { download } from "../../api/download";
import { Card, Empty, Kpi, Pill } from "../monitoring/components";
import { fmtDate } from "../monitoring/pm";
import "../monitoring/pm.css";

/** Safety and Project PPM modules: project-wise registers defined by the API (/safety/me, /ppm/me). */
export type Mod = "safety" | "ppm";
type Field = { key: string; label: string; type: string; options: string[]; required: boolean; list: boolean; help: string };
type Kind = { key: string; label: string; single: string; ref: string; path: string; fields: Field[]; states: string[]; closed: string[] };
type Me = { module: string; admin: boolean; all: boolean; can: Record<string, boolean>; kinds: Kind[]; projects: { id: string; code: string; reg_no: string; name: string; mine: boolean }[]; users: { id: string; name: string }[]; today: string };
type Row = {
  id: string; kind: string; ref_no: string; project_id: string; project: string; title: string; event_date: string; owner_id: string | null; owner: string | null;
  due_date: string | null; closed_on: string | null; state: string; status: string; data: Record<string, unknown>; version: number; overdue: boolean;
  can_edit: boolean; can_archive: boolean; moves: { to: string; right: string }[]; created_by: string | null; updated_at: string | null; updated_by: string | null;
  history?: { at: string; by: string; action: string; changes: Record<string, [unknown, unknown]>; remark: string }[];
};
const COMMON = new Set(["title", "event_date", "owner_id", "due_date"]);
const LABEL: Record<Mod, string> = { safety: "Safety", ppm: "Project PPM" };
const TONE: Record<string, string> = { Green: "green", Amber: "amber", Red: "red", High: "red", Critical: "red", Medium: "amber", Low: "green" };

export function useReg(mod: Mod) {
  return useQuery({ queryKey: [mod, "me"], queryFn: () => get<Me>(`/${mod}/me`), staleTime: 60_000 });
}
const value = (r: Row, f: Field) => (COMMON.has(f.key) ? (r as unknown as Record<string, unknown>)[f.key] : r.data[f.key]);
function show(v: unknown, f: Field, me?: Me) {
  if (v === null || v === undefined || v === "") return "—";
  if (f.type === "date") return fmtDate(String(v));
  if (f.type === "user") return me?.users.find((u) => u.id === v)?.name || "—";
  if (f.type === "money") return `₹ ${Number(v).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
  if (f.type === "number") return Number(v).toLocaleString("en-IN", { maximumFractionDigits: 2 });
  if (f.type === "select" && TONE[String(v)]) return <Pill tone={TONE[String(v)]}>{String(v)}</Pill>;
  return String(v);
}
function ProjectPicker({ me, value: v, onChange, all = true, label = "Project" }: { me: Me; value: string; onChange: (v: string) => void; all?: boolean; label?: string }) {
  return (
    <TextField select size="small" label={label} value={v} onChange={(e) => onChange(e.target.value)} sx={{ minWidth: 280 }}
      helperText={!me.projects.length ? "No project is released to Project Monitoring yet (Project MM → Approval & Contract Data)" : undefined}>
      {all && <MenuItem value="">All projects</MenuItem>}
      {me.projects.map((p) => <MenuItem key={p.id} value={p.id}>{p.code} · {p.name}</MenuItem>)}
    </TextField>
  );
}
const page = (mod: Mod, title: string, description: string) => ({ "data-page-eyebrow": LABEL[mod], "data-page-title": title, "data-page-description": description });

/** Dashboard of the module (Safety: man-hours, LTI, LTIFR / TRIR, days since LTI; PPM: health, risks, milestones, budget). */
export function RegisterDashboard({ mod }: { mod: Mod }) {
  const { data: me, error } = useReg(mod);
  const nav = useNavigate();
  const [project, setProject] = useState("");
  const { data } = useQuery({ queryKey: [mod, "dash", project], enabled: !!me, queryFn: () => get<any>(`/${mod}/dashboard`, project ? { project_id: project } : {}) });
  if (error) return <Alert severity="warning">{errorMessage(error)}</Alert>;
  if (!me || !data) return <CircularProgress size={24} />;
  const s = data.safety, p = data.ppm;
  const n = (v: number | null | undefined, d = 0) => (v == null ? "—" : Number(v).toLocaleString("en-IN", { maximumFractionDigits: d }));
  return (
    <div className="pm-page" {...page(mod, `${LABEL[mod]} Dashboard`, "Projects released to Project Monitoring")}>
      <Card><div className="pm-actions"><ProjectPicker me={me} value={project} onChange={setProject} /></div></Card>
      {s && <div className="pm-grid g-4">
        <Kpi label="Days since last LTI" value={n(s.days_since_lti)} foot={s.last_lti ? `Last LTI ${fmtDate(s.last_lti)}` : "No LTI recorded"} tone="green" />
        <Kpi label="Man-hours (this FY)" value={n(s.man_hours_fy)} foot={`Total recorded ${n(s.man_hours)}`} />
        <Kpi label="LTIFR (this FY)" value={n(s.ltifr, 2)} foot={`${s.lti_fy} LTI · per 1,000,000 man-hours`} tone={s.lti_fy ? "red" : "green"} />
        <Kpi label="TRIR (this FY)" value={n(s.trir, 2)} foot={`${s.recordable_fy} recordable · per 200,000 man-hours`} tone="accent" />
      </div>}
      {p && <div className="pm-grid g-4">
        <Kpi label="Projects reporting" value={p.health.length} foot={`${p.health.filter((h: any) => h.overall === "Red").length} red · ${p.health.filter((h: any) => h.overall === "Amber").length} amber`} />
        <Kpi label="High risks open" value={p.high_risks} tone={p.high_risks ? "red" : "green"} />
        <Kpi label="Milestones due in 30 days" value={p.milestones_due_30} tone="accent" />
        <Kpi label="Budget used" value={p.budget.approved ? `${n((p.budget.actual / p.budget.approved) * 100, 1)}%` : "—"} foot={`Actual ₹ ${n(p.budget.actual)} of ₹ ${n(p.budget.approved)}`} />
      </div>}
      <Card title="Registers">
        <div className="pm-table-wrap"><table className="pm-table">
          <thead><tr><th>Register</th><th className="num">Records</th><th className="num">Open</th><th className="num">Overdue</th><th>By state</th></tr></thead>
          <tbody>{me.kinds.map((k) => { const d = data.kinds[k.key]; return (
            <tr key={k.key} className="click" onClick={() => nav(`/${mod}/${k.path}${project ? `?project=${project}` : ""}`)}>
              <td><b>{k.label}</b></td><td className="num">{d.total}</td><td className="num">{k.states.length > 1 ? d.open : "—"}</td>
              <td className="num">{d.overdue ? <Pill tone="red">{d.overdue}</Pill> : 0}</td>
              <td>{k.states.length > 1 ? k.states.map((st) => <Chip key={st} size="small" label={`${st} ${d.states[st]}`} sx={{ mr: 0.5 }} />) : "—"}</td>
            </tr>); })}</tbody>
        </table></div>
      </Card>
      {s && <Card title="Incidents this FY by type"><div className="pm-table-wrap"><table className="pm-table"><tbody>
        {Object.entries(s.incidents_by_type as Record<string, number>).map(([t, c]) => <tr key={t}><td>{t}</td><td className="num">{c}</td></tr>)}
      </tbody></table></div></Card>}
      {p && <Card title="Project health (latest status report)">{!p.health.length ? <Empty>No status report submitted yet.</Empty> : (
        <div className="pm-table-wrap"><table className="pm-table">
          <thead><tr><th>Project</th><th>Report date</th><th>Overall</th><th>Schedule</th><th>Cost</th><th className="num">Progress</th></tr></thead>
          <tbody>{p.health.map((h: any) => <tr key={h.project_id}><td>{h.project}</td><td>{fmtDate(h.date)}</td>
            <td>{h.overall ? <Pill tone={TONE[h.overall]}>{h.overall}</Pill> : "—"}</td><td>{h.schedule ? <Pill tone={TONE[h.schedule]}>{h.schedule}</Pill> : "—"}</td>
            <td>{h.cost ? <Pill tone={TONE[h.cost]}>{h.cost}</Pill> : "—"}</td><td className="num">{h.progress == null ? "—" : `${h.progress}%`}</td></tr>)}</tbody>
        </table></div>)}</Card>}
    </div>
  );
}

/** One register (e.g. Safety → Incidents): list, filters, add / edit, workflow moves, archive / restore, history, Excel export. */
export function RegisterPage({ mod, path }: { mod: Mod; path: string }) {
  const { data: me, error } = useReg(mod);
  const cache = useQueryClient();
  const params = new URLSearchParams(location.search);
  const [project, setProject] = useState(params.get("project") || ""), [state, setState] = useState(""), [archived, setArchived] = useState(false), [q, setQ] = useState("");
  const kind = me?.kinds.find((k) => k.path === path);
  const { data, isLoading } = useQuery({
    queryKey: [mod, "records", kind?.key, project, state, archived], enabled: !!kind,
    queryFn: () => get<{ rows: Row[] }>(`/${mod}/records`, { kind: kind!.key, ...(project ? { project_id: project } : {}), ...(state ? { state } : {}), archived }),
  });
  const [form, setForm] = useState<{ row: Row | null; project: string; values: Record<string, string> } | null>(null);
  const [view, setView] = useState<Row | null>(null), [action, setAction] = useState<{ row: Row; kind: "move" | "archive" | "restore"; to?: string } | null>(null);
  const [remark, setRemark] = useState(""), [busy, setBusy] = useState(false), [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null), [formError, setFormError] = useState("");
  const rows = useMemo(() => (data?.rows || []).filter((r) => !q || `${r.ref_no} ${r.title} ${r.project} ${JSON.stringify(r.data)}`.toLowerCase().includes(q.toLowerCase())), [data, q]);
  if (error) return <Alert severity="warning">{errorMessage(error)}</Alert>;
  if (!me) return <CircularProgress size={24} />;
  if (!kind) return <Alert severity="warning">Unknown register.</Alert>;
  const listFields = kind.fields.filter((f) => f.list && f.key !== "title");
  const refresh = () => cache.invalidateQueries({ queryKey: [mod] });
  const openForm = (row: Row | null) => {
    setFormError("");
    const values: Record<string, string> = {};
    kind.fields.forEach((f) => { const v = row ? value(row, f) : f.key === "event_date" ? me.today : ""; values[f.key] = v == null ? "" : String(v); });
    setForm({ row, project: row?.project_id || project || (me.projects.length === 1 ? me.projects[0].id : ""), values });
  };
  const save = async () => {
    if (!form) return;
    setBusy(true); setFormError("");
    try {
      const r = form.row ? await api.put(`/${mod}/records/${form.row.id}`, { values: form.values, version: form.row.version })
        : await api.post(`/${mod}/records`, { kind: kind.key, project_id: form.project, values: form.values });
      setMsg({ ok: true, text: r.data.message }); setForm(null); await refresh();
    } catch (e) { setFormError(errorMessage(e)); } finally { setBusy(false); }
  };
  const act = async () => {
    if (!action) return;
    setBusy(true);
    try {
      const { row } = action;
      const r = action.kind === "move" ? await api.post(`/${mod}/records/${row.id}/move`, { to: action.to, remark })
        : await api.post(`/${mod}/records/${row.id}/${action.kind}`, { reason: remark });
      setMsg({ ok: true, text: r.data.message }); setAction(null); setRemark(""); setView(null); await refresh();
    } catch (e) { setMsg({ ok: false, text: errorMessage(e) }); setAction(null); } finally { setBusy(false); }
  };
  const openView = async (r: Row) => { try { setView(await get<Row>(`/${mod}/records/${r.id}`)); } catch (e) { setMsg({ ok: false, text: errorMessage(e) }); } };
  return (
    <div className="pm-page" {...page(mod, kind.label, "Project-wise register · records are archived, never deleted")}>
      {msg && <Alert severity={msg.ok ? "success" : "error"} onClose={() => setMsg(null)}>{msg.text}</Alert>}
      <Card title={`${kind.label} (${rows.length})`} actions={<>
        <ProjectPicker me={me} value={project} onChange={setProject} />
        {kind.states.length > 1 && <TextField select size="small" label="State" value={state} onChange={(e) => setState(e.target.value)} sx={{ minWidth: 150 }}>
          <MenuItem value="">All</MenuItem>{kind.states.map((s) => <MenuItem key={s} value={s}>{s}</MenuItem>)}</TextField>}
        <TextField size="small" label="Search" value={q} onChange={(e) => setQ(e.target.value)} />
        <Button size="small" onClick={() => setArchived((v) => !v)}>{archived ? "Show active" : "Show archived"}</Button>
        <Button size="small" onClick={() => download(`/${mod}/export`, `${kind.label}.xlsx`, { kind: kind.key, ...(project ? { project_id: project } : {}) }).catch((e) => setMsg({ ok: false, text: errorMessage(e) }))}>⤓ Excel</Button>
        {me.can.create && !archived && <Button size="small" variant="contained" onClick={() => openForm(null)} disabled={!me.projects.length}>＋ {kind.single}</Button>}
      </>}>
        {isLoading ? <CircularProgress size={24} /> : (
          <div className="pm-table-wrap"><table className="pm-table">
            <thead><tr><th>Ref</th><th>Project</th><th>{kind.fields.find((f) => f.key === "title")?.label}</th>{listFields.map((f) => <th key={f.key}>{f.label}</th>)}{kind.states.length > 1 && <th>State</th>}<th /></tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.id} className="click" onClick={() => openView(r)}>
                <td className="pm-code nowrap">{r.ref_no}</td><td className="pm-small">{r.project}</td><td><b>{r.title}</b></td>
                {listFields.map((f) => <td key={f.key} className={f.type === "number" || f.type === "money" ? "num" : ""}>{show(value(r, f), f, me)}</td>)}
                {kind.states.length > 1 && <td><Pill tone={kind.closed.includes(r.state) ? "green" : r.overdue ? "red" : "blue"}>{r.state}</Pill>{r.overdue && <div className="pm-small" style={{ color: "#b3261e" }}>overdue</div>}</td>}
                <td className="actions" onClick={(e) => e.stopPropagation()}>{r.can_edit && <Button size="small" onClick={() => openForm(r)}>Edit</Button>}</td>
              </tr>))}</tbody>
          </table>{!rows.length && <Empty>No records.</Empty>}</div>
        )}
      </Card>
      <Dialog open={!!form} onClose={() => !busy && setForm(null)} fullWidth maxWidth="md">
        <DialogTitle>{form?.row ? `Edit ${form.row.ref_no}` : `New ${kind.single}`}</DialogTitle>
        <DialogContent sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr" }, gap: 2, pt: "8px !important" }}>
          {formError && <Alert severity="error" sx={{ gridColumn: "1 / -1" }}>{formError}</Alert>}
          {form && !form.row && <div style={{ gridColumn: "1 / -1" }}><ProjectPicker me={me} all={false} label="Project *" value={form.project} onChange={(v) => setForm((f) => f && { ...f, project: v })} /></div>}
          {form && kind.fields.map((f) => {
            const set = (v: string) => setForm((x) => x && { ...x, values: { ...x.values, [f.key]: v } });
            const common = { size: "small" as const, label: `${f.label}${f.required ? " *" : ""}`, value: form.values[f.key] ?? "", helperText: f.help || undefined, onChange: (e: { target: { value: string } }) => set(e.target.value) };
            if (f.type === "textarea") return <TextField key={f.key} {...common} multiline minRows={2} sx={{ gridColumn: "1 / -1" }} />;
            if (f.type === "select" || f.type === "user") return <TextField key={f.key} {...common} select>
              <MenuItem value="">—</MenuItem>{(f.type === "user" ? me.users.map((u) => [u.id, u.name]) : f.options.map((o) => [o, o])).map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}</TextField>;
            return <TextField key={f.key} {...common} type={f.type === "date" ? "date" : f.type === "number" || f.type === "money" ? "number" : "text"} InputLabelProps={f.type === "date" ? { shrink: true } : undefined} inputProps={f.type === "number" || f.type === "money" ? { min: 0, step: "any" } : undefined} />;
          })}
        </DialogContent>
        <DialogActions><Button onClick={() => setForm(null)} disabled={busy}>Cancel</Button><Button variant="contained" onClick={save} disabled={busy || (!form?.row && !form?.project)}>Save</Button></DialogActions>
      </Dialog>
      <Dialog open={!!view} onClose={() => setView(null)} fullWidth maxWidth="md">
        {view && <>
          <DialogTitle>{view.ref_no} · {view.title}<div className="pm-small pm-muted">{view.project} · {view.state}{view.status === "Archived" ? " · Archived" : ""}</div></DialogTitle>
          <DialogContent>
            <dl className="pm-dl">{kind.fields.map((f) => <Fragment key={f.key}><dt>{f.label}</dt><dd className={f.type === "textarea" ? "pm-pre" : ""}>{show(value(view, f), f, me)}</dd></Fragment>)}
              <dt>Last updated</dt><dd>{view.updated_by || "—"} · {view.updated_at ? new Date(view.updated_at).toLocaleString("en-IN") : "—"}</dd></dl>
            <h4>History</h4>
            <div className="pm-table-wrap"><table className="pm-table"><thead><tr><th>When</th><th>By</th><th>Action</th><th>Details</th></tr></thead>
              <tbody>{(view.history || []).map((h, i) => <tr key={i}><td className="nowrap">{new Date(h.at).toLocaleString("en-IN")}</td><td>{h.by}</td><td>{h.action}</td>
                <td className="pm-small">{[...Object.entries(h.changes || {}).filter(([k]) => k !== "state").map(([k, [a, b]]) => `${kind.fields.find((f) => f.key === k)?.label || k}: ${a ?? "—"} → ${b ?? "—"}`), h.remark].filter(Boolean).join("; ")}</td></tr>)}</tbody></table></div>
          </DialogContent>
          <DialogActions>
            {view.moves.map((m) => <Button key={m.to} onClick={() => { setRemark(""); setAction({ row: view, kind: "move", to: m.to }); }}>→ {m.to}</Button>)}
            {view.can_archive && <Button color={view.status === "Archived" ? "primary" : "error"} onClick={() => { setRemark(""); setAction({ row: view, kind: view.status === "Archived" ? "restore" : "archive" }); }}>{view.status === "Archived" ? "Restore" : "Archive"}</Button>}
            {view.can_edit && <Button onClick={() => { const r = view; setView(null); openForm(r); }}>Edit</Button>}
            <Button variant="contained" onClick={() => setView(null)}>Close</Button>
          </DialogActions>
        </>}
      </Dialog>
      <Dialog open={!!action} onClose={() => !busy && setAction(null)} fullWidth maxWidth="sm">
        <DialogTitle>{action?.kind === "move" ? `Mark ${action.row.ref_no} as ${action.to}` : `${action?.kind === "archive" ? "Archive" : "Restore"} ${action?.row.ref_no}`}</DialogTitle>
        <DialogContent sx={{ pt: "8px !important" }}><TextField fullWidth multiline minRows={2} label={action?.kind === "move" ? "Remark" : "Reason *"} value={remark} onChange={(e) => setRemark(e.target.value)} /></DialogContent>
        <DialogActions><Button onClick={() => setAction(null)} disabled={busy}>Cancel</Button><Button variant="contained" onClick={act} disabled={busy || (action?.kind !== "move" && remark.trim().length < 3)}>Confirm</Button></DialogActions>
      </Dialog>
    </div>
  );
}

/** Module Admin: which roles get which rights (templates or individual rights). */
export function RegisterAdmin({ mod }: { mod: Mod }) {
  const cache = useQueryClient();
  const { data, error, isLoading } = useQuery({ queryKey: [mod, "perms"], queryFn: () => get<{ codes: string[]; templates: Record<string, string[]>; roles: { id: string; name: string; codes: string[] }[] }>(`/${mod}/permissions`) });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const save = async (role: string, codes: string[]) => {
    try { const r = await api.put(`/${mod}/permissions/${role}`, { codes }); setMsg({ ok: true, text: r.data.message }); await cache.invalidateQueries({ queryKey: [mod] }); }
    catch (e) { setMsg({ ok: false, text: errorMessage(e) }); }
  };
  const tpl = (codes: string[]) => Object.entries(data?.templates || {}).find(([, t]) => t.length === codes.length && t.every((c) => codes.includes(c)))?.[0] || (codes.length ? "Custom" : "No access");
  return (
    <div className="pm-page" {...page(mod, `${LABEL[mod]} Admin`, "Allocate the module to roles; roles are given to employees in Users & Roles")}>
      {msg && <Alert severity={msg.ok ? "success" : "error"} onClose={() => setMsg(null)}>{msg.text}</Alert>}
      <Card title="Role access" sub="View · Create · Edit · Approve (close / approve workflow steps) · All (see every project's records) · Archive">
        {isLoading ? <CircularProgress size={24} /> : error ? <Alert severity="error">{errorMessage(error)}</Alert> : (
          <div className="pm-table-wrap"><table className="pm-table">
            <thead><tr><th>Role</th><th>Access level</th>{data!.codes.map((c) => <th key={c} className="num">{c.split(".").pop()}</th>)}</tr></thead>
            <tbody>{data!.roles.map((r) => <tr key={r.id}>
              <td><b>{r.name}</b></td>
              <td><TextField select size="small" value={tpl(r.codes)} onChange={(e) => save(r.id, e.target.value === "No access" ? [] : data!.templates[e.target.value] || r.codes)} sx={{ minWidth: 150 }}>
                {["No access", ...Object.keys(data!.templates), ...(tpl(r.codes) === "Custom" ? ["Custom"] : [])].map((t) => <MenuItem key={t} value={t} disabled={t === "Custom"}>{t}</MenuItem>)}</TextField></td>
              {data!.codes.map((c) => <td key={c} className="num"><input type="checkbox" checked={r.codes.includes(c)} onChange={(e) => save(r.id, e.target.checked ? [...r.codes, c] : r.codes.filter((x) => x !== c))} /></td>)}
            </tr>)}</tbody>
          </table></div>
        )}
      </Card>
    </div>
  );
}
