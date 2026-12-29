import { CompletionCertificate } from "./CompletionCertificate";
import { Fragment, useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, LinearProgress, MenuItem, TextField } from "@mui/material";
import { ArrowLeft } from "lucide-react";
import { api, errorMessage, get } from "../../api/client";
import { download } from "../../api/download";
import { Card, CatBadge, Empty, FyBadge, Kpi, Pill, Progress, ProjectFormDialog, StageBadge, StatusBadge } from "./components";
import { ST, cr, fmtDate, num, pct, usePmMe, usePmMutate, useProject, useProjects, type PmProject } from "./pm";
import { QuickProjectDialog } from "./AdminExtras";

const page = (title: string, description: string, eyebrow = "Projects") => ({ "data-page-eyebrow": eyebrow, "data-page-title": title, "data-page-description": description });
const Msg = ({ m, onClose }: { m: { ok: boolean; text: string } | null; onClose: () => void }) =>
  m ? <Alert severity={m.ok ? "success" : "error"} onClose={onClose} sx={{ mb: 1 }}>{m.text}</Alert> : null;
function useRun() {
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const run = async (fn: () => Promise<{ message: string }>) => {
    setMsg(null);
    try { const r = await fn(); setMsg({ ok: true, text: r.message }); return true; } catch (e) { setMsg({ ok: false, text: (e as Error).message }); return false; }
  };
  return { msg, setMsg, run };
}
function Back({ to }: { to?: string }) {
  const nav = useNavigate();
  return <Button size="small" startIcon={<ArrowLeft size={16} />} onClick={() => (to ? nav(to) : nav(-1))} sx={{ justifySelf: "start" }}>Back</Button>;
}
function ProjectChip({ p }: { p?: { code: string; name: string } }) {
  return p ? <Card><div className="pm-code">{p.code}</div><b>{p.name}</b></Card> : null;
}

/** Projects → Project Under Tendering */
export function UnderTendering() {
  const { data: projects = [], isLoading } = useProjects();
  const nav = useNavigate();
  const [f, setF] = useState<number | "all">("all");
  const filters: [number | "all", string][] = [["all", "All"], [ST.FORMULATION, "Under Formulation"], [ST.STAGE1, "Stage-1"], [ST.TENDERING, "Tendering"], [ST.STAGE2, "Stage-2"]];
  const all = projects.filter((p) => !p.dropped && p.stage >= ST.FORMULATION && p.stage <= ST.STAGE2);
  const list = all.filter((p) => f === "all" || p.stage === f);
  return (
    <div className="pm-page" {...page("Project Under Tendering", "Projects in formulation, approval and tendering")}>
      <div className="pm-grid g-4">{filters.slice(1).map(([s, l]) => {
        const rows = all.filter((p) => p.stage === s);
        return <Kpi key={l} label={l} value={rows.length} foot={cr(rows.reduce((a, p) => a + p.effectiveCost, 0))} tone={s === ST.STAGE1 || s === ST.STAGE2 ? "accent" : ""} />;
      })}</div>
      <Card title="Projects in formulation, approval and tendering" sub="Open a project to record its approval processes and clear or send back the stage"
        actions={<div className="pm-tabs">{filters.map(([k, l]) => <button key={l} type="button" className={`pm-tab ${k === f ? "active" : ""}`} onClick={() => setF(k)}>{l}</button>)}</div>}>
        {isLoading ? <CircularProgress size={24} /> : (
          <div className="pm-table-wrap"><table className="pm-table">
            <thead><tr><th>Project ID</th><th>Project</th><th>Stage</th><th>Category</th><th className="num">Report Cost</th><th>Processes</th><th>Next action</th><th /></tr></thead>
            <tbody>{list.map((p) => (
              <tr key={p.id} className="click" onClick={() => nav(`/monitoring/details?id=${p.id}`)}>
                <td className="pm-code nowrap">{p.code}</td>
                <td><b>{p.name}</b><div className="pm-small pm-muted">{p.dept} · {p.routeName} route · PM {p.pmName}</div></td>
                <td><StageBadge p={p} /></td><td><CatBadge c={p.category} /></td><td className="num nowrap">{cr(p.effectiveCost)}</td>
                <td><Pill tone={p.approvalProgress.done === p.approvalProgress.total ? "green" : "amber"}>{p.approvalProgress.done}/{p.approvalProgress.total}</Pill></td>
                <td className="pm-small">{p.nextAction?.label}{p.nextAction?.pending ? ` (${p.nextAction.pending} pending)` : ""}</td>
                <td className="actions"><Button size="small" variant="contained" onClick={(e) => { e.stopPropagation(); nav(`/monitoring/details?id=${p.id}`); }}>Open →</Button></td>
              </tr>))}</tbody>
          </table>{!list.length && <Empty>No projects at these stages</Empty>}</div>
        )}
      </Card>
    </div>
  );
}

