import { useRef, useState } from 'react';
import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, Checkbox, FormControlLabel, Snackbar, TextField } from '@mui/material';
import { useQueryClient } from '@tanstack/react-query';
import { api, get, errorMessage } from '../../api/client';
import { useAuth } from '../../context/AuthContext';
import { download } from '../../api/download';
import type { Page, RecordRow } from '../../types';
type Preview = { masters_to_create?: {kind: string; name: string}[]; total: number; valid: number; invalid: number; imported: number; preview_token: string | null; rows: { row: number; employee_number: string; full_name: string; department_name: string; designation_name: string; mobile: string; email: string; errors: string[] }[] };
const columns = [['employee_number','SAIL Personal Number'],['full_name','Employee Name'],['department_name','DEPARTMENT'],['designation_name','DESIGNATION'],['email','Email ID'],['mobile','MOBILE NO']];
export function EmployeeTableTransfer({ search, descending, canUpload }: { search: string; descending: boolean; canUpload: boolean }) {
 const auth = useAuth();
 const [createMasters,setCreateMasters] = useState(auth.can("organization.edit", true)), [plantName,setPlantName] = useState("Rourkela Steel Plant");
 const input = useRef<HTMLInputElement>(null), cache = useQueryClient();
 const [file,setFile] = useState<File | null>(null), [preview,setPreview] = useState<Preview | null>(null), [busy,setBusy] = useState(false), [error,setError] = useState(''), [notice,setNotice] = useState('');
 async function exportTable() {
  setBusy(true);setError('');
  try {
   const rows: RecordRow[] = []; let page = 1, total = 0;
   do { const data = await get<Page<RecordRow>>('/employees', { search, descending, page, page_size:100 }); rows.push(...data.items);total=data.total;page++;if(!data.items.length) break; } while(rows.length<total);
   const cell = (v: unknown) => { let s=String(v ?? ''); if (/^[=+@-]/.test(s)) s="'"+s; return '"'+s.replaceAll('"','""')+'"'; };
   const csv='\uFEFF'+[columns.map(c=>cell(c[1])).join(','),...rows.map(r=>columns.map(c=>cell(r[c[0]])).join(','))].join('\r\n');
   const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='employee-master.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
   setNotice(`Downloaded ${rows.length} employees matching the table search.`);
  } catch(e){setError(errorMessage(e));} finally{setBusy(false);}
 }
 async function upload(chosen: File, confirm=false) {
  setBusy(true);setError('');
  try {
   if(chosen.size>2*1024*1024) throw new Error('Maximum upload size is 2 MB.');
   const response=await api.post(`/employee-import/${confirm?'confirm':'preview'}?filename=${encodeURIComponent(chosen.name)}&create_masters=${createMasters}&plant_name=${encodeURIComponent(plantName)}`,chosen,{headers:{'Content-Type':'application/octet-stream',...(confirm?{'X-Import-Preview':preview!.preview_token!}:{})}});
   const result=response.data.data as Preview;
   if(confirm && result.imported){setNotice(`Uploaded ${result.imported} employees.`);setPreview(null);setFile(null);await cache.invalidateQueries();}else {setFile(chosen);setPreview(result);if(confirm)setError("No employees were saved. Review the validation errors, then validate again.");}
  }catch(e){setError(e instanceof Error && !('response' in e)?e.message:errorMessage(e));}finally{setBusy(false);if(input.current)input.current.value='';}
 }
 return <>
  <Button disabled={busy} onClick={exportTable}>Download</Button>
  {canUpload && <><Button disabled={busy} onClick={()=>download('/employee-import/template','employee-master-template.xlsx').catch(e=>setError(errorMessage(e)))}>Template</Button><Button disabled={busy} onClick={()=>input.current?.click()}>Upload Employee</Button><input hidden ref={input} type="file" accept=".xlsx,.csv" onChange={e=>{const f=e.target.files?.[0];if(f)void upload(f);}}/></>}
  <Snackbar open={!!error} onClose={()=>setError('')} anchorOrigin={{vertical:'bottom',horizontal:'right'}}><Alert severity="error" onClose={()=>setError('')}>{error}</Alert></Snackbar><Snackbar open={!!notice} autoHideDuration={6000} onClose={()=>setNotice('')} anchorOrigin={{vertical:'bottom',horizontal:'right'}}><Alert severity="info" onClose={()=>setNotice('')}>{notice}</Alert></Snackbar>
  <Dialog open={!!preview} onClose={()=>!busy&&setPreview(null)} maxWidth="lg" fullWidth><DialogTitle>Review employee upload</DialogTitle><DialogContent>{auth.can("organization.edit",true) && <><FormControlLabel control={<Checkbox checked={createMasters} disabled={busy} onChange={e=>{setCreateMasters(e.target.checked);setPreview(p=>p?{...p,preview_token:null}:p);}}/>} label="Create missing departments and designations with this upload"/>{createMasters && <TextField fullWidth label="Plant name for new departments" value={plantName} disabled={busy} onChange={e=>{setPlantName(e.target.value);setPreview(p=>p?{...p,preview_token:null}:p);}}/>}</>}{!!preview?.masters_to_create?.length && <Alert severity="info">Created only when you confirm: {preview.masters_to_create.map(m=>`${m.kind}: ${m.name}`).join("; ")}</Alert>}{!!preview?.invalid && <Alert severity="warning">Confirm upload is unavailable because {preview.invalid} rows have validation errors. Resolve the errors shown below, or enable missing-master creation and click Validate again.</Alert>}<p>The upload uses the same six columns as Employee Master. New employees only; existing SAIL Personal Numbers are rejected. No reporting officers are assigned.</p><p>{preview?.valid} valid rows · {preview?.invalid} invalid rows. Nothing is saved until you confirm.</p>{error&&<Alert severity="error">{error}</Alert>}<div className="table-scroll"><table className="preview-table"><thead><tr><th>Row</th>{columns.map(c=><th key={c[0]}>{c[1]}</th>)}<th>Validation</th></tr></thead><tbody>{preview?.rows.map(r=><tr key={r.row}><td>{r.row}</td><td>{r.employee_number}</td><td>{r.full_name}</td><td>{r.department_name}</td><td>{r.designation_name}</td><td>{r.email}</td><td>{r.mobile}</td><td>{r.errors.join('; ')||'Ready'}</td></tr>)}</tbody></table></div></DialogContent><DialogActions><Button disabled={busy} onClick={()=>setPreview(null)}>Cancel</Button><Button disabled={busy||!file} onClick={()=>file&&upload(file)}>Validate again</Button><Button variant="contained" disabled={busy||!file||!!preview?.invalid||!preview?.preview_token} onClick={()=>file&&upload(file,true)}>{busy ? "Processing…" : "Confirm upload"}</Button></DialogActions></Dialog>
 </>;
}
