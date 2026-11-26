import { useEffect, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Alert, Button, MenuItem, TextField } from '@mui/material';
import { api, errorMessage } from '../../api/client';
import { Lookup } from '../../components/ResourcePage';
import { useReporting } from '../../context/ReportingContext';
import { allRows } from '../performance/KpaData';

export function WeightageMaster() {
  const reporting = useReporting();
  const cache = useQueryClient();
  const [employee, setEmployee] = useState('');
  const [values, setValues] = useState<Record<string,string>>({});
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [saving, setSaving] = useState(false);
  const { data, error: loadError } = useQuery({
    queryKey: ['weightage-plans', employee, reporting.cycleId],
    enabled: !!employee && !!reporting.cycleId,
    queryFn: () => allRows('/performance/plans', { employee_id: employee, cycle_id: reporting.cycleId }),
  });
  const rows = data || [];
  useEffect(() => { setValues(Object.fromEntries(rows.map(row => [row.id, String(row.weightage ?? '')]))); }, [data]);
  const total = rows.reduce((sum, row) => sum + Number(values[row.id] || 0), 0);
  const save = async () => {
    setSaving(true); setError(''); setNotice('');
    try {
      await api.post('/performance/workflow/weightages', { employee_id: employee, cycle_id: reporting.cycleId,
        rows: rows.map(row => ({ plan_id: row.id, weightage: values[row.id] || '' })) });
      setNotice('Weightages saved. Total: 100%.');
      await cache.invalidateQueries({ queryKey: ['weightage-plans'] });
    } catch (cause) { setError(errorMessage(cause)); }
    finally { setSaving(false); }
  };
  return <div className="content-card">
    <div className="page-heading"><div><span className="eyebrow">KPA MASTER</span><h1>Weightage Master</h1><p>Set each employee’s KPA weightages for the selected financial year. The total must be 100%.</p></div></div>
    {(error || loadError) && <Alert severity="error">{error || errorMessage(loadError)}</Alert>}
    {notice && <Alert severity="success">{notice}</Alert>}
    <div className="enterprise-filters"><Lookup field={{key:'employee',label:'Employee',lookup:'/employees',required:true}} value={employee} onChange={setEmployee}/><TextField select label="Financial Year" value={reporting.cycleId} onChange={event => reporting.setCycleId(event.target.value)}>{reporting.cycles.map(cycle => <MenuItem key={cycle.id} value={cycle.id}>{cycle.name}</MenuItem>)}</TextField></div>
    {employee && <><div className="table-scroll"><table className="preview-table"><thead><tr><th>KPA Code</th><th>KPA</th><th>Role</th><th>Weightage (%)</th></tr></thead><tbody>{rows.map(row => <tr key={row.id}><td>{String(row.kpa_code)}</td><td>{String(row.kpa_name || row.kpa_description)}</td><td>{String(row.role_name || '—')}</td><td><TextField type="number" size="small" value={values[row.id] ?? ''} onChange={event => setValues(current => ({...current,[row.id]:event.target.value}))} inputProps={{min:0,max:100,step:0.01,'aria-label':`Weightage for ${row.kpa_code}`}} sx={{width:130}} /></td></tr>)}{!rows.length && <tr><td colSpan={4}>No KPAs assigned to this employee for the selected year.</td></tr>}</tbody></table></div><div className="kpa-save-footer"><strong style={{marginRight:16}}>Total: {total.toFixed(2)}%</strong><Button variant="contained" disabled={saving || !rows.length || Math.abs(total-100)>0.001} onClick={() => void save()}>{saving ? 'Saving…' : 'Save weightages'}</Button></div></>}
  </div>;
}
