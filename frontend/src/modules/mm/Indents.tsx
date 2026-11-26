import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Autocomplete, Button, Checkbox, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, MenuItem, TextField } from "@mui/material";
import { api, get } from "../../api/client";
import { download } from "../../api/download";
import { clean, d8, dt16, LeaveNominations, rs, stampNow } from "./AtRegister";
import "../monitoring/pm.css";

type DateEntry = { date: string; note: string; at: string; by: string };
type Upd = { at: string; by: string; action: string; summary: string };
type Row = {
  id: string; sl_no: number; description: string; indenting_department: string; do: string | null; do_code: string | null; dealing_officer_id: string | null;
  indent_no: string; received_date: string | null; estimate: number | null; estimate_note: string | null; nit_date: string | null; sch_tod: string | null;
  act_tod: string | null; price_bid_date: string | null; bid_validity_date: string | null; at_date: string | null; order_value: number | null;
  agency: string | null; remarks: string | null; date_log: Record<string, DateEntry[]>; raw: Record<string, string>; status: string; version: number;
  pending_days: number | null; pending: string; updates: Upd[]; updates_total: number; hidden_updates: number; can_edit: boolean; can_archive: boolean;
  acting_for: string | null; access: string;
};
type Data = { rows: Row[]; officers: { id: string; name: string }[]; departments: string[]; canCreate: boolean; admin: boolean; shown: number; unmappedCodes: string[] };
type MeLite = { officers: { id: string; name: string }[]; canNominate: boolean; teamRecords: boolean; nominatedBy: string[] };
const DATE_COLS: [keyof Row, string][] = [["received_date", "Received Date"], ["nit_date", "NIT Date"], ["sch_tod", "Sch-TOD"], ["act_tod", "Act-TOD"],
  ["price_bid_date", "RA / Price bid opening"], ["bid_validity_date", "Bid validity"], ["at_date", "A/T Date"]];
const page = { "data-page-eyebrow": "Project MM", "data-page-title": "Summary Indent Progress", "data-page-description": "Indent / PR from receipt to A/T · latest 6 updates per case" };

function DateCell({ r, k }: { r: Row; k: keyof Row }) {
  const log = r.date_log?.[k as string] || [], raw = r.raw?.[k as string];
  return <span className="nowrap">{r[k] ? d8(r[k]) : raw || "—"}{log.map((x, i) => <div key={i} className="pm-small pm-muted" title={`Recorded ${dt16(x.at)} by ${x.by}`}>{d8(x.date)}{x.note ? ` · ${x.note}` : ""}</div>)}</span>;
}

