import { useMemo, useState } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { Alert, Button, CircularProgress, MenuItem, TextField } from "@mui/material";
import {
  ApprovalPanel, Card, CatBadge, Empty, FyBadge, Kpi, Pill, Progress, ProjectFormDialog, ProjectHeader, StageBadge, StatusBadge, WorkflowActions, WorkflowDialog,
} from "./components";
import { ST, STAGE_OF_TAB, STAGE_TABS, cr, fmtDate, inTab, pct, usePmMe, useProject, useProjects, type PmProject } from "./pm";

const page = (title: string, description: string) => ({ "data-page-eyebrow": location.pathname.startsWith("/mm") ? "Project MM" : "Project Monitoring", "data-page-title": title, "data-page-description": description });
/** Registration and stage management live in Project MM; Project Details exists in both modules. */
function useDetails() {
  const { pathname } = useLocation();
  return pathname.startsWith("/mm") ? "/mm/details" : "/monitoring/details";
}

/** Project Registration → Project Registration */
export function RegisterProject() {
  const details = useDetails();
  const { can } = usePmMe();
  const { data: projects = [] } = useProjects();
  const nav = useNavigate();
  const [open, setOpen] = useState(false);
  const recent = [...projects].sort((a, b) => (b.registeredOn || "").localeCompare(a.registeredOn || "")).slice(0, 8);
  return (
    <div className="pm-page" {...page("Project Registration", "A unique Project ID is generated on save; the project starts at the Registration stage")}>
      <div className="pm-grid g-21">
        <Card title="Register a new project" sub="The project is also added to the company Project List.">
          {can("projects:create")
            ? <><p className="pm-muted">Enter the project name, department, estimated cost, schedule and approval route. The approval route decides which of the stage-wise approval processes apply.</p>
              <Button variant="contained" onClick={() => setOpen(true)}>Register project</Button></>
            : <Empty>Your role cannot register projects.</Empty>}
        </Card>
        <Card title="Recently registered">
          <div className="pm-table-wrap"><table className="pm-table">
            <thead><tr><th>Project ID</th><th>Project</th><th>Stage</th><th>Registered</th></tr></thead>
            <tbody>{recent.map((p) => (
              <tr key={p.id} className="click" onClick={() => nav(`${details}?id=${p.id}`)}>
                <td className="pm-code nowrap">{p.code}</td><td>{p.name}<div className="pm-small pm-muted">{cr(p.effectiveCost)}</div></td>
                <td><StageBadge p={p} /></td><td className="nowrap">{fmtDate(p.registeredOn)}</td>
              </tr>))}</tbody>
          </table>{!recent.length && <Empty>No projects</Empty>}</div>
        </Card>
      </div>
      <ProjectFormDialog open={open} onClose={() => setOpen(false)} onSaved={(p) => nav(`${details}?id=${p.id}`)} />
    </div>
  );
}

