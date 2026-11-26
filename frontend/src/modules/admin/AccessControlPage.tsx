import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert, Dialog, DialogTitle, DialogContent, DialogActions,
  Button, Chip, IconButton, InputAdornment, MenuItem, TextField, Tooltip,
} from "@mui/material";
import { Pencil, Search, Trash2, Users } from "lucide-react";
import { get, api, errorMessage } from "../../api/client";

type Role = { id: string; name: string; custom: boolean; permissions: string[]; assigned_users: number; project_assignments: number };
type Security = {
  accounts: { id: string; name: string; email: string; active: boolean; grants: { role_id: string; role: string; scope: string }[] }[];
  roles: Role[];
  permissions: string[];
};
const norm = (value: string) => value.trim().replace(/\s+/g, " ").toLocaleLowerCase();

/** Role Creation: every role in the system, searchable; create, rename, reassign and delete custom roles. */
export function AccessControlPage() {
  const cache = useQueryClient();
  const { data, error, isLoading } = useQuery({ queryKey: ["security"], queryFn: () => get<Security>("/performance/workflow/security") });
  const [name, setName] = useState(""), [search, setSearch] = useState(""), [kind, setKind] = useState<"all" | "custom" | "system">("all");
  const [notice, setNotice] = useState(""), [busy, setBusy] = useState(false), [saveError, setSaveError] = useState("");
  const [renaming, setRenaming] = useState<Role | null>(null), [newName, setNewName] = useState("");
  const [deleting, setDeleting] = useState<Role | null>(null);
  const [reassigning, setReassigning] = useState<Role | null>(null), [target, setTarget] = useState("");
  const roles = data?.roles || [];
  const duplicate = (value: string, except?: string) => roles.find(r => r.id !== except && norm(r.name) === norm(value));
  const createDuplicate = name.trim() ? duplicate(name) : undefined;
  const renameDuplicate = renaming && newName.trim() ? duplicate(newName, renaming.id) : undefined;
  const shown = useMemo(() => roles
    .filter(r => kind === "all" || (kind === "custom") === r.custom)
    .filter(r => !search.trim() || norm(r.name).includes(norm(search)))
    .sort((a, b) => Number(b.custom) - Number(a.custom) || a.name.localeCompare(b.name)), [roles, kind, search]);
  const run = async (action: () => Promise<string>, after?: () => void) => {
    setBusy(true); setNotice(""); setSaveError("");
    try { const message = await action(); after?.(); setNotice(message); await cache.invalidateQueries(); }
    catch (e) { setSaveError(errorMessage(e)); }
    finally { setBusy(false); }
  };
  const inUse = (r: Role) => r.assigned_users + r.project_assignments;
  return (
    <>
      {error && <Alert severity="error">{errorMessage(error)}</Alert>}
      {notice && <Alert severity="success" onClose={() => setNotice("")} sx={{ mb: 2 }}>{notice}</Alert>}
      {saveError && !deleting && !renaming && !reassigning && <Alert severity="error" onClose={() => setSaveError("")} sx={{ mb: 2 }}>{saveError}</Alert>}
      <div className="role-admin-grid">
        <section className="content-card role-form">
          <h2 style={{ margin: 0 }}>Add Role</h2>
          <p className="muted" style={{ margin: 0 }}>New roles are KPA roles: employees given the role receive the KPAs linked to it. Names must be unique (case and spacing are ignored).</p>
          <TextField label="Role name" required disabled={busy} inputProps={{ maxLength: 45 }} value={name} onChange={e => setName(e.target.value)}
            error={!!createDuplicate} helperText={createDuplicate ? `"${createDuplicate.name}" already exists${createDuplicate.custom ? "" : " as a system role"}.` : `${name.trim().length}/45 characters, at least 2.`} />
          <Button variant="contained" disabled={busy || name.trim().length < 2 || !!createDuplicate}
            onClick={() => run(async () => { await api.post("/performance/workflow/security/roles", { name: name.trim() }); return `Role "${name.trim()}" added.`; }, () => setName(""))}>
            Save Role
          </Button>
        </section>
        <section className="content-card">
          <h2 style={{ marginTop: 0 }}>Existing Roles <Chip size="small" label={roles.length} /></h2>
          <div className="role-admin-toolbar">
            <TextField size="small" placeholder="Search roles…" value={search} onChange={e => setSearch(e.target.value)}
              slotProps={{ input: { startAdornment: <InputAdornment position="start"><Search size={16} /></InputAdornment> }, htmlInput: { "aria-label": "Search roles" } }} />
            <TextField size="small" select value={kind} onChange={e => setKind(e.target.value as typeof kind)} aria-label="Role type">
              <MenuItem value="all">All roles</MenuItem><MenuItem value="custom">Custom (KPA) roles</MenuItem>
            </TextField>
          </div>
          {isLoading && <p>Loading roles…</p>}
          <div className="table-scroll"><table className="preview-table"><thead><tr><th>Role</th><th>Type</th><th>Assigned employees</th><th>Project assignments</th><th>Actions</th></tr></thead><tbody>
            {shown.map(role => <tr key={role.id}>
              <td><strong>{role.name}</strong></td>
              <td><Chip size="small" variant="outlined" color={role.custom ? "primary" : "default"} label={role.custom ? "Custom (KPA)" : "System"} /></td>
              <td>{role.assigned_users}</td>
              <td>{role.project_assignments}</td>
              <td>{role.custom ? <div style={{ display: "flex", gap: 2 }}>
                <Tooltip title="Rename role"><IconButton aria-label={`Rename ${role.name}`} disabled={busy} onClick={() => { setRenaming(role); setNewName(role.name); setSaveError(""); }}><Pencil size={16} /></IconButton></Tooltip>
                <Tooltip title={inUse(role) ? "Move its employees to another role" : "Not assigned to anyone"}><span><IconButton aria-label={`Reassign employees of ${role.name}`} disabled={busy || !inUse(role)} onClick={() => { setReassigning(role); setTarget(""); setSaveError(""); }}><Users size={16} /></IconButton></span></Tooltip>
                <Tooltip title={inUse(role) ? "Reassign its employees before deleting" : "Delete role"}><span><IconButton aria-label={`Delete ${role.name}`} color="error" disabled={busy || !!inUse(role)} onClick={() => { setDeleting(role); setSaveError(""); }}><Trash2 size={16} /></IconButton></span></Tooltip>
              </div> : <span className="muted">Built-in · cannot be changed</span>}</td>
            </tr>)}
          </tbody></table></div>
          {!isLoading && !shown.length && <p className="muted">No roles match this search.</p>}
        </section>
      </div>

      <Dialog open={!!renaming} onClose={() => !busy && setRenaming(null)} fullWidth maxWidth="xs">
        <DialogTitle>Rename role</DialogTitle>
        <DialogContent>
          {saveError && <Alert severity="error" sx={{ mb: 2 }}>{saveError}</Alert>}
          <TextField autoFocus fullWidth sx={{ mt: 1 }} label="Role name" value={newName} inputProps={{ maxLength: 45 }} onChange={e => setNewName(e.target.value)}
            error={!!renameDuplicate} helperText={renameDuplicate ? `"${renameDuplicate.name}" already exists.` : "Only the name changes. Assigned employees, KPA links and permissions stay as they are."} />
        </DialogContent>
        <DialogActions><Button disabled={busy} onClick={() => setRenaming(null)}>Cancel</Button>
          <Button variant="contained" disabled={busy || newName.trim().length < 2 || !!renameDuplicate || newName.trim() === renaming?.name}
            onClick={() => renaming && run(async () => { await api.put(`/performance/workflow/security/roles/${renaming.id}`, { name: newName.trim() }); return `Role renamed to "${newName.trim()}".`; }, () => setRenaming(null))}>Save name</Button>
        </DialogActions>
      </Dialog>

      <Dialog open={!!reassigning} onClose={() => !busy && setReassigning(null)} fullWidth maxWidth="sm">
        <DialogTitle>Reassign employees of “{reassigning?.name}”</DialogTitle>
        <DialogContent>
          {saveError && <Alert severity="error" sx={{ mb: 2 }}>{saveError}</Alert>}
          <p>{reassigning?.assigned_users} employee login(s) and {reassigning?.project_assignments} active project assignment(s) will move to the role you choose. KPAs of the old role end today and the new role's KPAs apply; saved KPA records are kept.</p>
          <TextField select fullWidth label="Move to role" value={target} onChange={e => setTarget(e.target.value)}>
            {roles.filter(r => r.custom && r.id !== reassigning?.id).map(r => <MenuItem key={r.id} value={r.id}>{r.name}</MenuItem>)}
          </TextField>
          {roles.filter(r => r.custom && r.id !== reassigning?.id).length === 0 && <Alert severity="info" sx={{ mt: 2 }}>Create the new role first in Add Role.</Alert>}
        </DialogContent>
        <DialogActions><Button disabled={busy} onClick={() => setReassigning(null)}>Cancel</Button>
          <Button variant="contained" disabled={busy || !target}
            onClick={() => reassigning && run(async () => { const r = await api.post(`/performance/workflow/security/roles/${reassigning.id}/reassign`, { target_role_id: target }); const d = r.data.data; return `${d.accounts_moved} employee(s) and ${d.project_assignments_moved} project assignment(s) moved to "${d.target}". "${reassigning.name}" can now be deleted.`; }, () => setReassigning(null))}>Reassign</Button>
        </DialogActions>
      </Dialog>

      <Dialog open={!!deleting} onClose={() => !busy && setDeleting(null)}>
        <DialogTitle>Delete role?</DialogTitle>
        <DialogContent>
          {saveError && <Alert severity="error" sx={{ mb: 2 }}>{saveError}</Alert>}
          Delete “{deleting?.name}”? It is not assigned to any employee or project. Its KPA links are deactivated; historical performance records remain.
        </DialogContent>
        <DialogActions><Button disabled={busy} onClick={() => setDeleting(null)}>Cancel</Button>
          <Button color="error" variant="contained" disabled={busy}
            onClick={() => deleting && run(async () => { await api.delete(`/performance/workflow/security/roles/${deleting.id}`); return `Role "${deleting.name}" deleted.`; }, () => setDeleting(null))}>Delete Role</Button>
        </DialogActions>
      </Dialog>
    </>
  );
}
