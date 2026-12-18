/** Project MM — revised hierarchical structure (2026-11-28).
 *  1 Project Registration → 2 Project Stage Management (items 1–38) → 3 Online A/T Register (AtRegister.tsx)
 *  → 4 Indent Summary (view only) → 5 Timeline and MIS (view only), plus Masters (GST, Vendors, revisions).
 *  Single-entry rule: each value is entered on one screen only; every other screen fetches it. */
import { Fragment, useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { Alert, Autocomplete, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, TextField } from "@mui/material";
import { api, get, errorMessage } from "../../api/client";
import { download } from "../../api/download";
import { Card, Empty, Kpi, Pill } from "../monitoring/components";
import { rs, d8, dt16, clean } from "./AtRegister";
import "../monitoring/pm.css";

// ------------------------------------------------------------------ types
type Opt = { id: string; name: string };
type Meta = { tenderModes: string[]; projectTypes: string[]; sanctionTypes: string[]; departments: Opt[]; gst: { category: string; rate: number | null }[]; officers: Opt[];
  stageMaster: { stage: string; key: string; items: { no: string; key: string; name: string; kind: string; active: boolean }[] }[];
  vendors: Vendor[]; canRegister: boolean; canStage: boolean; canAuthorise: boolean; canVendors: boolean; admin: boolean; today: string; userId: string };
type Ladder = { key: string; label: string; source: string; amount: number | null; entered: boolean; current: boolean };
type Estimate = { uses_itc: boolean; net: number | null; gross: number | null; source: string; gst_rate: number | null; gst_category: string; frozen: boolean; final: number | null;
  frozen_at: string | null; frozen_by: string | null; ladder: Ladder[]; initial_gross: number | null };
type Activity = { no: string; key: string; name: string; stage: string; target: string | null } | null;
type Proj = { project_id: string; sl_no: number; business_no: string; reg_no: string | null; indent_no: string; name: string; description: string; indenting_department: string;
  spoc_department_id: string | null; spoc_department: string | null; spoc_employee_id: string | null; spoc_name: string | null; spoc_mobile: string | null; spoc_email: string | null;
  project_type: string; contract_type: string | null; tender_mode: string; sanction_type: string; estimate_itc: number | null; basic_estimate: number; gst_category: string; received_date: string; dealing_officer_id: string | null; dealing_officer: string | null;
  route: string; route_name: string; monitoring_stage: string | null; dropped: boolean; estimate: Estimate; current_activity: Activity; current_stage: string;
  milestones_done: number; milestones_total: number; overdue: number; delay_days: number; nit_date: string | null; offer_opening_date: string | null; ra_date: string | null;
  sch_tod: string | null; act_tod: string | null; bid_validity_date: string | null; at_records: number; at_issued: number; at_status: string; order_net: number | null;
  savings: number | null; remarks: string; present_status: string; created_at: string; created_by: string | null; updated_at: string; updated_by: string | null;
  last_change: { at: string | null; by: string | null }; version: number; can_edit: boolean };
type Item = { key: string; no: string; seq: number | null; name: string; kind: string; applicable: boolean; target: string | null; actual: string | null; amount: number | null;
  remark: string; done: boolean; status: string; delay_days: number; updated_by: string | null; updated_at: string | null };
type StageBlock = { key: string; stage: number; label: string; items: Item[]; done: number; total: number };
type Revision = { id: string; project_id: string; old_value: number; new_value: number; reason: string; status: string; requested_by: string; requested_at: string;
  decided_by: string | null; decided_at: string | null; decision_note: string | null; indent_no?: string; name?: string };
type Detail = Proj & { stages: StageBlock[]; ats: { id: string; sl_no: number; tender_no: string; tender_date: string; at_no: string | null; at_date: string | null;
  contractor: string | null; order_net: number | null; order_gross: number | null; bid_validity_date: string | null }[];
  history: { at: string; by: string; action: string; changes: Record<string, unknown>; remark: string }[]; revisions: Revision[];
  can_stage: boolean; can_register: boolean; can_authorise: boolean };
type Vendor = { id: string; name: string; gstin: string | null; msme: string; msme_no: string | null; contact_person: string | null; mobile: string | null; email: string | null;
  address: string | null; is_active: boolean; updated_by?: string | null; updated_at?: string | null };
type Msg = { ok: boolean; text: string } | null;

const page = (title: string, description: string) => ({ "data-page-eyebrow": "Project MM", "data-page-title": title, "data-page-description": description });
const useMeta = () => useQuery({ queryKey: ["mm", "chain", "meta"], queryFn: () => get<Meta>("/mm/chain/meta"), retry: false });
const useProjects = () => useQuery({ queryKey: ["mm", "chain", "projects"], queryFn: () => get<Proj[]>("/mm/chain/projects") });
const statusTone = (s: string) => (s === "Overdue" ? "red" : s.startsWith("Done ·") ? "amber" : s === "Done" ? "green" : s === "N/A" ? "grey" : "blue");
const pct = (a: number, b: number) => (b ? Math.round((a / b) * 100) : 0);

function Flow({ at }: { at: number }) {
  const steps = ["Project Registration", "Stage Management", "Online A/T Register", "Indent Summary", "Timeline & MIS"];
  return <div className="mm-flow">{steps.map((s, i) => <Fragment key={s}><span className={i === at ? "on" : ""}>{i + 1}. {s}</span>{i < steps.length - 1 && <b>→</b>}</Fragment>)}</div>;
}
function NoAccess({ error }: { error: unknown }) {
  return <Alert severity="warning">{clean(error) || "Project MM is available to the Project MM departments and roles with A/T Register access."}</Alert>;
}
/** The common auto-fetched header of every stage (2.1). */
function Header({ p }: { p: Proj }) {
  return (
    <dl className="pm-dl mm-head">
      <dt>Indent No. / PR No.</dt><dd className="pm-code">{p.indent_no}</dd>
      <dt>Project</dt><dd><b>{p.name}</b>{p.description && <div className="pm-small pm-muted" style={{ whiteSpace: "pre-line" }}>{p.description}</div>}</dd>
      <dt>Indenting Department</dt><dd>{p.indenting_department}</dd>
      <dt>Project Type · Sanction</dt><dd>{p.project_type} · {p.sanction_type} <span className="pm-small pm-muted">(route: {p.route_name})</span></dd>
      <dt>Dealing Officer</dt><dd>{p.dealing_officer || "—"}</dd>
      <dt>Current activity</dt><dd>{p.current_activity ? <>{p.current_activity.no} – {p.current_activity.name} <Pill tone="blue">{p.current_activity.stage}</Pill></> : p.current_stage}
        {p.overdue > 0 && <> <Pill tone="red">{p.overdue} overdue · {p.delay_days} day(s)</Pill></>}</dd>
      <dt>Last updated</dt><dd>{dt16(p.last_change.at)} · {p.last_change.by || "—"}</dd>
    </dl>);
}
function EstimateCard({ e }: { e: Estimate }) {
  return (
    <div className="mm-ladder">
      {e.ladder.map((l) => (
        <div key={l.key} className={`step ${l.entered ? "in" : ""} ${l.current ? "cur" : ""}`}>
          <small>{l.label}</small><strong>{l.amount == null ? "—" : rs(l.amount)}</strong><span>{l.source}</span>
        </div>))}
      <div className="step total"><small>Dynamic Estimate (Net of ITC)</small><strong>{rs(e.net)}</strong>
        <span>{e.frozen ? `Final · frozen ${dt16(e.frozen_at)}` : e.source}</span></div>
      <div className="step total"><small>Dynamic Gross Estimate</small><strong>{rs(e.gross)}</strong><span>{e.uses_itc ? "Basic Estimate + ITC" : `${e.gst_category} · GST ${e.gst_rate ?? "—"}%`}</span></div>
    </div>);
}

// ------------------------------------------------------------------ 1. Project Registration
type RegForm = { indent_no: string; name: string; description: string; indenting_department_id: string; spoc_department_id: string; spoc_employee_id: string;
  project_type: string; contract_type: string; tender_mode: string; sanction_type: string; estimate_itc: string; basic_estimate: string; gst_category: string; received_date: string; dealing_officer_id: string; remarks: string; project_id: string };
const EMPTY_REG: RegForm = { indent_no: "", name: "", description: "", indenting_department_id: "", spoc_department_id: "", spoc_employee_id: "", project_type: "Plant AMR",
  contract_type: "", tender_mode: "", sanction_type: "", estimate_itc: "0", basic_estimate: "", gst_category: "Standard", received_date: "", dealing_officer_id: "", remarks: "", project_id: "" };

export function MmRegistration() {
  const [displayUnit, setDisplayUnit] = useState<AmountUnit>("Rupees");
  const showAmount = (value: number | null) => value == null ? "—" : rs(value / 10 ** unitPlaces[displayUnit]);
  const { data: meta, error } = useMeta();
  const { data: rows, isLoading } = useProjects();
  const qc = useQueryClient();
  const [edit, setEdit] = useState<Proj | "new" | null>(null), [msg, setMsg] = useState<Msg>(null), [q, setQ] = useState("");
  const list = useMemo(() => (rows || []).filter((r) => !q || `${r.business_no} ${r.indent_no} ${r.name} ${r.indenting_department} ${r.dealing_officer || ""}`.toLowerCase().includes(q.toLowerCase())), [rows, q]);
  if (error) return <NoAccess error={error} />;
  if (!meta) return <CircularProgress size={24} />;
  return (
    <div className="pm-page" {...page("Project Registration", "Master data of each indent / PR — entered once, fetched everywhere else")}>
      <Flow at={0} />
      {msg && <Alert severity={msg.ok ? "success" : "error"} onClose={() => setMsg(null)}>{msg.text}</Alert>}
      <Card title={`Registered projects (${list.length})`} sub="Indent / PR identifies the project through Stage-II. PO / A/T identifies it after clearance. SPOC details come from the Employee Master. Gross value is Basic Estimate plus ITC."
        actions={<div style={{ display: "flex", alignItems: "center", gap: 8, maxWidth: "100%" }}><TextField size="small" select label="Display amounts in" value={displayUnit} sx={{ minWidth: 145 }}
          onChange={e => setDisplayUnit(e.target.value as AmountUnit)}>
          {Object.keys(unitPlaces).map(u => <MenuItem key={u} value={u}>{u}</MenuItem>)}
        </TextField><TextField size="small" sx={{ width: 170, minWidth: 0 }} label="Search" value={q} onChange={(e) => setQ(e.target.value)} />
          {meta.canRegister && <Button variant="contained" sx={{ flexShrink: 0, whiteSpace: "nowrap" }} onClick={() => setEdit("new")}>＋ Register project</Button>}</div>}>
        {isLoading ? <CircularProgress size={24} /> : (
          <div className="pm-table-wrap"><table className="pm-table">
            <thead><tr><th>Sl.</th><th>Indent / PR or PO / A/T No.</th><th>Project</th><th>Indenting Dept.</th><th>SPOC</th><th>Type · Sanction</th><th className="num">Basic Estimate ({displayUnit})</th>
              <th className="num">Initial Gross Value ({displayUnit})</th><th>Received</th><th>Dealing Officer</th><th>Created / Modified</th><th /></tr></thead>
            <tbody>{list.map((r) => (
              <tr key={r.project_id}>
                <td>{r.sl_no}</td><td className="pm-code">{r.business_no || "—"}</td>
                <td><b>{r.name}</b><div className="pm-small pm-muted">{r.monitoring_stage}</div></td>
                <td>{r.indenting_department}</td>
                <td>{r.spoc_name || "—"}<div className="pm-small pm-muted">{r.spoc_department}{r.spoc_mobile ? ` · ${r.spoc_mobile}` : ""}</div></td>
                <td>{r.project_type}<div className="pm-small pm-muted">{r.sanction_type}</div></td>
                <td className="num nowrap">{showAmount(r.basic_estimate)}</td>
                <td className="num nowrap">{showAmount(r.estimate.initial_gross)}</td>
                <td className="nowrap">{d8(r.received_date)}</td><td>{r.dealing_officer || "—"}</td>
                <td className="pm-small">{dt16(r.created_at)} · {r.created_by || "—"}<div className="pm-muted">{dt16(r.updated_at)} · {r.updated_by || "—"}</div></td>
                <td className="actions">{r.can_edit && meta.canRegister && <Button size="small" onClick={() => setEdit(r)}>Edit</Button>}</td>
              </tr>))}</tbody>
          </table>{!list.length && <Empty>No registered projects yet.</Empty>}</div>)}
      </Card>
      {edit && <RegistrationDialog meta={meta} rec={edit === "new" ? null : edit} onClose={() => setEdit(null)}
        onSaved={(t) => { setEdit(null); setMsg({ ok: true, text: t }); void qc.invalidateQueries({ queryKey: ["mm"] }); }} />}
    </div>);
}

const unitPlaces = { Rupees: 0, Lakh: 5, Crore: 7 } as const;
type AmountUnit = keyof typeof unitPlaces;

// Shift the decimal point as text so unit changes preserve paise.
function shiftAmount(value: string, places: number): string | null {
  if (!value) return "";
  if (!/^\d*(?:\.\d*)?$/.test(value) || value === ".") return null;
  const [whole, fraction = ""] = value.split(".");
  const digits = whole + fraction;
  const point = whole.length + places;
  const left = point <= 0 ? "0" : digits.slice(0, point).padEnd(point, "0");
  const right = ("0".repeat(Math.max(0, -point)) + digits.slice(Math.max(0, point))).replace(/0+$/, "");
  return (left.replace(/^0+(?=\d)/, "") || "0") + (right ? "." + right : "");
}
const validRupees = (value: string) => /^\d{1,16}(?:\.\d{1,2})?$/.test(value);

function RegistrationDialog({ meta, rec, onClose, onSaved }: { meta: Meta; rec: Proj | null; onClose: () => void; onSaved: (t: string) => void }) {
  const deptId = (name: string) => meta.departments.find((d) => d.name === name)?.id || "";
  const [f, setF] = useState<RegForm>(() => rec ? {
    indent_no: rec.indent_no, name: rec.name, description: rec.description, indenting_department_id: deptId(rec.indenting_department), spoc_department_id: rec.spoc_department_id || "",
    spoc_employee_id: rec.spoc_employee_id || "", project_type: rec.project_type, contract_type: rec.contract_type || "", tender_mode: rec.tender_mode || "", sanction_type: rec.sanction_type, estimate_itc: String(rec.estimate_itc ?? ((rec.estimate.initial_gross ?? rec.basic_estimate) - rec.basic_estimate).toFixed(2)), basic_estimate: String(rec.basic_estimate), gst_category: rec.gst_category,
    received_date: rec.received_date, dealing_officer_id: rec.dealing_officer_id || "", remarks: rec.remarks || "", project_id: "" }
    : { ...EMPTY_REG, dealing_officer_id: meta.officers.some((o) => o.id === meta.userId) ? meta.userId : "" });
  const [err, setErr] = useState(""), [busy, setBusy] = useState(false);
  const set = (k: keyof RegForm) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value, ...(k === "indenting_department_id" ? { spoc_department_id: e.target.value, spoc_employee_id: "" } : {}) }));
  const { data: spocs } = useQuery({ queryKey: ["mm", "chain", "spoc", f.spoc_department_id], enabled: !!f.spoc_department_id,
    queryFn: () => get<{ id: string; name: string; number: string; mobile: string | null; email: string | null }[]>("/mm/chain/spoc", { department_id: f.spoc_department_id }) });
  const { data: existing } = useQuery({ queryKey: ["mm", "chain", "unregistered"], enabled: !rec,
    queryFn: () => get<{ id: string; reg_no: string; name: string; description: string; pr_no: string | null; department_id: string | null; stage: string; cost: number | null; contract_type: string | null }[]>("/mm/chain/unregistered") });
  useEffect(() => { if (spocs && spocs.length === 1 && !f.spoc_employee_id) setF((x) => ({ ...x, spoc_employee_id: spocs[0].id })); }, [spocs]); // eslint-disable-line react-hooks/exhaustive-deps
  const spoc = spocs?.find((s) => s.id === f.spoc_employee_id);
  const [unit, setUnit] = useState<AmountUnit>("Rupees");
  const basic = shiftAmount(f.basic_estimate, unitPlaces[unit]);
  const itc = shiftAmount(f.estimate_itc, unitPlaces[unit]);
  const gross = basic && itc !== null && validRupees(basic) && validRupees(itc || "0")
    ? shiftAmount((BigInt(shiftAmount(basic, 2)!) + BigInt(shiftAmount(itc || "0", 2)!)).toString(), -2 - unitPlaces[unit]) : "";
  const changeUnit = (next: AmountUnit) => {
    if (basic === null || itc === null) { setErr("Enter a valid amount before changing units"); return; }
    setF({...f, basic_estimate: shiftAmount(basic, -unitPlaces[next])!, estimate_itc: shiftAmount(itc, -unitPlaces[next])!});
    setUnit(next);
  };
  const save = async () => {
    if (!f.received_date) { setErr("Enter the Indent Received Date"); return; }
    if (!basic || !validRupees(basic) || itc === null || !validRupees(itc || "0")) {
      setErr("Enter non-negative amounts within 16 rupee digits and two decimal places"); return;
    }
    setBusy(true); setErr("");
    const body = { ...f, contract_type: f.contract_type || undefined, tender_mode: f.tender_mode || null, estimate_itc: itc || "0", basic_estimate: basic, spoc_employee_id: f.spoc_employee_id || null,
      dealing_officer_id: f.dealing_officer_id || null, project_id: f.project_id || null, ...(rec ? { version: rec.version, project_id: undefined } : {}) };
    try { const r = rec ? await api.put(`/mm/chain/projects/${rec.project_id}`, body) : await api.post("/mm/chain/projects", body); onSaved(r.data.message); }
    catch (e) { setErr(clean(e)); } finally { setBusy(false); }
  };
  const sel = (k: keyof RegForm, label: string, opts: { v: string; l: string }[], req = true, help?: string) => (
    <TextField select required={req} label={label} value={f[k]} onChange={set(k)} helperText={help}><MenuItem value="">—</MenuItem>{opts.map((o) => <MenuItem key={o.v} value={o.v}>{o.l}</MenuItem>)}</TextField>);
  return (
    <Dialog open onClose={onClose} maxWidth="lg" fullWidth>
      <DialogTitle>{rec ? `Edit registration · ${rec.business_no || rec.name}` : "Register project"}</DialogTitle>
      <DialogContent>
        {err && <Alert severity="error" sx={{ mb: 2 }}>{err}</Alert>}
        {!rec && !!existing?.length && <>
          <h3 className="pm-subhead">Existing project <span className="pm-small pm-muted">(optional: a pre-execution project already in the Project List)</span></h3>
          <div className="pm-form-grid">
            <Autocomplete className="full" options={existing} getOptionLabel={(p) => `${p.name}${p.pr_no ? ` · PR ${p.pr_no}` : ""} (${p.stage})`}
              value={existing.find((p) => p.id === f.project_id) || null}
              onChange={(_, p) => setF((x) => p ? { ...x, project_id: p.id, name: p.name, description: p.description, indent_no: x.indent_no || p.pr_no || "",
                spoc_department_id: p.department_id || x.indenting_department_id, spoc_employee_id: "", indenting_department_id: p.department_id || x.indenting_department_id, contract_type: p.contract_type || "", basic_estimate: x.basic_estimate || (p.cost != null ? shiftAmount(String(p.cost), -unitPlaces[unit]) || "" : "") } : { ...x, project_id: "" })}
              renderInput={(p) => <TextField {...p} label="Register an existing project instead of a new one" helperText="Its stage values, A/T records and monitoring data stay linked" />} />
          </div></>}
        <h3 className="pm-subhead">Manual entry</h3>
        <div className="pm-form-grid">
          <TextField required label="Indent No. / PR No." value={f.indent_no} onChange={set("indent_no")} inputProps={{ maxLength: 80 }} helperText="Unique key — duplicates are blocked" />
          <TextField required className="full" label="Project Name" value={f.name} onChange={set("name")} inputProps={{ maxLength: 120 }} />
          <TextField className="full" multiline minRows={2} label="Description / Scope" value={f.description} onChange={set("description")} inputProps={{ maxLength: 4000 }} />
          {sel("indenting_department_id", "Indenting Department", meta.departments.map((d) => ({ v: d.id, l: d.name })))}
          <TextField select label="SPOC Name (Employee Master)" value={f.spoc_employee_id} onChange={set("spoc_employee_id")} disabled={!f.spoc_department_id}
            helperText={f.spoc_department_id ? (spocs?.length ? "Employees of the selected department" : "No active employee in this department") : "Choose the indenting department first"}>
            <MenuItem value="">—</MenuItem>{(spocs || []).map((s) => <MenuItem key={s.id} value={s.id}>{s.name} ({s.number})</MenuItem>)}</TextField>
          <TextField label="SPOC Mobile" value={spoc?.mobile || ""} InputProps={{ readOnly: true }} />
          <TextField label="SPOC Email" value={spoc?.email || ""} InputProps={{ readOnly: true }} />
          {sel("project_type", "Project Type", meta.projectTypes.map((t) => ({ v: t, l: t })), true, "Sets the approval route of the Stage Master")}
          {sel("contract_type", "Contract Type", ["BOO", "COM", "EPC", "BOM"].map(v => ({v, l:v})), false)}
          {sel("sanction_type", "Type of Sanction", meta.sanctionTypes.map((t) => ({ v: t, l: t })))}
          {sel("tender_mode", "Mode of Tender", Array.from(new Set([...meta.tenderModes, ...(rec?.tender_mode ? [rec.tender_mode] : [])])).map(v => ({v, l:v})), false)}
          <TextField select label="Amount unit" value={unit} onChange={e => changeUnit(e.target.value as AmountUnit)}>
            {Object.keys(unitPlaces).map(u => <MenuItem key={u} value={u}>{u}</MenuItem>)}
          </TextField>
          <TextField required label={`Basic Estimate (${unit})`} value={f.basic_estimate} onChange={set("basic_estimate")} inputProps={{inputMode:"decimal"}} />
          <TextField label={`ITC (${unit})`} value={f.estimate_itc} onChange={set("estimate_itc")} inputProps={{inputMode:"decimal"}} />
          <TextField label={`Gross Value (${unit})`} value={gross || ""} InputProps={{ readOnly: true }} />
          <TextField required type="date" label="Indent Received Date" value={f.received_date} onChange={set("received_date")} InputLabelProps={{ shrink: true }} inputProps={{ max: meta.today }} />
          {sel("dealing_officer_id", "Dealing Officer", meta.officers.map((o) => ({ v: o.id, l: o.name })), false, "Sees and updates this project's stages and A/T")}
          <TextField className="full" label="Remarks" value={f.remarks} onChange={set("remarks")} inputProps={{ maxLength: 4000 }} />

        </div>
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Cancel</Button><Button variant="contained" disabled={busy} onClick={save}>{rec ? "Save" : "Register"}</Button></DialogActions>
    </Dialog>);
}

