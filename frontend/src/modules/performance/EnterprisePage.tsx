import { useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Button,
  Chip,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  TextField,
  MenuItem,
  CircularProgress,
  LinearProgress,
} from "@mui/material";
import {
  ArrowUpRight,
  FileCheck2,
  FolderKanban,
  Upload,
  ClipboardCheck,
  Download,
  Target,
  Users,
  Paperclip,
} from "lucide-react";
import { Link } from "react-router-dom";
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  PieChart,
  Pie,
  Cell,
} from "recharts";
import { api, get, errorMessage } from "../../api/client";
import { useReporting } from "../../context/ReportingContext";
import { useBranding } from "../../context/branding";
import { useAuth } from "../../context/AuthContext";
import { type Column } from "../../components/DataTable";
import { EnterpriseTable as DataTable } from "../../components/EnterpriseTable";
import { download } from "../../api/download";
import type { Page, RecordRow } from "../../types";
import {
  categoricalColors,
  seriesPrimary,
  seriesSecondary,
} from "../../theme/chartColors";
import { useAcceptedFormats } from "./EvidenceDialog";

const base = "/performance/workflow";
const columns: Column[] = [
  { key: "kpa_code", label: "KPA Code" },
  { key: "kpa_name", label: "KPA Description" },
  { key: "project_name", label: "Project" },
  { key: "employee_name", label: "Employee" },
  { key: "month", label: "Month" },
  { key: "unit_name", label: "UoM" },
  { key: "target", label: "Target" },
  { key: "actual", label: "Actual" },
  { key: "evidence_count", label: "Evidence" },
  { key: "status", label: "Status" },
];
type Dashboard = {
  statuses: Record<string, number>;
  sections: RecordRow[];
  assigned: number;
  updated: number;
  pending: number;
  approved: number;
  missing_evidence: number;
  employees: number;
  projects: RecordRow[];
  monthly: RecordRow[];
  project_actuals: RecordRow[];
};
export function Heading({
  title,
  description,
  actions,
}: {
  title: string;
  description: string;
  actions?: ReactNode;
}) {
  return (
    <div className="enterprise-heading">
      <div>
        <span className="eyebrow">PROJECTS DEPARTMENT / KPA WORKSPACE</span>
        <h1>{title}</h1>
        <p className="muted">{description}</p>
      </div>
      {actions}
    </div>
  );
}
export function EnterpriseDashboard({ mode = "My" }: { mode?: string }) {
  const reporting = useReporting();
  const brand = useBranding();
  const auth = useAuth();
  const [section, setSection] = useState("");
  const { data, error, isLoading } = useQuery({
    queryKey: ["enterprise-dashboard", reporting.params, mode, section],
    queryFn: () =>
      get<Dashboard>(base + "/dashboard", {
        ...reporting.params,
        scope_mode: mode,
        section_id: section || undefined,
      }),
  });
  if (isLoading) return <CircularProgress />;
  const metrics = [
    { label: "Assigned KPAs", value: data?.assigned, icon: Target },
    { label: "Updated records", value: data?.updated, icon: FileCheck2 },
    { label: "Pending updates", value: data?.pending, icon: ClipboardCheck },
    { label: "Approved records", value: data?.approved, icon: FileCheck2 },
    {
      label: "Evidence pending",
      value: data?.missing_evidence,
      icon: Paperclip,
    },
    { label: "Employees in scope", value: data?.employees, icon: Users },
  ];
  return (
    <>
      <Heading
        title={
          mode === "My"
            ? "Dashboard"
            : mode === "Project"
              ? "Team Dashboard"
              : "Department Overview"
        }
        description="Achievement, evidence and approval activity for the selected reporting period."
        actions={
          <Button
            component={Link}
            to="/workspace/monthly-update"
            variant="contained"
            endIcon={<ArrowUpRight size={17} />}
          >
            Monthly updates
          </Button>
        }
      />
      {error && <Alert severity="error">{errorMessage(error)}</Alert>}
      {mode === "Section" && (
        <TextField
          select
          label="Section"
          value={section}
          onChange={(e) => setSection(e.target.value)}
        >
          <MenuItem value="">All authorised sections</MenuItem>
          {data?.sections.map((s) => (
            <MenuItem key={s.id} value={s.id}>
              {String(s.name)}
            </MenuItem>
          ))}
        </TextField>
      )}
      <div className="enterprise-banner">
        <div>
          <span className="eyebrow">PERFORMANCE WITH EVIDENCE</span>
          <h2>
            {auth.user?.employee_id
              ? `Welcome, ${auth.user.full_name}`
              : "Projects Department performance"}
          </h2>
          <p>Follow each contribution from target to verified achievement.</p>
        </div>
        <div className="banner-year">
          {reporting.cycles.find((c) => c.id === reporting.cycleId)?.name ||
            "Configure a financial year"}
          <small>{brand.short_name} · {brand.organization_name}</small>
        </div>
      </div>
      <div className="enterprise-stats">
        {metrics.map((m) => (
          <div className="enterprise-stat" key={m.label}>
            <m.icon size={21} />
            <span>{m.label}</span>
            <strong>{m.value ?? "—"}</strong>
          </div>
        ))}
      </div>
      <div className="enterprise-grid">
        <section className="content-card">
          <div className="section-title">
            <h2>Submission status</h2>
            <Chip size="small" label="Live records" />
          </div>
          <WorkflowDonut statuses={data?.statuses || {}} />
          {Object.entries(data?.statuses || {}).map(([status, count]) => (
            <div className="status-meter" key={status}>
              <span>{status}</span>
              <LinearProgress
                variant="determinate"
                value={(count / Math.max(1, data?.monthly.length || 0)) * 100}
              />
              <strong>{count}</strong>
            </div>
          ))}
        </section>
        <section className="content-card">
          <h2>Project overview</h2>
          {!data?.projects.length && (
            <p className="muted">
              No projects are available in your access scope.
            </p>
          )}
          {data?.projects.map((p) => (
            <div className="project-summary" key={p.id}>
              <FolderKanban size={20} />
              <div>
                <strong>{String(p.name)}</strong>
                <small>
                  {String(p.approved)} approved contributions ·{" "}
                  {String(p.authoritative_actuals)} authoritative actuals
                </small>
              </div>
            </div>
          ))}
        </section>
      </div>
      <AchievementChart rows={data?.monthly || []} />
      <section className="content-card">
        <h2>Recent monthly records</h2>
        <DataTable
          columns={columns}
          rows={(data?.monthly || []).slice(-8).reverse()}
        />
      </section>
    </>
  );
}

