/** A published custom table in its module menu: Excel-like grid with inline editing, rules,
 * formulas, colours, filters, grouping, totals, attachments, workflow, import / export and print. */
import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert, Button, Checkbox, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton,
  Menu, MenuItem, TextField, Tooltip,
} from "@mui/material";
import { ClipboardPaste, Copy, Download, FileSpreadsheet, MoreVertical, Paperclip, Plus, Printer, Upload, X } from "lucide-react";
import { api, get } from "../../api/client";
import { download } from "../../api/download";
import { ReasonDialog } from "./Builder";
import {
  LOOKUP_TYPES, NUMERIC, blank, clean, display, shownType, statusPill, totalOf,
  type Column, type Definition, type EvalRow, type Lookups, type Meta, type TableInfo,
} from "./shared";

type FileRef = { id: string; name: string; size: number; column_key: string | null; media_type: string };
type Row = EvalRow & {
  id: string; serial_no: number; status: string; links: Record<string, string>; project_id: string | null; department_id: string | null;
  remarks: string; lock: number; created_by?: string; created_by_id?: string; updated_at: string; updated_by?: string;
  deleted_at?: string | null; deleted_by?: string; delete_reason?: string; files: FileRef[]; rights: string[];
};
type Data = Omit<TableInfo, "rows"> & { definition: Definition | null; rows: Row[]; alerts: { id: string; name: string; level: string; message: string; count: number }[]; pending_approval: number };
type Msg = { ok: boolean; text: string } | null;
type BulkRow = { data: Record<string, unknown>; links: Record<string, unknown> };

const head = (t: Pick<TableInfo, "module" | "group" | "name" | "description" | "code">) => ({ "data-page-eyebrow": `${t.module} · ${t.group}`, "data-page-title": t.name, "data-page-description": t.description || t.code });

export function CustomTablePage() {
  const { code = "" } = useParams();
  const { data: menu, error } = useQuery({ queryKey: ["custom-menu"], queryFn: () => get<TableInfo[]>("/custom-tables/menu") });
  if (error) return <Alert severity="error">{clean(error)}</Alert>;
  if (!menu) return <CircularProgress size={24} />;
  const t = menu.find((m) => m.code.toUpperCase() === code.toUpperCase());
  if (!t) return <Alert severity="warning">This table is not published, or you do not have access to it.</Alert>;
  return <TableView id={t.id} />;
}