/** Projects → Ongoing Projects (Corporate AMR / Plant Level AMR tabs; actions need a selected row). */
export function OngoingProjects() {
  const { can, me } = usePmMe();
  const [adding, setAdding] = useState(false), [note, setNote] = useState("");
  const [deleting, setDeleting] = useState<PmProject | null>(null);
  const [deleteReason, setDeleteReason] = useState("");
  const [deleteError, setDeleteError] = useState("");
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [uploadBusy, setUploadBusy] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const [uploadPercent, setUploadPercent] = useState<number | null>(null);
  const [uploadWarnings, setUploadWarnings] = useState<{row:number; project:string; missing:string[]}[]>([]);
  const [uploadRejected, setUploadRejected] = useState<{row:number; project:string; reason:string}[]>([]);
  const [projectSearch, setProjectSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [fyStatusFilter, setFyStatusFilter] = useState("");
  const [departmentFilter, setDepartmentFilter] = useState("");
  const [collapsedGroups, setCollapsedGroups] = useState<Record<string, boolean>>({});
  const cache = useQueryClient();
  const { data: projects = [], isLoading, isError } = useProjects();
  const { data: plantSettings } = useQuery({ queryKey: ["pm", "settings"], queryFn: () => get<{plant_contracts_enabled: boolean; plant_dpr_enabled: boolean; plant_scurve_enabled: boolean}>("/monitoring/settings") });
  const [params, setParams] = useSearchParams();
  const nav = useNavigate();
  const tab = params.get("tab") === "plant" ? "plant" : "corporate";
  const cat = tab === "corporate" ? "Corporate AMR" : "Plant Level AMR";
  // Only projects released by Project MM (Stage-II approval, LOA, contract effective date saved).
  const all = projects.filter((p) => !p.dropped && (p.stage === ST.ONGOING || p.stage === ST.COMPLETED || p.stage === ST.COMMISSIONED) && p.monitorable);
  const categoryProjects = all.filter((p) => p.category === cat);
  const departments = [...new Set(categoryProjects.map(p => p.dept).filter(Boolean))].sort((a, b) => a.localeCompare(b));
  const statuses = [...new Set(categoryProjects.map(p => p.status).filter(Boolean))].sort();
  const fyStatuses = [...new Set(categoryProjects.map(p => p.fyClass?.label).filter(Boolean))].sort();
  const list = categoryProjects.filter(p => p.name.toLocaleLowerCase().includes(projectSearch.trim().toLocaleLowerCase())
    && (tab !== "plant" || !departmentFilter || (departmentFilter === "__unassigned__" ? !p.dept : p.dept === departmentFilter))
    && (!statusFilter || p.status === statusFilter) && (!fyStatusFilter || p.fyClass?.label === fyStatusFilter));
  const groups = [
    { label: "Ongoing · On Time", items: list.filter(p => p.stage === ST.ONGOING && p.status === "On Time") },
    { label: "Ongoing · Delay < 1 Yr.", items: list.filter(p => p.stage === ST.ONGOING && p.status === "Delay < 1 Yr.") },
    { label: "Ongoing · Delay > 1 Yr.", items: list.filter(p => p.stage === ST.ONGOING && p.status === "Delay > 1 Yr.") },
    { label: "Ongoing · Other statuses", items: list.filter(p => p.stage === ST.ONGOING && !["On Time", "Delay < 1 Yr.", "Delay > 1 Yr."].includes(p.status)) },
    { label: "Completed projects", items: list.filter(p => p.stage >= ST.COMPLETED) },
  ].filter(group => group.items.length > 0);
  const serials = new Map(groups.flatMap(group => group.items).map((p, i) => [p.id, i + 1]));
  const sel = list.find((p) => p.id === params.get("id")) || null;
  const select = (p: PmProject) => setParams({ tab, id: p.id });
  const open = (path: string) => sel && nav(`${path}${path.includes("?") ? "&" : "?"}id=${sel.id}`);
  const btn = (label: string, path: string, perm: string, primary = false, enabled = true) => can(perm) && (
    <span title={!enabled ? "Disabled for Plant Level AMR in administrator settings" : sel ? "" : "Select a project first"}><Button variant={primary ? "contained" : "outlined"} size="small" disabled={!sel || !enabled} onClick={() => open(path)}>{label}</Button></span>);
  return (
    <div className="pm-page" {...page("Ongoing Projects", "Ongoing and completed projects · select a row, then open its window")}>
      {note && <Alert severity="success" onClose={() => setNote("")}>{note}</Alert>}
      {me?.admin && <QuickProjectDialog plantLevel={tab === "plant"} open={adding} onClose={() => setAdding(false)} onSaved={(p, m) => { setAdding(false); setNote(m); setParams({ tab: p.category === "Plant Level AMR" ? "plant" : "corporate", id: p.id }); }} />}
      {uploadError && <Alert severity="error" onClose={() => setUploadError("")}>{uploadError}</Alert>}
      {!!uploadRejected.length && <Alert severity="warning" onClose={() => setUploadRejected([])}>{uploadRejected.length} project row{uploadRejected.length === 1 ? " was" : "s were"} not uploaded. Correct these rows and upload them again.<ul>{uploadRejected.map(r => <li key={r.row}>Row {r.row} · {r.project || "(project name missing)"}: {r.reason}</li>)}</ul></Alert>}
      {!!uploadWarnings.length && <Alert severity="warning" onClose={() => setUploadWarnings([])}>Upload completed with missing optional details. These can be filled in later.<ul>{uploadWarnings.map(w => <li key={w.row}>Row {w.row} · {w.project}: {w.missing.join(", ")}</li>)}</ul></Alert>}
      <Card>
        {me?.admin && tab === "plant" && <div className="pm-actions" style={{marginBottom:8}}>
          <Button disabled={uploadBusy} onClick={() => download("/monitoring/admin/plant-upload-template", "plant_amr_template.xlsx").catch(e => setUploadError(errorMessage(e)))}>Download template</Button>
          <Button component="label" disabled={uploadBusy}>Upload projects<input hidden type="file" accept=".xlsx" onChange={async e => {
            const file = e.target.files?.[0]; e.target.value = "";
            if (!file) return;
            setUploadBusy(true); setUploadError(""); setNote(""); setUploadWarnings([]); setUploadRejected([]); setUploadPercent(null);
            try {
              const response = await api.post("/monitoring/admin/plant-upload", file, {headers:{"Content-Type":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}, onUploadProgress: event => setUploadPercent(event.total ? Math.min(100, Math.round(event.loaded * 100 / event.total)) : null)});
              await cache.invalidateQueries(); setUploadWarnings(response.data.data.warnings || []); setUploadRejected(response.data.data.rejected || []);
              if (response.data.data.imported) setNote(`Upload processed: ${response.data.data.imported} project(s) uploaded successfully.`);
            } catch (error) { setUploadError(errorMessage(error)); }
            finally { setUploadBusy(false); setUploadPercent(null); }
          }} /></Button>
          {uploadBusy && <div role="status" aria-live="polite" style={{minWidth:220,flex:"1 1 220px"}}><span>{uploadPercent === 100 ? "File uploaded; processing projects…" : uploadPercent == null ? "Uploading projects…" : `Uploading projects: ${uploadPercent}%`}</span><LinearProgress variant={uploadPercent == null || uploadPercent === 100 ? "indeterminate" : "determinate"} value={uploadPercent ?? undefined}/></div>}
        </div>}
        {me?.admin && <div className="pm-actions" style={{ marginBottom: 8 }}><Button variant="contained" size="small" onClick={() => setAdding(true)}>＋ Add ongoing project</Button>
          <span className="pm-small pm-muted">Admin: add a project directly as Ongoing; other details can be filled in later.</span></div>}
        <div className="pm-tabs">
          {([["corporate", "Corporate AMR"], ["plant", "Plant Level AMR"]] as const).map(([k, l]) =>
            <button key={k} type="button" className={`pm-tab ${k === tab ? "active" : ""}`} onClick={() => { setStatusFilter(""); setFyStatusFilter(""); setDepartmentFilter(""); setParams({ tab: k }); }}>{l}<span className="pm-tab-count">{all.filter((p) => p.category === (k === "corporate" ? "Corporate AMR" : "Plant Level AMR")).length}</span></button>)}
        </div>
        <div className="pm-action-bar">
          <span>{sel ? <>Selected: <b className="pm-code">{sel.code}</b> {sel.name}</> : <span className="pm-muted">No project selected – click a row</span>}</span>
          <span className="pm-actions">
            {btn("Contract Details & Appendix-2", "/monitoring/contract", "contracts:view", true, tab !== "plant" || !!plantSettings?.plant_contracts_enabled)}
              {can("dpr:view") && <span title={tab === "plant" && !plantSettings?.plant_dpr_enabled ? "Disabled for Plant Level AMR in administrator settings" : !sel ? "Select a project first" : !sel.hasActivePlan ? "No active published S-Curve plan for this financial year – publish the plan first" : ""}>
                <Button size="small" variant="contained" color="secondary" disabled={!sel || (tab === "plant" && !plantSettings?.plant_dpr_enabled) || sel.stage !== ST.ONGOING || !sel.hasActivePlan} onClick={() => sel && nav(`/monitoring/dpr?id=${sel.id}`)}>DPR</Button></span>}
            {tab === "corporate" ? <>
              {btn("S-Curve Planning", "/monitoring/scurve", "scurve:view")}
              {btn("Corporate AMR Master", "/monitoring/corporate-amr", "corporate_amr:view")}
            </> : <>
              {btn("S-Curve Planning", "/monitoring/scurve", "scurve:view", false, !!plantSettings?.plant_scurve_enabled)}
              {btn("Plant Level AMR Master", "/monitoring/plant-master", "plant_amr_master:view")}
              {btn("Open Plant Level AMR Window", "/monitoring/plant-scheme", "plant_amr_scheme:view", true)}
            </>}
          </span>
        </div>
      </Card>
      <Dialog open={!!deleting} onClose={() => !deleteBusy && setDeleting(null)} fullWidth maxWidth="sm">
        <DialogTitle>Delete project</DialogTitle>
        <DialogContent>
          {deleteError && <Alert severity="error">{deleteError}</Alert>}
          <p>Remove {deleting?.name} from active project lists?</p>
          <TextField fullWidth label="Reason" value={deleteReason} onChange={e => setDeleteReason(e.target.value)} inputProps={{maxLength:2000}} />
        </DialogContent>
        <DialogActions><Button disabled={deleteBusy} onClick={() => setDeleting(null)}>Cancel</Button>
          <Button color="error" disabled={deleteBusy || deleteReason.trim().length < 3} onClick={async () => {
            if (!deleting) return;
            setDeleteBusy(true); setDeleteError("");
            try {
              await api.delete(`/performance/project-contracts/${deleting.id}`, {data:{version:deleting.version, reason:deleteReason.trim()}});
              await cache.invalidateQueries();
              setDeleting(null); setDeleteReason(""); setParams({tab}); setNote("Project removed.");
            } catch (error) { setDeleteError(errorMessage(error)); }
            finally { setDeleteBusy(false); }
          }}>Delete project</Button>
        </DialogActions>
      </Dialog>
      <Card title={`${cat} – ongoing and completed projects`} sub={tab === "corporate" ? "Click to select · double-click to open Contract Details" : "Click to select"}>
        {isError ? <Alert severity="error">Could not load your projects. Refresh the page or ask your administrator to check Project Monitoring access.</Alert> : isLoading ? <CircularProgress size={24} /> : (
          <div className="pm-table-wrap"><table className="pm-table">
            <thead><tr><th scope="col">Sr. No.</th><th scope="col">Project</th>{tab === "plant" && <th scope="col">Department</th>}<th scope="col">Sch. / Expected</th><th scope="col">Progress</th><th scope="col">Status</th><th scope="col">FY Status</th>{me?.admin && <th scope="col">Action</th>}</tr>
              <tr><th></th><th><TextField fullWidth size="small" placeholder="Search project name" value={projectSearch} onChange={e => setProjectSearch(e.target.value)} inputProps={{"aria-label":"Search project name"}} /></th>{tab === "plant" && <th><TextField select fullWidth size="small" value={departmentFilter} onChange={e => setDepartmentFilter(e.target.value)} SelectProps={{displayEmpty:true, inputProps:{"aria-label":"Filter by department"}}} sx={{minWidth:160}}><MenuItem value="">All departments</MenuItem>{departments.map(d => <MenuItem key={d} value={d}>{d}</MenuItem>)}{categoryProjects.some(p => !p.dept) && <MenuItem value="__unassigned__">Not assigned</MenuItem>}</TextField></th>}<th></th><th></th>
                <th><TextField select fullWidth size="small" value={statusFilter} onChange={e => setStatusFilter(e.target.value)} SelectProps={{displayEmpty:true, inputProps:{"aria-label":"Filter by status"}}} sx={{minWidth:140}}><MenuItem value="">All statuses</MenuItem>{statuses.map(s => <MenuItem key={s} value={s}>{s}</MenuItem>)}</TextField></th>
                <th><TextField select fullWidth size="small" value={fyStatusFilter} onChange={e => setFyStatusFilter(e.target.value)} SelectProps={{displayEmpty:true, inputProps:{"aria-label":"Filter by FY status"}}} sx={{minWidth:160}}><MenuItem value="">All FY statuses</MenuItem>{fyStatuses.map(s => <MenuItem key={s} value={s}>{s}</MenuItem>)}</TextField></th>{me?.admin && <th></th>}</tr></thead>
            <tbody>{groups.map(group => <Fragment key={group.label}>
              <tr><th colSpan={(me?.admin ? 7 : 6) + (tab === "plant" ? 1 : 0)} scope="rowgroup" style={{background:"#eaf2fa", color:"#123b66"}}><button type="button" aria-expanded={!collapsedGroups[group.label]} onClick={() => setCollapsedGroups(current => ({...current, [group.label]: !current[group.label]}))} style={{background:"none", border:0, color:"inherit", cursor:"pointer", font:"inherit", fontWeight:600, textAlign:"left", padding:0}}><span aria-hidden="true">{collapsedGroups[group.label] ? "▶" : "▼"}</span> {group.label} ({group.items.length})</button></th></tr>
              {!collapsedGroups[group.label] && group.items.map((p) => (
              <tr key={p.id} className={`click ${sel?.id === p.id ? "selected" : ""}`} aria-selected={sel?.id === p.id} onClick={() => select(p)}
                onDoubleClick={() => tab === "corporate" && can("contracts:view") && nav(`/monitoring/contract?id=${p.id}`)}>
                <td>{serials.get(p.id)}</td><td><b>{p.name}</b><div className="pm-code">{p.code} · {p.pmName}</div>
                  {p.adminReleased && p.monitorMissing.length > 0 && <Pill tone="amber">Released by Admin · details to follow</Pill>}</td>
                {tab === "plant" && <td>{p.dept || "—"}</td>}
                <td className="nowrap">{fmtDate(p.finish)}<div className="pm-small" style={{ color: p.delayDays > 0 ? "#b3261e" : undefined }}>{fmtDate(p.expectedFinish)}{p.delayDays > 0 ? ` (+${p.delayDays} d)` : ""}</div></td>
                <td title={p.progressSource}><Progress v={p.progress} /><small className="pm-muted">plan {pct(p.planned)}</small></td>
                <td><StatusBadge s={p.status} /></td><td><FyBadge fy={p.fyClass} /></td>
                {me?.admin && <td><Button color="error" size="small" onClick={e => {e.stopPropagation(); setDeleting(p); setDeleteReason(""); setDeleteError("");}}>Delete</Button></td>}
              </tr>))}</Fragment>)}</tbody>
          </table>{!list.length && <Empty>{categoryProjects.length ? "No projects match the selected filters." : projects.length ? `No visible ${cat} project is ongoing or completed and released for monitoring.` : "No projects are visible to this login. Ask your administrator to check the linked employee and assignment effective dates."}</Empty>}</div>
        )}
      </Card>
    </div>
  );
}

// ------------------------------------------------------------------ Contract Details & Appendix-2, Billing Schedule
type Contract = { id: string; contract_no: string; contractor: string; executing_agency: string; award_date: string | null; value: number; start: string | null; finish: string | null; remarks: string };
type Appendix = { indent_level?: number; start_month?: number | string | null; finish_month?: number | string | null; id: string | null; contract_id: string | null; grp: string; name: string; uom: string; scope_qty: number | string; weight: number | string; start: string | null; finish: string | null };
type ContractsData = { appendix_month_origin: 0 | 1; defaults: Partial<Contract>; project: { id: string; code: string; name: string }; contracts: Contract[]; appendix: Appendix[]; appendixLocked: boolean; canEdit: boolean; canCreate: boolean; canDelete: boolean };

/** Projects → Ongoing → Contract Details & Appendix-2 (tabs: Contract Details / Appendix-2 / Billing Schedule). */
export function ContractWindow() {
  const [params, setParams] = useSearchParams();
  const id = params.get("id");
  const tab = params.get("tab") || "info";
  const [exportError, setExportError] = useState("");
  const { data, isLoading, error } = useQuery({ queryKey: ["pm", "contracts", id], enabled: !!id, queryFn: () => get<ContractsData>(`/monitoring/projects/${id}/contracts`) });
  if (!id) return <NeedProject />;
  return (
    <div className="pm-page" {...page("Contract Details & Appendix-2", "Contract information, Appendix-2 activities and billing schedule")}>
      <Back to={`/monitoring/ongoing?tab=corporate&id=${id}`} />
      <Card>
        {data && <div className="pm-small pm-muted" style={{ marginBottom: 8 }}><span className="pm-code">{data.project.code}</span> · <b>{data.project.name}</b></div>}
        {tab === "appendix" && data && <div style={{ marginBottom: 12 }}><strong>Contract effective date: {fmtDate(data.defaults.start || null)}</strong></div>}
        {exportError && <Alert severity="error" onClose={() => setExportError("")}>{exportError}</Alert>}
        <div className="pm-tabs">
          {[["info", "Contract Details"], ["appendix", "Appendix-2"], ["billing", "Billing Schedule"]].map(([k, l]) =>
            <button key={k} type="button" className={`pm-tab ${k === tab ? "active" : ""}`} onClick={() => setParams({ id, tab: k })}>{l}</button>)}
        </div>
        <div style={{ display: "flex", gap: 8, marginTop: 12, alignItems: "center", flexWrap: "wrap" }}>
          {(["pdf", "docx"] as const).map(format => <Button key={format} size="small" variant="outlined" onClick={() => { setExportError(""); const section = tab === "appendix" ? "appendix" : tab === "billing" ? "billing" : "contract"; void download(`/monitoring/projects/${id}/export/${section}/${format}`, `${section}.${format}`).catch(() => setExportError("Could not export the saved data.")); }}>Export {format === "pdf" ? "PDF" : "Word"}</Button>)}
          <span className="pm-small pm-muted">Exports saved data</span>
        </div>
      </Card>
      {tab === "billing" ? <Billing pid={id} /> : isLoading ? <CircularProgress size={24} /> : error || !data ? <Alert severity="warning">{String((error as Error)?.message || "Not available")}</Alert>
        : tab === "appendix" ? <AppendixEditor pid={id} data={data} /> : <ContractList pid={id} data={data} />}
    </div>
  );
}

function NeedProject() {
  const nav = useNavigate();
  return <Card><Empty>Select a project in Ongoing Projects first. <Button size="small" onClick={() => nav("/monitoring/ongoing")}>Go to Ongoing Projects</Button></Empty></Card>;
}

function ContractList({ pid, data }: { pid: string; data: ContractsData }) {
  const mutate = usePmMutate();
  const { msg, setMsg, run } = useRun();
  const [edit, setEdit] = useState<Partial<Contract> | null>(null);
  return (
    <Card title="Contract information" actions={data.canCreate && <Button variant="contained" size="small" onClick={() => setEdit(data.defaults)}>＋ Contract</Button>}>
      <Msg m={msg} onClose={() => setMsg(null)} />
      <div className="pm-table-wrap"><table className="pm-table">
        <thead><tr><th>Contract / LOA</th><th>Contractor / executing agency</th><th>Contract effective date</th><th className="num">Value</th><th>Period</th><th /></tr></thead>
        <tbody>{data.contracts.map((c) => (
          <tr key={c.id}><td className="pm-code">{c.contract_no}</td><td>{c.contractor || c.executing_agency}</td><td className="nowrap">{fmtDate(data.defaults.start || null)}</td>
            <td className="num nowrap">{cr(c.value)}</td><td className="nowrap">{fmtDate(c.start)} → {fmtDate(c.finish)}</td>
            <td className="actions">{data.canEdit && <Button size="small" onClick={() => setEdit(c)}>Edit</Button>}
              {data.canDelete && <Button size="small" color="error" onClick={() => window.confirm(`Delete contract ${c.contract_no}?`) && run(() => mutate("delete", `/projects/${pid}/contracts/${c.id}`))}>Delete</Button>}</td></tr>))}</tbody>
      </table>{!data.contracts.length && <Empty>No contracts recorded</Empty>}</div>
      {edit && <ContractDialog c={edit} effectiveDate={data.defaults.start || ""} onClose={() => setEdit(null)} onSave={async (body) => {
        if (await run(() => edit.id ? mutate("put", `/projects/${pid}/contracts/${edit.id}`, body) : mutate("post", `/projects/${pid}/contracts`, body))) setEdit(null);
      }} />}
    </Card>
  );
}

function ContractDialog({ c, effectiveDate, onClose, onSave }: { c: Partial<Contract>; effectiveDate: string; onClose: () => void; onSave: (b: object) => void }) {
  const [f, setF] = useState({ contract_no: c.contract_no || "", award_date: c.award_date || "", contractor: c.contractor || c.executing_agency || "",
    value: c.value != null ? String(c.value) : "", start: c.start || "", finish: c.finish || "", remarks: c.remarks || "" });
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const date = { InputLabelProps: { shrink: true }, type: "date" };
  return (
    <Dialog open onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>{c.id ? "Edit contract" : "Add contract"}</DialogTitle>
      <DialogContent><div className="pm-form-grid">
        <TextField required label="Contract / LOA no." value={f.contract_no} onChange={set("contract_no")} />
        <TextField label="Contract effective date" value={effectiveDate} {...date} InputProps={{ readOnly: true }} helperText="From Project MM" />
        <TextField label="Contractor name / executing agency" value={f.contractor} onChange={set("contractor")} />
        <TextField label="Contract value (₹ Cr)" type="number" value={f.value} onChange={set("value")} inputProps={{ min: 0, step: 0.01 }} />
        <span />
        <TextField label="Contract finish" value={f.finish} onChange={set("finish")} {...date} />
        <TextField className="full" multiline minRows={2} label="Remarks" value={f.remarks} onChange={set("remarks")} />
      </div></DialogContent>
      <DialogActions><Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" onClick={() => onSave({ ...f, executing_agency: f.contractor, value: Number(f.value) || 0, award_date: f.award_date || null, start: effectiveDate || null, finish: f.finish || null })}>Save</Button></DialogActions>
    </Dialog>
  );
}

function appendixDate(effective: string | null | undefined, month: number | string | null | undefined, finish: boolean, _origin: 0 | 1): string | null {
  if (month === "" || month == null) return null;
  const raw = Number(month);
  if (!effective || !Number.isFinite(raw) || raw < 0 || raw > 1200) return null;
  if (raw === 0) return effective;
  const n = raw;
  const [year, m, day] = effective.split("-").map(Number);
  const whole = Math.floor(n), fraction = n - whole;
  const offset = finish && fraction === 0 ? whole : whole - 1;
  const at = (months: number) => {
    const d = new Date(Date.UTC(year, m - 1 + months, 1));
    const last = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0)).getUTCDate();
    d.setUTCDate(Math.min(day, last));
    return d;
  };
  const target = at(offset), next = at(offset + 1);
  const days = Math.floor(fraction * ((next.getTime() - target.getTime()) / 86400000) + 0.5);
  target.setUTCDate(target.getUTCDate() + days - (finish ? 1 : 0));
  return target.toISOString().slice(0, 10);
}