// ------------------------------------------------------------------ 2. Project Stage Management
type Edit = { target: string; actual: string; amount: string; remark: string };

export function MmStages() {
  const { data: meta, error } = useMeta();
  const { data: rows } = useProjects();
  const [params, setParams] = useSearchParams();
  const pid = params.get("project") || "";
  const [q, setQ] = useState("");
  if (error) return <NoAccess error={error} />;
  if (!meta || !rows) return <CircularProgress size={24} />;
  const list = rows.filter((r) => !q || `${r.business_no} ${r.indent_no} ${r.name}`.toLowerCase().includes(q.toLowerCase()));
  return (
    <div className="pm-page" {...page("Project Stage Management", "Milestone dates and stage costs (items 1–38) — entered only here")}>
      <Flow at={1} />
      <div className="mm-split">
        <Card title={`Projects (${list.length})`} actions={<TextField size="small" label="Search" value={q} onChange={(e) => setQ(e.target.value)} />}>
          <div className="mm-plist">{list.map((r) => (
            <button key={r.project_id} type="button" className={r.project_id === pid ? "on" : ""} onClick={() => setParams({ project: r.project_id })}>
              <b>{r.indent_no}</b> · {r.name}
              <span>{r.current_stage} · {r.milestones_done}/{r.milestones_total}{r.overdue ? <em> · {r.overdue} overdue</em> : null}</span>
              <div className="bar"><i style={{ width: `${pct(r.milestones_done, r.milestones_total)}%` }} /></div>
            </button>))}
            {!list.length && <Empty>No registered projects. Register one in Project Registration.</Empty>}</div>
        </Card>
        {pid ? <StagePanel key={pid} pid={pid} /> : <Card><Empty>Choose a project on the left.</Empty></Card>}
      </div>
    </div>);
}