/** Project MM → Summary Indent Progress. */
export function IndentProgress() {
  const qc = useQueryClient();
  const [q, setQ] = useState(""), [doF, setDoF] = useState(""), [dept, setDept] = useState(""), [bucket, setBucket] = useState(""), [archived, setArchived] = useState(false);
  const { data, isLoading, error } = useQuery({ queryKey: ["mm", "indents", archived, doF, dept, bucket], queryFn: () => get<Data>("/mm/indents", { archived, do: doF || undefined, dept: dept || undefined, bucket }) });
  const { data: me } = useQuery({ queryKey: ["mm", "me"], queryFn: () => get<MeLite>("/mm/me"), retry: false });
  const [edit, setEdit] = useState<Row | "new" | null>(null), [hist, setHist] = useState<Row | null>(null), [upload, setUpload] = useState(false), [nominate, setNominate] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null), [mapCode, setMapCode] = useState("");
  const rows = useMemo(() => (data?.rows || []).filter((r) => !q || `${r.sl_no} ${r.description} ${r.indent_no} ${r.agency || ""} ${r.remarks || ""} ${r.indenting_department}`.toLowerCase().includes(q.toLowerCase())), [data, q]);
  const done = (text: string) => { setMsg({ ok: true, text }); qc.invalidateQueries({ queryKey: ["mm"] }); };
  if (error) return <Alert severity="warning">{clean(error)}</Alert>;
  const all = data?.rows || [];
  return (
    <div className="pm-page" {...page}>
      <div className="pm-grid g-4">
        <div className="pm-kpi navy"><span>Indents</span><strong>{all.length}</strong><small>{all.filter((r) => !r.at_date).length} without A/T</small></div>
        <div className="pm-kpi green"><span>A/T issued</span><strong>{all.filter((r) => r.at_date).length}</strong></div>
        <div className="pm-kpi accent"><span>Pending &gt; 3 months</span><strong>{all.filter((r) => r.pending === "> 3 months").length}</strong><small>90–180 days since NIT</small></div>
        <div className="pm-kpi red"><span>Pending &gt; 6 months</span><strong>{all.filter((r) => r.pending === "> 6 months").length}</strong><small>Over 180 days since NIT</small></div>
      </div>
      <div className="pm-card">
        <div className="pm-actions">
          <TextField size="small" label="Search description / PR / agency / remarks" value={q} onChange={(e) => setQ(e.target.value)} sx={{ minWidth: 280, flex: 1 }} />
          <TextField select size="small" label="DO" value={doF} onChange={(e) => setDoF(e.target.value)} sx={{ minWidth: 160 }}><MenuItem value="">All</MenuItem>{data?.officers.map((o) => <MenuItem key={o.id} value={o.id}>{o.name}</MenuItem>)}</TextField>
          <TextField select size="small" label="Indenting Dept" value={dept} onChange={(e) => setDept(e.target.value)} sx={{ minWidth: 160 }}><MenuItem value="">All</MenuItem>{data?.departments.map((d) => <MenuItem key={d} value={d}>{d}</MenuItem>)}</TextField>
          <TextField select size="small" label="Show" value={bucket} onChange={(e) => setBucket(e.target.value)} sx={{ minWidth: 170 }}>
            <MenuItem value="">All indents</MenuItem><MenuItem value="3">Pending &gt; 3 months</MenuItem><MenuItem value="6">Pending &gt; 6 months</MenuItem>
            <MenuItem value="open">A/T not issued</MenuItem><MenuItem value="issued">A/T issued</MenuItem></TextField>
        </div>
        <div className="pm-actions" style={{ marginTop: 10 }}>
          {data?.canCreate && <Button variant="contained" onClick={() => setEdit("new")}>＋ Add indent</Button>}
          {data?.canCreate && <Button variant="outlined" onClick={() => setUpload(true)}>⤒ Upload sheet</Button>}
          <Button variant="outlined" onClick={() => download("/mm/indents/export", "Summary_Indent_Progress.xlsx", { archived }).catch((e) => setMsg({ ok: false, text: clean(e) }))}>⤓ Excel</Button>
          {me?.canNominate && <Button variant="outlined" onClick={() => setNominate(true)}>Leave nomination</Button>}
          {rows.some((r) => r.can_archive) && <FormControlLabel control={<Checkbox checked={archived} onChange={(e) => setArchived(e.target.checked)} />} label="Archived" />}
          <span className="pm-small pm-muted">{data?.admin ? "All indents" : `Your indents${me?.teamRecords ? " and your reporting team's (view)" : ""}${me?.nominatedBy?.length ? ` · nominated by ${me.nominatedBy.join(", ")}` : ""}`} · last column: latest {data?.shown ?? 6} updates{data?.admin ? " (older ones: click “older”)" : ""}</span>
        </div>
        {!!data?.unmappedCodes.length && <Alert severity="info" sx={{ mt: 1 }}>DO initials without a user: {data.unmappedCodes.join(", ")}.
          <TextField select size="small" label="Initials" value={mapCode} onChange={(e) => setMapCode(e.target.value)} sx={{ mx: 1, minWidth: 110 }}>{data.unmappedCodes.map((c) => <MenuItem key={c} value={c}>{c}</MenuItem>)}</TextField>
          {mapCode && <Autocomplete size="small" options={me?.officers || []} getOptionLabel={(o) => o.name} sx={{ display: "inline-flex", minWidth: 240, verticalAlign: "middle" }}
            onChange={async (_, o) => { if (!o) return; try { const r = await api.post("/mm/indents/assign-code", { code: mapCode, user_id: o.id }); setMapCode(""); done(r.data.message); } catch (e) { setMsg({ ok: false, text: clean(e) }); } }}
            renderInput={(p) => <TextField {...p} label="is user" />} />}
        </Alert>}
      </div>
      {msg && <Alert severity={msg.ok ? "success" : "error"} onClose={() => setMsg(null)}>{msg.text}</Alert>}
      <section className="pm-card">
        {isLoading || !data ? <CircularProgress size={24} /> : (
          <div className="pm-table-wrap mm-register"><table className="pm-table">
            <thead><tr><th>Sl.</th><th>Description</th><th>Indenting Dept</th><th>DO</th><th>Indent No. / PR No.</th>{DATE_COLS.slice(0, 1).map(([, l]) => <th key={l}>{l}</th>)}
              <th className="num">Estimate (LCNITC)</th>{DATE_COLS.slice(1).map(([, l]) => <th key={l}>{l}</th>)}<th className="num">Order Value (net of ITC)</th><th>Agency</th>
              <th>Present status / Remarks</th><th className="num">Pending &gt; 3 months</th><th className="num">Pending &gt; 6 months</th><th /><th style={{ minWidth: 280 }}>Last Updates (date &amp; time)</th></tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.id} className={r.pending === "> 6 months" ? "mm-overdue" : r.pending ? "mm-pending" : ""}>
                <td>{r.sl_no}</td><td className="mm-desc">{r.description}</td><td>{r.indenting_department || "—"}</td>
                <td>{r.do || "—"}{r.access === "team" && <div className="pm-small pm-muted">team (view)</div>}{r.access === "nominated" && <div className="pm-small pm-muted">nominated</div>}</td>
                <td className="pm-code">{r.indent_no || "—"}</td><td><DateCell r={r} k="received_date" /></td>
                <td className="num nowrap">{r.estimate != null ? rs(r.estimate) : r.estimate_note || "—"}</td>
                {DATE_COLS.slice(1).map(([k]) => <td key={k}><DateCell r={r} k={k} /></td>)}
                <td className="num nowrap">{rs(r.order_value)}</td><td>{r.agency || "—"}</td>
                <td className="mm-desc" style={{ whiteSpace: "pre-line", minWidth: 260 }}>{r.remarks || "—"}</td>
                <td className="num">{r.pending === "> 3 months" ? r.pending_days : "-"}</td><td className="num">{r.pending === "> 6 months" ? r.pending_days : "-"}</td>
                <td className="actions">{r.can_edit && <Button size="small" onClick={() => setEdit(r)}>Edit</Button>}{r.can_archive && <Button size="small" color={r.status === "Archived" ? "primary" : "error"} onClick={async () => {
                  const why = window.prompt(`${r.status === "Archived" ? "Restore" : "Archive"} Sl. No. ${r.sl_no}? Reason:`); if (!why || why.trim().length < 3) return;
                  try { done((await api.post(`/mm/indents/${r.id}/archive`, { reason: why })).data.message); } catch (e) { setMsg({ ok: false, text: clean(e) }); } }}>{r.status === "Archived" ? "Restore" : "Archive"}</Button>}</td>
                <td style={{ minWidth: 280 }}>{r.updates.map((u, i) => <div key={i} className="pm-small" style={{ marginBottom: 4 }}><b>{dt16(u.at)}</b> · {u.by}<div className="pm-muted">{u.summary}</div></div>)}
                  {r.hidden_updates > 0 && (data.admin ? <Button size="small" onClick={() => setHist(r)}>＋ {r.hidden_updates} older</Button> : <div className="pm-small pm-muted">{r.hidden_updates} older update(s) kept by Admin</div>)}</td>
              </tr>))}</tbody>
          </table>{!rows.length && <div className="pm-empty">No indents for these filters</div>}</div>
        )}
      </section>
      {edit && me && <IndentDialog rec={edit === "new" ? null : edit} officers={me.officers} departments={data?.departments || []} onClose={() => setEdit(null)} onSaved={(t) => { setEdit(null); done(t); }} />}
      {hist && <HistoryDialog r={hist} onClose={() => setHist(null)} />}
      {upload && <UploadDialog onClose={() => setUpload(false)} onDone={(t) => { setUpload(false); done(t); }} />}
      {nominate && <LeaveNominations onClose={() => setNominate(false)} onDone={(t) => done(t)} />}
    </div>
  );
}

