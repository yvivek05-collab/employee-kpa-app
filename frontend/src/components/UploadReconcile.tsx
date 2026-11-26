import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Alert, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, ToggleButton, ToggleButtonGroup } from "@mui/material";
import { CheckCircle2, Download, History } from "lucide-react";
import { api, get, errorMessage } from "../api/client";
import { download } from "../api/download";

/** Upload check (2026-11-21, simplified at the user's request): the file is compared with the data already in the
 *  system. New records are added, rows with errors are left out (with the reason), and only where a value differs
 *  from the system does the user choose "Keep old" or "Use new". Two buttons: Cancel and Upload. */
export type ReconCell = { column: string; existing: string | null; uploaded: string | null; changed: boolean; issue: string | null; level: "error" | "conflict" | "warning" | "info" | null };
export type ReconRow = {
  row: number; key: string; label: string; kind: "New" | "Existing" | "Modified" | "Duplicate"; status: "OK" | "Warning" | "Conflict" | "Error";
  cells: ReconCell[]; messages: { level: string; text: string }[]; recommended: string; recommendation: string; values: Record<string, string>;
};
type Choice = "old" | "new";
export type Batch = {
  id: string; module: string; module_name: string; file_name: string; status: string; counts: Record<string, number>; uploaded_by: string; uploaded_at: string | null;
  applied_by: string | null; applied_at: string | null; result: Record<string, number> | null; context: { financial_year?: string; notes?: string[] };
  columns?: string[]; rows?: ReconRow[];
  decisions?: { row: number; action: string; values?: Record<string, string> | null; choices?: Record<string, Choice> | null }[] | null;
};

const show = (v: string | null) => (v == null ? "—" : v === "" ? "(blank)" : v);
const isError = (r: ReconRow) => r.status === "Error" || r.kind === "Duplicate";
/** Values in the system that differ from the file: the user keeps the old one or takes the new one. */
const diffs = (r: ReconRow) => r.cells.filter((c) => c.existing != null && c.changed && c.level !== "error");
const toChoose = (r: ReconRow) => r.kind === "Modified" && !isError(r) && diffs(r).length > 0;

/** The comparison is shown only when something must be decided or cannot be uploaded. */
export const needsReview = (b: Batch) => (b.rows || []).some((r) => toChoose(r) || isError(r));

/** Single click: nothing to compare (e.g. an empty library) → every new row is uploaded at once. */
export async function uploadDirect(b: Batch): Promise<string> {
  const rows = (b.rows || []).filter((r) => r.kind === "New" && !isError(r));
  if (!rows.length) {
    try { await api.post(`/performance/uploads/${b.id}/cancel`); } catch { /* stays in the history */ }
    return "Nothing to upload: the file is the same as the data in the system.";
  }
  const res = await api.post(`/performance/uploads/${b.id}/apply`, { decisions: rows.map((r) => ({ row: r.row, action: "accept" })) });
  return res.data.message;
}

/** Reasons counted, e.g. "Role: Not in Users & Roles: Site Engineer … — 12 row(s)". */
function reasons(rows: ReconRow[], levels: string[]) {
  const count = new Map<string, number>();
  rows.forEach((r) => {
    r.cells.filter((c) => c.issue && levels.includes(c.level || "")).forEach((c) => count.set(`${c.column}: ${c.issue}`, (count.get(`${c.column}: ${c.issue}`) || 0) + 1));
    r.messages.filter((m) => levels.includes(m.level)).forEach((m) => { const k = m.text.replace(/\d+/g, "…"); count.set(k, (count.get(k) || 0) + 1); });
  });
  return [...count.entries()].sort((a, b) => b[1] - a[1]);
}

