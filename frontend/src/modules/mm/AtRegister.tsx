import { Fragment, useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Autocomplete, Button, Checkbox, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, MenuItem, TextField } from "@mui/material";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, get, errorMessage } from "../../api/client";
import { download } from "../../api/download";
import "../monitoring/pm.css";

type Me = { admin: boolean; codes: string[]; all: boolean; inDepartment: boolean; canCreate: boolean; canArchive: boolean; userId: string;
  options: { sanction: string[]; mode: string[]; bidding: string[]; yesNo: string[]; ip: string[]; status: string[]; departments: string[] };
  officers: { id: string; name: string }[]; columns: { key: string; label: string }[]; mmDepartments: string[]; today: string;
  teamRecords: boolean; canNominate: boolean; nominatedBy: string[] };
type DateEntry = { date: string; note: string; at: string; by: string };
type Rec = Record<string, string | number | null | boolean> & { id: string; sl_no: number; savings_estimate: number | null; tender_status: string; at_pending: boolean; overdue: boolean;
  can_edit: boolean; can_archive: boolean; status: string; dealing_officer: string | null; dealing_officer_id: string | null; ip_bidders: number | null; version: number;
  created_at: string; created_by: string | null; updated_at: string; updated_by: string | null;
  date_log: Record<string, DateEntry[]>; remarks: string | null; last_change: string | null; last_change_by: string | null; acting_for: string | null; access: string };
type Msg = { ok: boolean; text: string } | null;

const MONEY = new Set(["estimate_net", "estimate_gross", "order_net", "order_gross", "negotiation_savings"]);
const DATES = new Set(["tender_date", "last_receipt_date", "at_date", "delivery_date"]);
const inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 });
export const rs = (v: unknown) => (v === null || v === undefined || v === "" ? "—" : inr.format(Number(v)));
export const d8 = (v: unknown) => { if (!v) return "—"; const [y, m, d] = String(v).slice(0, 10).split("-"); return `${d}-${m}-${y}`; };
export const clean = (e: unknown) => errorMessage(e).replace(/Value error, /g, "");
const page = (title: string, description: string) => ({ "data-page-eyebrow": "Project MM", "data-page-title": title, "data-page-description": description });
const useMe = () => useQuery({ queryKey: ["mm", "me"], queryFn: () => get<Me>("/mm/me"), retry: false });

export const dt16 = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleString("en-IN", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }).replace(",", "") : "—");
/** "[dd-mm-yyyy hh:mm]" in the user's local time: every entry of a subjective column starts with it. */
export const stampNow = () => { const d = new Date(), z = (n: number) => String(n).padStart(2, "0"); return `[${z(d.getDate())}-${z(d.getMonth() + 1)}-${d.getFullYear()} ${z(d.getHours())}:${z(d.getMinutes())}]`; };
const SUBJECTIVE = new Set(["description", "remarks"]);
/** Table / view cell: date columns list every date (current first), the last column shows the time stamp of the last change. */
function cellNode(r: Rec, key: string) {
  if (key === "last_change") return <span className="nowrap">{dt16(r.last_change)}<div className="pm-small pm-muted">{r.last_change_by || ""}</div></span>;
  const log = DATES.has(key) ? r.date_log?.[key] || [] : [];
  if (log.length) return <span>{show(r, key)}{log.map((x, i) => <div key={i} className="pm-small pm-muted" title={`Recorded ${dt16(x.at)} by ${x.by}`}>{d8(x.date)}{x.note ? ` · ${x.note}` : ""}</div>)}</span>;
  return show(r, key);
}
function show(r: Rec, key: string) {
  if (key === "integrity_pact") return r.integrity_pact ? `${r.integrity_pact}${r.ip_bidders != null ? ` / ${r.ip_bidders}` : ""}` : "—";
  const v = r[key];
  if (MONEY.has(key)) return rs(v);
  if (DATES.has(key)) return d8(v);
  return v === null || v === "" || v === undefined ? "—" : String(v);
}
function NoAccess({ error }: { error: unknown }) {
  return <Alert severity="warning">{clean(error) || "Project MM is available to the Project MM departments and roles with A/T Register access."}</Alert>;
}

// ------------------------------------------------------------------ filters
type F = Record<"dept" | "tender_from" | "tender_to" | "at_from" | "at_to" | "mode" | "sanction" | "contractor" | "msme" | "l1" | "ip" | "q", string>;
const EMPTY: F = { dept: "", tender_from: "", tender_to: "", at_from: "", at_to: "", mode: "", sanction: "", contractor: "", msme: "", l1: "", ip: "", q: "" };
const params = (f: F, extra: Record<string, unknown> = {}) => ({ ...Object.fromEntries(Object.entries(f).filter(([, v]) => v)), ...extra });

function Filters({ me, f, setF }: { me: Me; f: F; setF: (f: F) => void }) {
  const sel = (k: keyof F, label: string, opts: string[]) => (
    <TextField select size="small" label={label} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} SelectProps={{ displayEmpty: true }} InputLabelProps={{ shrink: true }}>
      <MenuItem value="">All</MenuItem>{opts.map((o) => <MenuItem key={o} value={o}>{o}</MenuItem>)}
    </TextField>);
  const date = (k: keyof F, label: string) => <TextField size="small" type="date" label={label} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} InputLabelProps={{ shrink: true }} />;
  const active = Object.entries(f).filter(([k, v]) => v && k !== "q").length;
  return (
    <div>
      <div className="pm-actions">
        <TextField size="small" label="Search indent / tender / A/T / contractor" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} sx={{ minWidth: 260, flex: 1 }} />
        {(active > 0 || f.q) && <Button size="small" onClick={() => setF(EMPTY)}>Clear filters</Button>}
      </div>
      <details className="mm-filter-box" open={active > 0}>
        <summary>Filters{active ? ` (${active} active)` : ""}</summary>
        <div className="mm-filters">
          <Autocomplete size="small" options={me.options.departments} value={f.dept || null} onChange={(_, v) => setF({ ...f, dept: v || "" })}
            renderInput={(p) => <TextField {...p} label="Indenting Department" />} />
          {date("tender_from", "Tender date from")}{date("tender_to", "Tender date to")}{date("at_from", "A/T date from")}{date("at_to", "A/T date to")}
          {sel("mode", "Mode of Tender", me.options.mode)}{sel("sanction", "Type of Sanction", me.options.sanction)}
          <TextField size="small" label="Contractor / Supplier" value={f.contractor} onChange={(e) => setF({ ...f, contractor: e.target.value })} />
          {sel("msme", "MSME", me.options.yesNo)}{sel("l1", "L-1 awarded", me.options.yesNo)}{sel("ip", "Integrity Pact", me.options.ip)}
        </div>
      </details>
    </div>
  );
}

