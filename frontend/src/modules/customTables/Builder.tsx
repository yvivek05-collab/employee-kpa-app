/** Administration → Custom Table Builder: list of tables and the design wizard
 * (Basics → Columns → Rules → Formulas → Formatting & Alerts → Permissions & Workflow → Preview → Publish). */
import { Fragment, useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import {
  Alert, Button, Checkbox, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel,
  IconButton, MenuItem, Switch, TextField, Tooltip,
} from "@mui/material";
import { ArrowLeft, Copy, GripVertical, Plus, RotateCcw, Settings2, Trash2 } from "lucide-react";
import { api, get } from "../../api/client";
import {
  CondEditor, MultiPick, clean, display, newColumn, newKey, statusPill,
  type AlertRule, type CellRule, type Column, type Definition, type EvalRow, type Format, type Issue, type Lookups,
  type Meta, type TableInfo,
} from "./shared";

const head = (title: string, description: string) => ({ "data-page-eyebrow": "Administration", "data-page-title": title, "data-page-description": description });
type Detail = TableInfo & {
  permissions: Record<string, string[]> | null; draft: Definition | null; published: Definition | null;
  versions: { version_no: number; status: string; reason: string; created_at: string; created_by?: string; published_at?: string; published_by?: string }[];
  validation: { errors: Issue[]; warnings: Issue[] };
};
type Msg = { ok: boolean; text: string } | null;
const STEPS = ["Basics", "Columns", "Rules", "Formulas", "Formatting & Alerts", "Permissions & Workflow", "Preview", "Publish"];

export function CustomTableBuilder() {
  const [params] = useSearchParams();
  const id = params.get("id");
  const { data: meta, error } = useQuery({ queryKey: ["ct", "meta"], queryFn: () => get<Meta>("/custom-tables/meta") });
  if (error) return <Alert severity="error">{clean(error)}</Alert>;
  if (!meta) return <CircularProgress size={24} />;
  return id ? <Designer id={id} meta={meta} /> : <TableList meta={meta} />;
}

// ------------------------------------------------------------------ list
function TableList({ meta }: { meta: Meta }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const base = useLocation().pathname;
  const { data: tables, refetch } = useQuery({ queryKey: ["ct", "list"], queryFn: () => get<TableInfo[]>("/custom-tables") });
  const [msg, setMsg] = useState<Msg>(null);
  const [create, setCreate] = useState<null | { mode: "new" | "copy"; from?: TableInfo }>(null);
  const [statusAct, setStatusAct] = useState<null | { t: TableInfo; action: string }>(null);
  const [filter, setFilter] = useState("");
  const run = async (fn: () => Promise<{ data: { message: string } }>) => {
    setMsg(null);
    try { const r = await fn(); setMsg({ ok: true, text: r.data.message }); await refetch(); qc.invalidateQueries({ queryKey: ["ct"] }); return true; }
    catch (e) { setMsg({ ok: false, text: clean(e) }); return false; }
  };
  const shown = (tables || []).filter((t) => !filter || t.status === filter);
  return (
    <div className="pm-page" {...head("Custom Table Builder", "Design tables, registers and MIS formats, then publish them to a module menu")}>
      {msg && <Alert severity={msg.ok ? "success" : "error"} onClose={() => setMsg(null)}>{msg.text}</Alert>}
      {!meta.is_admin && <Alert severity="info">Only a company administrator or the Super Admin can create or change table structures. You can open the tables where you have the Configure Rules right.</Alert>}
      <section className="pm-card">
        <header className="pm-card-head">
          <div><h2>Custom tables</h2><p>Free-text headers, data types, rules, Excel-like formulas and colours. Published tables appear in the chosen module menu.</p></div>
          <div className="pm-actions">
            <TextField select size="small" label="Status" value={filter} onChange={(e) => setFilter(e.target.value)} sx={{ minWidth: 140 }}>
              <MenuItem value="">All</MenuItem>{["Draft", "Published", "Inactive", "Archived"].map((s) => <MenuItem key={s} value={s}>{s}</MenuItem>)}
            </TextField>
            {meta.is_admin && <Button variant="contained" startIcon={<Plus size={16} />} onClick={() => setCreate({ mode: "new" })}>New table</Button>}
          </div>
        </header>
        <div className="pm-table-wrap">
          <table className="pm-table">
            <thead><tr><th>Code</th><th>Name</th><th>Menu</th><th>Type</th><th>Status</th><th className="num">Version</th><th className="num">Rows</th><th>Updated</th><th className="actions">Actions</th></tr></thead>
            <tbody>
              {!tables && <tr><td colSpan={9} className="pm-empty"><CircularProgress size={20} /></td></tr>}
              {tables && !shown.length && <tr><td colSpan={9} className="pm-empty">No custom tables yet. Create one with “New table”.</td></tr>}
              {shown.map((t) => (
                <tr key={t.id} className="click" onClick={() => nav(`${base}?id=${t.id}`)}>
                  <td className="pm-code">{t.code}</td>
                  <td><strong>{t.name}</strong>{t.description && <div className="pm-muted pm-small">{t.description}</div>}</td>
                  <td>{t.module} → {t.group}</td>
                  <td>{t.scope === "project" ? "Project-specific" : "Common"}</td>
                  <td>{statusPill(t.status)}{t.draft_version && t.current_version ? <div className="pm-small pm-muted">unpublished changes</div> : null}</td>
                  <td className="num">{t.current_version ? `v${t.current_version}` : "—"}</td>
                  <td className="num">{t.rows}</td>
                  <td className="nowrap pm-small">{new Date(t.updated_at).toLocaleDateString("en-IN")}{t.updated_by ? ` · ${t.updated_by}` : ""}</td>
                  <td className="actions" onClick={(e) => e.stopPropagation()}>
                    {t.status === "Published" && <Button size="small" onClick={() => nav(t.path)}>Open</Button>}
                    {meta.is_admin && <>
                      <Tooltip title="Duplicate"><IconButton size="small" onClick={() => setCreate({ mode: "copy", from: t })}><Copy size={16} /></IconButton></Tooltip>
                      <TextField select size="small" value="" label="More" sx={{ minWidth: 90 }} onChange={(e) => setStatusAct({ t, action: e.target.value })}>
                        {t.status === "Published" && <MenuItem value="deactivate">Deactivate</MenuItem>}
                        {t.status === "Inactive" && <MenuItem value="activate">Activate</MenuItem>}
                        {t.status !== "Archived" && <MenuItem value="archive">Archive</MenuItem>}
                        {t.status === "Archived" && <MenuItem value="restore">Restore</MenuItem>}
                        {!t.current_version && !t.rows && <MenuItem value="delete">Delete draft</MenuItem>}
                      </TextField>
                    </>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      {create && <CreateDialog meta={meta} mode={create.mode} from={create.from} onClose={() => setCreate(null)}
        onDone={async (body) => {
          try {
            const r = create.mode === "copy" ? await api.post(`/custom-tables/${create.from!.id}/duplicate`, { code: body.code, name: body.name }) : await api.post("/custom-tables", body);
            qc.invalidateQueries({ queryKey: ["ct"] });
            nav(`${base}?id=${r.data.data.id}`);
            return null;
          } catch (e) { return clean(e); }
        }} />}
      {statusAct && <ReasonDialog title={`${statusAct.action[0].toUpperCase()}${statusAct.action.slice(1)} “${statusAct.t.name}”`}
        needReason={["archive", "delete", "deactivate"].includes(statusAct.action)}
        note={statusAct.action === "archive" ? "Archived tables leave the menus; all data is kept and can be restored." : statusAct.action === "delete" ? "Only a draft that was never published and has no rows can be deleted." : statusAct.action === "deactivate" ? "The table leaves the menu; its data is kept." : undefined}
        onClose={() => setStatusAct(null)}
        onConfirm={(reason) => run(() => api.post(`/custom-tables/${statusAct.t.id}/status`, { action: statusAct.action, reason })).then((okay) => { if (okay) setStatusAct(null); })} />}
    </div>
  );
}

function CreateDialog({ meta, mode, from, onClose, onDone }: {
  meta: Meta; mode: "new" | "copy"; from?: TableInfo; onClose: () => void;
  onDone: (b: { code: string; name: string; description: string; menu: string; scope: string; links: string[] }) => Promise<string | null>;
}) {
  const [b, setB] = useState({ code: from ? `${from.code}-COPY` : "", name: from ? `${from.name} (copy)` : "", description: "", menu: meta.menus[0].value, scope: "common", links: [] as string[] });
  const [err, setErr] = useState("");
  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>{mode === "copy" ? `Duplicate ${from?.name}` : "New custom table"}</DialogTitle>
      <DialogContent>
        {err && <Alert severity="error" sx={{ mb: 1 }}>{err}</Alert>}
        <div className="ct-form">
          <TextField label="Table name" required value={b.name} onChange={(e) => setB({ ...b, name: e.target.value })} />
          <TextField label="Unique code" required value={b.code} helperText="Capital letters, digits, - or _" onChange={(e) => setB({ ...b, code: e.target.value.toUpperCase() })} />
          {mode === "new" && <>
            <TextField className="wide" label="Purpose / description" multiline minRows={2} value={b.description} onChange={(e) => setB({ ...b, description: e.target.value })} />
            <TextField select label="Publish in menu" value={b.menu} onChange={(e) => setB({ ...b, menu: e.target.value })}>
              {meta.menus.map((m) => <MenuItem key={m.value} value={m.value}>{m.label}</MenuItem>)}
            </TextField>
            <TextField select label="Table type" value={b.scope} onChange={(e) => setB({ ...b, scope: e.target.value })}>
              <MenuItem value="common">Common (company-wide)</MenuItem><MenuItem value="project">Project-specific (each row belongs to a project)</MenuItem>
            </TextField>
            <MultiPick label="Link each row to" value={b.links} options={meta.links} onChange={(links) => setB({ ...b, links })} />
          </>}
        </div>
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={!b.name || b.code.length < 2} onClick={async () => setErr((await onDone(b)) || "")}>{mode === "copy" ? "Duplicate" : "Create draft"}</Button></DialogActions>
    </Dialog>
  );
}

export function ReasonDialog({ title, note, needReason, onClose, onConfirm, confirmLabel = "Confirm" }: {
  title: string; note?: string; needReason: boolean; onClose: () => void; onConfirm: (reason: string) => void; confirmLabel?: string;
}) {
  const [reason, setReason] = useState("");
  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>{title}</DialogTitle>
      <DialogContent>
        {note && <Alert severity="info" sx={{ mb: 2 }}>{note}</Alert>}
        <TextField fullWidth multiline minRows={2} label={needReason ? "Reason (required)" : "Remark (optional)"} value={reason} onChange={(e) => setReason(e.target.value)} />
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={needReason && reason.trim().length < 3} onClick={() => onConfirm(reason)}>{confirmLabel}</Button></DialogActions>
    </Dialog>
  );
}

// ------------------------------------------------------------------ designer
function Designer({ id, meta }: { id: string; meta: Meta }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const base = useLocation().pathname;
  const { data: detail, refetch, error } = useQuery({ queryKey: ["ct", "detail", id], queryFn: () => get<Detail>(`/custom-tables/${id}`) });
  const { data: lookups } = useQuery({ queryKey: ["ct", "lookups"], queryFn: () => get<Lookups>("/custom-tables/lookups") });
  const [step, setStep] = useState(0);
  const [defn, setDefn] = useState<Definition | null>(null);
  const [dirty, setDirty] = useState(false);
  const [msg, setMsg] = useState<Msg>(null);
  const [validation, setValidation] = useState<{ errors: Issue[]; warnings: Issue[] }>({ errors: [], warnings: [] });
  useEffect(() => {
    if (detail && !dirty) {
      setDefn(structuredClone(detail.draft || detail.published));
      setValidation(detail.validation);
    }
  }, [detail]); // eslint-disable-line react-hooks/exhaustive-deps
  const canStructure = meta.is_admin;
  const update = (fn: (d: Definition) => void) => setDefn((d) => { const n = structuredClone(d!); fn(n); setDirty(true); return n; });
  const save = async (quiet = false) => {
    if (!defn) return false;
    try {
      const r = await api.put(`/custom-tables/${id}/definition`, { definition: defn });
      setDefn(r.data.data.draft);
      setValidation(r.data.data.validation);
      setDirty(false);
      if (!quiet) setMsg({ ok: true, text: "Draft saved" });
      await refetch();
      return true;
    } catch (e) { setMsg({ ok: false, text: clean(e) }); return false; }
  };
  const go = async (to: number) => { if (dirty && !(await save(true))) return; setStep(to); };
  if (error) return <Alert severity="error">{clean(error)}</Alert>;
  if (!detail || !defn) return <CircularProgress size={24} />;
  const published = new Set((detail.published?.columns || []).map((c) => c.key));
  return (
    <div className="pm-page" {...head(detail.name, `${detail.code} · ${detail.module} → ${detail.group}`)}>
      <div className="pm-actions">
        <Button startIcon={<ArrowLeft size={16} />} onClick={() => nav(base)}>All tables</Button>
        {statusPill(detail.status)}
        <span className="pm-muted pm-small">
          {detail.current_version ? `Published version v${detail.current_version}` : "Not published yet"}
          {detail.draft_version ? ` · editing draft v${detail.draft_version}` : ""}{dirty ? " · unsaved changes" : ""}
        </span>
        <span className="grow" style={{ flex: 1 }} />
        {detail.status === "Published" && <Button onClick={() => nav(detail.path)}>Open table</Button>}
        {(canStructure || (detail.my_rights || []).includes("configure")) && <Button variant="outlined" disabled={!dirty} onClick={() => save()}>Save draft</Button>}
        {detail.draft_version && detail.current_version && <Button color="warning" onClick={async () => {
          try { await api.post(`/custom-tables/${id}/discard-draft`); setDirty(false); setMsg({ ok: true, text: "Unpublished changes discarded" }); await refetch(); } catch (e) { setMsg({ ok: false, text: clean(e) }); }
        }}>Discard changes</Button>}
      </div>
      {msg && <Alert severity={msg.ok ? "success" : "error"} onClose={() => setMsg(null)}>{msg.text}</Alert>}
      <nav className="ct-steps" aria-label="Builder steps">
        {STEPS.map((s, i) => <button key={s} type="button" className={`ct-step ${i === step ? "active" : ""}`} onClick={() => go(i)}><b>{i + 1}</b>{s}</button>)}
      </nav>
      {step === 0 && <Basics detail={detail} meta={meta} onSaved={async (t) => { setMsg({ ok: true, text: t }); await refetch(); qc.invalidateQueries({ queryKey: ["ct", "list"] }); }} onError={(t) => setMsg({ ok: false, text: t })} />}
      {step === 1 && <ColumnsStep defn={defn} update={update} meta={meta} published={published} lookups={lookups} locked={!canStructure} />}
      {step === 2 && <RulesStep defn={defn} update={update} meta={meta} lookups={lookups} locked={!canStructure} />}
      {step === 3 && <FormulasStep defn={defn} update={update} meta={meta} id={id} locked={!canStructure} />}
      {step === 4 && <FormatStep defn={defn} update={update} meta={meta} lookups={lookups} />}
      {step === 5 && <PermissionsStep detail={detail} defn={defn} update={update} meta={meta} locked={!canStructure}
        onSaved={async (t) => { setMsg({ ok: true, text: t }); await refetch(); }} onError={(t) => setMsg({ ok: false, text: t })} />}
      {step === 6 && <PreviewStep defn={defn} id={id} lookups={lookups} />}
      {step === 7 && <PublishStep detail={detail} validation={validation} dirty={dirty} save={save}
        onPublished={async (t) => { setMsg({ ok: true, text: t }); setDirty(false); await refetch(); qc.invalidateQueries({ queryKey: ["ct"] }); qc.invalidateQueries({ queryKey: ["custom-menu"] }); }}
        onError={(t) => setMsg({ ok: false, text: t })} />}
      <div className="pm-actions">
        <Button disabled={step === 0} onClick={() => go(step - 1)}>Back</Button>
        <Button variant="contained" disabled={step === STEPS.length - 1} onClick={() => go(step + 1)}>Next: {STEPS[step + 1] || ""}</Button>
      </div>
    </div>
  );
}

function Basics({ detail, meta, onSaved, onError }: { detail: Detail; meta: Meta; onSaved: (t: string) => void; onError: (t: string) => void }) {
  const [b, setB] = useState({ code: detail.code, name: detail.name, description: detail.description, menu: detail.menu, scope: detail.scope, links: detail.links });
  const locked = !meta.is_admin;
  return (
    <section className="pm-card">
      <header className="pm-card-head"><div><h2>1 · Table details</h2><p>Name, code, where it is published and what each row is linked to.</p></div></header>
      <div className="ct-form">
        <TextField label="Table name" value={b.name} disabled={locked} onChange={(e) => setB({ ...b, name: e.target.value })} />
        <TextField label="Unique code" value={b.code} disabled={locked || !!detail.current_version} helperText={detail.current_version ? "Fixed after publishing" : "Capital letters, digits, - or _"} onChange={(e) => setB({ ...b, code: e.target.value.toUpperCase() })} />
        <TextField className="wide" label="Purpose / description" multiline minRows={2} value={b.description} disabled={locked} onChange={(e) => setB({ ...b, description: e.target.value })} />
        <TextField select label="Module and menu" value={b.menu} disabled={locked} onChange={(e) => setB({ ...b, menu: e.target.value })}>
          {meta.menus.map((m) => <MenuItem key={m.value} value={m.value}>{m.label}</MenuItem>)}
        </TextField>
        <TextField select label="Table type" value={b.scope} disabled={locked} onChange={(e) => setB({ ...b, scope: e.target.value as "common" | "project" })}>
          <MenuItem value="common">Common (company-wide)</MenuItem><MenuItem value="project">Project-specific</MenuItem>
        </TextField>
        <MultiPick label="Link each row to (masters)" value={b.links} options={meta.links} onChange={(links) => setB({ ...b, links })} />
      </div>
      {!locked && <Button variant="contained" sx={{ mt: 2 }} onClick={async () => {
        try { const r = await api.put(`/custom-tables/${detail.id}`, b); onSaved(r.data.message); } catch (e) { onError(clean(e)); }
      }}>Save details</Button>}
    </section>
  );
}

// ------------------------------------------------------------------ columns
function ColumnsStep({ defn, update, meta, published, lookups, locked }: {
  defn: Definition; update: (fn: (d: Definition) => void) => void; meta: Meta; published: Set<string>; lookups?: Lookups; locked: boolean;
}) {
  const [drag, setDrag] = useState<number | null>(null);
  const [over, setOver] = useState<number | null>(null);
  const [edit, setEdit] = useState<string | null>(null);
  const [bulk, setBulk] = useState("");
  const live = defn.columns.map((c, i) => ({ c, i })).filter((x) => !x.c.retired);
  const retired = defn.columns.map((c, i) => ({ c, i })).filter((x) => x.c.retired);
  const move = (from: number, to: number) => update((d) => { const [c] = d.columns.splice(from, 1); d.columns.splice(to > from ? to - 1 : to, 0, c); });
  const editing = defn.columns.find((c) => c.key === edit);
  return (
    <section className="pm-card">
      <header className="pm-card-head">
        <div><h2>2 · Headers and data types</h2><p>Type any header text. Drag ⋮⋮ to reorder. Use ⚙ for limits, dropdown values, who may edit and conditional mandatory.</p></div>
        {!locked && <div className="pm-actions">
          <Button startIcon={<Plus size={16} />} variant="contained" onClick={() => update((d) => { d.columns.push(newColumn(`Column ${d.columns.length + 1}`)); })}>Add column</Button>
        </div>}
      </header>
      {locked && <Alert severity="info" sx={{ mb: 1 }}>Only a company administrator can change columns.</Alert>}
      <div className="ct-col-list">
        {live.map(({ c, i }) => (
          <div key={c.key} className={`ct-col ${drag === i ? "dragging" : ""} ${over === i && drag !== i ? "drop-target" : ""}`}
            draggable={!locked} onDragStart={() => setDrag(i)} onDragEnd={() => { setDrag(null); setOver(null); }}
            onDragOver={(e) => { e.preventDefault(); setOver(i); }} onDrop={() => { if (drag !== null && drag !== i) move(drag, i); setDrag(null); setOver(null); }}>
            <span className="ct-handle" title="Drag to reorder"><GripVertical size={16} /></span>
            <TextField size="small" label="Header" value={c.header} disabled={locked} onChange={(e) => update((d) => { d.columns[i].header = e.target.value; })} />
            <TextField select size="small" label="Data type" value={c.type} disabled={locked} onChange={(e) => update((d) => { d.columns[i].type = e.target.value; if (e.target.value === "formula" && !d.columns[i].formula) d.columns[i].formula = ""; })}>
              {meta.types.map((t) => <MenuItem key={t.value} value={t.value}>{t.label}</MenuItem>)}
            </TextField>
            <TextField size="small" type="number" label="Width" value={c.width} disabled={locked} onChange={(e) => update((d) => { d.columns[i].width = Number(e.target.value) || 160; })} />
            <TextField select size="small" label="Align" value={c.align} disabled={locked} onChange={(e) => update((d) => { d.columns[i].align = e.target.value as Column["align"]; })} className="ct-col-extra">
              <MenuItem value="left">Left</MenuItem><MenuItem value="center">Centre</MenuItem><MenuItem value="right">Right</MenuItem>
            </TextField>
            <FormControlLabel control={<Checkbox size="small" checked={c.required} disabled={locked || c.type === "formula"} onChange={(e) => update((d) => { d.columns[i].required = e.target.checked; })} />} label="Mandatory" />
            <FormControlLabel control={<Checkbox size="small" checked={c.frozen} disabled={locked} onChange={(e) => update((d) => { d.columns[i].frozen = e.target.checked; })} />} label="Freeze" />
            <FormControlLabel control={<Checkbox size="small" checked={c.hidden} disabled={locked} onChange={(e) => update((d) => { d.columns[i].hidden = e.target.checked; })} />} label="Hide" />
            <Tooltip title="Column rules"><IconButton size="small" onClick={() => setEdit(c.key)}><Settings2 size={16} /></IconButton></Tooltip>
            {!locked && <Tooltip title={published.has(c.key) ? "Retire (data is kept)" : "Remove"}><IconButton size="small" onClick={() => update((d) => {
              if (published.has(c.key)) d.columns[i].retired = true; else d.columns.splice(i, 1);
            })}><Trash2 size={16} /></IconButton></Tooltip>}
          </div>
        ))}
        {!live.length && <div className="pm-empty">No columns yet. Add a column, or paste several headers below.</div>}
      </div>
      {!locked && <div className="pm-actions" style={{ marginTop: 12 }}>
        <TextField size="small" multiline minRows={1} sx={{ minWidth: 340 }} label="Quick add: one header per line (or tab separated)" value={bulk} onChange={(e) => setBulk(e.target.value)} />
        <Button disabled={!bulk.trim()} onClick={() => { update((d) => { bulk.split(/\r?\n|\t/).map((h) => h.trim()).filter(Boolean).forEach((h) => d.columns.push(newColumn(h))); }); setBulk(""); }}>Add headers</Button>
      </div>}
      {retired.length > 0 && <>
        <h3 className="pm-small" style={{ marginTop: 16 }}>Retired columns (hidden, data kept)</h3>
        {retired.map(({ c, i }) => <div key={c.key} className="ct-col retired" style={{ gridTemplateColumns: "1fr auto" }}>
          <span>{c.header} <span className="pm-muted">({meta.types.find((t) => t.value === c.type)?.label})</span></span>
          {!locked && <Button size="small" startIcon={<RotateCcw size={14} />} onClick={() => update((d) => { d.columns[i].retired = false; })}>Restore</Button>}
        </div>)}
      </>}
      {editing && <ColumnDialog col={editing} meta={meta} defn={defn} lookups={lookups} locked={locked} onClose={() => setEdit(null)}
        onChange={(c) => update((d) => { const i = d.columns.findIndex((x) => x.key === c.key); d.columns[i] = c; })} />}
    </section>
  );
}

function num(v: string) { return v === "" ? null : Number(v); }

function ColumnDialog({ col, meta, defn, lookups, locked, onClose, onChange }: {
  col: Column; meta: Meta; defn: Definition; lookups?: Lookups; locked: boolean; onClose: () => void; onChange: (c: Column) => void;
}) {
  const set = (patch: Partial<Column>) => onChange({ ...col, ...patch });
  const t = col.type;
  const isNum = ["integer", "decimal", "currency", "percentage"].includes(t);
  const isText = ["text", "longtext", "hyperlink"].includes(t);
  const isDate = t === "date" || t === "datetime";
  return (
    <Dialog open onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>Column rules · {col.header || "(no header)"}</DialogTitle>
      <DialogContent>
        <fieldset disabled={locked} style={{ border: 0, padding: 0, margin: 0 }}>
          <div className="ct-form">
            <TextField label="Help text shown to users" className="wide" value={col.help} onChange={(e) => set({ help: e.target.value })} />
            {(t === "dropdown" || t === "multiselect") && <TextField className="wide" multiline minRows={3} label="Dropdown values (one per line)"
              value={col.options.join("\n")} onChange={(e) => set({ options: e.target.value.split("\n") })} />}
            {t !== "formula" && t !== "attachment" && <TextField label="Default value" value={col.default == null ? "" : String(col.default)}
              helperText={isDate ? "yyyy-mm-dd, or today" : t === "yesno" ? "Yes or No" : undefined} onChange={(e) => set({ default: e.target.value || null })} />}
            {isNum && <><TextField type="number" label="Minimum" value={col.min ?? ""} onChange={(e) => set({ min: num(e.target.value) })} />
              <TextField type="number" label="Maximum" value={col.max ?? ""} onChange={(e) => set({ max: num(e.target.value) })} /></>}
            {(isNum || t === "formula") && t !== "integer" && <TextField type="number" label="Decimal places" value={col.precision ?? ""} helperText="Default 2" onChange={(e) => set({ precision: num(e.target.value) })} />}
            {isText && <><TextField type="number" label="Minimum length" value={col.min_length ?? ""} onChange={(e) => set({ min_length: num(e.target.value) })} />
              <TextField type="number" label="Maximum length" value={col.max_length ?? ""} onChange={(e) => set({ max_length: num(e.target.value) })} /></>}
            {isDate && <><TextField label="Earliest date" value={col.date_min || ""} helperText="yyyy-mm-dd or today" onChange={(e) => set({ date_min: e.target.value || null })} />
              <TextField label="Latest date" value={col.date_max || ""} helperText="yyyy-mm-dd or today" onChange={(e) => set({ date_max: e.target.value || null })} /></>}
            {t === "formula" && <TextField select label="Formula result" value={col.result_type} onChange={(e) => set({ result_type: e.target.value })}>
              {meta.result_types.map((r) => <MenuItem key={r.value} value={r.value}>{r.label}</MenuItem>)}</TextField>}
            <TextField select label="Total row" value={col.aggregate || ""} onChange={(e) => set({ aggregate: e.target.value || null })}>
              <MenuItem value="">None</MenuItem><MenuItem value="sum">Sum (subtotal / grand total)</MenuItem><MenuItem value="avg">Average</MenuItem>
              <MenuItem value="min">Minimum</MenuItem><MenuItem value="max">Maximum</MenuItem><MenuItem value="count">Count</MenuItem>
            </TextField>
            <TextField select label="Editable" value={col.edit_stage} onChange={(e) => set({ edit_stage: e.target.value })} helperText="Applies when submit / approve is enabled">
              {meta.edit_stages.map((s) => <MenuItem key={s.value} value={s.value}>{s.label}</MenuItem>)}</TextField>
            <MultiPick label="Editable only by (roles)" value={col.edit_roles} options={meta.holders} onChange={(edit_roles) => set({ edit_roles })} />
            {lookups && <MultiPick label="Editable only by (users)" value={col.edit_users} options={(lookups.user || []).map((u) => ({ value: u.id, label: u.label }))} onChange={(edit_users) => set({ edit_users })} />}
            <div className="pm-actions wide">
              <FormControlLabel control={<Checkbox checked={col.readonly} onChange={(e) => set({ readonly: e.target.checked })} />} label="Read-only for users" />
              <FormControlLabel control={<Checkbox checked={col.unique} onChange={(e) => set({ unique: e.target.checked })} />} label="Unique (no duplicates)" />
            </div>
            <div className="wide"><CondEditor label="Mandatory only when" value={col.required_if} onChange={(required_if) => set({ required_if })} columns={defn.columns.filter((c) => c.key !== col.key)} meta={meta} lookups={lookups} /></div>
          </div>
        </fieldset>
      </DialogContent>
      <DialogActions><Button variant="contained" onClick={onClose}>Done</Button></DialogActions>
    </Dialog>
  );
}

// ------------------------------------------------------------------ rules
function RulesStep({ defn, update, meta, lookups, locked }: { defn: Definition; update: (fn: (d: Definition) => void) => void; meta: Meta; lookups?: Lookups; locked: boolean }) {
  const cols = defn.columns.filter((c) => !c.retired).map((c) => ({ value: c.key, label: c.header }));
  return (
    <section className="pm-card">
      <header className="pm-card-head">
        <div><h2>3 · Cell rules</h2><p>Make cells mandatory, read-only, hidden or editable by role, depending on the row, project, department, status or another value. Example: Actual Completion Date mandatory when Status = Completed.</p></div>
        {!locked && <Button variant="contained" startIcon={<Plus size={16} />} onClick={() => update((d) => { d.cell_rules.push({ id: newKey("r"), name: "", when: null, columns: [], effect: "mandatory", roles: [], value: null }); })}>Add rule</Button>}
      </header>
      <fieldset disabled={locked} style={{ border: 0, padding: 0, margin: 0, display: "grid", gap: 10 }}>
        {!defn.cell_rules.length && <div className="pm-empty">No cell rules. Column rules (mandatory, limits, who may edit) are under ⚙ on each column.</div>}
        {defn.cell_rules.map((r: CellRule, i) => (
          <div className="ct-rule" key={r.id}>
            <div className="ct-rule-row">
              <TextField size="small" label="Rule name" value={r.name} onChange={(e) => update((d) => { d.cell_rules[i].name = e.target.value; })} sx={{ minWidth: 220 }} />
              <TextField select size="small" label="Effect" value={r.effect} onChange={(e) => update((d) => { d.cell_rules[i].effect = e.target.value; })} sx={{ minWidth: 240 }}>
                {meta.effects.map((x) => <MenuItem key={x.value} value={x.value}>{x.label}</MenuItem>)}
              </TextField>
              <MultiPick label="On column(s)" value={r.columns} options={cols} onChange={(columns) => update((d) => { d.cell_rules[i].columns = columns; })} />
              {r.effect === "editable_by" && <MultiPick label="Roles who may edit" value={r.roles} options={meta.holders} onChange={(roles) => update((d) => { d.cell_rules[i].roles = roles; })} />}
              {r.effect === "set_value" && <TextField size="small" label="Value to fill in" value={r.value == null ? "" : String(r.value)} onChange={(e) => update((d) => { d.cell_rules[i].value = e.target.value; })} />}
              {!locked && <IconButton aria-label="Delete rule" onClick={() => update((d) => { d.cell_rules.splice(i, 1); })}><Trash2 size={16} /></IconButton>}
            </div>
            <CondEditor value={r.when} onChange={(when) => update((d) => { d.cell_rules[i].when = when; })} columns={defn.columns} meta={meta} lookups={lookups} />
          </div>
        ))}
      </fieldset>
    </section>
  );
}

// ------------------------------------------------------------------ formulas
function FormulasStep({ defn, update, meta, id, locked }: { defn: Definition; update: (fn: (d: Definition) => void) => void; meta: Meta; id: string; locked: boolean }) {
  const [issues, setIssues] = useState<Issue[] | null>(null);
  const [focus, setFocus] = useState<string | null>(null);
  const formulas = defn.columns.map((c, i) => ({ c, i })).filter((x) => x.c.type === "formula" && !x.c.retired);
  const check = async () => {
    try { const r = await api.post(`/custom-tables/${id}/validate`, { definition: defn }); setIssues([...r.data.data.errors]); }
    catch (e) { setIssues([{ where: "Check", message: clean(e) }]); }
  };
  const insert = (text: string) => {
    if (!focus) return;
    update((d) => { const c = d.columns.find((x) => x.key === focus); if (c) c.formula = (c.formula || "") + text; });
  };
  const formulaIssues = (issues || []).filter((x) => x.where.startsWith("Formula"));
  return (
    <div className="pm-grid g-21">
      <section className="pm-card">
        <header className="pm-card-head">
          <div><h2>4 · Formulas</h2><p>Excel-like: refer to columns by header in square brackets. Formula cells are calculated automatically and are read-only.</p></div>
          <div className="pm-actions">
            {!locked && <Button startIcon={<Plus size={16} />} onClick={() => update((d) => { const c = newColumn(`Formula ${d.columns.length + 1}`); c.type = "formula"; c.formula = ""; d.columns.push(c); })}>Add formula column</Button>}
            <Button variant="contained" onClick={check}>Check formulas</Button>
          </div>
        </header>
        {issues && (formulaIssues.length || issues.some((x) => x.where === "Formulas"))
          ? <Alert severity="error" sx={{ mb: 1 }}><ul className="ct-issues">{issues.filter((x) => x.where.startsWith("Formula")).map((x, k) => <li key={k}><strong>{x.where}:</strong> {x.message}</li>)}</ul></Alert>
          : issues ? <Alert severity="success" sx={{ mb: 1 }}>All formulas are valid.</Alert> : null}
        {!formulas.length && <div className="pm-empty">No formula columns. Set a column's data type to Formula, or add one here.</div>}
        <div style={{ display: "grid", gap: 10 }}>
          {formulas.map(({ c, i }) => (
            <div key={c.key} className="ct-rule">
              <div className="ct-rule-row">
                <TextField size="small" label="Header" value={c.header} disabled={locked} onChange={(e) => update((d) => { d.columns[i].header = e.target.value; })} />
                <TextField select size="small" label="Result" value={c.result_type} disabled={locked} onChange={(e) => update((d) => { d.columns[i].result_type = e.target.value; })} sx={{ minWidth: 150 }}>
                  {meta.result_types.map((r) => <MenuItem key={r.value} value={r.value}>{r.label}</MenuItem>)}
                </TextField>
                <TextField size="small" type="number" label="Decimals" value={c.precision ?? ""} disabled={locked} sx={{ width: 100 }} onChange={(e) => update((d) => { d.columns[i].precision = num(e.target.value); })} />
              </div>
              <TextField fullWidth size="small" label="Formula" placeholder="[Approved Cost] - [Actual Expenditure]" value={c.formula || ""} disabled={locked}
                onFocus={() => setFocus(c.key)} slotProps={{ htmlInput: { className: "ct-formula" } }}
                onChange={(e) => update((d) => { d.columns[i].formula = e.target.value; })} />
            </div>
          ))}
        </div>
      </section>
      <section className="pm-card">
        <header className="pm-card-head"><div><h2>Insert</h2><p>Click a formula box, then a column or function.</p></div></header>
        <div className="ct-refs">{defn.columns.filter((c) => !c.retired && c.key !== focus).map((c) => <button key={c.key} type="button" className="ct-ref" disabled={!focus || locked} onClick={() => insert(`[${c.header}]`)}>[{c.header}]</button>)}</div>
        <table className="pm-table" style={{ marginTop: 12 }}>
          <tbody>{meta.functions.map((f) => <tr key={f.syntax}><td className="pm-code">{f.syntax}</td><td className="pm-small">{f.help}</td></tr>)}</tbody>
        </table>
        <p className="pm-small pm-muted">Operators: + − × (*) ÷ (/) ^ ( ) and &amp; to join text; comparisons = &lt;&gt; &lt; &gt; &lt;= &gt;=. 50% = 0.5. Date − Date gives days.</p>
      </section>
    </div>
  );
}

// ------------------------------------------------------------------ formatting & alerts
function FormatStep({ defn, update, meta, lookups }: { defn: Definition; update: (fn: (d: Definition) => void) => void; meta: Meta; lookups?: Lookups }) {
  const cols = defn.columns.filter((c) => !c.retired).map((c) => ({ value: c.key, label: c.header }));
  return (
    <>
      <section className="pm-card">
        <header className="pm-card-head">
          <div><h2>5 · Conditional formatting</h2><p>Colour cells or whole rows red / amber / green or a custom colour, by value, formula result, date, status or percentage.</p></div>
          <Button variant="contained" startIcon={<Plus size={16} />} onClick={() => update((d) => { d.formats.push({ id: newKey("f"), name: "", when: null, columns: [], color: "red", background: null, text: null, bold: false }); })}>Add colour rule</Button>
        </header>
        <div style={{ display: "grid", gap: 10 }}>
          {!defn.formats.length && <div className="pm-empty">No colour rules.</div>}
          {defn.formats.map((f: Format, i) => (
            <div className="ct-rule" key={f.id}>
              <div className="ct-rule-row">
                <TextField size="small" label="Name" value={f.name} onChange={(e) => update((d) => { d.formats[i].name = e.target.value; })} />
                <TextField select size="small" label="Colour" value={f.color} onChange={(e) => update((d) => { d.formats[i].color = e.target.value; })} sx={{ minWidth: 130 }}>
                  {meta.colors.map((c) => <MenuItem key={c.value} value={c.value}><span style={{ background: c.background, color: c.text, padding: "0 8px", borderRadius: 4 }}>{c.value}</span></MenuItem>)}
                  <MenuItem value="custom">custom</MenuItem>
                </TextField>
                {f.color === "custom" && <>
                  <TextField size="small" type="color" label="Fill" value={f.background || "#ffffff"} sx={{ width: 90 }} onChange={(e) => update((d) => { d.formats[i].background = e.target.value; })} />
                  <TextField size="small" type="color" label="Text" value={f.text || "#000000"} sx={{ width: 90 }} onChange={(e) => update((d) => { d.formats[i].text = e.target.value; })} />
                </>}
                <MultiPick label="Columns (none = whole row)" value={f.columns} options={cols} onChange={(columns) => update((d) => { d.formats[i].columns = columns; })} />
                <FormControlLabel control={<Checkbox size="small" checked={f.bold} onChange={(e) => update((d) => { d.formats[i].bold = e.target.checked; })} />} label="Bold" />
                <IconButton aria-label="Delete colour rule" onClick={() => update((d) => { d.formats.splice(i, 1); })}><Trash2 size={16} /></IconButton>
              </div>
              <CondEditor value={f.when} onChange={(when) => update((d) => { d.formats[i].when = when; })} columns={defn.columns} meta={meta} lookups={lookups} />
            </div>
          ))}
        </div>
      </section>
      <section className="pm-card">
        <header className="pm-card-head">
          <div><h2>Dashboard alerts</h2><p>Count rows with exceptions or delays; the counts appear on the table page and on the Home dashboard.</p></div>
          <Button variant="contained" startIcon={<Plus size={16} />} onClick={() => update((d) => { d.alerts.push({ id: newKey("a"), name: "", when: null, level: "red", message: "" }); })}>Add alert</Button>
        </header>
        <div style={{ display: "grid", gap: 10 }}>
          {!defn.alerts.length && <div className="pm-empty">No alerts. Pending approvals are counted automatically when submit / approve is enabled.</div>}
          {defn.alerts.map((a: AlertRule, i) => (
            <div className="ct-rule" key={a.id}>
              <div className="ct-rule-row">
                <TextField size="small" label="Alert name" value={a.name} onChange={(e) => update((d) => { d.alerts[i].name = e.target.value; })} />
                <TextField select size="small" label="Level" value={a.level} onChange={(e) => update((d) => { d.alerts[i].level = e.target.value; })} sx={{ minWidth: 110 }}>
                  <MenuItem value="red">Red</MenuItem><MenuItem value="amber">Amber</MenuItem><MenuItem value="info">Info</MenuItem>
                </TextField>
                <TextField size="small" label="Message" value={a.message} sx={{ minWidth: 280 }} onChange={(e) => update((d) => { d.alerts[i].message = e.target.value; })} />
                <IconButton aria-label="Delete alert" onClick={() => update((d) => { d.alerts.splice(i, 1); })}><Trash2 size={16} /></IconButton>
              </div>
              <CondEditor value={a.when} onChange={(when) => update((d) => { d.alerts[i].when = when; })} columns={defn.columns} meta={meta} lookups={lookups} />
            </div>
          ))}
        </div>
      </section>
      <section className="pm-card">
        <header className="pm-card-head"><div><h2>Default view</h2><p>How the table opens for users (they can change it on the page).</p></div></header>
        <div className="pm-actions">
          <TextField select size="small" label="Group rows by" value={defn.settings.group_by || ""} sx={{ minWidth: 200 }} onChange={(e) => update((d) => { d.settings.group_by = e.target.value || null; })}>
            <MenuItem value="">No grouping</MenuItem>{cols.map((c) => <MenuItem key={c.value} value={c.value}>{c.label}</MenuItem>)}
          </TextField>
          <TextField select size="small" label="Sort by" value={defn.settings.sort_by || ""} sx={{ minWidth: 200 }} onChange={(e) => update((d) => { d.settings.sort_by = e.target.value || null; })}>
            <MenuItem value="">Row number</MenuItem>{cols.map((c) => <MenuItem key={c.value} value={c.value}>{c.label}</MenuItem>)}
          </TextField>
          <TextField select size="small" label="Order" value={defn.settings.sort_dir} onChange={(e) => update((d) => { d.settings.sort_dir = e.target.value as "asc" | "desc"; })}>
            <MenuItem value="asc">Ascending</MenuItem><MenuItem value="desc">Descending</MenuItem>
          </TextField>
        </div>
      </section>
    </>
  );
}

// ------------------------------------------------------------------ permissions
function PermissionsStep({ detail, defn, update, meta, locked, onSaved, onError }: {
  detail: Detail; defn: Definition; update: (fn: (d: Definition) => void) => void; meta: Meta; locked: boolean;
  onSaved: (t: string) => void; onError: (t: string) => void;
}) {
  const [perms, setPerms] = useState<Record<string, string[]>>(detail.permissions || {});
  const toggle = (holder: string, right: string) => setPerms((p) => {
    const cur = new Set(p[holder] || []);
    if (cur.has(right)) cur.delete(right); else cur.add(right);
    if (right !== "view" && cur.size && !cur.has("view")) cur.add("view");
    if (right === "view" && !cur.has("view")) cur.clear();
    return { ...p, [holder]: meta.rights.map((r) => r.value).filter((r) => cur.has(r)) };
  });
  return (
    <>
      <section className="pm-card">
        <header className="pm-card-head"><div><h2>6 · Workflow</h2><p>With submit / approve, rows start as Draft, are submitted, then approved or returned. Approved rows are locked (except columns marked “Always” editable).</p></div></header>
        <FormControlLabel control={<Switch checked={defn.settings.workflow} disabled={locked} onChange={(e) => update((d) => { d.settings.workflow = e.target.checked; })} />} label="Enable submit / approve / reject" />
      </section>
      <section className="pm-card">
        <header className="pm-card-head">
          <div><h2>Who can do what</h2><p>Roles come from Users & Roles. Administrators always have every right. “Reporting Manager” applies to rows entered by their team (org chart); “Row creator” to a user's own rows. Changes apply at once.</p></div>
          {!locked && <Button variant="contained" onClick={async () => {
            try { const r = await api.put(`/custom-tables/${detail.id}/permissions`, { permissions: perms }); setPerms(r.data.data); onSaved(r.data.message); } catch (e) { onError(clean(e)); }
          }}>Save permissions</Button>}
        </header>
        <div className="pm-table-wrap">
          <table className="pm-table ct-perm">
            <thead><tr><th>Role</th>{meta.rights.map((r) => <th key={r.value}>{r.label}</th>)}</tr></thead>
            <tbody>
              {meta.holders.map((h) => (
                <tr key={h.value}>
                  <td>{h.label}{h.kind === "derived" && <span className="pm-pill blue" style={{ marginLeft: 6 }}>derived</span>}</td>
                  {meta.rights.map((r) => <td key={r.value}><Checkbox size="small" disabled={locked} checked={(perms[h.value] || []).includes(r.value)} onChange={() => toggle(h.value, r.value)} /></td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}

// ------------------------------------------------------------------ preview
function PreviewStep({ defn, id, lookups }: { defn: Definition; id: string; lookups?: Lookups }) {
  const cols = defn.columns.filter((c) => !c.retired && !c.hidden);
  const [rows, setRows] = useState<{ data: Record<string, unknown>; status: string }[]>([{ data: {}, status: "Draft" }, { data: {}, status: "Draft" }]);
  const [result, setResult] = useState<EvalRow[] | null>(null);
  const [err, setErr] = useState("");
  const run = async (next = rows) => {
    try { const r = await api.post(`/custom-tables/${id}/preview`, { definition: defn, rows: next }); setResult(r.data.data.rows); setErr(""); }
    catch (e) { setErr(clean(e)); }
  };
  useEffect(() => { run(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const setCell = (i: number, k: string, v: unknown) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, data: { ...r.data, [k]: v } } : r)));
  return (
    <section className="pm-card">
      <header className="pm-card-head">
        <div><h2>7 · Live preview</h2><p>Type sample values to see formulas, rules, mandatory checks and colours work exactly as users will see them. Nothing is saved.</p></div>
        <div className="pm-actions">
          <Button onClick={() => setRows((r) => [...r, { data: {}, status: "Draft" }])}>Add sample row</Button>
          <Button variant="contained" onClick={() => run()}>Refresh preview</Button>
        </div>
      </header>
      {err && <Alert severity="error">{err}</Alert>}
      <div className="ct-grid-wrap">
        <table className="ct-grid">
          <thead><tr><th>#</th>{defn.settings.workflow && <th>Status</th>}{cols.map((c) => <th key={c.key} style={{ minWidth: c.width }}>{c.header}{c.required ? " *" : ""}</th>)}</tr></thead>
          <tbody>
            {rows.map((r, i) => {
              const e = result?.[i];
              return (
                <Fragment key={i}>
                  <tr>
                    <td rowSpan={2}>{i + 1}</td>
                    {defn.settings.workflow && <td rowSpan={2}><select className="ct-edit" value={r.status} onChange={(ev) => setRows((rs) => rs.map((x, j) => (j === i ? { ...x, status: ev.target.value } : x)))}>
                      {["Draft", "Submitted", "Approved", "Rejected"].map((s) => <option key={s}>{s}</option>)}</select></td>}
                    {cols.map((c) => <td key={c.key}>{c.type === "formula" || c.type === "attachment" ? <span className="pm-muted pm-small">{c.type === "formula" ? "auto" : "files"}</span>
                      : <SampleInput c={c} value={r.data[c.key]} lookups={lookups} onChange={(v) => setCell(i, c.key, v)} onBlur={() => run()} />}</td>)}
                  </tr>
                  <tr>
                    {cols.map((c) => {
                      const st = e?.cell_styles[c.key] || e?.style;
                      const cell = e?.cells[c.key];
                      const issue = e?.issues[c.key];
                      return <td key={c.key} className={`${cell?.ro ? "ro" : ""} ${cell?.hidden ? "hidden-cell" : ""} ${issue ? "has-issue" : ""}`}
                        style={st ? { background: st.bg || undefined, color: st.fg || undefined, fontWeight: st.bold ? 700 : undefined } : undefined}
                        title={issue || (cell?.hidden ? "Hidden by a rule" : cell?.ro ? "Read-only" : "")}>
                        {e?.formula_errors[c.key] ? <span className="ct-err">{e.formula_errors[c.key]}</span> : cell?.hidden ? "" : display(c, e?.values[c.key], lookups)}
                        {issue && <div className="pm-small" style={{ color: "#b3261e" }}>{issue === "required" ? "mandatory" : issue}</div>}
                      </td>;
                    })}
                  </tr>
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="pm-small pm-muted">Upper line: what you type. Lower line: the result (calculated values, colours; striped = hidden by a rule; grey = read-only; red border = rule not met).</p>
    </section>
  );
}

function SampleInput({ c, value, onChange, onBlur, lookups }: { c: Column; value: unknown; onChange: (v: unknown) => void; onBlur: () => void; lookups?: Lookups }) {
  const v = value == null ? "" : String(value);
  if (c.type === "dropdown") return <select className="ct-edit" value={v} onChange={(e) => onChange(e.target.value)} onBlur={onBlur}><option value="" />{c.options.map((o) => <option key={o}>{o}</option>)}</select>;
  if (c.type === "yesno") return <select className="ct-edit" value={v} onChange={(e) => onChange(e.target.value)} onBlur={onBlur}><option value="" /><option>Yes</option><option>No</option></select>;
  if (["user", "project", "department"].includes(c.type) && lookups) return <select className="ct-edit" value={v} onChange={(e) => onChange(e.target.value)} onBlur={onBlur}><option value="" />{(lookups[c.type] || []).map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}</select>;
  const type = c.type === "date" ? "date" : c.type === "datetime" ? "datetime-local" : ["integer", "decimal", "currency", "percentage"].includes(c.type) ? "number" : "text";
  return <input className="ct-edit" type={type} value={v} onChange={(e) => onChange(e.target.value)} onBlur={onBlur} />;
}

// ------------------------------------------------------------------ publish
function PublishStep({ detail, validation, dirty, save, onPublished, onError }: {
  detail: Detail; validation: { errors: Issue[]; warnings: Issue[] }; dirty: boolean; save: (quiet?: boolean) => Promise<boolean>;
  onPublished: (t: string) => void; onError: (t: string) => void;
}) {
  const [reason, setReason] = useState("");
  const [confirm, setConfirm] = useState(false);
  const again = !!detail.current_version;
  const nothing = !detail.draft_version && !dirty;
  const changes = useMemo(() => {
    if (!detail.published || !detail.draft) return [];
    const old = new Map(detail.published.columns.map((c) => [c.key, c]));
    const out: string[] = [];
    for (const c of detail.draft.columns) {
      const o = old.get(c.key);
      if (!o) out.push(`New column “${c.header}”`);
      else {
        if (c.retired && !o.retired) out.push(`Column “${c.header}” retired (data kept)`);
        if (o.header !== c.header) out.push(`Renamed “${o.header}” → “${c.header}”`);
        if (o.type !== c.type) out.push(`“${c.header}” type changed`);
        if ((o.formula || "") !== (c.formula || "")) out.push(`Formula of “${c.header}” changed`);
      }
    }
    (["cell_rules", "formats", "alerts", "settings"] as const).forEach((k) => {
      if (JSON.stringify(detail.published![k]) !== JSON.stringify(detail.draft![k])) out.push(`${k.replace("_", " ")} changed`);
    });
    return out;
  }, [detail]);
  return (
    <section className="pm-card">
      <header className="pm-card-head"><div><h2>8 · Publish</h2><p>Publishing puts the table in the {detail.module} → {detail.group} menu for the roles given access.</p></div></header>
      {validation.errors.length > 0 && <Alert severity="error" sx={{ mb: 1 }}>Fix these before publishing:<ul className="ct-issues">{validation.errors.map((x, i) => <li key={i}><strong>{x.where}:</strong> {x.message}</li>)}</ul></Alert>}
      {validation.warnings.length > 0 && <Alert severity="warning" sx={{ mb: 1 }}><ul className="ct-issues">{validation.warnings.map((x, i) => <li key={i}><strong>{x.where}:</strong> {x.message}</li>)}</ul></Alert>}
      {nothing && <Alert severity="info">There are no unpublished changes.</Alert>}
      {again && !nothing && <>
        <Alert severity="warning" sx={{ mb: 1 }}>
          This table is published (v{detail.current_version}). Publishing creates version v{detail.draft_version}. Existing rows keep all their values; retired columns stay in the data and in exports.
          {changes.length > 0 && <ul className="ct-issues">{changes.map((c) => <li key={c}>{c}</li>)}</ul>}
        </Alert>
        <TextField fullWidth multiline minRows={2} label="Reason for the change (required)" value={reason} onChange={(e) => setReason(e.target.value)} sx={{ mb: 1 }} />
        <FormControlLabel control={<Checkbox checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />} label="I confirm a new version of this published table should be created" />
      </>}
      <div className="pm-actions" style={{ marginTop: 8 }}>
        <Button variant="contained" disabled={nothing || validation.errors.length > 0 || (again && (!confirm || reason.trim().length < 5))} onClick={async () => {
          if (dirty && !(await save(true))) return;
          try { const r = await api.post(`/custom-tables/${detail.id}/publish`, { reason, confirm }); onPublished(r.data.message); setReason(""); setConfirm(false); }
          catch (e) { onError(clean(e)); }
        }}>{again ? "Publish new version" : "Publish table"}</Button>
      </div>
      {detail.versions.length > 0 && <>
        <h3 className="pm-small" style={{ marginTop: 18 }}>Version history</h3>
        <table className="pm-table"><thead><tr><th>Version</th><th>Status</th><th>Reason</th><th>Published</th></tr></thead>
          <tbody>{detail.versions.map((v) => <tr key={v.version_no}><td>v{v.version_no}</td><td>{statusPill(v.status)}</td><td className="pm-pre">{v.reason}</td>
            <td className="pm-small">{v.published_at ? `${new Date(v.published_at).toLocaleString("en-IN")} · ${v.published_by || ""}` : "—"}</td></tr>)}</tbody></table>
      </>}
    </section>
  );
}
