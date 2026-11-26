import { useRef, useState } from "react";

import {

  Alert,

  Button,

  Chip,

  Dialog,

  DialogActions,

  DialogContent,

  DialogTitle,

  MenuItem,



  TextField,

} from "@mui/material";

import { useSearchParams } from "react-router-dom";

import { useQuery, useQueryClient } from "@tanstack/react-query";

import { api, get, errorMessage } from "../../api/client";

import { Lookup, type Field } from "../../components/ResourcePage";

import type { RecordRow } from "../../types";

import { AddHierarchyLevel } from "./AddHierarchyLevel";
import { EmployeeHierarchy } from "./EmployeeHierarchy";
import { StructureApprovers, StructureEditors, ReportingChangeLog } from "./StructureGovernance";

import { useAuth } from "../../context/AuthContext";

import { download } from "../../api/download";
import { Building2, CheckCircle2, Clock3, Layers3, Network, Plus, UploadCloud, UsersRound, UserRoundX } from "lucide-react";

type Snapshot = {

  structure: RecordRow;

  nodes: RecordRow[];

  positions: RecordRow[];

  assignments: RecordRow[];

  reporting: RecordRow[];

};

type Editor = { kind: string; row?: RecordRow; action?: string };

const localDate = () => new Date().toLocaleDateString("en-CA");

type Person = { id: string; name: string; employee_number: string } | null;
type Change = { employee: Person; changes: string[]; old_manager: Person; new_manager: Person; old_secondary_manager: Person; new_secondary_manager: Person; old_responsibilities: string[]; new_responsibilities: string[] };

/** What this version changes compared with the chart in effect, for the approver. */
function VersionChanges({ structureId, version }: { structureId: string; version: number }) {
  const query = useQuery({
    queryKey: ["structure-changes", structureId, version],
    queryFn: () => get<{ base: { number: number; effective_from: string } | null; changes: Change[] }>(`/performance/structures/${structureId}/changes`),
  });
  const who = (p: Person) => (p ? `${p.name} (${p.employee_number})` : "—");
  if (query.error) return <Alert severity="error">{errorMessage(query.error)}</Alert>;
  if (!query.data?.base) return null;
  return (
    <section className="content-card" style={{ margin: "12px 0" }}>
      <h3 style={{ marginTop: 0 }}>Changes for approval · compared with published V{query.data.base.number} (effective {query.data.base.effective_from})</h3>
      {!query.data.changes.length ? <p className="muted">No reporting or responsibility changes in this version.</p> : (
        <div className="table-scroll"><table className="preview-table"><thead><tr><th>Employee</th><th>Change</th><th>Reporting officer 1</th><th>Reporting officer 2</th><th>Responsibilities</th></tr></thead><tbody>
          {query.data.changes.map(c => <tr key={c.employee?.id}>
            <td>{who(c.employee)}</td>
            <td>{c.changes.map(x => <Chip key={x} size="small" label={x} sx={{ mr: .5, mb: .5 }} />)}</td>
            <td>{c.changes.includes("Reporting officer 1") ? <>{who(c.old_manager)} → <strong>{who(c.new_manager)}</strong></> : who(c.new_manager)}</td>
            <td>{c.changes.includes("Reporting officer 2") ? <>{who(c.old_secondary_manager)} → <strong>{who(c.new_secondary_manager)}</strong></> : who(c.new_secondary_manager)}</td>
            <td>{c.changes.includes("Responsibilities") ? `${c.old_responsibilities.length} → ${c.new_responsibilities.length} item(s)` : `${c.new_responsibilities.length} item(s)`}</td>
          </tr>)}
        </tbody></table></div>
      )}
      <p className="muted" style={{ marginBottom: 0 }}>Approve version accepts all changes above; Return to draft rejects them and the published chart stays in effect.</p>
    </section>
  );
}

