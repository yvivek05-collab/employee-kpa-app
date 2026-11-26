import { ProjectMaster } from "./ProjectMaster";
import { KpaLibrary } from "./KpaLibrary";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Button,
  TextField,
  MenuItem,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
} from "@mui/material";
import { get, api, errorMessage } from "../../api/client";
import { download } from "../../api/download";
import { ResourcePage, Lookup } from "../../components/ResourcePage";
import { EnterpriseTable } from "../../components/EnterpriseTable";
import { performanceResources } from "./resources";
import { Heading, WorkbookImport } from "./EnterprisePage";
import { TargetWorkbookImport } from "./TargetWorkbookImport";
import { useReporting } from "../../context/ReportingContext";
import { useAuth } from "../../context/AuthContext";
import type { Page, RecordRow } from "../../types";

export function MasterPage({ kind }: { kind: string }) {
  const [importOpen, setImportOpen] = useState(false);
  const config = performanceResources[kind];
  const auth = useAuth();
  if (!auth.can("performance.manage", true))
    return <Alert severity="warning">Administrator access is required.</Alert>;
  if (kind === "directory") return <KpaLibrary />;
  if (kind === "projects") return <ProjectMaster />;
  return (
    <>
      <ResourcePage
        config={{ ...config, createOnly: kind === "projectAssignments" }}
        actions={
          kind === "directory" ? (
            <Button onClick={() => setImportOpen(true)} variant="outlined">
              Import original workbook
            </Button>
          ) : undefined
        }
      />
      <Dialog
        open={importOpen}
        onClose={() => setImportOpen(false)}
        maxWidth="lg"
        fullWidth
      >
        <DialogTitle>Import KPA library</DialogTitle>
        <DialogContent>
          <WorkbookImport />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setImportOpen(false)}>Close</Button>
        </DialogActions>
      </Dialog>
    </>
  );
}

export function KpaWorkspace({ mode }: { mode: "target-setup" }) {
  const reporting = useReporting(),
    cache = useQueryClient(),
    auth = useAuth();
  const [page, setPage] = useState(0),
    [size, setSize] = useState(20),
    [search, setSearch] = useState("");
  const [record, setRecord] = useState<RecordRow | null | undefined>(undefined),
    [plan, setPlan] = useState(""),
    [period, setPeriod] = useState(""),
    [value, setValue] = useState(""),
    [reason, setReason] = useState(""),
    [error, setError] = useState("");
  const endpoint = "/performance/workflow/monthly";
  const { data, error: queryError } = useQuery({
    queryKey: [
      "kpa-workspace",
      mode,
      reporting.params,
      page,
      size,
      search,
    ],
    queryFn: () =>
      get<Page<RecordRow>>(endpoint, {
        ...reporting.params,
        page: page + 1,
        page_size: size,
        search,
      }),
  });
  const title = "Monthly Targets & Template Upload";
  const columns = [
    { key: "kpa_code", label: "Original KPA Code" },
    { key: "kpa_name", label: "KPA Description" },
    { key: "unit_name", label: "UoM" },
    { key: "month", label: "Reporting month" },
    { key: "target", label: "Monthly target" },
    { key: "actual", label: "Actual" },
    { key: "status", label: "Status" },
  ];
  const open = (row: RecordRow | null) => {
    setRecord(row);
    setPlan(String(row?.plan_id || ""));
    setPeriod(String(row?.period_id || reporting.periodId));
    setValue(String(row?.target || ""));
    setReason("");
    setError("");
  };
  const rows = data?.items || [];
  return (
    <>
      <Heading
        title={title}
        description="Set monthly targets or upload a populated target template for the selected financial year."
        actions={
          mode === "target-setup" && auth.can("performance.manage", true) ? (
            <Button variant="contained" onClick={() => open(null)}>
              Set monthly target
            </Button>
          ) : undefined
        }
      />
      {queryError && <Alert severity="error">{errorMessage(queryError)}</Alert>}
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
        </div>
        <EnterpriseTable
          columns={columns}
          rows={rows}
          total={data?.total || 0}
          page={page}
          pageSize={size}
          onPage={setPage}
          onPageSize={setSize}
          onRow={mode === "target-setup" ? open : undefined}
        />
      </div>
      {mode === "target-setup" && (
        <TargetWorkbookImport cycleId={reporting.cycleId} />
      )}
      <Dialog
        open={record !== undefined}
        onClose={() => setRecord(undefined)}
        maxWidth="sm"
        fullWidth
      >
        <DialogTitle>Set monthly KPA target</DialogTitle>
        <DialogContent>
          {error && <Alert severity="error">{error}</Alert>}
          <div className="dialog-fields">
            <Lookup
              field={{
                key: "plan",
                label: "Employee KPA assignment",
                lookup: "/performance/plans",
                required: true,
              }}
              value={plan}
              onChange={setPlan}
            />
            <TextField
              select
              label="Reporting period"
              value={period}
              onChange={(e) => setPeriod(e.target.value)}
            >
              <MenuItem value="">Select period</MenuItem>
              {reporting.cycles
                .find((c) => c.id === reporting.cycleId)
                ?.periods.map((p) => (
                  <MenuItem key={p.id} value={p.id}>
                    {String(p.start_date)}
                  </MenuItem>
                ))}
            </TextField>
            <TextField
              label="Target value"
              value={value}
              onChange={(e) => setValue(e.target.value)}
            />
            <TextField
              label="Target rationale"
              multiline
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
          </div>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setRecord(undefined)}>Cancel</Button>
          <Button
            variant="contained"
            disabled={!plan || !period || !value || reason.trim().length < 3}
            onClick={async () => {
              try {
                await api.post("/performance/targets", {
                  plan_id: plan,
                  period_id: period,
                  value,
                  reason,
                  version: record?.version,
                });
                setRecord(undefined);
                cache.invalidateQueries();
              } catch (e) {
                setError(errorMessage(e));
              }
            }}
          >
            Save target
          </Button>
        </DialogActions>
      </Dialog>
    </>
  );
}
