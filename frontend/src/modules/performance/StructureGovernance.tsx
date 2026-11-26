import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, TextField } from "@mui/material";
import { ShieldCheck, UserPlus } from "lucide-react";
import { api, get, errorMessage } from "../../api/client";
import { Lookup } from "../../components/ResourcePage";

type Card = { id: string; name: string; employee_number: string; designation: string; department: string } | null;
const who = (c: Card) => (c ? `${c.name} · ${c.employee_number}` : "—");
const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "—");

/** Structure approval authority: Department Heads by default, plus alternates chosen by a
 *  Company Admin / Super Admin. Every assignment and removal goes to the authority change log. */
export function StructureApprovers() {
  const cache = useQueryClient();
  const query = useQuery({
    queryKey: ["structure-approvers"],
    queryFn: () => get<{ alternates: { id: string; employee: Card; reason: string; assigned_by: string; assigned_at: string }[]; department_heads: NonNullable<Card>[]; can_manage: boolean }>("/performance/people/structure-approvers"),
  });
  const [adding, setAdding] = useState(false), [employee, setEmployee] = useState(""), [reason, setReason] = useState("");
  const [removing, setRemoving] = useState<{ id: string; name: string } | null>(null);
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [notice, setNotice] = useState("");
  const run = async (fn: () => Promise<string>) => {
    setBusy(true); setError("");
    try { setNotice(await fn()); setAdding(false); setRemoving(null); setReason(""); setEmployee(""); await cache.invalidateQueries(); }
    catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
  const data = query.data;
  return (
    <section className="content-card">
      <h3 style={{ marginTop: 0, display: "flex", gap: 8, alignItems: "center" }}><ShieldCheck size={18} /> Structure Approvers</h3>
      <p className="muted">Organisation structure versions are approved by the <strong>Department Heads</strong> by default. A Company Admin or Super Admin can add an alternate Structure Approver when required. Administrators can always approve as an override.</p>
      {notice && <Alert severity="success" onClose={() => setNotice("")}>{notice}</Alert>}
      {(error && !adding && !removing) || query.error ? <Alert severity="error">{error || errorMessage(query.error)}</Alert> : null}
      {query.isLoading && <CircularProgress size={22} />}
      {data && <>
        <h4>Department Heads (default approvers)</h4>
        {data.department_heads.length ? <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>{data.department_heads.map((h) => <Chip key={h.id} label={`${h.name} · ${h.department || h.designation}`} />)}</div>
          : <p className="muted">No Department Head is identified in the published organisation chart yet.</p>}
        <h4 style={{ display: "flex", alignItems: "center", gap: 8 }}>Alternate Structure Approvers
          {data.can_manage && <Button size="small" startIcon={<UserPlus size={15} />} onClick={() => { setAdding(true); setError(""); }}>Assign alternate approver</Button>}</h4>
        <div className="table-scroll"><table className="preview-table"><thead><tr><th>Employee</th><th>Reason</th><th>Assigned by</th><th>Assigned on</th>{data.can_manage && <th>Action</th>}</tr></thead><tbody>
          {data.alternates.map((a) => <tr key={a.id}><td>{who(a.employee)}</td><td>{a.reason}</td><td>{a.assigned_by}</td><td>{when(a.assigned_at)}</td>
            {data.can_manage && <td><Button color="error" size="small" onClick={() => { setRemoving({ id: a.id, name: a.employee?.name || "" }); setError(""); }}>Remove</Button></td>}</tr>)}
          {!data.alternates.length && <tr><td colSpan={5} className="muted">No alternate approver assigned.</td></tr>}
        </tbody></table></div>
      </>}
      <Dialog open={adding} onClose={() => !busy && setAdding(false)} fullWidth maxWidth="sm">
        <DialogTitle>Assign alternate Structure Approver</DialogTitle>
        <DialogContent sx={{ display: "flex", flexDirection: "column", gap: 2, pt: "8px !important" }}>
          {error && <Alert severity="error">{error}</Alert>}
          <Lookup field={{ key: "employee", label: "Employee", lookup: "/employees", required: true }} value={employee} onChange={setEmployee} />
          <TextField required label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} inputProps={{ maxLength: 2000 }} helperText="At least 3 characters. Recorded in the authority change log." />
        </DialogContent>
        <DialogActions><Button disabled={busy} onClick={() => setAdding(false)}>Cancel</Button>
          <Button variant="contained" disabled={busy || !employee || reason.trim().length < 3} onClick={() => run(async () => (await api.post("/performance/people/structure-approvers", { employee_id: employee, reason: reason.trim() })).data.message)}>Assign</Button></DialogActions>
      </Dialog>
      <Dialog open={!!removing} onClose={() => !busy && setRemoving(null)} fullWidth maxWidth="sm">
        <DialogTitle>Remove {removing?.name} as alternate Structure Approver?</DialogTitle>
        <DialogContent sx={{ pt: "8px !important" }}>
          {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
          <TextField fullWidth required label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} inputProps={{ maxLength: 2000 }} />
        </DialogContent>
        <DialogActions><Button disabled={busy} onClick={() => setRemoving(null)}>Cancel</Button>
          <Button color="error" variant="contained" disabled={busy || reason.trim().length < 3} onClick={() => run(async () => (await api.post(`/performance/people/structure-approvers/${removing!.id}/remove`, { reason: reason.trim() })).data.message)}>Remove</Button></DialogActions>
      </Dialog>
    </section>
  );
}

