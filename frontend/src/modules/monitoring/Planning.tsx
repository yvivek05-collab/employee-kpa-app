import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, TextField } from "@mui/material";
import { ArrowLeft } from "lucide-react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis, Bar, BarChart } from "recharts";
import { get } from "../../api/client";
import { exportDisplayedActivityTable } from "./activityTableExport";
import { download } from "../../api/download";
import { Card, Empty, Kpi, Pill, Progress } from "./components";
import { ST, fmtDate, num, pct, todayIso, usePmMe, usePmMutate, useProjects } from "./pm";
import { ReportButtons } from "../reports/Reports";

const page = (eyebrow: string, title: string, description: string) => ({ "data-page-eyebrow": eyebrow, "data-page-title": title, "data-page-description": description });
const MONTHS = ["Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec", "Jan", "Feb", "Mar"];
const NAVY = "#0f2a4a", STEEL = "#7f95ab";
type Msg = { ok: boolean; text: string; list?: string[] } | null;

function useFyOptions() {
  const { me } = usePmMe();
  return (extra: string[] = []) => {
    if (!me) return extra;
    const y = Number(me.fy.slice(0, 4));
    return [...new Set([...[-2, -1, 0, 1].map((d) => `${y + d}-${String((y + d + 1) % 100).padStart(2, "0")}`), ...extra])].sort();
  };
}
function SCurveChart({ labels, plan, actual, height = 260 }: { labels: string[]; plan: (number | null)[]; actual: (number | null)[]; height?: number }) {
  const data = labels.map((l, i) => ({ month: l, Planned: plan[i], Actual: actual[i] }));
  return (
    <div style={{ width: "100%", height }}>
      <ResponsiveContainer>
        <LineChart data={data} margin={{ top: 8, right: 16, bottom: 0, left: -8 }}>
          <CartesianGrid stroke="#edf1f5" />
          <XAxis dataKey="month" fontSize={12} /><YAxis domain={[0, 100]} fontSize={12} unit="%" />
          <Tooltip formatter={(v) => (v == null ? "—" : `${Number(v).toFixed(1)}%`)} /><Legend />
          <Line type="monotone" dataKey="Planned" stroke={STEEL} strokeDasharray="6 4" dot={false} connectNulls />
          <Line type="monotone" dataKey="Actual" stroke={NAVY} strokeWidth={2} dot={{ r: 3 }} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
function Back({ to }: { to?: string }) {
  const nav = useNavigate();
  return <Button size="small" startIcon={<ArrowLeft size={16} />} onClick={() => (to ? nav(to) : nav(-1))} sx={{ justifySelf: "start" }}>Back</Button>;
}
function Notice({ m, onClose }: { m: Msg; onClose: () => void }) {
  if (!m) return null;
  return <Alert severity={m.ok ? "success" : "error"} onClose={onClose}>{m.text}{m.list && m.list.length > 0 && <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>{m.list.map((x) => <li key={x}>{x}</li>)}</ul>}</Alert>;
}

// ------------------------------------------------------------------ S-Curve Planning
type PlanRow = { id: string; name: string; status: string; active: boolean; fy: string; created_by: string; created_at: string | null; published_by: string | null; published_at: string | null };
type Act = { id: string | null; grp: string; name: string; uom: string; scope_qty: number | string; weight: number | string; actual_till_last_fy: number | string; start: string | null; finish: string | null; expected_finish: string | null; months: (number | string)[]; future_months?: Record<string, number | string>; future_actuals?: Record<string, number>; base_editable?: boolean; base_locked?: boolean; actual_months?: number[]; actual_fy?: number; pct_actual?: number; pct_planned?: number };
type PlanData = { plan: PlanRow; project: { id: string; code: string; name: string }; activities: Act[]; months: string[]; monthly: { label: string; plan: number; actual: number | null }[]; planned: number; actual: number; issues: string[]; canEdit: boolean; canEditExpectedFinish: boolean; canEditActualTillLastFy: boolean; canDelete: boolean };
const CSV_HEAD = ["group", "activity", "uom", "weight", "scope", "actual_till_last_fy", "start", "finish", "expected_finish", ...MONTHS.map((m) => m.toLowerCase())];

function monthAllowed(fy: string, a: Act): boolean[] {
  if (!a.start || !(a.finish || a.expected_finish)) return Array(12).fill(false);
  const y = Number(fy.slice(0, 4));
  const end = a.expected_finish && (!a.finish || a.expected_finish > a.finish) ? a.expected_finish : a.finish!;
  return MONTHS.map((_, m) => {
    const yy = y + (m >= 9 ? 1 : 0), mm = ((m + 3) % 12) + 1;
    const first = `${yy}-${String(mm).padStart(2, "0")}-01`;
    const last = `${yy}-${String(mm).padStart(2, "0")}-${new Date(yy, mm, 0).getDate()}`;
    return !(last < a.start! || first > end);
  });
}
function parseCsv(text: string): Record<string, string>[] {
  const rows: string[][] = []; let row: string[] = [], cell = "", q = false;
  const t = text.replace(/^﻿/, "");
  for (let i = 0; i < t.length; i++) {
    const c = t[i];
    if (q) { if (c === '"' && t[i + 1] === '"') { cell += '"'; i++; } else if (c === '"') q = false; else cell += c; }
    else if (c === '"') q = true; else if (c === ",") { row.push(cell); cell = ""; }
    else if (c === "\n" || c === "\r") { if (c === "\r" && t[i + 1] === "\n") i++; row.push(cell); rows.push(row); row = []; cell = ""; }
    else cell += c;
  }
  if (cell || row.length) { row.push(cell); rows.push(row); }
  const [head, ...body] = rows.filter((r) => r.some((x) => x.trim()));
  if (!head) return [];
  const keys = head.map((h) => h.trim().toLowerCase());
  return body.map((r) => Object.fromEntries(keys.map((k, i) => [k, (r[i] || "").trim()])));
}

/** Projects → Ongoing → S-Curve Planning */
export function SCurvePlanning() {
  const [params, setParams] = useSearchParams();
  const { me } = usePmMe();
  const { data: projects = [] } = useProjects();
  const mutate = usePmMutate();
  const qc = useQueryClient();
  const fyOptions = useFyOptions();
  const pid = params.get("id") || "";
  const fy = params.get("fy") || me?.fy || "";
  const { data: plans } = useQuery({ queryKey: ["pm", "plans", pid, fy], enabled: !!pid && !!fy, queryFn: () => get<{ fy: string; fys: string[]; plans: PlanRow[]; canCreate: boolean; hasAppendix: boolean }>(`/monitoring/projects/${pid}/scurve`, { fy }) });
  const chosen = params.get("plan");
  const current = plans?.plans.find((p) => p.id === chosen)?.id || plans?.plans.find((p) => p.active)?.id || plans?.plans.at(-1)?.id || "";
  const { data } = useQuery({ queryKey: ["pm", "plan", current], enabled: !!current, queryFn: () => get<PlanData>(`/monitoring/scurve/plans/${current}`) });
  const [acts, setActs] = useState<Act[]>([]), [dirty, setDirty] = useState(false), [msg, setMsg] = useState<Msg>(null), [busy, setBusy] = useState(false);
  const [monthCard, setMonthCard] = useState<number | null>(null), [revision, setRevision] = useState(false);
  useEffect(() => { if (data && !dirty) setActs(data.activities.map((a) => ({ ...a, months: [...a.months] }))); }, [data, dirty]);
  const go = (next: Record<string, string>) => {
    if (dirty && !window.confirm("Discard unsaved changes?")) return;
    setDirty(false); setMsg(null);
    setParams(Object.fromEntries(Object.entries({ id: pid, fy, ...next }).filter(([, v]) => v)));
  };
  const editable = !!data?.canEdit;
  const set = (i: number, k: keyof Act, v: unknown) => { setDirty(true); setActs((x) => x.map((a, j) => (j === i ? { ...a, [k]: v } : a))); };
  const moveActivity = (index: number, direction: number) => {
    const target = index + direction;
    if (target < 0 || target >= acts.length) return;
    setDirty(true);
    setActs(current => { const next = [...current]; [next[index], next[target]] = [next[target], next[index]]; return next; });
  };
  const totalW = acts.reduce((s, a) => s + (Number(a.weight) || 0), 0);
  const groups = useMemo(() => {
    const g: { k: string; rows: [Act, number][] }[] = [];
    acts.forEach((a, i) => { const k = a.grp || "General"; let x = g[g.length - 1]; if (!x || x.k !== k) { x = { k, rows: [] }; g.push(x); } x.rows.push([a, i]); });
    return g;
  }, [acts]);
  const run = async (fn: () => Promise<{ message: string; data: unknown }>) => {
    setBusy(true); setMsg(null);
    try { const r = await fn(); setMsg({ ok: true, text: r.message }); return r; }
    catch (e) { const text = (e as Error).message; const [head, rest] = text.split(": "); setMsg({ ok: false, text: rest ? head : text, list: rest ? rest.split("; ") : undefined }); return null; }
    finally { setBusy(false); }
  };
  const payload = () => ({ activities: acts.map((a) => ({ id: a.id || null, grp: a.grp, name: a.name, uom: a.uom, scope_qty: Number(a.scope_qty) || 0, weight: Number(a.weight) || 0,
    actual_till_last_fy: Number(a.actual_till_last_fy) || 0, start: a.start || null, finish: a.finish || null, expected_finish: a.expected_finish || null, months: a.months.map((x) => Number(x) || 0), future_months: Object.fromEntries(Object.entries(a.future_months || {}).map(([k, v]) => [k, Number(v) || 0])) })) });
  const saveDraft = async () => { const r = await run(() => mutate("put", `/scurve/plans/${current}`, payload())); if (r) setDirty(false); return r; };
  const validate = async () => {
    if (dirty && !(await saveDraft())) return;
    const r = await run(() => mutate<{ ok: boolean; issues: string[] }>("post", `/scurve/plans/${current}/validate`));
    if (r) { const d = r.data as { ok: boolean; issues: string[] }; setMsg({ ok: d.ok, text: r.message, list: d.issues }); }
  };
  const publish = async () => {
    if (dirty && !(await saveDraft())) return;
    if (!window.confirm("Publish this plan? It will be locked and become the active plan for the FY.")) return;
    await run(() => mutate("post", `/scurve/plans/${current}/publish`));
  };
  const create = async (kind: "original" | "revision", source?: string) => {
    const r = await run(() => mutate<PlanData>("post", `/projects/${pid}/scurve`, { fy, kind, source_plan_id: source || null }));
    if (r) { setRevision(false); setDirty(false); setParams({ id: pid, fy, plan: (r.data as PlanData).plan.id }); }
  };
  const del = async () => {
    if (!data) return;
    const name = window.prompt(`Delete ${data.plan.name}? This also removes its activities, monthly allocations and the Daily Progress actuals recorded against them.\n\nType the plan name to confirm:`);
    if (name === null) return;
    const r = await run(() => mutate("delete", `/scurve/plans/${current}?confirm=${encodeURIComponent(name)}`));
    if (r) { setDirty(false); setParams({ id: pid, fy }); qc.invalidateQueries({ queryKey: ["pm"] }); }
  };
  const exportCsv = () => {
    if (!data) return;
    const q = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const rows = acts.map((a) => [a.grp, a.name, a.uom, a.weight, a.scope_qty, a.actual_till_last_fy, a.start || "", a.finish || "", a.expected_finish || "", ...a.months]);
    const csv = "﻿" + [CSV_HEAD, ...rows].map((r) => r.map(q).join(",")).join("\r\n");
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
    const el = document.createElement("a");
    el.href = url; el.download = `SCurve_${data.project.code.replace(/\//g, "-")}_${data.plan.fy}_${data.plan.name.replace(/\s+/g, "_")}.csv`; el.click();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
  };
  const upload = async (file: File) => {
    const rows = parseCsv(await file.text());
    if (!rows.length) { setMsg({ ok: false, text: "The file has no data rows" }); return; }
    let updated = 0, added = 0, skipped = 0;
    const next = acts.map((a) => ({ ...a, months: [...a.months] }));
    rows.forEach((r) => {
      const name = (r.activity || "").trim();
      if (!name) { skipped++; return; }
      const months = MONTHS.map((m) => Number(r[m.toLowerCase()]) || 0);
      const i = next.findIndex((a) => a.name.trim().toLowerCase() === name.toLowerCase() && (a.grp || "").trim().toLowerCase() === (r.group || "").trim().toLowerCase());
      const base = { grp: r.group || "", name, uom: r.uom || "", weight: Number(r.weight) || 0, scope_qty: Number(r.scope) || 0, start: r.start || null, finish: r.finish || null };
      if (i >= 0) { const a = next[i]; next[i] = { ...a, ...(a.base_editable !== false ? base : {}), expected_finish: r.expected_finish || a.expected_finish, months }; updated++; }
      else { next.push({ id: null, ...base, actual_till_last_fy: 0, expected_finish: r.expected_finish || null, months, base_editable: true, actual_months: Array(12).fill(0) }); added++; }
    });
    setActs(next); setDirty(true);
    setMsg({ ok: true, text: `Upload applied to the draft: ${updated} updated, ${added} added${skipped ? `, ${skipped} skipped` : ""}. Review, then Save Draft.` });
  };
  const ongoing = projects.filter((p) => p.stage === ST.ONGOING && !p.dropped && p.monitorable); // released by Project MM
  return (
    <div className="pm-page" {...page("Projects", "S-Curve Planning", `Planning and progress · FY ${fy}`)}>
      <Back to={pid ? `/monitoring/ongoing?tab=corporate&id=${pid}` : "/monitoring/ongoing"} />
      <Card>
        <div className="pm-actions">
          <TextField select size="small" label="Project" value={ongoing.some((p) => p.id === pid) ? pid : ""} sx={{ minWidth: 300 }} onChange={(e) => go({ id: e.target.value, plan: "" })}>
            {ongoing.map((p) => <MenuItem key={p.id} value={p.id}>{p.code} · {p.name}</MenuItem>)}
          </TextField>
          <TextField select size="small" label="FY" value={fy} onChange={(e) => go({ fy: e.target.value, plan: "" })}>
            {fyOptions(plans?.fys).map((f) => <MenuItem key={f} value={f}>{f}</MenuItem>)}
          </TextField>
          {!!plans?.plans.length && <TextField select size="small" label="Plan" value={current} sx={{ minWidth: 240 }} onChange={(e) => go({ plan: e.target.value })}>
            {plans.plans.map((p) => <MenuItem key={p.id} value={p.id}>{p.name} · {p.status}{p.active ? " · active" : ""}</MenuItem>)}
          </TextField>}
          {plans?.canCreate && !plans.plans.length && <Button variant="contained" disabled={busy} onClick={() => create("original")}>Create Original Plan</Button>}
          {plans?.canCreate && !!plans.plans.length && <Button variant="outlined" onClick={() => setRevision(true)}>＋ Revision</Button>}
        </div>
      </Card>
      <Notice m={msg} onClose={() => setMsg(null)} />
      {!pid ? <Card><Empty>Select an ongoing project.</Empty></Card> : !plans ? <CircularProgress size={24} /> : !plans.plans.length ? (
        <Card><Empty>No plan exists for FY {fy}. {plans.canCreate ? `Use “Create Original Plan” – activities are seeded from ${plans.hasAppendix ? "Appendix-2" : "the latest earlier plan"}.` : ""}</Empty></Card>
      ) : !data ? <CircularProgress size={24} /> : <>
        <Card>
          <div className="pm-detail-head">
            <div>
              <h3>{data.plan.name} <Pill tone={data.plan.status === "published" ? "green" : "amber"}>{data.plan.status === "published" ? "Published · locked" : "Draft"}</Pill> {data.plan.active && <Pill tone="blue">Active for FY {fy}</Pill>} {data.issues.length ? <Pill tone="amber">Planning incomplete</Pill> : <Pill tone="green">Planning complete</Pill>}</h3>
              <div className="pm-small pm-muted">{data.project.code} · {data.project.name} · created by {data.plan.created_by} {fmtDate(data.plan.created_at)}{data.plan.published_at ? ` · published by ${data.plan.published_by} ${fmtDate(data.plan.published_at)}` : ""} · weightage {num(totalW)}%{dirty ? " · unsaved changes" : ""}</div>
            </div>
            <div className="pm-actions">
              <Button size="small" onClick={exportCsv}>⤓ Export</Button>
              {editable && <Button size="small" component="label">⤒ Upload<input hidden type="file" accept=".csv,text/csv" onChange={(e) => { const fl = e.target.files?.[0]; if (fl) void upload(fl); e.target.value = ""; }} /></Button>}
              {editable && <Button size="small" onClick={() => { const group = window.prompt("Group name", acts.at(-1)?.grp || ""); if (group === null) return; const name = window.prompt("Activity name"); if (!name?.trim()) return; setDirty(true); setActs((x) => [...x, { id: null, grp: group.trim(), name: name.trim(), uom: "", scope_qty: 0, weight: 0, actual_till_last_fy: 0, start: x.at(-1)?.start || null, finish: x.at(-1)?.finish || null, expected_finish: x.at(-1)?.finish || null, months: Array(12).fill(0), base_editable: true, actual_months: Array(12).fill(0) }]); }}>＋ Activity</Button>}
              {editable && data.plan.status === "draft" && <Button size="small" title="Add missing Appendix-II activities and take their start / finish dates" disabled={busy}
                onClick={async () => { if (dirty && !window.confirm("Unsaved changes will be discarded. Continue?")) return; const r = await run(() => mutate("post", `/scurve/plans/${current}/appendix-sync`)); if (r) setDirty(false); }}>⟳ Appendix-II</Button>}
              {editable && <Button size="small" variant="outlined" onClick={saveDraft} disabled={busy || !dirty}>Save Draft</Button>}
              <Button size="small" variant="outlined" onClick={validate} disabled={busy}>Validate</Button>
              {editable && <Button size="small" variant="contained" color="secondary" onClick={publish} disabled={busy}>{data.plan.status === "published" ? "Re-publish" : "Publish"}</Button>}
              {data.canDelete && <Button size="small" color="error" onClick={del} disabled={busy}>Delete plan</Button>}
            </div>
          </div>
          {!msg && data.issues.length > 0 && <Alert severity="warning" sx={{ mt: 1 }}><ul style={{ margin: 0, paddingLeft: 18 }}>{data.issues.map((x) => <li key={x}>{x}</li>)}</ul></Alert>}
        </Card>
        <ExpertOpinion pid={pid} fy={fy} />
        <Card title="Activities" sub="Seeded from contract Appendix-II (activities, start and finish dates); authorised users may modify them. Double-click an activity for the month-wise planning card">
          <div className="pm-table-wrap"><table className="pm-table pm-approval">
            <thead><tr><th>Activity</th><th>UOM</th><th className="num">Weight %</th><th className="num">Scope Qty</th><th className="num">Actual till last FY</th><th>Start</th><th>Finish</th><th>Expected finish</th>
              <th className="num">Planned FY</th><th className="num">Balance</th><th className="num">Actual FY</th><th className="num">Progress</th>{editable && <th />}</tr></thead>
            <tbody>{groups.map((g, groupIndex) => (
              <Fragment key={`${g.k}-${groupIndex}`}>
                <tr className="pm-group-row"><td colSpan={2}>{g.k}</td><td className="num">{num(g.rows.reduce((s, [a]) => s + (Number(a.weight) || 0), 0))}</td><td colSpan={editable ? 10 : 9} /></tr>
                {g.rows.map(([a, i]) => {
                  const base = editable && a.base_editable !== false;
                  const planned = a.months.reduce<number>((s, x) => s + (Number(x) || 0), 0);
                  const bal = (Number(a.scope_qty) || 0) - (Number(a.actual_till_last_fy) || 0) - planned - Object.values(a.future_months || {}).reduce<number>((sum, value) => sum + (Number(value) || 0), 0);
                  return (
                    <tr key={a.id || `n${i}`} className="click" onDoubleClick={() => setMonthCard(i)} title="Double-click for month-wise planning">
                      <td><b>{a.grp ? `${a.grp} - ${a.name}` : a.name}</b>{base && <Button size="small" onDoubleClick={(e) => e.stopPropagation()} onClick={(e) => { e.stopPropagation(); const name = window.prompt("Activity name", a.name); if (name !== null && name.trim()) set(i, "name", name.trim()); }}>Rename</Button>}{!base && a.base_locked && <div className="pm-small pm-muted">🔒 base fields from source plan</div>}</td>
                      <td>{base ? <input value={a.uom} onChange={(e) => set(i, "uom", e.target.value)} style={{ width: 60 }} /> : a.uom}</td>
                      <td className="num">{base ? <input type="number" min="0" step="0.01" value={a.weight} onChange={(e) => set(i, "weight", e.target.value)} style={{ width: 70 }} /> : num(Number(a.weight))}</td>
                      <td className="num">{base ? <input type="number" min="0" value={a.scope_qty} onChange={(e) => set(i, "scope_qty", e.target.value)} style={{ width: 90 }} /> : num(Number(a.scope_qty))}</td>
                      <td className="num">{data.canEditActualTillLastFy ? <input type="number" min="0" value={a.actual_till_last_fy} onChange={(e) => set(i, "actual_till_last_fy", e.target.value)} style={{ width: 90 }} /> : num(Number(a.actual_till_last_fy))}</td>
                      <td>{base ? <input type="date" value={a.start || ""} onChange={(e) => set(i, "start", e.target.value)} /> : fmtDate(a.start)}</td>
                      <td>{base ? <input type="date" value={a.finish || ""} onChange={(e) => set(i, "finish", e.target.value)} /> : fmtDate(a.finish)}</td>
                      <td>{data.canEditExpectedFinish ? <input type="date" value={a.expected_finish || a.finish || ""} onChange={(e) => set(i, "expected_finish", e.target.value)} /> : fmtDate(a.expected_finish || a.finish)}</td>
                      <td className="num"><Button size="small" onClick={() => setMonthCard(i)}>{num(planned)}</Button></td>
                      <td className="num" style={{ color: bal < -1e-9 ? "#b3261e" : undefined }}>{num(bal)}</td>
                      <td className="num">{num(a.actual_fy || 0)}</td>
                      <td className="num">{pct(a.pct_actual || 0)}<div className="pm-small pm-muted">plan {pct(a.pct_planned || 0)}</div></td>
                      {editable && <td className="nowrap"><Button size="small" aria-label={`Move ${a.name} up`} disabled={i === 0} onClick={() => moveActivity(i, -1)}>↑</Button><Button size="small" aria-label={`Move ${a.name} down`} disabled={i === acts.length - 1} onClick={() => moveActivity(i, 1)}>↓</Button>{base && <Button size="small" color="error" onClick={(e) => { e.stopPropagation(); setDirty(true); setActs((x) => x.filter((_, j) => j !== i)); }}>✕</Button>}</td>}
                    </tr>);
                })}
              </Fragment>))}</tbody>
            <tfoot><tr className="pm-total-row"><td colSpan={2}>Total</td><td className="num" style={{ color: Math.abs(totalW - 100) > 0.01 ? "#b3261e" : undefined }}>{num(totalW)}</td><td colSpan={editable ? 10 : 9} /></tr></tfoot>
          </table></div>
        </Card>
        <Card title="S-Curve" sub={`Saved plan: cumulative weighted progress · planned ${pct(data.planned)} / actual ${pct(data.actual)} to date`}>
          <SCurveChart labels={data.months} plan={data.monthly.map((m) => m.plan)} actual={data.monthly.map((m) => m.actual)} />
        </Card>
      </>}
      {monthCard !== null && acts[monthCard] && <MonthCard fy={fy} act={acts[monthCard]} editable={editable} onClose={() => setMonthCard(null)}
        onApply={(months, future) => { setDirty(true); setActs(current => current.map((a, i) => i === monthCard ? { ...a, months, future_months: future } : a)); setMonthCard(null); }} />}
      {revision && plans && <RevisionDialog plans={plans.plans} onClose={() => setRevision(false)} onCreate={(src) => create("revision", src)} />}
    </div>
  );
}

function MonthCard({ fy, act, editable, onApply, onClose }: { fy: string; act: Act; editable: boolean; onApply: (m: number[], future: Record<string, number>) => void; onClose: () => void }) {
  const [months, setMonths] = useState<(number | string)[]>(act.months.map((x) => x || 0));
  const [future, setFuture] = useState<Record<string, number | string>>({ ...(act.future_months || {}) });
  const allowed = monthAllowed(fy, act);
  const effectiveEnd = act.expected_finish || act.finish;
  const startYear = Number(fy.slice(0, 4));
  const fyEnd = `${startYear + 1}-03`;
  const calendarKeys: string[] = [];
  if (effectiveEnd) {
    const endKey = effectiveEnd.slice(0, 7);
    for (let offset = 0; offset < 1200; offset++) {
      const d = new Date(Date.UTC(startYear + 1, 3 + offset, 1));
      const key = `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}`;
      if (key > endKey) break;
      calendarKeys.push(key);
    }
  }
  const futureKeys = [...new Set([...calendarKeys, ...Object.keys(future).filter(k => Number(future[k]) > 0), ...Object.keys(act.future_actuals || {})])].sort();
  const planned = months.reduce<number>((a, b) => a + (Number(b) || 0), 0) + Object.values(future).reduce<number>((a, b) => a + (Number(b) || 0), 0);
  const scope = Number(act.scope_qty) || 0, atl = Number(act.actual_till_last_fy) || 0;
  const balance = scope - atl - planned;
  const eligibleFuture = calendarKeys.filter(k => k > fyEnd && (!act.start || k >= act.start.slice(0, 7)));
  const spread = () => {
    const eligible = allowed.map((ok, m) => (ok ? m : -1)).filter(m => m >= 0);
    const retained = Object.entries(future).filter(([k]) => !eligibleFuture.includes(k)).reduce((sum, [, v]) => sum + (Number(v) || 0), 0);
    const count = eligible.length + eligibleFuture.length;
    if (!count) return;
    const amount = Math.floor(Math.max(scope - atl - retained, 0) / count * 100) / 100;
    setMonths(current => current.map((value, m) => allowed[m] ? amount : value));
    setFuture(current => ({ ...current, ...Object.fromEntries(eligibleFuture.map(k => [k, amount])) }));
  };
  return (
    <Dialog open onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>Month-wise plan · {act.name}</DialogTitle>
      <DialogContent>
        <div className="pm-grid g-4" style={{ marginBottom: 12 }}>
          <Kpi label="Scope" value={`${num(scope)} ${act.uom}`} /><Kpi label="Actual till last FY" value={num(atl)} />
          <Kpi label="Planned total" value={num(planned)} /><Kpi label="Balance" value={<span style={{ color: balance < -1e-9 ? "#b3261e" : undefined }}>{num(balance)}</span>} tone={balance < -1e-9 ? "red" : ""} />
        </div>
        <div className="pm-month-grid">
          {MONTHS.map((m, i) => (
            <label key={m} className={allowed[i] ? "" : "locked"}>{m}-{String(startYear + (i >= 9 ? 1 : 0)).slice(2)}
              <input type="number" min="0" step="0.01" value={months[i]} disabled={!editable || !allowed[i]} onChange={(e) => setMonths((x) => x.map((v, j) => (j === i ? e.target.value : v)))} />
              <small className="pm-muted">actual {num(act.actual_months?.[i] || 0)}</small>
            </label>))}
          {futureKeys.map(key => { const inRange = eligibleFuture.includes(key); const [year, month] = key.split("-").map(Number); return (
            <label key={key} className={inRange ? "" : "locked"}>{new Date(Date.UTC(year, month - 1, 1)).toLocaleString("en-IN", { month: "short", year: "2-digit", timeZone: "UTC" })}
              <input type="number" min="0" step="0.01" value={future[key] ?? 0} disabled={!editable || !inRange} onChange={e => setFuture(old => ({ ...old, [key]: e.target.value }))} />
              <small className="pm-muted">actual {num(act.future_actuals?.[key] || 0)}{!inRange ? " · retained" : ""}</small>
            </label>); })}
        </div>
        <p className="pm-small pm-muted">Planning is available from {fmtDate(act.start)} to {fmtDate(effectiveEnd)}. Allocations beyond a shortened finish date are retained. Allocation must stay within the available scope.</p>
      </DialogContent>
      <DialogActions>
        {editable && <Button onClick={spread} disabled={!allowed.some(Boolean) && !eligibleFuture.length}>Spread balance evenly</Button>}
        <Button onClick={onClose}>Close</Button>
        {editable && <Button variant="contained" disabled={balance < -1e-9} onClick={() => onApply(months.map((x) => Number(x) || 0), Object.fromEntries(Object.entries(future).map(([k, v]) => [k, Number(v) || 0])))}>Apply</Button>}
      </DialogActions>
    </Dialog>
  );
}

function RevisionDialog({ plans, onClose, onCreate }: { plans: PlanRow[]; onClose: () => void; onCreate: (src: string) => void }) {
  const [src, setSrc] = useState(plans.find((p) => p.active)?.id || plans.at(-1)?.id || "");
  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>Create revision</DialogTitle>
      <DialogContent>
        <TextField select fullWidth label="Copy activity structure and values from" value={src} onChange={(e) => setSrc(e.target.value)} sx={{ mt: 1 }}>
          {plans.map((p) => <MenuItem key={p.id} value={p.id}>{p.name} ({p.status}{p.active ? ", active" : ""})</MenuItem>)}
        </TextField>
        <p className="pm-small pm-muted">Base fields of copied activities (group, activity, UOM, weight, scope, start, finish) are locked for non-admin users.</p>
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Cancel</Button><Button variant="contained" onClick={() => onCreate(src)}>Create revision</Button></DialogActions>
    </Dialog>
  );
}

// ------------------------------------------------------------------ DPR / Progress
type DprAct = { id: string; grp: string; name: string; uom: string; scope: number; planMonth: number; actualMonthBefore: number; cumBefore: number; qty: number | string; details: string };
type DprData = { project: { id: string; code: string; name: string; stage: string; ongoing: boolean }; on: string; fy: string; plan: PlanRow | null; activities: DprAct[]; entry: { id: string; remarks: string; by: string; manpower: { contractor: string; category: string; count: number }[] } | null; backdateDays: number; admin: boolean; canEdit: boolean; canDelete: boolean; contractors: string[]; categories?: string[] };
type Summary = { fy: string; month: number; monthLabel: string; daily: { date: string; by_name: string; mp: number; n: number }[]; manpower: { contractor: string; category: string; total: number; days: number }[];
  monthly: { name: string; grp: string; uom: string; plan: number; actual: number }[]; cumulative: { name: string; grp: string; uom: string; scope: number; atl: number; planFy: number; actualFy: number; cum: number; pct: number; weight: number }[];
  plan: { name: string; planned: number; actual: number; monthlyCurve: { label: string; plan: number; actual: number | null }[] } | null };
const DPR_TABS: [string, string][] = [["entry", "Daily Progress Entry"], ["summary", "Daily Progress Summary"], ["activity", "Activity-wise Progress"]];

/** DPR / Progress (tabs: Daily Progress Entry, Daily Progress Summary, Activity-wise Progress). */
export function DprPage() {
  const [params, setParams] = useSearchParams();
  const { data: projects = [] } = useProjects();
  const tab = params.get("tab") || "entry";
  const ongoing = projects.filter((p) => p.stage === ST.ONGOING && !p.dropped && p.monitorable); // released by Project MM
  const pid = params.get("id") || ongoing[0]?.id || "";
  const set = (next: Record<string, string>) => setParams(Object.fromEntries(Object.entries({ tab, id: pid, ...next }).filter(([, v]) => v)));
  const title = DPR_TABS.find(([k]) => k === tab)?.[1] || "Daily Progress Report";
  const toolbar = (dateField?: React.ReactNode) => (
    <Card>
      <div style={{ display: "flex", alignItems: "center", flexWrap: "wrap", gap: 12 }}>
        <div className="pm-tabs">
          {DPR_TABS.map(([k, l]) => <button key={k} type="button" className={`pm-tab ${k === tab ? "active" : ""}`} onClick={() => set({ tab: k })}>{l}</button>)}
        </div>
        <TextField select size="small" label="Ongoing project" value={ongoing.some((p) => p.id === pid) ? pid : ""} sx={{ flex: "1 1 240px", minWidth: 0 }} onChange={(e) => set({ id: e.target.value })}>
          {ongoing.map((p) => <MenuItem key={p.id} value={p.id}>{p.code} · {p.name}</MenuItem>)}
        </TextField>
        {dateField}
      </div>
    </Card>
  );
  return (
    <div className="pm-page" {...page("DPR / Progress", title, "Daily progress against the active, locked S-Curve plan")}>
      {(!pid || tab !== "entry") && toolbar()}
      {!pid ? <Card><Empty>No ongoing projects available to you</Empty></Card>
        : tab === "entry" ? <DailyEntry key={pid} pid={pid} toolbar={toolbar} /> : <Summaries key={pid + tab} pid={pid} part={tab} />}
    </div>
  );
}

function DailyEntry({ pid, toolbar }: { pid: string; toolbar: (dateField?: React.ReactNode) => React.ReactNode }) {
  const nav = useNavigate();
  const { can } = usePmMe();
  const mutate = usePmMutate();
  const [on, setOn] = useState(todayIso());
  const { data } = useQuery({ queryKey: ["pm", "dpr", pid, on], queryFn: () => get<DprData>(`/monitoring/projects/${pid}/dpr`, { on }) });
  const [acts, setActs] = useState<DprAct[]>([]), [mp, setMp] = useState<{ contractor: string; category: string; count: number | string }[]>([]), [remarks, setRemarks] = useState("");
  const [dirty, setDirty] = useState(false), [msg, setMsg] = useState<Msg>(null);
  useEffect(() => {
    if (!data || dirty) return;
    setActs(data.activities.map((a) => ({ ...a })));
    setMp(data.entry?.manpower?.length ? data.entry.manpower.map((m) => ({ ...m })) : [{ contractor: data.contractors[0] || "", category: "Contractor - Labour", count: "" }]);
    setRemarks(data.entry?.remarks || "");
  }, [data, dirty]);
  if (!data) return <>{toolbar()}<CircularProgress size={24} /></>;
  const minDate = data.admin ? undefined : new Date(Date.now() - data.backdateDays * 864e5 - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  const editable = data.canEdit && data.project.ongoing && !!data.plan;
  const run = async (fn: () => Promise<{ message: string }>) => { setMsg(null); try { const r = await fn(); setMsg({ ok: true, text: r.message }); setDirty(false); } catch (e) { setMsg({ ok: false, text: (e as Error).message }); } };
  const save = () => run(() => mutate("put", `/projects/${pid}/dpr`, { on, remarks, actuals: acts.map((a) => ({ activity_id: a.id, qty: Number(a.qty) || 0, details: a.details || "" })),
    manpower: mp.filter((m) => m.contractor && Number(m.count)).map((m) => ({ contractor: m.contractor, category: m.category, count: Number(m.count) })) }));
  const setA = (i: number, k: keyof DprAct, v: string) => { setDirty(true); setActs((x) => x.map((a, j) => (j === i ? { ...a, [k]: v } : a))); };
  const setM = (i: number, k: string, v: string) => { setDirty(true); setMp((x) => x.map((a, j) => (j === i ? { ...a, [k]: v } : a))); };
  return (
    <>
      {toolbar(<TextField size="small" sx={{ width: 180, maxWidth: "100%" }} type="date" label="Reporting date" value={on} InputLabelProps={{ shrink: true }} inputProps={{ min: minDate, max: todayIso() }} onChange={(e) => { setDirty(false); setOn(e.target.value); }} />)}
      <Card>
        <div className="pm-actions">
          {data.plan ? <Pill tone="blue">Plan: {data.plan.name} · FY {data.fy}</Pill> : <Pill tone="amber">No active plan for FY {data.fy}</Pill>}
          {data.entry && <Pill tone="green">Saved by {data.entry.by}</Pill>}
          <span className="pm-small pm-muted">Backdating allowed up to {data.backdateDays} day(s){data.admin ? " (Admin override)" : ""}</span>
          {data.entry && data.canDelete && <Button size="small" color="error" onClick={() => window.confirm(`Delete the DPR entry of ${fmtDate(on)}?`) && run(() => mutate("delete", `/projects/${pid}/dpr?on=${on}`))}>Delete entry</Button>}
          {editable && <Button variant="contained" onClick={save} disabled={!dirty}>Save DPR</Button>}
        </div>
      </Card>
      <Notice m={msg} onClose={() => setMsg(null)} />
      {!data.project.ongoing ? <Card><Empty>Daily progress can be recorded only for ongoing projects ({data.project.stage}).</Empty></Card>
        : !data.plan ? <Card><Empty>Publish an S-Curve plan for FY {data.fy} first – Daily Progress records actuals against the active, locked plan.
          {can("scurve:view") && <> <Button size="small" onClick={() => nav(`/monitoring/scurve?id=${pid}&fy=${data.fy}`)}>Open S-Curve Planning</Button></>}</Empty></Card> : <>
          <Card title="Daily activity actuals" sub="Quantities achieved on the reporting date">
            <div className="pm-table-wrap"><table className="pm-table pm-approval">
              <thead><tr><th>Group</th><th>Activity</th><th>UOM</th><th className="num">Scope</th><th className="num">Cum. before</th><th className="num">Plan (month)</th><th className="num">Actual (month, before)</th><th className="num">Today</th><th>Area of work</th><th className="num">Balance</th></tr></thead>
              <tbody>{acts.map((a, i) => {
                const bal = a.scope - a.cumBefore - (Number(a.qty) || 0);
                return (
                  <tr key={a.id}>
                    <td>{a.grp}</td><td><b>{a.name}</b></td><td>{a.uom}</td><td className="num">{num(a.scope)}</td><td className="num">{num(a.cumBefore)}</td>
                    <td className="num">{num(a.planMonth)}</td><td className="num">{num(a.actualMonthBefore)}</td>
                    <td><input type="number" min="0" step="0.01" value={a.qty} disabled={!editable} onChange={(e) => setA(i, "qty", e.target.value)} style={{ width: 90 }} /></td>
                    <td><input value={a.details} disabled={!editable} onChange={(e) => setA(i, "details", e.target.value)} placeholder={Number(a.qty) > 0 ? "Area of work (required)" : "Area of work"}
                      style={Number(a.qty) > 0 && !a.details?.trim() ? { borderColor: "#b3261e" } : undefined} /></td>
                    <td className="num" style={{ color: bal < -1e-9 ? "#b3261e" : undefined }}>{num(bal)}</td>
                  </tr>);
              })}</tbody>
            </table></div>
          </Card>
          <div className="pm-grid g-2">
            <Card title="Contractor and manpower" sub="RSP rows: enter the department as contractor (e.g. Project Dept.)" actions={editable && <Button size="small" onClick={() => { setDirty(true); setMp((x) => [...x, { contractor: "", category: "Contractor - Labour", count: "" }]); }}>＋ Row</Button>}>
              <datalist id="pm-contractors">{data.contractors.map((c) => <option key={c} value={c} />)}</datalist>
              <div className="pm-table-wrap"><table className="pm-table pm-approval">
                <thead><tr><th>Contractor</th><th>Category</th><th className="num">Head count</th>{editable && <th />}</tr></thead>
                <tbody>{mp.map((m, i) => (
                  <tr key={i}>
                    <td><input list="pm-contractors" value={m.contractor} disabled={!editable} onChange={(e) => setM(i, "contractor", e.target.value)} /></td>
                    <td><select value={m.category} disabled={!editable} onChange={(e) => setM(i, "category", e.target.value)}>{(data.categories || []).map((c) => <option key={c}>{c}</option>)}</select></td>
                    <td><input type="number" min="0" value={m.count} disabled={!editable} onChange={(e) => setM(i, "count", e.target.value)} style={{ width: 90 }} /></td>
                    {editable && <td><Button size="small" color="error" onClick={() => { setDirty(true); setMp((x) => x.filter((_, j) => j !== i)); }}>✕</Button></td>}
                  </tr>))}</tbody>
                <tfoot><tr className="pm-total-row"><td colSpan={2}>Total manpower</td><td className="num">{mp.reduce((s, m) => s + (Number(m.count) || 0), 0)}</td>{editable && <td />}</tr></tfoot>
              </table></div>
            </Card>
            <Card title="Remarks / hindrances">
              <TextField fullWidth multiline minRows={6} value={remarks} disabled={!editable} onChange={(e) => { setDirty(true); setRemarks(e.target.value); }} placeholder="Weather, shutdowns, material or front availability…" />
            </Card>
          </div>
        </>}
    </>
  );
}

function Summaries({ pid, part }: { pid: string; part: string }) {
  const { me } = usePmMe();
  const fyOptions = useFyOptions();
  const [fy, setFy] = useState(me?.fy || "");
  const [month, setMonth] = useState((new Date().getMonth() + 12 - 3) % 12);
  const { data } = useQuery({ queryKey: ["pm", "dpr-summary", pid, fy, month], enabled: !!fy, queryFn: () => get<Summary>(`/monitoring/projects/${pid}/dpr/summary`, { fy, month }) });
  return (
    <>
      <Card>
        <div className="pm-actions">
          <TextField select size="small" label="FY" value={fy} onChange={(e) => setFy(e.target.value)}>{fyOptions().map((f) => <MenuItem key={f} value={f}>{f}</MenuItem>)}</TextField>
          <TextField select size="small" label="Month" value={month} onChange={(e) => setMonth(Number(e.target.value))}>{MONTHS.map((m, i) => <MenuItem key={m} value={i}>{m}</MenuItem>)}</TextField>
          {data?.plan && <Pill tone="blue">{data.plan.name} · planned {pct(data.plan.planned)} · actual {pct(data.plan.actual)}</Pill>}
          {fy && <><span className="pm-small pm-muted">Till Summary</span><ReportButtons report="dpr-summary" params={{ fy, month, project_id: pid }} label="DPR_Till_Summary" />
            <span className="pm-small pm-muted">Daily Report</span><ReportButtons report="dpr-daily" params={{ fy, month, project_id: pid }} label="DPR_Daily_Report" /></>}
        </div>
      </Card>
      {!data ? <CircularProgress size={24} /> : part !== "activity" ? <>
        <div className="pm-grid g-2">
          <Card title={`Daily summary · ${data.monthLabel}`}>
            {data.daily.length ? (
              <div style={{ width: "100%", height: 200 }}><ResponsiveContainer><BarChart data={data.daily.map((d) => ({ day: d.date.slice(8), Manpower: d.mp }))}>
                <CartesianGrid stroke="#edf1f5" /><XAxis dataKey="day" fontSize={12} /><YAxis fontSize={12} /><Tooltip /><Bar dataKey="Manpower" fill={NAVY} /></BarChart></ResponsiveContainer></div>
            ) : <Empty>No entries this month</Empty>}
            <table className="pm-table"><thead><tr><th>Date</th><th className="num">Activities</th><th className="num">Manpower</th><th>By</th></tr></thead>
              <tbody>{data.daily.map((d) => <tr key={d.date}><td>{fmtDate(d.date)}</td><td className="num">{d.n}</td><td className="num">{d.mp}</td><td>{d.by_name}</td></tr>)}</tbody></table>
          </Card>
          <Card title="Manpower by contractor" sub={data.monthLabel}>
            <table className="pm-table"><thead><tr><th>Contractor</th><th>Category</th><th className="num">Man-days</th><th className="num">Days</th></tr></thead>
              <tbody>{data.manpower.map((m, i) => <tr key={i}><td>{m.contractor}</td><td>{m.category}</td><td className="num">{m.total}</td><td className="num">{m.days}</td></tr>)}</tbody></table>
            {!data.manpower.length && <Empty>No manpower recorded</Empty>}
          </Card>
        </div>
        <Card title={`Monthly summary · ${data.monthLabel}`}>
          <table className="pm-table"><thead><tr><th>Group</th><th>Activity</th><th>UOM</th><th className="num">Plan (month)</th><th className="num">Actual (month)</th><th className="num">Achievement</th></tr></thead>
            <tbody>{data.monthly.map((a, i) => <tr key={i}><td>{a.grp}</td><td>{a.name}</td><td>{a.uom}</td><td className="num">{num(a.plan)}</td><td className="num">{num(a.actual)}</td><td className="num">{a.plan ? `${Math.round((a.actual / a.plan) * 100)}%` : "—"}</td></tr>)}</tbody></table>
          {!data.monthly.length && <Empty>No active plan</Empty>}
        </Card>
      </> : <>
        <div className="pm-grid g-2">
          <Card title="S-Curve (FY)">
            {data.plan ? <SCurveChart height={230} labels={data.plan.monthlyCurve.map((m) => m.label)} plan={data.plan.monthlyCurve.map((m) => m.plan)} actual={data.plan.monthlyCurve.map((m) => m.actual)} /> : <Empty>No active plan</Empty>}
          </Card>
          <Card title={`Monthly plan vs actual · ${data.monthLabel}`}>
            <table className="pm-table"><thead><tr><th>Activity</th><th className="num">Plan</th><th className="num">Actual</th><th className="num">Achievement</th></tr></thead>
              <tbody>{data.monthly.map((a, i) => <tr key={i}><td>{a.name}<div className="pm-small pm-muted">{a.grp} · {a.uom}</div></td><td className="num">{num(a.plan)}</td><td className="num">{num(a.actual)}</td><td className="num">{a.plan ? `${Math.round((a.actual / a.plan) * 100)}%` : "—"}</td></tr>)}</tbody></table>
            {!data.monthly.length && <Empty>No active plan</Empty>}
          </Card>
        </div>
        <Card title="Activity-wise cumulative progress" sub={`FY ${data.fy} · actuals against the S-Curve activity structure`}>
          <div className="pm-table-wrap"><table className="pm-table"><thead><tr><th>Group</th><th>Activity</th><th>UOM</th><th className="num">Weight</th><th className="num">Scope</th><th className="num">Till last FY</th><th className="num">Plan FY</th><th className="num">Actual FY</th><th className="num">Cumulative</th><th>Progress</th></tr></thead>
            <tbody>{data.cumulative.map((a, i) => <tr key={i}><td>{a.grp}</td><td>{a.name}</td><td>{a.uom}</td><td className="num">{num(a.weight)}</td><td className="num">{num(a.scope)}</td><td className="num">{num(a.atl)}</td><td className="num">{num(a.planFy)}</td><td className="num">{num(a.actualFy)}</td><td className="num">{num(a.cum)}</td><td><Progress v={a.pct} /></td></tr>)}</tbody></table>
            {!data.cumulative.length && <Empty>No active plan</Empty>}</div>
        </Card>
      </>}
    </>
  );
}

// ------------------------------------------------------------------ Project Monitoring → Project Progress
type ProgressData = { reportMonth: string | null; fy: string; months: string[]; portfolio: { label: string; plan: number | null; actual: number | null }[];
  projects: { id: string; code: string; name: string; stage: string; dprActive: boolean; daysToFinish: number | null; source: string; plan: string | null; planned: number | null; actual: number; monthly: { label: string; plan: number | null; actual: number | null }[] | null; activities: { id: string; group: string; name: string; scope: number; uom: string | null; opening: number;
    monthPlan: number | null; monthActual: number | null; fyPlan: number; fyActual: number; cumulativePlan: number; cumulativeActual: number; monthly: { label: string; plan: number | null; actual: number | null }[] }[] }[];
  groups: { projectId: string; project: string; projectName: string; group: string; weight: number; planned: number; actual: number }[] };

export function ProgressSummary() {
  const { me } = usePmMe();
  const fyOptions = useFyOptions();
  const [fy, setFy] = useState(me?.fy || "");
  const [projectId, setProjectId] = useState("");
  const [activityId, setActivityId] = useState("");
  const activityTable = useRef<HTMLTableElement>(null);
  const [tableExportBusy, setTableExportBusy] = useState(false);
  const [tableExportNotice, setTableExportNotice] = useState("");
  const [exportError, setExportError] = useState("");
  useEffect(() => { if (!fy && me) setFy(me.fy); }, [me, fy]);
  const { data } = useQuery({ queryKey: ["pm", "progress", fy], enabled: !!fy, queryFn: () => get<ProgressData>("/monitoring/progress/summary", { fy }) });
  const eligibleProjects = data?.projects.filter(p => p.dprActive) || [];
  const pinned = eligibleProjects.find(p => p.id === projectId);
  const rotationKey = JSON.stringify(eligibleProjects.map(p => p.id));
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    setElapsed(0);
    if (pinned || eligibleProjects.length < 2) return;
    const start = Date.now();
    const timer = window.setInterval(() => setElapsed(Math.floor((Date.now() - start) / 1000)), 250);
    return () => window.clearInterval(timer);
  }, [fy, rotationKey, pinned?.id, eligibleProjects.length]);
  const selected = pinned || eligibleProjects[Math.floor(elapsed / 10) % Math.max(1, eligibleProjects.length)];
  const groups = data?.groups.filter(g => g.projectId === selected?.id) || [];
  const selectedActivity = selected?.activities.find(a => a.id === activityId);
  const curve = selectedActivity?.monthly || selected?.monthly;
  const exportProgress = (format: "pdf" | "docx") => {
    if (!selected) return;
    setExportError("");
    void download("/monitoring/progress/summary/export", `progress-${fy}.${format}`, { project_id: selected.id, fy, format, ...(selectedActivity ? { activity_id: selectedActivity.id } : {}) })
      .catch(() => setExportError("Could not export the progress report."));
  };
  return (
    <div className="pm-page" {...page("Project Monitoring", "Physical Progress Summary", `Rolled up from saved plans and Daily Progress actuals · FY ${fy}`)}>
      <Card><div className="pm-progress-filters"><TextField select size="small" label="FY" value={fy} onChange={(e) => { setFy(e.target.value); setProjectId(""); setActivityId(""); }}>{fyOptions().map((f) => <MenuItem key={f} value={f}>{f}</MenuItem>)}</TextField>
        <TextField select size="small" label="Project" InputLabelProps={{ shrink: true }} SelectProps={{displayEmpty:true}} value={pinned?.id || ""} onChange={e => { setProjectId(e.target.value); setActivityId(""); }}>
          <MenuItem value="">Cycle projects (10 seconds)</MenuItem>{eligibleProjects.map(p => <MenuItem key={p.id} value={p.id}>{p.name} · {p.code}</MenuItem>)}
        </TextField>
        {selected && <TextField select size="small" label="Activity" value={selectedActivity?.id || ""} onChange={e => { if (e.target.value) setProjectId(selected.id); setActivityId(e.target.value); }}>
          <MenuItem value="">All activities</MenuItem>{selected.activities.map(a => <MenuItem key={a.id} value={a.id}>{a.group ? `${a.group} - ${a.name}` : a.name}</MenuItem>)}
        </TextField>}
        </div>
        {selected && <div className="pm-actions" style={{marginTop: 12}}>
          <strong>{selected.name}</strong>
          <Pill tone="blue">Overall plan {pct(selected.planned)}</Pill>
          <Pill tone="green">Overall actual {pct(selected.actual)}</Pill>
          {selected.daysToFinish != null && <span>{selected.daysToFinish < 0 ? `${-selected.daysToFinish} days overdue` : `${selected.daysToFinish} days to finish`}</span>}
          {!pinned && eligibleProjects.length > 1 && <span>Next project in {10 - elapsed % 10}s</span>}
        </div>}
        {selected?.monthly && <div className="pm-progress-exports"><Button size="small" variant="outlined" onClick={() => exportProgress("pdf")}>Export PDF</Button><Button size="small" variant="outlined" onClick={() => exportProgress("docx")}>Export Word</Button></div>}
        {exportError && <Alert severity="error" onClose={() => setExportError("")} sx={{ mt: 1 }}>{exportError}</Alert>}</Card>
      {!data ? <CircularProgress size={24} /> : <>
        <Card title={selectedActivity ? `${selectedActivity.group ? `${selectedActivity.group} - ` : ""}${selectedActivity.name} · S-Curve` : selected ? `${selected.name} · S-Curve` : "Project S-Curve"} sub={selected ? `Cumulative planned and actual progress · FY ${fy}` : `Average cumulative progress of ${data.projects.filter((p) => p.plan).length} project(s) with active plans`}>
            {curve ? <SCurveChart labels={data.months} plan={curve.map((m) => m.plan)} actual={curve.map((m) => m.actual)} /> : <Empty>No eligible project with an active S-Curve plan for FY {fy}.</Empty>}
          </Card>
        {selected && groups.length > 0 && <Card title="Activity-group progress chart" sub="Planned and actual progress by activity group">
          <div style={{ width: "100%", height: Math.max(220, groups.length * 48 + 55) }}><ResponsiveContainer><BarChart data={groups} layout="vertical" margin={{ top: 8, right: 25, left: 15, bottom: 8 }}>
            <CartesianGrid stroke="#edf1f5" horizontal={false} /><XAxis type="number" domain={[0, 100]} unit="%" fontSize={11} /><YAxis type="category" dataKey="group" width={160} fontSize={11} /><Tooltip formatter={(value) => `${value}%`} /><Legend /><Bar dataKey="planned" name="Planned" fill="#8da5bc" /><Bar dataKey="actual" name="Actual" fill="#1e5c9e" />
          </BarChart></ResponsiveContainer></div>
        </Card>}
        <Card title="Activity-group progress" sub={`Quantities and percentage of activity scope · FY ${fy} · ${data.reportMonth || "Financial year has not started"}`}
          actions={groups.length > 0 && <div className="pm-actions">
            {(["pdf", "docx"] as const).map(format => <Button key={format} size="small" variant="outlined" disabled={tableExportBusy} onClick={async () => {
              const table = activityTable.current;
              if (!table) return;
              const filename = `activity-progress-${fy}`;
              const snapshot = table.cloneNode(true) as HTMLTableElement;
              for (const body of Array.from(snapshot.tBodies)) body.hidden = false;
              const heading = [pinned?.name || "All projects", selectedActivity?.name, `FY ${fy}`, data.reportMonth].filter(Boolean).join(" · ");
              setTableExportBusy(true);
              setTableExportNotice("");
              try {
                await download("/monitoring/progress/activity-groups/export", `${filename}.${format}`,
                  {fy, ...(pinned ? {project_id:pinned.id} : {}), ...(selectedActivity ? {activity_id:selectedActivity.id} : {})});
              } catch {
                try {
                  await exportDisplayedActivityTable(snapshot, heading, filename, format);
                  setTableExportNotice(format === "pdf" ? "Choose Save as PDF in the print dialog." : "Downloaded the displayed table as a Word-compatible RTF document.");
                } catch {
                  setTableExportNotice("The table could not be exported. Please try again.");
                }
              } finally { setTableExportBusy(false); }
            }}>Export {format === "pdf" ? "PDF" : "Word"}{pinned ? "" : " (all projects)"}</Button>)}
          </div>}>
          {tableExportNotice && <Alert severity="info" onClose={() => setTableExportNotice("")}>{tableExportNotice}</Alert>}
          <div className="pm-table-wrap"><table ref={activityTable} className="pm-table pm-activity-progress">
            <thead><tr>
              {["Project Name / Activity", "Scope", "UOM"].map(label => <th key={label} scope="col" rowSpan={2}>{label}</th>)}
              <th scope="colgroup">Till Last Financial Year</th>
              {["For the Month", "Current Financial Year", "Cumulative Till Date"].map(label =>
                <th key={label} scope="colgroup" colSpan={2} style={{ textAlign: "center" }}>{label}</th>)}
            </tr><tr>{["Actual", "Plan", "Actual", "Plan", "Actual", "Plan", "Actual"].map((label, i) =>
              <th key={i} scope="col" className="num">{label}</th>)}</tr></thead>
            {(pinned ? [pinned] : data.projects).filter(p => p.activities.length).map(project =>
              <tbody key={project.id} hidden={project.id !== selected?.id}><tr className="pm-group-row"><th colSpan={10} scope="rowgroup">{project.name}</th></tr>
                {project.activities.filter(a => !selectedActivity || a.id === selectedActivity.id).map(a => {
                  const values = [a.opening, a.monthPlan, a.monthActual, a.fyPlan, a.fyActual, a.cumulativePlan, a.cumulativeActual];
                  return <Fragment key={a.id}><tr><th rowSpan={2} scope="row">{a.group ? `${a.group} - ${a.name}` : a.name}</th>
                    <td rowSpan={2} className="num">{num(a.scope)}</td><td>{a.uom || "—"}</td>
                    {values.map((v, i) => <td key={i} className="num">{num(v)}</td>)}</tr>
                    <tr className="pm-activity-percent"><td>%</td>{values.map((v, i) =>
                      <td key={i} className="num">{a.scope > 0 && v != null ? `${(100 * v / a.scope).toFixed(2)}%` : "—"}</td>)}</tr>
                  </Fragment>;
                })}
              </tbody>)}
          </table>{!groups.length && <Empty>No activity data</Empty>}</div>
        </Card>
      </>}
    </div>
  );
}


