import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Autocomplete, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, TablePagination, TextField } from "@mui/material";
import { History, Pencil, Search } from "lucide-react";
import { api, get, errorMessage } from "../../api/client";
import { Heading } from "./EnterprisePage";
import type { Page, RecordRow } from "../../types";
import "./org-extras.css";

type Assigned = { assignment_id: string; project_id: string; code: string; name: string; role: string; effective_from: string };
type EmployeeRow = { id: string; name: string; employee_number: string; designation: string; department: string; projects: Assigned[] };
type HistoryRow = { id: string; project: string; code: string; action: string; effective_date: string; reason: string; changed_by: string; changed_at: string };
const ACTION: Record<string, string> = { created: "Assigned", released: "Removed", role_changed: "Role changed", changed: "Changed", updated: "Updated" };
const today = () => new Date().toLocaleDateString("en-CA");

/** Project Assignment: every employee with their current projects; an administrator picks one
 *  or several projects per employee (multi-select) and saves. History keeps every change. */
export function ProjectAssignmentBoard() {
  const cache = useQueryClient();
  const [search, setSearch] = useState(""), [term, setTerm] = useState("");
  useEffect(() => { const t = setTimeout(() => setTerm(search), 300); return () => clearTimeout(t); }, [search]);
  const [page, setPage] = useState(0), [size, setSize] = useState(25), [onlyUnassigned, setOnlyUnassigned] = useState("");
  const list = useQuery({ queryKey: ["assignment-overview", term], queryFn: () => get<EmployeeRow[]>("/performance/project-assignments/overview", { search: term }) });
  const projects = useQuery({ queryKey: ["all-projects-active"], queryFn: () => get<Page<RecordRow>>("/performance/projects", { page_size: 100 }) });
  const roles = useQuery({ queryKey: ["project-roles"], queryFn: () => get<Page<RecordRow>>("/performance/project-masters/roles", { page_size: 100 }) });
  const [editing, setEditing] = useState<EmployeeRow | null>(null), [history, setHistory] = useState<EmployeeRow | null>(null);
  const [notice, setNotice] = useState("");
  const rows = useMemo(() => (list.data || []).filter((r) => !onlyUnassigned || (onlyUnassigned === "none" ? !r.projects.length : r.projects.length > 0)), [list.data, onlyUnassigned]);
  const shown = rows.slice(page * size, page * size + size);
  return (
    <>
      <Heading title="Project Assignment" description="Search an employee, see their current projects and assign one or more projects. Every change is kept in the assignment history with its effective date, who changed it and when." />
      <div className="content-card">
        {notice && <Alert severity="success" onClose={() => setNotice("")} sx={{ mb: 2 }}>{notice}</Alert>}
        <div className="employee-list-filters" style={{ gridTemplateColumns: "minmax(240px, 2fr) minmax(180px, 1fr)" }}>
          <TextField size="small" label="Search employee name or SAIL Personal No." value={search} onChange={(e) => { setSearch(e.target.value); setPage(0); }} InputProps={{ startAdornment: <Search size={15} style={{ marginRight: 6 }} /> }} />
          <TextField size="small" select label="Show" value={onlyUnassigned} onChange={(e) => { setOnlyUnassigned(e.target.value); setPage(0); }}>
            <MenuItem value="">All employees</MenuItem><MenuItem value="some">With projects</MenuItem><MenuItem value="none">Without projects</MenuItem>
          </TextField>
        </div>
        {list.error && <Alert severity="error" sx={{ mt: 2 }}>{errorMessage(list.error)}</Alert>}
        {list.isLoading ? <CircularProgress size={24} sx={{ mt: 2 }} /> : (
          <div className="table-scroll"><table className="preview-table employee-list-table" style={{ marginTop: 10 }}><thead><tr><th>Employee</th><th>SAIL Personal No.</th><th>Department</th><th>Current projects</th><th>Actions</th></tr></thead><tbody>
            {shown.map((r) => <tr key={r.id} style={{ cursor: "default" }}>
              <td data-label="Employee"><strong>{r.name}</strong><br /><small className="muted">{r.designation}</small></td>
              <td data-label="SAIL Personal No.">{r.employee_number}</td>
              <td data-label="Department">{r.department || "—"}</td>
              <td data-label="Current projects">{r.projects.length ? <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>{r.projects.map((p) => <Chip key={p.assignment_id} size="small" label={p.name} title={`${p.code}${p.role ? ` · ${p.role}` : ""} · since ${p.effective_from}`} />)}</div> : <span className="muted">No project</span>}</td>
              <td data-label="Actions"><Button size="small" startIcon={<Pencil size={14} />} onClick={() => setEditing(r)}>Assign projects</Button><Button size="small" startIcon={<History size={14} />} onClick={() => setHistory(r)}>History</Button></td>
            </tr>)}
            {!shown.length && <tr><td colSpan={5} className="muted" style={{ padding: 20 }}>No employees found.</td></tr>}
          </tbody></table></div>
        )}
        <TablePagination component="div" count={rows.length} page={page} rowsPerPage={size} rowsPerPageOptions={[25, 50, 100]} onPageChange={(_, p) => setPage(p)} onRowsPerPageChange={(e) => { setSize(Number(e.target.value)); setPage(0); }} />
      </div>
      {editing && <AssignDialog employee={editing} projects={(projects.data?.items || []).filter((p) => p.is_active !== false)} roles={roles.data?.items || []}
        onClose={() => setEditing(null)} onSaved={async (msg) => { setEditing(null); setNotice(msg); await cache.invalidateQueries(); }} />}
      {history && <HistoryDialog employee={history} onClose={() => setHistory(null)} />}
    </>
  );
}