/** Organisation Structure creation / editing rights: Admin, plus the employees Admin nominates here
 *  (one or many). Every nomination and removal goes to the authority change log and the audit log. */
export function StructureEditors() {
  const cache = useQueryClient();
  const query = useQuery({
    queryKey: ["structure-editors"],
    queryFn: () => get<{ editors: { id: string; employee: Card; reason: string; assigned_by: string; assigned_at: string }[]; can_manage: boolean }>("/performance/people/structure-editors"),
  });
  const [adding, setAdding] = useState(false), [employee, setEmployee] = useState(""), [reason, setReason] = useState("");
  const [removing, setRemoving] = useState<{ id: string; name: string } | null>(null);
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [notice, setNotice] = useState("");
  const run = async (fn: () => Promise<string>) => {
    setBusy(true); setError("");
    try { setNotice(await fn()); setAdding(false); setRemoving(null); setReason(""); setEmployee(""); await cache.invalidateQueries({ queryKey: ["structure-editors"] }); }
    catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
  const data = query.data;
  return (
    <section className="content-card">
      <h3 style={{ marginTop: 0, display: "flex", gap: 8, alignItems: "center" }}><ShieldCheck size={18} /> Structure Editors</h3>
      <p className="muted">Only <strong>Admin</strong> and the employees nominated by Admin can create and edit the Organisation Structure (units, positions, reporting hierarchy and versions). Admin can nominate one or several employees and remove them at any time.</p>
      {notice && <Alert severity="success" onClose={() => setNotice("")}>{notice}</Alert>}
      {(error && !adding && !removing) || query.error ? <Alert severity="error">{error || errorMessage(query.error)}</Alert> : null}
      {query.isLoading && <CircularProgress size={22} />}
      {data && <>
        <h4 style={{ display: "flex", alignItems: "center", gap: 8 }}>Nominated employees
          {data.can_manage && <Button size="small" startIcon={<UserPlus size={15} />} onClick={() => { setAdding(true); setError(""); }}>Nominate employee</Button>}</h4>
        <div className="table-scroll"><table className="preview-table"><thead><tr><th>Employee</th><th>Reason</th><th>Nominated by</th><th>Nominated on</th>{data.can_manage && <th>Action</th>}</tr></thead><tbody>
          {data.editors.map((a) => <tr key={a.id}><td>{who(a.employee)}</td><td>{a.reason}</td><td>{a.assigned_by}</td><td>{when(a.assigned_at)}</td>
            {data.can_manage && <td><Button color="error" size="small" onClick={() => { setRemoving({ id: a.id, name: a.employee?.name || "" }); setError(""); }}>Remove</Button></td>}</tr>)}
          {!data.editors.length && <tr><td colSpan={5} className="muted">No employee nominated. Only Admin can edit the structure.</td></tr>}
        </tbody></table></div>
      </>}
      <Dialog open={adding} onClose={() => !busy && setAdding(false)} fullWidth maxWidth="sm">
        <DialogTitle>Nominate a Structure Editor</DialogTitle>
        <DialogContent sx={{ display: "flex", flexDirection: "column", gap: 2, pt: "8px !important" }}>
          {error && <Alert severity="error">{error}</Alert>}
          <Lookup field={{ key: "employee", label: "Employee", lookup: "/employees", required: true }} value={employee} onChange={setEmployee} />
          <TextField required label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} inputProps={{ maxLength: 2000 }} helperText="At least 3 characters. Recorded in the authority change log." />
        </DialogContent>
        <DialogActions><Button disabled={busy} onClick={() => setAdding(false)}>Cancel</Button>
          <Button variant="contained" disabled={busy || !employee || reason.trim().length < 3} onClick={() => run(async () => (await api.post("/performance/people/structure-editors", { employee_id: employee, reason: reason.trim() })).data.message)}>Nominate</Button></DialogActions>
      </Dialog>
      <Dialog open={!!removing} onClose={() => !busy && setRemoving(null)} fullWidth maxWidth="sm">
        <DialogTitle>Remove {removing?.name} as Structure Editor?</DialogTitle>
        <DialogContent sx={{ pt: "8px !important" }}>
          {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
          <TextField fullWidth required label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} inputProps={{ maxLength: 2000 }} />
        </DialogContent>
        <DialogActions><Button disabled={busy} onClick={() => setRemoving(null)}>Cancel</Button>
          <Button color="error" variant="contained" disabled={busy || reason.trim().length < 3} onClick={() => run(async () => (await api.post(`/performance/people/structure-editors/${removing!.id}/remove`, { reason: reason.trim() })).data.message)}>Remove</Button></DialogActions>
      </Dialog>
    </section>
  );
}

