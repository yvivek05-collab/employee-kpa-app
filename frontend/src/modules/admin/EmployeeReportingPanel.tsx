import { useEffect, useState } from "react";
import { Alert, Autocomplete, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, TextField } from "@mui/material";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, get, errorMessage } from "../../api/client";

type Person = { id: string; name: string; employee_number: string } | null;
type Version = { structure_id: string; number: number; status: string; effective_from: string; in_chart: boolean; is_head: boolean; manager: Person; secondary_manager: Person; responsibilities: { id: string; text: string }[] } | null;
type Reporting = { published: Version; pending: Version; chart_members: NonNullable<Person>[]; pending_locked: boolean };

const who = (p: Person) => (p ? `${p.name} · ${p.employee_number}` : "None");

/**
 * Reporting officers 1 and 2 and Areas of Responsibility for one employee, as they are
 * in the published organisation chart, plus any change waiting for approval.
 * A change made here is a request: it is saved in the draft structure version and takes
 * effect when that version is approved and published (Organisation Structure).
 */
export function EmployeeReportingPanel({ employeeId }: { employeeId: string }) {
  const cache = useQueryClient();
  const query = useQuery({ queryKey: ["employee-reporting", employeeId], queryFn: () => get<Reporting>(`/performance/structures/reporting/${employeeId}`) });
  const [editing, setEditing] = useState(false), [manager, setManager] = useState<Person>(null), [second, setSecond] = useState<Person>(null);
  const [reason, setReason] = useState(""), [busy, setBusy] = useState(false), [error, setError] = useState(""), [notice, setNotice] = useState(""), [confirm, setConfirm] = useState(false);
  const data = query.data;
  const latest = data?.pending?.in_chart ? data.pending : data?.published;
  useEffect(() => { setManager(latest?.manager || null); setSecond(latest?.secondary_manager || null); }, [latest?.manager?.id, latest?.secondary_manager?.id, editing]);
  if (query.isLoading) return <div className="details"><CircularProgress size={20} /></div>;
  if (query.error) return <Alert severity="error" sx={{ mt: 2 }}>{errorMessage(query.error)}</Alert>;
  if (!data) return null;
  const options = data.chart_members;
  const unchanged = manager?.id === latest?.manager?.id && (second?.id || null) === (latest?.secondary_manager?.id || null);
  const save = async () => {
    setBusy(true); setError("");
    try {
      await api.put(`/performance/structures/reporting/${employeeId}`, { manager_id: manager?.id || null, secondary_manager_id: second?.id || null, reason: reason.trim() });
      setConfirm(false); setEditing(false); setReason("");
      setNotice("Change saved in the draft organisation structure. It takes effect after the version is submitted, approved and published in Organisation Structure.");
      await cache.invalidateQueries();
    } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
  const block = (title: string, v: Version) => v && (
    <div className="reporting-version">
      <strong>{title}</strong> <Chip size="small" label={`V${v.number} · ${v.status} · from ${v.effective_from}`} />
      {!v.in_chart ? <p className="muted">Not in this organisation chart.</p> : <dl className="reporting-grid">
        <dt>Reporting officer 1</dt><dd>{v.is_head ? "Head of the chart (no reporting officer)" : who(v.manager)}</dd>
        <dt>Reporting officer 2</dt><dd>{who(v.secondary_manager)}</dd>
        <dt>Areas of responsibility</dt><dd>{v.responsibilities.length ? <ul>{v.responsibilities.map(r => <li key={r.id}>{r.text}</li>)}</ul> : "None defined"}</dd>
      </dl>}
    </div>
  );
  return (
    <section className="details employee-reporting-panel">
      <h3>Reporting officers &amp; responsibilities</h3>
      {notice && <Alert severity="success" onClose={() => setNotice("")}>{notice}</Alert>}
      {!data.published && !data.pending && <Alert severity="info">No organisation chart yet. Build it in <Link to="/admin/structure">Organisation Structure</Link>.</Alert>}
      {block("In effect", data.published)}
      {data.pending && block(data.pending.status === "Draft" ? "Pending change (draft, not yet approved)" : `Pending change (${data.pending.status})`, data.pending)}
      {(data.published || data.pending) && !editing && <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 8 }}>
        <Button variant="outlined" disabled={data.pending_locked || latest?.is_head} onClick={() => { setEditing(true); setError(""); setNotice(""); }}>Change reporting officers</Button>
        <Button component={Link} to="/admin/structure">Edit responsibilities in Organisation Structure</Button>
      </div>}
      {data.pending_locked && <p className="muted">A structure version is awaiting approval. Approve and publish it, or return it to draft, before requesting another change.</p>}
      {editing && <div className="reporting-edit">
        {error && !confirm && <Alert severity="error">{error}</Alert>}
        <Autocomplete options={options} value={manager} isOptionEqualToValue={(a, b) => a.id === b.id} getOptionLabel={who} onChange={(_, v) => setManager(v)}
          getOptionDisabled={o => o.id === second?.id}
          renderInput={p => <TextField {...p} required label="Reporting officer 1 (primary)" helperText="Shown with a line above the employee in the chart." />} />
        <Autocomplete options={options} value={second} isOptionEqualToValue={(a, b) => a.id === b.id} getOptionLabel={who} onChange={(_, v) => setSecond(v)}
          getOptionDisabled={o => o.id === manager?.id}
          renderInput={p => <TextField {...p} label="Reporting officer 2 (optional)" helperText="Shown by name on the employee's chart card." />} />
        <TextField required label="Reason for change" value={reason} onChange={e => setReason(e.target.value)} inputProps={{ maxLength: 2000 }} helperText="At least 3 characters. Recorded in the audit trail." />
        <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
          <Button disabled={busy} onClick={() => setEditing(false)}>Cancel</Button>
          <Button variant="contained" disabled={busy || !manager || unchanged || reason.trim().length < 3} onClick={() => setConfirm(true)}>Request change</Button>
        </div>
      </div>}
      <Dialog open={confirm} onClose={() => !busy && setConfirm(false)} maxWidth="sm" fullWidth>
        <DialogTitle>Confirm reporting change</DialogTitle>
        <DialogContent>
          {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
          <p>Reporting officer 1: {who(latest?.manager || null)} → <strong>{who(manager)}</strong></p>
          <p>Reporting officer 2: {who(latest?.secondary_manager || null)} → <strong>{who(second)}</strong></p>
          <p className="muted">This is saved in the draft structure version{data.pending ? ` V${data.pending.number}` : " (created now as a copy of the published chart)"}. The published chart stays in effect until the version is approved and published.</p>
        </DialogContent>
        <DialogActions><Button disabled={busy} onClick={() => setConfirm(false)}>Cancel</Button><Button variant="contained" disabled={busy} onClick={save}>{busy ? "Saving…" : "Confirm"}</Button></DialogActions>
      </Dialog>
    </section>
  );
}