function WorkflowDonut({ statuses }: { statuses: Record<string, number> }) {
  const colors = categoricalColors;
  const values = Object.entries(statuses)
    .filter(([, value]) => value > 0)
    .map(([name, value]) => ({ name, value }));
  const total = values.reduce((sum, row) => sum + row.value, 0);
  return (
    <div className="reference-donut">
      {total ? (
        <>
          <ResponsiveContainer width="100%" height={170}>
            <PieChart>
              <Pie
                data={values}
                dataKey="value"
                innerRadius={64}
                outerRadius={90}
                paddingAngle={3}
              >
                {values.map((row, i) => (
                  <Cell key={row.name} fill={colors[i % colors.length]} />
                ))}
              </Pie>
              <Tooltip />
              <Legend />
            </PieChart>
          </ResponsiveContainer>
          <span className="donut-total">
            <strong>{total}</strong>
            <small>Records</small>
          </span>
        </>
      ) : (
        <div className="donut-empty">
          <strong>0</strong>
          <span>No monthly records yet</span>
        </div>
      )}
    </div>
  );
}

function AchievementChart({ rows }: { rows: RecordRow[] }) {
  const codes = Array.from(
    new Set(
      rows
        .filter((r) =>
          ["Number", "Percentage", "Money", "Days"].includes(
            String(r.value_type),
          ),
        )
        .map((r) => String(r.kpa_code)),
    ),
  );
  const [code, setCode] = useState("");
  const selected = codes.includes(code) ? code : codes[0] || "";
  const data = rows
    .filter((r) => r.kpa_code === selected)
    .map((r) => ({
      name: `${String(r.month).slice(0, 7)} · ${String(r.employee_number)}`,
      target: r.target === null ? null : Number(r.target),
      actual:
        ["Approved", "Locked"].includes(String(r.status)) && r.actual !== null
          ? Number(r.actual)
          : null,
    }));
  return (
    <section className="content-card achievement-chart">
      <div className="section-title">
        <h2>Target vs approved actual</h2>
        {codes.length > 0 && (
          <TextField
            select
            label="KPA code"
            value={selected}
            onChange={(e) => setCode(e.target.value)}
          >
            {codes.map((c) => (
              <MenuItem key={c} value={c}>
                {c}
              </MenuItem>
            ))}
          </TextField>
        )}
      </div>
      {!codes.length ? (
        <p className="muted">
          No numeric monthly targets available for this reporting selection.
        </p>
      ) : (
        <ResponsiveContainer width="100%" height={280}>
          <BarChart data={data}>
            <CartesianGrid strokeDasharray="3 3" vertical={false} />
            <XAxis dataKey="name" fontSize={11} />
            <YAxis fontSize={11} />
            <Tooltip />
            <Legend />
            <Bar
              dataKey="target"
              name="Target"
              fill={seriesSecondary}
              radius={[2, 2, 0, 0]}
            />
            <Bar
              dataKey="actual"
              name="Approved actual"
              fill={seriesPrimary}
              radius={[2, 2, 0, 0]}
            />
          </BarChart>
        </ResponsiveContainer>
      )}
      <p className="muted">
        Each employee contribution is displayed separately. Project totals use
        authoritative project actuals.
      </p>
    </section>
  );
}