function TableView({ id }: { id: string }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const [showDeleted, setShowDeleted] = useState(false);
  const { data, error, refetch, isFetching } = useQuery({ queryKey: ["ct-rows", id, showDeleted], queryFn: () => get<Data>(`/custom-tables/${id}/rows`, { deleted: showDeleted }) });
  const { data: lookups } = useQuery({ queryKey: ["ct", "lookups"], queryFn: () => get<Lookups>("/custom-tables/lookups") });
  const { data: meta } = useQuery({ queryKey: ["ct", "meta"], queryFn: () => get<Meta>("/custom-tables/meta") });
  const [msg, setMsg] = useState<Msg>(null);
  const [search, setSearch] = useState("");
  const [filters, setFilters] = useState<Record<string, string>>({});
  const [sort, setSort] = useState<{ key: string; dir: 1 | -1 } | null>(null);
  const [groupBy, setGroupBy] = useState<string>("");
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [alertFilter, setAlertFilter] = useState<string>("");
  const [editing, setEditing] = useState<{ row: string; key: string } | null>(null);
  const [rowDialog, setRowDialog] = useState<Row | "new" | null>(null);
  const [menuFor, setMenuFor] = useState<{ el: HTMLElement; row: Row } | null>(null);
  const [reasonFor, setReasonFor] = useState<{ row: Row; action: string } | null>(null);
  const [filesFor, setFilesFor] = useState<Row | null>(null);
  const [historyFor, setHistoryFor] = useState<Row | null>(null);
  const [bulk, setBulk] = useState<{ rows: BulkRow[]; note?: string } | null>(null);
  const [pasteOpen, setPasteOpen] = useState(false);
  const [colsOpen, setColsOpen] = useState<HTMLElement | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const defn = data?.definition;
  useEffect(() => {
    if (defn) {
      setHidden(new Set(defn.columns.filter((c) => c.hidden).map((c) => c.key)));
      setGroupBy(defn.settings.group_by || "");
      if (defn.settings.sort_by) setSort({ key: defn.settings.sort_by, dir: defn.settings.sort_dir === "desc" ? -1 : 1 });
    }
  }, [defn]);
  const reload = async () => { await refetch(); qc.invalidateQueries({ queryKey: ["custom-alerts"] }); };
  const run = async (fn: () => Promise<{ data: { message: string } }>) => {
    setMsg(null);
    try { const r = await fn(); setMsg({ ok: true, text: r.data.message }); await reload(); return true; }
    catch (e) { setMsg({ ok: false, text: clean(e) }); await reload(); return false; }
  };
  const columns = useMemo(() => (defn?.columns || []).filter((c) => !c.retired), [defn]);
  const shownCols = columns.filter((c) => !hidden.has(c.key));
  const linkKinds = data?.links || [];
  const rights = new Set(data?.my_rights || []);
  const wf = !!defn?.settings.workflow;
  const label = (kind: string, v: unknown) => (blank(v) ? "" : kind === "vendor" ? String(v) : lookups?.[kind]?.find((x) => x.id === v)?.label || String(v));
  const cellText = (r: Row, c: Column) => (r.cells[c.key]?.hidden ? "" : display(c, r.values[c.key], lookups));

  const rows = useMemo(() => {
    let out = data?.rows || [];
    const q = search.trim().toLowerCase();
    if (q) out = out.filter((r) => columns.some((c) => cellText(r, c).toLowerCase().includes(q)) || linkKinds.some((k) => label(k, r.links[k]).toLowerCase().includes(q)) || String(r.serial_no) === q);
    for (const [k, f] of Object.entries(filters)) {
      const needle = f.trim().toLowerCase();
      if (!needle) continue;
      if (k === "_status") out = out.filter((r) => r.status.toLowerCase().includes(needle));
      else if (k.startsWith("link:")) out = out.filter((r) => label(k.slice(5), r.links[k.slice(5)]).toLowerCase().includes(needle));
      else { const c = columns.find((x) => x.key === k); if (c) out = out.filter((r) => cellText(r, c).toLowerCase().includes(needle)); }
    }
    if (alertFilter === "pending") out = out.filter((r) => r.rights.includes("approve"));
    else if (alertFilter) out = out.filter((r) => r.alerts.includes(alertFilter));
    if (sort) {
      const c = columns.find((x) => x.key === sort.key);
      out = [...out].sort((a, b) => {
        const va = c ? a.values[c.key] : a.serial_no, vb = c ? b.values[c.key] : b.serial_no;
        if (blank(va) && blank(vb)) return 0;
        if (blank(va)) return 1;
        if (blank(vb)) return -1;
        if (typeof va === "number" && typeof vb === "number") return (va - vb) * sort.dir;
        const sa = c && LOOKUP_TYPES.has(c.type) ? display(c, va, lookups) : String(va), sb = c && LOOKUP_TYPES.has(c.type) ? display(c, vb, lookups) : String(vb);
        return sa.localeCompare(sb, "en", { numeric: true }) * sort.dir;
      });
    }
    return out;
  }, [data, search, filters, sort, alertFilter, columns, lookups]); // eslint-disable-line react-hooks/exhaustive-deps

  const groups = useMemo(() => {
    if (!groupBy) return [{ key: "", label: "", rows }];
    const c = columns.find((x) => x.key === groupBy);
    const map = new Map<string, Row[]>();
    for (const r of rows) {
      const g = groupBy === "_status" ? r.status : groupBy.startsWith("link:") ? label(groupBy.slice(5), r.links[groupBy.slice(5)]) : c ? cellText(r, c) : "";
      map.set(g, [...(map.get(g) || []), r]);
    }
    return [...map.entries()].map(([k, rs]) => ({ key: k, label: k || "(blank)", rows: rs }));
  }, [rows, groupBy, columns]); // eslint-disable-line react-hooks/exhaustive-deps

  if (error) return <Alert severity="error">{clean(error)}</Alert>;
  if (!data || !meta) return <CircularProgress size={24} />;
  if (!defn) return <Alert severity="info">This table has not been published yet.</Alert>;

  // frozen columns: left offsets
  const frozenLeft: Record<string, number> = {};
  let left = 72 + (wf ? 0 : 0);
  for (const c of shownCols) { if (c.frozen) { frozenLeft[c.key] = left; left += c.width; } }

  const saveCell = async (r: Row, key: string, value: unknown) => {
    setEditing(null);
    if (JSON.stringify(value ?? null) === JSON.stringify(r.values[key] ?? null)) return;
    await run(() => api.put(`/custom-tables/${id}/rows/${r.id}`, { data: { [key]: value }, lock: r.lock }));
  };
  const canEditCell = (r: Row, c: Column) => !showDeleted && r.rights.includes("edit") && !r.cells[c.key]?.ro && !r.cells[c.key]?.hidden && c.type !== "attachment";
  const allSelected = rows.length > 0 && rows.every((r) => selected.has(r.id));
  const copySelected = async () => {
    const pick = rows.filter((r) => selected.has(r.id));
    const lines = [["Sl. No.", ...linkKinds.map((k) => meta.links.find((l) => l.value === k)?.label || k), ...shownCols.map((c) => c.header)].join("\t"),
      ...pick.map((r) => [r.serial_no, ...linkKinds.map((k) => label(k, r.links[k])), ...shownCols.map((c) => cellText(r, c))].join("\t"))];
    await navigator.clipboard.writeText(lines.join("\n"));
    setMsg({ ok: true, text: `${pick.length} row(s) copied. Paste into Excel, or use “Paste rows” in another table.` });
  };
  const exportAs = async (format: "xlsx" | "pdf") => {
    try {
      await download(`/custom-tables/${id}/export`, `${data.code}.${format}`, undefined, { format, row_ids: rows.map((r) => r.id), columns: shownCols.map((c) => c.key) });
    } catch (e) { setMsg({ ok: false, text: clean(e) }); }
  };
  const importFile = async (f: File) => {
    try {
      const r = await api.post(`/custom-tables/${id}/import`, await f.arrayBuffer(), { headers: { "Content-Type": "application/octet-stream" } });
      const parsed = r.data.data as { rows: BulkRow[]; unknown_headers: string[] };
      setBulk({ rows: parsed.rows, note: parsed.unknown_headers.length ? `Ignored columns not in this table: ${parsed.unknown_headers.join(", ")}` : undefined });
    } catch (e) { setMsg({ ok: false, text: clean(e) }); }
  };
  const colSpan = 2 + linkKinds.length + shownCols.length + (wf ? 1 : 0);
  const groupTotals = (rs: Row[]) => shownCols.map((c) => totalOf(c, rs.map((r) => r.values[c.key])));
  const anyTotals = shownCols.some((c) => c.aggregate);

  return (
    <div className="pm-page" {...head(data)}>
      <div className="ct-print-title"><h2>{data.name}</h2><div className="pm-small">{data.code} · printed {new Date().toLocaleString("en-IN")}</div></div>
      {msg && <Alert severity={msg.ok ? "success" : "error"} onClose={() => setMsg(null)} className="ct-no-print">{msg.text}</Alert>}
      {(data.alerts.some((a) => a.count) || data.pending_approval > 0) && (
        <div className="ct-alerts ct-no-print">
          {data.alerts.filter((a) => a.count).map((a) => (
            <button key={a.id} type="button" className={`ct-alert ${a.level} ${alertFilter === a.id ? "on" : ""}`} title={a.message} onClick={() => setAlertFilter(alertFilter === a.id ? "" : a.id)}>
              <strong>{a.count}</strong> {a.name}
            </button>
          ))}
          {data.pending_approval > 0 && <button type="button" className={`ct-alert info ${alertFilter === "pending" ? "on" : ""}`} onClick={() => setAlertFilter(alertFilter === "pending" ? "" : "pending")}>
            <strong>{data.pending_approval}</strong> pending your approval</button>}
          {alertFilter && <Button size="small" startIcon={<X size={14} />} onClick={() => setAlertFilter("")}>Show all rows</Button>}
        </div>
      )}
      <div className="ct-toolbar">
        <TextField size="small" label="Search" value={search} onChange={(e) => setSearch(e.target.value)} sx={{ minWidth: 220 }} />
        <TextField select size="small" label="Group by" value={groupBy} onChange={(e) => setGroupBy(e.target.value)} sx={{ minWidth: 160 }}>
          <MenuItem value="">No grouping</MenuItem>
          {wf && <MenuItem value="_status">Status</MenuItem>}
          {linkKinds.map((k) => <MenuItem key={k} value={`link:${k}`}>{meta.links.find((l) => l.value === k)?.label}</MenuItem>)}
          {columns.map((c) => <MenuItem key={c.key} value={c.key}>{c.header}</MenuItem>)}
        </TextField>
        <Button size="small" onClick={(e) => setColsOpen(e.currentTarget)}>Columns</Button>
        <Menu anchorEl={colsOpen} open={!!colsOpen} onClose={() => setColsOpen(null)}>
          {columns.map((c) => <MenuItem key={c.key} dense onClick={() => setHidden((h) => { const n = new Set(h); n.has(c.key) ? n.delete(c.key) : n.add(c.key); return n; })}>
            <Checkbox size="small" checked={!hidden.has(c.key)} />{c.header}</MenuItem>)}
        </Menu>
        <span className="grow" />
        {isFetching && <CircularProgress size={16} />}
        {rights.has("add") && data.status === "Published" && !showDeleted && <>
          <Button variant="contained" size="small" startIcon={<Plus size={16} />} onClick={() => setRowDialog("new")}>Add row</Button>
          <Button size="small" startIcon={<ClipboardPaste size={16} />} onClick={() => setPasteOpen(true)}>Paste rows</Button>
          <Button size="small" startIcon={<Upload size={16} />} onClick={() => fileInput.current?.click()}>Import Excel</Button>
          <input ref={fileInput} type="file" accept=".xlsx" hidden onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) importFile(f); }} />
          <Button size="small" startIcon={<FileSpreadsheet size={16} />} onClick={() => download(`/custom-tables/${id}/template`, `${data.code}_template.xlsx`).catch((e) => setMsg({ ok: false, text: clean(e) }))}>Template</Button>
        </>}
        {selected.size > 0 && <Button size="small" startIcon={<Copy size={16} />} onClick={copySelected}>Copy {selected.size}</Button>}
        {rights.has("export") && <>
          <Button size="small" startIcon={<Download size={16} />} onClick={() => exportAs("xlsx")}>Excel</Button>
          <Button size="small" startIcon={<Download size={16} />} onClick={() => exportAs("pdf")}>PDF</Button>
        </>}
        {rights.has("print") && <Button size="small" startIcon={<Printer size={16} />} onClick={async () => { try { await api.post(`/custom-tables/${id}/printed`); } catch { /* recorded best-effort */ } window.print(); }}>Print</Button>}
        {(data.is_admin || rights.has("configure")) && <Button size="small" onClick={() => nav(`${data.is_admin ? "/admin/custom-tables" : "/custom-tables/design"}?id=${id}`)}>{data.is_admin ? "Design" : "Configure"}</Button>}
        {data.is_admin && <FormControlLabel control={<Checkbox size="small" checked={showDeleted} onChange={(e) => { setShowDeleted(e.target.checked); setSelected(new Set()); }} />} label="Deleted rows" />}
      </div>
      {data.status !== "Published" && <Alert severity="warning">This table is {data.status.toLowerCase()}: data is read-only.</Alert>}

      <div className="ct-grid-wrap" tabIndex={0} onPaste={(e) => {
        if (editing || !rights.has("add")) return;
        const text = e.clipboardData.getData("text");
        if (text.includes("\t") || text.includes("\n")) { e.preventDefault(); setBulk({ rows: parseTsv(text, shownCols.filter((c) => c.type !== "formula" && c.type !== "attachment")) }); }
      }}>
        <table className="ct-grid">
          <thead>
            <tr>
              <th className="frozen center" style={{ left: 0, width: 32 }} onClick={(e) => e.stopPropagation()}>
                <Checkbox size="small" checked={allSelected} onChange={() => setSelected(allSelected ? new Set() : new Set(rows.map((r) => r.id)))} />
              </th>
              <th className="frozen" style={{ left: 32, width: 40 }} onClick={() => setSort(sort?.key === "_sl" ? { key: "_sl", dir: sort.dir === 1 ? -1 : 1 } : null)}>#</th>
              {wf && <th onClick={() => setSort(null)}>Status</th>}
              {linkKinds.map((k) => <th key={k}>{meta.links.find((l) => l.value === k)?.label}</th>)}
              {shownCols.map((c) => (
                <th key={c.key} className={c.frozen ? "frozen" : ""} style={{ minWidth: c.width, maxWidth: c.width * 2, left: frozenLeft[c.key], textAlign: c.align }}
                  title={c.help || undefined} onClick={() => setSort(sort?.key === c.key ? (sort.dir === 1 ? { key: c.key, dir: -1 } : null) : { key: c.key, dir: 1 })}>
                  {c.header}{c.required ? " *" : ""}{c.type === "formula" ? " ƒ" : ""}{sort?.key === c.key ? (sort.dir === 1 ? " ▲" : " ▼") : ""}
                </th>
              ))}
              <th className="ct-no-print" />
            </tr>
            <tr className="ct-filter">
              <th className="frozen" style={{ left: 0 }} /><th className="frozen" style={{ left: 32 }} />
              {wf && <th><input aria-label="Filter status" value={filters._status || ""} onChange={(e) => setFilters({ ...filters, _status: e.target.value })} /></th>}
              {linkKinds.map((k) => <th key={k}><input aria-label={`Filter ${k}`} value={filters[`link:${k}`] || ""} onChange={(e) => setFilters({ ...filters, [`link:${k}`]: e.target.value })} /></th>)}
              {shownCols.map((c) => <th key={c.key} className={c.frozen ? "frozen" : ""} style={{ left: frozenLeft[c.key] }}>
                <input aria-label={`Filter ${c.header}`} placeholder="filter" value={filters[c.key] || ""} onChange={(e) => setFilters({ ...filters, [c.key]: e.target.value })} /></th>)}
              <th className="ct-no-print" />
            </tr>
          </thead>
          <tbody>
            {!rows.length && <tr><td colSpan={colSpan + 1} className="pm-empty">{data.rows.length ? "No rows match the filters." : "No rows yet."}</td></tr>}
            {groups.map((g) => (
              <Fragment key={g.key}>
                {groupBy && <tr className="group"><td colSpan={colSpan + 1}>{g.label} <span className="pm-muted">({g.rows.length})</span></td></tr>}
                {g.rows.map((r) => (
                  <tr key={r.id} className={`${selected.has(r.id) ? "selected" : ""} ${r.deleted_at ? "deleted" : ""}`}
                    style={r.style ? { background: r.style.bg || undefined } : undefined}>
                    <td className="frozen center" style={{ left: 0, background: r.style?.bg || undefined }}>
                      <Checkbox size="small" checked={selected.has(r.id)} onChange={() => setSelected((s) => { const n = new Set(s); n.has(r.id) ? n.delete(r.id) : n.add(r.id); return n; })} />
                    </td>
                    <td className="frozen" style={{ left: 32, background: r.style?.bg || undefined }}>{r.serial_no}</td>
                    {wf && <td>{statusPill(r.status)}</td>}
                    {linkKinds.map((k) => <td key={k}>{label(k, r.links[k])}</td>)}
                    {shownCols.map((c) => {
                      const st = r.cell_styles[c.key] || r.style;
                      const cell = r.cells[c.key];
                      const issue = r.issues[c.key];
                      const editable = canEditCell(r, c);
                      const isEditing = editing?.row === r.id && editing.key === c.key;
                      const cls = [c.frozen ? "frozen" : "", NUMERIC.has(shownType(c)) ? "num" : c.align === "center" ? "center" : "",
                        cell?.hidden ? "hidden-cell" : cell?.ro ? "ro" : editable ? "editable" : "",
                        issue === "required" ? "req-missing" : issue ? "has-issue" : ""].join(" ");
                      return (
                        <td key={c.key} className={cls} title={issue ? (issue === "required" ? "Mandatory" : issue) : cell?.hidden ? "Not applicable" : c.help || undefined}
                          style={{ left: frozenLeft[c.key], maxWidth: c.width * 2, textAlign: c.align,
                            background: st?.bg || (c.frozen ? "#fff" : undefined), color: st?.fg || undefined, fontWeight: st?.bold ? 700 : undefined }}
                          onDoubleClick={() => editable && setEditing({ row: r.id, key: c.key })}
                          onKeyDown={(e) => { if (e.key === "Enter" && editable && !isEditing) setEditing({ row: r.id, key: c.key }); }} tabIndex={editable ? 0 : undefined}>
                          {isEditing ? <CellEditor c={c} value={r.values[c.key]} lookups={lookups} onCancel={() => setEditing(null)} onSave={(v) => saveCell(r, c.key, v)} />
                            : r.formula_errors[c.key] ? <span className="ct-err" title="Formula error">{r.formula_errors[c.key]}</span>
                            : c.type === "attachment" ? <AttachmentCell files={r.files.filter((f) => f.column_key === c.key)} onOpen={() => setFilesFor(r)} />
                            : c.type === "hyperlink" && !blank(r.values[c.key]) && !cell?.hidden ? <a href={String(r.values[c.key])} target="_blank" rel="noopener noreferrer">{String(r.values[c.key])}</a>
                            : cellText(r, c)}
                        </td>
                      );
                    })}
                    <td className="ct-no-print nowrap">
                      {r.files.length > 0 && <Tooltip title={`${r.files.length} attachment(s)`}><IconButton size="small" onClick={() => setFilesFor(r)}><Paperclip size={15} /></IconButton></Tooltip>}
                      <IconButton size="small" aria-label="Row actions" onClick={(e) => setMenuFor({ el: e.currentTarget, row: r })}><MoreVertical size={16} /></IconButton>
                    </td>
                  </tr>
                ))}
                {groupBy && anyTotals && <tr className="subtotal"><td colSpan={2 + (wf ? 1 : 0) + linkKinds.length}>Subtotal</td>{groupTotals(g.rows).map((t, i) => <td key={i} className="num">{t}</td>)}<td /></tr>}
              </Fragment>
            ))}
          </tbody>
          {anyTotals && rows.length > 0 && <tfoot><tr><td colSpan={2 + (wf ? 1 : 0) + linkKinds.length}>Grand total ({rows.length})</td>{groupTotals(rows).map((t, i) => <td key={i} className="num">{t}</td>)}<td /></tr></tfoot>}
        </table>
      </div>
      <p className="pm-small pm-muted ct-no-print">Double-click a cell (or press Enter) to edit; Enter saves, Esc cancels. ƒ = calculated by formula. Paste rows copied from Excel with Ctrl+V on the table.</p>

      <Menu anchorEl={menuFor?.el} open={!!menuFor} onClose={() => setMenuFor(null)}>
        {menuFor && (() => {
          const r = menuFor.row, close = () => setMenuFor(null);
          if (r.deleted_at) return [
            <MenuItem key="info" disabled>Deleted by {r.deleted_by}: {r.delete_reason}</MenuItem>,
            <MenuItem key="restore" onClick={() => { close(); run(() => api.post(`/custom-tables/${id}/rows/${r.id}/restore`)); }}>Restore row</MenuItem>,
            <MenuItem key="hist" onClick={() => { close(); setHistoryFor(r); }}>History</MenuItem>,
          ];
          return [
            r.rights.includes("edit") && <MenuItem key="edit" onClick={() => { close(); setRowDialog(r); }}>Edit row</MenuItem>,
            !r.rights.includes("edit") && <MenuItem key="view" onClick={() => { close(); setRowDialog(r); }}>View row</MenuItem>,
            r.rights.includes("duplicate") && <MenuItem key="dup" onClick={() => { close(); run(() => api.post(`/custom-tables/${id}/rows/${r.id}/duplicate`)); }}>Duplicate row</MenuItem>,
            <MenuItem key="files" onClick={() => { close(); setFilesFor(r); }}>Attachments ({r.files.length})</MenuItem>,
            r.rights.includes("submit") && <MenuItem key="submit" onClick={() => { close(); run(() => api.post(`/custom-tables/${id}/rows/${r.id}/action`, { action: "submit" })); }}>Submit for approval</MenuItem>,
            r.rights.includes("approve") && <MenuItem key="approve" onClick={() => { close(); setReasonFor({ row: r, action: "approve" }); }}>Approve</MenuItem>,
            r.rights.includes("reject") && <MenuItem key="reject" onClick={() => { close(); setReasonFor({ row: r, action: "reject" }); }}>Return for correction</MenuItem>,
            r.rights.includes("reopen") && <MenuItem key="reopen" onClick={() => { close(); setReasonFor({ row: r, action: "reopen" }); }}>Reopen for editing</MenuItem>,
            <MenuItem key="hist" onClick={() => { close(); setHistoryFor(r); }}>History</MenuItem>,
            r.rights.includes("delete") && <MenuItem key="del" sx={{ color: "error.main" }} onClick={() => { close(); setReasonFor({ row: r, action: "delete" }); }}>Delete row</MenuItem>,
          ].filter(Boolean);
        })()}
      </Menu>
      {reasonFor && <ReasonDialog
        title={{ approve: "Approve row", reject: "Return row for correction", reopen: "Reopen approved row", delete: "Delete row" }[reasonFor.action] + ` ${reasonFor.row.serial_no}`}
        needReason={reasonFor.action !== "approve"} confirmLabel={reasonFor.action === "delete" ? "Delete" : "Confirm"}
        note={reasonFor.action === "delete" ? "The row is kept in the deleted rows list with its history; an administrator can restore it." : undefined}
        onClose={() => setReasonFor(null)}
        onConfirm={(reason) => {
          const r = reasonFor.row, act = reasonFor.action;
          setReasonFor(null);
          run(() => act === "delete" ? api.post(`/custom-tables/${id}/rows/${r.id}/delete`, { reason }) : api.post(`/custom-tables/${id}/rows/${r.id}/action`, { action: act, remark: reason }));
        }} />}
      {rowDialog && <RowDialog tableId={id} data={data} defn={defn} row={rowDialog === "new" ? null : rowDialog} lookups={lookups} meta={meta}
        onClose={() => setRowDialog(null)} onSaved={async (t) => { setRowDialog(null); setMsg({ ok: true, text: t }); await reload(); }} />}
      {filesFor && <FilesDialog tableId={id} row={data.rows.find((r) => r.id === filesFor.id) || filesFor} columns={columns}
        onClose={() => setFilesFor(null)} onChanged={reload} />}
      {historyFor && <HistoryDialog tableId={id} row={historyFor} onClose={() => setHistoryFor(null)} />}
      {pasteOpen && <PasteDialog onClose={() => setPasteOpen(false)} onParsed={(text) => { setPasteOpen(false); setBulk({ rows: parseTsv(text, shownCols.filter((c) => c.type !== "formula" && c.type !== "attachment")) }); }} />}
      {bulk && <BulkDialog tableId={id} rows={bulk.rows} note={bulk.note} columns={columns} linkKinds={linkKinds} lookups={lookups}
        onClose={() => setBulk(null)} onSaved={async (t) => { setBulk(null); setMsg({ ok: true, text: t }); await reload(); }} />}
    </div>
  );
}