function AssignDialog({ employee, projects, roles, onClose, onSaved }: { employee: EmployeeRow; projects: RecordRow[]; roles: RecordRow[]; onClose: () => void; onSaved: (msg: string) => void }) {
  const saved = Object.fromEntries(employee.projects.map((p) => [p.project_id, p]));
  const [chosen, setChosen] = useState<string[]>(employee.projects.map((p) => p.project_id));
  const [roleOf, setRoleOf] = useState<Record<string, string>>({});
  const [from, setFrom] = useState(today()), [to, setTo] = useState(""), [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  const { data: current } = useQuery({
    queryKey: ["employee-projects", employee.id],
    queryFn: () => get<Page<RecordRow>>("/performance/project-assignments", { employee_id: employee.id, status: "Active", page_size: 100 }),
  });
  const savedRole: Record<string, string> = Object.fromEntries((current?.items || []).map((a) => [String(a.project_id), String(a.role_id)]));
  const defaultRole = roles[0]?.id ? String(roles[0].id) : "";
  const role = (pid: string) => roleOf[pid] ?? savedRole[pid] ?? defaultRole;
  const added = chosen.filter((p) => !saved[p]), removed = Object.keys(saved).filter((p) => !chosen.includes(p));
  const changedRole = chosen.filter((p) => saved[p] && roleOf[p] && roleOf[p] !== savedRole[p]);
  const dirty = added.length + removed.length + changedRole.length > 0;
  const byId = new Map(projects.map((p) => [String(p.id), p]));
  const save = async () => {
    setBusy(true); setError("");
    try {
      await api.post("/performance/workflow/project-assignments/batch", {
        employee_id: employee.id, effective_from: from || null, effective_to: to || null, reason: reason.trim(),
        projects: chosen.map((project_id) => ({ project_id, role_id: role(project_id) })),
      });
      onSaved(`${employee.name}: ${added.length} project(s) added, ${removed.length} removed, ${changedRole.length} role change(s).`);
    } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
  return (
    <Dialog open onClose={() => !busy && onClose()} fullWidth maxWidth="md">
      <DialogTitle>Assign projects · {employee.name} · {employee.employee_number}</DialogTitle>
      <DialogContent sx={{ display: "flex", flexDirection: "column", gap: 2, pt: "8px !important" }}>
        {error && <Alert severity="error">{error}</Alert>}
        {!roles.length && <Alert severity="warning">No roles yet. Create roles in Users &amp; Roles first; a project assignment needs a role.</Alert>}
        <Autocomplete multiple options={projects.map((p) => String(p.id))} value={chosen} onChange={(_, v) => setChosen(v)}
          getOptionLabel={(id) => { const p = byId.get(id) || null; return p ? `${String(p.name)} · ${String(p.code)}` : saved[id]?.name || id; }}
          filterSelectedOptions renderInput={(params) => <TextField {...params} label="Projects" placeholder="Select one or more projects" helperText="Remove a chip to release the employee from that project." />} />
        {chosen.length > 0 && <div className="table-scroll"><table className="preview-table"><thead><tr><th>Project</th><th>Role</th><th>Change</th></tr></thead><tbody>
          {chosen.map((pid) => <tr key={pid}><td>{String(byId.get(pid)?.name || saved[pid]?.name || pid)}</td>
            <td><TextField select size="small" value={role(pid)} onChange={(e) => setRoleOf({ ...roleOf, [pid]: e.target.value })} sx={{ minWidth: 200 }}>
              {savedRole[pid] && !roles.some((r) => r.id === savedRole[pid]) && <MenuItem value={savedRole[pid]} disabled>{saved[pid]?.role || "Old role"}</MenuItem>}
              {roles.map((r) => <MenuItem key={String(r.id)} value={String(r.id)}>{String(r.name)}</MenuItem>)}
            </TextField></td>
            <td>{!saved[pid] ? <Chip size="small" color="success" label="New" /> : changedRole.includes(pid) ? <Chip size="small" color="info" label="Role changed" /> : <span className="muted">Unchanged</span>}</td></tr>)}
        </tbody></table></div>}
        {removed.length > 0 && <Alert severity="warning">Will be removed from: {removed.map((p) => saved[p].name).join(", ")}</Alert>}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: 12 }}>
          <TextField required type="date" label="Effective date" value={from} onChange={(e) => setFrom(e.target.value)} slotProps={{ inputLabel: { shrink: true } }} helperText="For added and removed projects" />
          <TextField type="date" label="Effective to (optional)" value={to} onChange={(e) => setTo(e.target.value)} slotProps={{ inputLabel: { shrink: true } }} helperText="End date for added projects" />
        </div>
        <TextField required label="Reason for change" value={reason} onChange={(e) => setReason(e.target.value)} inputProps={{ maxLength: 2000 }} helperText="At least 3 characters. Saved in the assignment history." />
      </DialogContent>
      <DialogActions><Button disabled={busy} onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={busy || !current || !dirty || reason.trim().length < 3 || ((added.length + removed.length) > 0 && !from) || chosen.some((p) => !role(p))} onClick={save}>{busy ? "Saving…" : "Save assignments"}</Button></DialogActions>
    </Dialog>
  );
}

