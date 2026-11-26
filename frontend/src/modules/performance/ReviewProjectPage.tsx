import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, TextField, MenuItem, Chip } from "@mui/material";
import { get, api, errorMessage } from "../../api/client";
import { useReporting } from "../../context/ReportingContext";
import { useAuth } from "../../context/AuthContext";
import { EnterpriseTable as DataTable } from "../../components/EnterpriseTable";
import {
  Lookup,
  ResourcePage,
  type Resource,
} from "../../components/ResourcePage";
import { Heading } from "./EnterprisePage";
import { download } from "../../api/download";
import type { RecordRow, Page } from "../../types";
const base = "/performance/workflow";

const projectMapping: Resource = {
  title: "Project-wise KPA Mapping",
  eyebrow: "KPA CONFIGURATION",
  description:
    "Map original KPA codes to a project, project role and business role. Matching dated project assignments generate employee KPAs automatically.",
  endpoint: base + "/project-mappings",
  permission: "performance.manage",
  createOnly: true,
  fields: [
    {
      key: "project_id",
      label: "Project",
      type: "lookup",
      lookup: "/performance/projects",
      required: true,
    },
    {
      key: "kpa_id",
      label: "Original KPA",
      type: "lookup",
      lookup: "/performance/directory",
      required: true,
    },
    {
      key: "role_id",
      label: "Business role",
      type: "lookup",
      lookup: "/performance/roles",
      required: true,
    },
    {
      key: "project_role_id",
      label: "Project role",
      type: "lookup",
      lookup: "/performance/project-masters/roles",
      required: true,
    },
    {
      key: "is_active",
      label: "Active",
      type: "select",
      options: ["true", "false"],
      default: "true",
      required: true,
    },
  ],
  columns: [
    { key: "project_name", label: "Project" },
    { key: "kpa_code", label: "Original Code" },
    { key: "kpa_name", label: "KPA" },
    { key: "role_name", label: "Business role" },
    { key: "project_role_name", label: "Project role" },
    { key: "is_active", label: "Active" },
  ],
};
export function ProjectMapping() {
  return <ResourcePage config={projectMapping} />;
}

