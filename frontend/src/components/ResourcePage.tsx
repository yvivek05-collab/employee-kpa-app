import { EmployeeTableTransfer } from "../modules/admin/EmployeeTableTransfer";
import { DeleteEmployeeButton } from "../modules/admin/DeleteEmployeeButton";
import { EmployeeReportingPanel } from "../modules/admin/EmployeeReportingPanel";
import { useEffect, useState } from "react";
import {
  Alert,
  Autocomplete,
  Button,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  MenuItem,
  Popover,
  Snackbar,
  TextField,
} from "@mui/material";
import { Building2, ChevronDown, ClipboardCheck, Network, Pencil, Plus, UserRoundCheck, UsersRound, X } from "lucide-react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { api, get, errorMessage } from "../api/client";
import { useAuth } from "../context/AuthContext";
import type { RecordRow, Page } from "../types";
import { DataTable, type Column } from "./DataTable";
export interface Field {
  key: string;
  label: string;
  type?:
    "text" | "date" | "email" | "number" | "select" | "lookup" | "password";
  required?: boolean;
  options?: string[];
  lookup?: string;
  min?: number;
  max?: number;
  default?: string | number;
}
export interface Resource {
  title: string;
  eyebrow: string;
  description: string;
  endpoint: string;
  permission: string;
  editPermission?: string;
  columns: Column[];
  fields: Field[];
  detail?: "history" | "periods";
  readonly?: boolean;
  createOnly?: boolean;
}
export function Lookup({
  field,
  value,
  onChange,
}: {
  field: Field;
  value: string;
  onChange: (value: string) => void;
}) {
  const [search, setSearch] = useState("");
  const { data } = useQuery({
    queryKey: ["lookup", field.lookup, search],
    queryFn: async () => {
      // Organisation masters (departments, designations…) are loaded in full so the saved
      // value always shows its name, not its ID, when a record is edited.
      if (!field.lookup?.startsWith('/organization-nodes')) return get<Page<RecordRow>>(field.lookup!, {search,page_size:30});
      const items:RecordRow[]=[];
      for(let page=1;;page++){
        const result=await get<Page<RecordRow>>(field.lookup!,{search,page,page_size:100});
        items.push(...result.items);
        if(items.length>=result.total||!result.items.length)return {...result,items};
      }
    },
  });
  const options = data?.items || [];
  const selected =
    options.find((r) => r.id === value) ||
    (value ? { id: value, name: value } : null);
  return (
    <Autocomplete
      options={options}
      value={selected}
      filterOptions={(v) => v}
      isOptionEqualToValue={(a, b) => a.id === b.id}
      getOptionLabel={(r) => String(r.full_name || r.name || r.id)}
      onInputChange={(_, v, reason) => {
        if (reason === "input") setSearch(v);
      }}
      onChange={(_, v) => onChange(v?.id || "")}
      renderInput={(params) => (
        <TextField {...params} label={field.label} required={field.required} />
      )}
    />
  );
}
export function ResourcePage({
  config,
  actions,
  autoCreate = false,
}: {
  config: Resource;
  actions?: React.ReactNode;
  autoCreate?: boolean;
}) {
  const [page, setPage] = useState(0),
    [pageSize, setPageSize] = useState(20),
    [search, setSearch] = useState(""),
    [descending, setDescending] = useState(false);
  const [departmentId, setDepartmentId] = useState("");
  const [designationName, setDesignationName] = useState("");
  const [designationAnchor, setDesignationAnchor] = useState<HTMLElement | null>(null);
  const isEmployeeList = config.endpoint === "/employees";
  const [editing, setEditing] = useState<RecordRow | null | undefined>(
      undefined,
    ),
    [error, setError] = useState(""),
    [notice, setNotice] = useState("");
  const auth = useAuth(),
    cache = useQueryClient();
  const form = useForm<Record<string, unknown>>();
  const {
    data,
    isLoading,
    error: queryError,
    refetch,
  } = useQuery({
    queryKey: [config.endpoint, page, pageSize, search, descending, departmentId, designationName],
    queryFn: () =>
      get<Page<RecordRow>>(config.endpoint, {
        page: page + 1,
        page_size: pageSize,
        search,
        descending,
        ...(isEmployeeList && departmentId ? { department_id: departmentId } : {}),
        ...(isEmployeeList && designationName ? { designation_name: designationName } : {}),
      }),
  });
  const departments = useQuery({
    queryKey: ["employee-list-departments"],
    queryFn: async () => {
      const first = await get<Page<RecordRow>>("/organization-nodes", {kind:"department", page_size:100});
      const items = [...first.items];
      for(let page = 2; items.length < first.total; page++) {
        const next = await get<Page<RecordRow>>("/organization-nodes", {kind:"department", page, page_size:100});
        if (!next.items.length) break;
        items.push(...next.items);
      }
      return {total:first.total, items};
    },
    enabled: isEmployeeList && auth.can("organization.view", true),
  });
  const totalEmployees = useQuery({queryKey:["employee-list-total"],queryFn:()=>get<Page<RecordRow>>("/employees",{page_size:1}),enabled:isEmployeeList});
  const activeEmployees = useQuery({queryKey:["employee-list-active"],queryFn:()=>get<Page<RecordRow>>("/employees",{page_size:1,status:"Active"}),enabled:isEmployeeList});
  const employeeFacets = useQuery({
    queryKey:["employee-list-column-facets"],
    queryFn: async () => {
      const first = await get<Page<RecordRow>>("/employees", {page:1,page_size:100});
      const rows = [...first.items];
      for (let page = 2; rows.length < first.total; page++) {
        const next = await get<Page<RecordRow>>("/employees", {page,page_size:100});
        if (!next.items.length) break;
        rows.push(...next.items);
      }
      const uniqueColumn = (key:"department_name" | "designation_name") => {
        const names = new Map<string,string>();
        for (const row of rows) {
          const name = String(row[key] ?? "").trim();
          if (name) names.set(name.toLocaleLowerCase(), names.get(name.toLocaleLowerCase()) || name);
        }
        return [...names.values()].sort((a,b) => a.localeCompare(b));
      };
      return {departments:uniqueColumn("department_name"),designations:uniqueColumn("designation_name")};
    },
    enabled:isEmployeeList,
  });
  const detail = useQuery({
    queryKey: [config.endpoint, editing?.id, config.detail],
    queryFn: () =>
      get<unknown>(`${config.endpoint}/${editing!.id}/${config.detail}`),
    enabled: !!editing?.id && !!config.detail,
  });
  const canWrite =
    !config.readonly &&
    !(editing && config.createOnly) &&
    auth.can(
      editing ? config.editPermission || config.permission : config.permission,
      true,
    );
  useEffect(() => {
    const handler = (e: BeforeUnloadEvent) => {
      if (form.formState.isDirty) {
        e.preventDefault();
        e.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [form.formState.isDirty]);
  const open = (row: RecordRow | null) => {
    setError("");
    form.reset(
      Object.fromEntries(
        config.fields.map((f) => [
          f.key,
          typeof row?.[f.key] === "boolean"
            ? String(row?.[f.key])
            : (row?.[f.key] ?? f.default ?? ""),
        ]),
      ),
    );
    setEditing(row);
  };
  useEffect(() => {
    if (autoCreate && !config.readonly && auth.can(config.permission, true))
      open(null);
  }, [autoCreate, config, auth.user]);
  const close = () => {
    if (!form.formState.isDirty || window.confirm("Discard unsaved changes?"))
      setEditing(undefined);
  };
  const employeeColumns = isEmployeeList ? config.columns.map((column) => column.key === "full_name" ? {...column, render:(row:RecordRow) => {
    const name = String(row.full_name || "");
    const initials = name.split(/\s+/).slice(0,2).map(part => part[0] || "").join("").toUpperCase();
    return <span className="employee-name-cell"><span className="employee-avatar">{initials}</span><strong>{name}</strong></span>;
  }} : column) : config.columns;
  const pageActions = <div className={isEmployeeList ? "page-actions employee-list-actions" : "page-actions"}>
    {actions}
    {isEmployeeList && <EmployeeTableTransfer search={search} descending={descending} canUpload={auth.can("employee.create", true) && auth.control("onboarding")}/>}
    {!config.readonly && auth.can(config.permission, true) && (!isEmployeeList || auth.control("onboarding")) && (
      <Button variant="contained" startIcon={<Plus size={18} />} onClick={() => open(null)}>
        Add {({
          "/employees": "Employee",
          "/appraisal-cycles": "financial year",
          "/performance/directory": "KPA",
          "/performance/projects": "project",
          "/performance/roles": "business role",
          "/performance/units": "unit",
          "/performance/mappings": "role mapping",
          "/performance/role-assignments": "KPA assignment",
          "/performance/project-assignments": "project assignment",
          "/performance/workflow/project-mappings": "project KPA mapping",
          "/organization-nodes": "organisation master",
        } as Record<string, string>)[config.endpoint] || "record"}
      </Button>
    )}
  </div>;
  return (
    <>
      {isEmployeeList ? <><div className="employee-list-heading"><div className="employee-list-hero-icon"><UsersRound size={31}/></div><div className="employee-list-mobile-title"><span className="eyebrow">{config.eyebrow}</span><h1>{config.title}</h1><p className="muted">{config.description}</p></div><div className="employee-list-hero-art" aria-hidden="true"><Network size={40}/><ClipboardCheck size={70}/></div>{pageActions}</div><div className="employee-stat-grid">{[
        {label:"Total Employees",value:totalEmployees.data?.total,icon:<UsersRound/>,tone:"blue"},
        {label:"Departments",value:employeeFacets.data?.departments.length,icon:<Building2/>,tone:"green"},
        {label:"Designations",value:employeeFacets.data?.designations.length,icon:<Network/>,tone:"orange"},
        {label:"Active Employees",value:activeEmployees.data?.total,icon:<UserRoundCheck/>,tone:"violet"},
      ].map(stat => stat.label === "Designations" ? <button type="button" className={`employee-stat employee-stat-${stat.tone} employee-stat-button${designationName ? " is-filtered" : ""}`} key={stat.label} onClick={event => setDesignationAnchor(event.currentTarget)} aria-label="Show designations"><span className="employee-stat-icon">{stat.icon}</span><span><small>{stat.label}</small><strong>{stat.value?.toLocaleString() ?? "—"}</strong></span><ChevronDown size={17} className="employee-stat-chevron"/></button> : <div className={`employee-stat employee-stat-${stat.tone}`} key={stat.label}><span className="employee-stat-icon">{stat.icon}</span><span><small>{stat.label}</small><strong>{stat.value?.toLocaleString() ?? "—"}</strong></span></div>)}</div><Popover open={Boolean(designationAnchor)} anchorEl={designationAnchor} onClose={() => setDesignationAnchor(null)} anchorOrigin={{vertical:"bottom",horizontal:"left"}}><div className="employee-designation-list"><strong>Filter by designation</strong>{employeeFacets.data?.designations.length ? employeeFacets.data.designations.map(name => <button type="button" key={name} className={designationName === name ? "selected" : ""} onClick={() => {setDesignationName(designationName === name ? "" : name);setPage(0);setDesignationAnchor(null);}}>{name}{designationName === name ? "  ✓" : ""}</button>) : <span>No assigned designations</span>}</div></Popover></> : <div className="page-heading">
        <div>
          <span className="eyebrow">{config.eyebrow}</span>
          <h1>{config.title}</h1>
          <p className="muted">{config.description}</p>
        </div>
        {pageActions}
      </div>}
      <DataTable
        columns={employeeColumns}
        className={isEmployeeList ? "employee-list-table" : undefined}
        searchPlaceholder={isEmployeeList ? "Search by Personal No., employee name, email or mobile…" : undefined}
        rowActionIcon={isEmployeeList ? <Pencil size={14}/> : undefined}
        toolbarExtra={isEmployeeList ? <><TextField select size="small" aria-label="Filter by department" value={departmentId || "all"} onChange={event => {setDepartmentId(event.target.value === "all" ? "" : event.target.value);setPage(0);}} className="employee-department-filter"><MenuItem value="all">All Departments</MenuItem>{departments.data?.items.map(dept => <MenuItem key={String(dept.id)} value={String(dept.id)}>{String(dept.name)}</MenuItem>)}</TextField>{designationName && <Chip label={designationName} onDelete={() => {setDesignationName("");setPage(0);}} color="warning" variant="outlined"/>}</> : undefined}
        data={data}
        loading={isLoading}
        error={queryError ? errorMessage(queryError) : ""}
        page={page}
        pageSize={pageSize}
        search={search}
        setPage={setPage}
        setPageSize={setPageSize}
        setSearch={setSearch}
        refresh={() => refetch()}
        descending={descending}
        toggleSort={() => setDescending(!descending)}
        onRow={!config.readonly ? open : undefined}
        rowActions={
          config.endpoint === "/employees"
            ? (row) => auth.control("onboarding") ? <DeleteEmployeeButton employee={row} /> : null
            : undefined
        }
      />
      <Dialog
        open={editing !== undefined}
        onClose={close}
        maxWidth="md"
        fullWidth
      >
        <form
          onSubmit={form.handleSubmit(async (values) => {
            setError("");
            const payload: Record<string, unknown> = {};
            for (const field of config.fields) {
              const value = values[field.key];
              payload[field.key] = [
                "is_active",
                "evidence_required",
                "primary_project",
                "is_closed",
              ].includes(field.key)
                ? value === "true"
                : value === ""
                  ? field.required
                    ? ""
                    : null
                  : field.type === "number"
                    ? Number(value)
                    : value;
            }
            if (editing) payload.version = editing.version;
            if (
              editing &&
              !window.confirm(
                "Save these changes? Changes to status or reporting assignments are audited.",
              )
            )
              return;
            try {
              if (editing)
                await api.put(`${config.endpoint}/${editing.id}`, payload);
              else await api.post(config.endpoint, payload);
              await cache.invalidateQueries();
              setEditing(undefined);
              setNotice("Record saved successfully");
            } catch (e) {
              setError(errorMessage(e));
            }
          })}
        >
          <DialogTitle>
            {config.endpoint === "/employees"
              ? editing
                ? "Employee details"
                : "Add employee"
              : editing
                ? "Record details"
                : `Add ${config.title.toLowerCase()}`}
            <Button
              aria-label="Close dialog"
              onClick={close}
              sx={{ float: "right", minWidth: 32 }}
            >
              <X size={20} />
            </Button>
          </DialogTitle>
          <DialogContent>
            {config.endpoint === "/employees" && (
              <Alert severity="info" sx={{ mb: 2 }}>
                {editing
                  ? "Reporting officers 1 and 2 can be changed below; the change takes effect once the organisation structure version is approved and published."
                  : "After saving, the employee can sign in with the SAIL Personal Number as login ID and first password. Reporting officers are set in Organisation Structure or by editing the employee."}
              </Alert>
            )}
            {error && (
              <Alert severity="error" sx={{ mb: 2 }}>
                {error}
              </Alert>
            )}
            <div className="form-grid">
              {config.fields.map((field) =>
                field.type === "lookup" ? (
                  <Lookup
                    key={field.key}
                    field={field}
                    value={String(form.watch(field.key) || "")}
                    onChange={(v) =>
                      form.setValue(field.key, v, { shouldDirty: true })
                    }
                  />
                ) : (
                  <TextField
                    key={field.key}
                    label={field.label}
                    type={
                      field.type === "select" ? "text" : field.type || "text"
                    }
                    select={field.type === "select"}
                    required={field.required}
                    disabled={!canWrite}
                    {...form.register(field.key)}
                    value={form.watch(field.key) ?? ""}
                    slotProps={{
                      inputLabel: { shrink: true },
                      htmlInput: {
                        min: field.min,
                        max: field.max,
                        maxLength: field.type === "password" ? 256 : 2000,
                      },
                    }}
                  >
                    {field.options
                      // A financial year must be created as Draft; it is opened by editing it afterwards.
                      ?.filter((option) => editing || config.endpoint !== "/appraisal-cycles" || field.key !== "status" || option === "Draft")
                      .map((option) => (
                      <MenuItem key={option} value={option}>
                        {option}
                      </MenuItem>
                    ))}
                  </TextField>
                ),
              )}
            </div>
            {isEmployeeList && editing?.id && auth.can("performance.manage", true) && (
              <EmployeeReportingPanel employeeId={String(editing.id)} />
            )}
            {editing && config.detail && (
              <div className="details">
                <h3>
                  {config.detail === "history"
                    ? "Assignment history"
                    : "Submission periods"}
                </h3>
                {detail.isLoading && <p>Loading details…</p>}
                {detail.error && (
                  <Alert severity="error">{errorMessage(detail.error)}</Alert>
                )}
                {detail.data ? (
                  <div className="detail-list">
                    {(Array.isArray(detail.data)
                      ? detail.data
                      : (detail.data as Page<RecordRow>).items
                    ).map((r: RecordRow) => (
                      <div key={r.id}>
                        <strong>
                          {String(r.start_date || r.effective_from)}
                        </strong>
                        <span>
                          {" "}
                          → {String(r.end_date || r.effective_to || "Current")}
                        </span>
                        <p>
                          {String(
                            r.reason ||
                              `Submission deadline: ${r.submission_deadline} · Grace: ${r.grace_deadline}`,
                          )}
                        </p>
                      </div>
                    ))}
                  </div>
                ) : null}
              </div>
            )}
          </DialogContent>
          <DialogActions>
            <Button onClick={close}>Cancel</Button>
            {canWrite && (
              <Button
                variant="contained"
                type="submit"
                disabled={form.formState.isSubmitting}
              >
                Save record
              </Button>
            )}
          </DialogActions>
        </form>
      </Dialog>
      <Snackbar
        open={!!notice}
        autoHideDuration={4000}
        onClose={() => setNotice("")}
        message={notice}
      />
    </>
  );
}
export function statusColumn(key = "status"): Column {
  return {
    key,
    label: "Status",
    render: (r) => (
      <Chip
        size="small"
        label={String(r[key])}
        color={
          ["Active", "Open"].includes(String(r[key])) ? "success" : "default"
        }
        variant="outlined"
      />
    ),
  };
}
