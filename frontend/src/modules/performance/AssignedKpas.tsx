import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Alert, Tabs, Tab } from "@mui/material";
import { get, errorMessage } from "../../api/client";
import { useReporting } from "../../context/ReportingContext";
import { EnterpriseTable } from "../../components/EnterpriseTable";
import { Heading, MonthlyWorkspace } from "./EnterprisePage";
import type { Page, RecordRow } from "../../types";

export function EmployeeWorkspace() {
  const [view, setView] = useState(0);
  return (
    <>
      <Tabs
        value={view}
        onChange={(_, v) => setView(v)}
        aria-label="Employee KPA workspace"
      >
        <Tab label="My KPA" />
        <Tab label="Monthly Update & Evidence" />
      </Tabs>
      {view === 0 ? <AssignedKpas /> : <MonthlyWorkspace mode="entry" />}
    </>
  );
}
function AssignedKpas() {
  const reporting = useReporting();
  const [page, setPage] = useState(0),
    [size, setSize] = useState(20);
  const { data, error } = useQuery({
    queryKey: ["assigned-reference", reporting.cycleId, page, size],
    queryFn: () =>
      get<Page<RecordRow>>("/performance/plans", {
        cycle_id: reporting.cycleId || undefined,
        page: page + 1,
        page_size: size,
      }),
  });
  return (
    <>
      <Heading
        title="My KPA"
        description="Your assigned KPAs, projects and units for the selected financial year."
      />
      {error && <Alert severity="error">{errorMessage(error)}</Alert>}
      <div className="content-card">
        <EnterpriseTable
          columns={[
            { key: "kpa_code", label: "KPA Code" },
            { key: "kpa_name", label: "KPA Description" },
            { key: "project_name", label: "Project" },
            { key: "unit_name", label: "UoM" },
            { key: "weightage", label: "Weightage (%)" },
            { key: "effective_from", label: "Effective From" },
            { key: "effective_to", label: "Effective To" },
          ]}
          rows={(data?.items || []).map((r) => ({
            ...r,
            kpa_name: r.kpa_name || r.kpa_description,
          }))}
          total={data?.total || 0}
          page={page}
          pageSize={size}
          onPage={setPage}
          onPageSize={setSize}
        />
      </div>
    </>
  );
}
