import { useState } from 'react';
import { Tabs, Tab, Alert, Switch, CircularProgress, TextField } from '@mui/material';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api, get, errorMessage } from '../../api/client';
import { AccountsPage } from './AccountsPage';
import { AccessControlPage } from './AccessControlPage';
import { useAuth } from '../../context/AuthContext';
export function UserRoleManagement({ initialTab = 0 }: { initialTab?: number }) {
  const [tab, setTab] = useState(initialTab);
  // Role management can be switched off for Company Admins by the platform Super Admin.
  const rolesAllowed = useAuth().control("roles");
  return <>
    <div className="page-heading"><div><span className="eyebrow">ACCESS MANAGEMENT</span><h1>User &amp; Role Management</h1><p className="muted">Create roles, assign them to Employee Master employees, and link their KPAs.</p></div></div>
    <Tabs value={tab} onChange={(_,value:number)=>setTab(value)} aria-label="User and role management" sx={{mb:2}}>
      <Tab id="role-assign-tab" aria-controls="role-assign-panel" label="User Role Assign" />
      <Tab id="role-create-tab" aria-controls="role-create-panel" label="Role Creation" disabled={!rolesAllowed} sx={rolesAllowed ? undefined : { display: "none" }} />
      <Tab id="page-access-tab" aria-controls="page-access-panel" label="Dashboard & Reports Access" />
      <Tab id="authority-log-tab" aria-controls="authority-log-panel" label="Role & Authority Change Log" />
    </Tabs>
    <div role="tabpanel" hidden={tab!==0} id="role-assign-panel" aria-labelledby="role-assign-tab">{tab===0 && <AccountsPage/>}</div>
    <div role="tabpanel" hidden={tab!==1} id="role-create-panel" aria-labelledby="role-create-tab">{tab===1 && <AccessControlPage/>}</div>
    <div role="tabpanel" hidden={tab!==2} id="page-access-panel" aria-labelledby="page-access-tab">{tab===2 && <PageVisibility/>}</div>
    <div role="tabpanel" hidden={tab!==3} id="authority-log-panel" aria-labelledby="authority-log-tab">{tab===3 && <AuthorityLog/>}</div>
  </>;
}

type AuthorityRow = { id: string; kind: string; subject: string; employee_number: string | null; old_value: string | null; new_value: string | null; reason: string | null; changed_by: string; changed_at: string };
const KIND: Record<string, string> = { role_granted: 'Role assigned', role_removed: 'Role removed', role_scope_changed: 'Role scope changed', structure_approver_assigned: 'Structure Approver assigned', structure_approver_removed: 'Structure Approver removed' };
/** Read-only log of role and authority changes (who, old value, new value, by whom, when). */
function AuthorityLog() {
  const [search, setSearch] = useState('');
  const { data = [], isLoading, error } = useQuery({ queryKey: ['authority-changes'], queryFn: () => get<AuthorityRow[]>('/performance/people/authority-changes', { limit: 2000 }) });
  const rows = data.filter(r => !search || `${r.subject} ${r.employee_number || ''} ${r.old_value || ''} ${r.new_value || ''} ${r.changed_by}`.toLowerCase().includes(search.toLowerCase()));
  return <div className="content-card">
    <h2>Role &amp; Authority Change Log</h2>
    <p className="muted">Every role assignment, removal and Structure Approver change, with the old and new value, who made it and when. Entries cannot be edited or deleted.</p>
    <TextField size="small" label="Search employee, role, changed by" value={search} onChange={e => setSearch(e.target.value)} sx={{ mb: 1, minWidth: 300 }}/>
    {error && <Alert severity="error">{errorMessage(error)}</Alert>}
    {isLoading && <CircularProgress size={24} />}
    <div className="table-scroll"><table className="preview-table"><thead><tr><th>Date &amp; time</th><th>Employee / user</th><th>Change</th><th>Old value</th><th>New value</th><th>Reason</th><th>Changed by</th></tr></thead><tbody>
      {rows.map(r => <tr key={r.id}><td>{new Date(r.changed_at).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })}</td><td>{r.subject}{r.employee_number ? ` · ${r.employee_number}` : ''}</td><td>{KIND[r.kind] || r.kind}</td><td>{r.old_value || '—'}</td><td>{r.new_value || '—'}</td><td>{r.reason || '—'}</td><td>{r.changed_by || 'System'}</td></tr>)}
      {!rows.length && !isLoading && <tr><td colSpan={7} className="muted">No changes recorded yet.</td></tr>}
    </tbody></table></div>
  </div>;
}

type VisibilityAccount = { id: string; name: string; email: string | null; employee_id: string | null; display_unit: boolean; show_dashboard: boolean; show_reports: boolean; grants: { role: string }[] };
function PageVisibility() {
  const cache = useQueryClient();
  const { data, isLoading, error: loadError } = useQuery({
    queryKey: ['security'],
    queryFn: () => get<{ accounts: VisibilityAccount[] }>('/performance/workflow/security'),
  });
  const [saving, setSaving] = useState('');
  const [error, setError] = useState('');
  const update = async (account: VisibilityAccount, field: 'display_unit' | 'show_dashboard' | 'show_reports', checked: boolean) => {
    setSaving(account.id);
    setError('');
    try {
      await api.put(`/performance/workflow/security/accounts/${account.id}/page-visibility`, {
        ...(field === 'display_unit' ? { display_unit: checked } : {}),
        show_dashboard: field === 'show_dashboard' ? checked : account.show_dashboard,
        show_reports: field === 'show_reports' ? checked : account.show_reports,
      });
      await cache.invalidateQueries({ queryKey: ['security'] });
    } catch (cause) { setError(errorMessage(cause)); }
    finally { setSaving(''); }
  };
  return <div className="content-card">
    <h2>Dashboard &amp; Reports Access</h2>
    <p className="muted">Choose which sections each user can open. Changes take effect when the user refreshes or signs in again.</p>
    {(error || loadError) && <Alert severity="error">{error || errorMessage(loadError)}</Alert>}
    {isLoading && <CircularProgress size={24} />}
    <div className="table-scroll"><table className="preview-table"><thead><tr><th>User</th><th>Role</th><th>Dashboard</th><th>Reports &amp; Analytics</th><th>Digital Display</th></tr></thead><tbody>
      {data?.accounts.map(account => <tr key={account.id}>
        <td><strong>{account.name}</strong><br/><small>{account.email || 'Employee account'}</small></td>
        <td>{account.grants.map(grant => grant.role).join(', ') || 'No role'}</td>
        <td><Switch checked={account.show_dashboard} disabled={saving === account.id} inputProps={{ 'aria-label': `Show Dashboard to ${account.name}` }} onChange={(_, checked) => void update(account, 'show_dashboard', checked)} /></td>
        <td><Switch checked={account.show_reports} disabled={saving === account.id} inputProps={{ 'aria-label': `Show Reports and Analytics to ${account.name}` }} onChange={(_, checked) => void update(account, 'show_reports', checked)} /></td>
        <td><Switch checked={account.display_unit} disabled={saving === account.id} inputProps={{ 'aria-label': `Nominate ${account.name} for Digital Display` }} onChange={(_, checked) => void update(account, 'display_unit', checked)} /></td>
      </tr>)}
    </tbody></table></div>
  </div>;
}
