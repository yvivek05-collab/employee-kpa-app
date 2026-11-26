import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Button,
  Chip,
  CircularProgress,
  TextField,
  IconButton,
  Tooltip,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
} from "@mui/material";
import { Save, Paperclip, Eye, X } from "lucide-react";
import { api, errorMessage } from "../../api/client";
import { Heading } from "./EnterprisePage";
import { useKpaData, sheetTarget, displayStatus, workflow } from "./KpaData";
import { EvidenceDialog } from "./EvidenceDialog";
import type { RecordRow } from "../../types";
export function KpaUpdate() {
  const data = useKpaData(),
    cache = useQueryClient();
  const [editing, setEditing] = useState<{ plan: RecordRow; row?: RecordRow } | null>(null),
    [actual, setActual] = useState(""),
    [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [busy, setBusy] = useState(false),
    [evidence, setEvidence] = useState<{
      row: RecordRow;
      upload: boolean;
    } | null>(null);
  useEffect(() => {
    if (
      data.periods.length &&
      !data.periods.some((p) => p.id === data.reporting.periodId)
    ) {
      const now = new Date();
      const current = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
      data.reporting.setPeriodId(
        data.periods.find((p) => String(p.start_date).startsWith(current))
          ?.id || data.periods[0].id,
      );
    }
  }, [data.reporting.periodId, data.periods.map((p) => p.id).join(",")]);
  const period = data.periods.find((p) => p.id === data.reporting.periodId),
    month = String(period?.start_date || "").slice(0, 7);
  const monthly = data.rows.map((plan) => ({
    plan,
    row: data.records.get(`${plan.id}:${month}`),
  }));
  const writable = (row?: RecordRow) =>
    !!row &&
    (typeof row.can_edit_actual === "boolean"
      ? row.can_edit_actual
      : data.auth.can("performance.manage", true));
  // Read the count from the refreshed list so it updates after an upload.
  const popupEvidence = editing
    ? Number(data.records.get(`${editing.plan.id}:${month}`)?.evidence_count || 0)
    : 0;
  const openEditor = (plan: RecordRow, row?: RecordRow) => {
    setEditing({ plan, row });
    setActual(String(row?.actual ?? ""));
    setError("");
    setNotice("");
  };
  const save = async (draft: boolean) => {
    if (!editing?.row) return;
    const { plan } = editing;
    const row = data.records.get(`${plan.id}:${month}`) || editing.row;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      if (!actual.trim()) throw new Error("Enter the monthly actual before saving.");
      if (!draft && plan.evidence_required && Number(row?.valid_evidence_count ?? row?.evidence_count) < 1) {
        throw new Error("Upload at least one valid evidence file before saving.");
      }
      const payload = {
          plan_id: row!.plan_id,
          period_id: row!.period_id,
          value: actual.trim(),
          version: row!.version,
          remarks: row!.remarks,
          variance_reason: row!.variance_reason,
          calculation_details: row!.calculation_details,
          reason: draft ? "Monthly actual saved as draft" : "Monthly actual and evidence saved",
      };
      if (draft) await api.post("/performance/actuals", payload);
      else await api.post(workflow + "/monthly/save", { rows: [payload] });
      setEditing(null);
      setNotice(draft ? "Draft saved." : "KPA update saved successfully.");
    } catch (e) {
      setError(
        e instanceof Error && !("isAxiosError" in e)
          ? e.message
          : errorMessage(e),
      );
    } finally {
      await cache.invalidateQueries({ queryKey: ["kpa-monthly"] });
      setBusy(false);
    }
  };
  return (
    <>
      <Heading title="KPA Update" description="Monthly KPA Update & Evidence" />
      <div className="content-card">
        {period && (
          <p className="muted">
            Double-click a KPA to enter its actual and attach evidence. Employee
            edits close on the fifth day after month-end.
          </p>
        )}
        {(error || data.error) && (
          <Alert severity="error">{error || errorMessage(data.error)}</Alert>
        )}
        {notice && <Alert severity="success">{notice}</Alert>}
        {(
          <div className="kpa-table-scroll">
            <table className="monthly-kpa-table">
              <thead>
                <tr>
                  {[
                    "Sl. No.",
                    "Key Performance Area",
                    "UoM",
                    "Monthly Target",
                    "Monthly Actual",
                    "Evidence",
                    "Update Status",
                  ].map((label) => (
                    <th key={label}>{label}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {!data.rows.length && <tr><td colSpan={7} style={{padding:24,textAlign:'left'}}>{data.loading ? <CircularProgress size={22} aria-label="Loading assigned KPAs"/> : data.error ? 'Unable to load KPAs. Please retry.' : 'No KPAs assigned yet. Your assigned KPAs will appear here automatically.'}</td></tr>}
                {monthly.map(({ plan, row }, index) => (
                  <tr key={plan.id}>
                    <td>{index + 1}</td>
                    <th
                      className="kpa-edit-trigger"
                      title={`Double-click to update ${String(plan.kpa_name || plan.kpa_description)}`}
                      tabIndex={0}
                      role="button"
                      aria-label={`Edit monthly actual and evidence for ${plan.kpa_code}`}
                      onDoubleClick={() => openEditor(plan, row)}
                      onKeyDown={(event) => {
                        if (event.key === "Enter" || event.key === " ") {
                          event.preventDefault();
                          openEditor(plan, row);
                        }
                      }}
                    >
                      <strong>
                        {String(plan.kpa_name || plan.kpa_description)}
                      </strong>
                      <small>
                        {String(plan.kpa_code)} · {String(plan.role_name)}
                        {plan.project_name ? ` · ${plan.project_name}` : ""}
                      </small>
                    </th>
                    <td>{String(plan.unit_name)}</td>
                    <td className="numeric">
                      {row?.target == null ? (sheetTarget(plan, month) ?? "—") : String(row.target)}
                    </td>
                    <td>{row?.actual == null ? "—" : String(row.actual)}</td>
                    <td>
                      <div className="kpa-evidence-actions">
                        <Chip
                          size="small"
                          variant="outlined"
                          color={plan.evidence_required ? "warning" : "default"}
                          label={plan.evidence_required ? "Required" : "Optional"}
                        />
                        <Tooltip
                          title={
                            row
                              ? (plan.evidence_required ? "Attach evidence (required)" : "Attach evidence (optional)")
                              : "Set a monthly target before attaching evidence"
                          }
                        >
                          <span>
                            <IconButton
                              size="small"
                              aria-label={`Attach evidence for ${plan.kpa_code}`}
                              disabled={busy || !writable(row)}
                              onClick={() =>
                                row && setEvidence({ row, upload: true })
                              }
                            >
                              <Paperclip size={18} />
                            </IconButton>
                          </span>
                        </Tooltip>
                        <Tooltip title="View evidence">
                          <span>
                            <IconButton
                              size="small"
                              aria-label={`View evidence for ${plan.kpa_code}`}
                              disabled={busy || !row || !Number(row.evidence_count)}
                              onClick={() =>
                                row && setEvidence({ row, upload: false })
                              }
                            >
                              <Eye size={18} />
                            </IconButton>
                          </span>
                        </Tooltip>
                      </div>
                    </td>
                    <td>
                      <Chip
                        size="small"
                        color={row?.actual != null ? "success" : "default"}
                        title={String(row?.status || "Target not set")}
                        label={
                          displayStatus(row) === "Completed"
                            ? "Saved"
                            : displayStatus(row)
                        }
                        onClick={() => openEditor(plan, row)}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      <Dialog open={!!editing} onClose={() => !busy && setEditing(null)} fullWidth maxWidth="sm">
        <DialogTitle className="kpa-edit-dialog-title">
          <span>Update KPA · {String(editing?.plan.kpa_code || "")}</span>
          <IconButton aria-label="Close KPA popup" onClick={() => setEditing(null)} disabled={busy}><X size={20} /></IconButton>
        </DialogTitle>
        <DialogContent>
          <strong>{String(editing?.plan.kpa_name || editing?.plan.kpa_description || "")}</strong>
          <p className="muted">Monthly target: {editing?.row?.target == null ? "—" : String(editing.row.target)} · {String(editing?.plan.unit_name || "")}</p>
          <TextField
            fullWidth
            label="Monthly Actual"
            value={actual}
            onChange={(event) => setActual(event.target.value)}
            disabled={busy || !writable(editing?.row)}
            inputProps={{ inputMode: ["Number", "Percentage", "Money", "Days"].includes(String(editing?.plan.value_type)) ? "decimal" : "text" }}
          />
          <div className="kpa-popup-evidence">
            {/* One button: the evidence window uploads, lists, previews and removes files. */}
            <Button startIcon={<Paperclip size={17} />} disabled={busy || !editing?.row || (!writable(editing.row) && !popupEvidence)} onClick={() => editing?.row && setEvidence({ row: editing.row, upload: writable(editing.row) })}>
              Evidence ({popupEvidence}) · {editing?.plan.evidence_required ? "required" : "optional"}
            </Button>
          </div>
          {error && <Alert severity="error" sx={{ mt: 2 }}>{error}</Alert>}
          {!editing?.row && <Alert severity="info" sx={{ mt: 2 }}>A monthly target must be set before you can save an actual.</Alert>}
          {editing?.row && !writable(editing.row) && <Alert severity="info" sx={{ mt: 2 }}>This reporting month is closed for editing.</Alert>}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => save(true)} disabled={busy || !writable(editing?.row)}>{busy ? "Saving…" : "Save as Draft"}</Button>
          <Button variant="contained" startIcon={<Save size={16} />} onClick={() => save(false)} disabled={busy || !writable(editing?.row)}>{busy ? "Saving…" : "Save"}</Button>
        </DialogActions>
      </Dialog>
      {evidence && (
        <EvidenceDialog
          row={evidence.row}
          upload={evidence.upload}
          autoPreview={!evidence.upload}
          onChanged={() => { void cache.invalidateQueries({ queryKey: ["kpa-monthly"] }); }}
          onClose={() => setEvidence(null)}
        />
      )}
    </>
  );
}