export function MonthlyWorkspace({
  mode = "entry",
}: {
  mode?: "entry" | "reviews" | "reports";
}) {
  const reporting = useReporting(),
    cache = useQueryClient(),
    auth = useAuth();
  // No Project filter here: KPA review and reports do not depend on project selection.
  const [search, setSearch] = useState(""),
    [status, setStatus] = useState("");
  const [selected, setSelected] = useState<RecordRow | null>(null);
  const [page, setPage] = useState(0),
    [pageSize, setPageSize] = useState(20);
  const { data, error, isLoading } = useQuery({
    queryKey: [
      "workflow-monthly",
      mode,
      reporting.params,
      status,
      search,
      page,
      pageSize,
    ],
    queryFn: () =>
      get<Page<RecordRow>>(base + "/monthly", {
        ...reporting.params,
        status: status || undefined,
        mode,
        search,
        page: page + 1,
        page_size: pageSize,
      }),
  });
  const titles = {
    entry: "Employee Update (Actuals + Evidence)",
    reviews: "Review & Approval",
    reports: "Individual KPA Report",
  };
  const rows = data?.items || [];
  return (
    <>
      <Heading
        title={titles[mode] || mode}
        description="Open a KPA record to enter achievements, upload evidence, submit or review. Approved records are locked."
        actions={
          // Exports need report access, so they appear on the report only.
          mode === "reports" && <div className="toolbar">
            {["xlsx", "pdf"].map((format) => (
              <Button
                key={format}
                variant="outlined"
                startIcon={<Download size={16} />}
                onClick={() =>
                  download(
                    base +
                      `/reports/export?format=${format}&cycle_id=${reporting.cycleId}&period_id=${reporting.periodId}`,
                    `kpa-monthly.${format}`,
                  ).catch((e) => window.alert(`Export failed: ${errorMessage(e)}`))
                }
              >
                Export {format.toUpperCase()}
              </Button>
            ))}
          </div>
        }
      />
      {error && <Alert severity="error">{errorMessage(error)}</Alert>}
      {mode === "reports" && (
        <div className="enterprise-grid">
          <AchievementChart rows={rows} />
          <section className="content-card">
            <h2>Status distribution</h2>
            <WorkflowDonut
              statuses={rows.reduce<Record<string, number>>((counts, row) => {
                const status = String(row.status);
                counts[status] = (counts[status] || 0) + 1;
                return counts;
              }, {})}
            />
            <p className="muted">
              Status of records on the current report page.
            </p>
          </section>
        </div>
      )}
      <div className="content-card">
        <div className="enterprise-filters">
          <TextField
            label="Search KPA or employee"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(0);
            }}
          />
          <TextField
            select
            label="Status"
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setPage(0);
            }}
          >
            <MenuItem value="">All statuses</MenuItem>
            {[
              "Not Started",
              "Draft",
              "Submitted",
              "Under Review",
              "Returned",
              "Resubmitted",
              "Approved",
              "Locked",
            ].map((s) => (
              <MenuItem value={s} key={s}>
                {s}
              </MenuItem>
            ))}
          </TextField>
        </div>
        {isLoading ? (
          <LinearProgress />
        ) : (
          <DataTable
            columns={columns}
            rows={rows}
            total={data?.total || 0}
            page={page}
            pageSize={pageSize}
            onPage={setPage}
            onPageSize={setPageSize}
            onRow={setSelected}
          />
        )}
        {!rows.length && !isLoading && (
          <p className="muted enterprise-empty">
            No matching monthly records.{" "}
            {mode === "reviews"
              ? "Nothing is waiting for review with these filters."
              : auth.can("performance.manage", true)
              ? "Assign employee KPAs and set monthly targets to begin."
              : "Your administrator must assign KPAs and set monthly targets."}
          </p>
        )}
      </div>
      {selected && (
        <ActualDialog
          row={selected}
          onClose={() => {
            setSelected(null);
            cache.invalidateQueries();
          }}
        />
      )}
    </>
  );
}

