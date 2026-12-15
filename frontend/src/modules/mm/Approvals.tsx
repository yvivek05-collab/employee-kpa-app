import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, TextField } from "@mui/material";
import { api, get, errorMessage } from "../../api/client";
import { download } from "../../api/download";
import { ApprovalPanel, Card, Empty, Kpi, Pill } from "../monitoring/components";
import { cr, fmtDate, type ApprovalStage, type Route } from "../monitoring/pm";
import "../monitoring/pm.css";

type Row = {
  project_id: string; reg_no: string; name: string; pr_no: string | null; po_no: string | null; display_no: string; contract_signed: boolean;
  stage: string; stage2_date: string | null; stage2_cost: number | null; loa_date: string | null; effective_date: string | null; finish: string | null;
  schedule_count: number | null; schedule_unit: "Month" | "Week" | null; missing: string[]; released: boolean; can_edit: boolean; admin: boolean; version: number;
  admin_released: boolean; released_by: string | null; release_note: string | null;
  contract_type: "EPC" | "COM" | "BOM" | "BOO" | null; base_cost: number | null; net_itc: number | null; gross_cost: number; gross_source: string; threshold: number; amr: string; monitor_selected: boolean;
  documents: Record<"loa" | "effective", Doc[]>;
  // Only on the single-project read (dialog): the stage-wise approval processes.
  approvalStages?: ApprovalStage[]; id?: string; stageNo?: number; route?: string; routeName?: string;
};
type Doc = { id: string; file_name: string; size: number; by: string; at: string; media_type: string };
type Data = { rows: Row[]; canEdit: boolean; admin: boolean };
type Form = { contract_type: string; amr_category: string; pr_no: string; po_no: string; loa_date: string; effective_date: string; schedule_count: string; schedule_unit: string; base_cost: string; net_itc: string; remark: string };
const page = { "data-page-eyebrow": "Project MM", "data-page-title": "Approval & Contract Data", "data-page-description": "Stage approvals, PR / PO numbers, gross cost, LOA and contract effective date — releases projects to Project Monitoring" };

/** Project MM → Approval & Contract Data (2026-11-20).
 *  · Every stage's approval processes are shown and saved here — the same records as Project Stage Management.
 *  · Gross cost = Base cost + Net of ITC. 30 Cr or more → Corporate AMR; below → Plant Level AMR.
 *  · Saving the contract effective date makes the project Ongoing. Corporate AMR projects then show in Project
 *    Monitoring at once; Plant Level AMR projects once Admin selects them (Project Monitoring → Admin Panel).
 *  Authorised Project MM users fill in empty fields; once saved, only Admin can change a value. */
