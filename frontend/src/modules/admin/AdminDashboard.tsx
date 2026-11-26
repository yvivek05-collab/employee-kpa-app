import { Alert, CircularProgress, MenuItem, TextField } from '@mui/material';
import { useQuery } from '@tanstack/react-query';
import { Activity, Bell, CheckCircle2, FileWarning, Network, Settings, Target, TriangleAlert, Users } from 'lucide-react';
import { ResponsiveContainer, BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, Legend, PieChart, Pie, Cell } from 'recharts';
import { get, errorMessage } from '../../api/client';
import { useReporting } from '../../context/ReportingContext';
import { monthName } from '../performance/KpaData';
import { seriesPrimary, seriesSecondary, statusColors } from '../../theme/chartColors';
import './admin-dashboard.css';

type Status = 'On Target' | 'At Risk' | 'Delayed' | 'Not Started';
type Data = { employees:number; kpas:number; departments:number; submitted:number; pending:number;
  statuses:Record<Status,number>; achievement:number|null;
  department_scores:{name:string;achievement:number|null;records:number}[];
  trend:{month:string;submission:number|null;achievement:number|null}[];
  focus:{department:string;kpa_name:string;employee_name:string;target:string|null;actual:string|null;achievement:number;status:Status}[];
  activities:{action:string;time:string}[]; };