function StagePanel({ pid }: { pid: string }) {
  const qc = useQueryClient();
  const { data: p, error } = useQuery({ queryKey: ["mm", "chain", "project", pid], queryFn: () => get<Detail>(`/mm/chain/projects/${pid}`) });
  const [tab, setTab] = useState(""), [edits, setEdits] = useState<Record<string, Edit>>({}), [msg, setMsg] = useState<Msg>(null), [busy, setBusy] = useState(false);
  const [rev, setRev] = useState(false);
  useEffect(() => { if (p && !tab) setTab(p.stages.find((s) => s.items.some((i) => i.applicable && !i.done))?.key || "stage2"); }, [p, tab]);
  if (error) return <Card><Alert severity="error">{clean(error)}</Alert></Card>;
  if (!p) return <Card><CircularProgress size={24} /></Card>;
  const cur = p.stages.find((s) => s.key === tab) || p.stages[0];
  const val = (i: Item): Edit => edits[i.key] || { target: i.target || "", actual: i.actual || "", amount: i.amount == null ? "" : String(i.amount), remark: i.remark };
  const change = (i: Item, k: keyof Edit, v: string) => setEdits((e) => ({ ...e, [i.key]: { ...val(i), [k]: v } }));
  const dirty = Object.keys(edits).length;
  const save = async () => {
    setBusy(true); setMsg(null);
    const values = Object.entries(edits).map(([key, e]) => ({ key, target: e.target || null, actual: e.actual || null, amount: e.amount === "" ? null : Number(e.amount), remark: e.remark }));
    try {
      const r = await api.put(`/mm/chain/projects/${pid}/milestones`, { values });
      qc.setQueryData(["mm", "chain", "project", pid], r.data.data); setEdits({}); setMsg({ ok: true, text: r.data.message });
      void qc.invalidateQueries({ queryKey: ["mm"] }); void qc.invalidateQueries({ queryKey: ["pm"] });
    } catch (e) { setMsg({ ok: false, text: clean(e) }); } finally { setBusy(false); }
  };
  const frozenLock = (i: Item) => i.key === "stage2_cost" && p.estimate.frozen;
  return (
    <div style={{ display: "grid", gap: 12, minWidth: 0 }}>
      <Card title={`${p.indent_no} · ${p.name}`} sub={`${p.monitoring_stage}`}>
        <Header p={p} />
      </Card>
      <Card title="Dynamic Estimate" sub="Latest available value of the cost hierarchy. The Stage-II Cost is final; later corrections need an authorised revision."
        actions={p.estimate.frozen && (p.can_stage || p.can_authorise) ? <Button size="small" variant="outlined" onClick={() => setRev(true)}>Request estimate revision</Button> : undefined}>
        <EstimateCard e={p.estimate} />
        {p.revisions.some((r) => r.status === "Pending") && <Alert severity="info" sx={{ mt: 1 }}>A revision request is pending authorisation (Project MM → Masters → Estimate revisions).</Alert>}
      </Card>
      {msg && <Alert severity={msg.ok ? "success" : "error"} onClose={() => setMsg(null)}>{msg.text}</Alert>}
      <section className="pm-card">
        <div className="pm-tabs">{p.stages.map((s) => (
          <button key={s.key} type="button" className={`pm-tab ${s.key === cur.key ? "active" : ""}`} onClick={() => setTab(s.key)}>
            {s.label} <span className="pm-small">({s.done}/{s.total})</span></button>))}</div>
        <div className="pm-table-wrap"><table className="pm-table mm-stage">
          <thead><tr><th>No.</th><th>Milestone</th><th>Target date</th><th>Actual date / Amount (₹)</th><th>Status</th><th className="num">Delay</th><th>Remarks</th><th>Last updated</th></tr></thead>
          <tbody>{cur.items.map((i) => {
            const e = val(i), ro = !p.can_stage || !i.applicable || p.dropped;
            return (
              <tr key={i.key} className={!i.applicable ? "mm-na" : ""}>
                <td className="pm-code">{i.no}</td>
                <td>{i.name}{i.kind === "Amount" && <div className="pm-small pm-muted">Amount · Net of ITC</div>}</td>
                <td><TextField size="small" type="date" value={e.target} disabled={ro} onChange={(x) => change(i, "target", x.target.value)} InputLabelProps={{ shrink: true }} /></td>
                <td>{i.kind === "Amount"
                  ? <TextField size="small" type="number" value={e.amount} disabled={ro || frozenLock(i)} onChange={(x) => change(i, "amount", x.target.value)} inputProps={{ min: 0, step: 0.01 }}
                    helperText={frozenLock(i) ? "Frozen · revise via request" : e.amount !== "" ? rs(e.amount) : " "} />
                  : <TextField size="small" type="date" value={e.actual} disabled={ro} onChange={(x) => change(i, "actual", x.target.value)} InputLabelProps={{ shrink: true }} />}</td>
                <td><Pill tone={statusTone(i.status)}>{i.status}</Pill></td>
                <td className="num">{i.delay_days ? `${i.delay_days} d` : "—"}</td>
                <td><TextField size="small" value={e.remark} disabled={ro} onChange={(x) => change(i, "remark", x.target.value)} inputProps={{ maxLength: 1000 }} placeholder="Remark" /></td>
                <td className="pm-small pm-muted">{i.updated_by ? <>{i.updated_by}<div>{dt16(i.updated_at)}</div></> : "—"}</td>
              </tr>);
          })}</tbody></table></div>
        <div className="pm-actions" style={{ justifyContent: "flex-end", marginTop: 8 }}>
          {!p.can_stage && <span className="pm-small pm-muted">View only: your role cannot enter milestones for this project.</span>}
          {dirty > 0 && <Button onClick={() => setEdits({})} disabled={busy}>Discard</Button>}
          {p.can_stage && <Button variant="contained" disabled={!dirty || busy} onClick={save}>Save {dirty || ""} change(s)</Button>}
        </div>
      </section>
      <Card title="Audit trail">
        <ul className="pm-timeline">{p.history.slice(0, 30).map((h, i) => (
          <li key={i}><b>{h.action}</b> · {h.by}<div className="pm-small pm-muted">{dt16(h.at)}{h.remark ? ` · “${h.remark}”` : ""}</div>
            <div className="pm-small">{Object.entries(h.changes).slice(0, 8).map(([k, v]) => <div key={k}>{k}: {JSON.stringify(v)}</div>)}</div></li>))}</ul>
        {!p.history.length && <Empty>No changes yet.</Empty>}
      </Card>
      {rev && <RevisionDialog p={p} onClose={() => setRev(false)} onDone={(t) => { setRev(false); setMsg({ ok: true, text: t }); void qc.invalidateQueries({ queryKey: ["mm"] }); }} />}
    </div>);
}