/** Project Registration → Registered Project List */
export function RegisteredProjects() {
  const details = useDetails();
  const { data: projects = [], isLoading } = useProjects();
  const nav = useNavigate();
  const [q, setQ] = useState(""), [stage, setStage] = useState("all"), [cat, setCat] = useState("all");
  const rows = useMemo(() => projects.filter((p) =>
    (!q || `${p.code} ${p.name} ${p.dept} ${p.pmName}`.toLowerCase().includes(q.toLowerCase())) &&
    (stage === "all" || (stage === "dropped" ? p.dropped : !p.dropped && p.stage === Number(stage))) &&
    (cat === "all" || p.category === cat)), [projects, q, stage, cat]);
  /** Opening a project follows its stage (Project Details on that stage). */
  const open = (p: PmProject) => nav(`${details}?id=${p.id}`);
  return (
    <div className="pm-page" {...page("Registered Project List", "Every project of the company Project List with its lifecycle stage")}>
      <Card title={`Registered projects (${rows.length})`} actions={<>
        <TextField size="small" label="Search" value={q} onChange={(e) => setQ(e.target.value)} />
        <TextField size="small" select label="Stage" value={stage} onChange={(e) => setStage(e.target.value)} sx={{ minWidth: 160 }}>
          <MenuItem value="all">All stages</MenuItem>
          {["Registration", "Under Formulation", "Stage-1", "Tendering", "Stage-2", "Ongoing", "Completed", "Commissioned", "Archived"].map((s, i) => <MenuItem key={s} value={String(i)}>{s}</MenuItem>)}
          <MenuItem value="dropped">Project Dropped</MenuItem>
        </TextField>
        <TextField size="small" select label="Category" value={cat} onChange={(e) => setCat(e.target.value)} sx={{ minWidth: 160 }}>
          <MenuItem value="all">All</MenuItem><MenuItem value="Corporate AMR">Corporate AMR</MenuItem><MenuItem value="Plant Level AMR">Plant Level AMR</MenuItem>
        </TextField></>}>
        {isLoading ? <CircularProgress size={24} /> : (
          <div className="pm-table-wrap"><table className="pm-table">
            <thead><tr><th>Project ID</th><th>Project</th><th>Department</th><th className="num">Report Cost</th><th>Category</th><th>Route</th><th>Stage</th><th>Schedule</th><th>Status</th><th>Registered</th></tr></thead>
            <tbody>{rows.map((p) => (
              <tr key={p.id} className={`click ${p.dropped ? "dropped" : ""}`} onClick={() => open(p)}>
                <td className="pm-code nowrap">{p.code}{p.parentCode && <div className="pm-small pm-muted">child of {p.parentCode}</div>}</td>
                <td><b>{p.name}</b><div className="pm-small pm-muted">PM {p.pmName}</div></td>
                <td>{p.dept}</td><td className="num nowrap">{cr(p.effectiveCost)}<div className="pm-small pm-muted">{p.costSource}</div></td>
                <td><CatBadge c={p.category} /></td><td>{p.routeName}</td><td><StageBadge p={p} /></td>
                <td className="nowrap">{fmtDate(p.start)}<div className="pm-small">{fmtDate(p.finish)}</div></td>
                <td><StatusBadge s={p.status} /></td><td className="nowrap">{fmtDate(p.registeredOn)}</td>
              </tr>))}</tbody>
          </table>{!rows.length && <Empty>No projects match.</Empty>}</div>
        )}
      </Card>
    </div>
  );
}

/** Project Registration → Project Details */
export function ProjectDetails() {
  const [params, setParams] = useSearchParams();
  const { data: all = [] } = useProjects();
  const inMm = useDetails() === "/mm/details";
  // Project Monitoring lists only projects released by Project MM (Stage-II approval date and cost,
  // LOA date and contract effective date saved); Project MM lists every registered project.
  const projects = inMm ? all : all.filter((x) => x.monitorable);
  const id = params.get("id") || "";
  const { data: p, isLoading, error } = useProject(id || null);
  return (
    <div className="pm-page" {...page("Project Details", inMm ? "Every registered project with its approval process" : "Projects released to Project Monitoring by Project MM")}>
      <Card>
        <TextField select fullWidth size="small" label="Project" value={projects.some((x) => x.id === id) ? id : ""} onChange={(e) => setParams({ id: e.target.value })}
          helperText={inMm ? undefined : `${projects.length} project(s) released for monitoring · ${all.filter((x) => !x.monitorable && !x.dropped).length} awaiting the contract effective date (Project MM) or, below 30 Cr, Admin selection`}>
          {projects.map((x) => <MenuItem key={x.id} value={x.id}>{x.displayNo} · {x.name}{x.displayNo !== x.code ? ` (${x.code})` : ""}</MenuItem>)}
        </TextField>
      </Card>
      {!inMm && p && !p.monitorable && <Alert severity="warning">This project is not yet released to Project Monitoring. Project MM must enter: {p.monitorMissing.join(", ")}.</Alert>}
      {!id ? <Card><Empty>{inMm ? "Select a project, or open one from the Registered Project List." : "Select a project released for monitoring."}</Empty></Card>
        : isLoading ? <CircularProgress size={24} />
        : error || !p ? <Alert severity="warning">That record is no longer available, or you do not have access to it.</Alert>
        : <ProjectRecord p={p} />}
    </div>
  );
}