const appendixLevel = (row: Appendix) => row.indent_level ?? 0;
const hasAppendixMonth = (v: number | string | null | undefined) => v !== "" && v != null;

function appendixBlockEnd(rows: Appendix[], index: number): number {
  let end = index + 1;
  while (end < rows.length && appendixLevel(rows[end]) > appendixLevel(rows[index])) end++;
  return end;
}

function appendixPreviousSibling(rows: Appendix[], index: number): number {
  const level = appendixLevel(rows[index]);
  let previous = index - 1;
  while (previous >= 0 && appendixLevel(rows[previous]) > level) previous--;
  return previous >= 0 && appendixLevel(rows[previous]) === level ? previous : -1;
}

function calculateAppendix(rows: Appendix[], effective: string | null | undefined, _savedOrigin: 0 | 1) {
  const result = rows.map(row => ({ ...row }));
  const children = result.map(() => [] as number[]);
  const stack: number[] = [];
  result.forEach((row, i) => {
    while (stack.length && appendixLevel(result[stack[stack.length - 1]]) >= appendixLevel(row)) stack.pop();
    if (stack.length) children[stack[stack.length - 1]].push(i);
    stack.push(i);
  });
  for (let i = result.length - 1; i >= 0; i--) {
    if (!children[i].length) continue;
    const direct = children[i].map(index => result[index]);
    const dates = direct.map(r => r.start).filter((v): v is string => !!v).sort();
    const endDates = direct.map(r => r.finish).filter((v): v is string => !!v).sort();
    result[i].start = dates[0] || null;
    result[i].finish = endDates[endDates.length - 1] || null;
    const starts = direct.filter(r => hasAppendixMonth(r.start_month)).map(r => Number(r.start_month));
    const finishes = direct.filter(r => hasAppendixMonth(r.finish_month)).map(r => Number(r.finish_month));
    result[i].start_month = starts.length && !direct.some(r => r.start && !hasAppendixMonth(r.start_month)) ? Math.min(...starts) : null;
    result[i].finish_month = finishes.length && !direct.some(r => r.finish && !hasAppendixMonth(r.finish_month)) ? Math.max(...finishes) : null;
  }
  const origin: 0 | 1 = 1;
  for (let i = result.length - 1; i >= 0; i--) {
    if (children[i].length) {
      const direct = children[i].map(index => result[index]);
      const starts = direct.map(r => r.start).filter((v): v is string => !!v).sort();
      const finishes = direct.map(r => r.finish).filter((v): v is string => !!v).sort();
      result[i].start = starts[0] || null;
      result[i].finish = finishes[finishes.length - 1] || null;
    } else {
      if (hasAppendixMonth(result[i].start_month)) result[i].start = appendixDate(effective, result[i].start_month, false, origin);
      if (hasAppendixMonth(result[i].finish_month)) result[i].finish = appendixDate(effective, result[i].finish_month, true, origin);
    }
  }
  return { rows: result, children, origin };
}

