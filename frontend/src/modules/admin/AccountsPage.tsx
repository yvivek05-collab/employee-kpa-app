import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Button,
  Chip,
  ListSubheader,
  MenuItem,
  TextField,
} from "@mui/material";
import { get, api, errorMessage } from "../../api/client";
import { PasswordField, passwordValid } from "../../components/PasswordField";
import type { RecordRow, Page } from "../../types";

type Grant = { role_id: string; role: string; scope: string; builtin?: boolean };
type Security = {
  roles: { id: string; name: string; custom: boolean; permissions?: string[] }[];
  accounts: { id: string; employee_id: string | null; grants: Grant[] }[];
};
// Built-in roles offered here and the data scope each one is granted with. Reporting Officer and
// Structure Approver are not roles: reporting officers are chosen in Organisation Structure, and
// structure approval belongs to Department Heads (alternates: Organisation Structure → Structure Approvers).
const reviewRoles: Record<string, { scope: string; label: string }> = {
  "Project Manager": { scope: "reports", label: "Project Manager · enters project actuals for own projects" },
  "Department Head": { scope: "department", label: "Department Head · reviews own department" },
};
const scopeLabel: Record<string, string> = {
  self: "own KPAs",
  reports: "direct reports",
  department: "department",
  organization: "organisation",
};