/** Tab-separated text (copied from Excel): matched by header when the first line has the headers, otherwise by position. */
function parseTsv(text: string, cols: Column[]): BulkRow[] {
  const lines = text.replace(/\r/g, "").split("\n").filter((l) => l.trim() !== "");
  if (!lines.length) return [];
  const first = lines[0].split("\t").map((h) => h.trim().toLowerCase());
  const byHeader = first.some((h) => cols.some((c) => c.header.toLowerCase() === h));
  const order = byHeader ? first.map((h) => cols.find((c) => c.header.toLowerCase() === h)?.key || null) : cols.map((c) => c.key);
  return (byHeader ? lines.slice(1) : lines).map((l) => {
    const cells = l.split("\t");
    const data: Record<string, unknown> = {};
    order.forEach((k, i) => { if (k && cells[i] !== undefined && cells[i].trim() !== "") data[k] = toIso(cells[i].trim()); });
    return { data, links: {} };
  });
}

function toIso(v: string) {
  const m = v.match(/^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})$/);
  return m ? `${m[3]}-${m[2].padStart(2, "0")}-${m[1].padStart(2, "0")}` : v;
}

function AttachmentCell({ files, onOpen }: { files: FileRef[]; onOpen: () => void }) {
  return <button type="button" className="ct-ref" onClick={onOpen}><Paperclip size={12} /> {files.length}</button>;
}