export function UploadReconcileDialog({ batch, onClose, onApplied, readOnly }: { batch: Batch | null; onClose: () => void; onApplied?: (b: Batch, message: string) => void; readOnly?: boolean }) {
  const rows = batch?.rows || [];
  const [choices, setChoices] = useState<Record<number, Record<string, Choice>>>({});
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  const [last, setLast] = useState<string | null>(null);
  if (batch && batch.id !== last) {
    setLast(batch.id); setError("");
    setChoices(Object.fromEntries((batch.decisions || []).filter((d) => d.choices).map((d) => [d.row, d.choices!])));
  }
  const newRows = rows.filter((r) => r.kind === "New" && !isError(r));
  const changed = rows.filter(toChoose);
  const bad = rows.filter(isError);
  const pending = changed.reduce((n, r) => n + diffs(r).filter((c) => !choices[r.row]?.[c.column]).length, 0);
  const errorWhy = useMemo(() => reasons(bad, ["error"]), [bad]);
  const warnWhy = useMemo(() => reasons(rows.filter((r) => !isError(r)), ["warning", "conflict"]), [rows]);
  const setAll = (v: Choice) => setChoices(Object.fromEntries(changed.map((r) => [r.row, Object.fromEntries(diffs(r).map((c) => [c.column, v]))])));
  const pick = (r: ReconRow, col: string, v: Choice) => setChoices((c) => ({ ...c, [r.row]: { ...(c[r.row] || {}), [col]: v } }));
  const total = newRows.length + changed.length;
  const upload = async () => {
    if (!batch) return;
    setBusy(true); setError("");
    try {
      const decisions = [
        ...newRows.map((r) => ({ row: r.row, action: "accept" })),
        ...changed.map((r) => ({ row: r.row, action: "accept", choices: choices[r.row] })),
        ...bad.map((r) => ({ row: r.row, action: "skip" })),
      ];
      const res = await api.post(`/performance/uploads/${batch.id}/apply`, { decisions });
      onApplied?.(res.data.data, res.data.message);
    } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
  const cancel = async () => {
    if (batch && batch.status === "Previewed" && !readOnly) {
      try { await api.post(`/performance/uploads/${batch.id}/cancel`); } catch { /* stays in the history */ }
    }
    onClose();
  };
  return (
    <Dialog open={!!batch} onClose={() => !busy && cancel()} fullWidth maxWidth="lg">
      <DialogTitle>{batch?.module_name} upload · {batch?.file_name}</DialogTitle>
      <DialogContent>
        {batch && <>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 10 }}>
            <Chip color="success" label={`${newRows.length} new — will be added`} />
            {!!changed.length && <Chip color="info" label={`${changed.length} different from the system — choose below`} />}
            {!!bad.length && <Chip color="error" label={`${bad.length} with errors — not uploaded`} />}
            {!!rows.filter((r) => r.kind === "Existing").length && <Chip variant="outlined" label={`${rows.filter((r) => r.kind === "Existing").length} same as the system`} />}
          </div>
          {readOnly && <p className="muted" style={{ marginTop: 0 }}>Uploaded by {batch.uploaded_by}{batch.uploaded_at ? ` on ${new Date(batch.uploaded_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}` : ""} · {batch.status}{batch.result ? ` · ${batch.result.saved ?? 0} saved` : ""}
            {" · "}<Button size="small" startIcon={<Download size={14} />} onClick={() => download(`/performance/uploads/${batch.id}/report.xlsx`, `upload-check-${batch.file_name}.xlsx`).catch((e) => setError(errorMessage(e)))}>Download details</Button></p>}
          {!!errorWhy.length && <Alert severity="error" sx={{ mb: 1 }}><strong>Not uploaded:</strong>
            <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>{errorWhy.slice(0, 6).map(([k, n]) => <li key={k}>{k} — {n} row(s)</li>)}</ul></Alert>}
          {!!warnWhy.length && <details style={{ marginBottom: 8 }}><summary className="muted" style={{ cursor: "pointer" }}>Notes on uploaded rows ({warnWhy.reduce((a, [, n]) => a + n, 0)})</summary>
            <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>{warnWhy.slice(0, 10).map(([k, n]) => <li key={k} style={{ fontSize: 13 }}>{k} — {n} row(s)</li>)}</ul></details>}
          {!!changed.length && <>
            <div style={{ display: "flex", alignItems: "center", gap: 8, margin: "8px 0" }}>
              <strong>Different from the system</strong><span className="muted">— keep the old value or use the new one</span><span style={{ flex: 1 }} />
              {!readOnly && <><Button size="small" variant="outlined" onClick={() => setAll("new")}>Use all new</Button><Button size="small" variant="outlined" onClick={() => setAll("old")}>Keep all old</Button></>}
            </div>
            <div className="table-scroll" style={{ maxHeight: "48vh" }}><table className="preview-table">
              <thead><tr><th>Row</th><th>KPA</th><th>Column</th><th>Old (in the system)</th><th>New (in the file)</th></tr></thead>
              <tbody>{changed.flatMap((r) => diffs(r).map((c, i) => {
                const v = choices[r.row]?.[c.column];
                return (
                  <tr key={`${r.row}-${c.column}`}>
                    {i === 0 && <td rowSpan={diffs(r).length}>{r.row}</td>}
                    {i === 0 && <td rowSpan={diffs(r).length}><strong>{r.key}</strong><div className="muted" style={{ fontSize: 12 }}>{r.label}</div></td>}
                    <td>{c.column}</td>
                    <td colSpan={2}>
                      <ToggleButtonGroup size="small" exclusive color="primary" value={v ?? null} disabled={readOnly || busy} onChange={(_, val) => val && pick(r, c.column, val)} sx={{ width: "100%" }}>
                        <ToggleButton value="old" sx={{ flex: 1, textTransform: "none", justifyContent: "flex-start" }}>{show(c.existing)}</ToggleButton>
                        <ToggleButton value="new" sx={{ flex: 1, textTransform: "none", justifyContent: "flex-start" }}>{show(c.uploaded)}</ToggleButton>
                      </ToggleButtonGroup>
                    </td>
                  </tr>);
              }))}</tbody></table></div>
          </>}
          {error && <Alert severity="error" sx={{ mt: 1 }}>{error}</Alert>}
        </>}
      </DialogContent>
      <DialogActions>
        <Button onClick={cancel} disabled={busy}>{readOnly || batch?.status !== "Previewed" ? "Close" : "Cancel"}</Button>
        {!readOnly && batch?.status === "Previewed" && <Button variant="contained" disabled={busy || !total || pending > 0} onClick={upload}>
          {pending ? `Choose old or new for ${pending} value(s)` : `Upload ${total} KPA(s)`}</Button>}
      </DialogActions>
    </Dialog>
  );
}