type Form = Record<string, string>;
const KEYS = ["description", "indenting_department", "dealing_officer_id", "indent_no", "received_date", "estimate", "estimate_note", "nit_date", "sch_tod", "act_tod",
  "price_bid_date", "bid_validity_date", "at_date", "order_value", "agency", "remarks"];

function IndentDialog({ rec, officers, departments, onClose, onSaved }: { rec: Row | null; officers: { id: string; name: string }[]; departments: string[]; onClose: () => void; onSaved: (t: string) => void }) {
  const [v, setV] = useState<Form>(() => Object.fromEntries(KEYS.map((k) => [k, rec && (rec as unknown as Record<string, unknown>)[k] != null ? String((rec as unknown as Record<string, unknown>)[k]) : ""])));
  const [extra, setExtra] = useState<Record<string, { date: string; note: string }[]>>({});
  const [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const set = (k: string) => (e: { target: { value: string } }) => setV((x) => ({ ...x, [k]: e.target.value }));
  const save = async () => {
    setBusy(true); setError("");
    const body: Record<string, unknown> = Object.fromEntries(KEYS.map((k) => [k, v[k] === "" ? null : ["estimate", "order_value"].includes(k) ? Number(v[k]) : v[k]]));
    body.description = v.description; body.indenting_department = v.indenting_department; body.indent_no = v.indent_no;
    const more = Object.fromEntries(Object.entries(extra).map(([k, l]) => [k, l.filter((x) => x.date)]).filter(([, l]) => (l as unknown[]).length));
    if (Object.keys(more).length) body.extra_dates = more;
    if (rec) body.version = rec.version;
    try { const r = rec ? await api.put(`/mm/indents/${rec.id}`, body) : await api.post("/mm/indents", body); onSaved(r.data.message); }
    catch (e) { setError(clean(e)); } finally { setBusy(false); }
  };
  const dt = (k: string, label: string) => (
    <div>
      <TextField fullWidth type="date" label={label} value={v[k]} onChange={set(k)} InputLabelProps={{ shrink: true }}
        helperText={rec && (rec as unknown as Record<string, string>)[k] && v[k] && v[k] !== (rec as unknown as Record<string, string>)[k] ? `Earlier date ${d8((rec as unknown as Record<string, string>)[k])} will be kept` : rec?.raw?.[k] ? `Sheet value: ${rec.raw[k]}` : " "} />
      {(rec?.date_log?.[k] || []).map((x, i) => <div key={i} className="pm-small pm-muted">{d8(x.date)}{x.note ? ` · ${x.note}` : ""} ({dt16(x.at)})</div>)}
      {(extra[k] || []).map((x, i) => <div key={i} style={{ display: "flex", gap: 6, marginTop: 6 }}>
        <TextField size="small" type="date" label="Date" value={x.date} InputLabelProps={{ shrink: true }} onChange={(e) => setExtra((s) => ({ ...s, [k]: s[k].map((y, j) => (j === i ? { ...y, date: e.target.value } : y)) }))} />
        <TextField size="small" label="Note" value={x.note} placeholder="e.g. TOD extended" inputProps={{ maxLength: 200 }} onChange={(e) => setExtra((s) => ({ ...s, [k]: s[k].map((y, j) => (j === i ? { ...y, note: e.target.value } : y)) }))} />
        <Button size="small" onClick={() => setExtra((s) => ({ ...s, [k]: s[k].filter((_, j) => j !== i) }))}>✕</Button></div>)}
      <Button size="small" onClick={() => setExtra((s) => ({ ...s, [k]: [...(s[k] || []), { date: "", note: "" }] }))}>＋ another date</Button>
    </div>);
  return (
    <Dialog open onClose={onClose} maxWidth="lg" fullWidth>
      <DialogTitle>{rec ? `Edit indent · Sl. No. ${rec.sl_no}` : "Add indent"}</DialogTitle>
      <DialogContent>
        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
        {rec?.acting_for && <Alert severity="info" sx={{ mb: 2 }}>You are updating this indent on behalf of {rec.acting_for} (leave nomination).</Alert>}
        <div className="pm-form-grid">
          <TextField required className="full" multiline minRows={2} label="Description" value={v.description} onChange={set("description")} />
          <Autocomplete freeSolo options={departments} value={v.indenting_department} onInputChange={(_, x) => setV((s) => ({ ...s, indenting_department: x }))} renderInput={(p) => <TextField {...p} label="Indenting Dept" />} />
          <TextField select label="DO (Dealing Officer)" value={v.dealing_officer_id} onChange={set("dealing_officer_id")} helperText={rec?.do_code && !rec.dealing_officer_id ? `Sheet initials: ${rec.do_code}` : " "}>
            <MenuItem value="">— not assigned —</MenuItem>{officers.map((o) => <MenuItem key={o.id} value={o.id}>{o.name}</MenuItem>)}</TextField>
          <TextField label="Indent No. / PR No." value={v.indent_no} onChange={set("indent_no")} inputProps={{ maxLength: 80 }} />
          {dt("received_date", "Received Date")}
          <TextField type="number" label="Estimate (LCNITC) ₹" value={v.estimate} onChange={set("estimate")} inputProps={{ min: 0, step: 0.01 }} helperText={v.estimate ? rs(v.estimate) : " "} />
          <TextField label="Estimate note" value={v.estimate_note} onChange={set("estimate_note")} inputProps={{ maxLength: 60 }} helperText="e.g. Not Applicable" />
          {DATE_COLS.slice(1).map(([k, l]) => <div key={k}>{dt(k as string, l)}</div>)}
          <TextField type="number" label="Order Value (net of ITC) ₹" value={v.order_value} onChange={set("order_value")} inputProps={{ min: 0, step: 0.01 }} helperText={v.order_value ? rs(v.order_value) : " "} />
          <TextField label="Name of the Agency" value={v.agency} onChange={set("agency")} inputProps={{ maxLength: 200 }} />
          <div className="full">
            <TextField fullWidth multiline minRows={3} label="Present status / Remarks" value={v.remarks} onChange={set("remarks")}
              onFocus={() => { if (!v.remarks.trim()) setV((x) => ({ ...x, remarks: `${stampNow()} ` })); }} helperText="Each new entry starts with today's date and time automatically" />
            {!!v.remarks.trim() && <Button size="small" onClick={() => setV((x) => ({ ...x, remarks: `${x.remarks.trimEnd()}\n${stampNow()} ` }))}>＋ new dated entry</Button>}
          </div>
        </div>
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Cancel</Button><Button variant="contained" disabled={busy || v.description.trim().length < 3} onClick={save}>{rec ? "Save changes" : "Add indent"}</Button></DialogActions>
    </Dialog>
  );
}

/** Admin: the complete update history of one indent (only the latest 6 show in the register). */
function HistoryDialog({ r, onClose }: { r: Row; onClose: () => void }) {
  const { data, error } = useQuery({ queryKey: ["mm", "indent-history", r.id], queryFn: () => get<{ items: Upd[]; complete: boolean }>(`/mm/indents/${r.id}/history`) });
  return (
    <Dialog open onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>Update history · Sl. No. {r.sl_no}<div className="pm-small pm-muted">{r.description.slice(0, 120)}</div></DialogTitle>
      <DialogContent>
        {error ? <Alert severity="error">{clean(error)}</Alert> : !data ? <CircularProgress size={22} /> : (
          <ul className="pm-timeline">{data.items.map((u, i) => <li key={i}><b>{dt16(u.at)}</b> · {u.by} · {u.action}<div className="pm-small">{u.summary}</div></li>)}</ul>)}
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Close</Button></DialogActions>
    </Dialog>);
}

type Preview = { new: number; skipped: string[]; unmatched_do: string[]; notes: string[]; preview: { description: string; indent_no: string; do: string | null }[] };
function UploadDialog({ onClose, onDone }: { onClose: () => void; onDone: (t: string) => void }) {
  const [file, setFile] = useState<File | null>(null), [pre, setPre] = useState<Preview | null>(null), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const send = async (f: File, apply: boolean) => {
    setBusy(true); setError("");
    try {
      const r = await api.post("/mm/indents/import", f, { params: { apply }, headers: { "Content-Type": "application/octet-stream" } });
      if (apply) onDone(r.data.message); else { setPre(r.data.data); setFile(f); }
    } catch (e) { setError(clean(e)); } finally { setBusy(false); }
  };
  return (
    <Dialog open onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>Upload Summary Indent Progress sheet<div className="pm-small pm-muted">Same format as the "Summary Indent Progress" Excel. New rows are added; rows already in the register (same Indent / PR No. and description) are skipped.</div></DialogTitle>
      <DialogContent>
        {error && <Alert severity="error" sx={{ mb: 1 }}>{error}</Alert>}
        <Button component="label" variant="outlined" disabled={busy}>Choose .xlsx file<input hidden type="file" accept=".xlsx" onChange={(e) => { const f = e.target.files?.[0]; if (f) void send(f, false); e.target.value = ""; }} /></Button>
        {busy && <CircularProgress size={20} sx={{ ml: 2 }} />}
        {pre && <>
          <p><b>{pre.new}</b> new indent(s) · {pre.skipped.length} already in the register</p>
          {!!pre.unmatched_do.length && <Alert severity="info" sx={{ mb: 1 }}>DO initials not matched to a user: {pre.unmatched_do.join(", ")}. They are kept on the rows; Admin maps them to users on the register page.</Alert>}
          {!!pre.notes.length && <Alert severity="warning" sx={{ mb: 1 }}><ul style={{ margin: 0, paddingLeft: 18 }}>{pre.notes.slice(0, 15).map((n) => <li key={n}>{n}</li>)}</ul>{pre.notes.length > 15 && `…and ${pre.notes.length - 15} more`}</Alert>}
          {!!pre.skipped.length && <details><summary>Skipped rows</summary><ul>{pre.skipped.map((n) => <li key={n}>{n}</li>)}</ul></details>}
        </>}
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Cancel</Button><Button variant="contained" disabled={busy || !pre || !pre.new || !file} onClick={() => file && send(file, true)}>Add {pre?.new || ""} indent(s)</Button></DialogActions>
    </Dialog>);
}