function CellEditor({ c, value, lookups, onSave, onCancel }: { c: Column; value: unknown; lookups?: Lookups; onSave: (v: unknown) => void; onCancel: () => void }) {
  const initial = value == null ? "" : c.type === "datetime" ? String(value).slice(0, 16) : Array.isArray(value) ? value.join(", ") : typeof value === "boolean" ? (value ? "Yes" : "No") : String(value);
  const [v, setV] = useState(initial);
  const done = () => onSave(v === "" ? null : c.type === "multiselect" ? v.split(",").map((x) => x.trim()).filter(Boolean) : v);
  const keys = (e: React.KeyboardEvent) => { if (e.key === "Enter" && c.type !== "longtext") { e.preventDefault(); done(); } if (e.key === "Escape") onCancel(); };
  if (c.type === "dropdown" || c.type === "yesno" || LOOKUP_TYPES.has(c.type) && c.type !== "vendor") {
    const opts = c.type === "dropdown" ? c.options.map((o) => ({ id: o, label: o })) : c.type === "yesno" ? [{ id: "Yes", label: "Yes" }, { id: "No", label: "No" }] : lookups?.[c.type] || [];
    return <select className="ct-edit" autoFocus value={v} onChange={(e) => { setV(e.target.value); onSave(e.target.value || null); }} onKeyDown={keys} onBlur={onCancel}>
      <option value="" />{opts.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}</select>;
  }
  if (c.type === "vendor") return <><input className="ct-edit" list={`v-${c.key}`} autoFocus value={v} onChange={(e) => setV(e.target.value)} onKeyDown={keys} onBlur={done} />
    <datalist id={`v-${c.key}`}>{(lookups?.vendor || []).map((x) => <option key={x.id} value={x.label} />)}</datalist></>;
  if (c.type === "longtext") return <textarea className="ct-edit" autoFocus rows={3} value={v} onChange={(e) => setV(e.target.value)} onKeyDown={keys} onBlur={done} />;
  const type = c.type === "date" ? "date" : c.type === "datetime" ? "datetime-local" : NUMERIC.has(c.type) ? "number" : "text";
  return <input className="ct-edit" type={type} autoFocus value={v} step="any" onChange={(e) => setV(e.target.value)} onKeyDown={keys} onBlur={done} />;
}

