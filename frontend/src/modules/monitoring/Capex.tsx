import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, CircularProgress, MenuItem, TextField } from "@mui/material";
import { Bar, BarChart, CartesianGrid, Legend, Line, ComposedChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, errorMessage, get } from "../../api/client";
import { download } from "../../api/download";
import { Card, Empty, Kpi, Pill } from "./components";
import { cr, fmtDate, num, pct, usePmMe, usePmMutate, useProjects } from "./pm";

const page = (title: string, description: string) => ({ "data-page-eyebrow": "CAPEX", "data-page-title": title, "data-page-description": description });
const TONE: Record<string, string> = { draft: "amber", approved: "green", locked: "blue" };
type Plan = { id: string; fy: string; plan_type: "BE" | "RE"; version: number; name: string; status: string; effective: boolean; created_by: string; created_at: string | null; approved_by: string | null; approved_at: string | null; remarks: string };
export type Overview = { fy: string; fys: string[]; plans: Plan[]; effective: Record<string, string>; months: string[];
  monthly: { label: string; be: number; re: number; actual: number; billed: number }[];
  schemeGroups: { key: string; parent: string | null; label: string }[];
  projects: { group: string; gross: number; stage: string; project_id: string; code: string; name: string; category: string; be: number; re: number; actual: number; dropped: boolean }[];
  canCreate: boolean; canApprove: boolean; admin: boolean };
type Msg = { ok: boolean; text: string } | null;
const TABS: [string, string][] = [["dashboard", "CAPEX Dashboard"], ["planning", "CAPEX Planning"], ["actuals", "CAPEX Actuals"], ["approval", "CAPEX Approval"]];

export const useCapexOverview = (fy?: string) =>
  useQuery({ queryKey: ["pm", "capex", fy], enabled: !!fy, queryFn: () => get<Overview>("/monitoring/capex/overview", { fy }) });

function useRun() {
  const [msg, setMsg] = useState<Msg>(null);
  const run = async <T,>(fn: () => Promise<{ message: string; data: T }>) => {
    setMsg(null);
    try { const r = await fn(); setMsg({ ok: true, text: r.message }); return r; } catch (e) { setMsg({ ok: false, text: (e as Error).message }); return null; }
  };
  return { msg, setMsg, run };
}
const Notice = ({ m, onClose }: { m: Msg; onClose: () => void }) => (m ? <Alert severity={m.ok ? "success" : "error"} onClose={onClose}>{m.text}</Alert> : null);

/** CAPEX (tabs: CAPEX Dashboard, CAPEX Planning, CAPEX Actuals, CAPEX Approval). */
export function CapexPage() {
  const { me } = usePmMe();
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") || "dashboard";
  const fy = params.get("fy") || me?.fy || "";
  const { data } = useCapexOverview(fy);
  const set = (next: Record<string, string>) => setParams(Object.fromEntries(Object.entries({ tab, fy, ...next }).filter(([, v]) => v)));
  const y = Number((me?.fy || "2026").slice(0, 4));
  const fys = [...new Set([...(data?.fys || []), ...[-2, -1, 0, 1].map((d) => `${y + d}-${String((y + d + 1) % 100).padStart(2, "0")}`)])].sort();
  return (
    <div className="pm-page" {...page(TABS.find(([k]) => k === tab)?.[1] || "CAPEX", `Financial management · FY ${fy}`)}>
      <Card>
        <div className="pm-tabs" style={{ marginBottom: 12 }}>
          {TABS.map(([k, l]) => <button key={k} type="button" className={`pm-tab ${k === tab ? "active" : ""}`} onClick={() => set({ tab: k, plan: "" })}>{l}</button>)}
        </div>
        <div className="pm-actions">
          <TextField select size="small" label="FY" value={fy} onChange={(e) => set({ fy: e.target.value, plan: "" })}>{fys.map((f) => <MenuItem key={f} value={f}>{f}</MenuItem>)}</TextField>
          <span className="pm-small pm-muted">Financial-year-wise and project-wise CAPEX (₹ Cr)</span>
        </div>
      </Card>
      {!data ? <CircularProgress size={24} /> : tab === "dashboard" ? <CapexOverview data={data} />
        : tab === "planning" ? <Plans fy={fy} overview={data} planId={params.get("plan") || ""} setPlan={(id) => set({ plan: id })} />
        : tab === "approval" ? <Approval fy={fy} overview={data} open={(id) => set({ tab: "planning", plan: id })} /> : <Actuals fy={fy} />}
    </div>
  );
}

