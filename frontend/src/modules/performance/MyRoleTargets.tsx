import { Fragment, useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Alert, Chip, CircularProgress, MenuItem, Tab, Tabs, TextField } from "@mui/material";
import { get, errorMessage } from "../../api/client";
import { Heading } from "./EnterprisePage";
import { Exceptions, STATUS_COLOR, type Meta } from "./RoleTargetMaster";
import "./role-targets.css";

type Row = {
  sheet_annual?: string | null; sheet_months?: (number | null)[] | null;
  plan_id: string; kpa_code: string; kpa_name: string; unit: string; weightage: string | null; target: string | null; frequency: string | null;
  target_type: string | null; source: string; line_id: string | null; master_version: number | null; role_target: string | null;
  measurement_method: string; evidence_requirement: string; pending_exception: string | null;
  achievement_pct: number | null; months_due: number; months_reported: number;
};
type Team = { employee_id: string; employee_number: string; name: string; roles?: string[]; kpas: number; from_master: number; exceptions: number; weighted_achievement: number | null; rows: Row[] }[];

function Targets({ rows }: { rows: Row[] }) {
  return (
    <div className="rt-table-wrap"><table className="rt-table">
      <thead><tr><th>KPA</th><th>Role target</th><th>Financial-year targets</th><th>Frequency</th><th className="num">Weightage</th><th>Evidence</th><th>Source</th><th className="num">Reported</th><th className="num">Achievement</th></tr></thead>
      <tbody>
        {rows.length === 0 && <tr><td colSpan={9} className="rt-muted">No KPAs for this financial year.</td></tr>}
        {rows.map((r) => <tr key={r.plan_id}>
          <td><b>{r.kpa_code}</b> {r.kpa_name}{r.measurement_method && <div className="rt-muted">{r.measurement_method}</div>}</td>
          <td>{r.target ?? "—"} {r.target ? r.unit : ""}{r.source === "Exception" && r.role_target && <div className="rt-muted">Role target {r.role_target}</div>}</td>
          <td>{r.sheet_annual != null && <div>Annual: {r.sheet_annual} {r.unit}</div>}{r.sheet_months?.map((v, i) => v == null ? null : <div key={i}>{["Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec", "Jan", "Feb", "Mar"][i]}: {v} {r.unit}</div>)}{r.sheet_annual == null && !r.sheet_months?.some(v => v != null) && "\u2014"}</td>
          <td>{r.frequency ?? "—"}</td>
          <td className="num">{r.weightage ? `${r.weightage}%` : "—"}</td>
          <td>{r.evidence_requirement}</td>
          <td><Chip size="small" color={STATUS_COLOR[r.source] || "default"} label={r.source === "Role" ? `Role master v${r.master_version}` : r.source} />
            {r.pending_exception && <div><Chip size="small" variant="outlined" color="warning" label={`Exception: ${r.pending_exception}`} /></div>}</td>
          <td className="num">{r.months_reported} / {r.months_due}</td>
          <td className="num">{r.achievement_pct == null ? "—" : `${r.achievement_pct}%`}</td>
        </tr>)}
      </tbody>
    </table></div>
  );
}

/** Employees: targets inherited from their role (read-only). Reporting Managers: the team's targets,
 *  achievement and target exceptions to raise or recommend. */
export function MyRoleTargets() {
  const meta = useQuery({ queryKey: ["role-targets", "meta"], queryFn: () => get<Meta>("/performance/targets/role/meta") });
  const [cycle, setCycle] = useState("");
  const [tab, setTab] = useState(0);
  useEffect(() => { if (!cycle && meta.data?.current_cycle_id) setCycle(meta.data.current_cycle_id); }, [meta.data, cycle]);
  const mine = useQuery({ queryKey: ["role-targets", "my", cycle], enabled: !!cycle && tab === 0,
    queryFn: () => get<{ employee: { name: string; employee_number: string; roles?: string[] } | null; rows: Row[]; weightage_total: string }>("/performance/targets/role/my", { cycle_id: cycle }) });
  const team = useQuery({ queryKey: ["role-targets", "team", cycle], enabled: !!cycle && tab === 1,
    queryFn: () => get<Team>("/performance/targets/role/team", { cycle_id: cycle }) });
  const [open, setOpen] = useState<string | null>(null);
  if (meta.isLoading) return <CircularProgress />;
  if (meta.error) return <Alert severity="error">{errorMessage(meta.error)}</Alert>;
  const m = meta.data!;
  return (
    <>
      <Heading title="My Targets" description="Assigned KPAs, role targets and financial-year targets. Update achievements and evidence on KPA Update." />
      <div className="content-card">
        <div className="rt-filters">
          <TextField select size="small" label="Financial Year" value={cycle} onChange={(e) => setCycle(e.target.value)}>
            {m.cycles.map((c) => <MenuItem key={c.id} value={c.id}>{c.name}</MenuItem>)}
          </TextField>
        </div>
        {m.access.manager && <Tabs value={tab} onChange={(_, v: number) => setTab(v)} sx={{ mb: 2 }}>
          <Tab label="My targets" /><Tab label="My team" /><Tab label="Team exceptions" />
        </Tabs>}
        {tab === 0 && (mine.isLoading ? <CircularProgress size={22} /> : mine.error ? <Alert severity="error">{errorMessage(mine.error)}</Alert> : mine.data && <>
          {!mine.data.employee && <Alert severity="info">Your login is not linked to an employee record.</Alert>}
          {mine.data.employee && <p className="rt-muted">{mine.data.employee.name} ({mine.data.employee.employee_number}) · Role: <b>{mine.data.employee.roles?.length ? mine.data.employee.roles.join(", ") : "—"}</b> · total weightage <b>{mine.data.weightage_total}%</b></p>}
          <Targets rows={mine.data.rows} />
        </>)}
        {tab === 1 && (team.isLoading ? <CircularProgress size={22} /> : team.error ? <Alert severity="error">{errorMessage(team.error)}</Alert> : <>
          <div className="rt-table-wrap"><table className="rt-table">
            <thead><tr><th>Employee</th><th className="num">KPAs</th><th className="num">From role master</th><th className="num">Exceptions</th><th className="num">Weighted achievement</th></tr></thead>
            <tbody>{(team.data || []).length === 0 && <tr><td colSpan={5} className="rt-muted">No team members in the organisation chart.</td></tr>}
              {(team.data || []).map((e) => <Fragment key={e.employee_id}>
                <tr style={{ cursor: "pointer" }} onClick={() => setOpen(open === e.employee_id ? null : e.employee_id)}>
                  <td><b>{e.name}</b> <span className="rt-muted">{e.employee_number}</span>{!!e.roles?.length && <div className="rt-muted">{e.roles.join(", ")}</div>}</td><td className="num">{e.kpas}</td><td className="num">{e.from_master}</td>
                  <td className="num">{e.exceptions}</td><td className="num">{e.weighted_achievement == null ? "—" : `${e.weighted_achievement}%`}</td></tr>
                {open === e.employee_id && <tr><td colSpan={5}><Targets rows={e.rows} /></td></tr>}
              </Fragment>)}</tbody>
          </table></div>
        </>)}
        {tab === 2 && cycle && <Exceptions meta={m} cycle={cycle} />}
      </div>
    </>
  );
}
export default MyRoleTargets;