function RevisionDialog({ p, onClose, onDone }: { p: Detail; onClose: () => void; onDone: (t: string) => void }) {
  const [value, setValue] = useState(""), [reason, setReason] = useState(""), [err, setErr] = useState("");
  const send = async () => {
    try { const r = await api.post(`/mm/chain/projects/${p.project_id}/revisions`, { new_value: Number(value), reason }); onDone(r.data.message); }
    catch (e) { setErr(clean(e)); }
  };
  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>Request estimate revision · {p.indent_no}</DialogTitle>
      <DialogContent>
        {err && <Alert severity="error" sx={{ mb: 1 }}>{err}</Alert>}
        <p className="pm-small">Final approved estimate: <b>{rs(p.estimate.final)}</b>. An authoriser approves or rejects the request; the change and its reason are kept in the audit trail.</p>
        <div style={{ display: "grid", gap: 12 }}>
          <TextField type="number" label="Revised estimate – Net of ITC (₹)" value={value} onChange={(e) => setValue(e.target.value)} helperText={value ? rs(value) : " "} />
          <TextField multiline minRows={2} label="Reason for revision" value={reason} onChange={(e) => setReason(e.target.value)} inputProps={{ maxLength: 2000 }} />
        </div>
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Cancel</Button><Button variant="contained" disabled={!value || reason.trim().length < 5} onClick={send}>Send for authorisation</Button></DialogActions>
    </Dialog>);
}