// ------------------------------------------------------------------ dashboard
type Dash = { scope: string; records: number; totals: { at_issued: number; order_gross: number; savings_estimate: number; negotiation_savings: number };
  status: { status: string; count: number }[]; byDepartment: Summary[]; byMode: Summary[]; monthly: { month: string; count: number; order_gross: number }[]; pending: Rec[]; overdue: Rec[] };
type Summary = { key: string; count: number; estimate: number; order_gross: number; issued: number };

/** Project MM → A/T Dashboard. */
export function AtDashboard() {
  const { data: me, error } = useMe();
  const [f, setF] = useState<F>(EMPTY);
  const [scope, setScope] = useState<"mine" | "department">("mine");
  useEffect(() => { if (me?.all) setScope("department"); }, [me?.all]);
  const { data } = useQuery({ queryKey: ["mm", "dash", scope, f], enabled: !!me, queryFn: () => get<Dash>("/mm/dashboard", params(f, { scope })) });
  if (error) return <NoAccess error={error} />;
  if (!me) return <CircularProgress size={24} />;
  const t = data?.totals;
  return (
    <div className="pm-page" {...page("A/T Dashboard", "Tender-to-A/T status, values and savings")}>
      <div className="pm-card">
        <div className="pm-tabs" style={{ marginBottom: 10 }}>
          <button type="button" className={`pm-tab ${scope === "mine" ? "active" : ""}`} onClick={() => setScope("mine")}>{me.all ? "All records" : "My records"}</button>
          {!me.all && <button type="button" className={`pm-tab ${scope === "department" ? "active" : ""}`} onClick={() => setScope("department")}>Department (consolidated)</button>}
        </div>
        <Filters me={me} f={f} setF={setF} />
      </div>
      {!data ? <CircularProgress size={24} /> : <>
        <div className="pm-grid g-4">
          <div className="pm-kpi navy"><span>Total A/Ts issued</span><strong>{t!.at_issued}</strong><small>of {data.records} record(s)</small></div>
          <div className="pm-kpi accent"><span>Total gross order value</span><strong>{rs(t!.order_gross)}</strong></div>
          <div className="pm-kpi green"><span>Savings against estimate</span><strong>{rs(t!.savings_estimate)}</strong><small>Estimate (net) − Order value (net)</small></div>
          <div className="pm-kpi teal"><span>Negotiation savings</span><strong>{rs(t!.negotiation_savings)}</strong><small>As entered by dealing officers</small></div>
        </div>
        <div className="pm-grid g-4">{data.status.map((s) => <div key={s.status} className="pm-kpi"><span>{s.status}</span><strong>{s.count}</strong></div>)}</div>
        <div className="pm-grid g-2">
          <SummaryTable title="Department-wise summary" rows={data.byDepartment} />
          <SummaryTable title="Mode-of-tender-wise summary" rows={data.byMode} />
        </div>
        <section className="pm-card"><header className="pm-card-head"><div><h2>Monthly A/T issue trend</h2><p>Number of A/Ts and gross order value by A/T month</p></div></header>
          {data.monthly.length ? <div style={{ width: "100%", height: 260 }}><ResponsiveContainer>
            <BarChart data={data.monthly.map((m) => ({ month: m.month, "A/Ts": m.count, "Order value (₹ lakh)": Math.round(m.order_gross / 1000) / 100 }))}>
              <CartesianGrid stroke="#edf1f5" /><XAxis dataKey="month" fontSize={12} /><YAxis yAxisId="a" fontSize={12} allowDecimals={false} /><YAxis yAxisId="b" orientation="right" fontSize={12} />
              <Tooltip /><Legend /><Bar yAxisId="a" dataKey="A/Ts" fill="#0f2a4a" /><Bar yAxisId="b" dataKey="Order value (₹ lakh)" fill="#c77700" />
            </BarChart></ResponsiveContainer></div> : <div className="pm-empty">No A/Ts issued for these filters</div>}
        </section>
        <div className="pm-grid g-2">
          <MiniList title="Pending A/T records" sub="A/T No. or A/T Date not yet entered" rows={data.pending} />
          <MiniList title="Overdue delivery / contract validity" sub="Validity date before today" rows={data.overdue} date="delivery_date" />
        </div>
        {scope === "department" && !me.all && <Alert severity="info">Department figures are consolidated; the record lists show only your own records.</Alert>}
      </>}
    </div>
  );
}
function SummaryTable({ title, rows }: { title: string; rows: Summary[] }) {
  return (
    <section className="pm-card"><header className="pm-card-head"><div><h2>{title}</h2></div></header>
      <div className="pm-table-wrap"><table className="pm-table"><thead><tr><th /><th className="num">Records</th><th className="num">A/Ts</th><th className="num">Estimate (net)</th><th className="num">Gross order value</th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.key}><td>{r.key}</td><td className="num">{r.count}</td><td className="num">{r.issued}</td><td className="num">{rs(r.estimate)}</td><td className="num">{rs(r.order_gross)}</td></tr>)}</tbody>
      </table>{!rows.length && <div className="pm-empty">No records</div>}</div>
    </section>);
}
function MiniList({ title, sub, rows, date = "tender_date" }: { title: string; sub: string; rows: Rec[]; date?: string }) {
  return (
    <section className="pm-card"><header className="pm-card-head"><div><h2>{title} · {rows.length}</h2><p>{sub}</p></div></header>
      <div className="pm-table-wrap"><table className="pm-table"><thead><tr><th>Sl.</th><th>Tender No.</th><th>Description</th><th>{date === "delivery_date" ? "Validity" : "Tender date"}</th><th>Officer</th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.id}><td>{r.sl_no}</td><td className="pm-code">{String(r.tender_no)}</td><td>{String(r.description).slice(0, 60)}</td><td className="nowrap">{d8(r[date])}</td><td>{r.dealing_officer || "—"}</td></tr>)}</tbody>
      </table>{!rows.length && <div className="pm-empty">None</div>}</div>
    </section>);
}