export function FormalReviewPage({ type }: { type: "Mid-Year" | "Annual" }) {
  const auth = useAuth(),
    reporting = useReporting(),
    cache = useQueryClient();
  const [employee, setEmployee] = useState(auth.user?.employee_id || "");
  // null = not edited yet, so the saved text is shown; "" = deliberately cleared.
  const [self, setSelf] = useState<string | null>(null),
    [comments, setComments] = useState<string | null>(null),
    [error, setError] = useState(""),
    [notice, setNotice] = useState("");
  const [rating, setRating] = useState("");
  const { data: policy } = useQuery({
    queryKey: ["evidence-policy"],
    queryFn: () => get<{ rating_scale?: string[] | null }>(base + "/policy"),
  });
  const { data: reviews = [] } = useQuery({
    queryKey: ["formal-reviews"],
    queryFn: () => get<RecordRow[]>(base + "/reviews"),
  });
  const row = reviews.find(
    (r) =>
      r.employee_id === employee &&
      r.cycle_id === reporting.cycleId &&
      r.review_type === type,
  );
  const { data: summary, error: summaryError } = useQuery({
    queryKey: ["review-summary", employee, reporting.cycleId, type],
    queryFn: () =>
      get<{
        approved_months: number;
        pending_months: number;
        kpas: RecordRow[];
      }>(base + "/review-summary", {
        employee_id: employee,
        cycle_id: reporting.cycleId,
        review_type: type,
      }),
    enabled: !!employee && !!reporting.cycleId,
  });
  const run = async (action: string) => {
    setError("");
    try {
      const r = await api.post(base + "/reviews", {
        employee_id: employee,
        cycle_id: reporting.cycleId,
        review_type: type,
        self_assessment: self ?? String(row?.self_assessment || ""),
        officer_comments: comments ?? String(row?.officer_comments || ""),
        rating: rating || null,
        action,
        version: row?.version,
      });
      setNotice(`Review ${String(r.data.data.status).toLowerCase()}`);
      cache.invalidateQueries();
    } catch (e) {
      setError(errorMessage(e));
    }
  };
  return (
    <>
      <Heading
        title={`${type} Review`}
        description={
          type === "Mid-Year"
            ? "April–September approved achievements, evidence and self-assessment."
            : "April–March approved achievements and formal officer assessment."
        }
      />
      <div className="content-card">
        {(auth.can("performance.manage", true) ||
          auth.can("performance.approve")) && (
          <Lookup
            field={{ key: "employee", label: "Employee", lookup: "/employees" }}
            value={employee}
            onChange={(v) => {
              setEmployee(v);
              setSelf(null);
              setComments(null);
            }}
          />
        )}
        {!employee && (
          <Alert severity="info">
            Select an employee to open a formal review.
          </Alert>
        )}
        {error && <Alert severity="error">{error}</Alert>}
        {summaryError && (
          <Alert severity="error">{errorMessage(summaryError)}</Alert>
        )}
        {notice && <Alert severity="success">{notice}</Alert>}
        {employee && (
          <>
            <div className="section-title">
              <h2>Approved performance</h2>
              <Chip label={String(row?.status || "Not started")} />
            </div>
            <p>
              {summary?.approved_months || 0} approved monthly records ·{" "}
              {summary?.pending_months || 0} pending records
            </p>
            <DataTable
              columns={[
                { key: "kpa_code", label: "KPA Code" },
                { key: "kpa_name", label: "Description" },
                { key: "project_name", label: "Project" },
                { key: "aggregation", label: "Rule" },
                { key: "target", label: "Target" },
                { key: "actual", label: "Approved Actual" },
              ]}
              rows={(summary?.kpas || []).map((r, i) => ({
                ...r,
                id: String(i),
              }))}
            />
            <p className="muted">
              Manual and Weighted KPAs remain uncalculated until their
              aggregation inputs and policy are configured. No appraisal score
              is inferred.
            </p>
            <TextField
              label="Employee self-assessment"
              multiline
              minRows={4}
              value={self ?? String(row?.self_assessment || "")}
              onChange={(e) => setSelf(e.target.value)}
              disabled={
                row?.status === "Finalized" || row?.status === "Submitted"
              }
            />
            <TextField
              label="Reporting officer assessment"
              multiline
              minRows={3}
              value={comments ?? String(row?.officer_comments || "")}
              onChange={(e) => setComments(e.target.value)}
              disabled={
                !auth.can("performance.approve") || row?.status === "Finalized"
              }
            />
            {!!policy?.rating_scale?.length && (
              <TextField
                select
                label="Configured manager rating"
                value={rating || String(row?.rating || "")}
                onChange={(e) => setRating(e.target.value)}
                disabled={
                  !auth.can("performance.approve") ||
                  row?.status === "Finalized"
                }
              >
                <MenuItem value="">No rating</MenuItem>
                {policy.rating_scale.map((v) => (
                  <MenuItem key={v} value={v}>
                    {v}
                  </MenuItem>
                ))}
              </TextField>
            )}
            <div className="toolbar">
              <Button
                onClick={() => run("save")}
                disabled={!!row && row.status !== "Draft"}
              >
                Save assessment
              </Button>
              <Button
                variant="contained"
                onClick={() => run("submit")}
                disabled={!!row && row.status !== "Draft"}
              >
                Submit review
              </Button>
              {auth.can("performance.approve") && (
                <Button
                  variant="contained"
                  onClick={() => run("finalize")}
                  disabled={row?.status !== "Submitted"}
                >
                  Finalize & lock
                </Button>
              )}
              {row && (
                <Button
                  onClick={() =>
                    download(base + `/reviews/${row.id}/pdf`, "kpa-review.pdf").catch((e) => setError(errorMessage(e)))
                  }
                >
                  Download PDF
                </Button>
              )}
            </div>
          </>
        )}
      </div>
    </>
  );
}

