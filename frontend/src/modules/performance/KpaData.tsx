import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { MenuItem, TextField } from "@mui/material";
import { get } from "../../api/client";
import { useAuth } from "../../context/AuthContext";
import { useReporting } from "../../context/ReportingContext";
import type { Page, RecordRow } from "../../types";
export const workflow = "/performance/workflow";
export async function allRows(
  endpoint: string,
  params: Record<string, unknown>,
) {
  const rows: RecordRow[] = [];
  for (let page = 1; ; page++) {
    const result = await get<Page<RecordRow>>(endpoint, {
      ...params,
      page,
      page_size: 100,
    });
    rows.push(...result.items);
    if (rows.length >= result.total || !result.items.length) return rows;
  }
}
export function useKpaData() {
  const reporting = useReporting(),
    auth = useAuth();
  const [employee, setEmployee] = useState(""),
    [project, setProject] = useState("");
  const plansQuery = useQuery({
    queryKey: ["kpa-plans", auth.user?.id, reporting.cycleId],
    enabled: !!auth.user && !!reporting.cycleId,
    refetchInterval: 30000,
    queryFn: () =>
      allRows(workflow + "/my-plans", { cycle_id: reporting.cycleId }),
  });
  const monthlyQuery = useQuery({
    queryKey: [
      "kpa-monthly",
      auth.user?.id,
      reporting.cycleId,
      reporting.periodId,
    ],
    enabled: !!auth.user && !!reporting.cycleId,
    refetchInterval: 10000,
    refetchOnMount: "always",
    refetchOnWindowFocus: true,
    queryFn: () =>
      allRows(workflow + "/my-monthly", {
        cycle_id: reporting.cycleId,
        period_id: reporting.periodId || undefined,
      }),
  });
  const plans = plansQuery.data || [],
    monthly = monthlyQuery.data || [];
  const employees = Array.from(
    new Map(
      plans.map((p) => [
        String(p.employee_id),
        `${p.employee_name} · ${p.employee_number}`,
      ]),
    ).entries(),
  );
  if (
    auth.user?.employee_id &&
    !employees.some(([id]) => id === auth.user?.employee_id)
  )
    employees.unshift([auth.user.employee_id, auth.user.full_name]);
  const chosen = employees.some(([id]) => id === employee)
    ? employee
    : auth.user?.employee_id || employees[0]?.[0] || "";
  const projects = Array.from(
    new Map(
      plans
        .filter((p) => p.employee_id === chosen && p.project_id)
        .map((p) => [String(p.project_id), String(p.project_name)]),
    ).entries(),
  );
  const rows = plans.filter(
    (p) => p.employee_id === chosen && (!project || p.project_id === project),
  );
  const cycle = reporting.cycles.find((c) => c.id === reporting.cycleId);
  const periods = (cycle?.periods || [])
    .slice()
    .sort((a, b) => String(a.start_date).localeCompare(String(b.start_date)));
  const records = new Map(
    monthly.map((r) => [`${r.plan_id}:${String(r.month).slice(0, 7)}`, r]),
  );
  return {
    reporting,
    auth,
    employees,
    chosen,
    setEmployee,
    project,
    setProject,
    projects,
    rows,
    cycle,
    periods,
    records,
    error: plansQuery.error || monthlyQuery.error,
    loading: plansQuery.isLoading || monthlyQuery.isLoading,
  };
}
export function KpaFilters({
  data,
  month = false,
}: {
  data: ReturnType<typeof useKpaData>;
  month?: boolean;
}) {
  const { reporting } = data;
  return (
    <div className="kpa-selection">
      <TextField
        select
        label="Financial Year"
        value={reporting.cycleId}
        onChange={(e) => reporting.setCycleId(e.target.value)}
      >
        {reporting.cycles.map((c) => (
          <MenuItem key={c.id} value={c.id}>
            {c.name}
          </MenuItem>
        ))}
      </TextField>
      {month && (
        <TextField
          select
          label="Month"
          value={
            data.periods.some((p) => p.id === reporting.periodId)
              ? reporting.periodId
              : ""
          }
          onChange={(e) => reporting.setPeriodId(e.target.value)}
        >
          {data.periods.map((p) => (
            <MenuItem key={p.id} value={p.id}>
              {monthName(String(p.start_date))}
            </MenuItem>
          ))}
        </TextField>
      )}
      {data.employees.length > 1 && (
        <TextField
          select
          label="Employee"
          value={data.chosen}
          onChange={(e) => {
            data.setEmployee(e.target.value);
            data.setProject("");
          }}
        >
          {data.employees.map(([id, name]) => (
            <MenuItem key={id} value={id}>
              {name}
            </MenuItem>
          ))}
        </TextField>
      )}
      {/* No Project filter: KPA screens do not depend on project selection (2026-11-17). */}
    </div>
  );
}
export function monthName(date: string) {
  return new Date(date + "T00:00:00").toLocaleDateString("en-IN", {
    month: "long",
    year: "numeric",
  });
}
export function displayStatus(row?: RecordRow) {
  if (!row || row.actual === null) return "Not Updated";
  if (
    ["Submitted", "Resubmitted", "Under Review", "Approved", "Locked"].includes(
      String(row.status),
    )
  )
    return "Completed";
  return Number(row.valid_evidence_count ?? row.evidence_count) === 0
    ? "Evidence Pending"
    : "Draft";
}

/** Return the assigned sheet target for a financial-year month. */
export function sheetTarget(plan: RecordRow, month: string): string | null {
  const values = plan.sheet_months;
  if (!month || !Array.isArray(values)) return null;
  const index = (Number(month.slice(5, 7)) + 8) % 12;
  const value = values[index];
  return value == null ? null : String(value);
}