function HistoryDialog({ employee, onClose }: { employee: EmployeeRow; onClose: () => void }) {
  const q = useQuery({ queryKey: ["assignment-history", employee.id], queryFn: () => get<HistoryRow[]>("/performance/project-assignments/history", { employee_id: employee.id }) });
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="md">
      <DialogTitle>Assignment history · {employee.name}</DialogTitle>
      <DialogContent>
        {q.error && <Alert severity="error">{errorMessage(q.error)}</Alert>}
        {q.isLoading ? <CircularProgress size={22} /> : <div className="table-scroll"><table className="preview-table"><thead><tr><th>Changed on</th><th>Project</th><th>Change</th><th>Effective date</th><th>Reason</th><th>Changed by</th></tr></thead><tbody>
          {(q.data || []).map((h) => <tr key={h.id}><td>{new Date(h.changed_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}</td><td>{h.project} <small className="muted">{h.code}</small></td><td>{ACTION[h.action] || h.action}</td><td>{h.effective_date}</td><td>{h.reason}</td><td>{h.changed_by}</td></tr>)}
          {!q.data?.length && <tr><td colSpan={6} className="muted">No assignment changes recorded.</td></tr>}
        </tbody></table></div>}
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Close</Button></DialogActions>
    </Dialog>
  );
}
