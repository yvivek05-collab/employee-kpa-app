import { useState, useRef } from 'react';

import { Alert, Checkbox, FormControlLabel, Button, Dialog, DialogTitle, DialogContent, DialogActions, TextField, MenuItem } from '@mui/material';

import { useQuery, useQueryClient } from '@tanstack/react-query';

import { api, get, errorMessage } from '../../api/client';

import { useAuth } from '../../context/AuthContext';

import { download } from '../../api/download';
import { UploadReconcileDialog, UploadHistory, UploadDone, needsReview, uploadDirect, type Batch } from '../../components/UploadReconcile';
import { Building2, ClipboardCheck, Download, FileSearch, Layers3, List, Paperclip, Pencil, Plus, Search, Tag, Target, Trash2, Upload, UserRound } from 'lucide-react';

const headers=['DARPAN_DEPT_CODE','DARPAN_DEPT_NAME','KPA_CODE','KPA_NAME','KPA_UNIT','Role'] as const;
const tableHeaders=['DARPAN_DEPT_NAME','KPA_CODE','KPA_NAME','KPA_UNIT','Role'] as const;
const dropdownHeaders:readonly string[]=['DARPAN_DEPT_NAME','KPA_UNIT','Role'];
const BLANK='\u0000blank';
const tableIcons={DARPAN_DEPT_NAME:Building2,KPA_CODE:Tag,KPA_NAME:List,KPA_UNIT:Layers3,Role:UserRound};

type Row=Record<typeof headers[number],string> & {id?:string;version?:number;evidence_required?:boolean;project_wise?:boolean;assign_to_pm?:boolean;pm_scope?:'ongoing'|'selected';pm_projects?:string[];roles?:string[];evidence_extensions?:string[]|null};
type PmProject={id:string;code:string;name:string;manager:string|null;ongoing:boolean};


const empty=():Row=>({DARPAN_DEPT_CODE:'',DARPAN_DEPT_NAME:'',KPA_CODE:'',KPA_NAME:'',KPA_UNIT:'NOS',Role:'',evidence_required:false});

