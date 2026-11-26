import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, MenuItem, TextField, Tooltip } from "@mui/material";
import { CheckCircle2, Download, Eye, Paperclip, RotateCcw, Save, Send, Trash2 } from "lucide-react";
import { api, get, errorMessage } from "../../api/client";
import { download } from "../../api/download";
import { Lookup } from "../../components/ResourcePage";
import { useReporting } from "../../context/ReportingContext";
import { useAuth } from "../../context/AuthContext";
import { Heading } from "./EnterprisePage";
import "./org-extras.css";

type Doc = { id: string; file_name: string; media_type: string; size: number; uploaded_by: string | null; uploaded_at: string | null };
type Row = {
  plan_id: string; kpa_code: string; kpa_name: string; unit: string; weightage: string | null; value_type: string;
  target_id: string | null; target: string | null; remarks: string | null; status: string; return_reason: string | null; version: number | null;
  updated_by: string | null; updated_at: string | null; documents: Doc[];
  source?: string | null; frequency?: string | null; master_version?: number | null;
};
type Data = { employee: { id: string; name: string; employee_number: string }; cycle: { id: string; name: string }; rows: Row[]; can_edit: boolean; can_decide: boolean };
const PREVIEW = ["application/pdf", "image/png", "image/jpeg", "image/webp", "text/plain", "text/csv"];
const STATUS: Record<string, { label: string; color: "default" | "info" | "warning" | "success" | "error" }> = {
  "Not Set": { label: "Not Set", color: "default" }, Draft: { label: "Draft", color: "info" }, Submitted: { label: "Submitted", color: "warning" },
  Approved: { label: "Approved", color: "success" }, Returned: { label: "Returned for Correction", color: "error" },
};
const locked = (s: string) => s === "Submitted" || s === "Approved";

