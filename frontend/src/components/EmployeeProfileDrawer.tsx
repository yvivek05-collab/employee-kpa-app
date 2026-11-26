import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Alert, Chip, CircularProgress, Drawer, IconButton, LinearProgress } from "@mui/material";
import { ArrowLeft, BriefcaseBusiness, Target, UserRound, UsersRound, X } from "lucide-react";
import { get, errorMessage } from "../api/client";
import "./profile-drawer.css";

type Card = { id: string; name: string; employee_number: string; designation: string; department: string };
type Profile = {
  employee: Card & { status: string };
  reporting_officer: Card | null;
  reporting_officer_2: Card | null;
  direct_reports: Card[];
  responsibilities: string[];
  projects: { assignment_id: string; project_id: string; code: string; name: string; role: string; effective_from: string }[];
  kpas: { id: string; code: string; name: string; unit: string; weightage: string | null }[];
  performance: { cycle: string | null; kpas: number; updated: number; approved: number; pending_review: number; returned: number; average_achievement: number | null } | null;
  performance_visible: boolean;
  chart: { number: number; effective_from: string } | null;
};

const initials = (name: string) => name.split(" ").filter(Boolean).slice(0, 2).map((s) => s[0]).join("").toUpperCase();

/**
 * Employee profile opened from an organisation chart card or the employee list:
 * identity, reporting officer, direct reports, projects, KPAs and current performance.
 * Clicking a reporting officer or a direct report opens their profile in the same drawer.
 */
export function EmployeeProfileDrawer({ employeeId, onClose }: { employeeId: string | null; onClose: () => void }) {
  const [stack, setStack] = useState<string[]>([]);
  useEffect(() => setStack(employeeId ? [employeeId] : []), [employeeId]);
  const current = stack[stack.length - 1] || null;
  const query = useQuery({
    queryKey: ["employee-profile", current],
    queryFn: () => get<Profile>(`/performance/people/profile/${current}`),
    enabled: !!current,
  });
  const open = (id: string) => setStack((s) => [...s, id]);
  const p = query.data;
  const person = (c: Card | null, label: string) =>
    c ? (
      <button type="button" className="profile-person" onClick={() => open(c.id)} aria-label={`Open profile of ${c.name}`}>
        <span className="profile-avatar small">{initials(c.name)}</span>
        <span><strong>{c.name}</strong><small>{c.designation || "—"} · {c.employee_number}</small></span>
      </button>
    ) : <p className="muted">{label}</p>;
  return (
    <Drawer anchor="right" open={!!employeeId} onClose={onClose} PaperProps={{ className: "profile-drawer" }}>
      <div className="profile-head">
        {stack.length > 1 && <IconButton aria-label="Back" onClick={() => setStack((s) => s.slice(0, -1))}><ArrowLeft size={18} /></IconButton>}
        <span className="profile-eyebrow">EMPLOYEE PROFILE</span>
        <IconButton aria-label="Close profile" onClick={onClose}><X size={18} /></IconButton>
      </div>
      {query.isLoading && <div className="profile-loading"><CircularProgress size={26} aria-label="Loading profile" /></div>}
      {query.error && <Alert severity="error" sx={{ m: 2 }}>{errorMessage(query.error)}</Alert>}
      {p && (
        <div className="profile-body">
          <section className="profile-identity">
            <span className="profile-avatar">{initials(p.employee.name)}</span>
            <div>
              <h2>{p.employee.name}</h2>
              <p>{p.employee.designation || "Designation not set"}</p>
              <div className="profile-chips">
                <Chip size="small" label={`Employee ID ${p.employee.employee_number}`} />
                <Chip size="small" label={p.employee.department || "Department not set"} />
                {p.employee.status !== "Active" && <Chip size="small" color="warning" label={p.employee.status} />}
              </div>
            </div>
          </section>

          <section>
            <h3><UserRound size={16} /> Reporting officer</h3>
            {person(p.reporting_officer, p.chart ? "Head of the organisation chart (no reporting officer)" : "No published organisation chart yet")}
            {p.reporting_officer_2 && <><h4>Reporting officer 2</h4>{person(p.reporting_officer_2, "")}</>}
          </section>

          <section>
            <h3><UsersRound size={16} /> Direct reports <Chip size="small" label={p.direct_reports.length} /></h3>
            {p.direct_reports.length ? <div className="profile-list">{p.direct_reports.map((r) => <div key={r.id}>{person(r, "")}</div>)}</div> : <p className="muted">No direct reports.</p>}
          </section>

          {p.responsibilities.length > 0 && (
            <section>
              <h3>Areas of responsibility</h3>
              <ul className="profile-aor">{p.responsibilities.map((r, i) => <li key={i}>{r}</li>)}</ul>
            </section>
          )}

          <section>
            <h3><BriefcaseBusiness size={16} /> Assigned projects <Chip size="small" label={p.projects.length} /></h3>
            {p.projects.length ? (
              <ul className="profile-projects">{p.projects.map((x) => <li key={x.assignment_id}><strong>{x.name}</strong><small>{x.code}{x.role ? ` · ${x.role}` : ""} · since {new Date(x.effective_from + "T00:00:00").toLocaleDateString("en-IN")}</small></li>)}</ul>
            ) : <p className="muted">No project assigned.</p>}
          </section>

          <section>
            <h3><Target size={16} /> KPAs {p.performance_visible && <Chip size="small" label={p.kpas.length} />}</h3>
            {!p.performance_visible ? <p className="muted">KPAs and performance are visible to the employee, their reporting officers and administrators.</p>
              : p.kpas.length ? <ul className="profile-kpas">{p.kpas.map((k) => <li key={k.id}><span>{k.code}</span>{k.name}<small>{k.unit}{k.weightage ? ` · ${k.weightage}%` : ""}</small></li>)}</ul>
              : <p className="muted">No KPAs assigned for the current financial year.</p>}
          </section>

          {p.performance_visible && p.performance && (
            <section>
              <h3>Current performance{p.performance.cycle ? ` · ${p.performance.cycle}` : ""}</h3>
              <div className="profile-stats">
                <div><strong>{p.performance.average_achievement == null ? "—" : `${p.performance.average_achievement}%`}</strong><small>Average achievement</small></div>
                <div><strong>{p.performance.updated}</strong><small>Months updated</small></div>
                <div><strong>{p.performance.approved}</strong><small>Approved</small></div>
                <div><strong>{p.performance.pending_review}</strong><small>Pending review</small></div>
                <div><strong>{p.performance.returned}</strong><small>Returned</small></div>
              </div>
              {p.performance.average_achievement != null && <LinearProgress variant="determinate" value={Math.min(100, p.performance.average_achievement)} sx={{ mt: 1, height: 8, borderRadius: 4 }} aria-label="Average achievement" />}
            </section>
          )}
          {p.chart && <p className="muted profile-foot">Organisation chart V{p.chart.number} · in effect from {p.chart.effective_from}</p>}
        </div>
      )}
    </Drawer>
  );
}