// ------------------------------------------------------------------ 4. Indent Summary (view only)
type SummaryRow = Proj & { serial: number; estimate_net: number | null; estimate_gross: number | null; estimate_source: string; frozen: boolean };

export function IndentSummary() {
  const { data, error, isLoading } = useQuery({ queryKey: ["mm", "chain", "summary"], queryFn: () => get<{ rows: SummaryRow[] }>("/mm/chain/summary"), retry: false });
  const [q, setQ] = useState(""), [msg, setMsg] = useState("");
  if (error) return <NoAccess error={error} />;
  const rows = (data?.rows || []).filter((r) => !q || `${r.indent_no} ${r.description} ${r.indenting_department} ${r.dealing_officer || ""}`.toLowerCase().includes(q.toLowerCase()));
  return (
    <div className="pm-page" {...page("Indent Summary", "View-only dashboard fetched from Registration, Stage Management and the A/T Register")}>
      <Flow at={3} />
      {msg && <Alert severity="error" onClose={() => setMsg("")}>{msg}</Alert>}
      <Card title={`Indent Summary (${rows.length})`} sub="No entry on this screen: every column comes from its source record."
        actions={<><TextField size="small" label="Search" value={q} onChange={(e) => setQ(e.target.value)} />
          <Button variant="outlined" onClick={() => download("/mm/chain/summary/export", "Indent_Summary.xlsx").catch((e) => setMsg(errorMessage(e)))}>⤓ Excel</Button></>}>
        {isLoading ? <CircularProgress size={24} /> : (
          <div className="pm-table-wrap mm-register"><table className="pm-table">
            <thead><tr><th>Sl.</th><th>Description</th><th>Indenting Dept.</th><th>DO</th><th>Indent / PR No.</th><th>Received</th><th className="num">Estimate LCNITC</th>
              <th className="num">Gross Estimate incl. GST</th><th>NIT Date</th><th>Sch. TOD</th><th>Actual TOD</th><th>RA / Price Bid Opening</th><th>Bid Validity</th>
              <th>Present Status</th><th>Remarks</th><th>Last Changed</th></tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.project_id} className={r.overdue ? "mm-overdue" : ""}>
                <td>{r.serial}</td><td className="mm-desc"><b>{r.name}</b>{r.description && r.description !== r.name && <div className="pm-small pm-muted">{r.description}</div>}</td>
                <td>{r.indenting_department}</td><td>{r.dealing_officer || "—"}</td><td className="pm-code">{r.indent_no}</td><td className="nowrap">{d8(r.received_date)}</td>
                <td className="num nowrap">{rs(r.estimate_net)}<div className="pm-small pm-muted">{r.frozen ? "Final" : r.estimate_source}</div></td>
                <td className="num nowrap">{rs(r.estimate_gross)}</td>
                <td className="nowrap">{d8(r.nit_date)}</td><td className="nowrap">{d8(r.sch_tod)}</td><td className="nowrap">{d8(r.act_tod)}</td><td className="nowrap">{d8(r.ra_date)}</td>
                <td className="nowrap">{d8(r.bid_validity_date)}</td>
                <td>{r.present_status}{r.overdue > 0 && <div><Pill tone="red">{r.delay_days} d delay</Pill></div>}</td>
                <td className="mm-desc pm-small">{r.remarks || "—"}</td>
                <td className="pm-small nowrap">{dt16(r.last_change.at)}<div className="pm-muted">{r.last_change.by || ""}</div></td>
              </tr>))}</tbody>
          </table>{!rows.length && <Empty>No registered indents.</Empty>}</div>)}
      </Card>
    </div>);
}

