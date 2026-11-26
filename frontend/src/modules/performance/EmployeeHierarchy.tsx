import { createPortal } from 'react-dom';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Alert, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, Menu, MenuItem, TextField, Tooltip, Autocomplete } from '@mui/material';
import { ChevronDown, ChevronRight, Plus, Pencil, MoreHorizontal, Undo2, Redo2, ZoomIn, ZoomOut, Maximize, X, GripVertical, Trash2, Users, Download, Upload, Save, Network, List } from 'lucide-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api, get, errorMessage } from '../../api/client';
import { download } from '../../api/download';
import { canMove, chartLayout, stage, undo, redo, type Person, type History } from './hierarchyState';
import { uid } from './uid';
import './hierarchy.css';
import './org-extras.css';
import { EmployeeProfileDrawer } from '../../components/EmployeeProfileDrawer';
import { EmployeeListView } from './EmployeeListView';

type Choice = { id: string; name: string; code?: string; employee_number?: string; department_id?: string | null; designation_id?: string | null; designation?: string; department?: string; status?: string };
type Unit = { id: string; name?: unknown; code?: unknown; parent_id?: unknown };
type Data = { people: Person[]; directory: { employees: Choice[]; departments: Choice[]; designations: Choice[]; projects: Choice[]; kpas: Choice[] }; version: number; can_edit: boolean };
type Props = { actionsHost?: HTMLElement | null; structureId: string; asOf: string; nodes: Unit[]; onAddUnit: () => void; onAddPosition: () => void; onDirty: (dirty: boolean) => void; onEditDraft?: () => void; editDraftLabel?: string; canRequestMove?: boolean };
type MoveForm = { employee: string; manager: string; area: string; date: string; reason: string };
const todayIso = () => new Date().toLocaleDateString('en-CA');
const emptyHistory: History = { past: [], present: [], future: [] };
const cleanPerson = (p: Person) => ({ employee_id: p.employee_id, manager_id: p.manager_id, secondary_manager_id: p.secondary_manager_id || null, remarks:p.remarks||null, node_id: p.node_id, department_id: p.department_id, designation_id: p.designation_id, position: p.position, project_ids: p.project_ids, responsibilities: p.responsibilities });