/** Monthly plan vs actual chart + table (also used on the Dashboard Overview). */
export function CapexPlanVsActual({ data }: { data: Overview }) {
  const plan = data.monthly.map((m) => (data.effective.RE ? m.re : m.be));
  let cum = 0;
  const cumPlan = plan.map((v) => (cum = Math.round((cum + v) * 100) / 100));
  const rows = data.monthly.map((m, i) => ({ month: m.label, Plan: plan[i], Actual: m.actual, "Cumulative plan": cumPlan[i] }));
  return (
    <>
      <div style={{ width: "100%", height: 280 }}>
        <ResponsiveContainer>
          <ComposedChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: -4 }}>
            <CartesianGrid stroke="#edf1f5" /><XAxis dataKey="month" fontSize={12} />
            <YAxis yAxisId="m" fontSize={12} /><YAxis yAxisId="c" orientation="right" fontSize={12} />
            <Tooltip formatter={(v) => num(Number(v))} /><Legend />
            <Bar yAxisId="m" dataKey="Plan" fill="#7f95ab" /><Bar yAxisId="m" dataKey="Actual" fill="#0f2a4a" />
            <Line yAxisId="c" type="monotone" dataKey="Cumulative plan" stroke="#c77700" strokeWidth={2} dot={false} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <div className="pm-table-wrap"><table className="pm-table">
        <thead><tr><th>Metric</th>{data.months.map((m) => <th key={m} className="num">{m.slice(0, 3)}</th>)}<th className="num">Total</th></tr></thead>
        <tbody>
          {(["be", "re", "actual"] as const).map((k) => (
            <tr key={k}><td><b>{k === "actual" ? "Actual" : k.toUpperCase()}</b></td>{data.monthly.map((m, i) => <td key={i} className="num">{num(m[k])}</td>)}
              <td className="num"><b>{num(data.monthly.reduce((a, m) => a + m[k], 0))}</b></td></tr>))}
          <tr><td><b>Cumulative Plan</b></td>{cumPlan.map((v, i) => <td key={i} className="num">{num(v)}</td>)}<td /></tr>
        </tbody>
      </table></div>
      <p className="pm-small pm-muted">All values in ₹ Crore. Plan = effective {data.effective.RE ? "RE" : "BE"} plan by month.</p>
    </>
  );
}