// ------------------------------------------------------------------ 5. Timeline and MIS
type Tl = { totals: Record<string, number>; byStage: { stage: string; count: number }[];
  projects: (Pick<Proj, "project_id" | "sl_no" | "indent_no" | "name" | "indenting_department" | "dealing_officer" | "project_type" | "current_stage" | "current_activity" |
    "present_status" | "overdue" | "delay_days" | "milestones_done" | "milestones_total" | "estimate" | "at_status" | "at_issued" | "order_net" | "savings" | "last_change" | "received_date"> &
    { items: { no: string; name: string; stage: string; kind: string; planned: string | null; actual: string | null; amount: number | null; status: string; delay_days: number }[] })[] };

export function TimelineMis() {
  const { data, error } = useQuery({ queryKey: ["mm", "chain", "timeline"], queryFn: () => get<Tl>("/mm/chain/timeline"), retry: false });
  const [open, setOpen] = useState<string | null>(null), [stage, setStage] = useState("");
  if (error) return <NoAccess error={error} />;
  if (!data) return <CircularProgress size={24} />;
  const t = data.totals;
  const rows = data.projects.filter((p) => !stage || (p.at_issued ? "A/T issued" : p.current_stage) === stage);
  return (
    <div className="pm-page" {...page("Timeline and MIS", "Planned vs actual milestones, delay, estimates and tender / A/T status")}>
      <Flow at={4} />
      <div className="pm-grid g-4">
        <Kpi label="Projects" value={t.projects} foot={`${t.frozen} with final approved estimate`} />
        <Kpi label="Current Dynamic Estimate" value={rs(t.estimate_net)} tone="accent" foot={`Gross incl. GST ${rs(t.estimate_gross)}`} />
        <Kpi label="Overdue milestones" value={t.overdue_items} tone="red" foot={`in ${t.overdue_projects} project(s)`} />
        <Kpi label="A/Ts issued" value={t.at_issued} tone="green" foot={`Order value ${rs(t.order_net)} · savings ${rs(t.savings)}`} />
      </div>
      <Card title="Projects by current stage">
        <div className="pm-actions">{data.byStage.map((s) => (
          <button key={s.stage} type="button" className={`pm-tab ${stage === s.stage ? "active" : ""}`} onClick={() => setStage(stage === s.stage ? "" : s.stage)}>{s.stage} · {s.count}</button>))}</div>
      </Card>
      <Card title={`Timeline (${rows.length})`} sub="Click a project for its milestone sequence: planned (target) date, actual date and delay.">
        <div className="pm-table-wrap"><table className="pm-table">
          <thead><tr><th>Indent / PR No.</th><th>Project</th><th>Current stage / activity</th><th>Progress</th><th className="num">Delay</th><th className="num">Dynamic Estimate</th>
            <th className="num">Final Approved</th><th>Tender / A/T</th><th>Last updated</th></tr></thead>
          <tbody>{rows.map((p) => (
            <Fragment key={p.project_id}>
              <tr className="click" onClick={() => setOpen(open === p.project_id ? null : p.project_id)}>
                <td className="pm-code">{p.indent_no}</td><td><b>{p.name}</b><div className="pm-small pm-muted">{p.indenting_department} · {p.dealing_officer || "—"}</div></td>
                <td>{p.current_stage}{p.current_activity && <div className="pm-small pm-muted">{p.current_activity.no} – {p.current_activity.name}</div>}</td>
                <td style={{ minWidth: 120 }}><div className="mm-bar"><i style={{ width: `${pct(p.milestones_done, p.milestones_total)}%` }} /></div><span className="pm-small">{p.milestones_done}/{p.milestones_total}</span></td>
                <td className="num">{p.overdue ? <Pill tone="red">{p.delay_days} d</Pill> : "—"}</td>
                <td className="num nowrap">{rs(p.estimate.net)}<div className="pm-small pm-muted">{p.estimate.source}</div></td>
                <td className="num nowrap">{p.estimate.frozen ? rs(p.estimate.final) : "—"}</td>
                <td>{p.at_status}{p.savings != null && <div className="pm-small pm-muted">savings {rs(p.savings)}</div>}</td>
                <td className="pm-small nowrap">{dt16(p.last_change.at)}<div className="pm-muted">{p.last_change.by || ""}</div></td>
              </tr>
              {open === p.project_id && <tr><td colSpan={9} style={{ background: "#f7f9fb" }}>
                <table className="pm-table mm-tl"><thead><tr><th>No.</th><th>Milestone</th><th>Stage</th><th>Planned</th><th>Actual / Amount</th><th>Status</th><th className="num">Delay</th><th style={{ width: "30%" }}>Timeline</th></tr></thead>
                  <tbody>{p.items.map((i) => <tr key={i.no + i.name}><td className="pm-code">{i.no}</td><td>{i.name}</td><td className="pm-small">{i.stage}</td><td className="nowrap">{d8(i.planned)}</td>
                    <td className="nowrap">{i.kind === "Amount" ? rs(i.amount) : d8(i.actual)}</td><td><Pill tone={statusTone(i.status)}>{i.status}</Pill></td>
                    <td className="num">{i.delay_days ? `${i.delay_days} d` : "—"}</td><td><Gantt planned={i.planned} actual={i.actual} items={p.items} /></td></tr>)}</tbody></table>
              </td></tr>}
            </Fragment>))}</tbody>
        </table>{!rows.length && <Empty>No projects.</Empty>}</div>
      </Card>
    </div>);
}
/** Planned (outline) and actual (filled) markers on the project's date range. */
function Gantt({ planned, actual, items }: { planned: string | null; actual: string | null; items: { planned: string | null; actual: string | null }[] }) {
  const all = items.flatMap((i) => [i.planned, i.actual]).filter(Boolean).map((d) => new Date(d as string).getTime());
  if (!all.length || (!planned && !actual)) return <span className="pm-small pm-muted">—</span>;
  const lo = Math.min(...all), hi = Math.max(...all, lo + 86400000);
  const x = (d: string) => `${((new Date(d).getTime() - lo) / (hi - lo)) * 100}%`;
  return (
    <div className="mm-gantt">
      {planned && <i className="p" style={{ left: x(planned) }} title={`Planned ${d8(planned)}`} />}
      {actual && <i className={`a ${planned && actual > planned ? "late" : ""}`} style={{ left: x(actual) }} title={`Actual ${d8(actual)}`} />}
    </div>);
}

