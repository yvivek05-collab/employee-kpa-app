import { useState } from "react";
import {
  Alert,
  Button,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
} from "@mui/material";
import { useQueryClient } from "@tanstack/react-query";
import { api, errorMessage } from "../../api/client";
import { download } from "../../api/download";
export function TargetWorkbookImport({ cycleId }: { cycleId: string }) {
  const cache = useQueryClient();
  const [file, setFile] = useState<File | null>(null),
    [preview, setPreview] = useState<{
      rows: Record<string, string>[];
      display_rows: Record<string, string>[];
      errors: { row: number; message: string }[];
      token: string | null;
    } | null>(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [notice, setNotice] = useState("");
  const validate = async () => {
    if (!file) return;
    setBusy(true);
    setError("");
    try {
      const response = await api.post(
        "/performance/targets/import/preview",
        file,
        {
          params: { filename: file.name },
          headers: { "Content-Type": "application/octet-stream" },
        },
      );
      setPreview(response.data.data);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const confirm = async () => {
    setBusy(true);
    try {
      await api.post("/performance/targets/import/confirm", {
        rows: preview?.rows,
        token: preview?.token,
      });
      setPreview(null);
      setNotice("Monthly targets imported");
      cache.invalidateQueries();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="target-import content-card">
      <h2>Import monthly targets</h2>
      <p className="muted">
        Choose the financial year in the header, download the target workbook,
        and fill targets for the relevant KPA months. Blank targets are skipped.
        Up to 500 rows, 2 MB.
      </p>
      <div className="performance-toolbar">
        <Button
          disabled={!cycleId}
          onClick={() =>
            download(
              `/performance/targets/planning-sheet?cycle_id=${cycleId}`,
              "monthly-target-planning.xlsx",
            ).catch((e) => setError(errorMessage(e)))
          }
        >
          Download target workbook
        </Button>
        <Button component="label" variant="outlined">
          Select target workbook
          <input
            hidden
            aria-label="Monthly targets file"
            type="file"
            accept=".csv,.xlsx"
            onChange={(e) => {
              setFile(e.target.files?.[0] || null);
              setPreview(null);
              setNotice("");
              e.target.value = ""; // allow choosing the same file again
            }}
          />
        </Button>
        {file && <span className="muted">{file.name}</span>}
        <Button disabled={!file || busy} onClick={validate}>
          Validate & preview targets
        </Button>
      </div>
      {error && <Alert severity="error">{error}</Alert>}
      {notice && <Alert severity="success">{notice}</Alert>}
      <Dialog
        open={!!preview}
        onClose={() => !busy && setPreview(null)}
        fullWidth
        maxWidth="md"
      >
        <DialogTitle>Review monthly target import</DialogTitle>
        <DialogContent>
          {preview?.errors.map((e, i) => (
            <Alert key={i} severity="error">
              Row {e.row}: {e.message}
            </Alert>
          ))}
          <p>
            {preview?.rows.length} valid target rows. Confirmation saves all
            rows together.
          </p>
          <div className="table-scroll">
            <table className="preview-table">
              <thead>
                <tr>
                  <th>Employee</th>
                  <th>KPA Code</th>
                  <th>Project</th>
                  <th>Month</th>
                  <th>Target</th>
                </tr>
              </thead>
              <tbody>
                {preview?.display_rows.map((r, i) => (
                  <tr key={i}>
                    <td>{r.employee}</td>
                    <td>{r.kpa_code}</td>
                    <td>{r.project || "Common"}</td>
                    <td>{r.month}</td>
                    <td>{r.target}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {error && <Alert severity="error">{error}</Alert>}
        </DialogContent>
        <DialogActions>
          <Button disabled={busy} onClick={() => setPreview(null)}>
            Cancel
          </Button>
          <Button
            variant="contained"
            disabled={busy || !preview?.token}
            onClick={confirm}
          >
            Confirm target import
          </Button>
        </DialogActions>
      </Dialog>
    </section>
  );
}
