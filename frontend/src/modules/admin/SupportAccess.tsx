import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, LinearProgress, TextField } from "@mui/material";
import { ShieldCheck, ShieldX } from "lucide-react";
import { api, get, errorMessage } from "../../api/client";

export type SupportRow = {
  id: string; company: string; super_admin: string; target_user: string; target_login: string | null; reason: string;
  consent_method: string; consent_reference: string | null; consent_by: string | null; status: string; decision_remarks: string | null;
  requested_at: string; decided_at: string | null; valid_until: string | null; started_at: string | null; ended_at: string | null;
};
export const supportColor = (s: string) => (s === "Requested" ? "warning" : s === "Approved" || s === "Active" ? "success" : s === "Denied" ? "error" : "default") as "warning" | "success" | "error" | "default";
export const when = (v: string | null) => (v ? new Date(v).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "—");

/** Company Admin: approve or deny the platform Super Admin's requests to sign in as a user. */
export function SupportAccess() {
  const cache = useQueryClient();
  const query = useQuery({ queryKey: ["support-requests"], queryFn: () => get<SupportRow[]>("/support-requests") });
  const [deciding, setDeciding] = useState<{ row: SupportRow; approve: boolean } | null>(null), [remarks, setRemarks] = useState("");
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [notice, setNotice] = useState("");
  const decide = async () => {
    if (!deciding) return;
    setBusy(true); setError("");
    try {
      await api.post(`/support-requests/${deciding.row.id}/decision`, { approve: deciding.approve, remarks: remarks.trim() });
      setNotice(deciding.approve ? "Approved. The platform administrator can start the session within 24 hours; it lasts at most 60 minutes." : "Request denied.");
      setDeciding(null); setRemarks("");
      await cache.invalidateQueries({ queryKey: ["support-requests"] });
    } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
  const rows = query.data || [];
  return <>
    <div className="page-heading"><div><span className="eyebrow">ADMIN</span><h1>Support Access</h1>
      <p className="muted">The platform administrator (SutradharPM) can sign in as one of your users only after you approve it here. Every action in a support session is written to your audit log, with its start and end times.</p></div></div>
    {notice && <Alert severity="success" onClose={() => setNotice("")} sx={{ mb: 2 }}>{notice}</Alert>}
    {query.error && <Alert severity="error">{errorMessage(query.error)}</Alert>}
    {query.isLoading && <LinearProgress />}
    <section className="content-card">
      <div className="table-scroll"><table className="preview-table"><thead><tr>
        <th>Requested</th><th>By</th><th>Sign in as</th><th>Reason</th><th>Status</th><th>Session</th><th>Action</th>
      </tr></thead><tbody>
        {rows.map((r) => <tr key={r.id}>
          <td>{when(r.requested_at)}</td><td>{r.super_admin}</td><td>{r.target_user}<br /><small className="muted">{r.target_login}</small></td>
          <td style={{ maxWidth: 320 }}>{r.reason}{r.consent_method === "attested" && <><br /><small className="muted">Consent recorded outside the app: {r.consent_reference}</small></>}</td>
          <td><Chip size="small" color={supportColor(r.status)} label={r.status} />{r.decision_remarks && <><br /><small className="muted">{r.decision_remarks}</small></>}</td>
          <td><small>{r.started_at ? `${when(r.started_at)} → ${when(r.ended_at)}` : r.valid_until && r.status === "Approved" ? `Can start until ${when(r.valid_until)}` : "—"}</small></td>
          <td style={{ whiteSpace: "nowrap" }}>{r.status === "Requested" && <>
            <Button size="small" color="success" startIcon={<ShieldCheck size={15} />} onClick={() => { setDeciding({ row: r, approve: true }); setError(""); }}>Approve</Button>
            <Button size="small" color="error" startIcon={<ShieldX size={15} />} onClick={() => { setDeciding({ row: r, approve: false }); setError(""); }}>Deny</Button></>}</td>
        </tr>)}
      </tbody></table></div>
      {!query.isLoading && !rows.length && <p className="muted">No support access requests.</p>}
    </section>
    <Dialog open={!!deciding} onClose={() => !busy && setDeciding(null)} fullWidth maxWidth="sm">
      <DialogTitle>{deciding?.approve ? "Approve support access?" : "Deny support access?"}</DialogTitle>
      <DialogContent>
        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
        <p>{deciding?.row.super_admin} asks to sign in as <strong>{deciding?.row.target_user}</strong>.</p>
        <p className="muted">Reason: {deciding?.row.reason}</p>
        {deciding?.approve && <Alert severity="info" sx={{ mb: 2 }}>The session can be started within 24 hours and lasts at most 60 minutes. A red banner is shown during the session and every action is logged.</Alert>}
        <TextField fullWidth multiline minRows={2} label={deciding?.approve ? "Remarks (optional)" : "Reason for denying (required)"} value={remarks} onChange={(e) => setRemarks(e.target.value)} />
      </DialogContent>
      <DialogActions><Button disabled={busy} onClick={() => setDeciding(null)}>Cancel</Button>
        <Button variant="contained" color={deciding?.approve ? "success" : "error"} disabled={busy || (!deciding?.approve && remarks.trim().length < 3)} onClick={decide}>{deciding?.approve ? "Approve" : "Deny"}</Button></DialogActions>
    </Dialog>
  </>;
}

/** Audit Log page: is this company's log intact? */
export function AuditIntegrity() {
  const query = useQuery({ queryKey: ["audit-integrity"], queryFn: () => get<{ ok: boolean; checked: number; unsealed?: number; problem?: string; at_seq?: number; head?: string }>("/audit-logs/integrity") });
  const d = query.data;
  if (!d) return null;
  return <Alert severity={d.ok ? "success" : "error"} sx={{ mb: 2 }}>
    {d.ok
      ? <>Audit log intact: {d.checked} sealed entries verified{d.unsealed ? `, ${d.unsealed} recent entries are sealed within 15 minutes` : ""}. Entries cannot be edited or deleted.</>
      : <>Audit log integrity problem{d.at_seq ? ` at entry ${d.at_seq}` : ""}: {d.problem} Contact the platform administrator.</>}
  </Alert>;
}