export function ActualDialog({
  row: initial,
  onClose,
}: {
  row: RecordRow;
  onClose: () => void;
}) {
  const auth = useAuth(),
    cache = useQueryClient();
  const [row, setRow] = useState(initial);
  const [actual, setActual] = useState(
      String(row.draft_actual ?? row.actual ?? ""),
    ),
    [remarks, setRemarks] = useState(String(row.remarks ?? "")),
    [variance, setVariance] = useState(String(row.variance_reason ?? "")),
    [calculation, setCalculation] = useState(
      String(row.calculation_details ?? ""),
    ),
    [reviewComment, setReviewComment] = useState("");
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [notice, setNotice] = useState("");
  const { data: files = [] } = useQuery({
    queryKey: ["record-evidence", row.id, row.version],
    queryFn: () => get<RecordRow[]>(base + `/monthly/${row.id}/evidence`),
  });
  const formats = useAcceptedFormats(row.plan_id);
  const { data: events = [] } = useQuery({
    queryKey: ["record-events", row.id, row.version],
    queryFn: () => get<RecordRow[]>(base + `/monthly/${row.id}/history`),
  });
  const writable =
    (row.employee_id === auth.user?.employee_id ||
      auth.can("performance.manage", true)) &&
    ["Draft", "Returned", "Not Started"].includes(String(row.status));
  const pending = ["Submitted", "Resubmitted", "Under Review"].includes(
    String(row.status),
  );
  const run = async (fn: () => Promise<void>) => {
    setError("");
    setNotice("");
    setBusy(true);
    try {
      await fn();
      cache.invalidateQueries();
    } catch (e) {
      setError(
        e instanceof Error && e.message.startsWith("Upload evidence")
          ? e.message
          : errorMessage(e),
      );
    } finally {
      setBusy(false);
    }
  };
  const save = async () => {
    const r = await api.post("/performance/actuals", {
      plan_id: row.plan_id,
      period_id: row.period_id,
      value: actual,
      remarks,
      variance_reason: variance,
      calculation_details: calculation,
      reason: "Monthly achievement update",
      version: row.version,
    });
    setRow({ ...row, ...r.data.data, status: r.data.data.workflow_status });
    setNotice("Draft saved");
    return r.data.data;
  };
  const transition = async (action: string, version: unknown = row.version) => {
    const r = await api.post(base + `/monthly/${row.id}/action`, {
      action,
      version,
      remarks: reviewComment,
    });
    setRow({ ...row, ...r.data.data, status: r.data.data.workflow_status });
    setNotice(`Record ${r.data.data.workflow_status.toLowerCase()}`);
  };
  const upload = async (file: File, previous?: string) => {
    const url = previous
      ? base + `/evidence/${previous}/replace`
      : `/performance/monthly/${row.id}/evidence`;
    await api.post(url, file, {
      params: {
        filename: file.name,
        title: file.name,
        evidence_date: row.month,
      },
      headers: { "Content-Type": "application/octet-stream" },
    });
    await cache.invalidateQueries({ queryKey: ["record-evidence", row.id] });
    setNotice("Evidence uploaded");
  };
  return (
    <Dialog open onClose={busy ? undefined : onClose} maxWidth="md" fullWidth>
      <DialogTitle>
        Monthly KPA Update <Chip label={String(row.status)} size="small" />
      </DialogTitle>
      <DialogContent>
        <div className="record-context">
          <strong>
            {String(row.kpa_code)} · {String(row.kpa_name)}
          </strong>
          <p>
            {String(row.employee_name)} · {String(row.employee_number)}
            <br />
            {String(row.project_name || "Common / Department KPA")} ·{" "}
            {String(row.month)} · {String(row.unit_name)}
          </p>
        </div>
        {error && <Alert severity="error">{error}</Alert>}
        {notice && <Alert severity="success">{notice}</Alert>}
        <div className="monthly-reference-grid">
          <div className="dialog-fields">
            <TextField
              label="Monthly target"
              value={row.target ?? ""}
              disabled
            />
            <TextField
              label="Monthly actual"
              value={actual}
              onChange={(e) => setActual(e.target.value)}
              disabled={!writable}
            />
            <TextField
              label="Achievement detail"
              multiline
              minRows={3}
              value={remarks}
              onChange={(e) => setRemarks(e.target.value)}
              disabled={!writable}
            />
            <TextField
              label="Reason for variance"
              multiline
              value={variance}
              onChange={(e) => setVariance(e.target.value)}
              disabled={!writable}
            />
            <TextField
              label="Supporting calculation"
              multiline
              value={calculation}
              onChange={(e) => setCalculation(e.target.value)}
              disabled={!writable}
            />
          </div>
          <section className="monthly-evidence-panel">
            <h3>Supporting evidence</h3>
            {writable && (
              <div
                className="evidence-drop"
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  const list = Array.from(e.dataTransfer.files);
                  run(async () => {
                    for (const file of list) await upload(file);
                  });
                }}
              >
                <Upload size={24} />
                <p>Drop supporting files here, or select files{formats.label ? ` · Accepted: ${formats.label}` : ""}</p>
                <Button component="label" disabled={busy}>
                  Select evidence
                  <input
                    type="file"
                    hidden
                    multiple
                    accept={formats.accept}
                    onChange={(e) => {
                      const list = Array.from(e.target.files || []);
                      run(async () => {
                        for (const file of list) await upload(file);
                      });
                      e.target.value = "";
                    }}
                  />
                </Button>
              </div>
            )}
            {!files.length && (
              <p className="muted">
                No evidence uploaded.
                {row.evidence_required
                  ? " Evidence is required before submission."
                  : ""}
              </p>
            )}
            {files.map((f) => (
              <div className="evidence-row" key={f.id}>
                <div>
                  <strong>{String(f.file_name)}</strong>
                  <small>
                    Version {String(f.document_version)} ·{" "}
                    {String(f.review_status)}
                    {f.current ? "" : " · Previous version"}
                  </small>
                  {f.review_remarks ? (
                    <small>{String(f.review_remarks)}</small>
                  ) : null}
                </div>
                <Button
                  onClick={() =>
                    run(() =>
                      download(
                        base + `/evidence/${f.id}/download`,
                        String(f.file_name),
                      ),
                    )
                  }
                >
                  Download
                </Button>
                {writable && Boolean(f.current) && (
                  <Button component="label">
                    Replace
                    <input
                      type="file"
                      hidden
                      onChange={(e) => {
                        const file = e.target.files?.[0];
                        if (file) run(() => upload(file, f.id));
                      }}
                    />
                  </Button>
                )}
                {Boolean(row.can_review) && pending && Boolean(f.current) && (
                  <>
                    <Button
                      disabled={busy}
                      onClick={() =>
                        run(async () => {
                          await api.post(base + `/evidence/${f.id}/verify`, {
                            status: "Verified",
                            remarks: reviewComment,
                          });
                        })
                      }
                    >
                      Verify
                    </Button>
                    <Button
                      color="error"
                      disabled={busy || !reviewComment.trim()}
                      onClick={() =>
                        run(async () => {
                          await api.post(base + `/evidence/${f.id}/verify`, {
                            status: "Rejected",
                            remarks: reviewComment,
                          });
                        })
                      }
                    >
                      Reject
                    </Button>
                  </>
                )}
              </div>
            ))}
          </section>
        </div>
        {Boolean(row.can_review) && pending && (
          <TextField
            label="Review comments / correction required"
            multiline
            minRows={2}
            value={reviewComment}
            onChange={(e) => setReviewComment(e.target.value)}
          />
        )}
        <h3>Submission history</h3>
        {events.map((e) => (
          <div className="workflow-event" key={e.id}>
            <strong>
              {String(e.from_status)} → {String(e.to_status)}
            </strong>
            <small>
              {String(e.created_at)} · {String(e.remarks)}
            </small>
          </div>
        ))}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} disabled={busy}>
          Close
        </Button>
        {writable && (
          <>
            <Button
              variant="outlined"
              onClick={() => run(save)}
              disabled={busy || !actual}
            >
              Save draft
            </Button>
            {["Draft", "Returned"].includes(String(row.status)) && (
              <Button
                variant="contained"
                onClick={() =>
                  run(async () => {
                    const saved =
                      actual === String(row.actual ?? "") ? row : await save();
                    await transition("submit", saved.version);
                  })
                }
                disabled={busy}
              >
                Submit for approval
              </Button>
            )}
          </>
        )}
        {Boolean(row.can_review) && pending && (
          <>
            <Button
              color="error"
              onClick={() => run(() => transition("return"))}
              disabled={busy || !reviewComment.trim()}
            >
              Return for correction
            </Button>
            <Button
              variant="contained"
              onClick={() => run(() => transition("approve"))}
              disabled={busy}
            >
              Approve & lock
            </Button>
          </>
        )}
      </DialogActions>
    </Dialog>
  );
}

