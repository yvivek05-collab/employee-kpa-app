import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Button,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  CircularProgress,
} from "@mui/material";
import { Upload, Eye, Download, Trash2 } from "lucide-react";
import { api, get, errorMessage } from "../../api/client";
import { download } from "../../api/download";
import { useAuth } from "../../context/AuthContext";
import type { RecordRow } from "../../types";
import { workflow } from "./KpaData";

/** File types the browser can show inline (the server allows the same list). */
const PREVIEWABLE = ["application/pdf", "image/png", "image/jpeg", "image/webp", "text/plain", "text/csv", "video/mp4", "video/webm", "video/quicktime"];
const CATEGORY: Record<string, string> = {
  pdf: "pdf", jpg: "image", jpeg: "image", png: "image", webp: "image",
  xlsx: "excel", xls: "excel", csv: "excel", doc: "document", docx: "document", txt: "document",
  mp4: "video", mov: "video", avi: "video", webm: "video",
};
export const NOT_PERMITTED = "This file type is not permitted by your organisation administrator.";
type UploadRules = { accepted: string[]; max_mb: Record<string, number>; max_files: number; max_video_seconds: number; mandatory: string };

export function EvidenceDialog({
  row,
  upload = false,
  autoPreview = false,
  onChanged,
  onClose,
}: {
  row: RecordRow;
  upload?: boolean;
  autoPreview?: boolean;
  onChanged?: () => void;
  onClose: () => void;
}) {
  const cache = useQueryClient(),
    auth = useAuth(),
    input = useRef<HTMLInputElement>(null);
  const previewAttempted = useRef(false);
  const [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [busy, setBusy] = useState(false),
    [preview, setPreview] = useState<{
      url: string;
      name: string;
      type: string;
    } | null>(null);
  const {
    data: files = [],
    isLoading,
    isFetching,
    error: loadError,
  } = useQuery({
    queryKey: ["record-evidence", row.id],
    queryFn: () => get<RecordRow[]>(`${workflow}/monthly/${row.id}/evidence`),
  });
  // What this KPA accepts: Super Admin permitted formats, Company Admin rules, KPA rule.
  const { data: rules } = useQuery({
    queryKey: ["evidence-upload-rules", row.plan_id],
    queryFn: () => get<UploadRules>(`${workflow}/evidence-rules`, { plan_id: row.plan_id }),
    enabled: upload,
  });
  const acceptedLabel = rules?.accepted.map((e) => e.toUpperCase()).join(", ") || "";
  const writable =
    upload &&
    (row.employee_id === auth.user?.employee_id ||
      auth.can("performance.manage", true)) &&
    (row.can_edit_actual === true || auth.can("performance.manage", true));
  useEffect(() => {
    const current = files.filter(
      (file) => file.current && file.review_status !== "Deleted",
    );
    if (
      !autoPreview ||
      isFetching ||
      previewAttempted.current ||
      current.length !== 1
    )
      return;
    const file = current[0];
    if (
      !PREVIEWABLE.includes(String(file.media_type))
    )
      return;
    previewAttempted.current = true;
    let active = true;
    setBusy(true);
    api
      .get(`${workflow}/evidence/${file.id}/preview`, { responseType: "blob" })
      .then((response) => {
        if (active)
          setPreview({
            url: URL.createObjectURL(
              new Blob([response.data], { type: String(file.media_type) }),
            ),
            name: String(file.file_name),
            type: String(file.media_type),
          });
      })
      .catch((error) => {
        if (active) setError(errorMessage(error));
      })
      .finally(() => {
        if (active) setBusy(false);
      });
    return () => {
      active = false;
    };
  }, [autoPreview, files, isFetching]);
  useEffect(
    () => () => {
      if (preview) URL.revokeObjectURL(preview.url);
    },
    [preview],
  );
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      await cache.invalidateQueries();
      setBusy(false);
    }
  };
  const addFiles = (list: File[]) =>
    run(async () => {
      // Checked here for a quick answer; the server checks everything again.
      for (const file of list) {
        const ext = file.name.includes(".") ? file.name.split(".").pop()!.toLowerCase() : "";
        if (rules && !rules.accepted.includes(ext)) throw new Error(`${file.name}: ${NOT_PERMITTED}`);
        const limit = rules?.max_mb[CATEGORY[ext]];
        if (limit && file.size > limit * 1024 * 1024) throw new Error(`${file.name} is larger than the ${limit} MB allowed for this file type.`);
      }
      for (const file of list) {
        await api.post(`/performance/monthly/${row.id}/evidence`, file, {
          params: {
            filename: file.name,
            title: file.name,
            evidence_date: row.month,
            correction: true,
          },
          headers: { "Content-Type": "application/octet-stream" },
        });
        onChanged?.();
      }
      setNotice(`${list.length} evidence file(s) uploaded`);
    });
  return (
    <>
      <Dialog open onClose={busy ? undefined : onClose} maxWidth="md" fullWidth>
        <DialogTitle>
          Evidence — {String(row.kpa_code)} · {month(row.month)}
        </DialogTitle>
        <DialogContent>
          <p>{String(row.kpa_name)}</p>
          {(error || loadError) && (
            <Alert severity="error">{error || errorMessage(loadError)}</Alert>
          )}
          {notice && <Alert severity="success">{notice}</Alert>}
          {writable && (
            <div
              className="evidence-drop"
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault();
                if (!busy) addFiles(Array.from(e.dataTransfer.files));
              }}
            >
              <Upload size={22} />
              <p>Drop files here{acceptedLabel ? ` · Accepted: ${acceptedLabel}` : ""}</p>
              {rules && <small className="muted">Up to {rules.max_files} files per KPA per month · {Object.entries(rules.max_mb).map(([k, v]) => `${k} ≤ ${v} MB`).join(" · ")}{rules.accepted.some((e) => CATEGORY[e] === "video") ? ` · videos ≤ ${Math.floor(rules.max_video_seconds / 60)} min` : ""}</small>}
              <Button disabled={busy || !rules?.accepted.length} onClick={() => input.current?.click()}>
                Upload evidence
              </Button>
              <input
                ref={input}
                type="file"
                multiple
                hidden
                accept={(rules?.accepted || []).map((e) => "." + e).join(",")}
                onChange={(e) => {
                  addFiles(Array.from(e.target.files || []));
                  e.target.value = "";
                }}
              />
            </div>
          )}
          {isLoading ? (
            <CircularProgress />
          ) : !files.filter((f) => f.review_status !== "Deleted").length ? (
            <p>No evidence uploaded for this KPA and month.</p>
          ) : (
            files
              .filter((f) => f.review_status !== "Deleted")
              .map((f) => (
                <div className="evidence-row" key={f.id}>
                  <div>
                    <strong>{String(f.file_name)}</strong>
                    <small>
                      {new Date(String(f.created_at)).toLocaleString("en-IN")} ·{" "}
                      {String(f.uploader || f.created_by)} ·{" "}
                      {String(f.review_status)}
                      {Number(f.document_version) > 1 ? ` · Version ${String(f.document_version)}` : ""}
                      {f.current ? "" : " · Previous version"}
                    </small>
                  </div>
                  {PREVIEWABLE.includes(String(f.media_type)) && (
                    <Button
                      disabled={busy}
                      startIcon={<Eye size={15} />}
                      onClick={() =>
                        run(async () => {
                          const response = await api.get(
                            `${workflow}/evidence/${f.id}/preview`,
                            { responseType: "blob" },
                          );
                          setPreview({
                            url: URL.createObjectURL(
                              new Blob([response.data], {
                                type: String(f.media_type),
                              }),
                            ),
                            name: String(f.file_name),
                            type: String(f.media_type),
                          });
                        })
                      }
                    >
                      Preview
                    </Button>
                  )}
                  <Button
                    disabled={busy}
                    startIcon={<Download size={15} />}
                    onClick={() =>
                      run(() =>
                        download(
                          `${workflow}/evidence/${f.id}/download`,
                          String(f.file_name),
                        ),
                      )
                    }
                  >
                    Download
                  </Button>
                  {writable && Boolean(f.can_delete) && (
                    <Button
                      disabled={busy}
                      color="error"
                      startIcon={<Trash2 size={15} />}
                      onClick={() => {
                        if (
                          window.confirm(
                            `Remove ${f.file_name} from this monthly record?`,
                          )
                        )
                          run(async () => {
                            await api.delete(`${workflow}/evidence/${f.id}`, {
                              params: { correction: true },
                            });
                            onChanged?.();
                            setNotice(
                              "Evidence removed. Audit history retained.",
                            );
                          });
                      }}
                    >
                      Delete
                    </Button>
                  )}
                </div>
              ))
          )}
        </DialogContent>
        <DialogActions>
          <Button disabled={busy} onClick={onClose}>
            Close
          </Button>
        </DialogActions>
      </Dialog>
      {preview && (
        <Dialog open onClose={() => setPreview(null)} maxWidth="lg" fullWidth>
          <DialogTitle>{preview.name}</DialogTitle>
          <DialogContent>
            {preview.type.startsWith("video/") ? (
              <video src={preview.url} controls style={{ width: "100%", maxHeight: "70vh" }} />
            ) : preview.type.startsWith("image/") ? (
              <img
                src={preview.url}
                alt={preview.name}
                style={{ maxWidth: "100%" }}
              />
            ) : (
              <iframe
                title={preview.name}
                src={preview.url}
                style={{ width: "100%", height: "70vh", border: 0 }}
              />
            )}
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setPreview(null)}>Close preview</Button>
          </DialogActions>
        </Dialog>
      )}
    </>
  );
}
function month(value: unknown) {
  return new Date(String(value) + "T00:00:00").toLocaleDateString("en-IN", {
    month: "long",
    year: "numeric",
  });
}

/** File-picker "accept" value for one KPA's evidence (company and KPA rules). */
export function useAcceptedFormats(planId: unknown) {
  const { data } = useQuery({
    queryKey: ["evidence-upload-rules", planId],
    queryFn: () => get<UploadRules>(`${workflow}/evidence-rules`, { plan_id: planId }),
    enabled: !!planId,
  });
  return { accept: (data?.accepted || []).map((e) => "." + e).join(","), label: (data?.accepted || []).map((e) => e.toUpperCase()).join(", ") };
}