// ------------------------------------------------------------------ Expert Opinion (per project, retained)
type Opinion = { id: string; fy: string | null; expert: string; opinion: string; by: string; at: string | null };
function ExpertOpinion({ pid, fy }: { pid: string; fy: string }) {
  const mutate = usePmMutate();
  const { data } = useQuery({ queryKey: ["pm", "opinions", pid], enabled: !!pid, queryFn: () => get<{ items: Opinion[]; canAdd: boolean }>(`/monitoring/projects/${pid}/expert-opinions`) });
  const [open, setOpen] = useState(false), [expert, setExpert] = useState(""), [text, setText] = useState(""), [msg, setMsg] = useState<Msg>(null), [busy, setBusy] = useState(false);
  const [all, setAll] = useState(false);
  const items = data?.items || [];
  const shown = all ? items : items.slice(0, 3);
  const save = async () => {
    setBusy(true); setMsg(null);
    try { const r = await mutate("post", `/projects/${pid}/expert-opinions`, { fy, expert, opinion: text }); setMsg({ ok: true, text: r.message }); setOpen(false); setText(""); setExpert(""); }
    catch (e) { setMsg({ ok: false, text: (e as Error).message }); } finally { setBusy(false); }
  };
  return (
    <Card title={`Expert Opinion (${items.length})`} sub="Opinions on this project's planning are kept with the project and cannot be edited or deleted"
      actions={data?.canAdd ? <Button size="small" variant="outlined" onClick={() => setOpen(true)}>＋ Add opinion</Button> : undefined}>
      <Notice m={msg} onClose={() => setMsg(null)} />
      {!items.length ? <Empty>No Expert Opinion recorded for this project yet.</Empty> : (
        <div className="pm-table-wrap"><table className="pm-table">
          <thead><tr><th>Date</th><th>FY</th><th>Expert</th><th>Opinion</th><th>Recorded by</th></tr></thead>
          <tbody>{shown.map((o) => <tr key={o.id}><td className="nowrap">{fmtDate(o.at)}</td><td>{o.fy || "—"}</td><td>{o.expert || "—"}</td><td className="pm-pre">{o.opinion}</td><td>{o.by}</td></tr>)}</tbody>
        </table>{items.length > 3 && <Button size="small" onClick={() => setAll((v) => !v)}>{all ? "Show latest 3" : `Show all ${items.length}`}</Button>}</div>
      )}
      <Dialog open={open} onClose={() => !busy && setOpen(false)} fullWidth maxWidth="sm">
        <DialogTitle>Add Expert Opinion · FY {fy}</DialogTitle>
        <DialogContent sx={{ display: "grid", gap: 2, pt: "8px !important" }}>
          <TextField label="Expert / reviewed by" value={expert} onChange={(e) => setExpert(e.target.value)} inputProps={{ maxLength: 160 }} />
          <TextField required multiline minRows={4} label="Opinion" value={text} onChange={(e) => setText(e.target.value)} inputProps={{ maxLength: 8000 }} />
        </DialogContent>
        <DialogActions><Button onClick={() => setOpen(false)} disabled={busy}>Cancel</Button><Button variant="contained" onClick={save} disabled={busy || text.trim().length < 3}>Save</Button></DialogActions>
      </Dialog>
    </Card>
  );
}
