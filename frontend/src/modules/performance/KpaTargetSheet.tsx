import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Chip, CircularProgress, MenuItem, TextField } from "@mui/material";
import { UploadReconcileDialog, UploadHistory, UploadDone, needsReview, uploadDirect, type Batch } from "../../components/UploadReconcile";
import { Download, Save, Upload } from "lucide-react";
import { api, get, errorMessage } from "../../api/client";
import { download } from "../../api/download";
import { useReporting } from "../../context/ReportingContext";
import { Heading } from "./EnterprisePage";
import "./org-extras.css";

type Row = {
  kpa_id: string; code: string; name: string; description: string; uom: string; category: string; frequency: string; aggregation: string | null; active: boolean;
  months: (number | null)[]; monthly_total: number | null; annual: number | null; remarks: string; updated_by: string | null; updated_at: string | null;
};
type Sheet = { cycle: { id: string; name: string; start: string; end: string; status: string }; months: string[]; rows: Row[]; can_edit: boolean };
type Edit = { months: string[]; annual: string; remarks: string };
const fmt = (v: number | null | undefined) => (v == null ? "" : String(v));
const n = (v: number | null) => (v == null ? "—" : v.toLocaleString("en-IN", { maximumFractionDigits: 4 }));

/** Target Management (simplified): one financial year (April–March), every KPA of the KPA Library,
 *  monthly targets and the annual target; Download Template / Upload Completed Template in the same format. */