type Change = { id: string; employee: Card; old_manager: Card; new_manager: Card; old_secondary: Card; new_secondary: Card; area_of_responsibility: string | null; effective_date: string | null; reason: string | null; source: string; changed_by: string; changed_at: string };
const SOURCE: Record<string, string> = { chart_drag: "Chart drag & drop", employee_edit: "Employee Edit", structure_save: "Save Structure" };

/** Read-only, append-only log of every reporting-officer change. */
export function ReportingChangeLog() {
  const [search, setSearch] = useState("");
  const query = useQuery({ queryKey: ["reporting-changes"], queryFn: () => get<Change[]>("/performance/people/reporting-changes", { limit: 1000 }) });
  const rows = (query.data || []).filter((r) => !search || `${who(r.employee)} ${who(r.old_manager)} ${who(r.new_manager)} ${r.changed_by} ${r.reason || ""}`.toLowerCase().includes(search.toLowerCase()));
  return (
    <section className="content-card">
      <h3 style={{ marginTop: 0 }}>Reporting Change Log</h3>
      <p className="muted">Every reporting-officer change with the previous and new officer, who changed it, when, the effective date and the reason. Entries cannot be edited or deleted.</p>
      <TextField size="small" label="Search employee, officer, changed by, reason" value={search} onChange={(e) => setSearch(e.target.value)} sx={{ mb: 1, minWidth: 320 }} />
      {query.error && <Alert severity="error">{errorMessage(query.error)}</Alert>}
      {query.isLoading && <CircularProgress size={22} />}
      <div className="table-scroll"><table className="preview-table"><thead><tr><th>Changed on</th><th>Employee</th><th>Previous reporting officer</th><th>New reporting officer</th><th>Area of responsibility</th><th>Effective date</th><th>Reason</th><th>Changed by</th><th>Source</th></tr></thead><tbody>
        {rows.map((r) => <tr key={r.id}>
          <td>{when(r.changed_at)}</td><td>{who(r.employee)}</td>
          <td>{who(r.old_manager)}{r.old_secondary ? <><br /><small>RO-2: {who(r.old_secondary)}</small></> : null}</td>
          <td><strong>{who(r.new_manager)}</strong>{r.new_secondary ? <><br /><small>RO-2: {who(r.new_secondary)}</small></> : null}</td>
          <td>{r.area_of_responsibility || "—"}</td><td>{r.effective_date || "—"}</td><td>{r.reason || "—"}</td><td>{r.changed_by}</td><td>{SOURCE[r.source] || r.source}</td>
        </tr>)}
        {!rows.length && !query.isLoading && <tr><td colSpan={9} className="muted">No reporting changes recorded yet.</td></tr>}
      </tbody></table></div>
    </section>
  );
}