function AppendixEditor({ pid, data }: { pid: string; data: ContractsData }) {
  const mutate = usePmMutate();
  const { msg, setMsg, run } = useRun();
  const [rows, setRows] = useState<Appendix[]>([]), [dirty, setDirty] = useState(false);
  useEffect(() => { if (!dirty) setRows(data.appendix.map((a) => ({ ...a }))); }, [data, dirty]);
  const editable = data.canEdit && !data.appendixLocked;
  const calculated = calculateAppendix(rows, data.defaults.start, data.appendix_month_origin ?? 1);
  const monthOrigin = calculated.origin;
  const set = (i: number, k: keyof Appendix, v: string) => { setDirty(true); setRows((r) => r.map((x, j) => (j === i ? { ...x, [k]: v, ...(k === "start_month" ? { start: null } : {}), ...(k === "finish_month" ? { finish: null } : {}) } : x))); };
  const move = (i: number, direction: -1 | 1) => {
    setDirty(true);
    setRows(current => {
      const x = calculateAppendix(current, data.defaults.start, data.appendix_month_origin ?? 1).rows;
      const end = appendixBlockEnd(x, i);
      if (direction === -1) {
        const previous = appendixPreviousSibling(x, i);
        if (previous < 0) return current;
        return [...x.slice(0, previous), ...x.slice(i, end), ...x.slice(previous, i), ...x.slice(end)];
      }
      if (end >= x.length || appendixLevel(x[end]) !== appendixLevel(x[i])) return current;
      const nextEnd = appendixBlockEnd(x, end);
      return [...x.slice(0, i), ...x.slice(end, nextEnd), ...x.slice(i, end), ...x.slice(nextEnd)];
    });
  };
  const indent = (i: number) => {
    setDirty(true);
    setRows(current => {
      const x = calculateAppendix(current, data.defaults.start, data.appendix_month_origin ?? 1).rows;
      const end = appendixBlockEnd(x, i);
      if (appendixPreviousSibling(x, i) < 0 || x.slice(i, end).some(row => appendixLevel(row) >= 5)) return current;
      return x.map((row, index) => index >= i && index < end ? { ...row, indent_level: appendixLevel(row) + 1 } : row);
    });
  };
  const outdent = (i: number) => {
    setDirty(true);
    setRows(current => {
      const x = calculateAppendix(current, data.defaults.start, data.appendix_month_origin ?? 1).rows;
      const depth = appendixLevel(x[i]);
      if (!depth) return current;
      let parent = i - 1;
      while (parent >= 0 && appendixLevel(x[parent]) >= depth) parent--;
      if (parent < 0) return current;
      const end = appendixBlockEnd(x, i), parentEnd = appendixBlockEnd(x, parent);
      const block = x.slice(i, end).map(row => ({ ...row, indent_level: appendixLevel(row) - 1 }));
      return [...x.slice(0, i), ...x.slice(end, parentEnd), ...block, ...x.slice(parentEnd)];
    });
  };
  const remove = (i: number) => {
    const count = appendixBlockEnd(rows, i) - i;
    if (count > 1 && !window.confirm(`Remove this activity and its ${count - 1} child activit${count === 2 ? "y" : "ies"}?`)) return;
    setDirty(true);
    setRows(current => {
      const x = calculateAppendix(current, data.defaults.start, data.appendix_month_origin ?? 1).rows;
      return [...x.slice(0, i), ...x.slice(appendixBlockEnd(x, i))];
    });
  };
  const exportAppendix = () => {
    const csvCell = (value: unknown) => { const raw = String(value ?? ""); const safe = /^[\s]*[=+@\-\t\r]/.test(raw) ? "'" + raw : raw; return `"${safe.replace(/"/g, '""')}"`; };
    const lines = [["Group", "Activity", "Schedule start month", "Schedule finish month", "Schedule start date", "Schedule finish date", "Contract"], ...calculated.rows.map(r => [r.grp, `${"-- ".repeat(appendixLevel(r))}${r.name}`, r.start_month ?? "", r.finish_month ?? "", r.start, r.finish, data.contracts.find(c => c.id === r.contract_id)?.contract_no || ""])];
    const url = URL.createObjectURL(new Blob(["\ufeff" + lines.map(line => line.map(csvCell).join(",")).join("\r\n")], { type: "text/csv;charset=utf-8" }));
    const link = document.createElement("a"); link.href = url; link.download = "appendix-2.csv"; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  const save = () => run(async () => {
    const r = await mutate("put", `/projects/${pid}/appendix`, { month_origin: monthOrigin, rows: calculated.rows.map(r => ({ id: r.id || null, contract_id: r.contract_id || null, indent_level: appendixLevel(r), grp: r.grp, name: r.name, uom: r.uom,
      scope_qty: Number(r.scope_qty) || 0, weight: Number(r.weight) || 0, start_month: hasAppendixMonth(r.start_month) ? Number(r.start_month) : null, finish_month: hasAppendixMonth(r.finish_month) ? Number(r.finish_month) : null, start: r.start || null, finish: r.finish || null })) });
    setDirty(false); return r;
  });
  return (
    <Card title="Appendix-2 activities and dates" sub={`Contract effective date: ${fmtDate(data.defaults.start || null)} · Start month 0 or 1 means the effective date · Parent dates are derived from children${data.appendixLocked ? " · locked (a plan is published)" : ""}`}
      actions={<><Button size="small" onClick={exportAppendix}>Export CSV</Button>{editable && <><Button size="small" onClick={() => { setDirty(true); setRows((r) => [...r, { id: null, indent_level: 0, grp: "", name: "", uom: "", scope_qty: 0, weight: 0, start: "", finish: "", contract_id: data.contracts[0]?.id || null }]); }}>＋ Activity</Button>
        <Button size="small" variant="contained" onClick={save} disabled={!dirty}>Save Appendix-2</Button></>}</>}>
      <Msg m={msg} onClose={() => setMsg(null)} />
      <div className="pm-table-wrap"><table className="pm-table pm-approval">
        <thead><tr><th>Group</th><th>Activity</th><th>Schedule start month</th><th>Schedule finish month</th><th>Schedule start date</th><th>Schedule finish date</th><th>Contract</th>{editable && <th>Order / hierarchy</th>}</tr></thead>
        <tbody>{calculated.rows.map((r, i) => {
          const isParent = calculated.children[i].length > 0, depth = appendixLevel(r);
          const blockEnd = appendixBlockEnd(calculated.rows, i);
          const previous = appendixPreviousSibling(calculated.rows, i);
          const canIndent = previous >= 0 && calculated.rows.slice(i, blockEnd).every(row => appendixLevel(row) < 5);
          const canMoveDown = blockEnd < calculated.rows.length && appendixLevel(calculated.rows[blockEnd]) === depth;
          return editable ? (
            <tr key={r.id || `n${i}`}>
              <td><input value={r.grp} onChange={e => set(i, "grp", e.target.value)} style={{ minWidth: 110 }} /></td>
              <td><div style={{ marginLeft: depth * 18, display: "flex", alignItems: "center", gap: 4 }}>{depth > 0 && <span aria-hidden="true">↳</span>}<input aria-label={`Activity ${i + 1}`} value={r.name} onChange={e => set(i, "name", e.target.value)} style={{ minWidth: 200, fontWeight: isParent ? 700 : undefined }} /></div></td>
              <td>{isParent ? <span title="Derived from child activities">{r.start_month ?? "—"}</span> : <input aria-label={`Start month for ${r.name || `activity ${i + 1}`}`} type="number" min="0" max="1200" step="0.001" value={r.start_month ?? ""} onChange={e => set(i, "start_month", e.target.value)} style={{ width: 80 }} />}</td>
              <td>{isParent ? <span title="Derived from child activities">{r.finish_month ?? "—"}</span> : <input aria-label={`Finish month for ${r.name || `activity ${i + 1}`}`} type="number" min="0" max="1200" step="0.001" value={r.finish_month ?? ""} onChange={e => set(i, "finish_month", e.target.value)} style={{ width: 80 }} />}</td>
              <td>{fmtDate(r.start)}</td><td>{fmtDate(r.finish)}</td>
              <td><select aria-label={`Contract for ${r.name || `activity ${i + 1}`}`} value={r.contract_id || ""} onChange={e => set(i, "contract_id", e.target.value)}><option value="">—</option>{data.contracts.map(c => <option key={c.id} value={c.id}>{c.contract_no}</option>)}</select></td>
              <td className="nowrap"><Button size="small" aria-label={`Move ${r.name} up`} title="Move activity and children up" disabled={previous < 0} onClick={() => move(i, -1)}>↑</Button><Button size="small" aria-label={`Move ${r.name} down`} title="Move activity and children down" disabled={!canMoveDown} onClick={() => move(i, 1)}>↓</Button>
                <Button size="small" aria-label={`Indent ${r.name}`} title="Indent under previous activity" disabled={!canIndent} onClick={() => indent(i)}>→</Button><Button size="small" aria-label={`Outdent ${r.name}`} title="Outdent activity" disabled={!depth} onClick={() => outdent(i)}>←</Button>
                <Button size="small" color="error" aria-label={`Remove ${r.name}`} onClick={() => remove(i)}>✕</Button></td>
            </tr>
          ) : (
            <tr key={r.id || i}><td>{r.grp}</td><td><span style={{ marginLeft: depth * 18, fontWeight: isParent ? 700 : undefined }}>{depth > 0 ? "↳ " : ""}{r.name}</span></td>
              <td>{r.start_month ?? "—"}</td><td>{r.finish_month ?? "—"}</td><td>{fmtDate(r.start)}</td><td>{fmtDate(r.finish)}</td><td>{data.contracts.find(c => c.id === r.contract_id)?.contract_no || "—"}</td></tr>
          );
        })}</tbody>
      </table>{!rows.length && <Empty>No Appendix-2 activities</Empty>}</div>
    </Card>
  );
}

type Milestone = { id: string | null; contract_id: string | null; name: string; billing_code?: string | null; description?: string | null; uom?: string | null; total_budget?: number | string | null; quantity?: number | string | null; unit_rate?: number | string | null; line_value?: number | string | null; indent_level?: number; weight: number | string; amount: number | string; due_date: string | null; completion_date: string | null; status: string; billed_date: string | null; paid_date: string | null; remarks: string; overdue?: boolean };
type BillingData = { milestones: Milestone[]; canEdit: boolean; contracts: { id: string; contract_no: string; value: number }[]; summary: { weight: number; amount: number; completedWeight: number; billed: number; paid: number; overdue: number } };
const STATUSES = ["Pending", "Due", "Completed", "Billed", "Paid"];

function Billing({ pid }: { pid: string }) {
  const mutate = usePmMutate();
  const qc = useQueryClient();
  const [fileBusy, setFileBusy] = useState(false);
  const { msg, setMsg, run } = useRun();
  const { data } = useQuery({ queryKey: ["pm", "billing", pid], queryFn: () => get<BillingData>(`/monitoring/projects/${pid}/billing`) });
  const [rows, setRows] = useState<Milestone[]>([]), [dirty, setDirty] = useState(false);
  useEffect(() => { if (data && !dirty) setRows(data.milestones.map((m) => ({ ...m }))); }, [data, dirty]);
  if (!data) return <CircularProgress size={24} />;
  const ed = data.canEdit;
  const contractValue = data.contracts.reduce((s, c) => s + c.value, 0);
  const set = (i: number, k: keyof Milestone, v: string) => { setDirty(true); setRows((x) => x.map((m, j) => (j === i ? { ...m, [k]: v } : m))); };
  const totalW = rows.reduce((s, m) => s + (Number(m.weight) || 0), 0);
  const save = () => run(async () => {
    const r = await mutate("put", `/projects/${pid}/billing`, { milestones: rows.map((m) => ({ id: m.id || null, contract_id: m.contract_id || null, name: m.name, weight: Number(m.weight) || 0,
      amount: Number(m.amount) || 0, billing_code:m.billing_code || null, description:m.description || null, uom:m.uom || null,
      total_budget:m.total_budget === "" || m.total_budget == null ? null : Number(m.total_budget), quantity:m.quantity === "" || m.quantity == null ? null : Number(m.quantity), unit_rate:m.unit_rate === "" || m.unit_rate == null ? null : Number(m.unit_rate), line_value:m.line_value === "" || m.line_value == null ? null : Number(m.line_value), indent_level:m.indent_level || 0,
      due_date: m.due_date || null, completion_date: m.completion_date || null, status: m.status, billed_date: m.billed_date || null,
      paid_date: m.paid_date || null, remarks: m.remarks || "" })) });
    setDirty(false); return r;
  });
  return (
    <>
      <div className="pm-grid g-4">
        <Kpi label="Milestones" value={data.milestones.length} foot={`Weightage ${num(data.summary.weight)}% of 100%`} />
        <Kpi label="Completed weightage" value={pct(data.summary.completedWeight)} foot="Completed, billed or paid" tone="green" />
        <Kpi label="Billed" value={cr(data.summary.billed)} foot={`Paid ${cr(data.summary.paid)}`} tone="accent" />
        <Kpi label="Overdue" value={data.summary.overdue} foot="Pending / due past the due date" tone="red" />
      </div>
      <Card title="Billing schedule" sub={contractValue ? `Contract value ${cr(contractValue)} · Template values are in ₹` : "Template values are in ₹; milestone amount is in ₹ Cr"}
        actions={<><Button size="small" disabled={dirty || fileBusy} onClick={async () => {setFileBusy(true); setMsg(null); try {await download(`/monitoring/projects/${pid}/billing/spreadsheet`, "billing_schedule.xlsx");} catch (err) {setMsg({ok:false,text:errorMessage(err)});} finally {setFileBusy(false);}}}>Download Excel</Button>
          {ed && <><Button component="label" size="small" disabled={dirty || fileBusy}>Upload Excel<input hidden type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" onChange={async e => {const file = e.target.files?.[0]; e.target.value=""; if (!file) return; setFileBusy(true); setMsg(null); try {const response=await api.post(`/monitoring/projects/${pid}/billing/spreadsheet`, file, {headers:{"Content-Type":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}}); await qc.invalidateQueries({queryKey:["pm", "billing", pid]}); setMsg({ok:true,text:response.data.message || "Billing schedule uploaded successfully."});} catch (err) {setMsg({ok:false,text:errorMessage(err)});} finally {setFileBusy(false);}}} /></Button>
          <Button size="small" onClick={() => { setDirty(true); setRows((x) => [...x, { id: null, name: "New milestone", weight: 0, amount: 0, status: "Pending", contract_id: data.contracts[0]?.id || null, due_date: null, completion_date: null, billed_date: null, paid_date: null, remarks: "" }]); }}>＋ Milestone</Button>
          <Button size="small" variant="contained" onClick={save} disabled={!dirty}>Save</Button></>}</>}>
        <Msg m={msg} onClose={() => setMsg(null)} />
        {dirty && <p className="pm-small pm-muted">Save your changes before downloading or uploading the Excel file.</p>}
        <div className="pm-table-wrap"><table className="pm-table pm-approval">
          <thead><tr><th>S.No.</th><th>Name</th><th>Code</th><th>Description</th><th>UOM</th><th>Total Bud. (₹)</th><th>Quantity</th><th>Unit Rate (₹)</th><th>Value (₹)</th><th className="num">Weight %</th><th className="num">Amount (₹ Cr)</th><th>Due</th><th>Completed</th><th>Status</th><th>Billed</th><th>Paid</th><th>Remarks</th>{ed && <th />}</tr></thead>
          <tbody>{rows.map((m, i) => (
            <tr key={m.id || `n${i}`}>
              <td>{i+1}</td><td><input value={m.name} disabled={!ed} onChange={(e) => set(i, "name", e.target.value)} style={{ minWidth: 180, marginLeft:(m.indent_level || 0)*12 }} />{ed && <div><Button size="small" disabled={!m.indent_level} onClick={() => {setDirty(true);setRows(x => x.map((row,j) => j === i ? {...row,indent_level:Math.max(0,(row.indent_level || 0)-1)} : row));}}>←</Button><Button size="small" disabled={(m.indent_level || 0)>=6} onClick={() => {setDirty(true);setRows(x => x.map((row,j) => j === i ? {...row,indent_level:(row.indent_level || 0)+1} : row));}}>→</Button></div>}{m.overdue && <div className="pm-small" style={{ color: "#b3261e" }}>Overdue</div>}</td>
              {(["billing_code", "description", "uom"] as const).map(field => <td key={field}><input aria-label={`${field} ${i+1}`} value={m[field] || ""} disabled={!ed} onChange={e => set(i, field, e.target.value)} style={{width:field === "description" ? 180 : 110}} /></td>)}
              {(["total_budget", "quantity", "unit_rate", "line_value"] as const).map(field => <td key={field}><input aria-label={`${field} ${i+1}`} type="number" min="0" step={field === "quantity" ? "0.0001" : "0.01"} value={m[field] ?? ""} disabled={!ed} onChange={e => set(i, field, e.target.value)} style={{width:105}} /></td>)}
              <td><input type="number" min="0" max="100" step="0.01" value={m.weight} disabled={!ed} style={{ width: 75 }}
                onChange={(e) => { set(i, "weight", e.target.value); if (contractValue) set(i, "amount", String(Math.round(contractValue * (Number(e.target.value) || 0)) / 100)); }} /></td>
              <td><input type="number" min="0" step="0.01" value={m.amount} disabled={!ed} onChange={(e) => set(i, "amount", e.target.value)} style={{ width: 95 }} /></td>
              <td><input type="date" value={m.due_date || ""} disabled={!ed} onChange={(e) => set(i, "due_date", e.target.value)} /></td>
              <td><input type="date" value={m.completion_date || ""} disabled={!ed} onChange={(e) => set(i, "completion_date", e.target.value)} /></td>
              <td><select value={m.status} disabled={!ed} onChange={(e) => set(i, "status", e.target.value)}>{STATUSES.map((s) => <option key={s}>{s}</option>)}</select></td>
              <td><input type="date" value={m.billed_date || ""} disabled={!ed} onChange={(e) => set(i, "billed_date", e.target.value)} /></td>
              <td><input type="date" value={m.paid_date || ""} disabled={!ed} onChange={(e) => set(i, "paid_date", e.target.value)} /></td>
              <td><input value={m.remarks || ""} disabled={!ed} onChange={(e) => set(i, "remarks", e.target.value)} /></td>
              {ed && <td><Button size="small" color="error" onClick={() => { setDirty(true); setRows((x) => x.filter((_, j) => j !== i)); }}>✕</Button></td>}
            </tr>))}</tbody>
          <tfoot><tr className="pm-total-row"><td colSpan={9}>Total</td><td className="num" style={{ color: totalW > 100.0001 ? "#b3261e" : undefined }}>{num(totalW)}</td>
            <td className="num">{num(rows.reduce((s, m) => s + (Number(m.amount) || 0), 0))}</td><td colSpan={ed ? 7 : 6} /></tr></tfoot>
        </table>{!rows.length && <Empty>No milestones</Empty>}</div>
      </Card>
    </>
  );
}

// ------------------------------------------------------------------ AMR masters and scheme
type Fin = { be: number; re: number; actual: number; cumActual: number };
type CorpRow = Fin & { contract_type: string | null; base_cost: number | null; net_itc: number | null; actual_completion_date: string | null; id: string; code: string; name: string; dept: string; stage: string; status: string; delayDays: number; cost: number; costSource: string; executing_agency: string; sanction_letter_no: string; sanction_date: string | null; anticipated_cost: number | null; remarks: string; canEdit: boolean };

/** Projects → Ongoing → Corporate AMR Master */
export function CorporateAmrMaster() {
  const [params] = useSearchParams();
  const nav = useNavigate();
  const mutate = usePmMutate();
  const { msg, setMsg, run } = useRun();
  const { data, error, isLoading, refetch } = useQuery({ queryKey: ["pm", "amr-corporate"], queryFn: () => get<{ fy: string; threshold: number; rows: CorpRow[] }>("/monitoring/amr/corporate") });
  const [edit, setEdit] = useState<CorpRow | null>(null);
  if (isLoading) return <CircularProgress size={24} />;
  if (error || !data) return <div className="pm-page" {...page("Corporate AMR Master", "Corporate AMR master and financial tracking")}><Back /><Alert severity="error" action={<Button onClick={() => refetch()}>Retry</Button>}>Could not load Corporate AMR projects. {error ? errorMessage(error) : "Please try again."}</Alert></div>;
  const hl = params.get("id");
  const t = data.rows.reduce((a, r) => ({ cost: a.cost + r.cost, be: a.be + r.be, re: a.re + r.re, actual: a.actual + r.actual }), { cost: 0, be: 0, re: 0, actual: 0 });
  return (
    <div className="pm-page" {...page("Corporate AMR Master", "Corporate AMR master and financial tracking")}>
      <Back />
      <Msg m={msg} onClose={() => setMsg(null)} />
      <div className="pm-grid g-4">
        <Kpi label="Corporate AMR projects" value={data.rows.length} foot={`Report cost exceeds ₹${data.threshold} Cr`} />
        <Kpi label="Total cost" value={cr(t.cost)} foot="Stage-2 / earlier-stage cost" tone="accent" />
        <Kpi label={`RE FY ${data.fy}`} value={cr(t.re)} foot={`BE ${cr(t.be)}`} />
        <Kpi label={`Actual FY ${data.fy}`} value={cr(t.actual)} foot={`${pct(t.re ? (t.actual / t.re) * 100 : 0)} of RE`} tone="green" />
      </div>
      <Card title="Corporate AMR master and financial tracking">
        <div className="pm-table-wrap"><table className="pm-table">
          <thead><tr><th>Project</th><th>Executing agency</th><th>Sanction</th><th className="num">Cost</th><th className="num">Anticipated</th>
            <th className="num">BE {data.fy}</th><th className="num">RE {data.fy}</th><th className="num">Actual {data.fy}</th><th className="num">Cum. actual</th><th>Status</th><th /></tr></thead>
          <tbody>{data.rows.map((r) => (
            <tr key={r.id} className={r.id === hl ? "selected" : ""}>
              <td><a onClick={() => nav(`/monitoring/details?id=${r.id}`)}><b>{r.name}</b></a><div className="pm-code">{r.code} · {r.stage}</div></td>
              <td>{r.executing_agency || "—"}</td>
              <td className="pm-small">{r.sanction_letter_no || "—"}<div className="pm-muted">{fmtDate(r.sanction_date)}</div></td>
              <td className="num" title={r.costSource}>{num(r.cost)}</td><td className="num">{r.anticipated_cost != null ? num(r.anticipated_cost) : "—"}</td>
              <td className="num">{num(r.be)}</td><td className="num">{num(r.re)}</td><td className="num">{num(r.actual)}</td><td className="num">{num(r.cumActual)}</td>
              <td><StatusBadge s={r.status} />{r.delayDays > 0 && <div className="pm-small pm-muted">{r.delayDays} d</div>}</td>
              <td className="actions">{r.canEdit && <Button size="small" onClick={() => setEdit(r)}>Edit</Button>}</td>
            </tr>))}</tbody>
        </table>{!data.rows.length && <Empty>No Corporate AMR projects</Empty>}</div>
      </Card>
      {edit && <SimpleDialog title="Corporate AMR master" note={`${edit.code} · ${edit.name}. Executing agency and contractor name are the same business field and are kept in step with Contract Details.`}
        certificateProject={edit.id}
        fields={[["contract_type", "Contract type", "contract_type"], ["base_cost", "Basic Cost (₹ Cr)", "epc_cost"], ["net_itc", "ITC (₹ Cr)", "epc_cost"], ["actual_completion_date", "Actual completion date", "date"], ["executing_agency", "Executing agency / contractor", "text", true], ["sanction_letter_no", "Sanction letter no."], ["sanction_date", "Sanction date", "date"],
          ["anticipated_cost", "Anticipated cost (₹ Cr)", "number"], ["remarks", "Remarks", "multiline", true]]}
        initial={{ contract_type: edit.contract_type || "", base_cost: edit.base_cost == null ? "" : String(edit.base_cost), net_itc: edit.net_itc == null ? "" : String(edit.net_itc), actual_completion_date: edit.actual_completion_date || "", executing_agency: edit.executing_agency, sanction_letter_no: edit.sanction_letter_no, sanction_date: edit.sanction_date || "", anticipated_cost: edit.anticipated_cost != null ? String(edit.anticipated_cost) : "", remarks: edit.remarks }}
        onClose={() => setEdit(null)}
        onSave={async (v) => { if (await run(() => mutate("put", `/amr/corporate/${edit.id}`, { ...v, contract_type: v.contract_type || null, base_cost: v.contract_type === "EPC" && v.base_cost !== "" ? Number(v.base_cost) : null, net_itc: v.contract_type === "EPC" && v.net_itc !== "" ? Number(v.net_itc) : null, actual_completion_date: v.actual_completion_date || null, sanction_date: v.sanction_date || null, anticipated_cost: v.anticipated_cost === "" ? null : Number(v.anticipated_cost) }))) setEdit(null); }} />}
    </div>
  );
}

function SimpleDialog({ certificateProject, title, note, fields, initial, onClose, onSave }: {
  certificateProject?: string; title: string; note?: string; fields: [string, string, string?, boolean?][]; initial: Record<string, string>; onClose: () => void; onSave: (v: Record<string, string>) => void;
}) {
  const [v, setV] = useState(initial);
  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>{title}</DialogTitle>
      <DialogContent>
        {note && <p className="pm-muted pm-small">{note}</p>}
        <div className="pm-form-grid">{fields.map(([k, label, type = "text", full]) => (
          type === "contract_type" ? <TextField key={k} select label={label} value={v[k]} onChange={e => setV({...v, [k]:e.target.value})} helperText={v[k] === "BOO" || v[k] === "COM" ? "Basic Cost and ITC are not applicable" : undefined}><MenuItem value="">Not set</MenuItem><MenuItem value="EPC">EPC</MenuItem><MenuItem value="BOO">BOO</MenuItem><MenuItem value="COM">COM</MenuItem>{v[k] === "BOM" && <MenuItem value="BOM">BOM (existing)</MenuItem>}</TextField> : type === "epc_cost" && v.contract_type !== "EPC" ? null :
          <TextField key={k} className={full ? "full" : ""} label={label} value={v[k]} onChange={(e) => setV({ ...v, [k]: e.target.value })}
            type={type === "multiline" ? "text" : type === "epc_cost" ? "number" : type} multiline={type === "multiline"} minRows={type === "multiline" ? 2 : undefined}
            inputProps={type === "epc_cost" ? {min:0, step:"0.01"} : undefined} InputLabelProps={type === "date" ? { shrink: true } : undefined} />))}</div>
        {certificateProject && <CompletionCertificate pid={certificateProject} />}
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Cancel</Button><Button variant="contained" onClick={() => onSave(v)}>Save</Button></DialogActions>
    </Dialog>
  );
}