function FieldInput({ c, value, onChange, disabled, lookups, required }: { c: Column; value: unknown; onChange: (v: unknown) => void; disabled: boolean; lookups?: Lookups; required: boolean }) {
  const v = value == null ? "" : value;
  const common = { fullWidth: true, size: "small" as const, label: c.header + (required ? " *" : ""), disabled, helperText: c.help || undefined };
  if (c.type === "formula") return <TextField {...common} disabled value={display(c, value, lookups)} helperText="Calculated automatically" />;
  if (c.type === "dropdown" || c.type === "yesno" || (LOOKUP_TYPES.has(c.type) && c.type !== "vendor")) {
    const opts = c.type === "dropdown" ? c.options.map((o) => ({ id: o, label: o })) : c.type === "yesno" ? [{ id: "Yes", label: "Yes" }, { id: "No", label: "No" }] : lookups?.[c.type] || [];
    const cur = typeof v === "boolean" ? (v ? "Yes" : "No") : String(v);
    return <TextField select {...common} value={cur} onChange={(e) => onChange(e.target.value || null)}><MenuItem value="">—</MenuItem>{opts.map((o) => <MenuItem key={o.id} value={o.id}>{o.label}</MenuItem>)}</TextField>;
  }
  if (c.type === "multiselect") {
    const arr = Array.isArray(v) ? (v as string[]) : [];
    return <TextField select {...common} value={arr} slotProps={{ select: { multiple: true } }} onChange={(e) => onChange(e.target.value)}>{c.options.map((o) => <MenuItem key={o} value={o}>{o}</MenuItem>)}</TextField>;
  }
  if (c.type === "attachment") return <TextField {...common} disabled value={Array.isArray(v) ? `${v.length} file(s)` : "—"} helperText="Attach files from the row's Attachments" />;
  const type = c.type === "date" ? "date" : c.type === "datetime" ? "datetime-local" : NUMERIC.has(c.type) ? "number" : "text";
  return <TextField {...common} type={type} multiline={c.type === "longtext"} minRows={c.type === "longtext" ? 2 : undefined}
    value={c.type === "datetime" ? String(v).slice(0, 16) : String(v)} slotProps={{ inputLabel: type !== "text" ? { shrink: true } : undefined }}
    onChange={(e) => onChange(e.target.value === "" ? null : e.target.value)} />;
}

