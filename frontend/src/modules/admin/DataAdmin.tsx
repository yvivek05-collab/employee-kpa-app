import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Button,
  Checkbox,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  TextField,
} from "@mui/material";
import { Download, Trash2 } from "lucide-react";
import { api, get, errorMessage } from "../../api/client";
import { download } from "../../api/download";
import type { Page, RecordRow } from "../../types";

const dateField = { inputLabel: { shrink: true } };

function size(bytes: number) {
  if (bytes >= 1024 * 1024) return (bytes / 1024 / 1024).toFixed(1) + " MB";
  if (bytes >= 1024) return Math.round(bytes / 1024) + " KB";
  return bytes + " B";
}

/** Audit Log → download as Excel. The log itself can never be deleted. */
export function AuditDownload() {
  const [from, setFrom] = useState(""),
    [to, setTo] = useState(""),
    [action, setAction] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  return (
    <div className="content-card" style={{ marginBottom: 16 }}>
      <h2 style={{ marginTop: 0 }}>Download audit log</h2>
      <p className="muted" style={{ marginTop: 0 }}>
        Excel workbook of the audit trail. Leave the dates empty for everything.
        The audit log cannot be deleted; each download is itself recorded.
      </p>
      {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
      <div className="enterprise-filters">
        <TextField label="From" type="date" value={from} onChange={(e) => setFrom(e.target.value)} slotProps={dateField} />
        <TextField label="To" type="date" value={to} onChange={(e) => setTo(e.target.value)} slotProps={dateField} />
        <TextField label="Action contains (optional)" value={action} onChange={(e) => setAction(e.target.value)} placeholder="e.g. login, evidence, kpa" />
        <Button
          variant="contained"
          startIcon={<Download size={18} />}
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            setError("");
            try {
              const query = new URLSearchParams();
              if (from) query.set("date_from", from);
              if (to) query.set("date_to", to);
              if (action.trim()) query.set("action", action.trim());
              await download(
                "/audit-logs/export?" + query.toString(),
                `audit-log${from ? "-" + from : ""}${to ? "-to-" + to : ""}.xlsx`,
              );
            } catch (e) {
              setError(errorMessage(e));
            } finally {
              setBusy(false);
            }
          }}
        >
          {busy ? "Preparing…" : "Download Excel"}
        </Button>
      </div>
    </div>
  );
}

type Evidence = Page<RecordRow> & { bytes: number };