// ------------------------------------------------------------------ register
/** Project MM → Online A/T Register (26 columns in the specified order). */
export function AtRegisterPage() {
  const { data: me, error } = useMe();
  const qc = useQueryClient();
  const [f, setF] = useState<F>(EMPTY), [archived, setArchived] = useState(false);
  const [edit, setEdit] = useState<Rec | "new" | null>(null), [view, setView] = useState<string | null>(null), [msg, setMsg] = useState<Msg>(null);
  const [nominate, setNominate] = useState(false);
  const { data: rows, isLoading } = useQuery({ queryKey: ["mm", "records", f, archived], enabled: !!me, queryFn: () => get<Rec[]>("/mm/records", params(f, { archived })) });
  if (error) return <NoAccess error={error} />;
  if (!me) return <CircularProgress size={24} />;
  const exp = async (format: "xlsx" | "pdf") => {
    try { await download("/mm/export", `AT_Register.${format}`, params(f, { format, archived })); }
    catch (e) { setMsg({ ok: false, text: clean(e) }); }
  };
  const done = (text: string) => { setMsg({ ok: true, text }); qc.invalidateQueries({ queryKey: ["mm"] }); };
  return (
    <div className="pm-page" {...page("Online A/T Register", "Tender to Acceptance of Tender: capture, track, search, filter and export")}>
      <div className="pm-card">
        <Filters me={me} f={f} setF={setF} />
        <div className="pm-actions" style={{ marginTop: 10 }}>
          {me.canCreate && <Button variant="contained" onClick={() => setEdit("new")}>＋ Add New A/T Record</Button>}
          <Button variant="outlined" onClick={() => exp("xlsx")}>⤓ Excel</Button>
          <Button variant="outlined" onClick={() => exp("pdf")}>⤓ PDF</Button>
          {me.canArchive && <FormControlLabel control={<Checkbox checked={archived} onChange={(e) => setArchived(e.target.checked)} />} label="Show archived records" />}
          {me.canNominate && <Button variant="outlined" onClick={() => setNominate(true)}>Leave nomination</Button>}
          <span className="pm-small pm-muted">{me.all ? "All records" : `Your register${me.teamRecords ? " and your reporting team's registers (view)" : ""}${me.nominatedBy.length ? ` · nominated by ${me.nominatedBy.join(", ")}` : ""}`} · <span className="mm-legend pending">A/T pending</span> <span className="mm-legend overdue">validity overdue</span></span>
        </div>
      </div>
      {msg && <Alert severity={msg.ok ? "success" : "error"} onClose={() => setMsg(null)}>{msg.text}</Alert>}
      <section className="pm-card">
        {isLoading || !rows ? <CircularProgress size={24} /> : (
          <div className="pm-table-wrap mm-register"><table className="pm-table">
            <thead><tr>{me.columns.filter((c) => c.key !== "last_change").map((c) => <th key={c.key} className={MONEY.has(c.key) ? "num" : ""}>{c.label}</th>)}<th className="num">Savings against Estimate (₹)</th><th>Status</th><th>Dealing Officer</th><th /><th>Last Change (Date &amp; Time)</th></tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.id} className={`click ${r.at_pending ? "mm-pending" : ""} ${r.overdue ? "mm-overdue" : ""}`} onClick={() => setView(r.id)}>
                {me.columns.filter((c) => c.key !== "last_change").map((c) => <td key={c.key} className={MONEY.has(c.key) ? "num nowrap" : DATES.has(c.key) ? "nowrap" : SUBJECTIVE.has(c.key) ? "mm-desc" : ""} style={SUBJECTIVE.has(c.key) ? { whiteSpace: "pre-line" } : undefined}>{cellNode(r, c.key)}</td>)}
                <td className="num nowrap">{rs(r.savings_estimate)}</td>
                <td className="nowrap">{r.tender_status}{r.status === "Archived" && <div className="pm-small pm-muted">Archived</div>}</td>
                <td>{r.dealing_officer || "—"}{r.access === "team" && <div className="pm-small pm-muted">team (view)</div>}{r.access === "nominated" && <div className="pm-small pm-muted">nominated</div>}</td>
                <td className="actions" onClick={(e) => e.stopPropagation()}>{r.can_edit && <Button size="small" onClick={() => setEdit(r)}>Edit</Button>}</td>
                <td>{cellNode(r, "last_change")}</td>
              </tr>))}</tbody>
          </table>{!rows.length && <div className="pm-empty">No A/T records for these filters</div>}</div>
        )}
      </section>
      {edit && <RecordDialog me={me} rec={edit === "new" ? null : edit} onClose={() => setEdit(null)} onSaved={(t) => { setEdit(null); done(t); }} />}
      {nominate && <LeaveNominations onClose={() => setNominate(false)} onDone={(t) => done(t)} />}
      {view && <RecordView id={view} me={me} onClose={() => setView(null)} onEdit={(r) => { setView(null); setEdit(r); }} onDone={(t) => { setView(null); done(t); }} />}
    </div>
  );
}

type Form = Record<string, string>;
const FIELD_KEYS = ["indent_no", "indenting_department", "tender_no", "tender_date", "bidding_type", "last_receipt_date", "description", "estimate_net", "estimate_gross",
  "sanction_type", "tender_mode", "bids_received", "tech_disqualified", "price_bids_opened", "l1_awarded", "at_no", "at_date", "contractor", "order_net", "order_gross",
  "delivery_date", "negotiation", "negotiation_savings", "msme", "integrity_pact", "ip_bidders", "dealing_officer_id", "remarks",
  // 2026-11-28: registered project (auto-fetch), Vendor Master, bid validity; the approved schedule is kept.
  "project_id", "vendor_id", "l1_vendor_id", "bid_validity_date", "schedule_count", "schedule_unit"];