function RowDialog({ tableId, data, defn, row, lookups, meta, onClose, onSaved }: {
  tableId: string; data: Data; defn: Definition; row: Row | null; lookups?: Lookups; meta: Meta; onClose: () => void; onSaved: (t: string) => void;
}) {
  const [values, setValues] = useState<Record<string, unknown>>(() => ({ ...(row?.values || {}) }));
  const [links, setLinks] = useState<Record<string, unknown>>(() => ({ ...(row?.links || {}) }));
  const [reason, setReason] = useState("");
  const [err, setErr] = useState("");
  const readOnly = !!row && !row.rights.includes("edit");
  const cols = defn.columns.filter((c) => !c.retired);
  const save = async () => {
    const changed: Record<string, unknown> = {};
    for (const c of cols) {
      if (c.type === "formula" || c.type === "attachment") continue;
      if (row && (row.cells[c.key]?.ro || row.cells[c.key]?.hidden)) continue;
      const v = values[c.key];
      if (!row ? !blank(v) : JSON.stringify(v ?? null) !== JSON.stringify(row.values[c.key] ?? null)) changed[c.key] = v === undefined ? null : v;
    }
    try {
      const r = row ? await api.put(`/custom-tables/${tableId}/rows/${row.id}`, { data: changed, links, reason, lock: row.lock })
        : await api.post(`/custom-tables/${tableId}/rows`, { data: changed, links, reason });
      onSaved(r.data.message);
    } catch (e) { setErr(clean(e)); }
  };
  return (
    <Dialog open onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>{row ? `${readOnly ? "Row" : "Edit row"} ${row.serial_no}` : `Add row · ${data.name}`}{row && <span style={{ marginLeft: 8 }}>{data.definition?.settings.workflow && statusPill(row.status)}</span>}</DialogTitle>
      <DialogContent>
        {err && <Alert severity="error" sx={{ mb: 1 }}>{err}</Alert>}
        {row?.remarks && <Alert severity="info" sx={{ mb: 1 }}>Last remark: {row.remarks}</Alert>}
        <div className="ct-form">
          {data.links.map((k) => (
            k === "vendor"
              ? <TextField key={k} size="small" label={meta.links.find((l) => l.value === k)?.label} value={String(links[k] ?? "")} disabled={readOnly} onChange={(e) => setLinks({ ...links, [k]: e.target.value })} />
              : <TextField key={k} select size="small" label={meta.links.find((l) => l.value === k)?.label + (k === "project" && data.scope === "project" ? " *" : "")} value={String(links[k] ?? "")} disabled={readOnly}
                  onChange={(e) => setLinks({ ...links, [k]: e.target.value || null })}>
                  <MenuItem value="">—</MenuItem>{(lookups?.[k] || []).map((x) => <MenuItem key={x.id} value={x.id}>{x.label}</MenuItem>)}
                </TextField>
          ))}
          {cols.map((c) => {
            const cell = row?.cells[c.key];
            if (cell?.hidden) return null;
            return <div key={c.key} className={c.type === "longtext" ? "wide" : ""}>
              <FieldInput c={c} value={values[c.key]} lookups={lookups} required={!!(cell?.req || c.required)} disabled={readOnly || !!cell?.ro || c.readonly}
                onChange={(v) => setValues({ ...values, [c.key]: v })} />
            </div>;
          })}
          {row && !readOnly && <TextField className="wide" size="small" label="Reason for change (kept in the audit trail)" value={reason} onChange={(e) => setReason(e.target.value)} />}
        </div>
      </DialogContent>
      <DialogActions><Button onClick={onClose}>{readOnly ? "Close" : "Cancel"}</Button>{!readOnly && <Button variant="contained" onClick={save}>{row ? "Save" : "Add row"}</Button>}</DialogActions>
    </Dialog>
  );
}

