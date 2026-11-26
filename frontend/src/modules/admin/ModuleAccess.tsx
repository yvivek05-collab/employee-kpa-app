import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Autocomplete, CircularProgress, MenuItem, TextField } from "@mui/material";
import { companyNavigation, navigation, monitoringNavigation, mmNavigation, safetyNavigation, ppmNavigation, financeNavigation, type NavigationGroup } from "../../navigation";
import { api, get, errorMessage } from "../../api/client";

type Data = { roles: { id: string; name: string; users: number; modules: Record<string, string> }[]; templates: Record<string, string[]>; labels: Record<string, string> };

/** Administration → Module Access: Admin decides which roles see each suite module (Project Monitoring,
 *  Project MM, Project PPM, Safety) and at what level. Employees get roles in Users & Roles; a module
 *  without access is hidden from the employee's Home. Employee Appraisal is open to every employee. */
export function ModuleAccess() {
  const cache = useQueryClient();
  const { data, isLoading, error } = useQuery({ queryKey: ["module-access"], queryFn: () => get<Data>("/home/module-access") });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null), [busy, setBusy] = useState("");
  const save = async (role: string, module: string, template: string) => {
    setBusy(role + module);
    try { const r = await api.put(`/home/module-access/${role}`, { module, template }); setMsg({ ok: true, text: r.data.message }); await cache.invalidateQueries(); }
    catch (e) { setMsg({ ok: false, text: errorMessage(e) }); } finally { setBusy(""); }
  };
  const modules = Object.keys(data?.templates || {});
  return (
    <div data-page-eyebrow="Administration" data-page-title="Module Access" data-page-description="Allocate each module to roles; employees see only the modules of their roles">
      {msg && <Alert severity={msg.ok ? "success" : "error"} onClose={() => setMsg(null)} sx={{ mb: 2 }}>{msg.text}</Alert>}
      <section className="content-card">
        <p className="muted" style={{ marginTop: 0 }}>Choose the access level of every role for each module. "No access" hides the module from employees holding only that role. Administrators always have every module. Detailed rights can be adjusted in each module's own Admin page. Every change is recorded in the Audit Log.</p>
        {isLoading ? <CircularProgress size={24} /> : error ? <Alert severity="error">{errorMessage(error)}</Alert> : (
          <div className="table-scroll"><table className="preview-table">
            <thead><tr><th>Role</th><th>Users</th>{modules.map((m) => <th key={m}>{data!.labels[m] || m}</th>)}</tr></thead>
            <tbody>{data!.roles.map((r) => <tr key={r.id}>
              <td><strong>{r.name}</strong></td><td>{r.users}</td>
              {modules.map((m) => {
                const cur = r.modules[m] || "No access";
                const options = [...data!.templates[m], ...(cur === "Custom" ? ["Custom"] : [])];
                return <td key={m}><TextField select size="small" value={cur} disabled={busy === r.id + m} onChange={(e) => save(r.id, m, e.target.value)} sx={{ minWidth: 160 }}>
                  {options.map((o) => <MenuItem key={o} value={o} disabled={o === "Custom"}>{o}</MenuItem>)}</TextField></td>;
              })}
            </tr>)}
              {!data!.roles.length && <tr><td colSpan={modules.length + 2} className="muted">No roles yet. Create roles in Users & Roles.</td></tr>}</tbody>
          </table></div>
        )}
      </section>
      <PageVisibility />
    </div>
  );
}

type Vis = { rules: Record<string, { restricted: boolean; role_ids: string[] }>; roles: { id: string; name: string }[] };
const MODULE_MENUS: [string, NavigationGroup[]][] = [["Home (company)", companyNavigation], ["Employee Appraisal", navigation], ["Project Monitoring", monitoringNavigation],
  ["Project MM", mmNavigation], ["Project PPM", ppmNavigation], ["Safety", safetyNavigation], ["Project Finance", financeNavigation]];

/** Page (tab) visibility: for every menu page of every module, Admin chooses "everyone with access" or only selected roles. */
function PageVisibility() {
  const cache = useQueryClient();
  const { data, error } = useQuery({ queryKey: ["page-visibility"], queryFn: () => get<Vis>("/home/page-visibility") });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null), [mod, setMod] = useState(MODULE_MENUS[0][0]);
  const save = async (path: string, restricted: boolean, role_ids: string[]) => {
    try { const r = await api.put("/home/page-visibility", { path, restricted, role_ids }); setMsg({ ok: true, text: r.data.message }); await cache.invalidateQueries({ queryKey: ["page-visibility"] }); }
    catch (e) { setMsg({ ok: false, text: errorMessage(e) }); }
  };
  const groups = MODULE_MENUS.find(([m]) => m === mod)![1];
  const pages = groups.flatMap((g) => g.pages.map((p) => ({ ...p, group: g.title }))).filter((p, i, all) => all.findIndex((x) => x.to === p.to) === i);
  return (
    <section className="content-card" style={{ marginTop: 16 }}>
      <h3 style={{ marginTop: 0 }}>Page (tab) visibility</h3>
      <p className="muted">Choose who sees each menu page. "Everyone with access" keeps today's behaviour (the module and the role's rights decide). "Selected roles only" hides the page from everyone else; Admin always sees every page. Changes apply at the user's next sign-in or page refresh, and are recorded in the Audit Log.</p>
      {msg && <Alert severity={msg.ok ? "success" : "error"} onClose={() => setMsg(null)} sx={{ mb: 1 }}>{msg.text}</Alert>}
      <TextField select size="small" label="Module" value={mod} onChange={(e) => setMod(e.target.value)} sx={{ minWidth: 220, mb: 1 }}>
        {MODULE_MENUS.map(([m]) => <MenuItem key={m} value={m}>{m}</MenuItem>)}</TextField>
      {error ? <Alert severity="error">{errorMessage(error)}</Alert> : !data ? <CircularProgress size={22} /> : (
        <div className="table-scroll"><table className="preview-table">
          <thead><tr><th>Menu group</th><th>Page</th><th>Visible to</th><th>Roles</th></tr></thead>
          <tbody>{pages.map((p) => {
            const rule = data.rules[p.to] || { restricted: false, role_ids: [] };
            return <tr key={p.to}><td>{p.group}</td><td><strong>{p.label}</strong><div className="muted" style={{ fontSize: 12 }}>{p.to}</div></td>
              <td><TextField select size="small" value={rule.restricted ? "roles" : "all"} onChange={(e) => save(p.to, e.target.value === "roles", rule.role_ids)} sx={{ minWidth: 200 }}>
                <MenuItem value="all">Everyone with access</MenuItem><MenuItem value="roles">Selected roles only</MenuItem></TextField></td>
              <td style={{ minWidth: 280 }}>{rule.restricted ? <Autocomplete multiple size="small" options={data.roles.map((r) => r.id)} value={rule.role_ids}
                getOptionLabel={(id) => data.roles.find((r) => r.id === id)?.name || id} onChange={(_, ids) => save(p.to, true, ids)}
                renderInput={(x) => <TextField {...x} placeholder={rule.role_ids.length ? "" : "No role yet: Admin only"} />} /> : <span className="muted">—</span>}</td></tr>;
          })}</tbody>
        </table></div>
      )}
    </section>
  );
}