const INTS = new Set(["bids_received", "tech_disqualified", "price_bids_opened", "ip_bidders", "schedule_count"]);
type ChainProject = { tender_mode: string | null; project_id: string; indent_no: string; name: string; description: string; indenting_department: string; sanction_type: string;
  dealing_officer_id: string | null; nit_date: string | null; offer_opening_date: string | null; ra_date: string | null;
  estimate: { uses_itc: boolean; net: number | null; gross: number | null; source: string; gst_rate: number | null; frozen: boolean } };
type Vendor = { id: string; name: string; gstin: string | null; msme: string; contact_person: string | null; mobile: string | null; email: string | null; is_active: boolean };

function RecordDialog({ me, rec, onClose, onSaved }: { me: Me; rec: Rec | null; onClose: () => void; onSaved: (t: string) => void }) {
  const [v, setV] = useState<Form>(() => Object.fromEntries(FIELD_KEYS.map((k) => [k, rec && rec[k] != null ? String(rec[k]) : k === "dealing_officer_id" && !rec ? (me.officers.some((o) => o.id === me.userId) ? me.userId : "") : ""])));
  const [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const [extra, setExtra] = useState<Record<string, { date: string; note: string }[]>>({});
  const set = (k: string) => (e: { target: { value: string } }) => setV((x) => ({ ...x, [k]: e.target.value }));
  const local: string[] = useMemo(() => {
    const e: string[] = [];
    if (v.tender_date && v.last_receipt_date && v.tender_date > v.last_receipt_date) e.push("Tender Date cannot be later than the Last Date of Receipt of Tender");
    if (v.at_date && v.tender_date && v.at_date < v.tender_date) e.push("A/T Date cannot be earlier than Tender Date");
    const bids = v.bids_received === "" ? null : Number(v.bids_received);
    if (v.price_bids_opened !== "" && (bids === null || Number(v.price_bids_opened) > bids)) e.push("Price Bids Opened cannot exceed Bids Received");
    if (v.tech_disqualified !== "" && (bids === null || Number(v.tech_disqualified) > bids)) e.push("Technically disqualified parties cannot exceed Bids Received");
    return e;
  }, [v]);
  const { data: projects } = useQuery({ queryKey: ["mm", "chain", "projects"], queryFn: () => get<ChainProject[]>("/mm/chain/projects") });
  const { data: vendors } = useQuery({ queryKey: ["mm", "chain", "vendors"], queryFn: () => get<Vendor[]>("/mm/chain/vendors") });
  const linked = projects?.find((p) => p.project_id === v.project_id) || null;
  const vendor = vendors?.find((x) => x.id === v.vendor_id) || null;
  const gstRate = linked?.estimate.gst_rate ?? 18;
  /** Single-entry rule: a registered project's details and Dynamic Estimate are fetched, not typed. */
  useEffect(() => {
    if (!linked) return;
    setV((x) => ({ ...x, indent_no: linked.indent_no, indenting_department: linked.indenting_department, description: linked.description || linked.name,
      tender_mode: !rec && linked.tender_mode && me.options.mode.includes(linked.tender_mode) ? linked.tender_mode : x.tender_mode,
      sanction_type: me.options.sanction.includes(linked.sanction_type) ? linked.sanction_type : x.sanction_type,
      estimate_net: linked.estimate.net == null ? "" : String(linked.estimate.net), estimate_gross: linked.estimate.gross == null ? "" : String(linked.estimate.gross),
      dealing_officer_id: x.dealing_officer_id || linked.dealing_officer_id || "" }));
  }, [linked?.project_id, linked?.estimate.net]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (vendor) setV((x) => ({ ...x, contractor: vendor.name, msme: vendor.msme })); }, [vendor?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    setV((x) => {
      const l1 = x.vendor_id && x.l1_vendor_id ? (x.vendor_id === x.l1_vendor_id ? "Yes" : "No") : x.l1_awarded;
      const gross = x.order_net !== "" ? String(Math.round(Number(x.order_net) * (1 + gstRate / 100) * 100) / 100) : x.order_gross;
      return l1 === x.l1_awarded && gross === x.order_gross ? x : { ...x, l1_awarded: l1, order_gross: gross };
    });
  }, [v.vendor_id, v.l1_vendor_id, v.order_net, gstRate]);
  const savings = v.estimate_net !== "" && v.order_net !== "" ? Number(v.estimate_net) - Number(v.order_net) : null;
  const save = async () => {
    setBusy(true); setError("");
    const body: Record<string, unknown> = {};
    for (const k of FIELD_KEYS) body[k] = v[k] === "" ? null : INTS.has(k) ? Number(v[k]) : MONEY.has(k) ? Number(v[k]) : v[k];
    if (v.negotiation !== "Yes") body.negotiation_savings = null;
    if (rec) body.version = rec.version;
    const more = Object.fromEntries(Object.entries(extra).map(([k, l]) => [k, l.filter((x) => x.date)]).filter(([, l]) => (l as unknown[]).length));
    if (Object.keys(more).length) body.extra_dates = more;
    try {
      const r = rec ? await api.put(`/mm/records/${rec.id}`, body) : await api.post("/mm/records", body);
      onSaved(r.data.message);
    } catch (e) { setError(clean(e)); } finally { setBusy(false); }
  };
  const txt = (k: string, label: string, req = false, full = false) => <TextField required={req} className={full ? "full" : ""} label={label} value={v[k]} onChange={set(k)} />;
  /** Date column: the current date, the dates already recorded, and "+ another date" with a note (e.g. Extension-1, Part delivery). */
  const dt = (k: string, label: string, req = false) => (
    <div>
      <TextField fullWidth required={req} type="date" label={label} value={v[k]} onChange={set(k)} InputLabelProps={{ shrink: true }}
        helperText={rec && rec[k] && v[k] && v[k] !== rec[k] ? `Earlier date ${d8(rec[k])} will be kept in the record` : " "} />
      {(rec?.date_log?.[k] || []).map((x, i) => <div key={i} className="pm-small pm-muted">{d8(x.date)}{x.note ? ` · ${x.note}` : ""} <span title={x.by}>({dt16(x.at)})</span></div>)}
      {(extra[k] || []).map((x, i) => <div key={i} style={{ display: "flex", gap: 6, marginTop: 6 }}>
        <TextField size="small" type="date" value={x.date} onChange={(e) => setExtra((s) => ({ ...s, [k]: s[k].map((y, j) => (j === i ? { ...y, date: e.target.value } : y)) }))} InputLabelProps={{ shrink: true }} label="Date" />
        <TextField size="small" value={x.note} label="Note" placeholder="e.g. Extension-1" inputProps={{ maxLength: 200 }} onChange={(e) => setExtra((s) => ({ ...s, [k]: s[k].map((y, j) => (j === i ? { ...y, note: e.target.value } : y)) }))} />
        <Button size="small" onClick={() => setExtra((s) => ({ ...s, [k]: s[k].filter((_, j) => j !== i) }))}>✕</Button></div>)}
      <Button size="small" onClick={() => setExtra((s) => ({ ...s, [k]: [...(s[k] || []), { date: "", note: "" }] }))}>＋ another date</Button>
    </div>);
  /** Subjective column: starts with today's date and time; "+ new dated entry" adds a new stamped line. */
  const subj = (k: string, label: string, req = false) => (
    <div className="full">
      <TextField fullWidth required={req} multiline minRows={2} label={label} value={v[k]} onChange={set(k)}
        onFocus={() => { if (!v[k].trim()) setV((x) => ({ ...x, [k]: `${stampNow()} ` })); }}
        helperText="Each entry starts with today's date and time automatically" />
      {!!v[k].trim() && <Button size="small" onClick={() => setV((x) => ({ ...x, [k]: `${x[k].trimEnd()}\n${stampNow()} ` }))}>＋ new dated entry</Button>}
    </div>);
  const num = (k: string, label: string) => <TextField type="number" label={label} value={v[k]} onChange={set(k)} inputProps={{ min: 0, step: 1 }} />;
  const money = (k: string, label: string, req = false) => <TextField required={req} type="number" label={label} value={v[k]} onChange={set(k)} inputProps={{ min: 0, step: 0.01 }}
    helperText={v[k] !== "" ? rs(v[k]) : " "} />;
  const sel = (k: string, label: string, opts: string[], req = false) => (
    <TextField required={req} select label={label} value={v[k]} onChange={set(k)}><MenuItem value="">—</MenuItem>{opts.map((o) => <MenuItem key={o} value={o}>{o}</MenuItem>)}</TextField>);
  return (
    <Dialog open onClose={onClose} maxWidth="lg" fullWidth>
      <DialogTitle>{rec ? `Edit A/T record · Sl. No. ${rec.sl_no}` : "Add New A/T Record"}</DialogTitle>
      <DialogContent>
        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
        {!!local.length && <Alert severity="warning" sx={{ mb: 2 }}><ul style={{ margin: 0, paddingLeft: 18 }}>{local.map((x) => <li key={x}>{x}</li>)}</ul></Alert>}
        <h3 className="pm-subhead">Project <span className="pm-small pm-muted">(fetched from Project Registration and Project Stage Management)</span></h3>
        <div className="pm-form-grid">
          <Autocomplete className="full" options={projects || []} value={linked} getOptionLabel={(p) => `${p.indent_no} · ${p.name}`}
            isOptionEqualToValue={(a, b) => a.project_id === b.project_id}
            onChange={(_, p) => setV((x) => ({ ...x, project_id: p?.project_id || "" }))}
            renderInput={(p) => <TextField {...p} label="Registered project (Indent No. / PR No.)" helperText={linked ? "Indent No., department, description, sanction and estimates are fetched and cannot be typed here" : "Choose the registered project; older records without one keep their own values"} />} />
          {linked && <>
            <TextField label="Dynamic Estimate – Net of ITC (₹)" value={rs(linked.estimate.net)} InputProps={{ readOnly: true }} helperText={`${linked.estimate.source}${linked.estimate.frozen ? " · final (frozen)" : ""}`} />
            <TextField label="Dynamic Gross Estimate (₹)" value={rs(linked.estimate.gross)} InputProps={{ readOnly: true }} helperText={linked.estimate.uses_itc ? "Basic Estimate + ITC" : `GST ${linked.estimate.gst_rate ?? "—"}% (GST Master)`} />
            <TextField label="NIT Date (Tendering item 19)" value={d8(linked.nit_date)} InputProps={{ readOnly: true }} />
            <TextField label="Offer Opening Date (item 20)" value={d8(linked.offer_opening_date)} InputProps={{ readOnly: true }} />
            <TextField label="RA / Price Bid Opening Date (item 29 / 30)" value={d8(linked.ra_date)} InputProps={{ readOnly: true }} />
          </>}
        </div>
        <h3 className="pm-subhead">Tender</h3>
        <div className="pm-form-grid">
          {linked ? <TextField label="Indent No. / PR No." value={v.indent_no} InputProps={{ readOnly: true }} /> : txt("indent_no", "Indent No.", true)}
          {linked ? <TextField label="Indenting Department" value={v.indenting_department} InputProps={{ readOnly: true }} />
            : <Autocomplete options={me.options.departments} freeSolo value={v.indenting_department} onInputChange={(_, x) => setV((s) => ({ ...s, indenting_department: x }))}
              renderInput={(p) => <TextField {...p} required label="Indenting Department" />} />}
          {txt("tender_no", "Tender No.", true)}
          {dt("tender_date", "Tender Date", true)}
          {sel("bidding_type", "Type of Bidding", me.options.bidding, true)}
          {dt("last_receipt_date", "Last Date of Receipt of Tender", true)}
          {linked ? <TextField className="full" multiline label="Description" value={v.description} InputProps={{ readOnly: true }} /> : subj("description", "Description", true)}
          {!linked && money("estimate_net", "Estimate – Net of ITC (₹)", true)}
          {!linked && money("estimate_gross", "Gross Estimate – Including GST (₹)", true)}
          {linked ? <TextField label="Type of Sanction" value={v.sanction_type} InputProps={{ readOnly: true }} /> : sel("sanction_type", "Type of Sanction", me.options.sanction, true)}
          {sel("tender_mode", "Mode of Tender", Array.from(new Set([...me.options.mode, ...(rec?.tender_mode ? [String(rec.tender_mode)] : [])])), true)}
        </div>
        <h3 className="pm-subhead">Bids and evaluation</h3>
        <div className="pm-form-grid">
          {num("bids_received", "No. of Bids Received")}
          {num("tech_disqualified", "No. of Parties Not Qualified After Technical Evaluation")}
          {num("price_bids_opened", "No. of Price Bids Opened")}
          <TextField type="date" label="Bid Validity Date" value={v.bid_validity_date} onChange={set("bid_validity_date")} InputLabelProps={{ shrink: true }} />
          <Autocomplete options={(vendors || []).filter((x) => x.is_active || x.id === v.l1_vendor_id)} value={vendors?.find((x) => x.id === v.l1_vendor_id) || null}
            getOptionLabel={(x) => x.name} onChange={(_, x) => setV((s) => ({ ...s, l1_vendor_id: x?.id || "" }))}
            renderInput={(p) => <TextField {...p} label="L-1 bidder (Vendor Master)" />} />
        </div>
        <h3 className="pm-subhead">Acceptance of Tender <span className="pm-small pm-muted">(fill when the A/T is issued — all fields below are then required)</span></h3>
        <div className="pm-form-grid">
          {txt("at_no", "A/T No.")}
          {dt("at_date", "A/T Date")}
          <Autocomplete options={(vendors || []).filter((x) => x.is_active || x.id === v.vendor_id)} value={vendor} getOptionLabel={(x) => x.name}
            onChange={(_, x) => setV((s) => ({ ...s, vendor_id: x?.id || "" }))}
            renderInput={(p) => <TextField {...p} label="Contractor / Supplier (Vendor Master)" helperText={vendor ? `GSTIN ${vendor.gstin || "—"} · MSME ${vendor.msme} · ${[vendor.contact_person, vendor.mobile, vendor.email].filter(Boolean).join(" · ") || "no contact"}` : v.contractor ? `Recorded as: ${v.contractor}` : "Add vendors in Project MM → Masters"} />} />
          {v.vendor_id && v.l1_vendor_id ? <TextField label="Whether Contract Awarded to L-1?" value={v.l1_awarded} InputProps={{ readOnly: true }} helperText="Compared with the L-1 bidder" />
            : sel("l1_awarded", "Whether Contract Awarded to L-1?", me.options.yesNo)}
          {money("order_net", "Order Value – Net of ITC (₹)")}
          <TextField label="Gross Order Value – Including GST (₹)" value={v.order_gross === "" ? "" : rs(v.order_gross)} InputProps={{ readOnly: true }} helperText={`Net order value + GST ${gstRate}%`} />
          {dt("delivery_date", "Delivery / Contract Validity Date")}
          {sel("negotiation", "Negotiation Conducted?", me.options.yesNo)}
          {v.negotiation === "Yes" ? money("negotiation_savings", "Savings Obtained Through Negotiation (₹)", true) : <span />}
          {vendor ? <TextField label="MSME Applicable?" value={v.msme} InputProps={{ readOnly: true }} helperText="From the Vendor Master" /> : sel("msme", "MSME Applicable?", me.options.yesNo)}
          {sel("integrity_pact", "Integrity Pact Signed", me.options.ip)}
          {num("ip_bidders", "Integrity Pact – No. of Bidders")}
          <TextField label="Savings against Estimate (calculated)" value={savings === null ? "" : rs(savings)} InputProps={{ readOnly: true }} helperText="Current Dynamic Estimate (Net of ITC) − Order Value Net of ITC" />
        </div>
        <h3 className="pm-subhead">Remarks</h3>
        <div className="pm-form-grid">{subj("remarks", "Remarks / status notes")}</div>
        {rec?.acting_for && <Alert severity="info" sx={{ mt: 1 }}>You are updating this record on behalf of {rec.acting_for} (leave nomination).</Alert>}
        <h3 className="pm-subhead">Assignment</h3>
        <div className="pm-form-grid">
          <TextField select label="Dealing Officer" value={v.dealing_officer_id} onChange={set("dealing_officer_id")} helperText="The dealing officer sees and updates this record">
            <MenuItem value="">— not assigned —</MenuItem>{me.officers.map((o) => <MenuItem key={o.id} value={o.id}>{o.name}</MenuItem>)}</TextField>
        </div>
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Cancel</Button><Button variant="contained" disabled={busy || local.length > 0} onClick={save}>{rec ? "Save changes" : "Add record"}</Button></DialogActions>
    </Dialog>
  );
}