function CapexOverview({ data }: { data: Overview }) {
  const nav = useNavigate();
  const [closed, setClosed] = useState<string[]>([]);
  const groups = data.schemeGroups || [];
  const money = (v: number) => v.toLocaleString("en-IN", {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const t = data.projects.reduce((a, p) => ({ be: a.be + p.be, re: a.re + p.re, actual: a.actual + p.actual }), { be: 0, re: 0, actual: 0 });
  return (
    <>
      <div className="pm-grid g-4">
        <Kpi label="Budget Estimate (BE)" value={cr(t.be)} foot={`Effective BE plan ${data.effective.BE ? "✓" : "—"}`} />
        <Kpi label="Revised Estimate (RE)" value={cr(t.re)} foot={`${t.be ? num(((t.re - t.be) / t.be) * 100) : 0}% vs BE · effective RE ${data.effective.RE ? "✓" : "—"}`} tone="accent" />
        <Kpi label="Actual expenditure" value={cr(t.actual)} foot="Booked to date" tone="green" />
        <Kpi label="Utilisation of RE" value={pct(t.re ? (t.actual / t.re) * 100 : 0)} foot={`Balance ${cr(Math.max(t.re - t.actual, 0))}`} tone="red" />
      </div>
      <Card title="Monthly allocations versus actual" sub="Effective BE / RE plans, actual expenditure and billed milestones (₹ Cr)">
        <div style={{ width: "100%", height: 280 }}>
          <ResponsiveContainer>
            <BarChart data={data.monthly.map((m) => ({ month: m.label, BE: m.be, RE: m.re, Actual: m.actual, Billed: m.billed }))}>
              <CartesianGrid stroke="#edf1f5" /><XAxis dataKey="month" fontSize={12} /><YAxis fontSize={12} /><Tooltip formatter={(v) => num(Number(v))} /><Legend />
              <Bar dataKey="BE" fill="#7f95ab" /><Bar dataKey="RE" fill="#1b4f9c" /><Bar dataKey="Actual" fill="#0f2a4a" /><Bar dataKey="Billed" fill="#c77700" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </Card>
      <Card title="Project-wise CAPEX (₹ crore)" actions={<>
        <Button onClick={() => setClosed([])}>Expand all</Button>
        <Button onClick={() => setClosed(groups.map(g => g.key))}>Collapse all</Button>
      </>}>
        <div className="pm-table-wrap"><table className="pm-table">
          <thead><tr><th>Scheme / project</th><th>Stage</th>{["Gross cost","BE","RE","Actual","RE balance"].map(h => <th className="num" key={h}>{h}</th>)}</tr></thead>
          <tbody>{groups.flatMap(g => {
            if (g.parent && closed.includes(g.parent)) return [];
            const keys = [g.key, ...groups.filter(c => c.parent === g.key).map(c => c.key)];
            const rows = data.projects.filter(p => keys.includes(p.group));
            const cells = (gross: number, be: number, re: number, actual: number) =>
              [gross, be, re, actual, re - actual].map((v,i) => <td key={i} className="num">{money(v)}</td>);
            const sum = (k: "gross" | "be" | "re" | "actual") => rows.reduce((n,p) => n+p[k],0);
            return [<tr key={g.key} className="pm-total-row"><td style={{paddingLeft:g.parent?22:8}}>
              <Button size="small" aria-expanded={!closed.includes(g.key)} onClick={() => setClosed(x => x.includes(g.key)?x.filter(k=>k!==g.key):[...x,g.key])}>
                {closed.includes(g.key)?"▸":"▾"} {g.key}. {g.label}</Button></td><td/>{cells(sum("gross"),sum("be"),sum("re"),sum("actual"))}</tr>,
              ...(!closed.includes(g.key)?rows.filter(p=>p.group===g.key).map(p=><tr key={p.project_id}><td style={{paddingLeft:36}}><a onClick={()=>nav("/monitoring/details?id="+p.project_id)}>{p.name}</a></td><td>{p.stage}</td>{cells(p.gross,p.be,p.re,p.actual)}</tr>):[])];
          })}</tbody><tfoot><tr className="pm-total-row"><td>E. Total CAPEX</td><td/>{[data.projects.reduce((n,p)=>n+p.gross,0),t.be,t.re,t.actual,t.re-t.actual].map((v,i)=><td key={i} className="num">{money(v)}</td>)}</tr></tfoot>
        </table></div>
      </Card>
    </>
  );
}

type Row = { id: string | null; level: number; label: string; project_id: string | null; months: (number | string)[]; category?: string | null; viewKey?: string };
type PlanData = { projectFacts: Record<string, {name:string; gross:number|null; opening:number; canEditOpening:boolean}>; plan: Plan; rows: (Row & { total: number })[]; months: string[]; monthly: number[]; total: number; canEdit: boolean; plantRowsLocked: boolean;
  canApprove: boolean; canMakeEffective: boolean; canLock: boolean; canUnlock: boolean; canDelete: boolean };

function Plans({ fy, overview, planId, setPlan }: { fy: string; overview: Overview; planId: string; setPlan: (id: string) => void }) {
  const mutate = usePmMutate();
  const { msg, setMsg, run } = useRun();
  const [f, setF] = useState({ type: "BE", remarks: "" });
  if (planId && overview.plans.some((p) => p.id === planId)) return <PlanEditor planId={planId} onBack={() => setPlan("")} />;
  const create = async () => {
    const r = await run(() => mutate<PlanData>("post", "/capex/plans", { fy, plan_type: f.type, remarks: f.remarks }));
    if (r) setPlan((r.data as PlanData).plan.id);
  };
  return (
    <>
      <Notice m={msg} onClose={() => setMsg(null)} />
      <div className="pm-grid g-21">
        <Card title={`Plan versions · FY ${fy}`} sub="Draft → approved → effective (→ locked). The effective plan sets project BE / RE.">
          <div className="pm-table-wrap"><table className="pm-table">
            <thead><tr><th>Plan</th><th>Type</th><th>Version</th><th>Status</th><th>Created</th><th>Approved</th><th /></tr></thead>
            <tbody>{overview.plans.map((p) => (
              <tr key={p.id} className="click" onClick={() => setPlan(p.id)}>
                <td><b>{p.name}</b> {p.effective && <Pill tone="blue">Effective</Pill>}</td><td>{p.plan_type}</td><td>v{p.version}</td>
                <td><Pill tone={TONE[p.status]}>{p.status}</Pill></td><td className="pm-small">{p.created_by}<div className="pm-muted">{fmtDate(p.created_at)}</div></td>
                <td className="pm-small">{p.approved_by || "—"}</td><td><Button size="small">Open</Button></td>
              </tr>))}</tbody>
          </table>{!overview.plans.length && <Empty>No plans for this FY</Empty>}</div>
        </Card>
        {overview.canCreate && <Card title="New plan version">
          <div className="pm-form-grid">
            <TextField select label="Plan type" value={f.type} onChange={(e) => setF({ ...f, type: e.target.value })}>
              <MenuItem value="BE">Budget Estimate (BE)</MenuItem><MenuItem value="RE">Revised Estimate (RE)</MenuItem></TextField>
            <p className="pm-small pm-muted">Eligible projects are added automatically. Enter monthly allocations for the new plan.</p>
            <TextField className="full" label="Remarks" value={f.remarks} onChange={(e) => setF({ ...f, remarks: e.target.value })} />
          </div>
          <Button variant="contained" sx={{ mt: 2 }} onClick={create}>Create version</Button>
        </Card>}
      </div>
    </>
  );
}

function PlanEditor({ planId, onBack }: { planId: string; onBack: () => void }) {
  const mutate = usePmMutate();
  const queryClient = useQueryClient();
  const { me } = usePmMe();
  const [sheetBusy, setSheetBusy] = useState(false);
  const { data: projects = [] } = useProjects();
  const { msg, setMsg, run } = useRun();
  const { data } = useQuery({ queryKey: ["pm", "capex-plan", planId], queryFn: () => get<PlanData>(`/monitoring/capex/plans/${planId}`) });
  const [rows, setRows] = useState<Row[]>([]), [sel, setSel] = useState(0), [dirty, setDirty] = useState(false);
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const nextViewKey = useRef(0);
  const [openings, setOpenings] = useState<Record<string,string>>({});
  useEffect(() => { if (data && !dirty) setRows(data.rows.map((r) => ({ id: r.id, level: r.level, label: r.label, project_id: r.project_id, months: [...r.months], category: r.category, viewKey: r.id || `new-${nextViewKey.current++}` }))); }, [data, dirty]);
  if (!data) return <CircularProgress size={24} />;
  const ed = data.canEdit;
  const isParent = (i: number, r = rows) => i + 1 < r.length && r[i + 1].level > r[i].level;
  const upd = (fn: (r: Row[]) => Row[]) => { setDirty(true); setRows((r) => fn(r.map((x) => ({ ...x, months: [...x.months] })))); };
  const subtree = (r: Row[], i: number) => { let j = i + 1; while (j < r.length && r[j].level > r[i].level) j++; return j; };
  const indent = () => upd((r) => { if (sel > 0 && r[sel].level <= r[sel - 1].level) for (let k = sel; k < subtree(r, sel); k++) r[k].level += 1; return r; });
  const outdent = () => upd((r) => { if (r[sel]?.level > 0) for (let k = sel; k < subtree(r, sel); k++) r[k].level -= 1; return r; });
  const move = (d: number) => upd((r) => {
    const end = subtree(r, sel), block = r.slice(sel, end);
    if (d < 0) {
      let p = sel - 1; while (p > 0 && r[p].level > r[sel].level) p--;
      if (p < 0 || r[p].level !== r[sel].level) return r;
      setSel(p); return [...r.slice(0, p), ...block, ...r.slice(p, sel), ...r.slice(end)];
    }
    if (end >= r.length || r[end].level !== r[sel].level) return r;
    const nend = subtree(r, end); setSel(sel + (nend - end));
    return [...r.slice(0, sel), ...r.slice(end, nend), ...block, ...r.slice(nend)];
  });
  const add = (project?: string) => upd((r) => {
    const lvl = r[sel] ? r[sel].level + (isParent(sel, r) ? 1 : 0) : 0, at = r[sel] ? sel + 1 : 0;
    const p = projects.find((x) => x.id === project);
    r.splice(at, 0, { id: null, level: lvl, label: p ? p.name : "New row", project_id: project || null, months: Array(12).fill(0), category: p?.category, viewKey: `new-${nextViewKey.current++}` });
    setSel(at); return r;
  });
  const remove = () => upd((r) => { r.splice(sel, subtree(r, sel) - sel); setSel(Math.max(0, sel - 1)); return r; });
  const totals = rows.map((_, i) => {
    if (!isParent(i)) return rows[i].months.map((x) => Number(x) || 0);
    const end = subtree(rows, i), acc = Array(12).fill(0);
    for (let k = i + 1; k < end; k++) if (!isParent(k)) rows[k].months.forEach((v, m) => { acc[m] += Number(v) || 0; });
    return acc;
  });
  function referenceTotal(start: number, end: number, field: "gross" | "opening") {
    const ids = new Set(rows.slice(start, end).map(row => row.project_id));
    const values = [...ids].flatMap(id => {
      const value = id && (field === "opening" && openings[id] ? Number(openings[id]) : data?.projectFacts[id]?.[field]);
      return typeof value === "number" ? [value] : [];
    });
    return values.length ? values.reduce((sum,value) => sum + value, 0).toLocaleString("en-IN", {minimumFractionDigits:2, maximumFractionDigits:2}) : "—";
  }
  const grand = Array(12).fill(0);
  rows.forEach((r, i) => { if (r.level === 0) totals[i].forEach((v: number, m: number) => { grand[m] += v; }); });
  const hidden = new Set<number>();
  let collapsedLevel: number | null = null;
  rows.forEach((row, i) => {
    if (collapsedLevel !== null && row.level <= collapsedLevel) collapsedLevel = null;
    if (collapsedLevel !== null) hidden.add(i);
    else if (row.viewKey && collapsed.has(row.viewKey) && isParent(i)) collapsedLevel = row.level;
  });
  const save = async () => {
    const r = await run(() => mutate("put", `/capex/plans/${planId}/rows`, { openings: Object.fromEntries(Object.entries(openings).filter(([,v]) => v !== "").map(([id,v]) => [id, Number(v)])), rows: rows.map((x) => ({ id: x.id, level: x.level, label: x.label, project_id: x.project_id, months: x.months.map((v) => Number(v) || 0) })) }));
    if (r) { setOpenings({}); setDirty(false); }
  };
  const action = async (a: string, confirm?: string) => { if (confirm && !window.confirm(confirm)) return; if (await run(() => mutate("post", `/capex/plans/${planId}/${a}`))) setDirty(false); };
  const used = new Set(rows.map((r) => r.project_id).filter(Boolean));
  return (
    <>
      <Card>
        <div className="pm-detail-head">
          <div>
            <Button size="small" onClick={() => (!dirty || window.confirm("Discard unsaved changes to this plan?")) && onBack()}>← Saved plans</Button>{" "}
            <b style={{ fontSize: 17 }}>{data.plan.name}</b> <Pill tone={TONE[data.plan.status]}>{data.plan.status}</Pill> {data.plan.effective && <Pill tone="blue">Effective</Pill>}
            <div className="pm-small pm-muted" style={{ marginTop: 4 }}>Created by {data.plan.created_by} {fmtDate(data.plan.created_at)}{data.plan.approved_by ? ` · approved by ${data.plan.approved_by} ${fmtDate(data.plan.approved_at)}` : ""} · total {cr(grand.reduce((a, b) => a + b, 0))}{dirty ? " · unsaved changes" : ""}</div>
            {data.plantRowsLocked && <div className="pm-small" style={{ color: "#a8600c" }}>🔒 {data.plan.plan_type} entries of Plant Level AMR projects are locked by Admin</div>}
          </div>
          <div className="pm-actions">
            <Button size="small" variant="outlined" disabled={dirty || sheetBusy} onClick={async () => {
              setMsg(null); setSheetBusy(true);
              try { await download(`/monitoring/capex/plans/${planId}/spreadsheet`, `CAPEX_${data.plan.fy}_${data.plan.plan_type}.xlsx`); }
              catch (e) { setMsg({ok:false,text:errorMessage(e)}); } finally { setSheetBusy(false); }
            }}>Download Excel</Button>
            {me?.admin && ed && <Button component="label" size="small" variant="outlined" disabled={dirty || sheetBusy}>
              Upload completed Excel
              <input hidden type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" onChange={async e => {
                const file = e.target.files?.[0]; e.target.value = ""; if (!file) return;
                setMsg(null); setSheetBusy(true);
                try {
                  const response = await api.post(`/monitoring/capex/plans/${planId}/spreadsheet`, file, {headers:{"Content-Type":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}});
                  await queryClient.invalidateQueries({queryKey:["pm", "capex-plan", planId]});
                  await queryClient.invalidateQueries({queryKey:["pm", "capex"]});
                  setMsg({ok:true,text:response.data.message || "CAPEX plan uploaded successfully."});
                } catch (err) { setMsg({ok:false,text:errorMessage(err)}); } finally { setSheetBusy(false); }
              }} />
            </Button>}
            {ed && <Button size="small" variant="contained" onClick={save} disabled={!dirty}>Save</Button>}
            {data.canApprove && <Button size="small" variant="contained" color="secondary" onClick={() => action("approve", dirty ? "Unsaved changes will be lost. Approve the saved version?" : undefined)}>Approve</Button>}
            {data.canMakeEffective && <Button size="small" variant="contained" color="secondary" onClick={() => action("effective", `Make ${data.plan.name} the effective ${data.plan.plan_type} plan? Project ${data.plan.plan_type} figures will be updated.`)}>Make effective</Button>}
            {data.canLock && <Button size="small" variant="outlined" onClick={() => action("lock")}>Lock</Button>}
            {data.canUnlock && <Button size="small" variant="outlined" onClick={() => action("unlock")}>Unlock</Button>}
            {data.canDelete && <Button size="small" color="error" onClick={async () => { if (window.confirm(`Delete draft ${data.plan.name}?`) && await run(() => mutate("delete", `/capex/plans/${planId}`))) onBack(); }}>Delete</Button>}
          </div>
        </div>
        {ed && <div className="pm-actions" style={{ marginTop: 10 }}>
          <span className="pm-small pm-muted">Row {sel + 1}:</span>
          <Button size="small" onClick={indent}>→ Indent</Button><Button size="small" onClick={outdent}>← Outdent</Button>
          <Button size="small" onClick={() => move(-1)}>↑</Button><Button size="small" onClick={() => move(1)}>↓</Button>
          <Button size="small" onClick={() => add()}>＋ Group / row</Button>
          <TextField select size="small" label="＋ Project row" value="" sx={{ minWidth: 220 }} onChange={(e) => e.target.value && add(e.target.value)}>
            {projects.filter((p) => data.projectFacts[p.id] && !used.has(p.id) && !p.dropped).map((p) => <MenuItem key={p.id} value={p.id}>{p.name}</MenuItem>)}
          </TextField>
          <Button size="small" color="error" onClick={remove} disabled={!rows.length}>Remove row</Button>
        </div>}
        {dirty && <div className="pm-small pm-muted">Save your changes before downloading or uploading an Excel plan.</div>}
      </Card>
      <Notice m={msg} onClose={() => setMsg(null)} />
      <Card title="Monthly allocations (₹ Cr)" sub="Parent rows roll up their children; enter values on leaf rows">
        <div className="pm-table-wrap"><table className="pm-table pm-approval">
          <thead><tr><th>Scheme / project name</th><th>Gross cost (₹ Cr)</th><th>Actual till last FY (₹ Cr)</th>{data.months.map((m) => <th key={m} className="num">{m}</th>)}<th className="num">Total</th></tr></thead>
          <tbody>{rows.map((r, i) => {
            const parent = isParent(i), locked = data.plantRowsLocked && r.category === "Plant Level AMR";
            if (hidden.has(i)) return null;
            return (
              <tr key={r.viewKey} className={`${parent ? "pm-group-row" : ""} ${i === sel ? "selected" : ""}`} onClick={() => setSel(i)}>
                <td style={{ paddingLeft: 8 + r.level * 18 }}>{parent && <button type="button" aria-label={`${collapsed.has(r.viewKey!) ? "Expand" : "Collapse"} ${r.label}`} aria-expanded={!collapsed.has(r.viewKey!)} onClick={e => { e.stopPropagation(); setSel(i); setCollapsed(current => { const next = new Set(current); if (next.has(r.viewKey!)) next.delete(r.viewKey!); else next.add(r.viewKey!); return next; }); }} style={{border:0,background:"transparent",cursor:"pointer",color:"#174a78",padding:"2px 6px"}}>{collapsed.has(r.viewKey!) ? "▶" : "▼"}</button>}{r.project_id ? (data.projectFacts[r.project_id]?.name || "Project") : ed ? <input value={r.label} onChange={(e) => upd((x) => { x[i].label = e.target.value; return x; })} style={{ minWidth: 220 }} /> : r.label}{locked && " 🔒"}</td>
                <td className="num">{referenceTotal(i, subtree(rows,i), "gross")}</td>
                <td className="num">{ed && !locked && !parent && r.project_id && data.projectFacts[r.project_id]?.canEditOpening
                  ? <input aria-label={`Actual till last FY for ${data.projectFacts[r.project_id].name}`} type="number" min="0" step="0.01" style={{width:80}}
                      value={openings[r.project_id] ?? data.projectFacts[r.project_id].opening}
                      onChange={e => { setOpenings({...openings, [r.project_id!]: e.target.value}); setDirty(true); }} />
                  : referenceTotal(i, subtree(rows,i), "opening")}</td>
                {totals[i].map((v: number, m: number) => <td key={m} className="num">{ed && !parent && !locked
                  ? <input type="number" min="0" step="0.01" placeholder="0" value={r.months[m] === 0 ? "" : r.months[m]} onChange={(e) => upd((x) => { x[i].months[m] = e.target.value; return x; })} style={{ width: 72 }} /> : num(v)}</td>)}
                <td className="num"><b>{num(totals[i].reduce((a: number, b: number) => a + b, 0))}</b></td>
              </tr>);
          })}</tbody>
          <tfoot><tr className="pm-total-row"><td>Total</td><td className="num">{referenceTotal(0,rows.length,"gross")}</td><td className="num">{referenceTotal(0,rows.length,"opening")}</td>{grand.map((v, m) => <td key={m} className="num">{num(v)}</td>)}<td className="num">{num(grand.reduce((a, b) => a + b, 0))}</td></tr></tfoot>
        </table>{!rows.length && <Empty>No rows</Empty>}</div>
      </Card>
    </>
  );
}

