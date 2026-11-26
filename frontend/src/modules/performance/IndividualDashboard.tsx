import { Alert, CircularProgress, LinearProgress } from '@mui/material';
import { Link } from 'react-router-dom';
import { Activity, CheckCircle2, ClipboardList, Paperclip, Target, TriangleAlert, Upload } from 'lucide-react';
import { ResponsiveContainer, BarChart, Bar, XAxis, YAxis, Tooltip, CartesianGrid } from 'recharts';
import { useAuth } from '../../context/AuthContext';
import { useKpaData, monthName, sheetTarget } from './KpaData';
import { errorMessage } from '../../api/client';
import type { RecordRow } from '../../types';
import { seriesPrimary } from '../../theme/chartColors';
import './individual-dashboard.css';

function percentage(row: RecordRow) {
  const target = Number(row.target);
  const actual = Number(row.actual);
  return row.target != null && row.actual != null && Number.isFinite(target) && Number.isFinite(actual) && target > 0
    ? Math.max(0, Math.round(actual / target * 100)) : null;
}

export function IndividualDashboard() {
  const data = useKpaData();
  const auth = useAuth();
  const cycle = data.reporting.cycles.find(item => item.id === data.reporting.cycleId);
  const period = cycle?.periods?.find(item => item.id === data.reporting.periodId);
  const month = String(period?.start_date || '').slice(0, 7);
  const rows = data.rows.map(plan => ({ plan, monthly: data.records.get(`${plan.id}:${month}`) }));
  const scored = rows.map(({ monthly }) => monthly ? percentage(monthly) : null).filter((value): value is number => value !== null);
  const onTarget = scored.filter(value => value >= 100).length;
  const atRisk = scored.filter(value => value >= 80 && value < 100).length;
  const behind = scored.filter(value => value < 80).length;
  const withEvidence = rows.filter(({ monthly }) => Number(monthly?.evidence_count || 0) > 0).length;
  const achievement = scored.length ? Math.round(scored.reduce((sum, value) => sum + value, 0) / scored.length) : null;
  const trend = (cycle?.periods || []).map(item => {
    const key = String(item.start_date).slice(0, 7);
    const values = data.rows.map(plan => data.records.get(`${plan.id}:${key}`)).filter(Boolean).map(row => percentage(row!)).filter((value): value is number => value !== null);
    return { month: new Date(`${key}-01T00:00:00`).toLocaleDateString('en-IN', { month: 'short' }), value: values.length ? Math.round(values.reduce((sum, value) => sum + value, 0) / values.length) : null };
  }).filter(item => item.value !== null);
  const actions = rows.flatMap(({ plan, monthly }) => {
    if (!monthly) return [];
    if (plan.evidence_required && !Number(monthly.evidence_count) && monthly.actual != null) return [`Upload evidence for ${plan.kpa_code}`];
    if (monthly.actual == null) return [`Update actual for ${plan.kpa_code}`];
    return [];
  }).slice(0, 5);
  const recent = rows.filter(({ monthly }) => monthly?.actual != null).sort((a, b) => String(b.monthly?.updated_at || '').localeCompare(String(a.monthly?.updated_at || ''))).slice(0, 4);
  if (data.loading) return <CircularProgress aria-label="Loading dashboard" />;
  return <div className="individual-dashboard">
    {data.error && <Alert severity="error">{errorMessage(data.error)}</Alert>}
    <section className="individual-welcome">
      <div className="individual-avatar">{auth.user?.full_name?.split(' ').map(part => part[0]).slice(0, 2).join('') || 'U'}</div>
      <div><h1>Welcome, {auth.user?.full_name}</h1><p>{auth.user?.designation || 'Employee'} · Emp. ID: {auth.user?.employee_number || '—'}</p><small>{cycle?.name || 'Select a financial year'} · {period ? monthName(String(period.start_date)) : 'Select a reporting month'}</small></div>
    </section>
    <section className="individual-stats" aria-label="KPA summary">
      <div><Target /><span>Total KPAs</span><strong>{rows.length}</strong></div>
      <div><CheckCircle2 /><span>On Target</span><strong>{onTarget}</strong></div>
      <div><TriangleAlert /><span>At Risk</span><strong>{atRisk}</strong></div>
      <div><Activity /><span>Behind</span><strong>{behind}</strong></div>
      <div><Upload /><span>Evidence Uploaded</span><strong>{withEvidence} / {rows.length}</strong></div>
      <div className="individual-achievement"><span>Overall KPA Achievement</span><strong>{achievement === null ? '—' : `${achievement}%`}</strong><LinearProgress variant="determinate" value={Math.min(100, achievement || 0)} color="success" /></div>
    </section>
    <div className="individual-main-grid">
      {/* Two independent columns, so a short KPA table leaves no gap beside the charts. */}
      <div className="individual-column">
      <section className="individual-panel individual-kpa-panel"><h2><Target size={19}/> My KPAs — Current Month</h2><div className="table-scroll"><table><thead><tr><th>Sl.</th><th>KPA</th><th>UoM</th><th>Monthly Target</th><th>Actual</th><th>Achievement</th><th>Status</th><th>Evidence</th></tr></thead><tbody>
        {rows.map(({ plan, monthly }, index) => { const rate = monthly ? percentage(monthly) : null; return <tr key={plan.id}><td>{index + 1}</td><td><strong>{String(plan.kpa_name || plan.kpa_description)}</strong><small>{String(plan.kpa_code)}</small></td><td>{String(plan.unit_name || '—')}</td><td>{monthly?.target == null ? (sheetTarget(plan, month) ?? '—') : String(monthly.target)}</td><td>{monthly?.actual == null ? '—' : String(monthly.actual)}</td><td>{rate === null ? '—' : <><span>{rate}%</span><LinearProgress variant="determinate" color={rate >= 100 ? 'success' : rate >= 80 ? 'warning' : 'error'} value={Math.min(rate, 100)}/></>}</td><td><span className={`individual-status ${rate === null ? 'pending' : rate >= 100 ? 'on-target' : rate >= 80 ? 'at-risk' : 'behind'}`}>{rate === null ? 'Pending' : rate >= 100 ? 'On Target' : rate >= 80 ? 'At Risk' : 'Behind'}</span></td><td>{Number(monthly?.evidence_count || 0) ? <Paperclip size={17} aria-label="Evidence uploaded"/> : '—'}</td></tr>; })}
        {!rows.length && <tr><td colSpan={8}>No KPAs assigned for this financial year.</td></tr>}
      </tbody></table></div></section>
      <section className="individual-panel"><h2><Activity size={19}/> Recent Activities</h2>{recent.length ? <ul className="individual-list">{recent.map(({ plan, monthly }) => <li key={plan.id}>Actual updated: {String(plan.kpa_name || plan.kpa_code)} <small>{String(monthly?.updated_at || '').slice(0, 10)}</small></li>)}</ul> : <p className="muted">No recent KPA updates.</p>}</section>
      </div>
      <div className="individual-column">
      <section className="individual-panel"><h2><Activity size={19}/> Monthly Progress Trend</h2><div className="individual-chart">{trend.length ? <ResponsiveContainer width="100%" height="100%"><BarChart data={trend}><CartesianGrid strokeDasharray="3 3" vertical={false}/><XAxis dataKey="month"/><YAxis unit="%"/><Tooltip formatter={(value) => `${value}%`}/><Bar dataKey="value" fill={seriesPrimary} radius={[2,2,0,0]} maxBarSize={36}/></BarChart></ResponsiveContainer> : <p className="muted">Progress appears after targets and actuals are entered.</p>}</div></section>
      <section className="individual-panel"><h2><ClipboardList size={19}/> Action Items</h2>{actions.length ? <ul className="individual-list">{actions.map((action, index) => <li key={index}><Link to="/workspace/monthly-update">{action}</Link></li>)}</ul> : <p className="muted">No pending actions for this month.</p>}</section>
      </div>
    </div>
  </div>;
}