type Detail = Rec & { history: { at: string; by: string; action: string; changes: Record<string, [unknown, unknown]>; remark: string }[] };

function RecordView({ id, me, onClose, onEdit, onDone }: { id: string; me: Me; onClose: () => void; onEdit: (r: Rec) => void; onDone: (t: string) => void }) {
  const { data: r } = useQuery({ queryKey: ["mm", "record", id], queryFn: () => get<Detail>(`/mm/records/${id}`) });
  const [reason, setReason] = useState(""), [error, setError] = useState("");
  const label = (k: string) => me.columns.find((c) => c.key === k)?.label || k.replace(/_/g, " ");
  const toggle = async (action: "archive" | "restore") => {
    try { const res = await api.post(`/mm/records/${id}/${action}`, { reason }); onDone(res.data.message); } catch (e) { setError(clean(e)); }
  };
  return (
    <Dialog open onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>A/T record · Sl. No. {r?.sl_no ?? ""}</DialogTitle>
      <DialogContent>
        {!r ? <CircularProgress size={24} /> : <>
          {error && <Alert severity="error" sx={{ mb: 1 }}>{error}</Alert>}
          {r.at_pending && <Alert severity="warning" sx={{ mb: 1 }}>A/T No. or A/T Date is pending.</Alert>}
          {r.overdue && <Alert severity="error" sx={{ mb: 1 }}>Delivery / contract validity date has passed.</Alert>}
          <dl className="pm-dl">
            {me.columns.map((c) => <Fragment key={c.key}><dt>{c.label}</dt><dd style={SUBJECTIVE.has(c.key) ? { whiteSpace: "pre-line" } : undefined}>{cellNode(r, c.key)}</dd></Fragment>)}
            <dt>Savings against Estimate</dt><dd>{rs(r.savings_estimate)}</dd>
            <dt>Tender status</dt><dd>{r.tender_status}{r.status === "Archived" ? " · Archived" : ""}</dd>
            <dt>Dealing Officer</dt><dd>{r.dealing_officer || "—"}</dd>
            <dt>Created</dt><dd>{new Date(r.created_at).toLocaleString("en-IN")} · {r.created_by || "—"}</dd>
            <dt>Last modified</dt><dd>{new Date(r.updated_at).toLocaleString("en-IN")} · {r.updated_by || "—"}</dd>
          </dl>
          <h3 className="pm-subhead">Change history</h3>
          <ul className="pm-timeline">{r.history.map((h, i) => (
            <li key={i} className={h.action === "Archived" ? "rej" : ""}><b>{h.action}</b> · {h.by}<div className="pm-small pm-muted">{new Date(h.at).toLocaleString("en-IN")}{h.remark ? ` · “${h.remark}”` : ""}</div>
              {(h.action === "Updated" || h.action === "Created") && <div className="pm-small">{Object.entries(h.changes).map(([k, [a, b]]) => <div key={k}>{label(k)}: {String(a ?? "—")} → {String(b ?? "—")}</div>)}</div>}</li>))}</ul>
          {r.can_archive && <TextField fullWidth size="small" sx={{ mt: 2 }} label={r.status === "Archived" ? "Reason for restoring" : "Reason for archiving"} value={reason} onChange={(e) => setReason(e.target.value)} />}
        </>}
      </DialogContent>
      <DialogActions>
        {r?.can_archive && (r.status === "Archived"
          ? <Button disabled={reason.trim().length < 3} onClick={() => toggle("restore")}>Restore</Button>
          : <Button color="error" disabled={reason.trim().length < 3} onClick={() => toggle("archive")}>Archive</Button>)}
        <Button onClick={onClose}>Close</Button>
        {r?.can_edit && <Button variant="contained" onClick={() => onEdit(r)}>Edit</Button>}
      </DialogActions>
    </Dialog>
  );
}