export function ProjectApprovals() {
  const cache = useQueryClient();
  const { data, isLoading, error } = useQuery({ queryKey: ["mm", "approvals"], queryFn: () => get<Data>("/mm/project-approvals") });
  const [q, setQ] = useState(""), [filter, setFilter] = useState("pending");
  const [edit, setEdit] = useState<Row | null>(null), [form, setForm] = useState<Form | null>(null);
  const [focusedCost, setFocusedCost] = useState<string | null>(null);
  const [busy, setBusy] = useState(false), [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null), [formError, setFormError] = useState("");
  const rows = useMemo(() => (data?.rows || []).filter((r) =>
    (!q || `${r.display_no} ${r.name} ${r.pr_no || ""} ${r.po_no || ""}`.toLowerCase().includes(q.toLowerCase())) &&
    (filter === "all" || (filter === "pending" ? !r.released && r.stage !== "Project Dropped" : r.released))), [data, q, filter]);
  const fill = (r: Row) => setForm({ contract_type: r.contract_type || "", amr_category: r.amr, pr_no: r.pr_no || "", po_no: r.po_no || "", loa_date: r.loa_date || "", effective_date: r.effective_date || "",
    schedule_count: r.schedule_count ? String(r.schedule_count) : "", schedule_unit: r.schedule_unit || "",
    base_cost: r.base_cost == null ? "" : String(r.base_cost), net_itc: r.net_itc == null ? "" : String(r.net_itc), remark: "" });
  const open = async (r: Row) => {
    setFormError(""); setDocs(r.documents || { loa: [], effective: [] });
    try { const full = await get<Row>(`/mm/project-approvals/${r.project_id}`); setEdit(full); fill(full); }
    catch (e) { setMsg({ ok: false, text: errorMessage(e) }); }
  };
  const [docs, setDocs] = useState<Record<"loa" | "effective", Doc[]>>({ loa: [], effective: [] });
  const refresh = () => Promise.all([cache.invalidateQueries({ queryKey: ["mm"] }), cache.invalidateQueries({ queryKey: ["pm"] })]);
  const upload = async (kind: "loa" | "effective", f: File) => {
    if (!edit) return;
    setBusy(true); setFormError("");
    try {
      const r = await api.post(`/mm/project-approvals/${edit.project_id}/documents`, f, { params: { kind, filename: f.name }, headers: { "Content-Type": "application/octet-stream" } });
      setDocs(r.data.data); setMsg({ ok: true, text: r.data.message });
    } catch (e) { setFormError(errorMessage(e)); } finally { setBusy(false); }
  };
  /** LOA / contract document: required before the LOA date / effective date can be saved. */
  const docBox = (kind: "loa" | "effective", label: string) => (
    <div style={{ gridColumn: "1 / -1", border: "1px dashed #b8c4d1", borderRadius: 6, padding: "6px 10px" }}>
      <div className="pm-small"><b>{label}</b> {docs[kind].length ? <Pill tone="green">{docs[kind].length} uploaded</Pill> : <Pill tone="amber">{edit?.admin ? "optional for Admin" : "required before saving the date"}</Pill>}</div>
      {docs[kind].map((d) => <div key={d.id} className="pm-small"><a style={{ cursor: "pointer" }} onClick={() => download(`/mm/project-documents/${d.id}/download`, d.file_name).catch((e) => setFormError(errorMessage(e)))}>{d.file_name}</a>
        <Button size="small" onClick={async () => { try { const response = await api.get(`/mm/project-documents/${d.id}/preview`, { responseType: "blob" }); const url = URL.createObjectURL(response.data); window.open(url, "_blank", "noopener,noreferrer"); setTimeout(() => URL.revokeObjectURL(url), 300000); } catch (e) { setFormError(errorMessage(e)); } }}>View</Button>
        <span className="pm-muted"> · {(d.size / 1024).toFixed(0)} KB · {d.by} · {new Date(d.at).toLocaleString("en-IN")}</span></div>)}
      {edit?.can_edit && <Button size="small" component="label" disabled={busy}>⤒ Upload {kind === "loa" ? "LOA copy" : "signed contract / effective-date document"}
        <input hidden type="file" onChange={(e) => { const f = e.target.files?.[0]; if (f) void upload(kind, f); e.target.value = ""; }} /></Button>}
    </div>);
  const locked = (key: keyof Row) => !!edit && !edit.admin && edit[key] !== null && edit[key] !== "";
  const costsDisabled = form?.contract_type === "COM" || form?.contract_type === "BOM" || form?.contract_type === "BOO";
  const save = async () => {
    if (!edit || !form) return;
    if (!edit.admin && form.loa_date && form.loa_date !== (edit.loa_date || "") && !docs.loa.length) { setFormError("Upload the LOA document before saving the LOA date"); return; }
    if (!edit.admin && form.effective_date && form.effective_date !== (edit.effective_date || "") && !docs.effective.length) { setFormError("Upload the contract / effective-date document before saving the contract effective date"); return; }
    if (!edit.admin && form.contract_type === "EPC" && (form.base_cost === "") !== (form.net_itc === "")) { setFormError("Enter both Base cost and Net of ITC (0 if none)"); return; }
    setBusy(true); setFormError("");
    try {
      // Stage-II approval date / cost are saved in the stage table below (Stage-2 Clearance), not here.
      const body = { ...(form.contract_type ? { contract_type: form.contract_type } : {}), ...(costsDisabled ? { amr_category: form.amr_category } : {}), pr_no: form.pr_no || null, po_no: form.po_no || null, loa_date: form.loa_date || null, effective_date: form.effective_date || null,
        schedule_count: form.schedule_count ? Number(form.schedule_count) : null, schedule_unit: form.schedule_unit || null,
        ...(costsDisabled ? {} : { base_cost: form.base_cost === "" ? null : Number(Number(form.base_cost).toFixed(9)), net_itc: form.net_itc === "" ? null : Number(Number(form.net_itc).toFixed(9)) }),
        remark: form.remark, version: edit.version };
      const r = await api.put(`/mm/project-approvals/${edit.project_id}`, body);
      setMsg({ ok: true, text: `${edit.name}: ${r.data.message}` });
      setEdit(null);
      await refresh();
    } catch (e) { setFormError(errorMessage(e)); } finally { setBusy(false); }
  };
  const saveStages = async (values: unknown[]) => {
    if (!edit) return;
    const r = await api.put(`/mm/project-approvals/${edit.project_id}/stages`, { values }).catch((e) => { throw new Error(errorMessage(e)); });
    setEdit(r.data.data);
    await refresh();
  };
  const all = data?.rows || [];
  /** Admin releases a project to Project Monitoring (Ongoing) now; the details are filled in later. */
  const adminRelease = async (r: Row, action: "release" | "unrelease") => {
    const note = window.prompt(action === "release" ? `Release "${r.name}" to Project Monitoring as Ongoing now? The contract details can be filled in later.\n\nNote (optional):`
      : `Withdraw the Admin release of "${r.name}"? It will show in Project Monitoring again only when its details are complete.\n\nNote (optional):`);
    if (note === null) return;
    try { const res = await api.post(`/monitoring/projects/${r.project_id}/${action}`, { note }); setMsg({ ok: true, text: res.data.message }); await refresh(); }
    catch (e) { setMsg({ ok: false, text: errorMessage(e) }); }
  };
  const field = (k: keyof Form, label: string, type = "text", lockKey?: keyof Row, extra?: object) => (
    <TextField size="small" label={label} type={type} value={((k === "base_cost" || k === "net_itc") && focusedCost !== k && form?.[k] !== "" && form?.[k] != null && Number.isFinite(Number(form[k]))) ? Number(form[k]).toFixed(2) : form?.[k] ?? ""} disabled={(costsDisabled && (k === "base_cost" || k === "net_itc")) || (!!lockKey && locked(lockKey))}
      onFocus={() => { if (k === "base_cost" || k === "net_itc") setFocusedCost(k); }} onBlur={() => setFocusedCost(null)}
      onChange={(e) => setForm((f) => f && { ...f, [k]: e.target.value })} InputLabelProps={type === "date" ? { shrink: true } : undefined}
      helperText={lockKey && locked(lockKey) ? "Saved · Admin only" : undefined} {...extra} />
  );
  const gross = form && form.base_cost !== "" && form.net_itc !== "" ? Number(form.base_cost) + Number(form.net_itc) : 0;
  const threshold = edit?.threshold ?? 30;
  const status = (r: Row) => r.released ? <Pill tone="green">In Monitoring</Pill> : r.stage === "Project Dropped" ? <Pill>Dropped</Pill>
    : r.effective_date && r.amr === "Plant Level AMR" ? <Pill tone="amber">Awaiting Admin selection</Pill> : <Pill tone="amber">Awaiting effective date</Pill>;
  return (
    <div className="pm-page" {...page}>
      {msg && <Alert severity={msg.ok ? "success" : "error"} onClose={() => setMsg(null)}>{msg.text}</Alert>}
      <div className="pm-grid g-4">
        <Kpi label="Registered projects" value={all.length} />
        <Kpi label="In Project Monitoring" value={all.filter((r) => r.released).length} tone="green" foot="Contract effective date saved" />
        <Kpi label="Awaiting" value={all.filter((r) => !r.released && r.stage !== "Project Dropped").length} tone="red" foot="Effective date, or Admin selection below 30 Cr" />
        <Kpi label="Corporate AMR" value={all.filter((r) => r.amr === "Corporate AMR").length} tone="accent" foot={`Gross cost ≥ ${data?.rows[0]?.threshold ?? 30} Cr`} />
      </div>
      <Card title={`Projects (${rows.length})`} sub={data && !data.canEdit ? "View only: your role cannot enter these details" : "Fill in empty fields; once saved, only Admin can change a value. Every change is logged."}
        actions={<div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr) minmax(0, 1fr)", gap: 8, width: "min(420px, 72vw)", maxWidth: "100%" }}>
          <TextField size="small" label="Search" value={q} onChange={(e) => setQ(e.target.value)} />
          <TextField size="small" select label="Show" value={filter} onChange={(e) => setFilter(e.target.value)}>
            <MenuItem value="pending">Awaiting</MenuItem><MenuItem value="released">In Project Monitoring</MenuItem><MenuItem value="all">All projects</MenuItem>
          </TextField></div>}>
        {isLoading ? <CircularProgress size={24} /> : error ? <Alert severity="error">{errorMessage(error)}</Alert> : (
          <div className="pm-table-wrap"><table className="pm-table">
            <thead><tr><th>Project</th><th>PR No.</th><th>PO No.</th><th className="num">Gross cost</th><th>AMR</th><th>Stage-II approval</th><th>LOA date</th><th>Contract effective</th><th>Status</th><th /></tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.project_id}>
                <td><b>{r.name}</b><div className="pm-small pm-muted">{r.display_no || "—"} · {r.stage}</div></td>
                <td className="pm-code">{r.pr_no || "—"}</td>
                <td className="pm-code">{r.po_no || "—"}</td>
                <td className="num nowrap">{r.gross_cost ? cr(r.gross_cost) : "—"}<div className="pm-small pm-muted">{r.gross_source}</div></td>
                <td><Pill tone={r.amr === "Corporate AMR" ? "accent" : undefined}>{r.amr}</Pill></td>
                <td className="nowrap">{fmtDate(r.stage2_date)}</td>
                <td className="nowrap">{fmtDate(r.loa_date)}{r.loa_date && <div className="pm-small pm-muted">{r.documents?.loa.length ? `📎 ${r.documents.loa.length} doc` : "no document"}</div>}</td>
                <td className="nowrap">{fmtDate(r.effective_date)}{r.finish && <div className="pm-small pm-muted">to {fmtDate(r.finish)}</div>}</td>
                <td>{status(r)}
                  {r.admin_released && <div className="pm-small pm-muted">by Admin ({r.released_by})</div>}</td>
                <td className="actions"><Button size="small" onClick={() => void open(r)}>{r.can_edit ? (r.released && !r.admin ? "View / complete" : "Enter details") : "View"}</Button>
                  {data?.admin && r.stage !== "Project Dropped" && !r.admin_released && !r.released && <Button size="small" color="secondary" onClick={() => adminRelease(r, "release")}>Release now</Button>}
                  {data?.admin && r.admin_released && <Button size="small" color="error" onClick={() => adminRelease(r, "unrelease")}>Withdraw release</Button>}</td>
              </tr>))}</tbody>
          </table>{!rows.length && <Empty>No projects in this view.</Empty>}</div>
        )}
      </Card>
      <Dialog open={!!edit} onClose={() => !busy && setEdit(null)} fullWidth maxWidth="lg">
        <DialogTitle>{edit?.name}<div className="pm-small pm-muted">{edit?.display_no || "—"} · {edit?.stage}</div></DialogTitle>
        <DialogContent sx={{ pt: "8px !important" }}>
          {formError && <Alert severity="error" sx={{ mb: 1 }}>{formError}</Alert>}
          {edit && !edit.released && !costsDisabled && <Alert severity="info" sx={{ mb: 1 }}>Saving the contract effective date makes the project Ongoing. With a gross cost of {threshold} Cr or more (Corporate AMR) it shows in Project Monitoring at once; below {threshold} Cr (Plant Level AMR) once Admin selects it in Project Monitoring → Admin Panel → Plant Level AMR Selection.</Alert>}
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 16 }}>
            <TextField size="small" select label="Project type" value={form?.contract_type || ""} disabled={!!edit?.contract_type && !edit?.admin} onChange={e => setForm(f => f && ({ ...f, contract_type: e.target.value }))}>
              <MenuItem value="">Not set</MenuItem><MenuItem value="EPC">EPC</MenuItem><MenuItem value="COM">COM</MenuItem><MenuItem value="BOM">BOM</MenuItem><MenuItem value="BOO">BOO</MenuItem>
            </TextField>
            {costsDisabled ? <TextField size="small" select label="AMR category" value={form?.amr_category || "Plant Level AMR"} onChange={e => setForm(f => f && ({ ...f, amr_category: e.target.value }))}>
              <MenuItem value="Plant Level AMR">Plant Level AMR</MenuItem><MenuItem value="Corporate AMR">Corporate AMR</MenuItem>
            </TextField> : <div />}
            <div />
            {field("pr_no", "PR No. (Purchase Requisition)", "text", "pr_no", { inputProps: { maxLength: 60 } })}
            {field("po_no", "PO No. (Purchase Order)", "text", "po_no", { inputProps: { maxLength: 60 } })}
            <div />
            {field("base_cost", "Base cost (₹ crore)", "number", "base_cost", { inputProps: { min: 0, step: "0.0001" } })}
            {field("net_itc", "Net of ITC (₹ crore)", "number", "net_itc", { inputProps: { min: 0, step: "0.0001" } })}
            <TextField size="small" label="Gross cost (₹ crore)" disabled={costsDisabled} value={gross ? (focusedCost === "gross" ? String(gross) : gross.toFixed(2)) : ""} onFocus={() => setFocusedCost("gross")} onBlur={() => setFocusedCost(null)} InputProps={{ readOnly: true }}
              helperText={costsDisabled ? "Cost entry does not apply to this project type" : gross ? `${gross >= threshold ? "Corporate AMR" : "Plant Level AMR"} · Base cost + Net of ITC` : "Base cost + Net of ITC"} />
            {field("loa_date", "LOA date", "date", "loa_date")}
            {field("effective_date", edit?.admin ? "Contract effective date" : "Contract effective date *", "date", "effective_date")}
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
              {field("schedule_count", "Contract schedule", "number", "schedule_count", { inputProps: { min: 1, max: 1200 } })}
              <TextField size="small" select label="Unit" value={form?.schedule_unit ?? ""} disabled={locked("schedule_unit")}
                onChange={(e) => setForm((f) => f && { ...f, schedule_unit: e.target.value })}>
                <MenuItem value="">—</MenuItem><MenuItem value="Month">Months</MenuItem><MenuItem value="Week">Weeks</MenuItem>
              </TextField>
            </div>
            {docBox("loa", "LOA document")}
            {docBox("effective", "Contract / effective-date document")}
            <TextField size="small" label="Remark" value={form?.remark ?? ""} onChange={(e) => setForm((f) => f && { ...f, remark: e.target.value })} sx={{ gridColumn: "1 / -1" }} inputProps={{ maxLength: 1000 }} />
          </div>
          <div style={{ display: "flex", justifyContent: "flex-end", margin: "8px 0 16px" }}>
            {edit?.can_edit && <Button variant="contained" onClick={save} disabled={busy}>Save contract details</Button>}
          </div>
          {edit?.approvalStages && <ApprovalPanel project={{ id: edit.project_id, stage: edit.stageNo ?? 0, route: (edit.route || "plant") as Route, routeName: edit.routeName || "", approvalStages: edit.approvalStages }}
            onSave={saveStages} stage2Suggestion={form?.base_cost !== "" && form?.net_itc !== "" && form ? { gross, net: Number(form.net_itc) } : undefined} />}
          <p className="pm-small pm-muted">The stage tables are the same records as Project Stage Management: a value saved here shows there and the other way round. Stage-II approval date and cost are in Stage-2 Clearance.</p>
        </DialogContent>
        <DialogActions><Button onClick={() => setEdit(null)} disabled={busy}>Close</Button></DialogActions>
      </Dialog>
    </div>
  );
}