function ProjectRecord({ p }: { p: PmProject }) {
  const details = useDetails();
  const nav = useNavigate();
  return (
    <>
      <ProjectHeader p={p} />
      <div className="pm-grid g-4">
        <Kpi label="Report cost" value={cr(p.effectiveCost)} foot={p.costSource} />
        <Kpi label="Registered estimate" value={cr(p.cost)} foot={p.category} />
        <Kpi label="Schedule" value={fmtDate(p.finish)} foot={`Start ${fmtDate(p.start)} · Expected ${fmtDate(p.expectedFinish)}`} />
        <Kpi label="Physical progress" value={pct(p.progress)} foot={p.stage >= ST.ONGOING ? `Planned ${pct(p.planned)} · ${p.progressSource}` : "Pre-execution"} />
      </div>
      <Card title="Particulars">
        <dl className="pm-dl">
          <dt>Project Registration No.</dt><dd className="pm-code">{p.code}</dd>
          <dt>PR No.</dt><dd className="pm-code">{p.prNo || "—"}</dd>
          <dt>PO No.</dt><dd className="pm-code">{p.poNo || "—"}{p.contractSigned ? "" : <span className="pm-small pm-muted"> (shown after contract signing)</span>}</dd>
          <dt>Stage-II approval</dt><dd>{fmtDate(p.stage2Date)}{p.stage2Cost != null ? ` · ${cr(p.stage2Cost)}` : ""}</dd>
          <dt>LOA date</dt><dd>{fmtDate(p.loaDate)}</dd>
          <dt>Contract effective date</dt><dd>{fmtDate(p.effectiveDate)}</dd>
          <dt>Monitoring</dt><dd>{p.monitorable ? <Pill tone="green">Released to Project Monitoring</Pill> : <Pill tone="amber">Awaiting: {p.monitorMissing.join(", ")}</Pill>}</dd>
          <dt>Department</dt><dd>{p.dept || "—"}</dd>
          <dt>Project Manager</dt><dd>{p.pmName}</dd>
          <dt>Approval route</dt><dd>{p.routeName}</dd>
          <dt>FY status</dt><dd><FyBadge fy={p.fyClass} /></dd>
          <dt>Delay status</dt><dd><StatusBadge s={p.status} />{p.delayDays > 0 && <span className="pm-small"> +{p.delayDays} days</span>}</dd>
          {p.delayReason && <><dt>Reason for delay</dt><dd>{p.delayReason}</dd></>}
          <dt>Parent project</dt><dd>{p.parentCode ? <a onClick={() => nav(`${details}?id=${p.parentId}`)}>{p.parentCode}</a> : "—"}</dd>
          <dt>Registered</dt><dd>{fmtDate(p.registeredOn)}</dd>
          {p.completedOn && <><dt>Completed</dt><dd>{fmtDate(p.completedOn)}{p.commissionedOn ? ` · commissioned ${fmtDate(p.commissionedOn)}` : ""}</dd></>}
          <dt>Scope / description</dt><dd className="pm-pre">{p.description || "—"}</dd>
        </dl>
      </Card>
      {!!p.approvalStages?.length && <ApprovalPanel project={p} />}
      {!!p.childList?.length && (
        <Card title="Child / package projects">
          <table className="pm-table"><thead><tr><th>Project ID</th><th>Project</th><th>Stage</th></tr></thead>
            <tbody>{p.childList.map((c) => <tr key={c.id} className="click" onClick={() => nav(`${details}?id=${c.id}`)}><td className="pm-code">{c.code}</td><td>{c.name}</td><td>{c.stage}</td></tr>)}</tbody></table>
        </Card>
      )}
      <Card title="Stage history">
        <div className="pm-table-wrap"><table className="pm-table">
          <thead><tr><th>Date</th><th>From</th><th>To</th><th>Action</th><th>By</th><th>Remark</th></tr></thead>
          <tbody>{(p.history || []).map((h, i) => <tr key={i}><td className="nowrap">{fmtDate(h.date)}</td><td>{h.from_stage}</td><td>{h.to_stage}</td><td>{h.action}</td><td>{h.by_name}</td><td>{h.remark}</td></tr>)}</tbody>
        </table>{!p.history?.length && <Empty>No stage changes recorded yet.</Empty>}</div>
      </Card>
    </>
  );
}