export function StructureDesigner() {

  const { can, control, user } = useAuth();

  // Creating / editing the structure: Admin and the employees Admin nominated (Structure Editors).
  // Chart editing can be switched off for Company Admins by the platform Super Admin.
  const administrator = (can("performance.manage", true) || !!user?.structure_editor) && control("org_chart_manage");
  // Structure approvers (e.g. ED Projects) approve or return versions; administrators keep override.
  const approver = administrator || can("structure.approve");

  const [addHierarchy, setAddHierarchy] = useState(false);
  const [deleteVersion, setDeleteVersion] = useState(false);

  const [deleteReason, setDeleteReason] = useState("");

  const [hierarchyDirty, setHierarchyDirty] = useState(false);

  const [searchParams] = useSearchParams();

  const cache = useQueryClient(),

    chart = useRef<HTMLDivElement>(null);

  const [actionsHost, setActionsHost] = useState<HTMLDivElement | null>(null);
  const [key, setKey] = useState(""),

    [tab, setTab] = useState(

      administrator && searchParams.get("tab") === "reporting" ? "reporting" : "employees",

    ),

    [asOf] = useState(""),

    [search, setSearch] = useState(""),

    [zoom, setZoom] = useState(1),

    [editor, setEditor] = useState<Editor | null>(null),

    [values, setValues] = useState<Record<string, string>>({}),

    [error, setError] = useState(""),

    [busy, setBusy] = useState(false),

    [collapsed, setCollapsed] = useState<string[]>([]);

  const versions = useQuery({

    queryKey: ["structure-versions"],

    queryFn: () => get<RecordRow[]>("/performance/structures"),

  });

  const selected = key || versions.data?.[0]?.id || "";

  const query = useQuery({

    queryKey: ["structure", selected, asOf],

    queryFn: () =>

      get<Snapshot>(`/performance/structures/${selected}`, {

        as_of: asOf || undefined,

      }),

    enabled: !!selected,

  });
  const hierarchySummary = useQuery({
    queryKey: ["employee-hierarchy", selected, asOf],
    queryFn: () => get<{people: {employee_id:string;manager_id:string|null}[];directory:{employees:{id:string;department_id:string|null}[]}}>(`/performance/structures/${selected}/hierarchy`, {as_of:asOf || undefined}),
    enabled: !!selected,
  });

  const levels = useQuery({

    queryKey: ["structure-levels"],

    queryFn: () => get<RecordRow[]>("/performance/structures/levels"),

    enabled: administrator,

  });

  const history = useQuery({

    queryKey: ["structure-history", selected, query.data?.structure.version],

    queryFn: () =>

      get<RecordRow[]>(`/performance/structures/${selected}/history`),

    enabled: !!selected && tab === "history",

  });

  const data = query.data,

    draft = administrator && data?.structure.status === "Draft";
  // Published charts are edited through a dated draft copy (approval workflow unchanged).
  const openDraft = versions.data?.find(v => ["Draft", "Pending Approval", "Approved"].includes(String(v.status)));
  const editInDraft = async () => {
    if (openDraft) { setKey(openDraft.id); setTab("employees"); return; }
    const taken = new Set((versions.data || []).filter(v => v.status === "Published").map(v => String(v.effective_from)));
    const day = new Date();
    const iso = () => `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
    while (taken.has(iso())) day.setDate(day.getDate() + 1);
    setBusy(true); setError("");
    try {
      const created = await api.post("/performance/structures", { effective_from: iso(), reason: `Draft copy of V${String(data?.structure.number)} for editing`, source_id: selected });
      setKey(created.data.data.id); setTab("employees");
      await cache.invalidateQueries();
    } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
  const summaryPeople = hierarchySummary.data?.people || [];
  const summaryEmployees = hierarchySummary.data?.directory.employees || [];
  const summaryLevels = new Map(summaryPeople.map(person => [person.employee_id, person.manager_id]));
  const reportingDepth = (id:string) => {
    let depth = 1, manager = summaryLevels.get(id), seen = new Set([id]);
    while (manager && summaryLevels.has(manager) && !seen.has(manager)) {seen.add(manager); depth++; manager = summaryLevels.get(manager);}
    return depth;
  };
  const reportingLevels = summaryPeople.length ? Math.max(...summaryPeople.map(person => reportingDepth(person.employee_id))) : 0;
  const vacantPositions = data?.positions.filter(position => !data.assignments.some(assignment => assignment.position_id === position.id)).length;

  const text = (key: string, label: string, required = true): Field => ({

    key,

    label,

    required,

  });

  const dateFields: Field[] = [

    {

      key: "effective_from",

      label: "Effective from",

      type: "date",

      required: true,

      default: String(data?.structure.effective_from || localDate()),

    },

    { key: "effective_to", label: "Effective to", type: "date" },

  ];

  const employee = (key: string, label: string, required = false): Field => ({

    key,

    label,

    type: "lookup",

    lookup: "/employees",

    required,

  });

  const local = (key: string, label: string, required = false): Field => ({

    key,

    label,

    type: "select",

    required,

  });

  const fields: Record<string, Field[]> = {

    version: [
      employee("head_employee_id", "Head Position · Employee / SAIL Personal No.", true),

      {

        key: "effective_from",

        label: "Effective from",

        type: "date",

        required: true,

        default: localDate(),

      },

      text("reason", "Change reason"),

    ],

    action: [text("reason", "Decision reason")],

    levels: [

      text("code", "Level code"),

      text("name", "Level name"),

      {

        key: "level_order",

        label: "Order",

        type: "number",

        default: 1,

        required: true,

      },

    ],

    nodes: [

      text("code", "Node code"),

      text("name", "Node name"),

      local("type_id", "Level type", true),

      local("parent_id", "Parent node"),

      employee("head_id", "Head employee"),

      text("description", "Description", false),

      {

        key: "display_order",

        label: "Display order",

        type: "number",

        default: 0,

      },

      ...dateFields,

      {

        key: "is_active",

        label: "Active",

        type: "select",

        options: ["true", "false"],

        default: "true",

      },

      text("reason", "Change reason"),

    ],

    positions: [

      text("code", "Position code"),

      text("name", "Position name"),

      local("node_id", "Organization node", true),

      local("reports_to_id", "Reports to position"),

      text("position_type", "Position type", false),

      {

        key: "sanctioned_strength",

        label: "Sanctioned strength",

        type: "number",

        min: 1,

        default: 1,

        required: true,

      },

      ...dateFields,

      text("reason", "Change reason"),

    ],

    assignments: [

      local("position_id", "Position", true),

      employee("employee_id", "Employee", true),

      {

        key: "assignment_type",

        label: "Assignment type",

        type: "select",

        options: ["Primary", "Additional Charge"],

        default: "Primary",

        required: true,

      },

      ...dateFields,

      text("order_reference", "Order reference", false),

      text("remarks", "Remarks", false),

      text("reason", "Change reason"),

    ],

    reporting: [

      employee("employee_id", "Employee", true),

      employee("manager_id", "Officer", true),

      {

        key: "relationship_type",

        label: "Relationship",

        type: "select",

        options: [

          "REPORTING_OFFICER",

          "REVIEWING_OFFICER",

          "FUNCTIONAL_MANAGER",

          "PROJECT_MANAGER",

          "DEPARTMENT_HEAD",

        ],

        default: "REPORTING_OFFICER",

        required: true,

      },

      ...dateFields,

      text("reason", "Change reason"),

    ],

  };

  const options = (field: string) =>

    field === "type_id"

      ? levels.data || []

      : ["node_id", "parent_id"].includes(field)

        ? data?.nodes || []

        : data?.positions || [];

  const open = (

    kind: string,

    row?: RecordRow,

    overrides: Record<string, string> = {},

    action?: string,

  ) => {

    setEditor({ kind, row, action });

    setError("");

    setValues({

      ...Object.fromEntries(

        fields[kind].map((f) => [

          f.key,

          String(row?.[f.key] ?? f.default ?? ""),

        ]),

      ),

      ...overrides,

    });

  };

  const save = async () => {

    if (!editor) return;

    setBusy(true);

    setError("");

    try {

      const payload: Record<string, unknown> = {};

      for (const f of fields[editor.kind])

        payload[f.key] =

          values[f.key] === ""

            ? null

            : f.key === "is_active"

              ? values[f.key] === "true"

              : f.type === "number"

                ? Number(values[f.key])

                : values[f.key];

      if (!["version", "levels"].includes(editor.kind))

        payload.version = data?.structure.version;

      if (editor.kind === "version") payload.source_id = selected || null;

      if (editor.kind === "positions" && !payload.position_type)

        payload.position_type = "Other";

      let url = "/performance/structures";

      if (editor.kind === "levels") url += "/levels";

      else if (editor.kind === "action")

        url += `/${selected}/actions/${editor.action}`;

      else if (editor.kind !== "version")

        url += `/${selected}/${editor.kind}${editor.row ? `/${editor.row.id}` : ""}`;

      const result = editor.row

        ? await api.put(url, payload)

        : await api.post(url, payload);

      if (editor.kind === "version") setKey(result.data.data.id);

      setEditor(null);

      await cache.invalidateQueries();

    } catch (e) {

      setError(errorMessage(e));

    } finally {

      setBusy(false);

    }

  };

  const node = (row: RecordRow): React.ReactNode => {

    const children = data?.nodes.filter((n) => n.parent_id === row.id) || [];

    const hit =

      search &&

      `${row.name} ${row.code}`.toLowerCase().includes(search.toLowerCase());

    return (

      <li key={row.id}>

        <div

          className={`org-node ${hit ? "highlight" : ""}`}

          draggable={draft && !asOf}

          onDragStart={(e) => e.dataTransfer.setData("text/plain", row.id)}

          onDragOver={(e) => {

            if (draft && !asOf) e.preventDefault();

          }}

          onDrop={(e) => {

            e.preventDefault();

            const source = data?.nodes.find(

              (n) => n.id === e.dataTransfer.getData("text/plain"),

            );

            if (source && source.id !== row.id)

              open("nodes", source, { parent_id: row.id, reason: "" });

          }}

        >

          <small>

            {String(row.type_name)} · {String(row.code)}

          </small>

          <button onClick={() => draft && open("nodes", row)} disabled={!draft}>

            <strong>{String(row.name)}</strong>

          </button>

          {row.head_name ? <span>{String(row.head_name)}</span> : null}

          {children.length > 0 && (

            <Button

              size="small"

              onClick={() =>

                setCollapsed(

                  collapsed.includes(row.id)

                    ? collapsed.filter((id) => id !== row.id)

                    : [...collapsed, row.id],

                )

              }

            >

              {collapsed.includes(row.id) ? "Expand" : "Collapse"}

            </Button>

          )}

        </div>

        {children.length > 0 && (!collapsed.includes(row.id) || !!search) && (

          <ul>{children.map(node)}</ul>

        )}

      </li>

    );

  };

  const records =

    tab === "history"

      ? history.data || []

      : data?.[tab as keyof Omit<Snapshot, "structure">] || [];

  return (

    <section className="organisation-design" data-page-title="Organization Structure" data-page-description="Manage organisational hierarchy, reporting relationships and employee responsibilities.">

      <div className="organisation-mobile-heading"><h1>Organization Structure</h1><p>Manage organisational hierarchy, reporting relationships and employee responsibilities.</p></div>
      <div className="organisation-design-header">
      <div className="organisation-primary-actions">
        {administrator && <Button disabled={hierarchyDirty || (!!selected && !draft)} onClick={() => setAddHierarchy(true)} variant="contained" startIcon={<Plus size={15}/>}>Add Hierarchy Level</Button>}
        {administrator && <Button disabled={hierarchyDirty} onClick={() => open("version")} startIcon={<Layers3 size={15}/>}>{selected ? "New Version" : "Create Structure"}</Button>}
        {administrator && <Button disabled={hierarchyDirty || data?.structure.status !== "Approved"} onClick={() => open("action", undefined, {}, "publish")} startIcon={<UploadCloud size={15}/>}>Publish Version</Button>}
        {administrator && <Button disabled={!data || hierarchyDirty} onClick={() => setTab("history")} startIcon={<Clock3 size={15}/>}>Version History</Button>}
      </div>
      </div>

      <div className="organisation-summary-grid">
        {[
          {label:"Total Employees",value:hierarchySummary.data ? summaryEmployees.length : undefined,icon:<UsersRound/>,tone:"blue"},
          {label:"Departments / Units",value:hierarchySummary.data ? new Set(summaryEmployees.map(employee => employee.department_id).filter(Boolean)).size : undefined,icon:<Building2/>,tone:"green"},
          {label:"Reporting Levels",value:hierarchySummary.data ? reportingLevels : undefined,icon:<Network/>,tone:"orange"},
          {label:"Vacant Positions",value:vacantPositions,icon:<UserRoundX/>,tone:"violet"},
          {label:"Current Version",value:data ? `v${String(data.structure.number)}` : undefined,detail:data ? String(data.structure.status) : "",icon:<Layers3/>,tone:"cyan"},
        ].map(card => <div className={`organisation-summary-card organisation-summary-${card.tone}`} key={card.label}><span className="organisation-summary-icon">{card.icon}</span><span><small>{card.label}</small><strong>{card.value ?? "—"}</strong>{card.detail && <em><CheckCircle2 size={12}/>{card.detail}</em>}</span></div>)}
      </div>

      {(error && !editor) || query.error || versions.error ? (

        <Alert severity="error">

          {error || errorMessage(query.error || versions.error)}

        </Alert>

      ) : null}

      <div className="organisation-command-panel">
      <div className="performance-toolbar structure-controls-row">
        <TextField

          size="small"
          sx={{ width: 215 }}

          select

          disabled={hierarchyDirty}

          label="Saved structure version · date"

          value={selected}

          onChange={(e) => {

            setKey(e.target.value);

            setCollapsed([]);

          }}

        >

          {versions.data?.map((v) => (

            <MenuItem key={v.id} value={v.id}>

              V{String(v.number)} · {String(v.status)} ·{" "}

              {String(v.effective_from)}

            </MenuItem>

          ))}

        </TextField>

        {data && (
          <TextField
            select
            label="Organisation Structure section"
            value={tab}
            onChange={e => setTab(e.target.value)}
            disabled={hierarchyDirty}
            size="small"
            sx={{width:255}}
            helperText={hierarchyDirty ? 'Save or cancel chart changes before switching sections.' : undefined}
          >
            <MenuItem value="employees">Structural hierarchy (employee chart)</MenuItem>
            {administrator && <MenuItem value="nodes">Units &amp; Departments</MenuItem>}
            {administrator && <MenuItem value="positions">Positions</MenuItem>}
            {administrator && <MenuItem value="assignments">Employee Positions</MenuItem>}
            {administrator && <MenuItem value="reporting">Reporting Hierarchy</MenuItem>}
            {administrator && <MenuItem value="history">Structure History</MenuItem>}
            {administrator && <MenuItem value="editors">Structure Editors</MenuItem>}
            {approver && <MenuItem value="approvers">Structure Approvers</MenuItem>}
            {approver && <MenuItem value="changelog">Reporting Change Log</MenuItem>}
          </TextField>
        )}

        {data && <><Chip label={String(data.structure.status)} />{administrator && <Button color="error" disabled={hierarchyDirty} onClick={() => setDeleteVersion(true)}>Delete saved version</Button>}</>}

        {data && (
          <>



            {draft && !hierarchyDirty && (

              <Button onClick={() => open("action", undefined, {}, "submit")}>

                Submit for approval

              </Button>

            )}

            {approver && data.structure.status === "Pending Approval" && (

              <>

                <Button

                  onClick={() => open("action", undefined, {}, "approve")}

                >

                  Approve version

                </Button>

                <Button onClick={() => open("action", undefined, {}, "reject")}>

                  Return to draft

                </Button>

              </>

            )}

            {administrator && !["employees", "approvers", "editors", "changelog"].includes(tab) && ["pdf", "png", "svg", "xlsx", "csv"].map((format) => (

              <Button

                key={format}

                onClick={() =>

                  download(

                    `/performance/structures/${selected}/export/${format}${asOf ? `?as_of=${asOf}` : ""}`,

                    `organization-structure.${format}`,

                  ).catch((e) => setError(errorMessage(e)))

                }

              >

                {format.toUpperCase()}

              </Button>

            ))}

          </>
        )}

      </div>
      <div className="organisation-chart-actions" ref={setActionsHost}/>
      </div>

      {data && (

        <>





          {draft && !["history", "employees", "approvers", "editors", "changelog"].includes(tab) && (

            <Button sx={{ my: 2 }} variant="outlined" onClick={() => open(tab)}>

              Add{" "}

              {tab === "nodes"

                ? "node"

                : tab === "assignments"

                  ? "employee position"

                  : tab === "reporting"

                    ? "reporting relationship"

                    : "position"}

            </Button>

          )}

          {administrator && tab === "nodes" && <Button onClick={() => open("levels")}>Configure unit type</Button>}
          {approver && data.structure.status !== "Published" && tab === "employees" && <VersionChanges structureId={selected} version={Number(data.structure.version)} />}
          {tab === "editors" ? <StructureEditors /> : tab === "approvers" ? <StructureApprovers /> : tab === "changelog" ? <ReportingChangeLog /> : tab === "employees" ? <EmployeeHierarchy key={`${selected}:${asOf}:${data.structure.version}`} actionsHost={actionsHost} structureId={selected} asOf={asOf} nodes={data.nodes} onAddUnit={() => open("nodes")} onAddPosition={() => open("positions")} onDirty={setHierarchyDirty}
            onEditDraft={administrator && data.structure.status !== "Draft" ? editInDraft : undefined}
            canRequestMove={administrator && !["Pending Approval", "Approved"].includes(String(openDraft?.status || ""))}
            editDraftLabel={openDraft && openDraft.id !== selected ? `Open draft V${String(openDraft.number)} (${String(openDraft.status)})` : "Edit in a draft copy"}/> : tab === "nodes" ? (

            <>

              <div className="performance-toolbar">

                <TextField

                  label="Find node"

                  sx={{ maxWidth: 260 }}

                  value={search}

                  onChange={(e) => setSearch(e.target.value)}

                />

                <Button onClick={() => setZoom(Math.max(0.3, zoom - 0.1))}>

                  Zoom out

                </Button>

                <Button onClick={() => setZoom(Math.min(2, zoom + 0.1))}>

                  Zoom in

                </Button>

                <Button

                  onClick={() => {

                    setZoom(1);

                    setCollapsed([]);

                  }}

                >

                  Reset view

                </Button>

                <Button

                  onClick={() =>

                    chart.current

                      ?.requestFullscreen()

                      .catch((e) => setError(errorMessage(e)))

                  }

                >

                  Full screen

                </Button>

              </div>

              <p className="muted">

                {draft

                  ? "Drag a node onto its new parent, then confirm the change reason in the editor. Click a node to edit it."

                  : "This version is read-only. Create a new version to make changes."}{" "}

                Downloads include the full selected structure, including

                collapsed branches.

              </p>

              <div className="org-chart" ref={chart}>

                <div

                  style={{

                    transform: `scale(${zoom})`,

                    transformOrigin: "top left",

                    width: "max-content",

                  }}

                >

                  <ul className="org-tree">

                    {data.nodes

                      .filter(

                        (n) =>

                          !n.parent_id ||

                          !data.nodes.some((p) => p.id === n.parent_id),

                      )

                      .map(node)}

                  </ul>

                </div>

                {!data.nodes.length && (

                  <p>Add your first organization node to begin.</p>

                )}

              </div>

            </>

          ) : (

            <section className="content-card">

              <div className="table-scroll">

                <table className="preview-table">

                  <thead>

                    <tr>

                      <th>Record</th>

                      <th>Details</th>

                      <th>Effective / recorded date</th>

                      {draft && tab !== "history" && <th>Action</th>}

                    </tr>

                  </thead>

                  <tbody>

                    {records.map((r) => (

                      <tr key={r.id}>

                        <td>

                          {String(

                            r.name || r.employee_name || r.action || r.id,

                          )}

                        </td>

                        <td>

                          {tab === "positions"

                            ? `${r.code} · Strength ${r.sanctioned_strength}`

                            : tab === "assignments"

                              ? `${r.assignment_type} · ${data.positions.find((p) => p.id === r.position_id)?.name || r.position_id}`

                              : tab === "reporting"

                                ? `${r.relationship_type} → ${r.manager_name}`

                                : String(r.reason)}

                        </td>

                        <td>

                          {String(r.effective_from || r.created_at)}{" "}

                          {r.effective_to ? ` to ${r.effective_to}` : ""}

                        </td>

                        {draft && tab !== "history" && tab !== "employees" && (

                          <td>

                            <Button onClick={() => open(tab, r)}>Edit</Button>

                          </td>

                        )}

                      </tr>

                    ))}

                  </tbody>

                </table>

              </div>

              {!records.length && <p>No records in this version.</p>}

            </section>

          )}

        </>

      )}

      {!selected && !versions.isLoading && (

        <Alert severity="info">

          {administrator ? "Click Add hierarchy level to select an employee, reporting officer and responsibilities from Employee Master." : "No published structure is available yet."}

        </Alert>

      )}

      {addHierarchy && <AddHierarchyLevel structureId={selected} onClose={() => setAddHierarchy(false)} onSaved={async id => { setKey(id); setTab("employees"); setAddHierarchy(false); await cache.invalidateQueries(); }}/>}
      <Dialog open={deleteVersion} onClose={() => !busy && setDeleteVersion(false)} fullWidth maxWidth="sm">

        <DialogTitle>Delete saved structure version?</DialogTitle>

        <DialogContent><p>Version {String(data?.structure.number)} · effective {String(data?.structure.effective_from)}</p><p>This removes the version from the saved-version list. Employee records, performance history and evidence are preserved. Audit records and any published reporting rules remain retained for existing workflows.</p><TextField fullWidth label="Deletion reason" value={deleteReason} onChange={e => setDeleteReason(e.target.value)}/>{error && <Alert severity="error">{error}</Alert>}</DialogContent>

        <DialogActions><Button disabled={busy} onClick={() => setDeleteVersion(false)}>Cancel</Button><Button color="error" variant="contained" disabled={busy || deleteReason.trim().length < 3} onClick={async () => { setBusy(true); setError(""); try { await api.delete(`/performance/structures/${selected}`, { data: { version: data?.structure.version, reason: deleteReason } }); setDeleteVersion(false); setDeleteReason(""); setKey(""); await cache.invalidateQueries(); } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); } }}>Confirm deletion</Button></DialogActions>

      </Dialog>

      <Dialog

        open={!!editor}

        onClose={() => !busy && setEditor(null)}

        fullWidth

        maxWidth="md"

      >

        <DialogTitle>

          {editor?.kind === "version"

            ? "Create dated draft version"

            : editor?.kind === "action"

              ? `${editor.action} structure version`

              : editor?.row

                ? "Edit record"

                : "Add record"}

        </DialogTitle>

        <DialogContent>

          {error && <Alert severity="error">{error}</Alert>}

          <div className="form-grid" style={{ marginTop: 20 }}>

            {editor &&

              fields[editor.kind].map((f) =>

                f.type === "lookup" ? (

                  <Lookup

                    key={f.key}

                    field={f}

                    value={values[f.key] || ""}

                    onChange={(v) => setValues({ ...values, [f.key]: v })}

                  />

                ) : (

                  <TextField

                    key={f.key}

                    label={f.label}

                    required={f.required}

                    type={f.type === "select" ? "text" : f.type || "text"}

                    select={f.type === "select"}

                    slotProps={{ inputLabel: { shrink: true } }}

                    value={values[f.key] || ""}

                    onChange={(e) =>

                      setValues({ ...values, [f.key]: e.target.value })

                    }

                  >

                    {f.type === "select" &&

                      (!f.required ? <MenuItem value="">None</MenuItem> : null)}

                    {f.options

                      ? f.options.map((v) => (

                          <MenuItem key={v} value={v}>

                            {v}

                          </MenuItem>

                        ))

                      : f.type === "select"

                        ? options(f.key)

                            .filter(

                              (r) =>

                                !["parent_id", "reports_to_id"].includes(

                                  f.key,

                                ) || r.id !== editor.row?.id,

                            )

                            .map((r) => (

                              <MenuItem key={r.id} value={r.id}>

                                {String(r.name)}

                              </MenuItem>

                            ))

                        : null}

                  </TextField>

                ),

              )}

          </div>

        </DialogContent>

        <DialogActions>

          <Button disabled={busy} onClick={() => setEditor(null)}>

            Cancel

          </Button>

          <Button

            variant="contained"

            disabled={

              busy ||

              !editor ||

              fields[editor.kind].some(

                (f) => f.required && !values[f.key]?.trim(),

              )

            }

            onClick={save}

          >

            Confirm & save

          </Button>

        </DialogActions>

      </Dialog>

    </section>

  );

}

