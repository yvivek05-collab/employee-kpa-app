import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocation } from "react-router-dom";
import { api, get, errorMessage } from "../../api/client";

export const ST = { REGISTRATION: 0, FORMULATION: 1, STAGE1: 2, TENDERING: 3, STAGE2: 4, ONGOING: 5, COMPLETED: 6, COMMISSIONED: 7, ARCHIVED: 8 } as const;
export const ROUTE_COLS: [Route, string][] = [["plant", "Plant"], ["corporate", "Corp."], ["board", "Board"]];
export type Route = "plant" | "corporate" | "board";

export type ApprovalStep = {
  key: string; no: string; name: string; dataField: "Date" | "Amount"; plant: boolean; corporate: boolean; board: boolean;
  active: boolean; applicable: boolean; done: boolean;
  value: { date: string | null; gross: number | null; net_itc: number | null; remark: string; updated_by: string | null } | null;
};
export type ApprovalStage = { key: string; stage: number; label: string; window: string; editable: boolean; steps: ApprovalStep[] };
export type PmProject = {
  id: string; code: string; name: string; dept: string;
  /** PR No. / PO No. (Project MM); displayNo = Indent / PR through Stage-II, then PO / A/T. */
  prNo: string | null; poNo: string | null; displayNo: string; contractSigned: boolean;
  stage2Date: string | null; stage2Cost: number | null; loaDate: string | null; atNo: string; executingAgency: string; implementationPeriod: number | null; implementationUnit: string | null; effectiveDate: string | null;
  /** Released to Project Monitoring: Stage-II date + cost, LOA date and contract effective date saved. */
  monitorable: boolean; monitorMissing: string[];
  grossCost: number; monitorSelected: boolean; selectedBy: string | null; selectedAt: string | null; needsSelection: boolean;
  /** Admin added / released it as Ongoing before the details were complete. */
  adminReleased: boolean; releasedBy: string | null; releasedAt: string | null; releaseNote: string | null; canPlan: boolean; departmentId: string | null; cost: number; effectiveCost: number; costSource: string;
  start: string | null; finish: string | null; expectedFinish: string | null; delayDays: number; delayReason: string;
  stage: number; stageName: string; dropped: boolean; route: Route; routeName: string; pm: string | null; pmName: string; description: string;
  progress: number; planned: number; progressSource: string; hasActivePlan: boolean; status: string; category: string;
  fyClass: { label: string; color: string }; parentId: string | null; parentCode: string | null; children: number;
  canRecordCompletion: boolean; registeredOn: string | null; completedOn: string | null; commissionedOn: string | null;
  approvalProgress: { done: number; total: number };
  nextAction: { label: string; approval: boolean; needs100: boolean; allowed: boolean; pending: number; reason: string } | null;
  canEdit: boolean; canSendBack: boolean; sendBackTargets: { stage: number; name: string }[]; canDrop: boolean; canUpdateProgress: boolean;
  editableApprovalStages: number[]; lastAction: string | null; version: number;
  approvalStages?: ApprovalStage[]; history?: { date: string; from_stage: string; to_stage: string; action: string; by_name: string; remark: string }[];
  progressLog?: { date: string; pct: number }[]; childList?: { id: string; code: string; name: string; stage: string }[];
};
export type PmMe = { permissions: string[]; admin: boolean; allProjects: boolean; settings: { amr_threshold: number; id_prefix: string }; stages: string[]; routes: Record<Route, string>; today: string; fy: string };

export function usePmMe() {
  const q = useQuery({ queryKey: ["pm", "me"], queryFn: () => get<PmMe>("/monitoring/me"), staleTime: 60_000 });
  const can = (perm: string) => !!q.data && (q.data.admin || q.data.permissions.includes(perm.startsWith("pm.") ? perm : `pm.${perm.replace(":", ".")}`));
  return { ...q, me: q.data, can };
}
export const useProjects = () => {
  const { pathname } = useLocation();
  const monitoringOnly = pathname.startsWith("/monitoring") && pathname !== "/monitoring/admin/selection";
  return useQuery({ queryKey: ["pm", "projects"], queryFn: () => get<PmProject[]>("/monitoring/projects"),
    select: (projects) => monitoringOnly ? projects.filter(p => p.stage >= ST.ONGOING && p.monitorable) : projects });
};
export const useProject = (id?: string | null) =>
  useQuery({ queryKey: ["pm", "project", id], enabled: !!id, queryFn: () => get<PmProject>(`/monitoring/projects/${id}`) });
export const useLookups = () =>
  useQuery({ queryKey: ["pm", "lookups"], staleTime: 300_000, queryFn: () => get<{ departments: { id: string; name: string }[]; employees: { id: string; name: string; number: string }[]; ownEmployee: string | null }>("/monitoring/lookups") });

/** Send a change; refresh every monitoring view; return [message, data] or throw a readable error. */
export function usePmMutate() {
  const qc = useQueryClient();
  return async <T = PmProject>(method: "post" | "put" | "delete", url: string, body?: unknown): Promise<{ message: string; data: T }> => {
    try {
      const r = method === "delete" ? await api.delete(`/monitoring${url}`) : await api[method](`/monitoring${url}`, body);
      await qc.invalidateQueries({ queryKey: ["pm"] });
      return { message: r.data.message, data: r.data.data };
    } catch (e) {
      throw new Error(errorMessage(e));
    }
  };
}

const crFmt = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });
export const cr = (v: number | null | undefined) => (v == null ? "—" : `₹ ${crFmt.format(v)} Cr`);
export const num = (v: number | null | undefined) => (v == null ? "—" : crFmt.format(v));
export const pct = (v: number | null | undefined) => (v == null ? "—" : `${crFmt.format(v)}%`);
export function fmtDate(d?: string | null) {
  if (!d) return "—";
  const [y, m, day] = d.slice(0, 10).split("-");
  return `${day}-${["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][+m - 1]}-${y}`;
}
export const todayIso = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
export function fyBounds(today: string) {
  const [y, m] = today.split("-").map(Number);
  const start = m >= 4 ? y : y - 1;
  return { start: `${start}-04-01`, end: `${start + 1}-03-31` };
}

export const STAGE_TABS: [string, string][] = [
  ["formulation", "Under Formulation"], ["stage1", "Stage-1"], ["tendering", "Tendering"], ["stage2", "Stage-2"],
  ["ongoing", "Ongoing"], ["completed", "Completed"], ["archived", "Archived / Dropped"],
];
export const STAGE_OF_TAB: Record<string, number> = { formulation: ST.FORMULATION, stage1: ST.STAGE1, tendering: ST.TENDERING, stage2: ST.STAGE2, ongoing: ST.ONGOING };
export function inTab(p: PmProject, tab: string) {
  if (tab === "archived") return p.dropped || p.stage === ST.ARCHIVED;
  if (tab === "completed") return !p.dropped && (p.stage === ST.COMPLETED || p.stage === ST.COMMISSIONED);
  return !p.dropped && p.stage === STAGE_OF_TAB[tab];
}