type ActualsData = { fy: string; months: string[]; source?: string; rows: { project_id: string; code: string; name: string; category: string; months: number[]; total: number; canEdit: boolean; lockedMonths: number[] }[] };

function Actuals({ fy }: { fy: string }) {
  const mutate = usePmMutate();
  const { msg, setMsg, run } = useRun();
  const { data } = useQuery({ queryKey: ["pm", "capex-actuals", fy], queryFn: () => get<ActualsData>("/monitoring/capex/actuals", { fy }) });
  const [edit, setEdit] = useState<Record<string, (number | string)[]>>({});
  if (!data) return <CircularProgress size={24} />;
  const save = async (row: ActualsData["rows"][number]) => {
    if (await run(() => mutate("put", "/capex/actuals", { fy, project_id: row.project_id, months: edit[row.project_id].map((v) => Number(v) || 0) })))
      setEdit((e) => { const x = { ...e }; delete x[row.project_id]; return x; });
  };
  const tot = Array(12).fill(0);
  data.rows.forEach((r) => r.months.forEach((v, m) => { tot[m] += v; }));
  return (
    <>
      <Notice m={msg} onClose={() => setMsg(null)} />
      <Card title={`Actual expenditure · FY ${fy}`} sub={`Monthly actuals per project (₹ Cr). ${data.source || ""}`}>
        <div className="pm-table-wrap"><table className="pm-table pm-approval">
          <thead><tr><th>Project</th>{data.months.map((m) => <th key={m} className="num">{m}</th>)}<th className="num">Total</th><th /></tr></thead>
          <tbody>{data.rows.map((r) => {
            const e = edit[r.project_id];
            return (
              <tr key={r.project_id}>
                <td><b>{r.name}</b><div className="pm-code">{r.code} · {r.category}</div></td>
                {r.months.map((v, m) => <td key={m} className="num">{e && !r.lockedMonths.includes(m)
                  ? <input type="number" min="0" step="0.01" value={e[m]} onChange={(ev) => setEdit((x) => ({ ...x, [r.project_id]: x[r.project_id].map((y, k) => (k === m ? ev.target.value : y)) }))} style={{ width: 70 }} />
                  : <>{num(v)}</>}</td>)}
                <td className="num"><b>{num(e ? e.reduce<number>((a, b) => a + (Number(b) || 0), 0) : r.total)}</b></td>
                <td className="actions">{r.canEdit && (e ? <><Button size="small" variant="contained" onClick={() => save(r)}>Save</Button>
                  <Button size="small" onClick={() => setEdit((x) => { const y = { ...x }; delete y[r.project_id]; return y; })}>Cancel</Button></>
                  : <Button size="small" onClick={() => setEdit((x) => ({ ...x, [r.project_id]: [...r.months] }))}>Edit</Button>)}</td>
              </tr>);
          })}</tbody>
          <tfoot><tr className="pm-total-row"><td>Total</td>{tot.map((v, m) => <td key={m} className="num">{num(v)}</td>)}<td className="num">{num(tot.reduce((a, b) => a + b, 0))}</td><td /></tr></tfoot>
        </table>{!data.rows.length && <Empty>No projects with CAPEX in this FY</Empty>}</div>
      </Card>
    </>
  );
}