export function EmployeeHierarchy({ actionsHost, structureId, asOf, nodes, onAddUnit, onAddPosition, onDirty, onEditDraft, editDraftLabel, canRequestMove = false }: Props) {
  const [profileId, setProfileId] = useState<string | null>(null), [view, setView] = useState<'chart' | 'list'>('chart');
  const [moveForm, setMoveForm] = useState<MoveForm | null>(null), [moveBusy, setMoveBusy] = useState(false), [moveError, setMoveError] = useState('');
  const cache = useQueryClient();
  const [fullscreen, setFullscreen] = useState(false), [fitRequest, setFitRequest] = useState(0);
  const query = useQuery({ queryKey: ['employee-hierarchy', structureId, asOf], queryFn: () => get<Data>(`/performance/structures/${structureId}/hierarchy`, { as_of: asOf || undefined }) });
  const [history, setHistory] = useState<History>(emptyHistory), [editing, setEditing] = useState(false), [baseVersion, setBaseVersion] = useState(0);
  const [selected, setSelected] = useState<string | null>(null), [detail, setDetail] = useState<Person | null>(null), [add, setAdd] = useState<Person | null>(null);
  const [search, setSearch] = useState(''), [department, setDepartment] = useState(''), [designation, setDesignation] = useState(''), [project, setProject] = useState(''), [unit, setUnit] = useState('');
  const [collapsed, setCollapsed] = useState(new Set<string>()), [zoom, setZoom] = useState(1), [dragging, setDragging] = useState<string | null>(null), [drop, setDrop] = useState<string | null>(null);
  const [remove, setRemove] = useState<string | null>(null), [replacement, setReplacement] = useState('');
  const [saving, setSaving] = useState(false), [saveDialog, setSaveDialog] = useState(false), [reason, setReason] = useState(''), [error, setError] = useState(''), [notice, setNotice] = useState('');
  const [menu, setMenu] = useState<{ element: HTMLElement; id: string } | null>(null), [exportAnchor, setExportAnchor] = useState<HTMLElement | null>(null), [importData, setImportData] = useState<{ people: Person[]; updated: number; responsibilities: number; version: number } | null>(null);
  const viewport = useRef<HTMLDivElement>(null), fileInput = useRef<HTMLInputElement>(null), pan = useRef<{ x: number; y: number; left: number; top: number } | null>(null);
  const [levelAction, setLevelAction] = useState<'expand' | 'collapse' | null>(null);
  const [targetLevel, setTargetLevel] = useState('all');
  const directory = query.data?.directory;
  const people = history.present;
  const dirty = editing && JSON.stringify(people.map(cleanPerson)) !== JSON.stringify((query.data?.people || []).map(cleanPerson));
  useEffect(() => { onDirty(dirty); }, [dirty, onDirty]);
  useEffect(() => {
    if (query.data && !editing) { setHistory({ past: [], present: query.data.people, future: [] }); setBaseVersion(query.data.version); }
  }, [query.data, editing]);
  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => { if (dirty) { event.preventDefault(); event.returnValue = ''; } };
    window.addEventListener('beforeunload', warn); return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);
  useEffect(() => { if (selected) setDetail(structuredClone(people.find(p => p.employee_id === selected) || null)); }, [selected, people]);
  const employeeMap = useMemo(() => new Map((directory?.employees || []).map(e => [e.id, e])), [directory]);
  const personMap = useMemo(() => new Map(people.map(p => [p.employee_id, p])), [people]);
  const levels = useMemo(() => {
    const result = new Map<string, number>();
    for (const person of people) {
      let depth = 1, manager = person.manager_id;
      const seen = new Set([person.employee_id]);
      while (manager && personMap.has(manager) && !seen.has(manager)) {
        seen.add(manager); depth++; manager = personMap.get(manager)!.manager_id;
      }
      result.set(person.employee_id, depth);
    }
    return result;
  }, [people, personMap]);
  const maxLevel = Math.max(1, ...levels.values());
  function applyLevel() {
    const depth = targetLevel === 'all' ? (levelAction === 'expand' ? maxLevel : 1) : Number(targetLevel);
    setSearch(''); setDepartment(''); setDesignation(''); setProject(''); setUnit('');
    setCollapsed(new Set(people.filter(p => (levels.get(p.employee_id) || 1) >= depth).map(p => p.employee_id)));
    setLevelAction(null); setFitRequest(n => n + 1);
  }
  const label = (id: string | null) => id ? employeeMap.get(id)?.name || personMap.get(id)?.name || 'Restricted employee' : 'Top level';
  const named = (kind: 'departments' | 'designations' | 'projects', id: string | null) => directory?.[kind].find(d => d.id === id)?.name || '';
  const unitIds = useMemo(() => {
    const ids = new Set<string>();
    if (unit) { ids.add(unit); let changed = true; while (changed) { changed = false; nodes.forEach(n => { if (ids.has(String(n.parent_id)) && !ids.has(n.id)) { ids.add(n.id); changed = true; } }); } }
    return ids;
  }, [unit, nodes]);
  const filtered = useMemo(() => {
    const matching = new Set(people.filter(p => (!department || p.department_id === department) && (!designation || p.designation_id === designation) && (!project || p.project_ids.includes(project)) && (!unit || unitIds.has(p.node_id || '')) && (!search || `${label(p.employee_id)} ${employeeMap.get(p.employee_id)?.employee_number || ''} ${p.position}`.toLowerCase().includes(search.toLowerCase()))).map(p => p.employee_id));
    const visible = new Set(matching);
    for (const id of matching) { let manager = personMap.get(id)?.manager_id; const seen = new Set<string>(); while (manager && !seen.has(manager)) { seen.add(manager); visible.add(manager); manager = personMap.get(manager)?.manager_id; } }
    return { people: people.filter(p => visible.has(p.employee_id)), matching };
  }, [people, department, designation, project, unit, unitIds, search, employeeMap, personMap]);
  const hasFilter = !!(search || department || designation || project || unit);
  const layout = useMemo(() => chartLayout(filtered.people, hasFilter ? new Set() : collapsed), [filtered.people, hasFilter, collapsed]);
  function commit(next: Person[]) { setHistory(h => stage(h, next)); setNotice('Changes staged locally. Save Structure to persist.'); setError(''); }
  function begin() { setEditing(true); setBaseVersion(query.data!.version); setNotice('Edit mode: changes are staged until you save.'); }
  function toggle(id: string) { setCollapsed(old => { const next = new Set(old); next.has(id) ? next.delete(id) : next.add(id); return next; }); }
  function fit() { if (viewport.current) { setZoom(Math.max(.001, Math.min(1.3, (viewport.current.clientWidth - 25) / layout.width, (viewport.current.clientHeight - 25) / layout.height))); viewport.current.scrollTo(0, 0); } }
  function showComplete() {
    setSearch(''); setDepartment(''); setDesignation(''); setProject(''); setUnit('');
    setCollapsed(new Set()); setSelected(null); setFitRequest(n => n + 1);
  }
  useEffect(() => {
    if (!fitRequest) return;
    const frame = requestAnimationFrame(fit);
    return () => cancelAnimationFrame(frame);
  }, [fitRequest, fullscreen, layout.width, layout.height]);
  useEffect(() => {
    if (!fullscreen) return;
    const previous = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const escape = (event: KeyboardEvent) => { if (event.key === 'Escape') setFullscreen(false); };
    const resize = () => setFitRequest(n => n + 1);
    window.addEventListener('keydown', escape); window.addEventListener('resize', resize);
    return () => { document.body.style.overflow = previous; window.removeEventListener('keydown', escape); window.removeEventListener('resize', resize); };
  }, [fullscreen]);
  function newPerson(manager: string | null = null) { setAdd({ employee_id: '', manager_id: manager, node_id: null, department_id: null, designation_id: null, position: '', project_ids: [], responsibilities: [] }); }
  // Dropping a card under another employee never changes the chart at once: it opens the
  // reporting-change form (new reporting officer, area of responsibility, effective date, reason).
  function requestMove(employee: string, manager: string | null) {
    if (!manager || !personMap.get(employee)?.manager_id) { setError('The head position is selected when creating the chart.'); return; }
    if (employee === manager) { setError('An employee cannot report to themselves.'); return; }
    if (!canMove(people, employee, manager)) { setError('An employee cannot be placed under themselves or anyone who reports to them (circular reporting).'); return; }
    if (personMap.get(employee)?.manager_id === manager) return;
    setMoveError(''); setMoveForm({ employee, manager, area: '', date: todayIso(), reason: '' });
  }
  const movable = editing || (canRequestMove && !asOf);
  async function submitMove() {
    if (!moveForm) return;
    if (!canMove(people, moveForm.employee, moveForm.manager)) { setMoveError('This would create a circular reporting relationship.'); return; }
    if (editing) {
      // Edit mode: stage it with the other chart changes (saved with Save Structure).
      commit(people.map(p => p.employee_id === moveForm.employee ? { ...p, manager_id: moveForm.manager, secondary_manager_id: p.secondary_manager_id === moveForm.manager ? null : p.secondary_manager_id, responsibilities: [...p.responsibilities, { id: uid(), text: moveForm.area.trim(), kpa_ids: [] }] } : p));
      setMoveForm(null); return;
    }
    setMoveBusy(true); setMoveError('');
    try {
      await api.put(`/performance/structures/reporting/${moveForm.employee}`, { manager_id: moveForm.manager, reason: moveForm.reason.trim(), area_of_responsibility: moveForm.area.trim(), effective_date: moveForm.date, source: 'chart_drag', keep_secondary: true });
      setNotice(`${label(moveForm.employee)} now reports to ${label(moveForm.manager)} in the draft organisation structure. The change and its audit trail are saved; it takes effect when the draft version is approved and published.`);
      setMoveForm(null);
      await cache.invalidateQueries();
    } catch (e) { setMoveError(errorMessage(e)); } finally { setMoveBusy(false); }
  }
  function applyPerson(p: Person, isNew = false) {
    if ((isNew || personMap.get(p.employee_id)?.manager_id) && !p.manager_id) { setError('Every employee below the head needs a reporting officer.'); return; }
    if (!p.employee_id || !p.position.trim()) { setError('Choose an employee and enter a position.'); return; }
    if (!canMove([...people.filter(x => x.employee_id !== p.employee_id), p], p.employee_id, p.manager_id)) { setError('This reporting relationship would create a cycle.'); return; }
    if (p.responsibilities.some(r => !r.text.trim())) { setError('Every responsibility needs text.'); return; }
    commit(isNew ? [...people, p] : people.map(x => x.employee_id === p.employee_id ? p : x));
    setAdd(null); setSelected(p.employee_id);
  }
  async function save() {
    setSaving(true); setError('');
    try { await api.put(`/performance/structures/${structureId}/hierarchy`, { version: baseVersion, reason, people: people.map(cleanPerson) }); setEditing(false); setSaveDialog(false); setReason(''); setNotice('Structure and responsibilities saved. Publish the version through the existing approval workflow when ready.'); await cache.invalidateQueries(); }
    catch (e) { setError(errorMessage(e)); }
    finally { setSaving(false); }
  }
  async function upload(file: File) {
    setSaving(true); setError('');
    try { if (file.size > 2 * 1024 * 1024) { setError('Choose an Excel workbook smaller than 2 MB.'); return; } const result = await api.post(`/performance/structures/${structureId}/hierarchy/import`, file, { headers: { 'Content-Type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' } }); setImportData(result.data.data); }
    catch (e) { setError(errorMessage(e)); }
    finally { setSaving(false); if (fileInput.current) fileInput.current.value = ''; }
  }
  function fields(p: Person, set: (value: Person) => void, adding = false) {
    return <div className="hierarchy-edit-fields">
      {adding && <Autocomplete options={(directory?.employees || []).filter(e => !personMap.has(e.id) && ['Active', 'Transferred'].includes(e.status || 'Active'))} getOptionLabel={e => `${e.name} · ${e.employee_number}`} value={employeeMap.get(p.employee_id) || null} onChange={(_, e) => set({ ...p, employee_id: e?.id || '', department_id: e?.department_id || null, designation_id: e?.designation_id || null, position: e?.designation || '' })} renderInput={params => <TextField {...params} label="Existing employee · SAIL Personal Number" required/>}/>}
      <TextField label="Remarks / Area (optional)" multiline minRows={2} value={p.remarks||''} onChange={e=>set({...p,remarks:e.target.value})} inputProps={{maxLength:2000}}/>
      <TextField label="Designation (Employee Master)" value={employeeMap.get(p.employee_id)?.designation || p.position} InputProps={{readOnly:true}} helperText="Update designations in Employee Master."/>
      <TextField disabled={personMap.has(p.employee_id) && !personMap.get(p.employee_id)?.manager_id} required select label="Reporting officer 1" value={p.manager_id || ''} onChange={e => set({ ...p, manager_id: e.target.value || null })}>{!personMap.get(p.employee_id)?.manager_id && personMap.has(p.employee_id) && <MenuItem value="">Head Position</MenuItem>}{people.filter(x => x.employee_id !== p.employee_id && canMove(people, p.employee_id, x.employee_id)).map(x => <MenuItem key={x.employee_id} value={x.employee_id}>{label(x.employee_id)}</MenuItem>)}</TextField>
      {(p.manager_id || adding) && <TextField select label="Reporting officer 2 (optional)" value={p.secondary_manager_id || ''} onChange={e=>set({...p,secondary_manager_id:e.target.value||null})}><MenuItem value="">None</MenuItem>{people.filter(x=>x.employee_id!==p.employee_id&&x.employee_id!==p.manager_id&&canMove(people,p.employee_id,x.employee_id)).map(x=><MenuItem key={x.employee_id} value={x.employee_id}>{label(x.employee_id)}</MenuItem>)}</TextField>}
      {(['departments'] as const).map(kind => { const key = 'department_id'; return <TextField key={kind} select label={kind === 'departments' ? 'Department' : 'Designation'} value={p[key] || ''} onChange={e => set({ ...p, [key]: e.target.value || null })}><MenuItem value="">Not assigned</MenuItem>{directory?.[kind].map(c => <MenuItem key={c.id} value={c.id}>{c.name}</MenuItem>)}</TextField>; })}
      <TextField select label="Organisation / unit" value={p.node_id || ''} onChange={e => set({ ...p, node_id: e.target.value || null })}><MenuItem value="">Not assigned</MenuItem>{nodes.map(n => <MenuItem key={n.id} value={n.id}>{String(n.name)}</MenuItem>)}</TextField>
      <Autocomplete multiple options={directory?.projects || []} getOptionLabel={p => p.name} value={(directory?.projects || []).filter(x => p.project_ids.includes(x.id))} onChange={(_, values) => set({ ...p, project_ids: values.map(x => x.id) })} renderInput={params => <TextField {...params} label="Assigned projects (this structure version)"/>}/>
    </div>;
  }
  const actions = (
    <div className="hierarchy-actions">
      <Button disabled={dirty} onClick={e => setExportAnchor(e.currentTarget)} startIcon={<Download size={16}/>}>Download Structure</Button>
      {query.data?.can_edit && <>{!editing ? <Button variant="contained" onClick={begin} startIcon={<Pencil size={16}/>}>Edit Structure</Button> : <><Button disabled={saving} onClick={() => newPerson()} startIcon={<Plus size={16}/>}>Add Employee / Position</Button><Button disabled={dirty || saving} onClick={onAddUnit} startIcon={<Plus size={16}/>}>Add Department / Unit</Button><Button disabled={!dirty || saving} variant="contained" onClick={() => setSaveDialog(true)} startIcon={<Save size={16}/>}>Save Structure</Button><Button disabled={saving} onClick={() => { setEditing(false); setSelected(null); setNotice('Local changes discarded.'); }}>Cancel editing</Button></>}
        <Tooltip title="Undo staged change"><span><IconButton aria-label="Undo" disabled={!editing || !history.past.length || saving} onClick={() => setHistory(undo)}><Undo2 size={18}/></IconButton></span></Tooltip><Tooltip title="Redo staged change"><span><IconButton aria-label="Redo" disabled={!editing || !history.future.length || saving} onClick={() => setHistory(redo)}><Redo2 size={18}/></IconButton></span></Tooltip>
      </>}
      <Button onClick={() => { setTargetLevel('all'); setLevelAction('expand'); }}>Expand All</Button><Button onClick={() => { setTargetLevel('all'); setLevelAction('collapse'); }}>Collapse All</Button>
      {query.data?.can_edit && <><Button disabled={!editing || dirty || saving} onClick={() => fileInput.current?.click()} startIcon={<Upload size={16}/>}>Upload Structure</Button><Button disabled={saving} onClick={() => download(`/performance/structures/${structureId}/hierarchy/template`, 'hierarchy-template.xlsx').catch(e => setError(errorMessage(e)))}>Excel template</Button><input hidden ref={fileInput} type="file" accept=".xlsx" onChange={e => { const file = e.target.files?.[0]; if (file) void upload(file); }}/></>}
    </div>
  );
  if (query.isLoading) return <p>Loading employee hierarchy…</p>;
  if (query.error) return <Alert severity="error">{errorMessage(query.error)}</Alert>;
  return <section className={`employee-hierarchy${fullscreen ? " hierarchy-fullscreen" : ""}`}>
    {actionsHost && !fullscreen ? createPortal(actions, actionsHost) : actions}
    {error && <Alert severity="error" onClose={() => setError('')}>{error}</Alert>}{notice && <Alert severity="info" onClose={() => setNotice('')}>{notice}</Alert>}
    {!query.data?.can_edit && <p className="hierarchy-readonly">Read-only structure. Administrators edit a dated draft; published versions remain unchanged.{onEditDraft && <> <Button size="small" variant="outlined" startIcon={<Pencil size={14}/>} onClick={onEditDraft}>{editDraftLabel || 'Edit in a draft copy'}</Button></>}</p>}
    <div className="hierarchy-view-switch" role="tablist" aria-label="Organisation view">
      <button type="button" role="tab" aria-selected={view === 'chart'} className={view === 'chart' ? 'active' : ''} onClick={() => setView('chart')}><Network size={15}/> Organisation Chart View</button>
      <button type="button" role="tab" aria-selected={view === 'list'} className={view === 'list' ? 'active' : ''} disabled={editing && dirty} title={editing && dirty ? 'Save or cancel chart changes first' : undefined} onClick={() => setView('list')}><List size={15}/> Complete Employee List View</button>
    </div>
    {view === 'list' ? <EmployeeListView people={people} employees={directory?.employees || []} departments={directory?.departments || []} label={label} onOpen={setProfileId}/> :
    <div className={`hierarchy-workspace ${selected ? 'with-details' : ''}`}>
      <div className="hierarchy-centre"><div className="hierarchy-chart-toolbar"><span><strong className="chart-title">Organisation Chart</strong>{people.length} employees · {editing ? dirty ? 'Unsaved changes' : 'Editing draft' : 'View mode'}</span><Tooltip title="Zoom out"><IconButton aria-label="Zoom out" onClick={() => setZoom(z => Math.max(.001, z / 1.2))}><ZoomOut size={18}/></IconButton></Tooltip><span>{Math.round(zoom * 100)}%</span><Tooltip title="Zoom in"><IconButton aria-label="Zoom in" onClick={() => setZoom(z => Math.min(3, z * 1.2))}><ZoomIn size={18}/></IconButton></Tooltip><Button size="small" onClick={fit} startIcon={<Maximize size={16}/>}>Fit to screen</Button><Button size="small" onClick={showComplete}>Show complete chart</Button>{fullscreen && editing && dirty && <Button size="small" variant="contained" disabled={saving} onClick={() => setSaveDialog(true)} startIcon={<Save size={16}/>}>Save Structure</Button>}<Button size="small" onClick={() => { setFullscreen(v => !v); showComplete(); }} startIcon={fullscreen ? <X size={16}/> : <Maximize size={16}/>}>{fullscreen ? 'Exit full screen' : 'Full screen'}</Button></div>
        {editing && <div className="hierarchy-root-drop" onDragOver={e => { if (dragging) e.preventDefault(); }} onDrop={e => { e.preventDefault(); if (dragging) requestMove(dragging, null); setDragging(null); }}>Drop here to make an employee top level</div>}
        <div className="hierarchy-viewport" ref={viewport} onPointerDown={e => { if ((e.target as HTMLElement).closest('.person-card,button,input') || e.button !== 0) return; pan.current = { x: e.clientX, y: e.clientY, left: e.currentTarget.scrollLeft, top: e.currentTarget.scrollTop }; e.currentTarget.setPointerCapture(e.pointerId); }} onPointerMove={e => { if (pan.current) { e.currentTarget.scrollLeft = pan.current.left - e.clientX + pan.current.x; e.currentTarget.scrollTop = pan.current.top - e.clientY + pan.current.y; } }} onPointerUp={() => { pan.current = null; }} onPointerCancel={() => { pan.current = null; }}>
          {!people.length ? <div className="hierarchy-empty"><Users size={38}/><h3>Build your reporting hierarchy</h3><p>Add existing employees and connect their reporting relationships. Employee master records stay intact.</p>{editing && <Button onClick={() => newPerson()} variant="contained">Add first employee</Button>}</div> : !filtered.people.length ? <div className="hierarchy-empty">No employees match these filters.</div> : <div style={{ width: layout.width * zoom, height: layout.height * zoom }}><div className="hierarchy-canvas" style={{ width: layout.width, height: layout.height, transform: `scale(${zoom})` }}>
            <svg aria-hidden="true" width={layout.width} height={layout.height}>{filtered.people.map(p => { const a = layout.points.get(p.employee_id), b = layout.points.get(p.manager_id || ''); return a && b ? <path key={p.employee_id} d={`M${b.x + 95},${b.y + 136} V${a.y - 15} H${a.x + 95} V${a.y}`} fill="none" stroke="#8f9bab" strokeWidth="1.5"/> : null; })}</svg>
            {filtered.people.map(p => { const point = layout.points.get(p.employee_id); if (!point) return null; const reports = people.filter(c => c.manager_id === p.employee_id).length; const valid = dragging && canMove(people, dragging, p.employee_id); return <article key={p.employee_id} style={{ left: point.x, top: point.y }} data-level={levels.get(p.employee_id) || 1} className={`person-card hierarchy-tone-${((levels.get(p.employee_id) || 1) - 1) % 6} ${selected === p.employee_id ? 'selected' : ''} ${drop === p.employee_id && valid ? 'drop-target' : ''} ${hasFilter && !filtered.matching.has(p.employee_id) ? 'ancestor' : ''}`} draggable={movable && !saving && !moveBusy} onDragStart={e => { setDragging(p.employee_id); e.dataTransfer.setData('text/plain', p.employee_id); e.dataTransfer.effectAllowed = 'move'; }} onDragEnd={() => { setDragging(null); setDrop(null); }} onDragOver={e => { if (movable && valid) { e.preventDefault(); setDrop(p.employee_id); } }} onDragLeave={() => setDrop(null)} onDrop={e => { e.preventDefault(); if (movable && dragging && valid) requestMove(dragging, p.employee_id); setDragging(null); setDrop(null); }}>
              <button className="person-main" onClick={() => editing ? setSelected(p.employee_id) : setProfileId(p.employee_id)} aria-label={`View ${label(p.employee_id)}`}><span className="person-avatar">{label(p.employee_id).split(' ').slice(0, 2).map(s => s[0]).join('')}</span><span><strong>{label(p.employee_id)}</strong><small>{named('designations', p.designation_id) || p.position}</small></span></button><div className="person-meta"><span>SAIL {employeeMap.get(p.employee_id)?.employee_number || p.employee_number}</span><span>{named('departments', p.department_id) || nodes.find(n => n.id === p.node_id)?.name as string || 'Department not assigned'}</span><span title={p.project_ids.map(id => named('projects', id)).join(', ')}>{p.project_ids.length ? named('projects', p.project_ids[0]) + (p.project_ids.length > 1 ? ` +${p.project_ids.length - 1}` : '') : 'No project assigned'}</span>{p.secondary_manager_id && <span className="person-ro2" title={`Reporting officer 2: ${label(p.secondary_manager_id)}`}>RO-2: {label(p.secondary_manager_id)}</span>}</div><div className="person-footer"><button title={collapsed.has(p.employee_id) ? 'Expand branch' : 'Collapse branch'} disabled={!reports} onClick={() => toggle(p.employee_id)}>{collapsed.has(p.employee_id) ? <ChevronRight size={14}/> : <ChevronDown size={14}/>} {reports} direct reports</button>{editing && <><button title="Edit employee / responsibilities" onClick={() => setSelected(p.employee_id)}><Pencil size={13}/></button><button title="Add subordinate" onClick={() => newPerson(p.employee_id)}><Plus size={15}/></button><button title="More options" onClick={e => setMenu({ element: e.currentTarget, id: p.employee_id })}><MoreHorizontal size={16}/></button></>}</div></article>; })}
          </div></div>}
        </div><div className="hierarchy-level-legend" aria-label="Hierarchy level colours">{Array.from({ length: maxLevel }, (_, i) => <span key={i} className={`hierarchy-tone-${i % 6}`}><i aria-hidden="true"/>Level {i + 1}</span>)}</div><div className="hierarchy-chart-hint">Lines show reporting officer 1 · RO-2 on a card names reporting officer 2 · Drag empty space to pan · Click a card to open the employee profile{movable ? ' · Drag a card onto its new reporting officer to change reporting' : ''}</div>
      </div>
      {detail && selected && <aside className="hierarchy-detail"><div className="detail-heading"><div><span>SELECTED EMPLOYEE</span><div className="detail-avatar">{label(selected).split(' ').slice(0,2).map(s => s[0]).join('')}</div><h3>{label(selected)}</h3><p>SAIL Personal No. {employeeMap.get(selected)?.employee_number}</p></div><IconButton aria-label="Close employee details" onClick={() => setSelected(null)}><X size={18}/></IconButton></div>{editing ? fields(detail, setDetail) : <dl><dt>Designation</dt><dd>{named('designations', detail.designation_id) || detail.position}</dd><dt>Designation changed (IST)</dt><dd>{detail.designation_changed_at ? new Date(detail.designation_changed_at).toLocaleString('en-IN',{timeZone:'Asia/Kolkata',dateStyle:'medium',timeStyle:'medium'}) : '—'}</dd><dt>Department / unit</dt><dd>{named('departments', detail.department_id) || nodes.find(n => n.id === detail.node_id)?.name as string || 'Not assigned'}</dd><dt>Reporting manager</dt><dd>{detail.manager_name || label(detail.manager_id)}</dd><dt>Reporting officer 2</dt><dd>{detail.secondary_manager_id ? label(detail.secondary_manager_id) : 'None'}</dd><dt>Remarks / Area</dt><dd>{detail.remarks || 'None'}</dd><dt>Assigned projects</dt><dd>{detail.project_ids.map(id => named('projects', id)).join(', ') || 'None'}</dd></dl>}
        <div className="aor-heading"><h4>Areas of Responsibility</h4><Chip size="small" label={detail.responsibilities.length}/></div><p className="aor-help">Each bullet is stored separately. KPA links do not duplicate plans or change monthly actuals.</p>
        <ol className="aor-list">{detail.responsibilities.map((a, i) => <li key={a.id} draggable={editing} onDragStart={e => { e.stopPropagation(); e.dataTransfer.setData('application/aor', a.id); }} onDragOver={e => { if (editing && e.dataTransfer.types.includes('application/aor')) e.preventDefault(); }} onDrop={e => { if (!editing) return; e.preventDefault(); const id = e.dataTransfer.getData('application/aor'); const from = detail.responsibilities.findIndex(r => r.id === id); if (from < 0 || from === i) return; const next = [...detail.responsibilities]; const item = next.splice(from, 1)[0]; next.splice(i, 0, item); setDetail({ ...detail, responsibilities: next }); }}><div className="aor-bullet"><span>{editing ? <GripVertical size={15}/> : '•'}</span>{editing ? <TextField multiline minRows={2} size="small" label={`Responsibility ${i + 1}`} value={a.text} onChange={e => setDetail({ ...detail, responsibilities: detail.responsibilities.map(r => r.id === a.id ? { ...r, text: e.target.value } : r) })}/> : <p>{a.text}</p>}{editing && <IconButton aria-label={`Delete responsibility ${i + 1}`} onClick={() => setDetail({ ...detail, responsibilities: detail.responsibilities.filter(r => r.id !== a.id) })}><Trash2 size={14}/></IconButton>}</div>{editing ? <><Autocomplete multiple size="small" options={directory?.kpas || []} getOptionLabel={k => `${k.code} · ${k.name}`} value={(directory?.kpas || []).filter(k => a.kpa_ids.includes(k.id))} onChange={(_, values) => setDetail({ ...detail, responsibilities: detail.responsibilities.map(r => r.id === a.id ? { ...r, kpa_ids: values.map(k => k.id) } : r) })} renderInput={params => <TextField {...params} label="Link to KPA (optional)"/>}/><div className="aor-reorder"><Button size="small" disabled={i === 0} onClick={() => { const next = [...detail.responsibilities]; [next[i - 1], next[i]] = [next[i], next[i - 1]]; setDetail({ ...detail, responsibilities: next }); }}>Move up</Button><Button size="small" disabled={i === detail.responsibilities.length - 1} onClick={() => { const next = [...detail.responsibilities]; [next[i + 1], next[i]] = [next[i], next[i + 1]]; setDetail({ ...detail, responsibilities: next }); }}>Move down</Button></div></> : a.kpa_ids.map(id => <Chip size="small" key={id} label={directory?.kpas.find(k => k.id === id)?.name || 'Linked KPA'}/>)}</li>)}</ol>
        {!detail.responsibilities.length && <p className="muted">No responsibilities defined.</p>}{editing && <><Button startIcon={<Plus size={16}/>} onClick={() => setDetail({ ...detail, responsibilities: [...detail.responsibilities, { id: uid(), text: '', kpa_ids: [] }] })}>Add Responsibility</Button><div className="aor-save"><Button onClick={() => setDetail(structuredClone(personMap.get(selected)!))}>Cancel changes</Button><Button variant="contained" onClick={() => applyPerson(detail)}>Save responsibilities</Button></div><p className="aor-help">Applies to the local draft. Confirm Save Structure to persist all changes.</p></>}
      </aside>}
    </div>}
    <Menu anchorEl={menu?.element} open={!!menu} onClose={() => setMenu(null)}><MenuItem onClick={() => { if (menu) requestMove(menu.id, null); setMenu(null); }}>Move to top level</MenuItem><MenuItem onClick={() => { setRemove(menu!.id); setReplacement(''); setMenu(null); }}>Remove from hierarchy</MenuItem></Menu>
      <Dialog open={!!levelAction} onClose={() => setLevelAction(null)} fullWidth maxWidth="xs">
        <DialogTitle>{levelAction === 'expand' ? 'Expand hierarchy' : 'Collapse hierarchy'}</DialogTitle>
        <DialogContent><p>Select the deepest level to display. Level 1 is the head position. Deeper levels will be hidden; filters will be cleared.</p>
          <TextField fullWidth select label="Display through level" value={targetLevel} onChange={e => setTargetLevel(e.target.value)}>
            <MenuItem value="all">{levelAction === 'expand' ? 'All levels' : 'Head only (collapse all)'}</MenuItem>
            {Array.from({length:maxLevel}, (_, i) => <MenuItem key={i+1} value={String(i+1)}>Level {i+1}{i === 0 ? ' · Head position' : ''}</MenuItem>)}
          </TextField>
        </DialogContent><DialogActions><Button onClick={() => setLevelAction(null)}>Cancel</Button><Button variant="contained" onClick={applyLevel}>Apply</Button></DialogActions>
      </Dialog>
    <Menu anchorEl={exportAnchor} open={!!exportAnchor} onClose={() => setExportAnchor(null)}>{['xlsx', 'pdf', 'docx', 'pptx', 'png'].map(format => <MenuItem key={format} onClick={() => { setExportAnchor(null); download(`/performance/structures/${structureId}/hierarchy/export/${format}${asOf ? `?as_of=${asOf}` : ''}`, `organisation-structure.${format}`).catch(e => setError(errorMessage(e))); }}>{format === 'xlsx' ? 'Excel · hierarchy & AOR' : format === 'docx' ? 'Word' : format === 'pptx' ? 'PowerPoint' : format.toUpperCase()}</MenuItem>)}</Menu>
    <Dialog open={!!add} fullWidth maxWidth="sm" onClose={() => setAdd(null)}><DialogTitle>Add Employee / Position</DialogTitle><DialogContent>{error && <Alert severity="error">{error}</Alert>}<p>Select an existing directory record. No duplicate employee master will be created.</p>{add && fields(add, setAdd, true)}<Button disabled={dirty} onClick={() => { setAdd(null); onAddPosition(); }}>Create a vacant position in Positions</Button></DialogContent><DialogActions><Button onClick={() => setAdd(null)}>Cancel</Button><Button variant="contained" disabled={!add?.employee_id || !add.position.trim()} onClick={() => add && applyPerson(add, true)}>Add to draft</Button></DialogActions></Dialog>
    <Dialog open={!!moveForm} onClose={() => !moveBusy && setMoveForm(null)} fullWidth maxWidth="sm">
      <DialogTitle>Update reporting officer</DialogTitle>
      <DialogContent>
        {moveError && <Alert severity="error" sx={{ mb: 2 }}>{moveError}</Alert>}
        {moveForm && <div className="hierarchy-move-form">
          <div className="hierarchy-move-summary">
            <div><small>Employee</small><strong>{label(moveForm.employee)}</strong><span>SAIL {employeeMap.get(moveForm.employee)?.employee_number || personMap.get(moveForm.employee)?.employee_number}</span></div>
            <div><small>Previous reporting officer</small><strong>{label(personMap.get(moveForm.employee)?.manager_id || null)}</strong></div>
          </div>
          <Autocomplete options={people.filter(x => x.employee_id !== moveForm.employee && canMove(people, moveForm.employee, x.employee_id)).map(x => x.employee_id)}
            getOptionLabel={id => `${label(id)} · ${employeeMap.get(id)?.employee_number || personMap.get(id)?.employee_number || ''}`}
            value={moveForm.manager} disableClearable onChange={(_, v) => v && setMoveForm({ ...moveForm, manager: v })}
            renderInput={params => <TextField {...params} required label="1. New Reporting Officer" helperText="Employees under this person (and the person themselves) are not offered, so no circular reporting can be created."/>}/>
          <TextField required multiline minRows={2} label="2. Area of Responsibility" value={moveForm.area} inputProps={{ maxLength: 2000 }} onChange={e => setMoveForm({ ...moveForm, area: e.target.value })} helperText="Added to the employee's Areas of Responsibility."/>
          <TextField required type="date" label="3. Effective Date" value={moveForm.date} onChange={e => setMoveForm({ ...moveForm, date: e.target.value })} slotProps={{ inputLabel: { shrink: true } }}/>
          <TextField multiline minRows={2} label="4. Reason for change (optional)" value={moveForm.reason} inputProps={{ maxLength: 2000 }} onChange={e => setMoveForm({ ...moveForm, reason: e.target.value })}/>
          <Alert severity="info">{editing ? 'This is staged with your other chart edits and saved with Save Structure.' : 'The change is saved in the draft organisation structure with a full audit trail (previous and new reporting officer, changed by, date and time, reason). It takes effect when the draft version is approved and published.'}</Alert>
        </div>}
      </DialogContent>
      <DialogActions><Button disabled={moveBusy} onClick={() => setMoveForm(null)}>Cancel</Button><Button variant="contained" disabled={moveBusy || !moveForm?.manager || !moveForm.area.trim() || !moveForm.date} onClick={() => void submitMove()}>{moveBusy ? 'Saving…' : 'Confirm change'}</Button></DialogActions>
    </Dialog>
    <EmployeeProfileDrawer employeeId={profileId} onClose={() => setProfileId(null)}/>
    <Dialog open={!!remove} onClose={() => setRemove(null)} fullWidth maxWidth="sm"><DialogTitle>Remove {label(remove)} from this hierarchy?</DialogTitle><DialogContent><p>The employee master, KPA history, monthly actuals, and evidence remain intact.</p>{people.some(p => p.manager_id === remove) && <TextField fullWidth select label="Reassign direct reports to" value={replacement} onChange={e => setReplacement(e.target.value)}><MenuItem value="">Choose a manager</MenuItem><MenuItem value="top">Top level</MenuItem>{people.filter(p => p.employee_id !== remove && people.filter(c => c.manager_id === remove).every(c => canMove(people, c.employee_id, p.employee_id))).map(p => <MenuItem key={p.employee_id} value={p.employee_id}>{label(p.employee_id)}</MenuItem>)}</TextField>}</DialogContent><DialogActions><Button onClick={() => setRemove(null)}>Cancel</Button><Button variant="contained" disabled={people.some(p => p.manager_id === remove) && !replacement} onClick={() => { commit(people.filter(p => p.employee_id !== remove).map(p => p.manager_id === remove ? { ...p, manager_id: replacement === 'top' ? null : replacement || null } : p)); if (selected === remove) setSelected(null); setRemove(null); }}>Confirm removal</Button></DialogActions></Dialog>
    <Dialog open={saveDialog} onClose={() => !saving && setSaveDialog(false)} fullWidth maxWidth="sm"><DialogTitle>Save Structure</DialogTitle><DialogContent>{error && <Alert severity="error">{error}</Alert>}<p>Persist {people.length} employee positions and {people.reduce((sum, p) => sum + p.responsibilities.length, 0)} responsibility bullets in this draft version?</p><p>Reporting changes are recorded in the audit trail. Existing performance and evidence records are preserved.</p><TextField autoFocus fullWidth label="Reason for these changes" required helperText="Required: at least 3 characters to enable Confirm & save structure." value={reason} onChange={e => setReason(e.target.value)} multiline minRows={2}/></DialogContent><DialogActions><Button disabled={saving} onClick={() => setSaveDialog(false)}>Cancel</Button><Button disabled={saving || reason.trim().length < 3} variant="contained" onClick={save}>{saving ? 'Saving…' : 'Confirm & save structure'}</Button></DialogActions></Dialog>
    <Dialog open={!!importData} onClose={() => setImportData(null)}><DialogTitle>Review validated import</DialogTitle><DialogContent><p>{importData?.updated} employee rows and {importData?.responsibilities} responsibilities validated.</p><p>Existing employees omitted from the workbook remain in the chart. Apply this preview, inspect the hierarchy, then use Save Structure.</p></DialogContent><DialogActions><Button onClick={() => setImportData(null)}>Cancel</Button><Button variant="contained" onClick={() => { if (importData) { setBaseVersion(importData.version); commit(importData.people); } setImportData(null); }}>Apply to local draft</Button></DialogActions></Dialog>
  </section>;
}