function FilesDialog({ tableId, row, columns, onClose, onChanged }: { tableId: string; row: Row; columns: Column[]; onClose: () => void; onChanged: () => Promise<void> }) {
  const [target, setTarget] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const attachCols = columns.filter((c) => c.type === "attachment" && !row.cells[c.key]?.ro && !row.cells[c.key]?.hidden);
  const canEdit = row.rights.includes("edit");
  const upload = async (f: File) => {
    setBusy(true); setErr("");
    try {
      await api.post(`/custom-tables/${tableId}/rows/${row.id}/files`, f, { params: { filename: f.name, column: target || undefined }, headers: { "Content-Type": "application/octet-stream" } });
      await onChanged();
    } catch (e) { setErr(clean(e)); }
    setBusy(false);
  };
  const colName = (k: string | null) => (k ? columns.find((c) => c.key === k)?.header || k : "Row attachment");
  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>Attachments · row {row.serial_no}</DialogTitle>
      <DialogContent>
        {err && <Alert severity="error" sx={{ mb: 1 }}>{err}</Alert>}
        <table className="pm-table">
          <tbody>
            {!row.files.length && <tr><td className="pm-empty">No files attached.</td></tr>}
            {row.files.map((f) => (
              <tr key={f.id}>
                <td><a onClick={() => download(`/custom-tables/files/${f.id}/download`, f.name).catch((e) => setErr(clean(e)))}>{f.name}</a>
                  <div className="pm-small pm-muted">{colName(f.column_key)} · {(f.size / 1024).toFixed(0)} KB</div></td>
                <td className="actions">{canEdit && <Button size="small" color="error" onClick={async () => {
                  const reason = window.prompt("Reason for removing this file?") || "";
                  if (!reason.trim()) return;
                  try { await api.post(`/custom-tables/files/${f.id}/remove`, { reason }); await onChanged(); } catch (e) { setErr(clean(e)); }
                }}>Remove</Button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {canEdit && <div className="pm-actions" style={{ marginTop: 12 }}>
          <TextField select size="small" label="Attach to" value={target} onChange={(e) => setTarget(e.target.value)} sx={{ minWidth: 200 }}>
            <MenuItem value="">Whole row</MenuItem>{attachCols.map((c) => <MenuItem key={c.key} value={c.key}>{c.header}</MenuItem>)}
          </TextField>
          <Button variant="contained" startIcon={<Upload size={16} />} disabled={busy} onClick={() => input.current?.click()}>{busy ? "Uploading…" : "Upload file"}</Button>
          <input ref={input} type="file" hidden onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) upload(f); }} />
        </div>}
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Close</Button></DialogActions>
    </Dialog>
  );
}