/** CAPEX Approval: drafts to approve, approved plans to make effective, lock / unlock (Admin). */
function Approval({ fy, overview, open }: { fy: string; overview: Overview; open: (id: string) => void }) {
  const mutate = usePmMutate();
  const { msg, setMsg, run } = useRun();
  const act = (id: string, a: string, confirm?: string) => { if (!confirm || window.confirm(confirm)) void run(() => mutate("post", `/capex/plans/${id}/${a}`)); };
  const groups: [string, Plan[]][] = [
    ["Awaiting approval", overview.plans.filter((p) => p.status === "draft")],
    ["Approved – not yet effective", overview.plans.filter((p) => p.status !== "draft" && !p.effective)],
    ["Effective plans", overview.plans.filter((p) => p.effective)],
  ];
  return (
    <>
      <Notice m={msg} onClose={() => setMsg(null)} />
      {groups.map(([title, list]) => (
        <Card key={title} title={`${title} · FY ${fy}`} sub={title === "Awaiting approval" ? (overview.canApprove ? "Review the plan, then approve" : "Approved by a CAPEX approver") : ""}>
          <div className="pm-table-wrap"><table className="pm-table">
            <thead><tr><th>Plan</th><th>Type</th><th>Status</th><th>Created</th><th>Approved</th><th /></tr></thead>
            <tbody>{list.map((p) => (
              <tr key={p.id}>
                <td><b>{p.name}</b>{p.remarks && <div className="pm-small pm-muted">{p.remarks}</div>}</td><td>{p.plan_type}</td>
                <td><Pill tone={TONE[p.status]}>{p.status}</Pill> {p.effective && <Pill tone="blue">Effective</Pill>}</td>
                <td className="pm-small">{p.created_by}<div className="pm-muted">{fmtDate(p.created_at)}</div></td>
                <td className="pm-small">{p.approved_by || "—"}{p.approved_at && <div className="pm-muted">{fmtDate(p.approved_at)}</div>}</td>
                <td className="actions">
                  <Button size="small" onClick={() => open(p.id)}>Open</Button>
                  {p.status === "draft" && overview.canApprove && <Button size="small" variant="contained" color="secondary" onClick={() => act(p.id, "approve", `Approve ${p.name}?`)}>Approve</Button>}
                  {p.status !== "draft" && !p.effective && overview.canApprove && <Button size="small" variant="contained" color="secondary" onClick={() => act(p.id, "effective", `Make ${p.name} the effective ${p.plan_type} plan? Project ${p.plan_type} figures will be updated.`)}>Make effective</Button>}
                  {p.status === "approved" && overview.admin && <Button size="small" onClick={() => act(p.id, "lock")}>Lock</Button>}
                  {p.status === "locked" && overview.admin && <Button size="small" onClick={() => act(p.id, "unlock")}>Unlock</Button>}
                </td>
              </tr>))}</tbody>
          </table>{!list.length && <Empty>None</Empty>}</div>
        </Card>
      ))}
    </>
  );
}