export function AccountsPage() {
  const cache = useQueryClient();
  const [page, setPage] = useState(1);
  const security = useQuery({
    queryKey: ["security"],
    queryFn: () => get<Security>("/performance/workflow/security"),
  });
  const [search, setSearch] = useState(""),
    [employee, setEmployee] = useState<RecordRow | null>(null),
    [roleId, setRoleId] = useState(""),
    [newPassword, setNewPassword] = useState(""),
    [message, setMessage] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const account = security.data?.accounts.find((a) => a.employee_id === employee?.id);
  const kpaRoles = security.data?.roles.filter((role) => role.custom) || [];
  const accessRoles = security.data?.roles.filter((role) => !role.custom && role.name in reviewRoles) || [];
  // Every employee is loaded once (100 per request) so each column can be filtered (2026-11-21).
  const { data: allEmployees } = useQuery({
    queryKey: ["account-employees-all"],
    queryFn: async () => {
      const out: RecordRow[] = [];
      for (let p = 1; p < 200; p++) {
        const r = await get<Page<RecordRow>>("/employees", { page: p, page_size: 100 });
        out.push(...r.items);
        if (r.items.length < 100) break;
      }
      return out;
    },
  });
  const [filters, setFilters] = useState<Record<string, string>>({});
  const rolesText = (id: unknown) => security.data?.accounts.find((a) => a.employee_id === id)?.grants.map((g) => `${g.role} (${scopeLabel[g.scope] || g.scope})`).join(", ") || "Not assigned";
  const cell = (r: RecordRow, key: string) => key === "roles" ? rolesText(r.id) : String(r[key] ?? "");
  const choices = (key: string) => [...new Set((allEmployees || []).flatMap((r) => {
    if (key !== "roles") return [cell(r, key)];
    const grants = security.data?.accounts.find((a) => a.employee_id === r.id)?.grants || [];
    return grants.length ? grants.map((g) => g.role) : ["Not assigned"];
  }).filter(Boolean))].sort((a, b) => a.localeCompare(b));
  const filtered = (allEmployees || []).filter((r) => {
    const q = search.trim().toLowerCase();
    if (q && !`${r.employee_number} ${r.full_name}`.toLowerCase().includes(q)) return false;
    return Object.entries(filters).every(([k, v]) => {
      if (!v) return true;
      if (k === "employee_number" || k === "full_name") return cell(r, k).toLowerCase().includes(v.trim().toLowerCase());
      if (k === "roles") {
        const grants = security.data?.accounts.find((a) => a.employee_id === r.id)?.grants || [];
        return v === "Not assigned" ? !grants.length : grants.some((g) => g.role === v);
      }
      return cell(r, k) === v;
    });
  });
  const PAGE = 30;
  const employees = allEmployees ? { items: filtered.slice((page - 1) * PAGE, page * PAGE) } : undefined;
  const setFilter = (k: string, v: string) => { setFilters((f) => ({ ...f, [k]: v })); setPage(1); };
  const close = () => {
    if (!busy) setEmployee(null);
  };
  const run = async (action: () => Promise<string>) => {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      setMessage(await action());
      await cache.invalidateQueries();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const assign = () =>
    run(async () => {
      const role = security.data!.roles.find((r) => r.id === roleId)!;
      // Project Manager / Department Head became custom roles (2026-11-20) and keep their data scope —
      // but a role recreated as a plain KPA role (only performance.view / .manage) is always "own KPAs".
      const perms = role.permissions || [];
      const kpaOnly = role.custom && perms.length > 0 && perms.every((p) => p === "performance.view" || p === "performance.manage");
      const scope = (!kpaOnly && reviewRoles[role.name]?.scope) || "self";
      setRoleId("");
      if (account) {
        await api.post(`/performance/workflow/security/accounts/${account.id}/grant`, { role_id: role.id, scope });
        return `${role.name} assigned.`;
      }
      await api.post("/accounts", { role_id: role.id, scope, employee_id: employee!.id });
      return "Account created. Login ID and first password are the employee's SAIL Personal Number; a new password must be set at first sign-in.";
    });
  const remove = (grant: Grant) =>
    run(async () => {
      await api.delete(`/performance/workflow/security/accounts/${account!.id}/roles/${grant.role_id}`);
      return `${grant.role} removed. Saved KPA records are kept.`;
    });
  const resetPassword = () =>
    run(async () => {
      const password = newPassword.trim();
      await api.post(`/performance/workflow/security/accounts/${account!.id}/reset-password`, password ? { password } : {});
      setNewPassword("");
      return password
        ? "Password changed. The employee signs in with it once and must then set their own."
        : "Password reset to the employee's SAIL Personal Number. They must set their own at next sign-in.";
    });
  return (
    <>
      <div className="content-card">
        <h2>Employee Master</h2>
        {message && !employee && <Alert severity="success">{message}</Alert>}
        <TextField
          label="Search SAIL Personal No. / employee name"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
          fullWidth
          size="small"
        />
        {employees === undefined && <p>Loading employees…</p>}
        {security.error && <Alert severity="error">{errorMessage(security.error)}</Alert>}
        <div className="table-scroll">
          <table className="preview-table">
            <thead>
              <tr>
                <th>SAIL Personal No.</th>
                <th>Employee Name</th>
                <th>Department</th>
                <th>Designation</th>
                <th>Assigned roles</th>
                <th>Action</th>
              </tr>
              <tr>
                {(["employee_number", "full_name", "department_name", "designation_name", "roles"] as const).map((k) => (
                  <th key={k} style={{ fontWeight: 400 }}>
                    {k === "employee_number" || k === "full_name"
                      ? <TextField size="small" fullWidth placeholder="Filter" value={filters[k] || ""} onChange={(e) => setFilter(k, e.target.value)} inputProps={{ "aria-label": `Filter ${k}` }} />
                      : <TextField select size="small" fullWidth value={filters[k] || ""} onChange={(e) => setFilter(k, e.target.value)} SelectProps={{ displayEmpty: true, MenuProps: { PaperProps: { style: { maxHeight: 360 } } } }} inputProps={{ "aria-label": `Filter ${k}` }}>
                          <MenuItem value="">All</MenuItem>
                          {choices(k).map((v) => <MenuItem key={v} value={v}>{v}</MenuItem>)}
                        </TextField>}
                  </th>
                ))}
                <th>{Object.values(filters).some(Boolean) && <Button size="small" onClick={() => { setFilters({}); setPage(1); }}>Clear</Button>}</th>
              </tr>
            </thead>
            <tbody>
              {employees?.items.map((r) => {
                const a = security.data?.accounts.find((a) => a.employee_id === r.id);
                return (
                  <tr key={String(r.id)}>
                    <td>{String(r.employee_number || "")}</td>
                    <td>{String(r.full_name || "")}</td>
                    <td>{String(r.department_name || "")}</td>
                    <td>{String(r.designation_name || "")}</td>
                    <td>{a?.grants.map((g) => `${g.role} (${scopeLabel[g.scope] || g.scope})`).join(", ") || "Not assigned"}</td>
                    <td>
                      <Button
                        disabled={busy || security.isPending || !!security.error}
                        onClick={() => {
                          setEmployee(r);
                          setRoleId("");
                          setNewPassword("");
                          setMessage("");
                          setError("");
                        }}
                      >
                        Manage roles &amp; password
                      </Button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        {employees?.items.length === 0 && <p>No employees found in Employee Master.</p>}
        <Button disabled={page === 1} onClick={() => setPage((p) => p - 1)}>Previous</Button>
        <span>Page {page}</span>
        <Button disabled={page * PAGE >= filtered.length} onClick={() => setPage((p) => p + 1)}>Next</Button>
        <span className="muted" style={{ marginLeft: 8 }}>{filtered.length} of {allEmployees?.length ?? 0} employees</span>
      </div>
      <Dialog open={!!employee} onClose={close} fullWidth maxWidth="sm" aria-labelledby="manage-roles-title">
        <DialogTitle id="manage-roles-title">
          Manage roles &amp; password · {employee ? `${employee.full_name} · ${employee.employee_number}` : ""}
        </DialogTitle>
        <DialogContent sx={{ display: "flex", flexDirection: "column", gap: 2, pt: 1 }}>
          {error && <Alert severity="error">{error}</Alert>}
          {message && <Alert severity="success">{message}</Alert>}
          <div>
            <strong>Current roles</strong>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 8 }}>
              {account?.grants.map((g) => (
                <Chip
                  key={g.role_id}
                  label={`${g.role} (${scopeLabel[g.scope] || g.scope})`}
                  disabled={busy}
                  title={g.builtin ? "Admin access is managed by the Super Admin" : undefined}
                  onDelete={g.builtin ? undefined : () => {
                    // Removing ends the KPA assignment, so ask first.
                    if (window.confirm(`Remove ${g.role} from this employee? KPAs under this role end today; saved records are kept.`))
                      remove(g);
                  }}
                  aria-label={`${g.role}. Press delete to remove`}
                />
              ))}
              {!account?.grants.length && <span className="muted">No role assigned yet.</span>}
            </div>
          </div>
          <TextField
            select
            label="Add role"
            value={roleId}
            onChange={(e) => setRoleId(e.target.value)}
            helperText="KPA roles give the employee the KPAs linked to that role. Reporting officers are set in Organisation Structure (not as a role) and review their direct reports automatically; Department Heads approve organisation structure versions."
          >
            <ListSubheader>KPA roles</ListSubheader>
            {!kpaRoles.length && <MenuItem disabled value="">Create a role in Role Creation first</MenuItem>}
            {kpaRoles.map((r) => (
              <MenuItem key={r.id} value={r.id}>{r.name}</MenuItem>
            ))}
            {accessRoles.length > 0 && <ListSubheader>Project &amp; review roles</ListSubheader>}
            {accessRoles.map((r) => (
              <MenuItem key={r.id} value={r.id}>{reviewRoles[r.name].label}</MenuItem>
            ))}
          </TextField>
          {account && (
            <div className="details" style={{ marginTop: 4, paddingTop: 16 }}>
              <strong>Sign-in password</strong>
              <div style={{ display: "flex", gap: 8, alignItems: "flex-start", marginTop: 10 }}>
                <PasswordField
                  label="New password (optional)"
                  autoComplete="new-password"
                  value={newPassword}
                  onChange={setNewPassword}
                  showRules
                  helperText="Leave blank to reset to the SAIL Personal Number. Otherwise use 12+ characters with uppercase, lowercase, a number and a symbol."
                  slotProps={{ htmlInput: { maxLength: 256 } }}
                />
                <Button
                  variant="outlined"
                  disabled={busy || (!!newPassword.trim() && !passwordValid(newPassword.trim()))}
                  onClick={resetPassword}
                  sx={{ whiteSpace: "nowrap", flexShrink: 0 }}
                >
                  {newPassword.trim() ? "Change password" : "Reset password"}
                </Button>
              </div>
            </div>
          )}
        </DialogContent>
        <DialogActions>
          <Button disabled={busy} onClick={close}>Close</Button>
          <Button variant="contained" disabled={busy || !roleId} onClick={assign}>
            {busy ? "Saving…" : "Add role"}
          </Button>
        </DialogActions>
      </Dialog>
    </>
  );
}