/** Admin → Evidence Files: find stored evidence, download it, or delete files permanently. */
export function EvidenceFiles() {
  const cache = useQueryClient();
  const [from, setFrom] = useState(""),
    [to, setTo] = useState(""),
    [search, setSearch] = useState(""),
    [showDeleted, setShowDeleted] = useState(false),
    [page, setPage] = useState(1),
    [selected, setSelected] = useState<Set<string>>(new Set()),
    [confirm, setConfirm] = useState<null | { ids?: string[]; count: number; bytes: number }>(null),
    [busy, setBusy] = useState(false),
    [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const pageSize = 50;
  const params = {
    date_from: from || undefined,
    date_to: to || undefined,
    search: search || undefined,
    include_deleted: showDeleted || undefined,
    page,
    page_size: pageSize,
  };
  const { data, error, isFetching } = useQuery({
    queryKey: ["evidence-admin", params],
    queryFn: () => get<Evidence>("/performance/workflow/evidence-admin", params),
  });
  const rows = data?.items || [];
  const live = rows.filter((r) => r.file_kept);
  const chosen = live.filter((r) => selected.has(r.id));
  const reset = () => {
    setPage(1);
    setSelected(new Set());
  };
  const remove = async () => {
    if (!confirm) return;
    setBusy(true);
    setNotice(null);
    try {
      const result = await api.post("/performance/workflow/evidence-admin/delete", confirm.ids
        ? { ids: confirm.ids }
        : { date_from: from, date_to: to, search: search || null });
      const done = result.data.data as { deleted: number; bytes_freed: number };
      setNotice({ ok: true, text: `${done.deleted} evidence file(s) deleted permanently (${size(done.bytes_freed)} freed). Each deletion is in the Audit Log.` });
      setConfirm(null);
      setSelected(new Set());
      await cache.invalidateQueries({ queryKey: ["evidence-admin"] });
    } catch (e) {
      setNotice({ ok: false, text: errorMessage(e) });
    } finally {
      setBusy(false);
    }
  };
  const pages = Math.max(1, Math.ceil((data?.total || 0) / pageSize));
  return (
    <>
      <div className="content-card">
        <h2 style={{ marginTop: 0 }}>Evidence Files</h2>
        <p className="muted" style={{ marginTop: 0 }}>
          All evidence uploaded by employees. Download any file, or delete files
          permanently to free space. The evidence entry stays on the monthly
          record marked “File deleted”, and every deletion is recorded in the
          Audit Log. Deleted files cannot be recovered.
        </p>
        {error && <Alert severity="error" sx={{ mb: 2 }}>{errorMessage(error)}</Alert>}
        {notice && <Alert severity={notice.ok ? "success" : "error"} sx={{ mb: 2 }}>{notice.text}</Alert>}
        <div className="enterprise-filters">
          <TextField label="Uploaded from" type="date" value={from} onChange={(e) => { setFrom(e.target.value); reset(); }} slotProps={dateField} />
          <TextField label="Uploaded to" type="date" value={to} onChange={(e) => { setTo(e.target.value); reset(); }} slotProps={dateField} />
          <TextField label="Search employee, KPA or file" value={search} onChange={(e) => { setSearch(e.target.value); reset(); }} />
          <FormControlLabel
            control={<Checkbox checked={showDeleted} onChange={(e) => { setShowDeleted(e.target.checked); reset(); }} />}
            label="Show deleted"
          />
        </div>
        <p style={{ margin: "8px 0" }}>
          <strong>{data?.total ?? 0}</strong> evidence entr{(data?.total ?? 0) === 1 ? "y" : "ies"} ·{" "}
          <strong>{size(data?.bytes || 0)}</strong> stored{isFetching ? " · loading…" : ""}
        </p>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
          <Button
            color="error"
            variant="contained"
            startIcon={<Trash2 size={18} />}
            disabled={busy || !chosen.length}
            onClick={() => setConfirm({ ids: chosen.map((r) => r.id), count: chosen.length, bytes: chosen.reduce((s, r) => s + Number(r.size || 0), 0) })}
          >
            Delete selected ({chosen.length})
          </Button>
          <Button
            color="error"
            variant="outlined"
            startIcon={<Trash2 size={18} />}
            disabled={busy || !from || !to || !(data?.bytes)}
            title={!from || !to ? "Set both upload dates to delete a whole range" : undefined}
            onClick={() => setConfirm({ count: data?.total || 0, bytes: data?.bytes || 0 })}
          >
            Delete all in date range
          </Button>
        </div>
        <div style={{ overflowX: "auto" }}>
          <table className="preview-table" style={{ width: "100%" }}>
            <thead>
              <tr>
                <th>
                  <Checkbox
                    size="small"
                    aria-label="Select all on this page"
                    checked={!!live.length && chosen.length === live.length}
                    indeterminate={!!chosen.length && chosen.length < live.length}
                    onChange={(e) => setSelected(e.target.checked ? new Set(live.map((r) => r.id)) : new Set())}
                  />
                </th>
                <th>Employee</th>
                <th>KPA</th>
                <th>Month</th>
                <th>File</th>
                <th>Size</th>
                <th>Uploaded</th>
                <th>Status</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td>
                    <Checkbox
                      size="small"
                      disabled={!r.file_kept}
                      checked={selected.has(r.id)}
                      onChange={(e) => {
                        const next = new Set(selected);
                        if (e.target.checked) next.add(r.id);
                        else next.delete(r.id);
                        setSelected(next);
                      }}
                    />
                  </td>
                  <td>{String(r.employee_name || "")}<br /><span className="muted">{String(r.employee_number || "")}</span></td>
                  <td>{String(r.kpa_name || "")}<br /><span className="muted">{String(r.kpa_code || "")}</span></td>
                  <td>{String(r.month || "")}</td>
                  <td>{String(r.file_name)}</td>
                  <td>{size(Number(r.size || 0))}</td>
                  <td>{new Date(String(r.uploaded_at)).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}</td>
                  <td>{String(r.status)}</td>
                  <td>
                    {!!r.file_kept && (
                      <Button
                        size="small"
                        startIcon={<Download size={16} />}
                        onClick={() =>
                          download(`/performance/workflow/evidence/${r.id}/download`, String(r.file_name)).catch((e) =>
                            setNotice({ ok: false, text: errorMessage(e) }),
                          )
                        }
                      >
                        Download
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
              {!rows.length && (
                <tr>
                  <td colSpan={9} className="muted">No evidence files match.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        {pages > 1 && (
          <div style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 12 }}>
            <Button disabled={page <= 1} onClick={() => { setPage(page - 1); setSelected(new Set()); }}>Previous</Button>
            <span>Page {page} of {pages}</span>
            <Button disabled={page >= pages} onClick={() => { setPage(page + 1); setSelected(new Set()); }}>Next</Button>
          </div>
        )}
      </div>
      <Dialog open={!!confirm} onClose={() => !busy && setConfirm(null)}>
        <DialogTitle>Delete evidence files permanently?</DialogTitle>
        <DialogContent>
          {confirm?.ids
            ? `${confirm.count} selected file(s), ${size(confirm.bytes)}, will be erased.`
            : `All ${confirm?.count} evidence file(s) uploaded from ${from} to ${to}${search ? ` matching “${search}”` : ""}, ${size(confirm?.bytes || 0)}, will be erased.`}{" "}
          This cannot be undone. The monthly records will show “File deleted”, and
          the deletion is recorded in the Audit Log.
          {notice && !notice.ok && <Alert severity="error" sx={{ mt: 2 }}>{notice.text}</Alert>}
        </DialogContent>
        <DialogActions>
          <Button disabled={busy} onClick={() => setConfirm(null)}>Cancel</Button>
          <Button color="error" variant="contained" disabled={busy} onClick={remove}>
            {busy ? "Deleting…" : "Delete permanently"}
          </Button>
        </DialogActions>
      </Dialog>
    </>
  );
}