export function KpaLibrary(){

 const auth=useAuth();
 const canManage=auth.can('performance.manage',true);
 // Download and upload are for Admin only (Super Admin or company administrator).
 const isAdmin=!!auth.user?.super_admin||auth.can('admin.users',true);

 const [deleting,setDeleting]=useState<Row[]|null>(null);
 const [bulk,setBulk]=useState<Row[]|null>(null);
 const [done,setDone]=useState<string|null>(null);
 const [selected,setSelected]=useState<string[]>([]);

 const cache=useQueryClient(),input=useRef<HTMLInputElement>(null);

 const query=useQuery({queryKey:['kpa-library'],queryFn:()=>get<Row[]>('/performance/library')});

 const options=useQuery({queryKey:['kpa-library-options'],queryFn:()=>get<{roles:string[];units:{code:string;name:string}[]}>('/performance/library/options')});

 const [editor,setEditor]=useState<Row|null>(null),[error,setError]=useState(''),[notice,setNotice]=useState(''),[busy,setBusy]=useState(false),[batch,setBatch]=useState<Batch|null>(null);
 const pmProjects=useQuery({queryKey:['pm-kpa-projects'],enabled:!!editor?.assign_to_pm,queryFn:()=>get<PmProject[]>('/performance/project-kpas/projects')});
 const [filters,setFilters]=useState<Record<string,string>>({});

 const officers=useQuery({queryKey:['kpa-reporting-officers',editor?.Role],enabled:!!editor?.Role,queryFn:()=>get<{published:boolean;employees:{employee:string;employee_number:string;reporting_officer:string|null;officer_number:string|null}[]}>('/performance/library/reporting-officers',{role:editor!.Role})});

 async function remove(){if(!deleting?.length)return;setBusy(true);setError('');try{const result=await api.post<{data:{deleted:number}}>('/performance/library/bulk-delete',{items:deleting.map(row=>({id:row.id}))});setSelected(ids=>ids.filter(id=>!deleting.some(row=>row.id===id)));setDeleting(null);const count=result.data.data.deleted;setNotice(`${count} KPA${count===1?'':'s'} deleted completely, with all linked roles, projects, employee KPAs, targets, results and attachments. The code can be used again.`);await cache.invalidateQueries();}catch(e){setError(errorMessage(e));await cache.invalidateQueries({queryKey:['kpa-library']});}finally{setBusy(false);}}

 async function save(){if(!editor)return;setBusy(true);setError('');try{const result=await api.post<{data:{code:string}}>('/performance/library/edit',{id:editor.id,version:editor.version,DARPAN_DEPT_CODE:editor.DARPAN_DEPT_CODE,DARPAN_DEPT_NAME:editor.DARPAN_DEPT_NAME,KPA_CODE:editor.KPA_CODE.trim()||undefined,KPA_UNIT:editor.KPA_UNIT,KPA_NAME:editor.KPA_NAME,Role:editor.Role,evidence_required:editor.evidence_required,project_wise:!!editor.project_wise,assign_to_pm:!!editor.project_wise&&!!editor.assign_to_pm,pm_scope:editor.pm_scope||'ongoing',pm_projects:editor.project_wise&&editor.assign_to_pm&&editor.pm_scope==='selected'?(editor.pm_projects||[]):undefined});setEditor(null);setNotice(`KPA saved as ${result.data.data.code}. Employee-linked users with the selected role receive the KPA automatically.`);await cache.invalidateQueries();}catch(e){setError(errorMessage(e));}finally{setBusy(false);}}

 async function toggleAttachment(row:Row,checked:boolean){setBusy(true);setError('');try{await api.patch(`/performance/library/${row.id}/attachment-requirement`,{version:row.version,evidence_required:checked});await cache.invalidateQueries();setNotice(`Attachment ${checked?'required':'optional'} for ${row.KPA_CODE}.`);}catch(e){setError(errorMessage(e));await cache.invalidateQueries({queryKey:['kpa-library']});}finally{setBusy(false);}}

 // Every upload is reconciled with the saved KPAs first (new / modified / duplicate / conflicts); only accepted rows are saved.
 async function upload(f:File){setBusy(true);setError('');try{const r=await api.post(`/performance/uploads/kpa_library/preview`,f,{params:{filename:f.name},headers:{'Content-Type':'application/octet-stream'}});const b:Batch=r.data.data;
   // Single click: nothing to compare (e.g. empty library) → uploaded at once; otherwise show the comparison.
   if(needsReview(b))setBatch(b);else{const m=await uploadDirect(b);if(m.startsWith('Nothing'))setNotice(m);else setDone(m);await cache.invalidateQueries();}}catch(e){setError(errorMessage(e));}finally{setBusy(false);if(input.current)input.current.value='';}}

 const filtering=Object.values(filters).some(Boolean);
 const rolesOf=(r:Row)=>r.roles?.length?r.roles:(r.Role?r.Role.split(',').map(s=>s.trim()).filter(Boolean):[]);
 const matches=(r:Row,h:typeof tableHeaders[number])=>{const v=filters[h];if(!v)return true;
   if(h==='Role')return v===BLANK?!rolesOf(r).length:rolesOf(r).includes(v);
   if(dropdownHeaders.includes(h))return v===BLANK?!(r[h]||'').trim():(r[h]||'')===v;
   return (r[h]||'').toLowerCase().includes(v.trim().toLowerCase());};
 const rows=(query.data||[]).filter(r=>tableHeaders.every(h=>matches(r,h))&&(!filters.attachment||(filters.attachment==='yes')===!!r.evidence_required));
 // Drop-down choices come from the KPAs in the library (plus "(Blank)" when some are empty).
 const choices=(h:typeof tableHeaders[number])=>{const all=query.data||[];const values=h==='Role'?all.flatMap(rolesOf):all.map(r=>(r[h]||'').trim());
   const list=[...new Set(values.filter(Boolean))].sort((a,b)=>a.localeCompare(b));return {list,blank:h==='Role'?all.some(r=>!rolesOf(r).length):all.some(r=>!(r[h]||'').trim())};};
 const selectedRows=(query.data||[]).filter(row=>!!row.id&&selected.includes(row.id));
 const visibleIds=rows.flatMap(row=>row.id?[row.id]:[]);

 return <div className="kpa-library-page"><div className="kpa-library-hero"><div className="kpa-library-hero-copy"><span className="eyebrow">PERFORMANCE ADMINISTRATION</span><div className="kpa-library-title"><span className="kpa-library-title-icon"><Layers3 size={31}/></span><div><h1>KPA Library</h1><p>Maintain DARPAN KPAs and assign them through User &amp; Role Management roles.</p></div></div></div><div className="kpa-library-hero-art" aria-hidden="true"><span className="hero-chart"><Target size={74}/></span><span className="hero-clipboard"><ClipboardCheck size={82}/></span></div></div><div className="kpa-library-actions"><div className="kpa-library-action-spacer"/><div className="page-actions">{isAdmin&&<><Button startIcon={<Download size={18}/>} disabled={busy||!rows.length} title={filtering?'Downloads the KPAs shown by the column filters':'Downloads every KPA'} onClick={()=>download('/performance/library/export','kpa-list.xlsx',undefined,{ids:filtering?visibleIds:null}).catch(e=>setError(errorMessage(e)))}>Download KPA list{filtering?` (${rows.length})`:''}</Button><Button startIcon={<Download size={18}/>} disabled={busy} onClick={()=>download('/performance/library/template','kpa-library-template.xlsx').catch(e=>setError(errorMessage(e)))}>Download template</Button><Button startIcon={<Upload size={18}/>} disabled={busy} onClick={()=>input.current?.click()}>Upload KPAs</Button><UploadHistory module="kpa_library"/><Button startIcon={<UserRound size={18}/>} disabled={busy} title="Adds any KPA an employee should have from their roles but is missing. Nothing existing is changed." onClick={async()=>{setBusy(true);setError('');try{const r=await api.post('/performance/library/resync');setNotice(r.data.message);await cache.invalidateQueries();}catch(e){setError(errorMessage(e));}finally{setBusy(false);}}}>Refresh employee KPAs</Button></>}<Button startIcon={<Plus size={18}/>} variant="contained" onClick={()=>{setError('');setEditor(empty());}}>Add KPA</Button><input hidden ref={input} type="file" accept=".xlsx,.csv" onChange={e=>{const f=e.target.files?.[0];if(f)void upload(f);}}/></div></div>

 {error&&<Alert severity="error">{error}</Alert>}{query.error&&<Alert severity="error">{errorMessage(query.error)}</Alert>}{notice&&<Alert severity="info" onClose={()=>setNotice('')}>{notice}</Alert>}

 <section className="content-card kpa-library-card">
   <div className="kpa-library-toolbar">
     {canManage&&<div className="kpa-library-toolbar-actions">
       <Button className="kpa-modify-button" startIcon={<Pencil size={16}/>} disabled={busy||!selectedRows.length||(selectedRows.length>1&&!isAdmin)} title={selectedRows.length>1&&!isAdmin?'Bulk modification is for Admin':undefined}
        onClick={()=>{setError('');if(selectedRows.length>1){setBulk(selectedRows);return;}const row=selectedRows[0];setEditor({...row,Role:row.roles?.[0]||''});}}>Modify{selectedRows.length>1?` (${selectedRows.length})`:''}</Button>
       <Button className="kpa-delete-button" color="error" startIcon={<Trash2 size={16}/>} disabled={busy||!selectedRows.length} onClick={()=>{setError('');setDeleting(selectedRows);}}>Delete{selectedRows.length>0?` (${selectedRows.length})`:''}</Button>
     </div>}
   </div>
   <div className="table-scroll"><table className="preview-table kpa-library-table"><thead><tr>
     {canManage&&<th><Checkbox checked={visibleIds.length>0&&visibleIds.every(id=>selected.includes(id))} indeterminate={visibleIds.some(id=>selected.includes(id))&&!visibleIds.every(id=>selected.includes(id))} disabled={busy||!visibleIds.length} inputProps={{'aria-label':'Select all visible KPAs'}} onChange={(_,checked)=>setSelected(ids=>checked?[...new Set([...ids,...visibleIds])]:ids.filter(id=>!visibleIds.includes(id)))}/></th>}
     {tableHeaders.map(h=>{const Icon=tableIcons[h];return <th key={h}><span className="kpa-table-heading"><Icon size={17}/>{h}</span></th>;})}<th><span className="kpa-table-heading"><Paperclip size={17}/>Attachment Required</span></th>
   </tr><tr className="kpa-filter-row">
     {canManage&&<th>{Object.values(filters).some(Boolean)&&<Button size="small" onClick={()=>setFilters({})}>Clear</Button>}</th>}
     {tableHeaders.map(h=><th key={h}>{dropdownHeaders.includes(h)?(()=>{const c=choices(h);return <TextField size="small" select fullWidth value={filters[h]||''} onChange={e=>setFilters(f=>({...f,[h]:e.target.value}))} inputProps={{'aria-label':`Filter ${h}`}} SelectProps={{displayEmpty:true,MenuProps:{PaperProps:{style:{maxHeight:360}}}}}><MenuItem value="">All</MenuItem>{c.list.map(v=><MenuItem key={v} value={v}>{v}</MenuItem>)}{c.blank&&<MenuItem value={BLANK}><em>(Blank)</em></MenuItem>}</TextField>;})():<TextField size="small" fullWidth type={h==='KPA_NAME'?'search':'text'} placeholder={h==='KPA_NAME'?'Search KPA name':'Filter'} value={filters[h]||''} onChange={e=>setFilters(f=>({...f,[h]:e.target.value}))} inputProps={{'aria-label':h==='KPA_NAME'?'Search KPA name':`Filter ${h}`}} InputProps={h==='KPA_NAME'?{startAdornment:<Search size={16} className="kpa-search-icon" style={{marginRight:4,flex:'none'}}/>}:undefined}/>}</th>)}
     <th><TextField size="small" select fullWidth value={filters.attachment||''} onChange={e=>setFilters(f=>({...f,attachment:e.target.value}))} inputProps={{'aria-label':'Filter Attachment Required'}} SelectProps={{displayEmpty:true}}><MenuItem value="">All</MenuItem><MenuItem value="yes">Required</MenuItem><MenuItem value="no">Not required</MenuItem></TextField></th>
   </tr></thead><tbody>{rows.map(r=><tr key={r.id} className={r.id&&selected.includes(r.id)?'is-selected':''}>
     {canManage&&<td><Checkbox checked={!!r.id&&selected.includes(r.id)} disabled={busy||!r.id} inputProps={{'aria-label':`Select ${r.KPA_CODE}`}} onChange={(_,checked)=>r.id&&setSelected(ids=>checked?[...ids,r.id!]:ids.filter(id=>id!==r.id))}/></td>}
     {tableHeaders.map(h=><td key={h}>{r[h]||'—'}{h==='KPA_NAME'&&r.project_wise&&<span className="muted" title={r.assign_to_pm?"Project-wise: given to each project's Project Manager (Project Monitoring)":"Project-wise: filled with each assigned project's name"}> ( Project{r.assign_to_pm?' · Project Manager':''} )</span>}</td>)}<td><Checkbox checked={!!r.evidence_required} disabled={busy||!canManage} inputProps={{'aria-label':`Attachment required for ${r.KPA_CODE}`}} onChange={(_,checked)=>void toggleAttachment(r,checked)}/></td>
   </tr>)}</tbody></table></div>
   {query.isLoading?<p className="kpa-library-loading">Loading KPAs…</p>:!rows.length&&<div className="kpa-library-empty"><span className="kpa-library-empty-icon"><FileSearch size={56}/></span><h2>{filtering?'No matching KPAs':'No KPAs in the library'}</h2><p>{filtering?'Change or clear the column filters.':'Add one manually or upload the template to get started.'}</p>{!filtering&&canManage&&<div><Button startIcon={<Plus size={17}/>} onClick={()=>{setError('');setEditor(empty());}}>Add KPA manually</Button>{isAdmin&&<Button startIcon={<Upload size={17}/>} onClick={()=>input.current?.click()}>Upload template</Button>}</div>}</div>}
 </section>

 <Dialog open={!!editor} onClose={()=>!busy&&setEditor(null)} fullWidth maxWidth="sm"><DialogTitle>{editor?.id?'Modify KPA / assign role':'Add KPA'}</DialogTitle><DialogContent>{error&&<Alert severity="error">{error}</Alert>}<p>Select a role created in Role Creation. Reporting officers come from each employee’s published Organisation Structure.</p><div className="form-grid" style={{marginTop:16}}>{headers.map(h=><TextField key={h} required={h==='KPA_NAME'||h==='KPA_UNIT'||(h==='KPA_CODE'&&!!editor?.id)} label={h} disabled={busy} select={h==='Role'||(h==='KPA_UNIT'&&!!options.data?.units.length)} value={editor?.[h]||''} onChange={e=>editor&&setEditor({...editor,[h]:e.target.value})}>{h==='Role'?[<MenuItem key="" value=""><em>Assign later</em></MenuItem>,...(options.data?.roles||[]).map(r=><MenuItem key={r} value={r}>{r}</MenuItem>)]:h==='KPA_UNIT'&&options.data?.units.length?[...(options.data.units.some(u=>u.code===editor?.KPA_UNIT||u.name===editor?.KPA_UNIT)||!editor?.KPA_UNIT?[]:[<MenuItem key={editor.KPA_UNIT} value={editor.KPA_UNIT}>{editor.KPA_UNIT}</MenuItem>]),...options.data.units.map(u=><MenuItem key={u.code} value={u.code.startsWith('CUSTOM_')?u.name:u.code}>{u.name}{u.code.startsWith('CUSTOM_')?'':` (${u.code})`}</MenuItem>)]:null}</TextField>)}</div>

 <FormControlLabel label="Attachment Required" control={<Checkbox checked={!!editor?.evidence_required} disabled={busy} onChange={(_,checked)=>editor&&setEditor({...editor,evidence_required:checked})}/>}/>
  {editor?.id&&<KpaEvidenceFormats kpaId={editor.id} current={editor.evidence_extensions||null}/>}

 <FormControlLabel label="Project-wise KPA" control={<Checkbox checked={!!editor?.project_wise} disabled={busy} onChange={(_,checked)=>editor&&setEditor({...editor,project_wise:checked})}/>}/>
 <p className="muted" style={{marginTop:0}}>Leave the project out of the name. Each employee gets one line per project assigned in Project Assignment, named “{editor?.KPA_NAME||'KPA name'} (Project name)”. With no project assigned, the KPA is not shown.</p>
 {editor?.project_wise&&<div className="content-card" style={{padding:12,marginBottom:8}}>
  <FormControlLabel label="Assign to the Project Manager (from Project Monitoring)" control={<Checkbox checked={!!editor?.assign_to_pm} disabled={busy} onChange={(_,checked)=>editor&&setEditor({...editor,assign_to_pm:checked,pm_scope:editor.pm_scope||'ongoing'})}/>}/>
  <p className="muted" style={{marginTop:0}}>The KPA keeps its name, definition, unit and role. Instead of the role holders, the Project Manager of each project gets one line per project in My KPA / KPA Update. When a Project Manager is set or changed in Project Monitoring, the KPA moves to that person automatically from that day; earlier months stay with the previous manager.</p>
  {editor?.assign_to_pm&&<>
   <TextField select size="small" fullWidth label="Projects" value={editor.pm_scope||'ongoing'} onChange={e=>setEditor({...editor,pm_scope:e.target.value as 'ongoing'|'selected'})} sx={{mb:1}}>
    <MenuItem value="ongoing">All ongoing projects in Project Monitoring</MenuItem>
    <MenuItem value="selected">Selected projects only</MenuItem>
   </TextField>
   {editor.pm_scope==='selected'&&(pmProjects.isLoading?<p>Loading projects…</p>:pmProjects.error?<Alert severity="error">{errorMessage(pmProjects.error)}</Alert>:
    <TextField select size="small" fullWidth label="Choose projects" value={editor.pm_projects||[]} SelectProps={{multiple:true,renderValue:(v)=>(v as string[]).map(id=>pmProjects.data?.find(p=>p.id===id)?.name||id).join(', ')}}
     onChange={e=>setEditor({...editor,pm_projects:typeof e.target.value==='string'?e.target.value.split(','):e.target.value as unknown as string[]})}
     helperText={(editor.pm_projects||[]).length?`${(editor.pm_projects||[]).length} project(s)`:'Choose at least one project'}>
     {(pmProjects.data||[]).map(p=><MenuItem key={p.id} value={p.id}>{p.code} · {p.name} — {p.manager?`PM: ${p.manager}`:'No Project Manager'}</MenuItem>)}
    </TextField>)}
   {!editor.Role&&<Alert severity="warning" sx={{mt:1}}>Choose the KPA's role above: it stays the KPA's classification on the Project Manager's line.</Alert>}
  </>}
 </div>}

 {!editor?.id&&<p className="muted">Leave KPA_CODE blank to generate a code automatically for a new KPA.</p>}

 {editor?.Role&&<><h3>Reporting Officer (automatic)</h3>{officers.isLoading?<p>Loading reporting officers…</p>:officers.error?<Alert severity="error">{errorMessage(officers.error)}</Alert>:<>{!officers.data?.published&&<Alert severity="info">Publish an Organisation Structure to resolve reporting officers.</Alert>}{officers.data?.employees.length?<div className="table-scroll"><table className="preview-table"><thead><tr><th>Employee</th><th>Reporting Officer</th></tr></thead><tbody>{officers.data.employees.map(e=><tr key={e.employee_number}><td>{e.employee} · {e.employee_number}</td><td>{e.reporting_officer?`${e.reporting_officer} · ${e.officer_number}`:'No reporting officer in the current structure'}</td></tr>)}</tbody></table></div>:<p>No employees have this role assigned yet.</p>}</>}</>}

 {options.error&&<Alert severity="error">{errorMessage(options.error)}</Alert>}</DialogContent><DialogActions><Button disabled={busy} onClick={()=>setEditor(null)}>Cancel</Button><Button variant="contained" disabled={busy||!editor||!editor.KPA_NAME.trim()||!editor.KPA_UNIT.trim()||(!!editor.id&&!editor.KPA_CODE.trim())} onClick={save}>Save KPA</Button></DialogActions></Dialog>

 <Dialog open={!!deleting} onClose={()=>!busy&&setDeleting(null)}><DialogTitle>Delete selected KPAs?</DialogTitle><DialogContent>{error&&<Alert severity="error">{error}</Alert>}<p>Delete {deleting?.length===1?`${deleting[0].KPA_NAME} (${deleting[0].KPA_CODE})`:`${deleting?.length} selected KPAs`} completely? Everything linked to {deleting?.length===1?'it':'them'} is removed too: role and project links, employee KPAs, monthly targets and actuals, annual targets and attachments. This cannot be undone. Only the audit log keeps a record, and the KPA code can be used again.</p></DialogContent><DialogActions><Button disabled={busy} onClick={()=>setDeleting(null)}>Cancel</Button><Button color="error" disabled={busy||!canManage} onClick={remove}>Delete {deleting?.length===1?'KPA':`${deleting?.length} KPAs`}</Button></DialogActions></Dialog>

 {bulk&&<BulkModify rows={bulk} roles={options.data?.roles||[]} units={options.data?.units||[]} onClose={()=>setBulk(null)} onDone={async(message)=>{setBulk(null);setNotice(message);await cache.invalidateQueries();}}/>}

 <UploadReconcileDialog batch={batch} onClose={()=>setBatch(null)} onApplied={async(_,message)=>{setBatch(null);setDone(message+'. Role assignments were applied.');await cache.invalidateQueries();}}/>
 <UploadDone message={done} onClose={()=>setDone(null)}/>

 </div>;

}




/** Bulk modification (Admin): every field left on "Keep as is" stays unchanged on each selected KPA. */
function BulkModify({rows,roles,units,onClose,onDone}:{rows:Row[];roles:string[];units:{code:string;name:string}[];onClose:()=>void;onDone:(message:string)=>void}){
  const [f,setF]=useState<Record<string,string>>({unit:'',deptCode:'',deptName:'',roleMode:'',role:'',evidence:'',projectWise:'',pm:''});
  const [busy,setBusy]=useState(false),[error,setError]=useState('');
  const set=(k:string)=>(e:{target:{value:string}})=>setF(x=>({...x,[k]:e.target.value}));
  const yn=(v:string)=>v===''?undefined:v==='yes';
  const changes=Object.entries(f).filter(([k,v])=>v&&k!=='role').length;
  async function save(){setBusy(true);setError('');try{const r=await api.post('/performance/library/bulk-edit',{ids:rows.map(x=>x.id),
    KPA_UNIT:f.unit||undefined,DARPAN_DEPT_CODE:f.deptCode.trim()||undefined,DARPAN_DEPT_NAME:f.deptName.trim()||undefined,
    role_mode:f.roleMode||undefined,Role:f.roleMode?f.role:undefined,evidence_required:yn(f.evidence),project_wise:f.pm==='yes'?true:yn(f.projectWise),
    assign_to_pm:yn(f.pm),pm_scope:f.pm==='yes'?'ongoing':undefined});onDone(r.data.message);}catch(e){setError(errorMessage(e));}finally{setBusy(false);}}
  const keep=<MenuItem value=""><em>Keep as is</em></MenuItem>;
  return <Dialog open onClose={()=>!busy&&onClose()} fullWidth maxWidth="sm"><DialogTitle>Modify {rows.length} KPAs</DialogTitle><DialogContent>
    <p className="muted" style={{marginTop:0}}>Only what you change is applied to all {rows.length} selected KPAs. KPA names and codes are not changed.</p>
    <div className="form-grid">
      <TextField select size="small" label="KPA_UNIT" value={f.unit} onChange={set('unit')} SelectProps={{displayEmpty:true}} InputLabelProps={{shrink:true}}>{keep}{units.map(u=><MenuItem key={u.code} value={u.code.startsWith('CUSTOM_')?u.name:u.code}>{u.name}{u.code.startsWith('CUSTOM_')?'':` (${u.code})`}</MenuItem>)}</TextField>
      <TextField select size="small" label="Attachment Required" value={f.evidence} onChange={set('evidence')} SelectProps={{displayEmpty:true}} InputLabelProps={{shrink:true}}>{keep}<MenuItem value="yes">Yes</MenuItem><MenuItem value="no">No</MenuItem></TextField>
      <TextField size="small" label="DARPAN_DEPT_CODE" placeholder="Keep as is" value={f.deptCode} onChange={set('deptCode')} InputLabelProps={{shrink:true}}/>
      <TextField size="small" label="DARPAN_DEPT_NAME" placeholder="Keep as is" value={f.deptName} onChange={set('deptName')} InputLabelProps={{shrink:true}}/>
      <TextField select size="small" label="Role" value={f.roleMode} onChange={set('roleMode')} SelectProps={{displayEmpty:true}} InputLabelProps={{shrink:true}}>{keep}<MenuItem value="add">Add a role</MenuItem><MenuItem value="replace">Replace all roles with</MenuItem><MenuItem value="remove">Remove a role</MenuItem></TextField>
      {f.roleMode&&<TextField select size="small" label="Which role" value={f.role} onChange={set('role')}>{roles.map(r=><MenuItem key={r} value={r}>{r}</MenuItem>)}</TextField>}
      <TextField select size="small" label="Project-wise KPA" value={f.projectWise} onChange={set('projectWise')} SelectProps={{displayEmpty:true}} InputLabelProps={{shrink:true}}>{keep}<MenuItem value="yes">Yes</MenuItem><MenuItem value="no">No</MenuItem></TextField>
      <TextField select size="small" label="Assign to Project Manager" value={f.pm} onChange={set('pm')} SelectProps={{displayEmpty:true}} InputLabelProps={{shrink:true}} helperText={f.pm==='yes'?'Project-wise, all ongoing projects':''}>{keep}<MenuItem value="yes">Yes</MenuItem><MenuItem value="no">No</MenuItem></TextField>
    </div>
    {error&&<Alert severity="error" sx={{mt:1}}>{error}</Alert>}
  </DialogContent><DialogActions><Button onClick={onClose} disabled={busy}>Cancel</Button><Button variant="contained" disabled={busy||!changes||(!!f.roleMode&&!f.role)} onClick={save}>Apply to {rows.length} KPAs</Button></DialogActions></Dialog>;
}

/** Accepted evidence formats for one KPA, within what the company permits (blank = company rule). */
function KpaEvidenceFormats({kpaId,current}:{kpaId:string;current:string[]|null}){
  const cache=useQueryClient();
  const policy=useQuery({queryKey:['evidence-policy'],queryFn:()=>get<{effective:{permitted:string[];modules:{kpa:{extensions:string[]}}}}>('/performance/workflow/policy')});
  const [value,setValue]=useState<string[]>(current||[]),[busy,setBusy]=useState(false),[message,setMessage]=useState<{ok:boolean;text:string}|null>(null);
  const options=policy.data?.effective.modules.kpa.extensions||[];
  const save=async(extensions:string[]|null)=>{setBusy(true);setMessage(null);try{await api.patch(`/performance/library/${kpaId}/evidence-formats`,{extensions});setMessage({ok:true,text:extensions?'Accepted formats saved for this KPA.':'This KPA now follows the company rule.'});await cache.invalidateQueries({queryKey:['kpa-library']});}catch(e){setMessage({ok:false,text:errorMessage(e)});}finally{setBusy(false);}};
  return <div className="kpa-evidence-formats">
    <TextField select fullWidth size="small" label="Accepted evidence formats for this KPA" value={value} SelectProps={{multiple:true,renderValue:(v)=>(v as string[]).map(e=>e.toUpperCase()).join(', ')||'Company rule'}} onChange={e=>setValue(typeof e.target.value==='string'?e.target.value.split(','):e.target.value as unknown as string[])} helperText={`Leave empty to accept the company's KPA formats (${options.map(e=>e.toUpperCase()).join(', ')||'none'}).`}>
      {options.map(e=><MenuItem key={e} value={e}>{e.toUpperCase()}</MenuItem>)}
    </TextField>
    <div style={{display:'flex',gap:8,marginTop:6}}><Button size="small" variant="outlined" disabled={busy||!value.length} onClick={()=>save(value)}>Save formats</Button><Button size="small" disabled={busy||!current} onClick={()=>{setValue([]);void save(null);}}>Use company rule</Button></div>
    {message&&<Alert severity={message.ok?'success':'error'} sx={{mt:1}}>{message.text}</Alert>}
  </div>;
}