type PlantRow = Fin & { id: string; code: string; name: string; stage: string; status: string; cost: number; costSource: string; start: string | null; finish: string | null; expectedFinish: string | null; at_no: string; scheme_no: string; rePlanned: boolean; executing_agency: string; remarks: string; lastMonth: string | null; lastMonthStatus: string | null; canEdit: boolean };

/** Projects → Ongoing → Plant Level AMR Master */
export function PlantAmrMaster() {
  const [params] = useSearchParams();
  const nav = useNavigate();
  const mutate = usePmMutate();
  const { msg, setMsg, run } = useRun();
  const { data } = useQuery({ queryKey: ["pm", "amr-plant"], queryFn: () => get<{ fy: string; threshold: number; showRe: boolean; reEffectiveMonth: string | null; rows: PlantRow[] }>("/monitoring/amr/plant") });
  const [editId, setEditId] = useState<string | null>(null);
  const { data: editProject, isLoading: editLoading, error: editError } = useProject(editId);
  if (!data) return <CircularProgress size={24} />;
  const hl = params.get("id");
  return (
    <div className="pm-page" {...page("Plant Level AMR Master", "Monthly physical, EDC and IDC data is entered in the Plant Level AMR Scheme window")}>
      <Back />
      <Msg m={msg} onClose={() => setMsg(null)} />
      <div className="pm-grid g-4">
        <Kpi label="Plant Level AMR projects" value={data.rows.length} foot={`Report cost up to ₹${data.threshold} Cr`} />
        <Kpi label="Total cost" value={cr(data.rows.reduce((a, r) => a + r.cost, 0))} foot="Report cost" tone="accent" />
        <Kpi label={`Actual FY ${data.fy}`} value={cr(data.rows.reduce((a, r) => a + r.actual, 0))} foot={data.showRe ? `RE ${cr(data.rows.filter(r => r.rePlanned).reduce((a, r) => a + r.re, 0))}` : undefined} tone="green" />
      </div>
      <Card title="Plant Level AMR master">
        <div className="pm-table-wrap"><table className="pm-table">
          <thead><tr><th>Project</th><th>A/T No.</th><th>Executing agency</th><th className="num">Cost</th><th className="num">BE {data.fy}</th>{data.showRe && <th className="num">RE {data.fy}</th>}<th className="num">Actual {data.fy}</th><th>Schedule</th><th>Last month</th><th>Status</th><th /></tr></thead>
          <tbody>{data.rows.map((r) => (
            <tr key={r.id} className={r.id === hl ? "selected" : ""}>
              <td><a onClick={() => nav(`/monitoring/details?id=${r.id}`)}><b>{r.name}</b></a><div className="pm-code">{r.code} · {r.stage}</div></td>
              <td>{r.at_no || "—"}</td><td>{r.executing_agency || "—"}</td><td className="num">{num(r.cost)}</td><td className="num">{num(r.be)}</td>{data.showRe && <td className="num">{r.rePlanned ? num(r.re) : "—"}</td>}<td className="num">{num(r.actual)}</td>
              <td className="pm-small nowrap">{fmtDate(r.start)} → {fmtDate(r.finish)}<div className="pm-muted">exp. {fmtDate(r.expectedFinish)}</div></td>
              <td>{r.lastMonth || "—"}{r.lastMonthStatus && <div><StatusBadge s={r.lastMonthStatus} /></div>}</td>
              <td><StatusBadge s={r.status} /></td>
              <td className="actions">{r.canEdit && <Button size="small" onClick={() => setEditId(r.id)}>Edit</Button>}
                <Button size="small" onClick={() => nav(`/monitoring/plant-scheme?id=${r.id}`)}>Update</Button></td>
            </tr>))}</tbody>
        </table>{!data.rows.length && <Empty>No Plant Level AMR projects</Empty>}</div>
      </Card>
      {editId && editLoading && <CircularProgress size={24} />}
      {editId && (editError || (editProject && !editProject.canEdit)) && <Alert severity="error" onClose={() => setEditId(null)}>{editError ? errorMessage(editError) : "You do not have permission to edit project details."}</Alert>}
      {editId && editProject?.canEdit && <ProjectFormDialog project={editProject} open onClose={() => setEditId(null)} />}
    </div>
  );
}

