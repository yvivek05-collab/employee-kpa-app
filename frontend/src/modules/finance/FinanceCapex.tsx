import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, CircularProgress, MenuItem, TextField } from "@mui/material";
import { api, get, errorMessage } from "../../api/client";
import { Card, Empty, Kpi, Pill } from "../monitoring/components";
import { cr, fmtDate } from "../monitoring/pm";
import "../monitoring/pm.css";

type Month = { label: string; state: "open" | "future" | "locked"; locks_on: string };
type Row = { group: string; key: string; kind: "project" | "spares"; code: string; name: string; amr: string; gross_cost: number | null; be: number | null; re: number | null;
  opening: number | null; openingSet: boolean; months: number[]; total: number };
type Data = { schemeGroups: {key:string;parent:string|null;label:string}[]; fy: string; fys: string[]; months: Month[]; rows: Row[]; monthly: number[]; total: number; lockDays: number; blocked: number[]; canEdit: boolean; admin: boolean; openingLocked: boolean };
const page = { "data-page-eyebrow": "Project Finance", "data-page-title": "CAPEX Actuals", "data-page-description": "Monthly actual expenditure of every Ongoing project and the Capital Spares lines, April to March" };
const n2 = (v: number) => (Math.round(v * 100) / 100).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** Project Finance → CAPEX Actuals (2026-11-20).
 *  Every Ongoing project plus two Capital Spares lines; Finance enters the monthly actuals (₹ crore) for the
 *  financial year. A month locks 4 days after it ends; months not started cannot be filled (Admin may correct
 *  a locked month). Project figures show in Project Monitoring → CAPEX against each project. */
