import { Fragment, useState } from "react";
import {
  Alert,
  Button,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  IconButton,
  Tooltip,
} from "@mui/material";
import { Download, Eye } from "lucide-react";
import "./org-extras.css";
import { Heading } from "./EnterprisePage";
import { useKpaData, workflow, monthName, sheetTarget } from "./KpaData";
import { reportingMonthLabel } from "../../context/financialYears";
import { EvidenceDialog } from "./EvidenceDialog";
import { download } from "../../api/download";
import { errorMessage } from "../../api/client";
import type { RecordRow } from "../../types";
export function AnnualKpa() {
  const data = useKpaData();
  const [evidence, setEvidence] = useState<RecordRow | null>(null),
    [kpaEvidence, setKpaEvidence] = useState<{ plan: RecordRow; rows: RecordRow[] } | null>(null),
    [error, setError] = useState("");
  const start = data.cycle?.start_date;
  const months = Array.from({ length: 12 }, (_, index) => {
    if (!start) return "";
    const date = new Date(String(start) + "T00:00:00");
    date.setMonth(date.getMonth() + index);
    return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-01`;
  });
  return (
    <>
      <Heading
        title="Key Performance Area – Annual Performance Matrix"
        description="Read-only annual KPA overview. Update monthly achievements and evidence through KPA Update."
        actions={
          <Button
            startIcon={<Download size={16} />}
            disabled={!data.chosen || !start}
            onClick={async () => {
              try {
                await download(
                  `${workflow}/annual-matrix/export?${new URLSearchParams({ cycle_id: data.reporting.cycleId, employee_id: data.chosen })}`,
                  "annual-kpa-matrix.xlsx",
                );
              } catch (e) {
                setError(errorMessage(e));
              }
            }}
          >
            Export to Excel
          </Button>
        }
      />
      <div className="content-card">
        {(error || data.error) && (
          <Alert severity="error">{error || errorMessage(data.error)}</Alert>
        )}
        {(
          <div className="annual-kpa-scroll">
            <table className="annual-kpa-table">
              <thead>
                <tr>
                  <th rowSpan={2} className="freeze-kpa">
                    Key Performance Area
                  </th>
                  <th rowSpan={2} className="freeze-uom">
                    UoM
                  </th>
                  <th rowSpan={2} className="annual-kpa-evidence-head">
                    Evidence
                  </th>
                  {months.map((date, index) => (
                    <th key={date || index} colSpan={3}>
                      {date ? monthName(date) : "—"}
                    </th>
                  ))}
                </tr>
                <tr>
                  {months.map((date, index) => (
                    <Fragment key={date || index}>
                      <th>Target</th>
                      <th>Actual</th>
                      <th>Evidence</th>
                    </Fragment>
                  ))}
                </tr>
              </thead>
              <tbody>
                {!data.rows.length && <tr><td colSpan={39} style={{padding:24,textAlign:'left'}}>{data.loading ? <CircularProgress size={22} aria-label="Loading assigned KPAs"/> : data.error ? 'Unable to load KPAs. Please retry.' : 'No KPAs assigned yet. Your assigned KPAs will appear here automatically.'}</td></tr>}
                {data.rows.map((plan) => (
                  <tr key={plan.id}>
                    <th
                      className="freeze-kpa"
                      title={String(plan.kpa_name || plan.kpa_description)}
                    >
                      <strong>
                        {String(plan.kpa_name || plan.kpa_description)}
                      </strong>
                      <small>
                        {String(plan.kpa_code)} · {String(plan.role_name)}
                        {plan.project_name ? ` · ${plan.project_name}` : ""}
                      </small>
                    </th>
                    <td className="freeze-uom">{String(plan.unit_name)}</td>
                    {(() => {
                      const withEvidence = months
                        .map((date) => data.records.get(`${plan.id}:${date.slice(0, 7)}`))
                        .filter((r): r is RecordRow => !!r && Number(r.evidence_count) > 0);
                      const total = withEvidence.reduce((sum, r) => sum + Number(r.evidence_count), 0);
                      return (
                        <td className="annual-kpa-evidence-cell">
                          {total ? (
                            <Tooltip title={`View ${total} evidence file(s) for this KPA`}>
                              <IconButton size="small" color="primary" aria-label={`View all evidence for ${plan.kpa_code}`} onClick={() => setKpaEvidence({ plan, rows: withEvidence })}>
                                <Eye size={18} />
                              </IconButton>
                            </Tooltip>
                          ) : (
                            <span className="annual-no-evidence">No Evidence Uploaded</span>
                          )}
                        </td>
                      );
                    })()}
                    {months.map((date, index) => {
                      const row = data.records.get(
                        `${plan.id}:${date.slice(0, 7)}`,
                      );
                      // Eye icon wherever an evidence file is available (any status);
                      // access to preview / download is checked by the server.
                      const savedEvidence = !!row && Number(row.evidence_count) > 0;
                      const evidenceLabel = `${plan.kpa_code} ${date ? reportingMonthLabel(date) : ""}`;
                      return (
                        <Fragment key={date || index}>
                          <td className="numeric">
                            {row?.target == null ? (sheetTarget(plan, date) ?? "—") : String(row.target)}
                          </td>
                          <td className="numeric">
                            {row?.actual == null ? "—" : String(row.actual)}
                          </td>
                          <td className="annual-evidence-cell">
                            <div
                              className={`annual-evidence-actions ${savedEvidence ? "has-attachments" : "no-attachments"}`}
                            >
                              {savedEvidence ? (
                                <Tooltip title={`View ${row!.evidence_count} evidence file(s)`}>
                                  <IconButton
                                    size="small"
                                    color="primary"
                                    aria-label={`View evidence for ${evidenceLabel}`}
                                    onClick={() => row && setEvidence(row)}
                                  >
                                    <Eye size={17} />
                                  </IconButton>
                                </Tooltip>
                              ) : (
                                <span className="annual-no-evidence" title="No Evidence Uploaded">{row?.actual == null ? "—" : "No Evidence Uploaded"}</span>
                              )}
                            </div>
                          </td>
                        </Fragment>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      {evidence && (
        <EvidenceDialog
          row={evidence}
          autoPreview
          onClose={() => setEvidence(null)}
        />
      )}
      <Dialog open={!!kpaEvidence} onClose={() => setKpaEvidence(null)} fullWidth maxWidth="sm">
        <DialogTitle>Evidence · {String(kpaEvidence?.plan.kpa_code || "")}</DialogTitle>
        <DialogContent>
          <p style={{ marginTop: 0 }}>{String(kpaEvidence?.plan.kpa_name || kpaEvidence?.plan.kpa_description || "")}</p>
          <p className="muted">Choose a month to see its files (file name, uploaded on, uploaded by, latest version), preview them securely or download them.</p>
          {kpaEvidence?.rows.map((r) => (
            <div className="evidence-row" key={String(r.id)}>
              <div><strong>{monthName(String(r.month).slice(0, 10))}</strong><small>{String(r.evidence_count)} file(s) · {String(r.status)}</small></div>
              <Button startIcon={<Eye size={15} />} onClick={() => { setEvidence(r); setKpaEvidence(null); }}>View files</Button>
            </div>
          ))}
        </DialogContent>
        <DialogActions><Button onClick={() => setKpaEvidence(null)}>Close</Button></DialogActions>
      </Dialog>
    </>
  );
}