/** Clear confirmation in the middle of the screen once an upload is saved (user request, 2026-11-21). */
export function UploadDone({ message, onClose }: { message: string | null; onClose: () => void }) {
  return (
    <Dialog open={!!message} onClose={onClose} maxWidth="xs" fullWidth>
      <DialogContent sx={{ textAlign: "center", pt: 4 }}>
        <CheckCircle2 size={56} color="#2e7d32" aria-hidden="true" />
        <h2 style={{ margin: "12px 0 6px" }}>Upload successful</h2>
        <p style={{ margin: 0 }}>{message}</p>
      </DialogContent>
      <DialogActions sx={{ justifyContent: "center", pb: 3 }}><Button variant="contained" onClick={onClose} autoFocus>OK</Button></DialogActions>
    </Dialog>
  );
}

/** Upload history of one module: who uploaded which file when, the counts and the result. */
export function UploadHistory({ module, title = "Upload history" }: { module: string; title?: string }) {
  const [open, setOpen] = useState(false), [detail, setDetail] = useState<Batch | null>(null), [error, setError] = useState("");
  const list = useQuery({ queryKey: ["upload-history", module], enabled: open, queryFn: () => get<Batch[]>("/performance/uploads", { module }) });
  const showBatch = async (id: string) => { try { setDetail(await get<Batch>(`/performance/uploads/${id}`)); } catch (e) { setError(errorMessage(e)); } };
  return (
    <>
      <Button startIcon={<History size={16} />} onClick={() => setOpen(true)}>{title}</Button>
      <Dialog open={open} onClose={() => setOpen(false)} fullWidth maxWidth="md">
        <DialogTitle>{title}</DialogTitle>
        <DialogContent>
          {error && <Alert severity="error">{error}</Alert>}
          {list.error ? <Alert severity="error">{errorMessage(list.error)}</Alert> : (
            <div className="table-scroll"><table className="preview-table">
              <thead><tr><th>Uploaded</th><th>By</th><th>File</th><th>Rows</th><th>Status</th><th>Saved</th><th /></tr></thead>
              <tbody>{(list.data || []).map((b) => (
                <tr key={b.id}>
                  <td>{b.uploaded_at ? new Date(b.uploaded_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "—"}</td>
                  <td>{b.uploaded_by}</td><td>{b.file_name}{b.context.financial_year ? <div className="muted" style={{ fontSize: 12 }}>{b.context.financial_year}</div> : null}</td>
                  <td>{b.counts.total || 0}</td>
                  <td><Chip size="small" label={b.status} color={b.status === "Applied" ? "success" : b.status === "Cancelled" ? "default" : "warning"} /></td>
                  <td>{b.result?.saved ?? "—"}</td>
                  <td><Button size="small" onClick={() => showBatch(b.id)}>Open</Button></td>
                </tr>))}
                {!list.isLoading && !(list.data || []).length && <tr><td colSpan={7} className="muted">No uploads yet.</td></tr>}
              </tbody></table></div>)}
        </DialogContent>
        <DialogActions><Button onClick={() => setOpen(false)}>Close</Button></DialogActions>
      </Dialog>
      <UploadReconcileDialog batch={detail} readOnly onClose={() => setDetail(null)} />
    </>
  );
}