// ------------------------------------------------------------------ Masters: GST, Vendors, Estimate revisions
export function MmMasters() {
  const { data: meta, error } = useMeta();
  const [tab, setTab] = useState("vendors");
  if (error) return <NoAccess error={error} />;
  if (!meta) return <CircularProgress size={24} />;
  return (
    <div className="pm-page" {...page("Masters", "Vendor Master, GST Master and authorised estimate revisions")}>
      <div className="pm-tabs">{[["vendors", "Vendor Master"], ["gst", "GST Master"], ...(meta.admin ? [["modes","Tender Modes"]] : []), ["revisions", "Estimate revisions"]].map(([k, l]) => (
        <button key={k} type="button" className={`pm-tab ${tab === k ? "active" : ""}`} onClick={() => setTab(k)}>{l}</button>))}</div>
      {tab === "modes" && meta.admin && <TenderModes meta={meta} />}
      {tab === "vendors" && <Vendors meta={meta} />}
      {tab === "gst" && <Gst />}
      {tab === "revisions" && <Revisions />}
    </div>);
}

function TenderModes({meta}: {meta: Meta}) {
  const qc = useQueryClient();
  const [draft, setDraft] = useState(meta.tenderModes.join("\n"));
  const [error, setError] = useState(""), [saved, setSaved] = useState(false);
  const save = async () => {
    try {
      await api.put("/mm/tender-modes", {modes: draft.split("\n").map(m => m.trim()).filter(Boolean)});
      await qc.invalidateQueries({queryKey:["mm"]});
      setSaved(true); setError("");
    } catch (e) { setError(clean(e)); }
  };
  return <Card title="Tender modes">
    {error && <Alert severity="error">{error}</Alert>}
    {saved && <Alert severity="success">Tender modes saved</Alert>}
    <TextField multiline fullWidth label="Modes (one per line)" value={draft} onChange={e => {setSaved(false); setDraft(e.target.value);}} />
    <Button onClick={save}>Save modes</Button>
  </Card>;
}

function Vendors({ meta }: { meta: Meta }) {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["mm", "chain", "vendors"], queryFn: () => get<Vendor[]>("/mm/chain/vendors") });
  const [edit, setEdit] = useState<Partial<Vendor> | null>(null), [err, setErr] = useState(""), [msg, setMsg] = useState(""), [q, setQ] = useState("");
  const save = async () => {
    if (!edit) return;
    setErr("");
    const body = { name: edit.name || "", gstin: edit.gstin || null, msme: edit.msme || "No", msme_no: edit.msme_no || null, contact_person: edit.contact_person || null,
      mobile: edit.mobile || null, email: edit.email || null, address: edit.address || null, is_active: edit.is_active ?? true };
    try { const r = edit.id ? await api.put(`/mm/chain/vendors/${edit.id}`, body) : await api.post("/mm/chain/vendors", body); setMsg(r.data.message); setEdit(null); void qc.invalidateQueries({ queryKey: ["mm"] }); }
    catch (e) { setErr(clean(e)); }
  };
  const rows = (data || []).filter((v) => !q || `${v.name} ${v.gstin || ""}`.toLowerCase().includes(q.toLowerCase()));
  const f = (k: keyof Vendor, label: string, extra: object = {}) => <TextField label={label} value={(edit?.[k] as string) ?? ""} onChange={(e) => setEdit((x) => ({ ...x, [k]: e.target.value }))} {...extra} />;
  return (
    <Card title={`Vendor Master (${rows.length})`} sub="Contractors / suppliers for the A/T Register: MSME status, GSTIN and contact details are fetched from here."
      actions={<><TextField size="small" label="Search" value={q} onChange={(e) => setQ(e.target.value)} />{meta.canVendors && <Button variant="contained" onClick={() => setEdit({ msme: "No", is_active: true })}>＋ Add vendor</Button>}</>}>
      {msg && <Alert severity="success" onClose={() => setMsg("")} sx={{ mb: 1 }}>{msg}</Alert>}
      <div className="pm-table-wrap"><table className="pm-table">
        <thead><tr><th>Name</th><th>GSTIN</th><th>MSME</th><th>Contact</th><th>Status</th><th>Updated</th><th /></tr></thead>
        <tbody>{rows.map((v) => <tr key={v.id}><td><b>{v.name}</b></td><td className="pm-code">{v.gstin || "—"}</td><td>{v.msme}{v.msme_no ? ` · ${v.msme_no}` : ""}</td>
          <td className="pm-small">{[v.contact_person, v.mobile, v.email].filter(Boolean).join(" · ") || "—"}</td>
          <td>{v.is_active ? <Pill tone="green">Active</Pill> : <Pill>Inactive</Pill>}</td><td className="pm-small">{v.updated_by || ""} {dt16(v.updated_at)}</td>
          <td className="actions">{meta.canVendors && <Button size="small" onClick={() => setEdit(v)}>Edit</Button>}</td></tr>)}</tbody>
      </table>{!rows.length && <Empty>No vendors yet.</Empty>}</div>
      {edit && <Dialog open onClose={() => setEdit(null)} maxWidth="md" fullWidth>
        <DialogTitle>{edit.id ? `Edit vendor · ${edit.name}` : "Add vendor"}</DialogTitle>
        <DialogContent>{err && <Alert severity="error" sx={{ mb: 1 }}>{err}</Alert>}
          <div className="pm-form-grid">
            {f("name", "Vendor name *", { inputProps: { maxLength: 200 } })}{f("gstin", "GSTIN", { inputProps: { maxLength: 15 }, helperText: "15 characters, e.g. 21AAACS1234A1Z5" })}
            <TextField select label="MSME" value={edit.msme || "No"} onChange={(e) => setEdit((x) => ({ ...x, msme: e.target.value }))}><MenuItem value="Yes">Yes</MenuItem><MenuItem value="No">No</MenuItem></TextField>
            {f("msme_no", "MSME / Udyam No.")}{f("contact_person", "Contact person")}{f("mobile", "Mobile")}{f("email", "Email")}
            {f("address", "Address", { className: "full", multiline: true })}
            <TextField select label="Status" value={edit.is_active === false ? "0" : "1"} onChange={(e) => setEdit((x) => ({ ...x, is_active: e.target.value === "1" }))}>
              <MenuItem value="1">Active</MenuItem><MenuItem value="0">Inactive</MenuItem></TextField>
          </div></DialogContent>
        <DialogActions><Button onClick={() => setEdit(null)}>Cancel</Button><Button variant="contained" onClick={save}>Save</Button></DialogActions>
      </Dialog>}
    </Card>);
}