type MonthRow = { actual_capex: number | string | null; capex_locked: boolean; month: string; label: string; physical_progress: number | string | null; expected_finish: string | null; edc: number | string | null; idc: number | string | null; remarks: string; updated: string; status: string; locked: string };
type SchemeData = { project: { id: string; code: string; name: string; start: string | null; finish: string | null }; fy: string; rows: MonthRow[]; canEdit: boolean; canEditCapex: boolean; cumEdc: number; cumIdc: number };

/** Projects → Ongoing → Plant Level AMR Scheme (monthly physical %, expected finish, EDC, IDC). */
export function PlantAmrScheme() {
  const { me } = usePmMe();
  const { data: projects = [] } = useProjects();
  const [params, setParams] = useSearchParams();
  const mutate = usePmMutate();
  const { msg, setMsg, run } = useRun();
  const plantProjects = projects.filter((p) => p.category === "Plant Level AMR" && !p.dropped && p.monitorable);
  const id = params.get("id") || "";
  const fy = me?.fy || "";
  const { data } = useQuery({ queryKey: ["pm", "scheme", id, fy], enabled: !!id && !!fy, queryFn: () => get<SchemeData>(`/monitoring/amr/plant/${id}/monthly`, { fy }) });
  const [rows, setRows] = useState<MonthRow[]>([]), [dirty, setDirty] = useState(false);
  useEffect(() => { if (data && !dirty) setRows(data.rows.map((r) => ({ ...r }))); }, [data, dirty]);
  const set = (i: number, k: keyof MonthRow, v: string) => { setDirty(true); setRows((r) => r.map((x, j) => (j === i ? { ...x, [k]: v } : x))); };
  const nul = (v: unknown) => (v === "" || v == null ? null : Number(v));
  const save = () => run(async () => {
    const r = await mutate("put", `/amr/plant/${id}/monthly`, { fy, rows: rows.map((r) => ({ month: r.month, physical_progress: nul(r.physical_progress), ...(data?.canEditCapex ? {actual_capex:nul(r.actual_capex)} : {}), expected_finish: r.expected_finish || null, edc: nul(r.edc), idc: nul(r.idc), remarks: r.remarks || "" })) });
    setDirty(false); return r;
  });
  return (
    <div className="pm-page" {...page("Plant Level AMR Scheme", `Project execution · FY ${fy}`)}>
      <Back />
      <Card>
        <div className="pm-actions" style={{flexWrap:"nowrap", overflowX:"auto"}}>
          <TextField select size="small" label="Project" value={plantProjects.some((p) => p.id === id) ? id : ""} sx={{ flex:"1 1 auto", width:"auto", minWidth:160 }}
            onChange={(e) => { setDirty(false); setParams({ id: e.target.value }); }}>
            {plantProjects.map((p) => <MenuItem key={p.id} value={p.id}>{p.code} · {p.name}</MenuItem>)}
          </TextField>
          {(data?.canEdit || data?.canEditCapex) && <Button variant="contained" onClick={save} disabled={!dirty} sx={{flexShrink:0, whiteSpace:"nowrap"}}>Save monthly data</Button>}
        </div>
      </Card>
      <Msg m={msg} onClose={() => setMsg(null)} />
      {!id ? <Card><Empty>Select a Plant Level AMR project.</Empty></Card> : !data ? <CircularProgress size={24} /> : (
        <Card title={`${data.project.code} · ${data.project.name}`} sub={`Schedule ${fmtDate(data.project.start)} → ${fmtDate(data.project.finish)}`}>
          <div className="pm-table-wrap"><table className="pm-table pm-approval">
            <thead><tr><th>Month</th><th>Physical %</th><th>Actual CAPEX (₹ Cr)</th><th>Remarks</th><th>Status (as on month end)</th></tr></thead>
            <tbody>{rows.map((r, i) => {
              const ro = !data.canEdit || !!r.locked;
              return (
                <tr key={r.month} className={r.locked ? "na" : ""}>
                  <td className="nowrap"><b>{r.label}</b>{r.locked && <div className="pm-small pm-muted">🔒 {r.locked}</div>}</td>
                  <td><input type="number" min="0" max="100" step="0.1" value={r.physical_progress ?? ""} disabled={ro} onChange={(e) => set(i, "physical_progress", e.target.value)} style={{ width: 90 }} /></td>
                  <td><input type="number" min="0" step="0.0001" value={r.actual_capex ?? ""} disabled={!data.canEditCapex || r.capex_locked} onChange={(e) => set(i, "actual_capex", e.target.value)} style={{ width: 110 }} /></td>
                  <td><input value={r.remarks || ""} disabled={ro} onChange={(e) => set(i, "remarks", e.target.value)} /></td>
                  <td>{r.status && <StatusBadge s={r.status} />}{r.updated && <div className="pm-small pm-muted">{r.updated}</div>}</td>
                </tr>);
            })}</tbody>
          </table></div>
          <p className="pm-small pm-muted">CAPEX actuals are shared with Project Finance and follow its access and month-lock rules.</p>
        </Card>
      )}
    </div>
  );
}