// ------------------------------------------------------------------ admin
type Perm = { codes: string[]; templates: Record<string, string[]>; roles: { id: string; name: string; codes: string[] }[] };
const CODE_LABEL: Record<string, string> = { "mm.atr.view": "View records", "mm.atr.create": "Add records", "mm.atr.edit": "Edit (own / assigned records)",
  "mm.atr.all": "See all records (consolidated reports)", "mm.atr.archive": "Archive / restore records",
  "mm.approval.edit": "Enter Approval & Contract Data and project stage milestones",
  "mm.revision.approve": "Authorise estimate revisions and the GST Master" };

/** Project MM → Admin: who sees the module and the A/T Register roles. */
export function MmAdmin() {
  const { data: me, error } = useMe();
  const qc = useQueryClient();
  const { data: perm, refetch } = useQuery({ queryKey: ["mm", "perm"], enabled: !!me?.admin, queryFn: () => get<Perm>("/mm/permissions") });
  const [depts, setDepts] = useState<string[]>([]), [roleId, setRoleId] = useState(""), [codes, setCodes] = useState<Set<string>>(new Set()), [msg, setMsg] = useState<Msg>(null);
  useEffect(() => { if (me) setDepts(me.mmDepartments); }, [me]);
  useEffect(() => { if (perm && !roleId && perm.roles[0]) setRoleId(perm.roles[0].id); }, [perm, roleId]);
  useEffect(() => { setCodes(new Set(perm?.roles.find((r) => r.id === roleId)?.codes || [])); }, [perm, roleId]);
  if (error) return <NoAccess error={error} />;
  if (!me) return <CircularProgress size={24} />;
  if (!me.admin) return <Alert severity="info">Only a company administrator can change Project MM settings.</Alert>;
  const run = async (fn: () => Promise<{ data: { message: string } }>) => { setMsg(null); try { const r = await fn(); setMsg({ ok: true, text: r.data.message }); qc.invalidateQueries({ queryKey: ["mm"] }); await refetch(); } catch (e) { setMsg({ ok: false, text: clean(e) }); } };
  return (
    <div className="pm-page" {...page("Project MM Admin", "Module access and A/T Register roles")}>
      {msg && <Alert severity={msg.ok ? "success" : "error"} onClose={() => setMsg(null)}>{msg.text}</Alert>}
      <section className="pm-card"><header className="pm-card-head"><div><h2>Departments that see Project MM</h2><p>Employees of these departments (and of units under them) open the module. What they can do comes from their role below.</p></div></header>
        <Autocomplete multiple options={me.options.departments} value={depts} onChange={(_, x) => setDepts(x)} renderInput={(p) => <TextField {...p} label="Departments" />} />
        <Button variant="contained" sx={{ mt: 2 }} disabled={!depts.length} onClick={() => run(() => api.put("/mm/settings", { departments: depts }))}>Save departments</Button>
      </section>
      {perm && <section className="pm-card"><header className="pm-card-head"><div><h2>A/T Register roles</h2><p>Roles come from Users & Roles. Apply a template — Data Entry User, Dealing Officer, Department Head or Admin — or tick the rights.</p></div>
        <div className="pm-actions">
          <TextField select size="small" label="Role" value={roleId} onChange={(e) => setRoleId(e.target.value)} sx={{ minWidth: 220 }}>{perm.roles.map((r) => <MenuItem key={r.id} value={r.id}>{r.name}</MenuItem>)}</TextField>
          <TextField select size="small" label="Apply template" value="" onChange={(e) => setCodes(new Set(perm.templates[e.target.value]))} sx={{ minWidth: 200 }}>
            {Object.keys(perm.templates).map((t) => <MenuItem key={t} value={t}>{t}</MenuItem>)}</TextField>
        </div></header>
        {perm.codes.map((c) => <div key={c}><FormControlLabel control={<Checkbox checked={codes.has(c)} onChange={() => setCodes((s) => { const n = new Set(s); n.has(c) ? n.delete(c) : n.add(c); return n; })} />} label={CODE_LABEL[c] || c} /></div>)}
        <Button variant="contained" sx={{ mt: 1 }} disabled={!roleId} onClick={() => run(() => api.put(`/mm/permissions/${roleId}`, { codes: [...codes] }))}>Save for {perm.roles.find((r) => r.id === roleId)?.name}</Button>
      </section>}
      <section className="pm-card"><header className="pm-card-head"><div><h2>Who sees which register</h2><p>Each Dealing Officer sees their own register; officers above them in the organisation chart see it too (view only); roles with "See all records" and Admin see every record and the consolidated summary. Leave nominations below give the nominee update rights until withdrawn. Page visibility per role: Administration → Module Access.</p></div></header>
        <LeaveNominations embedded onClose={() => undefined} onDone={(t) => setMsg({ ok: true, text: t })} />
      </section>
    </div>
  );
}