function Gst() {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["mm", "chain", "gst"], queryFn: () => get<{ rows: { id: string; category: string; rate: number; effective_from: string; reason: string; is_active: boolean;
    created_by: string; created_at: string; withdrawn_by: string | null }[]; current: { category: string; rate: number | null }[]; canEdit: boolean }>("/mm/chain/gst") });
  const [f, setF] = useState({ category: "", rate: "", effective_from: "", reason: "" }), [msg, setMsg] = useState<Msg>(null);
  const add = async () => {
    try { const r = await api.post("/mm/chain/gst", { ...f, rate: Number(f.rate) }); setMsg({ ok: true, text: r.data.message }); setF({ category: "", rate: "", effective_from: "", reason: "" }); void qc.invalidateQueries({ queryKey: ["mm"] }); }
    catch (e) { setMsg({ ok: false, text: clean(e) }); }
  };
  const withdraw = async (id: string) => {
    if (!window.confirm("Withdraw this GST entry? The earlier rate of the category applies again.")) return;
    try { const r = await api.post(`/mm/chain/gst/${id}/withdraw`); setMsg({ ok: true, text: r.data.message }); void qc.invalidateQueries({ queryKey: ["mm"] }); }
    catch (e) { setMsg({ ok: false, text: clean(e) }); }
  };
  return (
    <Card title="GST Master" sub="Rate per category with its effective date. A revision adds a new entry with its reason; earlier entries stay. Frozen (final) estimates keep the rate of their freeze.">
      {msg && <Alert severity={msg.ok ? "success" : "error"} onClose={() => setMsg(null)} sx={{ mb: 1 }}>{msg.text}</Alert>}
      <div className="pm-actions" style={{ marginBottom: 8 }}>{data?.current.map((c) => <Pill key={c.category} tone="blue">{c.category}: {c.rate ?? "—"}% now</Pill>)}</div>
      {data?.canEdit && <div className="pm-actions" style={{ marginBottom: 12 }}>
        <Autocomplete freeSolo size="small" options={data.current.map((c) => c.category)} inputValue={f.category} onInputChange={(_, v) => setF((x) => ({ ...x, category: v }))}
          renderInput={(p) => <TextField {...p} label="Category" />} sx={{ minWidth: 200 }} />
        <TextField size="small" type="number" label="Rate %" value={f.rate} onChange={(e) => setF((x) => ({ ...x, rate: e.target.value }))} sx={{ width: 100 }} />
        <TextField size="small" type="date" label="Effective from" value={f.effective_from} onChange={(e) => setF((x) => ({ ...x, effective_from: e.target.value }))} InputLabelProps={{ shrink: true }} />
        <TextField size="small" label="Reason / notification" value={f.reason} onChange={(e) => setF((x) => ({ ...x, reason: e.target.value }))} sx={{ flex: 1, minWidth: 200 }} />
        <Button variant="contained" disabled={!f.category || f.rate === "" || !f.effective_from || f.reason.trim().length < 3} onClick={add}>Add rate / revision</Button>
      </div>}
      {!data?.canEdit && <Alert severity="info" sx={{ mb: 1 }}>View only: GST revisions need Admin or the "Authorise estimate revisions and the GST Master" right.</Alert>}
      <div className="pm-table-wrap"><table className="pm-table">
        <thead><tr><th>Category</th><th className="num">Rate</th><th>Effective from</th><th>Reason</th><th>Entered</th><th>Status</th><th /></tr></thead>
        <tbody>{(data?.rows || []).map((g) => <tr key={g.id}><td>{g.category}</td><td className="num">{g.rate}%</td><td>{d8(g.effective_from)}</td><td>{g.reason}</td>
          <td className="pm-small">{g.created_by} · {dt16(g.created_at)}</td><td>{g.is_active ? <Pill tone="green">Active</Pill> : <Pill>Withdrawn · {g.withdrawn_by}</Pill>}</td>
          <td className="actions">{data?.canEdit && g.is_active && <Button size="small" color="error" onClick={() => withdraw(g.id)}>Withdraw</Button>}</td></tr>)}</tbody>
      </table></div>
    </Card>);
}

function Revisions() {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["mm", "chain", "revisions"], queryFn: () => get<{ rows: Revision[]; canAuthorise: boolean }>("/mm/chain/revisions") });
  const [msg, setMsg] = useState<Msg>(null);
  const decide = async (r: Revision, approve: boolean) => {
    const note = window.prompt(approve ? `Approve revising ${r.indent_no} from ${rs(r.old_value)} to ${rs(r.new_value)}?\n\nNote (optional):` : `Reject the revision of ${r.indent_no}?\n\nReason (required):`);
    if (note === null) return;
    try { const res = await api.post(`/mm/chain/revisions/${r.id}/decide`, { approve, note }); setMsg({ ok: true, text: res.data.message }); void qc.invalidateQueries({ queryKey: ["mm"] }); }
    catch (e) { setMsg({ ok: false, text: clean(e) }); }
  };
  return (
    <Card title="Estimate revisions" sub="Corrections of a final (frozen) estimate: requested with a reason, decided by an authoriser other than the requester.">
      {msg && <Alert severity={msg.ok ? "success" : "error"} onClose={() => setMsg(null)} sx={{ mb: 1 }}>{msg.text}</Alert>}
      <div className="pm-table-wrap"><table className="pm-table">
        <thead><tr><th>Indent / PR No.</th><th>Project</th><th className="num">Final estimate</th><th className="num">Revised to</th><th>Reason</th><th>Requested</th><th>Status</th><th /></tr></thead>
        <tbody>{(data?.rows || []).map((r) => <tr key={r.id}><td className="pm-code">{r.indent_no}</td><td>{r.name}</td><td className="num nowrap">{rs(r.old_value)}</td><td className="num nowrap">{rs(r.new_value)}</td>
          <td>{r.reason}</td><td className="pm-small">{r.requested_by} · {dt16(r.requested_at)}</td>
          <td><Pill tone={r.status === "Approved" ? "green" : r.status === "Rejected" ? "red" : "amber"}>{r.status}</Pill>
            {r.decided_by && <div className="pm-small pm-muted">{r.decided_by} · {dt16(r.decided_at)}{r.decision_note ? ` · ${r.decision_note}` : ""}</div>}</td>
          <td className="actions">{data?.canAuthorise && r.status === "Pending" && <><Button size="small" onClick={() => decide(r, true)}>Approve</Button><Button size="small" color="error" onClick={() => decide(r, false)}>Reject</Button></>}</td></tr>)}</tbody>
      </table>{!data?.rows.length && <Empty>No revision requests.</Empty>}</div>
    </Card>);
}
