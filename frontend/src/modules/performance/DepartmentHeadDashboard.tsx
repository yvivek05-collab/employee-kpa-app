import { Alert, CircularProgress, MenuItem, TextField } from '@mui/material';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Activity, Bell, CheckCircle2, ClipboardList, FileWarning, Paperclip, Target, TriangleAlert, Users } from 'lucide-react';
import { ResponsiveContainer, BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, PieChart, Pie, Cell } from 'recharts';
import { get, errorMessage } from '../../api/client';
import { useReporting } from '../../context/ReportingContext';
import { useAuth } from '../../context/AuthContext';
import { monthName } from './KpaData';
import { seriesPrimary, statusColors } from '../../theme/chartColors';
import './department-head-dashboard.css';

type Status = 'On Target' | 'At Risk' | 'Delayed' | 'Not Started';
type DepartmentDashboardData = {
  configured: boolean; structure_published: boolean;
  department: { id: string; name: string } | null;
  structure_version?: number; employees?: number; total_kpas?: number;
  statuses?: Record<Status, number>; evidence_uploaded?: number; evidence_total?: number;
  submitted_employees?: number; trend?: { month: string; achievement: number | null }[];
  focus?: { name: string; achievement: number | null; kpas: number; updated: number }[];
  top_risk?: { kpa_code: string; kpa_name: string; employee_name: string; target: string | null; actual: string | null; achievement: number; status: Status }[];
  alerts?: { evidence_pending: number; submission_pending: number };
};