const TITLES: Record<string, [string, string]> = {
  formulation: ["Under Formulation", "FR / TS preparation, PAG and forwarding to Corporate Office"],
  stage1: ["Stage-1 Approval", "COD / Corporate PAG, financial concurrence, Board, sanction letter, Stage-I approval & cost"],
  tendering: ["Tendering", "NIT → offers → TEC / CEC / TC → reverse auction → award → firming up of cost"],
  stage2: ["Stage-2 Approval", "Stage-II proposal, approval and cost; cleared projects move to Ongoing"],
  ongoing: ["Ongoing Projects", "Projects in execution"],
  completed: ["Completed Projects", "Completed and commissioned projects"],
  archived: ["Archived Projects", "Archived and dropped projects"],
};

/** Project Registration → Project Stage Management (one tab per lifecycle stage window). */
export function StageManagement() {
  const { data: projects = [], isLoading } = useProjects();
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") || "formulation";
  return (
    <div className="pm-page" {...page("Project Stage Management", "Stage windows: record approval processes, clear stages or send proposals back")}>
      <Card>
        <div className="pm-tabs">
          {STAGE_TABS.map(([k, l]) => <button key={k} type="button" className={`pm-tab ${k === tab ? "active" : ""}`} onClick={() => setParams({ tab: k })}>{l}<span className="pm-tab-count">{projects.filter((p) => inTab(p, k)).length}</span></button>)}
        </div>
      </Card>
      {isLoading ? <CircularProgress size={24} /> : <StageWindow key={tab} win={tab} projects={projects} />}
    </div>
  );
}