// ------------------------------------------------------------------ leave nominations
type Nom = { id: string; officer: string; delegate: string; from_date: string; to_date: string | null; reason: string; status: string; is_active: boolean;
  created_at: string; created_by: string; revoked_at: string | null; revoked_by: string | null; revoke_reason: string | null; officer_id: string };
type NomData = { given: Nom[]; received: Nom[]; all: Nom[]; users: { id: string; name: string }[]; canNominate: boolean; admin: boolean };

/** A Dealing Officer nominates anyone to update their A/T records (e.g. while on leave) and can withdraw it any time. */
export function LeaveNominations({ onClose, onDone, embedded = false }: { onClose: () => void; onDone: (t: string) => void; embedded?: boolean }) {
  const qc = useQueryClient();
  const { data, refetch } = useQuery({ queryKey: ["mm", "delegations"], queryFn: () => get<NomData>("/mm/delegations") });
  const today = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  const [f, setF] = useState({ delegate_id: "", from_date: today, to_date: "", reason: "" }), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const run = async (fn: () => Promise<{ data: { message: string } }>) => {
    setBusy(true); setError("");
    try { const r = await fn(); onDone(r.data.message); await refetch(); qc.invalidateQueries({ queryKey: ["mm"] }); setF({ delegate_id: "", from_date: today, to_date: "", reason: "" }); }
    catch (e) { setError(clean(e)); } finally { setBusy(false); }
  };
  const revoke = (n: Nom) => { const why = window.prompt(`Withdraw ${n.delegate}'s right to update ${n.officer}'s records?\n\nReason (optional):`); if (why !== null) void run(() => api.post(`/mm/delegations/${n.id}/revoke`, { reason: why })); };
  const table = (rows: Nom[], who: "delegate" | "officer" | "both") => (
    <div className="pm-table-wrap"><table className="pm-table">
      <thead><tr>{who !== "delegate" && <th>Dealing Officer</th>}{who !== "officer" && <th>Nominee</th>}<th>From</th><th>To</th><th>Reason</th><th>Status</th><th>Recorded</th><th /></tr></thead>
      <tbody>{rows.map((n) => <tr key={n.id}>{who !== "delegate" && <td>{n.officer}</td>}{who !== "officer" && <td>{n.delegate}</td>}
        <td className="nowrap">{d8(n.from_date)}</td><td className="nowrap">{n.to_date ? d8(n.to_date) : "until withdrawn"}</td><td>{n.reason || "—"}</td>
        <td>{n.status}{n.revoked_at && <div className="pm-small pm-muted">{dt16(n.revoked_at)} · {n.revoked_by}{n.revoke_reason ? ` · ${n.revoke_reason}` : ""}</div>}</td>
        <td className="pm-small">{dt16(n.created_at)} · {n.created_by}</td>
        <td>{n.is_active && (data?.admin || who === "delegate" || who === "both") && <Button size="small" color="error" disabled={busy} onClick={() => revoke(n)}>Withdraw</Button>}</td></tr>)}</tbody>
    </table>{!rows.length && <div className="pm-empty">None</div>}</div>);
  const body = !data ? <CircularProgress size={22} /> : <>
    {error && <Alert severity="error" sx={{ mb: 1 }}>{error}</Alert>}
    {embedded ? table(data.all, "both") : <>
      {data.canNominate && <><h3 className="pm-subhead">Nominate someone to update your A/T records</h3>
        <div className="pm-form-grid">
          <Autocomplete options={data.users} getOptionLabel={(u) => u.name} value={data.users.find((u) => u.id === f.delegate_id) || null}
            onChange={(_, u) => setF({ ...f, delegate_id: u?.id || "" })} renderInput={(p) => <TextField {...p} required label="Nominee" />} />
          <TextField type="date" label="From" value={f.from_date} onChange={(e) => setF({ ...f, from_date: e.target.value })} InputLabelProps={{ shrink: true }} />
          <TextField type="date" label="To (optional)" value={f.to_date} onChange={(e) => setF({ ...f, to_date: e.target.value })} InputLabelProps={{ shrink: true }} helperText="Leave empty: until you withdraw it" />
          <TextField label="Reason (e.g. leave)" value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} inputProps={{ maxLength: 1000 }} />
        </div>
        <Button variant="contained" sx={{ mt: 1 }} disabled={busy || !f.delegate_id || !f.from_date}
          onClick={() => run(() => api.post("/mm/delegations", { delegate_id: f.delegate_id, from_date: f.from_date, to_date: f.to_date || null, reason: f.reason }))}>Nominate</Button></>}
      <h3 className="pm-subhead">My nominations</h3>{table(data.given, "delegate")}
      <h3 className="pm-subhead">Nominated to me</h3>{table(data.received, "officer")}
    </>}
  </>;
  if (embedded) return body;
  return (
    <Dialog open onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>Leave nomination<div className="pm-small pm-muted">The nominee can update your A/T records until the end date or until you withdraw the nomination. Every change they make is recorded in the record's history.</div></DialogTitle>
      <DialogContent>{body}</DialogContent>
      <DialogActions><Button onClick={onClose}>Close</Button></DialogActions>
    </Dialog>);
}