const colors:Record<Status,string> = statusColors;
// Audit action codes (for example kpa.evidence_verified) shown as plain words.
const activityLabel = (action: string) => {
  const words = action.replace(/^(kpa|performance|security|structure|hierarchy|account|employee)\./, '').replace(/[._]/g, ' ');
  return words.charAt(0).toUpperCase() + words.slice(1);
};
export function AdminDashboard() {
  const reporting = useReporting();
  const cycle = reporting.cycles.find(item => item.id === reporting.cycleId);
  const {data,isLoading,error} = useQuery({queryKey:['admin-dashboard',reporting.params],queryFn:()=>get<Data>('/performance/workflow/admin/dashboard',reporting.params)});
  const statuses = data?.statuses || {'On Target':0,'At Risk':0,Delayed:0,'Not Started':0};
  const pie = (Object.keys(colors) as Status[]).map(name=>({name,value:statuses[name]})).filter(item=>item.value);
  return <div className="admin-dashboard">
    <header className="admin-dash-header"><div className="admin-dash-avatar"><Settings size={27}/></div><div><h1>Welcome, System Admin</h1><p>KPA System Administration &amp; Control</p></div><div className="admin-dash-filters"><TextField select size="small" label="Financial Year" value={reporting.cycleId} onChange={event=>reporting.setCycleId(event.target.value)}>{reporting.cycles.map(item=><MenuItem key={item.id} value={item.id}>{item.name}</MenuItem>)}</TextField><TextField select size="small" label="Month" value={reporting.periodId} onChange={event=>reporting.setPeriodId(event.target.value)}>{(cycle?.periods||[]).map(item=><MenuItem key={item.id} value={item.id}>{monthName(String(item.start_date))}</MenuItem>)}</TextField></div></header>
    {error && <Alert severity="error">{errorMessage(error)}</Alert>}{isLoading && <CircularProgress aria-label="Loading admin dashboard"/>}
    {data && <><section className="admin-dash-stats" aria-label="Organization summary"><div><Users/><span>Total Employees</span><strong>{data.employees}</strong></div><div><Target/><span>Total KPAs</span><strong>{data.kpas}</strong></div><div><Network/><span>Departments with staff</span><strong>{data.departments}</strong></div><div><CheckCircle2/><span>Submitted</span><strong>{data.submitted}</strong></div><div><TriangleAlert/><span>Pending</span><strong>{data.pending}</strong></div><div><FileWarning/><span>At Risk KPAs</span><strong>{statuses['At Risk']+statuses.Delayed}</strong></div><div><Activity/><span>Overall Achievement</span><strong>{data.achievement===null?'—':`${data.achievement}%`}</strong></div></section>
    <div className="admin-dash-grid"><section className="admin-dash-panel"><h2><Activity size={18}/> Organisation-wise KPA Achievement</h2><div className="admin-dash-chart">{data.department_scores.some(row=>row.achievement!==null)?<ResponsiveContainer width="100%" height="100%"><BarChart layout="vertical" data={data.department_scores.filter(row=>row.achievement!==null)} margin={{left:8,right:20}}><CartesianGrid strokeDasharray="3 3" horizontal={false}/><XAxis type="number" unit="%"/><YAxis type="category" dataKey="name" width={88}/><Tooltip formatter={value=>`${value}%`}/><Bar dataKey="achievement" name="Achievement" fill={seriesPrimary} radius={[0,2,2,0]} maxBarSize={28}/></BarChart></ResponsiveContainer>:<p>No measured department KPAs yet.</p>}</div></section>
    <section className="admin-dash-panel"><h2><Users size={18}/> KPA Status (All Departments)</h2><div className="admin-dash-pie">{pie.length?<ResponsiveContainer width="100%" height={180}><PieChart><Pie data={pie} dataKey="value" nameKey="name" innerRadius={50} outerRadius={74}>{pie.map(item=><Cell key={item.name} fill={colors[item.name]}/>)}</Pie><Tooltip/></PieChart></ResponsiveContainer>:<p>No monthly KPA statuses yet.</p>}<ul>{(Object.keys(colors) as Status[]).map(name=><li key={name}><i style={{background:colors[name]}}/>{name}<strong>{statuses[name]}</strong></li>)}</ul></div></section>
    <section className="admin-dash-panel"><h2><Activity size={18}/> Monthly Submission Trend</h2><div className="admin-dash-chart">{data.trend.length?<ResponsiveContainer width="100%" height="100%"><BarChart data={data.trend}><CartesianGrid strokeDasharray="3 3" vertical={false}/><XAxis dataKey="month" tickFormatter={value=>new Date(`${value}-01T00:00:00`).toLocaleDateString('en-IN',{month:'short'})}/><YAxis unit="%"/><Tooltip formatter={value=>`${value}%`}/><Legend iconSize={10} wrapperStyle={{fontSize:12}}/><Bar dataKey="submission" name="Employees submitted %" fill={seriesSecondary} radius={[2,2,0,0]} maxBarSize={36}/><Bar dataKey="achievement" name="KPA achievement %" fill={seriesPrimary} radius={[2,2,0,0]} maxBarSize={36}/></BarChart></ResponsiveContainer>:<p>No submissions yet.</p>}</div></section>
    <section className="admin-dash-panel admin-dash-focus"><h2><Bell size={18}/> Top Focus Areas / Exceptions</h2><div className="table-scroll"><table><thead><tr><th>Department</th><th>KPA / Focus Area</th><th>Owner</th><th>Target</th><th>Actual</th><th>Ach.</th><th>Status</th></tr></thead><tbody>{data.focus.map((row,index)=><tr key={index}><td>{row.department}</td><td>{row.kpa_name}</td><td>{row.employee_name}</td><td>{row.target??'—'}</td><td>{row.actual??'—'}</td><td>{row.achievement}%</td><td><span className={`admin-dash-status ${row.status.toLowerCase().replace(' ','-')}`}>{row.status}</span></td></tr>)}{!data.focus.length&&<tr><td colSpan={7}>No at-risk or delayed KPAs this month.</td></tr>}</tbody></table></div></section>
    <section className="admin-dash-panel"><h2><Activity size={18}/> Recent Admin Activities</h2><ul className="admin-dash-activities">{data.activities.map((item,index)=><li key={index}><span>{activityLabel(item.action)}</span><small>{new Date(item.time).toLocaleString('en-IN',{dateStyle:'medium',timeStyle:'short'})}</small></li>)}{!data.activities.length&&<li>No recent activity.</li>}</ul></section></div></>}
  </div>;
}