export function ProjectWorkspace({ mode }: { mode: "report" }) {
  const reporting = useReporting();
  const [project, setProject] = useState("");
  const { data: projects = [] } = useQuery({
    queryKey: ["visible-projects"],
    queryFn: () => get<RecordRow[]>(base + "/projects"),
  });
  const { data: actuals = [], error } = useQuery({
    queryKey: ["project-actuals", reporting.cycleId],
    queryFn: () =>
      get<RecordRow[]>(base + "/project-actuals", {
        cycle_id: reporting.cycleId || undefined,
      }),
  });
  const rows = actuals.filter(
    (r) =>
      (!project || r.project_id === project) &&
      (!reporting.periodId || r.period_id === reporting.periodId),
  );
  return (
    <>
      <Heading
        title="Project-wise Performance"
        description="Project reports show one consolidated actual per project, KPA and month."
        actions={
          <div className="toolbar">
            {["xlsx", "pdf"].map((format) => (
              <Button
                key={format}
                variant="outlined"
                onClick={() =>
                  download(
                    base +
                      `/project-reports/export?${new URLSearchParams({ ...reporting.params, format } as Record<string, string>)}`,
                    `project-reports.${format}`,
                  ).catch((e) => window.alert(`Export failed: ${errorMessage(e)}`))
                }
              >
                Export {format.toUpperCase()}
              </Button>
            ))}
          </div>
        }
      />
      <div className="content-card">
        {error && <Alert severity="error">{errorMessage(error)}</Alert>}
        <TextField
          select
          label="Project"
          value={project}
          onChange={(e) => setProject(e.target.value)}
        >
          <MenuItem value="">All projects</MenuItem>
          {projects.map((p) => (
            <MenuItem key={p.id} value={p.id}>
              {String(p.name)}
            </MenuItem>
          ))}
        </TextField>
        <DataTable
          columns={[
            { key: "project_name", label: "Project" },
            { key: "kpa_code", label: "KPA Code" },
            { key: "kpa_name", label: "KPA" },
            { key: "month", label: "Month" },
            { key: "target", label: "Target" },
            { key: "value", label: "Actual" },
            { key: "remarks", label: "Rationale" },
          ]}
          rows={rows}
        />
      </div>
    </>
  );
}

export function EvidenceConfiguration() {
  const cache = useQueryClient();
  const { data } = useQuery({
    queryKey: ["evidence-policy"],
    queryFn: () =>
      get<{
        max_mb: number;
        extensions: string[];
        rating_scale?: string[] | null;
      }>(base + "/policy"),
  });
  const [scale, setScale] = useState<string | null>(null);
  const [limit, setLimit] = useState(0),
    [extensions, setExtensions] = useState(""),
    [notice, setNotice] = useState("");
  return (
    <>
      <Heading
        title="System Settings"
        description="Set file size and formats accepted for evidence uploads."
      />
      <div className="content-card">
        <TextField
          label="Maximum file size (MB)"
          type="number"
          value={limit || data?.max_mb || 10}
          onChange={(e) => setLimit(Number(e.target.value))}
        />
        <TextField
          label="Allowed extensions (comma-separated)"
          value={extensions || data?.extensions.join(",") || ""}
          onChange={(e) => setExtensions(e.target.value)}
        />
        <TextField
          label="Optional review rating labels (comma-separated)"
          value={scale ?? data?.rating_scale?.join(",") ?? ""}
          onChange={(e) => setScale(e.target.value)}
        />
        <p className="muted">
          Supported: PDF, XLSX, DOCX, JPG, JPEG, PNG. Stored evidence is private
          and checksummed.
        </p>
        <Button
          variant="contained"
          onClick={async () => {
            try {
              await api.put(base + "/policy", {
                max_mb: limit || data?.max_mb,
                rating_scale:
                  scale === null
                    ? data?.rating_scale || []
                    : scale
                        .split(",")
                        .map((v) => v.trim())
                        .filter(Boolean),
                extensions: (extensions || data?.extensions.join(",") || "")
                  .split(",")
                  .map((v) => v.trim().toLowerCase()),
              });
              cache.invalidateQueries();
              setNotice("Policy saved");
            } catch (e) {
              setNotice(errorMessage(e));
            }
          }}
        >
          Save policy
        </Button>
        {notice && <Alert>{notice}</Alert>}
      </div>
    </>
  );
}
