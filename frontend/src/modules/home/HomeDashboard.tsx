import { useState } from "react";
import { useQuery, type UseQueryResult } from "@tanstack/react-query";
import { Alert, Chip, CircularProgress } from "@mui/material";
import { BriefcaseBusiness, ChevronDown, Network, UsersRound } from "lucide-react";
import { get, errorMessage } from "../../api/client";
import { useAuth } from "../../context/AuthContext";
import { EmployeeProfileDrawer } from "../../components/EmployeeProfileDrawer";
import "./home-dashboard.css";

type Card = { id: string; name: string; employee_number: string; designation: string; department: string; department_head?: boolean; reports?: number };
type Mine = {
  employee: (Card & { in_chart: boolean }) | null; reporting_officer: Card | null; reporting_officer_2: Card | null;
  path: Card[]; head_reached: boolean; direct_reports: Card[]; team_size: number; chart: { number: number; effective_from: string } | null;
};
type Summary = { projects: { id: string; code: string; name: string; stage: string; role: string; progress: number; status: string; delay_days: number; start: string | null; finish: string | null }[] };
type Team = { scope: string; team_size: number; projects: { project_id: string; code: string; name: string; lifecycle: string | null; start: string | null; finish: string | null; members: (Card & { role: string })[] }[] };

const initials = (n: string) => n.split(" ").filter(Boolean).slice(0, 2).map((s) => s[0]).join("").toUpperCase();
const date = (d: string | null) => (d ? new Date(d + "T00:00:00").toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" }) : "—");

/** Home page sections under the module tiles: my reporting hierarchy, my projects and
 *  (for managers) the projects of my reporting team. */
export function HomeDashboard() {
  const { user } = useAuth();
  const [profile, setProfile] = useState<string | null>(null);
  const mine = useQuery({ queryKey: ["my-hierarchy"], queryFn: () => get<Mine>("/performance/people/my-hierarchy"), enabled: !!user?.employee_id });
  const summary = useQuery({ queryKey: ["home-summary"], queryFn: () => get<Summary>("/home/summary"), enabled: !!user });
  const team = useQuery({ queryKey: ["team-projects"], queryFn: () => get<Team>("/performance/people/team-projects"), enabled: !!user });
  return (
    <div className="home-dash">
      {user?.employee_id && <MyHierarchy query={mine} onOpen={setProfile} />}
      <section className="home-card">
        <header><h2><BriefcaseBusiness size={18} /> My assigned projects</h2>{summary.data && <Chip size="small" label={summary.data.projects.length} />}</header>
        {summary.isLoading ? <CircularProgress size={22} /> : summary.error ? <Alert severity="error">{errorMessage(summary.error)}</Alert>
          : !summary.data?.projects.length ? <p className="home-empty">No project is assigned to you. Projects are assigned by the administrator in Project Assignment.</p>
          : <div className="home-table"><table><thead><tr><th>Project</th><th>Your role</th><th>Stage</th><th>Schedule</th><th>Progress</th></tr></thead><tbody>
            {summary.data.projects.map((p) => <tr key={p.id}>
              <td data-label="Project"><strong>{p.name}</strong>{p.code && <small>{p.code}</small>}</td>
              <td data-label="Your role">{p.role}</td>
              <td data-label="Stage"><Chip size="small" label={p.stage} color={p.status && /delay/i.test(p.status) ? "warning" : "default"} /></td>
              <td data-label="Schedule">{date(p.start)} → {date(p.finish)}</td>
              <td data-label="Progress"><span className="home-progress"><i style={{ width: `${Math.min(100, p.progress || 0)}%` }} /></span>{p.progress || 0}%</td>
            </tr>)}
          </tbody></table></div>}
      </section>
      {team.data && team.data.team_size > 0 && (
        <section className="home-card">
          <header><h2><UsersRound size={18} /> {team.data.scope === "organisation" ? "Projects across the organisation" : "Projects of my reporting team"}</h2><Chip size="small" label={`${team.data.projects.length} projects · ${team.data.team_size} people`} /></header>
          {!team.data.projects.length ? <p className="home-empty">No project is assigned to anyone in your team.</p> : (
            <div className="home-team-grid">{team.data.projects.map((p) => <TeamProject key={p.project_id} p={p} onOpen={setProfile} />)}</div>
          )}
        </section>
      )}
      {team.error && <Alert severity="error">{errorMessage(team.error)}</Alert>}
      <EmployeeProfileDrawer employeeId={profile} onClose={() => setProfile(null)} />
    </div>
  );
}

function TeamProject({ p, onOpen }: { p: Team["projects"][number]; onOpen: (id: string) => void }) {
  const [open, setOpen] = useState(false);
  return (
    <article className="home-team-project">
      <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
        <span><strong>{p.name}</strong><small>{p.code}{p.lifecycle ? ` · ${p.lifecycle}` : ""} · {date(p.start)} → {date(p.finish)}</small></span>
        <Chip size="small" label={`${p.members.length} member${p.members.length === 1 ? "" : "s"}`} /><ChevronDown size={16} className={open ? "rot" : ""} />
      </button>
      {open && <ul>{p.members.map((m) => <li key={m.id + m.role}><button type="button" onClick={() => onOpen(m.id)}>{m.name}</button><small>{m.designation}{m.role ? ` · ${m.role}` : ""}</small></li>)}</ul>}
    </article>
  );
}

function MyHierarchy({ query, onOpen }: { query: UseQueryResult<Mine>; onOpen: (id: string) => void }) {
  const d = query.data;
  const node = (c: Card, cls = "") => (
    <button type="button" className={`home-node ${cls}`} onClick={() => onOpen(c.id)} aria-label={`Open profile of ${c.name}`}>
      <span className="home-avatar">{initials(c.name)}</span>
      <span className="home-node-text"><strong>{c.name}</strong><small>{c.designation || "—"}</small><small>{c.department}</small></span>
      {c.department_head && <Chip size="small" label="Department Head" className="home-node-tag" />}
    </button>
  );
  return (
    <section className="home-card home-hierarchy">
      <header><h2><Network size={18} /> My reporting hierarchy</h2>{d?.chart && <small className="muted">Organisation chart V{d.chart.number} · from {d.chart.effective_from}</small>}</header>
      {query.isLoading ? <CircularProgress size={22} /> : query.error ? <Alert severity="error">{errorMessage(query.error)}</Alert> : !d?.employee ? null : !d.chart ? (
        <p className="home-empty">The organisation chart has not been published yet.</p>
      ) : !d.employee.in_chart ? (
        <p className="home-empty">You are not yet placed in the published organisation chart. Your administrator adds you in Organisation Structure.</p>
      ) : (
        <>
          <div className="home-officers">
            <div><small>Reporting Officer</small><strong>{d.reporting_officer ? `${d.reporting_officer.name} · ${d.reporting_officer.designation || d.reporting_officer.employee_number}` : "None (head of the chart)"}</strong></div>
            {d.reporting_officer_2 && <div><small>Reporting Officer 2</small><strong>{d.reporting_officer_2.name}</strong></div>}
            <div><small>Direct reports</small><strong>{d.direct_reports.length}</strong></div>
            <div><small>Total team (all levels)</small><strong>{d.team_size}</strong></div>
          </div>
          <ol className="home-path" aria-label={d.head_reached ? "Reporting path up to the Department Head" : "Reporting path"}>
            {d.path.map((c) => <li key={c.id}>{node(c, c.department_head ? "head" : "")}</li>)}
            <li aria-current="true">{node(d.employee, "me")}<span className="home-you">You</span></li>
          </ol>
          {!d.head_reached && d.path.length > 0 && <p className="muted home-note">Path shown up to the top of the chart; no Department Head is marked above you in your department.</p>}
          {d.direct_reports.length > 0 && (
            <div className="home-reports">
              <h3>My direct reports</h3>
              <div className="home-report-grid">{d.direct_reports.map((c) => <div key={c.id}>{node(c)}{!!c.reports && <small className="home-sub">{c.reports} reporting to them</small>}</div>)}</div>
            </div>
          )}
        </>
      )}
    </section>
  );
}