function StageWindow({ win, projects }: { win: string; projects: PmProject[] }) {
  const details = useDetails();
  const { can } = usePmMe();
  const nav = useNavigate();
  const [title, sub] = TITLES[win];
  const stage = STAGE_OF_TAB[win];
  const list = projects.filter((p) => inTab(p, win));
  const approvalStage = stage !== undefined && stage <= ST.STAGE2;
  const [picked, setPicked] = useState("");
  const sel = approvalStage ? (list.some((p) => p.id === picked) ? picked : list[0]?.id) : undefined;
  const [wf, setWf] = useState<{ p: PmProject; kind: "advance" | "sendback" } | null>(null);
  const actions = (p: PmProject) => <WorkflowActions p={p} onOpen={(kind) => setWf({ p, kind })} />;
  return (
    <>
      {approvalStage ? (
        <>
          <div className="pm-grid g-4">
            <Kpi label="Projects at this stage" value={list.length} foot={sub} />
            <Kpi label="Value" value={cr(list.reduce((a, p) => a + p.effectiveCost, 0))} foot="Report cost" tone="accent" />
            <Kpi label="Processes complete" value={list.filter((p) => p.approvalProgress.done === p.approvalProgress.total).length} foot="Ready for clearance" tone="green" />
            <Kpi label="Pending processes" value={list.reduce((a, p) => a + p.approvalProgress.total - p.approvalProgress.done, 0)} foot="Across all projects" tone="red" />
          </div>
          <Card title={title} sub={can(`${win}:approve`) && (stage === ST.STAGE1 || stage === ST.STAGE2) ? "You can clear this stage or send proposals back" : sub}>
            <div className="pm-table-wrap"><table className="pm-table">
              <thead><tr><th>Project ID</th><th>Project</th><th className="num">Report Cost</th><th>Category</th><th>Processes</th><th>Since</th><th /></tr></thead>
              <tbody>{list.map((p) => {
                const { done, total } = p.approvalProgress;
                return (
                  <tr key={p.id} className={`click ${p.id === sel ? "selected" : ""}`} onClick={() => setPicked(p.id)}>
                    <td className="pm-code nowrap">{p.code}</td>
                    <td><b>{p.name}</b><div className="pm-small pm-muted">{p.dept} · {p.routeName} route · PM {p.pmName}</div></td>
                    <td className="num nowrap">{cr(p.effectiveCost)}</td><td><CatBadge c={p.category} /></td>
                    <td><Pill tone={done === total ? "green" : "amber"}>{done}/{total}</Pill></td>
                    <td className="nowrap">{fmtDate(p.lastAction)}</td><td className="actions">{actions(p)}</td>
                  </tr>);
              })}</tbody>
            </table>{!list.length && <Empty>No projects at this stage</Empty>}</div>
          </Card>
          {sel && <StageDetail key={sel} pid={sel} stage={stage} />}
        </>
      ) : (
        <>
          {win === "ongoing" && (
            <div className="pm-grid g-4">
              <Kpi label="Ongoing" value={list.length} foot={cr(list.reduce((a, p) => a + p.effectiveCost, 0))} />
              {["On Time", "Delay < 1 Yr.", "Delay > 1 Yr."].map((b, i) => <Kpi key={b} label={b} value={list.filter((p) => p.status === b).length} foot="Expected vs scheduled completion" tone={["green", "accent", "red"][i]} />)}
            </div>
          )}
          <Card title={title} sub={sub}>
            <div className="pm-table-wrap"><table className="pm-table">
              <thead><tr>{win === "ongoing" ? ["Project", "Category", "Sch. / Expected", "Progress", "Status", "FY Status", ""].map((h) => <th key={h}>{h}</th>)
                : ["Project", "Category", "Report Cost", win === "completed" ? "Completed" : "Stage", "Status", ""].map((h) => <th key={h}>{h}</th>)}</tr></thead>
              <tbody>{list.map((p) => win === "ongoing" ? (
                <tr key={p.id}>
                  <td><a onClick={() => nav(`${details}?id=${p.id}`)}><b>{p.name}</b></a><div className="pm-code">{p.code} · {p.pmName}</div></td>
                  <td><CatBadge c={p.category} /></td>
                  <td className="nowrap">{fmtDate(p.finish)}<div className="pm-small" style={{ color: p.delayDays > 0 ? "#b3261e" : undefined }}>{fmtDate(p.expectedFinish)}{p.delayDays > 0 ? ` (+${p.delayDays} d)` : ""}</div></td>
                  <td title={p.progressSource}><Progress v={p.progress} /><small className="pm-muted">plan {pct(p.planned)}</small></td>
                  <td><StatusBadge s={p.status} /></td><td><FyBadge fy={p.fyClass} /></td><td className="actions">{actions(p)}</td>
                </tr>
              ) : (
                <tr key={p.id} className={p.dropped ? "dropped" : ""}>
                  <td><a onClick={() => nav(`${details}?id=${p.id}`)}><b>{p.name}</b></a><div className="pm-code">{p.code} · {p.pmName}</div></td>
                  <td><CatBadge c={p.category} /></td><td className="num nowrap">{cr(p.effectiveCost)}</td>
                  <td>{win === "completed" ? `${fmtDate(p.completedOn)}${p.commissionedOn ? ` · commissioned ${fmtDate(p.commissionedOn)}` : ""}` : p.stageName}</td>
                  <td><StatusBadge s={p.status} /></td><td className="actions">{actions(p)}</td>
                </tr>
              ))}</tbody>
            </table>{!list.length && <Empty>{win === "archived" ? "Archived projects appear here after completion and commissioning." : "No projects"}</Empty>}</div>
          </Card>
        </>
      )}
      {wf && <WorkflowDialog project={wf.p} kind={wf.kind} onClose={() => setWf(null)} />}
    </>
  );
}

function StageDetail({ pid, stage }: { pid: string; stage: number }) {
  const { data: p } = useProject(pid);
  if (!p) return <CircularProgress size={24} />;
  return <><ProjectHeader p={p} compact /><ApprovalPanel project={p} onlyStage={stage} /></>;
}