/** Annual targets for every KPA already assigned to the selected employee (one per KPA and financial year). */
export function TargetManagement() {
  const reporting = useReporting(), auth = useAuth(), cache = useQueryClient();
  const [employee, setEmployee] = useState(auth.user?.employee_id || "");
  const [cycle, setCycle] = useState(reporting.cycleId);
  useEffect(() => { if (!cycle && reporting.cycleId) setCycle(reporting.cycleId); }, [reporting.cycleId, cycle]);
  const query = useQuery({
    queryKey: ["annual-targets", employee, cycle],
    queryFn: () => get<Data>("/performance/targets/annual", { employee_id: employee, cycle_id: cycle }),
    enabled: !!employee && !!cycle,
  });
  const [edits, setEdits] = useState<Record<string, { target: string; remarks: string }>>({});
  useEffect(() => setEdits({}), [employee, cycle]);
  const [busy, setBusy] = useState(false), [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const [returning, setReturning] = useState<Row | null>(null), [reason, setReason] = useState("");
  const [preview, setPreview] = useState<{ url: string; name: string; type: string } | null>(null);
  const [filter, setFilter] = useState("");
  const fileInput = useRef<HTMLInputElement>(null), uploadFor = useRef<Row | null>(null);
  const data = query.data;
  const value = (r: Row) => edits[r.plan_id] ?? { target: r.target ?? "", remarks: r.remarks ?? "" };
  const changed = (r: Row) => { const v = value(r); return v.target !== (r.target ?? "") || v.remarks !== (r.remarks ?? ""); };
  const rows = useMemo(() => (data?.rows || []).filter((r) => !filter || (filter === "Not Set" ? r.status === "Not Set" : r.status === filter)), [data, filter]);
  const dirtyRows = (data?.rows || []).filter((r) => !locked(r.status) && changed(r));
  const counts = (data?.rows || []).reduce<Record<string, number>>((c, r) => ({ ...c, [r.status]: (c[r.status] || 0) + 1 }), {});
  const run = async (fn: () => Promise<string>) => {
    setBusy(true); setNotice(null);
    try { const text = await fn(); setNotice({ ok: true, text }); await cache.invalidateQueries({ queryKey: ["annual-targets"] }); }
    catch (e) { setNotice({ ok: false, text: errorMessage(e) }); } finally { setBusy(false); }
  };
  const save = (items: Row[], submit: boolean) => run(async () => {
    const r = await api.post("/performance/targets/annual/save", { employee_id: employee, cycle_id: cycle, submit, items: items.map((x) => ({ plan_id: x.plan_id, ...value(x) })) });
    setEdits((e) => { const next = { ...e }; items.forEach((x) => delete next[x.plan_id]); return next; });
    return r.data.message as string;
  });
  const decide = (r: Row, action: "submit" | "approve" | "return", why?: string) => run(async () => (await api.post(`/performance/targets/annual/${r.target_id}/${action}`, { reason: why || null, version: r.version })).data.message);
  const upload = (r: Row, files: File[]) => run(async () => {
    for (const f of files) await api.post(`/performance/targets/annual/plan/${r.plan_id}/documents`, f, { params: { cycle_id: cycle, filename: f.name }, headers: { "Content-Type": "application/octet-stream" } });
    return `${files.length} document(s) uploaded for ${r.kpa_code}`;
  });
  const showPreview = (d: Doc) => run(async () => {
    const res = await api.get(`/performance/targets/annual/documents/${d.id}/preview`, { responseType: "blob" });
    setPreview({ url: URL.createObjectURL(new Blob([res.data], { type: d.media_type })), name: d.file_name, type: d.media_type });
    return `Showing ${d.file_name}`;
  });
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview.url); }, [preview]);
  const isMe = employee && employee === auth.user?.employee_id;
  return (
    <>
      <Heading title="Target Management" description="Annual targets for every KPA assigned to the employee. Save one target or all targets as draft, attach supporting documents, then submit for approval." />
      <div className="content-card">
        <div className="target-filters">
          <Lookup field={{ key: "employee", label: "Employee", lookup: "/employees", required: true }} value={employee} onChange={(v) => setEmployee(v)} />
          <TextField select size="small" label="Financial Year" value={cycle} onChange={(e) => setCycle(e.target.value)}>
            {reporting.cycles.map((c) => <MenuItem key={c.id} value={c.id}>{c.name}</MenuItem>)}
          </TextField>
          <TextField select size="small" label="Status" value={filter} onChange={(e) => setFilter(e.target.value)}>
            <MenuItem value="">All statuses</MenuItem>{Object.keys(STATUS).map((s) => <MenuItem key={s} value={s}>{STATUS[s].label}</MenuItem>)}
          </TextField>
        </div>
        {notice && <Alert severity={notice.ok ? "success" : "error"} onClose={() => setNotice(null)} sx={{ mt: 2 }}>{notice.text}</Alert>}
        {!employee && <Alert severity="info" sx={{ mt: 2 }}>Choose an employee to see their assigned KPAs.</Alert>}
        {query.isLoading && <CircularProgress size={24} sx={{ mt: 2 }} />}
        {query.error && <Alert severity="error" sx={{ mt: 2 }}>{errorMessage(query.error)}</Alert>}
        {data && <>
          <div className="target-summary">
            <strong>{data.employee.name} · {data.employee.employee_number}</strong><span>{data.cycle.name}</span>
            {Object.keys(STATUS).map((s) => <Chip key={s} size="small" color={STATUS[s].color} variant={counts[s] ? "filled" : "outlined"} label={`${STATUS[s].label}: ${counts[s] || 0}`} />)}
            <span style={{ flex: 1 }} />
            {data.can_edit && <>
              <Button disabled={busy || !dirtyRows.length} startIcon={<Save size={15} />} onClick={() => save(dirtyRows, false)}>Save all as draft ({dirtyRows.length})</Button>
              <Button variant="contained" disabled={busy || !(data.rows.some((r) => !locked(r.status) && value(r).target.trim()))} startIcon={<Send size={15} />}
                onClick={() => { if (window.confirm("Save and submit every entered target for approval? Submitted targets cannot be edited until they are returned.")) save(data.rows.filter((r) => !locked(r.status) && value(r).target.trim()), true); }}>Save all &amp; submit</Button>
            </>}
          </div>
          {!data.rows.length ? <Alert severity="info">No KPA is assigned to this employee for {data.cycle.name}. Assign KPA roles in Users &amp; Roles first.</Alert> : (
            <div className="table-scroll"><table className="preview-table target-table"><thead><tr>
              <th>KPA</th><th>UoM</th><th>Weightage</th><th>Annual target</th><th>Remarks</th><th>Status</th><th>Supporting documents</th><th>Actions</th>
            </tr></thead><tbody>
              {rows.map((r) => {
                const v = value(r), editable = data.can_edit && !locked(r.status) && !r.source;
                return <tr key={r.plan_id} className={changed(r) ? "target-dirty" : ""}>
                  <td data-label="KPA"><strong>{r.kpa_name}</strong><small className="muted"> {r.kpa_code}</small></td>
                  <td data-label="UoM">{r.unit}</td>
                  <td data-label="Weightage">{r.weightage ? `${r.weightage}%` : "—"}</td>
                  <td data-label="Annual target">{editable ? <TextField size="small" value={v.target} placeholder="Enter target" inputProps={{ maxLength: 200, "aria-label": `Annual target for ${r.kpa_code}` }} onChange={(e) => setEdits({ ...edits, [r.plan_id]: { ...v, target: e.target.value } })} /> : <strong>{r.target ?? "—"}</strong>}</td>
                  <td data-label="Remarks">{editable ? <TextField size="small" multiline maxRows={3} value={v.remarks} placeholder="Optional" inputProps={{ maxLength: 2000, "aria-label": `Remarks for ${r.kpa_code}` }} onChange={(e) => setEdits({ ...edits, [r.plan_id]: { ...v, remarks: e.target.value } })} /> : (r.remarks || "—")}</td>
                  <td data-label="Status"><Chip size="small" color={STATUS[r.status]?.color || "default"} label={STATUS[r.status]?.label || r.status} />
                    {r.source && <Tooltip title="Inherited from the Role–KPA–Target Master: change it there, or through an employee exception"><Chip size="small" variant="outlined" color="primary" sx={{ ml: .5 }} label={r.source === "Role" ? `Role master v${r.master_version}` : r.source === "Exception" ? "Approved exception" : "Kept from before the master"} /></Tooltip>}
                    {r.status === "Returned" && r.return_reason && <small className="target-return">Correction: {r.return_reason}</small>}
                    {r.updated_by && <small className="muted target-meta">{r.updated_by} · {r.updated_at ? new Date(r.updated_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : ""}</small>}</td>
                  <td data-label="Supporting documents">
                    {r.documents.map((d) => <div key={d.id} className="target-doc">
                      <span title={`${d.uploaded_by || ""} · ${d.uploaded_at ? new Date(d.uploaded_at).toLocaleString("en-IN") : ""}`}>{d.file_name}</span>
                      {PREVIEW.includes(d.media_type) && <Tooltip title="Preview"><IconButton size="small" onClick={() => showPreview(d)} aria-label={`Preview ${d.file_name}`}><Eye size={15} /></IconButton></Tooltip>}
                      <Tooltip title="Download"><IconButton size="small" onClick={() => run(async () => { await download(`/performance/targets/annual/documents/${d.id}/download`, d.file_name); return `Downloaded ${d.file_name}`; })} aria-label={`Download ${d.file_name}`}><Download size={15} /></IconButton></Tooltip>
                      {editable && <Tooltip title="Remove"><IconButton size="small" color="error" aria-label={`Remove ${d.file_name}`} onClick={() => { if (window.confirm(`Remove ${d.file_name}? Its history is kept.`)) run(async () => (await api.delete(`/performance/targets/annual/documents/${d.id}`)).data.message); }}><Trash2 size={15} /></IconButton></Tooltip>}
                    </div>)}
                    {!r.documents.length && <span className="muted">No document</span>}
                    {data.can_edit && r.status !== "Approved" && <Button size="small" startIcon={<Paperclip size={14} />} disabled={busy} onClick={() => { uploadFor.current = r; fileInput.current?.click(); }}>Upload</Button>}
                  </td>
                  <td data-label="Actions"><div className="target-actions">
                    {editable && <Button size="small" disabled={busy || !changed(r)} startIcon={<Save size={14} />} onClick={() => save([r], false)}>Save draft</Button>}
                    {data.can_edit && (r.status === "Draft" || r.status === "Returned") && !changed(r) && r.target && <Button size="small" disabled={busy} startIcon={<Send size={14} />} onClick={() => decide(r, "submit")}>Submit</Button>}
                    {data.can_decide && !isMe && r.status === "Submitted" && <Button size="small" color="success" disabled={busy} startIcon={<CheckCircle2 size={14} />} onClick={() => decide(r, "approve")}>Approve</Button>}
                    {data.can_decide && !isMe && (r.status === "Submitted" || r.status === "Approved") && <Button size="small" color="warning" disabled={busy} startIcon={<RotateCcw size={14} />} onClick={() => { setReturning(r); setReason(""); }}>Return for correction</Button>}
                  </div></td>
                </tr>;
              })}
            </tbody></table></div>
          )}
          <p className="muted target-note">Each KPA can have only one annual target per employee and financial year. Monthly targets and the Excel template upload remain available below.</p>
        </>}
        <input ref={fileInput} type="file" hidden multiple onChange={(e) => { const files = Array.from(e.target.files || []); if (uploadFor.current && files.length) upload(uploadFor.current, files); e.target.value = ""; }} />
      </div>
      <Dialog open={!!returning} onClose={() => !busy && setReturning(null)} fullWidth maxWidth="sm">
        <DialogTitle>Return target for correction · {returning?.kpa_code}</DialogTitle>
        <DialogContent sx={{ pt: "8px !important" }}><TextField autoFocus fullWidth multiline minRows={2} required label="Correction needed" value={reason} onChange={(e) => setReason(e.target.value)} inputProps={{ maxLength: 2000 }} /></DialogContent>
        <DialogActions><Button disabled={busy} onClick={() => setReturning(null)}>Cancel</Button><Button color="warning" variant="contained" disabled={busy || reason.trim().length < 3} onClick={() => { const r = returning!; setReturning(null); decide(r, "return", reason.trim()); }}>Return</Button></DialogActions>
      </Dialog>
      {preview && <Dialog open onClose={() => setPreview(null)} maxWidth="lg" fullWidth>
        <DialogTitle>{preview.name}</DialogTitle>
        <DialogContent>{preview.type.startsWith("image/") ? <img src={preview.url} alt={preview.name} style={{ maxWidth: "100%" }} /> : <iframe title={preview.name} src={preview.url} style={{ width: "100%", height: "70vh", border: 0 }} />}</DialogContent>
        <DialogActions><Button onClick={() => setPreview(null)}>Close preview</Button></DialogActions>
      </Dialog>}
    </>
  );
}
