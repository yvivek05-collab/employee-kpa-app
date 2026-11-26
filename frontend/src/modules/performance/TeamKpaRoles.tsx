import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Chip, MenuItem, TextField } from "@mui/material";
import { api, get, errorMessage } from "../../api/client";

type Team = {
  employees: { id: string; employee_number: string; name: string; has_account: boolean; roles: { id: string; name: string }[] }[];
  roles: { id: string; name: string }[];
};

/** Reporting officers give KPA roles (from Role Creation) to their direct reportees. */
export function TeamKpaRoles() {
  const cache = useQueryClient();
  const team = useQuery({ queryKey: ["team-kpa-roles"], queryFn: () => get<Team>("/performance/workflow/team/roles") });
  const [choice, setChoice] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [notice, setNotice] = useState("");
  const run = async (action: () => Promise<string>) => {
    setBusy(true); setError(""); setNotice("");
    try { setNotice(await action()); await cache.invalidateQueries(); }
    catch (e) { setError(errorMessage(e)); }
    finally { setBusy(false); }
  };
  const grant = (employeeId: string, name: string) => run(async () => {
    const r = await api.post(`/performance/workflow/team/${employeeId}/roles`, { role_id: choice[employeeId] });
    setChoice((c) => ({ ...c, [employeeId]: "" }));
    return `${r.data.data.role} assigned to ${name}.` + (r.data.data.account_created ? " A login was created: ID and first password are the SAIL Personal Number, to be changed at first sign-in." : "");
  });
  const revoke = (employeeId: string, role: { id: string; name: string }, name: string) => {
    if (!window.confirm(`Remove ${role.name} from ${name}? Their saved KPA records are kept.`)) return;
    void run(async () => { await api.delete(`/performance/workflow/team/${employeeId}/roles/${role.id}`); return `${role.name} removed from ${name}.`; });
  };
  const data = team.data;
  return (
    <div className="content-card">
      <h2>Team KPA Roles</h2>
      <p className="muted">Give your direct reportees the KPA roles that carry their KPAs. Your reportees come from the published Organisation Structure, where you are their Reporting Officer 1 or 2. Project-wise KPAs appear once for each project assigned to them.</p>
      {team.error && <Alert severity="error">{errorMessage(team.error)}</Alert>}
      {error && <Alert severity="error">{error}</Alert>}
      {notice && <Alert severity="success" onClose={() => setNotice("")}>{notice}</Alert>}
      {team.isLoading && <p>Loading your team…</p>}
      {data && !data.employees.length && <Alert severity="info">No direct reportees found. They appear once the Organisation Structure naming you as their reporting officer is published.</Alert>}
      {data && !data.roles.length && <Alert severity="info">No KPA roles exist yet. Ask an administrator to create them in Users &amp; Roles → Role Creation.</Alert>}
      {data && data.employees.length > 0 && (
        <div className="table-scroll">
          <table className="preview-table">
            <thead><tr><th>SAIL Personal No.</th><th>Employee</th><th>KPA roles</th><th>Add KPA role</th></tr></thead>
            <tbody>
              {data.employees.map((e) => (
                <tr key={e.id}>
                  <td>{e.employee_number}</td>
                  <td>{e.name}{!e.has_account && <div className="muted">No login yet</div>}</td>
                  <td>{e.roles.length ? e.roles.map((r) => <Chip key={r.id} label={r.name} size="small" onDelete={busy ? undefined : () => revoke(e.id, r, e.name)} sx={{ mr: 0.5, mb: 0.5 }} />) : <span className="muted">None</span>}</td>
                  <td>
                    <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                      <TextField select size="small" label="KPA role" value={choice[e.id] || ""} disabled={busy || !data.roles.length} onChange={(ev) => setChoice((c) => ({ ...c, [e.id]: ev.target.value }))} sx={{ minWidth: 200 }}>
                        {data.roles.filter((r) => !e.roles.some((h) => h.id === r.id)).map((r) => <MenuItem key={r.id} value={r.id}>{r.name}</MenuItem>)}
                      </TextField>
                      <Button variant="contained" size="small" disabled={busy || !choice[e.id]} onClick={() => void grant(e.id, e.name)}>Assign</Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
