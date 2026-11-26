import { useNavigate } from "react-router-dom";
import { Alert, CircularProgress } from "@mui/material";
import { Card, Kpi, StatusBadge, CatBadge, Progress } from "./components";
import { ST, cr, fmtDate, fyBounds, pct, usePmMe, useProjects, type PmProject } from "./pm";
import { CapexPlanVsActual, useCapexOverview } from "./Capex";

const CATS = ["Corporate AMR", "Plant Level AMR"] as const;
const sum = (list: PmProject[]) => list.reduce((a, p) => a + p.effectiveCost, 0);

function SplitBlock({ title, list, costLabel = "Gross Cost", total }: { title: string; list: PmProject[]; costLabel?: string; total?: string }) {
  return (
    <Card title={title}>
      <div className="pm-split">
        {CATS.map((c) => {
          const rows = list.filter((p) => p.category === c);
          return <Kpi key={c} label={c} value={`${rows.length} Projects`} foot={<>{costLabel}<br /><b>{cr(sum(rows))}</b></>} tone={c === "Corporate AMR" ? "navy" : "teal"} />;
        })}
      </div>
      {total && <div className="pm-total">{total}: <b>{cr(sum(list))}</b></div>}
    </Card>
  );
}

/** CAPEX PLAN VS ACTUAL (OVERALL): Total BE / RE / Actual of the FY, achievement, monthly chart and table. */
function CapexSection({ fy }: { fy: string }) {
  const { data } = useCapexOverview(fy);
  if (!data) return <CircularProgress size={24} />;
  const t = data.projects.reduce((a, p) => ({ be: a.be + p.be, re: a.re + p.re, actual: a.actual + p.actual }), { be: 0, re: 0, actual: 0 });
  const base = t.re || t.be;
  return (
    <Card title="CAPEX Plan vs Actual (Overall)" sub={`FY ${fy} · ₹ Crore`}>
      <div className="pm-grid g-4" style={{ marginBottom: 12 }}>
        <Kpi label="Total BE (FY)" value={cr(t.be)} />
        <Kpi label="Total RE (FY)" value={cr(t.re)} tone="accent" />
        <Kpi label="Total Actual (FY)" value={cr(t.actual)} tone="green" />
        <Kpi label="Achievement %" value={pct(base ? (t.actual / base) * 100 : 0)} foot={`of ${t.re ? "RE" : "BE"}`} tone="navy" />
      </div>
      <CapexPlanVsActual data={data} />
    </Card>
  );
}

/** Home Dashboard → Dashboard Overview (layout of the Executive & Strategic Dashboard). */
export function MonitoringDashboard() {
  const { me, error: meError, can } = usePmMe();
  const { data: projects = [], isLoading, error } = useProjects();
  const nav = useNavigate();
  if (meError || error) return <Alert severity="warning">{String((meError || error as Error)?.message || "Project Monitoring is not available for your role.")}</Alert>;
  if (isLoading || !me) return <CircularProgress size={28} />;
  const { start, end } = fyBounds(me.today);
  const live = projects.filter((p) => !p.dropped);
  const ongoing = live.filter((p) => p.stage === ST.ONGOING);
  const completedFy = live.filter((p) => p.stage >= ST.COMPLETED && p.completedOn && p.completedOn >= start && p.completedOn <= end);
  const dueFy = ongoing.filter((p) => p.finish && p.finish >= start && p.finish <= end);
  const upcoming = live.filter((p) => p.stage < ST.ONGOING);
  const buckets = ["On Time", "Delay < 1 Yr.", "Delay > 1 Yr."];
  const attention = ongoing.filter((p) => p.status !== "On Time").slice(0, 8);
  return (
    <div className="pm-page" data-page-eyebrow="Project Monitoring" data-page-title="Executive & Strategic Dashboard" data-page-description={`Strategic overview of CAPEX performance & projects · FY ${me.fy}`}>
      {can("capex:view") && <CapexSection fy={me.fy} />}
      <div className="pm-grid g-4">
        {[["Registration", [ST.REGISTRATION]], ["Pre-execution (Formulation → Stage-2)", [ST.FORMULATION, ST.STAGE1, ST.TENDERING, ST.STAGE2]], ["Ongoing", [ST.ONGOING]], ["Completed / Commissioned", [ST.COMPLETED, ST.COMMISSIONED]]].map(([label, stages]) => {
          const rows = live.filter((p) => (stages as number[]).includes(p.stage));
          return <Kpi key={label as string} label={label as string} value={rows.length} foot={cr(sum(rows))} />;
        })}
      </div>
      <div className="pm-grid g-2">
        <SplitBlock title="Projects Ongoing" list={ongoing} total="Total Gross Cost (Ongoing)" />
        <SplitBlock title="Completed Projects in this FY" list={completedFy} total="Total Gross Cost (Completed)" />
      </div>
      <Card title="Delay Trend (based on schedule)" sub="Expected vs scheduled completion of ongoing projects">
        <div className="pm-table-wrap">
          <table className="pm-table">
            <thead><tr><th>Category</th>{CATS.map((c) => <th key={c} className="num">{c}</th>)}</tr></thead>
            <tbody>
              {[...buckets, "Expected Finish Missing", "Yet To Start"].map((b) => {
                const rows = ongoing.filter((p) => p.status === b);
                if (!buckets.includes(b) && !rows.length) return null;
                return <tr key={b}><td><StatusBadge s={b} /></td>{CATS.map((c) => { const r = rows.filter((p) => p.category === c); return <td key={c} className="num"><b>{r.length}</b><div className="pm-small pm-muted">{cr(sum(r))}</div></td>; })}</tr>;
              })}
              <tr className="pm-total-row"><td>Total</td>{CATS.map((c) => { const r = ongoing.filter((p) => p.category === c); return <td key={c} className="num"><b>{r.length}</b><div className="pm-small">{cr(sum(r))}</div></td>; })}</tr>
            </tbody>
          </table>
        </div>
      </Card>
      <div className="pm-grid g-2">
        <SplitBlock title="Projects: Schedule Completion by this FY" list={dueFy} />
        <SplitBlock title="Upcoming Projects" list={upcoming} costLabel="Estimated Gross Cost" />
      </div>
      <Card title="Notifications & Pending Actions" sub="Ongoing projects that are delayed or have no expected completion">
        {attention.length ? (
          <div className="pm-table-wrap"><table className="pm-table">
            <thead><tr><th>Project</th><th>Category</th><th>Sch. / Expected</th><th>Progress</th><th>Status</th></tr></thead>
            <tbody>{attention.map((p) => (
              <tr key={p.id} className="click" onClick={() => nav(`/monitoring/details?id=${p.id}`)}>
                <td><b>{p.name}</b><div className="pm-code">{p.code} · {p.pmName}</div></td><td><CatBadge c={p.category} /></td>
                <td className="nowrap">{fmtDate(p.finish)}<div className="pm-small">{fmtDate(p.expectedFinish)}{p.delayDays > 0 ? ` (+${p.delayDays} d)` : ""}</div></td>
                <td><Progress v={p.progress} /></td><td><StatusBadge s={p.status} /></td>
              </tr>))}</tbody>
          </table></div>
        ) : <div className="pm-empty">Nothing needs attention.</div>}
      </Card>
    </div>
  );
}