export function KpaTargetSheet() {
  const reporting = useReporting(), cache = useQueryClient();
  const [cycle, setCycle] = useState(reporting.cycleId);
  useEffect(() => { if (reporting.cycleId) setCycle(reporting.cycleId); }, [reporting.cycleId]);
  const query = useQuery({ queryKey: ["kpa-target-sheet", cycle], enabled: !!cycle, queryFn: () => get<Sheet>("/performance/targets/sheet", { cycle_id: cycle }) });
  const [edits, setEdits] = useState<Record<string, Edit>>({});
  useEffect(() => setEdits({}), [cycle]);
  const [q, setQ] = useState(""), [cat, setCat] = useState(""), [onlySet, setOnlySet] = useState("all");
  const [busy, setBusy] = useState(false), [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [batch, setBatch] = useState<Batch | null>(null), fileRef = useRef<HTMLInputElement>(null), [done, setDone] = useState<string | null>(null);
  const data = query.data;
  const valueOf = (r: Row): Edit => edits[r.kpa_id] ?? { months: r.months.map(fmt), annual: fmt(r.annual), remarks: r.remarks };
  const dirty = Object.keys(edits);
  const categories = useMemo(() => [...new Set((data?.rows || []).map((r) => r.category).filter(Boolean))].sort(), [data]);
  const rows = useMemo(() => (data?.rows || []).filter((r) =>
    (!q || `${r.code} ${r.name} ${r.description} ${r.uom}`.toLowerCase().includes(q.toLowerCase())) && (!cat || r.category === cat) &&
    (onlySet === "all" || (onlySet === "set" ? r.months.some((m) => m != null) || r.annual != null : !r.months.some((m) => m != null) && r.annual == null))), [data, q, cat, onlySet]);
  const set = (r: Row, patch: Partial<Edit>) => setEdits((e) => ({ ...e, [r.kpa_id]: { ...valueOf(r), ...patch } }));
  const total = (e: Edit) => { const v = e.months.filter((m) => m.trim() !== "").map(Number); return v.length && v.every((x) => !Number.isNaN(x)) ? v.reduce((a, b) => a + b, 0) : null; };
  const save = async () => {
    if (!data) return;
    const bad = dirty.flatMap((id) => { const e = edits[id]; const code = data.rows.find((r) => r.kpa_id === id)?.code; return [...e.months, e.annual].some((x) => x.trim() !== "" && Number.isNaN(Number(x))) ? [code] : []; });
    if (bad.length) { setMsg({ ok: false, text: `Enter numbers only: ${bad.join(", ")}` }); return; }
    setBusy(true); setMsg(null);
    try {
      const items = dirty.map((id) => { const e = edits[id]; return { kpa_id: id, months: e.months.map((x) => (x.trim() === "" ? null : Number(x))), annual: e.annual.trim() === "" ? null : Number(e.annual), remarks: e.remarks }; });
      const r = await api.put("/performance/targets/sheet", { cycle_id: cycle, items });
      setEdits({}); setMsg({ ok: true, text: r.data.message }); await cache.invalidateQueries({ queryKey: ["kpa-target-sheet"] });
    } catch (e) { setMsg({ ok: false, text: errorMessage(e) }); } finally { setBusy(false); }
  };
  // Uploads are reconciled with the saved targets first; only accepted / corrected rows are saved.
  const upload = async (f: File) => {
    setBusy(true); setMsg(null);
    try {
      const r = await api.post("/performance/uploads/target_sheet/preview", f, { params: { cycle_id: cycle, filename: f.name }, headers: { "Content-Type": "application/octet-stream" } });
      const b: Batch = r.data.data;
      if (needsReview(b)) setBatch(b);  // single click when nothing has to be compared
      else { setEdits({}); const m = await uploadDirect(b); if (m.startsWith("Nothing")) setMsg({ ok: true, text: m }); else setDone(m); await cache.invalidateQueries({ queryKey: ["kpa-target-sheet"] }); }
    } catch (e) { setMsg({ ok: false, text: errorMessage(e) }); } finally { setBusy(false); }
  };
  const setCount = (data?.rows || []).filter((r) => r.months.some((m) => m != null) || r.annual != null).length;
  return (
    <>
      <Heading title="Target Management" description="One financial year (April–March): every KPA of the KPA Library with its UOM, monthly targets and annual target. Edit here, or download the template, fill it and upload it back." />
      <div className="content-card">
        <div className="target-filters" style={{ flexWrap: "wrap" }}>
          <TextField select size="small" label="Financial Year (Apr–Mar)" value={cycle} onChange={(e) => { if (!dirty.length || window.confirm("Discard unsaved changes?")) setCycle(e.target.value); }} sx={{ minWidth: 200 }}>
            {reporting.cycles.map((c) => <MenuItem key={c.id} value={c.id}>{c.name}</MenuItem>)}
          </TextField>
          <TextField size="small" label="Search KPA" value={q} onChange={(e) => setQ(e.target.value)} />
          <TextField select size="small" label="Category" value={cat} onChange={(e) => setCat(e.target.value)} sx={{ minWidth: 160 }}>
            <MenuItem value="">All</MenuItem>{categories.map((c) => <MenuItem key={c} value={c}>{c}</MenuItem>)}
          </TextField>
          <TextField select size="small" label="Show" value={onlySet} onChange={(e) => setOnlySet(e.target.value)} sx={{ minWidth: 150 }}>
            <MenuItem value="all">All KPAs</MenuItem><MenuItem value="set">Targets set</MenuItem><MenuItem value="unset">Not set</MenuItem>
          </TextField>
          <span style={{ flex: 1 }} />
          <Button startIcon={<Download size={16} />} disabled={!cycle} onClick={() => download("/performance/targets/sheet/template", `KPA_Target_Template_${data?.cycle.name || ""}.xlsx`, { cycle_id: cycle }).catch((e) => setMsg({ ok: false, text: errorMessage(e) }))}>Download Template</Button>
          {data?.can_edit && <Button startIcon={<Upload size={16} />} disabled={!cycle || busy} onClick={() => fileRef.current?.click()}>Upload Completed Template</Button>}
          {data?.can_edit && <UploadHistory module="target_sheet" />}
          <input ref={fileRef} hidden type="file" accept=".xlsx,.csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" onChange={(e) => { const f = e.target.files?.[0]; if (f) void upload(f); e.target.value = ""; }} />
          {data?.can_edit && <Button variant="contained" startIcon={<Save size={16} />} disabled={!dirty.length || busy} onClick={save}>Save{dirty.length ? ` (${dirty.length})` : ""}</Button>}
        </div>
        {msg && <Alert severity={msg.ok ? "success" : "error"} onClose={() => setMsg(null)} sx={{ my: 1 }}>{msg.text}</Alert>}
        {data && <p className="muted" style={{ margin: "8px 0" }}>{data.cycle.name} ({data.cycle.start} to {data.cycle.end}) · {data.rows.length} KPAs in the library · targets set for {setCount}{data.can_edit ? "" : " · view only"}</p>}
        {query.isLoading ? <CircularProgress size={24} /> : query.error ? <Alert severity="error">{errorMessage(query.error)}</Alert> : !data ? <Alert severity="info">Choose a financial year.</Alert> : (
          <div className="table-scroll" style={{ maxHeight: "65vh" }}><table className="preview-table kpa-target-sheet">
            <thead><tr><th style={{ minWidth: 240, position: "sticky", left: 0, zIndex: 2, background: "inherit" }}>KPA Name / Description</th><th>UOM</th>
              {data.months.map((m) => <th key={m} style={{ minWidth: 76 }}>{m}</th>)}<th>Monthly total</th><th style={{ minWidth: 96 }}>Annual Target</th><th style={{ minWidth: 160 }}>Remarks</th></tr></thead>
            <tbody>{rows.map((r) => {
              const v = valueOf(r), changed = !!edits[r.kpa_id], t = total(v);
              return (
                <tr key={r.kpa_id} style={changed ? { background: "rgba(255, 196, 0, 0.12)" } : undefined}>
                  <td style={{ position: "sticky", left: 0, background: "var(--surface, #fff)" }}><strong>{r.code}</strong> · {r.name}{!r.active && <Chip size="small" label="Inactive" sx={{ ml: 0.5 }} />}
                    {r.description && <div className="muted" style={{ fontSize: 12 }}>{r.description}</div>}
                    {r.updated_by && <div className="muted" style={{ fontSize: 11 }}>Updated by {r.updated_by} · {r.updated_at ? new Date(r.updated_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : ""}</div>}</td>
                  <td>{r.uom || "—"}</td>
                  {v.months.map((m, i) => <td key={i}>{data.can_edit ? <input type="number" step="any" value={m} aria-label={`${r.code} ${data.months[i]}`} style={{ width: 72 }}
                    onChange={(e) => set(r, { months: v.months.map((x, j) => (j === i ? e.target.value : x)) })} /> : m || "—"}</td>)}
                  <td>{n(t)}</td>
                  <td>{data.can_edit ? <input type="number" step="any" value={v.annual} aria-label={`${r.code} annual target`} style={{ width: 90 }} placeholder={t != null ? String(t) : ""}
                    onChange={(e) => set(r, { annual: e.target.value })} /> : v.annual || "—"}</td>
                  <td>{data.can_edit ? <input value={v.remarks} maxLength={1000} aria-label={`${r.code} remarks`} style={{ width: 150 }} onChange={(e) => set(r, { remarks: e.target.value })} /> : v.remarks || "—"}</td>
                </tr>);
            })}
              {!rows.length && <tr><td colSpan={17} className="muted">No KPA matches. KPAs are maintained in the KPA Library.</td></tr>}</tbody>
          </table></div>
        )}
      </div>
      <UploadReconcileDialog batch={batch} onClose={() => setBatch(null)} onApplied={async (_, message) => { setBatch(null); setEdits({}); setDone(message); await cache.invalidateQueries({ queryKey: ["kpa-target-sheet"] }); }} />
      <UploadDone message={done} onClose={() => setDone(null)} />
    </>
  );
}