type ImportPreview = RecordRow & {
  payload: {
    sheets: { name: string; headers: string[] }[];
    rows: RecordRow[];
    errors: { sheet?: string; row: number; message: string }[];
    history_mapping: string;
  };
};
export function WorkbookImport() {
  const cache = useQueryClient();
  const [preview, setPreview] = useState<ImportPreview | null>(null),
    [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [busy, setBusy] = useState(false);
  const { data: imports } = useQuery({
    queryKey: ["workbook-imports"],
    queryFn: () => get<Page<ImportPreview>>(base + "/workbook/imports"),
  });
  const upload = async (file: File) => {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const r = await api.post(base + "/workbook/preview", file, {
        params: { filename: file.name },
        headers: { "Content-Type": "application/octet-stream" },
      });
      setPreview(r.data.data);
      cache.invalidateQueries();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Heading
        title="KPA Workbook Import"
        description="Inspect the source workbook, retain original codes and descriptions, and validate before importing."
      />
      <div className="content-card">
        <Alert severity="info">
          Historical monthly actuals are retained with workbook provenance. They
          are not assigned to an employee automatically. Imported KPAs use
          Manual aggregation until an authorised officer configures the rule.
        </Alert>
        {error && <Alert severity="error">{error}</Alert>}
        {notice && <Alert severity="success">{notice}</Alert>}
        <div className="evidence-drop">
          <Upload size={32} />
          <h2>Import the original KPA workbook</h2>
          <p className="muted">XLSX · up to 5 MB · all worksheets inspected</p>
          <Button component="label" variant="contained" disabled={busy}>
            {busy ? "Inspecting…" : "Select workbook"}
            <input
              hidden
              type="file"
              accept=".xlsx"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) upload(f);
                e.target.value = "";
              }}
            />
          </Button>
        </div>
        {preview && (
          <>
            <h2>{String(preview.filename)}</h2>
            <p>
              {preview.payload.rows.length} KPA rows ·{" "}
              {preview.payload.errors.length} validation errors
            </p>
            {preview.payload.sheets.map((s) => (
              <p className="muted" key={s.name}>
                {s.name}: {s.headers.join(" · ")}
              </p>
            ))}
            {preview.payload.errors.map((e, i) => (
              <Alert severity="error" key={i}>
                {e.sheet} row {e.row}: {e.message}
              </Alert>
            ))}
            <DataTable
              columns={[
                { key: "code", label: "Original KPA Code" },
                { key: "description", label: "Original Description" },
                { key: "unit", label: "UoM" },
                { key: "financial_year", label: "FY" },
                { key: "department", label: "Department" },
              ]}
              rows={preview.payload.rows.map((r, i) => ({
                ...r,
                id: String(i),
              }))}
            />
            <Button
              variant="contained"
              disabled={
                busy ||
                preview.status !== "Preview" ||
                !!preview.payload.errors.length
              }
              onClick={async () => {
                setBusy(true);
                try {
                  const r = await api.post(
                    base + `/workbook/${preview.id}/confirm`,
                  );
                  setNotice(
                    `${r.data.data.created} KPAs imported; ${r.data.data.retained} existing definitions retained. Historical source values preserved.`,
                  );
                  setPreview({ ...preview, status: "Imported" });
                  cache.invalidateQueries();
                } catch (e) {
                  setError(errorMessage(e));
                } finally {
                  setBusy(false);
                }
              }}
            >
              Confirm validated import
            </Button>
          </>
        )}
        <h2>Import history</h2>
        {imports?.items.map((i) => (
          <Button key={i.id} onClick={() => setPreview(i)}>
            {String(i.filename)} · {String(i.status)} · {String(i.created_at)}
          </Button>
        ))}
      </div>
    </>
  );
}