export function FinanceCapex() {
  const [closed, setClosed] = useState<string[]>([]);
  const cache = useQueryClient();
  const [fy, setFy] = useState<string>("");
  const { data, isLoading, error } = useQuery({ queryKey: ["finance", "capex", fy], queryFn: () => get<Data>("/finance/capex", fy ? { fy } : undefined) });
  const [editing, setEditing] = useState<string | null>(null), [draft, setDraft] = useState<string[]>([]), [name, setName] = useState(""), [opening, setOpening] = useState("");
  const [busy, setBusy] = useState(false), [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null), [q, setQ] = useState("");
  useEffect(() => { if (data && !fy) setFy(data.fy); }, [data, fy]);
  if (error) return <Alert severity="warning">{errorMessage(error)}</Alert>;
  if (isLoading || !data) return <CircularProgress size={24} />;
  const blocked = new Set(data.blocked);
  const start = (r: Row) => { setEditing(r.key); setDraft(r.months.map((v) => (v ? String(v) : ""))); setName(r.name); setOpening(r.opening ? String(r.opening) : ""); setMsg(null); };
  const save = async (r: Row) => {
    setBusy(true); setMsg(null);
    try {
      const res = await api.put("/finance/capex", { fy: data.fy, key: r.key, months: draft.map((v) => Number(v) || 0),
        ...(r.kind === "spares" ? { name } : !data.openingLocked && opening !== "" ? { opening: Number(opening) || 0 } : {}) });
      setMsg({ ok: true, text: res.data.message }); setEditing(null);
      await Promise.all([cache.invalidateQueries({ queryKey: ["finance"] }), cache.invalidateQueries({ queryKey: ["pm"] })]);
    } catch (e) { setMsg({ ok: false, text: errorMessage(e) }); } finally { setBusy(false); }
  };
  const rows = data.rows.filter((r) => !q || `${r.code} ${r.name}`.toLowerCase().includes(q.toLowerCase()));
  const projects = data.rows.filter((r) => r.kind === "project");
  const open = data.months.map((m, i) => ({ ...m, i })).filter((m) => m.state === "open");
  return (
    <div className="pm-page" {...page}>
      {msg && <Alert severity={msg.ok ? "success" : "error"} onClose={() => setMsg(null)}>{msg.text}</Alert>}
      <div className="pm-grid g-4">
        <Kpi label="Ongoing projects" value={projects.length} foot="Plus 2 Capital Spares lines" />
        <Kpi label={`Actual FY ${data.fy}`} value={cr(data.total)} tone="accent" foot="Projects + Capital Spares" />
        <Kpi label="Open months" value={open.map((m) => m.label).join(", ") || "None"} tone="green" foot={open.length ? `Locks on ${fmtDate(open[open.length - 1].locks_on)}` : "—"} />
        <Kpi label="Month lock" value={`${data.lockDays} days`} tone="red" foot="after the month ends" />
      </div>
      <Card title={`CAPEX actuals · FY ${data.fy} (₹ crore)`}
        sub={`Enter each month's actual expenditure. A month locks ${data.lockDays} days after it ends${data.admin ? " (Admin may still correct a locked month)" : ""}; months not yet started cannot be filled. Project figures show in Project Monitoring → CAPEX.`}
        actions={<>
          <Button onClick={()=>setClosed([])}>Expand all</Button><Button onClick={()=>setClosed(data.schemeGroups.map(g=>g.key))}>Collapse all</Button>
          <TextField size="small" label="Search" value={q} onChange={(e) => setQ(e.target.value)} />
          <TextField size="small" select label="Financial year" value={fy || data.fy} onChange={(e) => { setFy(e.target.value); setEditing(null); }} sx={{ minWidth: 140 }}>
            {data.fys.map((y) => <MenuItem key={y} value={y}>{y}</MenuItem>)}
          </TextField></>}>
        <div className="pm-table-wrap"><table className="pm-table">
          <thead><tr><th>Project / line</th>
            <th className="num" title="Cumulative expenditure up to the end of the previous FY (used in the MoS / PMC reports). Grey = derived from earlier FY actuals.">Exp. till last FY</th>
            <th className="num">BE</th><th className="num">RE</th>
            {data.months.map((m) => <th key={m.label} className="num" title={m.state === "future" ? "Not started" : `Locks on ${fmtDate(m.locks_on)}`}>{m.label}{m.state === "locked" ? " 🔒" : ""}</th>)}
            <th className="num">Total</th><th /></tr></thead>
          <tbody>
            {data.schemeGroups.flatMap(group => {
              if (group.parent && closed.includes(group.parent)) return [];
              const keys = [group.key, ...data.schemeGroups.filter(g => g.parent === group.key).map(g => g.key)];
              const members = rows.filter(r => keys.includes(r.group));
              const values = [members.reduce((s,r)=>s+(r.opening||0),0),members.reduce((s,r)=>s+(r.be||0),0),members.reduce((s,r)=>s+(r.re||0),0),
                ...data.months.map((_,i)=>members.reduce((s,r)=>s+r.months[i],0)), members.reduce((s,r)=>s+r.total,0)];
              return [<tr key={group.key} className="pm-total-row"><td style={{paddingLeft:group.parent?22:8}}><Button size="small" aria-expanded={!closed.includes(group.key)}
                onClick={()=>setClosed(x=>x.includes(group.key)?x.filter(k=>k!==group.key):[...x,group.key])}>{closed.includes(group.key)?"▸":"▾"} {group.key}. {group.label}</Button></td>
                {values.map((v,i)=><td key={i} className="num">{n2(v)}</td>)}<td/></tr>,
                ...(closed.includes(group.key)?[]:members.filter(r=>r.group===group.key).map((r) => {
              const e = editing === r.key;
              return (
                <tr key={r.key} className={r.kind === "spares" ? "selected" : ""}>
                  <td>{e && r.kind === "spares" ? <TextField size="small" value={name} onChange={(ev) => setName(ev.target.value)} inputProps={{ maxLength: 120 }} />
                    : <><b>{r.name}</b><div className="pm-small pm-muted">{r.kind === "spares" ? "Capital Spares" : <>{r.code} · <Pill tone={r.amr === "Corporate AMR" ? "accent" : undefined}>{r.amr}</Pill></>}</div></>}</td>
                  <td className="num">{r.kind === "spares" ? "" : e && !data.openingLocked
                    ? <input type="number" min="0" step="0.01" style={{ width: 80 }} value={opening} aria-label={`${r.name} expenditure till last FY`} onChange={(ev) => setOpening(ev.target.value)} />
                    : <span className={r.openingSet ? "" : "pm-muted"}>{n2(r.opening || 0)}</span>}</td>
                  <td className="num">{r.be == null ? "" : n2(r.be)}</td><td className="num">{r.re == null ? "" : n2(r.re)}</td>
                  {r.months.map((v, m) => <td key={m} className="num">{e && !blocked.has(m)
                    ? <input type="number" min="0" step="0.01" style={{ width: 70 }} value={draft[m]} aria-label={`${r.name} ${data.months[m].label}`}
                        onChange={(ev) => setDraft((d) => d.map((x, i) => (i === m ? ev.target.value : x)))} />
                    : v ? n2(v) : <span className="pm-muted">–</span>}</td>)}
                  <td className="num"><b>{n2(e ? draft.reduce((a, x) => a + (Number(x) || 0), 0) : r.total)}</b></td>
                  <td className="actions">{data.canEdit && (e ? <><Button size="small" variant="contained" disabled={busy} onClick={() => save(r)}>Save</Button><Button size="small" disabled={busy} onClick={() => setEditing(null)}>Cancel</Button></>
                    : <Button size="small" disabled={!!editing} onClick={() => start(r)}>Enter</Button>)}</td>
                </tr>);
            }))];})}
            <tr><td><b>E. Total CAPEX</b></td><td className="num"><b>{n2(projects.reduce((s, r) => s + (r.opening || 0), 0))}</b></td><td /><td />{data.monthly.map((v, m) => <td key={m} className="num"><b>{n2(v)}</b></td>)}<td className="num"><b>{n2(data.total)}</b></td><td /></tr>
          </tbody>
        </table>{!projects.length && <Empty>No Ongoing projects yet. Projects become Ongoing when Project MM saves the contract effective date.</Empty>}</div>
      </Card>
    </div>
  );
}