export function DepartmentHeadDashboard() {
  const reporting = useReporting();
  const auth = useAuth();
  const canSeeReports = !!auth.user?.show_reports || auth.can('admin.users', true);
  const cycle = reporting.cycles.find(item => item.id === reporting.cycleId);
  const period = cycle?.periods.find(item => item.id === reporting.periodId);
  const { data, isLoading, error } = useQuery({
    queryKey: ['department-head-dashboard', reporting.cycleId, reporting.periodId],
    enabled: !!reporting.cycleId,
    queryFn: () => get<DepartmentDashboardData>('/performance/workflow/department-head/dashboard', reporting.params),
  });
  if (isLoading) return <CircularProgress aria-label="Loading department dashboard" />;
  const statuses = data?.statuses || { 'On Target': 0, 'At Risk': 0, Delayed: 0, 'Not Started': 0 };
  const pie = (Object.keys(statusColors) as Status[]).map(name => ({ name, value: statuses[name] || 0 })).filter(item => item.value);
  return <div className="hod-dashboard">
    <header className="hod-header"><div className="hod-header-icon"><Users size={28}/></div><div><h1>{data?.department?.name || 'Head of Department Dashboard'}</h1><p>Head of Department · Published organization structure{data?.structure_version ? ` v${data.structure_version}` : ''}</p></div><div className="hod-selectors"><TextField select size="small" label="Financial Year" value={reporting.cycleId} onChange={event => reporting.setCycleId(event.target.value)}>{reporting.cycles.map(item => <MenuItem key={item.id} value={item.id}>{item.name}</MenuItem>)}</TextField><TextField select size="small" label="Month" value={reporting.periodId} onChange={event => reporting.setPeriodId(event.target.value)}>{(cycle?.periods || []).map(item => <MenuItem key={item.id} value={item.id}>{monthName(String(item.start_date))}</MenuItem>)}</TextField></div></header>
    {error && <Alert severity="error">{errorMessage(error)}</Alert>}
    {data && !data.configured && <Alert severity="info">{data.structure_published ? 'Assign this account as head of its department in the published Organization Structure.' : 'Publish the Organization Structure to connect a department head to their team.'}</Alert>}
    {data?.configured && <>
      <section className="hod-stats" aria-label="Department KPA summary">
        <div><ClipboardList/><span>Total KPAs</span><strong>{data.total_kpas}</strong></div>
        <div><CheckCircle2/><span>On Target</span><strong>{statuses['On Target']}</strong></div>
        <div><TriangleAlert/><span>At Risk</span><strong>{statuses['At Risk']}</strong></div>
        <div><FileWarning/><span>Delayed</span><strong>{statuses.Delayed}</strong></div>
        <div><Paperclip/><span>Evidence Uploaded</span><strong>{data.evidence_uploaded} / {data.evidence_total}</strong></div>
        <div><Users/><span>Employees Submitted</span><strong>{data.submitted_employees} / {data.employees}</strong></div>
      </section>
      <div className="hod-grid">
        <section className="hod-panel hod-trend"><h2><Activity size={18}/> Department KPA Achievement Trend</h2><div className="hod-chart">{data.trend?.some(item => item.achievement !== null) ? <ResponsiveContainer width="100%" height="100%"><BarChart data={data.trend}><CartesianGrid strokeDasharray="3 3" vertical={false}/><XAxis dataKey="month" tickFormatter={value => new Date(`${value}-01T00:00:00`).toLocaleDateString('en-IN', {month:'short'})}/><YAxis unit="%"/><Tooltip formatter={value => `${value}%`}/><Bar dataKey="achievement" fill={seriesPrimary} radius={[2,2,0,0]} maxBarSize={36}/></BarChart></ResponsiveContainer> : <p>No numeric target and actual pairs yet.</p>}</div></section>
        <section className="hod-panel"><h2><Target size={18}/> KPA Status</h2><div className="hod-pie-wrap">{pie.length ? <ResponsiveContainer width="100%" height={180}><PieChart><Pie data={pie} dataKey="value" nameKey="name" innerRadius={53} outerRadius={75}>{pie.map(item => <Cell key={item.name} fill={statusColors[item.name]}/>)}</Pie><Tooltip/></PieChart></ResponsiveContainer> : <p>No monthly KPA status yet.</p>}<ul>{(Object.keys(statusColors) as Status[]).map(name => <li key={name}><i style={{background:statusColors[name]}}/>{name}<strong>{statuses[name]}</strong></li>)}</ul></div></section>
        <section className="hod-panel"><h2><Bell size={18}/> Alerts &amp; Action Items</h2><ul className="hod-alerts"><li>{canSeeReports ? <Link to="/reports/analytics">{statuses.Delayed} KPAs are delayed</Link> : `${statuses.Delayed} KPAs are delayed`}</li><li>{canSeeReports ? <Link to="/reports/analytics">{statuses['At Risk']} KPAs are at risk</Link> : `${statuses['At Risk']} KPAs are at risk`}</li><li><Link to="/reviews/pending">{data.alerts?.evidence_pending || 0} KPA records need evidence</Link></li><li>{canSeeReports ? <Link to="/reports/analytics">{data.alerts?.submission_pending || 0} employees have not submitted this month</Link> : `${data.alerts?.submission_pending || 0} employees have not submitted this month`}</li></ul></section>
        <section className="hod-panel hod-risk"><h2><TriangleAlert size={18}/> Top KPAs — At Risk / Delayed</h2><div className="table-scroll"><table><thead><tr><th>KPA</th><th>Owner</th><th>Target</th><th>Actual</th><th>Ach.</th><th>Status</th></tr></thead><tbody>{data.top_risk?.map((row, index) => <tr key={`${row.kpa_code}-${index}`}><td><strong>{row.kpa_name}</strong><small>{row.kpa_code}</small></td><td>{row.employee_name}</td><td>{row.target ?? '—'}</td><td>{row.actual ?? '—'}</td><td>{row.achievement}%</td><td><span className={`hod-status ${row.status.toLowerCase().replace(' ','-')}`}>{row.status}</span></td></tr>)}{!data.top_risk?.length && <tr><td colSpan={6}>No at-risk or delayed KPAs this month.</td></tr>}</tbody></table></div></section>
        <section className="hod-panel hod-focus"><h2><Users size={18}/> Employee-wise Achievement — {period ? monthName(String(period.start_date)) : 'Selected month'}</h2><div className="hod-focus-grid">{data.focus?.map(item => <div key={item.name} className={item.achievement === null ? 'pending' : item.achievement >= 100 ? 'on-target' : item.achievement >= 80 ? 'at-risk' : 'delayed'}><span>{item.name}</span><strong>{item.achievement === null ? '—' : `${item.achievement}%`}</strong><small>{item.updated} of {item.kpas} KPAs updated</small></div>)}{!data.focus?.length && <p>No employees in this department.</p>}</div></section>
      </div>
    </>}
    {!data && !error && !reporting.cycleId && <Alert severity="info">Select a financial year to see department results.</Alert>}
  </div>;
}
