import { useState } from 'react';
import { Alert, Autocomplete, Button, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, TextField } from '@mui/material';
import { Plus, Trash2 } from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import { api, get, errorMessage } from '../../api/client';
import type { Person } from './hierarchyState';
import { uid } from './uid';

type Employee = { id: string; employee_number: string; name: string; designation: string; designation_id: string | null; department_id: string | null; status: string };
type Directory = { employees: Employee[]; projects: {id:string;name:string;code:string}[] };
type Props = { structureId: string; onClose: () => void; onSaved: (id: string) => Promise<void> };
const person = (e: Employee, manager: string | null = null): Person => ({ employee_id: e.id, manager_id: manager, position: e.designation || 'Employee', department_id: e.department_id, designation_id: e.designation_id, node_id: null, project_ids: [], responsibilities: [] });
export function AddHierarchyLevel({ structureId, onClose, onSaved }: Props) {
  const directory = useQuery({ queryKey: ['hierarchy-directory'], queryFn: () => get<Directory>('/performance/structures/hierarchy-directory') });
  const [employee, setEmployee] = useState<Employee | null>(null), [officer, setOfficer] = useState<Employee | null>(null);
  const currentChart = useQuery({queryKey:['hierarchy-add-current',structureId],enabled:!!structureId,queryFn:()=>get<{people:Person[];version:number}>(`/performance/structures/${structureId}/hierarchy`)});
  const topPosition = !structureId || (currentChart.isSuccess && !currentChart.data.people.length);
  const [secondOfficer, setSecondOfficer] = useState<Employee|null>(null);
  const chartIds = new Set(currentChart.data?.people.map(p=>p.employee_id));
  const [projectIds,setProjectIds]=useState<string[]>([]), [remarks,setRemarks]=useState('');
  // kpa_ids are kept so existing KPA links survive an edit made in this dialog.
  const [bullets, setBullets] = useState<{ id: string; text: string; kpa_ids?: string[] }[]>([{ id: uid(), text: '' }]);
  const [reason, setReason] = useState(''), [busy, setBusy] = useState(false), [error, setError] = useState(''), [createdId, setCreatedId] = useState('');
  const choices = [...(directory.data?.employees || [])].filter(e => ['Active', 'Transferred'].includes(e.status)).sort((a, b) => a.name.localeCompare(b.name) || a.employee_number.localeCompare(b.employee_number));
  const label = (e: Employee) => `${e.name} - ${e.employee_number}`;
  async function save() {
    if (!employee) { setError('Select an employee from the search results.'); return; }
    const existingHead = currentChart.data?.people.some(p => p.employee_id === employee.id && !p.manager_id);
    if (!topPosition && !existingHead && !officer) { setError('Select at least one reporting officer.'); return; }
    const saveReason = reason.trim() || (topPosition ? 'Assign top position' : 'Assign employee reporting relationship');
    setBusy(true); setError('');
    try {
      let id = createdId || structureId;
      if (!id) {
        const now = new Date();
        const effective_from = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
        id = (await api.post('/performance/structures', { effective_from, reason: saveReason })).data.data.id;
        setCreatedId(id);
      }
      const current = await get<{ people: Person[]; version: number }>(`/performance/structures/${id}/hierarchy`);
      const people = current.people.map(p => ({ employee_id: p.employee_id, manager_id: p.manager_id, secondary_manager_id: p.secondary_manager_id, position: p.position, department_id: p.department_id, designation_id: p.designation_id, node_id: p.node_id, project_ids: p.project_ids, remarks:p.remarks, responsibilities: p.responsibilities }));
      const existing = people.find(p => p.employee_id === employee.id);
      if (!topPosition && officer && !people.some(p => p.employee_id === officer.id)) throw new Error('Select a reporting officer already in this chart.');
      if (!topPosition && !officer && !(existing && !existing.manager_id)) throw new Error('Select at least one reporting officer.');
      // The list shown in the dialog is the complete list: existing bullets were loaded
      // into it, so saving keeps, edits or removes exactly what the user sees.
      const entered = bullets.filter(b => b.text.trim()).map(b => ({ id: b.id, text: b.text.trim(), kpa_ids: b.kpa_ids || [] }));
      const isHead = !!existing && !existing.manager_id;
      const updated = { ...(existing || person(employee)), ...person(employee, topPosition || isHead ? null : officer!.id), secondary_manager_id: topPosition || isHead ? null : secondOfficer?.id || null, node_id: existing?.node_id || null, project_ids: projectIds, remarks: remarks.trim() || null, responsibilities: entered };
      if (existing) people.splice(people.indexOf(existing), 1, updated); else people.push(updated);
      await api.put(`/performance/structures/${id}/hierarchy`, { version: current.version, reason: saveReason, people });
      await onSaved(id);
    } catch (e) { setError(e instanceof Error && !('response' in e) ? e.message : errorMessage(e)); }
    finally { setBusy(false); }
  }
  return <Dialog open onClose={() => !busy && onClose()} fullWidth maxWidth="sm">
    <DialogTitle>{topPosition ? "Select Head Position" : "Add hierarchy level"}</DialogTitle>
    <DialogContent>
      <p>Search Employee Master by SAIL Personal Number or name. The reporting officer appears above the employee in the organisation chart.</p>
      {(error || directory.error) && <Alert severity="error">{error || errorMessage(directory.error)}</Alert>}
      {directory.data && !choices.length && <Alert severity="info">No active employees are available. Add employees and their designations in Employee Master first, then return here.</Alert>}
      <div style={{ display: 'grid', gap: 18, paddingTop: 12 }}>
        <Autocomplete options={choices} loading={directory.isLoading} getOptionLabel={label} value={employee} isOptionEqualToValue={(a,b) => a.id === b.id} onChange={(_, e) => { setEmployee(e); const old=currentChart.data?.people.find(p=>p.employee_id===e?.id); setProjectIds(old?.project_ids||[]); setRemarks(old?.remarks||''); const find=(id?:string|null)=>choices.find(c=>c.id===id)||null; setOfficer(old ? find(old.manager_id) : officer?.id === e?.id ? null : officer); setSecondOfficer(old ? find(old.secondary_manager_id) : secondOfficer?.id === e?.id ? null : secondOfficer); setBullets(old?.responsibilities.length ? old.responsibilities.map(r => ({ id: r.id, text: r.text, kpa_ids: r.kpa_ids })) : [{ id: uid(), text: '' }]); }} renderInput={params => <TextField {...params} required label={topPosition ? "Head Position · SAIL Personal Number / Name" : "Employee SAIL Personal Number / Name"}/>}/>
        <TextField label="Employee name (Employee Master)" value={employee?.name || ''} slotProps={{ input: { readOnly: true }, inputLabel: { shrink: true } }}/>
        <TextField label="Designation (Employee Master)" value={employee ? employee.designation || 'Not assigned in Employee Master' : ''} slotProps={{ input: { readOnly: true }, inputLabel: { shrink: true } }}/>
        {topPosition ? <Alert severity="info">Select the head first. Add employees below this head after saving.</Alert> : <>
        <Autocomplete options={choices.filter(e=>chartIds.has(e.id)&&e.id!==employee?.id&&e.id!==secondOfficer?.id)} getOptionLabel={label} value={officer} isOptionEqualToValue={(a,b)=>a.id===b.id} onChange={(_,e)=>setOfficer(e)} renderInput={params=><TextField {...params} label="Reporting officer 1 · SAIL Personal Number / Name" required helperText="Required. Select an officer already in this chart."/>}/>
        <Autocomplete options={choices.filter(e=>chartIds.has(e.id)&&e.id!==employee?.id&&e.id!==officer?.id)} getOptionLabel={label} value={secondOfficer} isOptionEqualToValue={(a,b)=>a.id===b.id} onChange={(_,e)=>setSecondOfficer(e)} renderInput={params=><TextField {...params} label="Reporting officer 2 · SAIL Personal Number / Name" helperText="Optional. Maximum two different reporting officers."/>}/>
        </>}
        <Autocomplete multiple options={directory.data?.projects||[]} getOptionLabel={p=>`${p.code} · ${p.name}`} value={(directory.data?.projects||[]).filter(p=>projectIds.includes(p.id))} isOptionEqualToValue={(a,b)=>a.id===b.id} onChange={(_,items)=>setProjectIds(items.map(p=>p.id))} renderInput={params=><TextField {...params} label="Projects (Project Master)" helperText="Select one or more projects."/>}/>
        <TextField label="Remarks / Area (optional)" multiline minRows={2} value={remarks} onChange={e=>setRemarks(e.target.value)} inputProps={{maxLength:2000}}/>
        <strong>Areas of Responsibility (optional)</strong>
        {currentChart.data?.people.some(p => p.employee_id === employee?.id) && <Alert severity="info">This employee is already in the chart. Their saved responsibilities are listed below: edit, remove or add, then save.</Alert>}
        {bullets.map((b, index) => <div key={b.id} style={{ display: 'flex', gap: 8 }}><TextField fullWidth multiline minRows={2} label={`Area of Responsibility ${index + 1}`} value={b.text} onChange={e => setBullets(old => old.map(x => x.id === b.id ? { ...x, text: e.target.value } : x))}/><IconButton aria-label={`Remove responsibility ${index + 1}`} onClick={() => setBullets(old => old.filter(x => x.id !== b.id))}><Trash2 size={17}/></IconButton></div>)}
        <Button startIcon={<Plus size={16}/>} onClick={() => setBullets(old => [...old, { id: uid(), text: '' }])}>Add responsibility</Button>
        <TextField label="Reason for saving this hierarchy level" helperText="Optional. A reason is recorded automatically if left blank." value={reason} onChange={e => setReason(e.target.value)}/>
        {!structureId && <Alert severity="info">Saving creates your first dated draft structure. Employee master records are reused.</Alert>}
      </div>
    </DialogContent>
    <DialogActions><Button disabled={busy} onClick={onClose}>Cancel</Button><Button variant="contained" disabled={busy || directory.isLoading || (!!structureId && !currentChart.isSuccess)} onClick={save}>{busy ? 'Saving…' : 'Save & show organisation chart'}</Button></DialogActions>
  </Dialog>;
}
