import { Fragment, type Ref } from "react";
import { num } from "./pm";

export type ProgressData = { serverTime?: string; serverReceivedAt?: number; tvActivitySeconds?: number; reportMonth: string | null; fy: string; months: string[]; portfolio: { label: string; plan: number | null; actual: number | null }[];
  projects: { capexActual?: number | null; contractorManpowerDaily: Record<string, Record<string, number>>; manpowerDaily: Record<string, number>; manpowerToday: number | null; id: string; code: string; name: string; stage: string; dprActive: boolean; scheduledFinish: string | null; expectedFinish: string | null; delayReason?: string; scheduledDaysRemaining: number | null; daysToFinish: number | null; source: string; plan: string | null; planned: number | null; actual: number; monthly: { label: string; plan: number | null; actual: number | null }[] | null; activities: { daily: { label: string; plan: number | null; actual: number | null }[]; id: string; group: string; name: string; scope: number; uom: string | null; opening: number;
    monthPlan: number | null; monthActual: number | null; fyPlan: number; fyActual: number; cumulativePlan: number; cumulativeActual: number; monthly: { label: string; plan: number | null; actual: number | null }[] }[] }[];
  groups: { projectId: string; project: string; projectName: string; group: string; weight: number; planned: number; actual: number }[] };

export function ActivityProgressTable({projects, visibleId, activityId, tableRef}: {projects: ProgressData["projects"]; visibleId?: string; activityId?: string; tableRef?: Ref<HTMLTableElement>}) {
  return <table ref={tableRef} className="pm-table pm-activity-progress">
            <thead><tr>
              {["Project Name / Activity", "Scope", "UOM"].map(label => <th key={label} scope="col" rowSpan={2}>{label}</th>)}
              <th scope="colgroup">Till Last Financial Year</th>
              {["For the Month", "Current Financial Year", "Cumulative Till Date"].map(label =>
                <th key={label} scope="colgroup" colSpan={2} style={{ textAlign: "center" }}>{label}</th>)}
            </tr><tr>{["Actual", "Plan", "Actual", "Plan", "Actual", "Plan", "Actual"].map((label, i) =>
              <th key={i} scope="col" className="num">{label}</th>)}</tr></thead>
            {projects.filter(p => p.activities.length).map(project =>
              <tbody key={project.id} hidden={project.id !== visibleId}><tr className="pm-group-row"><th colSpan={10} scope="rowgroup">{project.name}</th></tr>
                {project.activities.filter(a => !activityId || a.id === activityId).map(a => {
                  const values = [a.opening, a.monthPlan, a.monthActual, a.fyPlan, a.fyActual, a.cumulativePlan, a.cumulativeActual];
                  return <Fragment key={a.id}><tr><th rowSpan={2} scope="row">{a.group ? `${a.group} - ${a.name}` : a.name}</th>
                    <td rowSpan={2} className="num">{num(a.scope)}</td><td>{a.uom || "—"}</td>
                    {values.map((v, i) => <td key={i} className="num">{num(v)}</td>)}</tr>
                    <tr className="pm-activity-percent"><td>%</td>{values.map((v, i) =>
                      <td key={i} className="num">{a.scope > 0 && v != null ? `${(100 * v / a.scope).toFixed(2)}%` : "—"}</td>)}</tr>
                  </Fragment>;
                })}
              </tbody>)}
          </table>;
}