type AuditEntry = { id: string; at: string; user: string; role: string; action: string; field: string; old: unknown; new: unknown; reason: string; version_no: number | null };
const fmt = (v: unknown) => (v === null || v === undefined ? "—" : typeof v === "object" ? JSON.stringify(v) : String(v));

function HistoryDialog({ tableId, row, onClose }: { tableId: string; row: Row; onClose: () => void }) {
  const { data, error } = useQuery({ queryKey: ["ct-history", row.id], queryFn: () => get<AuditEntry[]>(`/custom-tables/${tableId}/audit`, { row_id: row.id }) });
  return (
    <Dialog open onClose={onClose} maxWidth="lg" fullWidth>
      <DialogTitle>History · row {row.serial_no}</DialogTitle>
      <DialogContent>
        {error && <Alert severity="error">{clean(error)}</Alert>}
        {!data ? <CircularProgress size={20} /> : <div className="pm-table-wrap"><table className="pm-table">
          <thead><tr><th>When</th><th>User</th><th>Role</th><th>Action</th><th>Field</th><th>Old</th><th>New</th><th>Reason</th></tr></thead>
          <tbody>{data.map((e) => <tr key={e.id}><td className="nowrap pm-small">{new Date(e.at).toLocaleString("en-IN")}</td><td>{e.user}</td><td className="pm-small">{e.role}</td>
            <td>{e.action.replaceAll("_", " ")}</td><td>{e.field}</td><td className="pm-small pm-pre">{fmt(e.old)}</td><td className="pm-small pm-pre">{fmt(e.new)}</td><td className="pm-small">{e.reason}</td></tr>)}</tbody>
        </table></div>}
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Close</Button></DialogActions>
    </Dialog>
  );
}

function PasteDialog({ onClose, onParsed }: { onClose: () => void; onParsed: (text: string) => void }) {
  const [text, setText] = useState("");
  return (
    <Dialog open onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>Paste rows from Excel</DialogTitle>
      <DialogContent>
        <Alert severity="info" sx={{ mb: 1 }}>Copy cells in Excel and paste them here. If the first line holds the headers, columns are matched by header; otherwise in the order shown in the table (formula columns are skipped).</Alert>
        <TextField fullWidth multiline minRows={8} autoFocus value={text} onChange={(e) => setText(e.target.value)} slotProps={{ htmlInput: { className: "ct-formula" } }} />
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Cancel</Button><Button variant="contained" disabled={!text.trim()} onClick={() => onParsed(text)}>Check rows</Button></DialogActions>
    </Dialog>
  );
}

function BulkDialog({ tableId, rows, note, columns, linkKinds, lookups, onClose, onSaved }: {
  tableId: string; rows: BulkRow[]; note?: string; columns: Column[]; linkKinds: string[]; lookups?: Lookups; onClose: () => void; onSaved: (t: string) => void;
}) {
  const [results, setResults] = useState<{ row: number; ok: boolean; error: string | null }[] | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    if (!rows.length) return;
    api.post(`/custom-tables/${tableId}/rows/bulk`, { rows, commit: false }).then((r) => setResults(r.data.data.results)).catch((e) => setErr(clean(e)));
  }, [rows, tableId]);
  const cols = columns.filter((c) => rows.some((r) => !blank(r.data[c.key])));
  const good = results?.filter((r) => r.ok).length || 0;
  return (
    <Dialog open onClose={onClose} maxWidth="lg" fullWidth>
      <DialogTitle>Check rows before saving</DialogTitle>
      <DialogContent>
        {note && <Alert severity="warning" sx={{ mb: 1 }}>{note}</Alert>}
        {err && <Alert severity="error" sx={{ mb: 1 }}>{err}</Alert>}
        {!rows.length && <Alert severity="info">No rows found.</Alert>}
        {results && <Alert severity={good === rows.length ? "success" : "warning"} sx={{ mb: 1 }}>{good} of {rows.length} row(s) are valid. Only valid rows will be saved.</Alert>}
        <div className="pm-table-wrap"><table className="pm-table">
          <thead><tr><th>#</th><th>Result</th>{linkKinds.map((k) => <th key={k}>{k}</th>)}{cols.map((c) => <th key={c.key}>{c.header}</th>)}</tr></thead>
          <tbody>{rows.map((r, i) => {
            const res = results?.[i];
            return <tr key={i}><td>{i + 1}</td><td className="pm-small">{!res ? "…" : res.ok ? <span className="pm-pill green">OK</span> : <span style={{ color: "#b3261e" }}>{res.error}</span>}</td>
              {linkKinds.map((k) => <td key={k}>{lookups?.[k]?.find((x) => x.id === r.links[k])?.label || String(r.links[k] ?? "")}</td>)}
              {cols.map((c) => <td key={c.key}>{String(r.data[c.key] ?? "")}</td>)}</tr>;
          })}</tbody>
        </table></div>
      </DialogContent>
      <DialogActions>
        {results && results.some((r) => !r.ok) && <Button onClick={() => {
          const lines = ["Row\tError", ...results.filter((r) => !r.ok).map((r) => `${r.row}\t${r.error}`)].join("\n");
          const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([lines], { type: "text/tab-separated-values" })); a.download = "import-errors.tsv"; a.click();
        }}>Download error report</Button>}
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={!good} onClick={async () => {
          try { const r = await api.post(`/custom-tables/${tableId}/rows/bulk`, { rows, commit: true }); onSaved(r.data.message); } catch (e) { setErr(clean(e)); }
        }}>Save {good} valid row(s)</Button>
      </DialogActions>
    </Dialog>
  );
}
