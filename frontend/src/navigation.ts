import {
  LayoutDashboard,
  Landmark,
  Users,
  Network,
  BriefcaseBusiness,
  Library,
  ClipboardList,
  ClipboardCheck,
  Target,
  Settings,
  ChartNoAxesCombined,
  Ruler,
  UserRoundCog,
  Scale,
  ScrollText,
  FileArchive,
  Building2,
  HardDrive,
  LifeBuoy,
  DatabaseBackup,
  LayoutGrid,
  Table2,
  ShieldCheck,
  ShieldAlert,
  Kanban,
  FileCheck2,
  FileSpreadsheet,
  type LucideIcon,
} from "lucide-react";
import type { User } from "./types";
export interface WorkspacePage {
  to: string;
  label: string;
  icon: LucideIcon;
  permission: string;
  organization?: boolean;
  description: string;
  /** A published custom table: access is decided by the table's own permissions. */
  custom?: boolean;
}
export interface NavigationGroup {
  title: string;
  pages: WorkspacePage[];
}
const page = (
  to: string,
  label: string,
  icon: LucideIcon,
  permission = "",
  organization = false,
): WorkspacePage => ({
  to,
  label,
  icon,
  permission,
  organization,
  description: label,
});
const managed = (to: string, label: string, icon: LucideIcon) =>
  page(to, label, icon, "performance.manage", true);
const allNavigation: NavigationGroup[] = [
  {
    // SutradharPM (owner company) platform pages: visible only to the platform Super Admin.
    title: "SutradharPM Platform",
    pages: [page("/platform", "Super Admin Portal", Building2)],
  },
  {
    title: "Dashboard",
    pages: [page("/", "Dashboard", LayoutDashboard)],
  },
  {
    title: "Key Performance Area",
    pages: [
      page("/workspace/monthly-update", "KPA Update", ClipboardList),
      page("/workspace/kpa", "Annual KPA Matrix", Target),
      // Targets inherited from the employee's role (Role–KPA–Target Master); team view for Reporting Managers.
      page("/workspace/my-targets", "My Targets", Target),
      // Self-assessment by the employee, then assessment by the reviewer.
      page("/reviews/midyear", "Mid-Year Review", ClipboardCheck),
      page("/reviews/annual", "Annual Review", ClipboardCheck),
      // Project List moved to the company Home menu (2026-11-17); KPAs do not depend on projects.
    ],
  },
  {
    title: "Organisation",
    pages: [
      // Reporting officers give KPA roles to their direct reportees.
      page("/team/kpa-roles", "Team KPA Roles", UserRoundCog, "performance.approve"),
    ],
  },
  {
    title: "Monthly KPA",
    pages: [
      managed(
        "/setup/monthly-targets",
        "Target Setting (Template Upload)",
        Target,
      ),
      page(
        "/reviews/pending",
        "Review & Approval",
        ClipboardList,
        "performance.approve",
      ),
    ],
  },
  {
    title: "Reports & Analytics",
    pages: [
      page("/reports/analytics", "Individual KPA Report", ChartNoAxesCombined),
      page(
        "/reports/projects",
        "Project-wise Performance",
        BriefcaseBusiness,
        "performance.view",
      ),
      page(
        "/reports/department",
        "Department Dashboard",
        ChartNoAxesCombined,
        "performance.view",
      ),
    ],
  },
  {
    title: "Admin",
    pages: [
      managed("/performance/directory", "KPA Library", Library),
      managed("/performance/units", "UoM Master", Ruler),
      managed("/admin/weightages", "Weightage Master", Scale),
      managed(
        "/projects/assignments",
        "Project Assignment",
        BriefcaseBusiness,
      ),
      // Users & Roles, Audit Log, Storage, Evidence Backup and Support Access are company-level
      // (companyNavigation → Administration), shared by every module.
      // Central Role–KPA–Target Master (HR / Admin; rights also given to HR roles on its HR Access tab).
      page("/admin/role-targets", "Role–KPA–Target Master", Target, "targets.rkt.manage"),
      managed("/setup/monthly-targets", "Target Management", Target),
      page("/reviews/pending", "Evidence & Review", ClipboardList, "performance.approve"),
      // Download or permanently delete stored evidence files.
      managed("/admin/evidence-files", "Evidence Files", FileArchive),
      managed("/admin/kpa-configuration", "KPA Configuration", Settings),
      // System Settings moved to the company Home → Administration menu (2026-11-17).
    ],
  },
];
const hiddenAdminPages = new Set(["/admin/kpa-configuration"]);
export const navigation: NavigationGroup[] = allNavigation.filter(g => g.title !== "Monthly KPA").map(g => g.title === "Admin" ? { ...g, pages: g.pages.filter(p => !hiddenAdminPages.has(p.to)) } : g);
/** Company home menu (first page after sign-in): data shared by every module. */
export const companyNavigation: NavigationGroup[] = [
  // Home shows each employee's assigned projects; administrators maintain the Project List here.
  { title: "Home", pages: [page("/home", "Home", LayoutGrid)] },
  { title: "Project List", pages: [managed("/projects", "Project List", BriefcaseBusiness)] },
  { title: "Organisation Structure", pages: [page("/admin/structure", "Organisation Structure", Network, "employee.view")] },
  { title: "Digital Display", pages: [page("/display-unit", "Live Display", LayoutDashboard), page("/display-management", "Display Management", Settings)] },
  { title: "Employee List", pages: [managed("/admin/employees", "Employee List", Users)] },
  {
    // Company administration, outside the modules: logins and access for every module.
    title: "Administration",
    pages: [
      // One page with tabs: assign roles, create roles, dashboard/report access.
      page("/admin/accounts", "Users & Roles", UserRoundCog, "admin.users", true),
      // Allocate each suite module (Monitoring, MM, PPM, Safety) to roles.
      page("/admin/module-access", "Module Access", LayoutGrid, "admin.users", true),
      page("/admin/audit", "Audit Log", ScrollText, "audit.view", true),
      // This company's storage usage and alerts (Company Admin).
      managed("/admin/storage", "Storage", HardDrive),
      // Employee-wise / KPA-wise evidence ZIP backups (Company Admin, within Super Admin controls).
      managed("/admin/backups", "Evidence Backup", DatabaseBackup),
      // Approve or deny the platform Super Admin's support access requests.
      page("/admin/support-access", "Support Access", LifeBuoy, "admin.users", true),
      // Financial years, evidence policy, process-flow guide and portal settings.
      managed("/admin/settings", "System Settings", Settings),
      // Design custom tables / registers / MIS formats and publish them to a module menu.
      // (Users with only the Configure Rules right on a table open it at /custom-tables/design.)
      page("/admin/custom-tables", "Custom Table Builder", Table2, "admin.users", true),
    ],
  },
];
/** Pages that show the company menu instead of the Employee Appraisal menu. */
export const COMPANY_PATHS = new Set(["/home", "/projects", "/admin/structure", "/admin/employees", "/admin/add-employee", "/project-monitoring", "/project-mm", "/project-finance", "/admin/module-access",
  "/display-unit", "/display-management", "/admin/accounts", "/admin/audit", "/admin/storage", "/admin/backups", "/admin/support-access", "/admin/settings", "/admin/custom-tables", "/custom-tables/design"]);
/** Published custom tables: the module menu group each menu key goes into (see /custom-tables/menu). */
export const CUSTOM_MENU_GROUP: Record<string, string> = {
  "monitoring.projects": "Projects", "monitoring.capex": "CAPEX", "monitoring.dpr": "DPR / Progress",
  "mm.registers": "Custom Registers", "reports.custom": "Reports & Analytics",
};
export type CustomMenuItem = { id: string; code: string; name: string; menu: string; path: string };
/** Add the user's published custom tables to a module menu. */
export function withCustomTables(groups: NavigationGroup[], items: CustomMenuItem[] | undefined): NavigationGroup[] {
  if (!items?.length) return groups;
  const out = groups.map((g) => ({ ...g, pages: [...g.pages] }));
  for (const item of items) {
    const title = CUSTOM_MENU_GROUP[item.menu];
    const prefix = item.path.split("/custom/")[0];
    // only into the menu of the module the table is published in
    const inThisMenu = out.some((g) => g.pages.some((p) => p.to === prefix || p.to.startsWith(prefix + "/")));
    if (!title || !inThisMenu) continue;
    let group = out.find((g) => g.title === title);
    if (!group) { group = { title, pages: [] }; out.splice(Math.max(out.length - 1, 0), 0, group); }
    group.pages.push({ to: item.path, label: item.name, icon: Table2, permission: "", organization: false, description: item.name, custom: true } as WorkspacePage);
  }
  return out;
}
/** Project Monitoring module menu (App Menu of the Project Monitoring draft / Project Brain). */
const pm = (to: string, label: string, icon: LucideIcon, permission: string) => page(to, label, icon, permission);
export const monitoringNavigation: NavigationGroup[] = [
  { title: "Dashboard Overview", pages: [pm("/monitoring", "Dashboard Overview", LayoutDashboard, "pm.dashboard.view")] },
  { title: "Project Progress", pages: [pm("/monitoring/progress", "Project Progress", ChartNoAxesCombined, "pm.progress_summary.view")] },
  // Project Registration, Stage Management and Under Tendering moved to Project MM (2026-11-19).
  // Monitoring lists only projects released by Project MM (Stage-II approval, LOA, contract effective date).
  {
    title: "Projects",
    pages: [
      pm("/monitoring/details", "Project Details", Target, "pm.projects.view"),
      pm("/monitoring/ongoing", "Ongoing Projects", BriefcaseBusiness, "pm.ongoing.view"),
    ],
  },
  // Tabs on the page: CAPEX Dashboard · CAPEX Planning · CAPEX Actuals · CAPEX Approval.
  { title: "CAPEX", pages: [pm("/monitoring/capex", "CAPEX", Scale, "pm.capex.view")] },
  // Tabs on the page: Daily Progress Entry · Daily Progress Summary · Activity-wise Progress.
  { title: "DPR / Progress", pages: [pm("/monitoring/dpr", "DPR / Progress", ClipboardList, "pm.dpr.view")] },
  // Tabs on the page: Inbox · Outbox · Trash · Backup.
  { title: "NoteSheet & Approval", pages: [pm("/monitoring/notesheet", "NoteSheet & Approval", ScrollText, "pm.notesheet.view")] },
  { title: "Contacts", pages: [pm("/monitoring/contacts", "Contacts", Users, "pm.contacts.view")] },
  // MoS CAPEX, Physical & Financial, PMC, Weekly, DPR, CAPEX and AMR reports with Excel / Word export (2026-11-21).
  { title: "Reports", pages: [pm("/monitoring/reports", "Reports", FileSpreadsheet, "pm.reports.view")] },
  // Safety and Project PPM are modules of their own (Home tiles); shortcuts for allocated users.
  { title: "Safety & PPM", pages: [page("/safety", "Safety", ShieldCheck, "safety.reg.view"), page("/ppm", "Project PPM", Kanban, "ppm.reg.view")] },
  {
    title: "Admin Panel",
    pages: [
      pm("/monitoring/admin/permissions", "Roles & Permissions", UserRoundCog, "pm.admin.view"),
      // Admin gives CAPEX + S-Curve planning access to anyone (Project Managers have it for their projects).
      pm("/monitoring/admin/planning-access", "Planning Access", Target, "pm.admin.view"),
      // Admin picks which Plant Level AMR projects (gross cost below 30 Cr) are monitored (2026-11-20).
      pm("/monitoring/admin/selection", "Plant Level AMR Selection", ClipboardCheck, "pm.admin.view"),
      pm("/monitoring/admin/settings", "Application Settings", Settings, "pm.admin.view"),
    ],
  },
];
export const isMonitoringPath = (path: string) => path === "/monitoring" || path.startsWith("/monitoring/");
/** Project MM module menu (access is decided by the module: PROJECTS-COMML staff and A/T Register roles). */
export const mmNavigation: NavigationGroup[] = [
  { title: "A/T Dashboard", pages: [page("/mm", "A/T Dashboard", LayoutDashboard)] },
  // Project registration and the approval process (moved from Project Monitoring, 2026-11-19).
  // These pages keep their Project Monitoring rights (pm.*), given in Roles & Permissions.
  // 2026-11-20: Project Stage Management is its own menu entry; Registered Project List, Project Details
  // and Project Under Tendering were removed (details open from a project name; tendering is a stage tab).
  // 2026-11-28 revised hierarchical structure: 1 Registration → 2 Stage Management → 3 A/T Register →
  // 4 Indent Summary (view only) → 5 Timeline & MIS (view only). Access follows the Project MM module (mm.* rights).
  { title: "1. Project Registration", pages: [page("/mm/registration", "Project Registration", ClipboardList)] },
  { title: "2. Project Stage Management", pages: [page("/mm/stages", "Project Stage Management", ClipboardCheck)] },
  { title: "3. Online A/T Register", pages: [page("/mm/register", "Online A/T Register", ClipboardList)] },
  { title: "4. Indent Summary", pages: [page("/mm/indents", "Indent Summary", LayoutDashboard)] },
  { title: "5. Timeline and MIS", pages: [page("/mm/timeline", "Timeline and MIS", ChartNoAxesCombined)] },
  // Stage-II approval, LOA, contract effective date, PR / PO numbers: releases projects to Monitoring.
  { title: "Approval & Contract Data", pages: [page("/mm/approvals", "Approval & Contract Data", FileCheck2)] },
  { title: "Masters", pages: [page("/mm/masters", "Vendor / GST Masters & Revisions", Settings)] },
  // The earlier hand-kept "Summary Indent Progress" sheet stays readable for reference.
  { title: "Admin", pages: [page("/mm/admin", "Project MM Admin", Settings, "admin.users", true),
    pm("/mm/admin/workflow", "Workflow Administration", Settings, "pm.admin.view"),
    page("/mm/indents-legacy", "Summary Indent Progress (old sheet)", ClipboardCheck, "admin.users", true),
    pm("/mm/stage-workflow", "Stage workflow (drop / send back)", ClipboardCheck, "pm.projects.view")] },
];
export const isMmPath = (path: string) => path === "/mm" || path.startsWith("/mm/");
/** Safety and Project PPM modules: one page per register kind (kinds come from the API). */
const reg = (base: string, label: string, icon: LucideIcon, code: string) => page(base, label, icon, code);
export const safetyNavigation: NavigationGroup[] = [
  { title: "Safety Dashboard", pages: [reg("/safety", "Safety Dashboard", LayoutDashboard, "safety.reg.view")] },
  {
    title: "Safety Registers",
    pages: [
      reg("/safety/incidents", "Incidents & Near-misses", ShieldAlert, "safety.reg.view"),
      reg("/safety/observations", "Observations & Inspections", ClipboardCheck, "safety.reg.view"),
      reg("/safety/permits", "Permits to Work", FileCheck2, "safety.reg.view"),
      reg("/safety/manhours", "Man-hours", Users, "safety.reg.view"),
      reg("/safety/training", "Training & Toolbox Talks", ClipboardList, "safety.reg.view"),
    ],
  },
  { title: "Admin", pages: [page("/safety/admin", "Safety Admin", Settings, "admin.users", true)] },
];
// 2026-11-21: PPM Dashboard and the project registers were removed (user will define later what Project PPM keeps);
// register records stay in the database untouched. Project PPM = the Monitoring reports for now.
export const ppmNavigation: NavigationGroup[] = [
  { title: "Reports", pages: [reg("/ppm/reports", "Reports", FileSpreadsheet, "ppm.reg.view")] },
  { title: "Admin", pages: [page("/ppm/admin", "Project PPM Admin", Settings, "admin.users", true)] },
];
export const isSafetyPath = (path: string) => path === "/safety" || path.startsWith("/safety/");
export const isPpmPath = (path: string) => path === "/ppm" || path.startsWith("/ppm/");
/** Project Finance module (2026-11-20): CAPEX actuals of Ongoing projects and two Capital Spares lines. */
export const financeNavigation: NavigationGroup[] = [
  { title: "CAPEX", pages: [page("/finance", "CAPEX Actuals", Landmark, "finance.capex.view")] },
];
export const isFinancePath = (path: string) => path === "/finance" || path.startsWith("/finance/");
/** Sub-windows opened from Ongoing Projects (not menu items, but permission-checked). */
const monitoringSubPages = [
  pm("/monitoring/contract", "Contract Details & Appendix-2", BriefcaseBusiness, "pm.contracts.view"),
  pm("/monitoring/corporate-amr", "Corporate AMR Master", BriefcaseBusiness, "pm.corporate_amr.view"),
  pm("/monitoring/plant-master", "Plant Level AMR Master", BriefcaseBusiness, "pm.plant_amr_master.view"),
  pm("/monitoring/plant-scheme", "Plant Level AMR Scheme", BriefcaseBusiness, "pm.plant_amr_scheme.view"),
  pm("/monitoring/scurve", "S-Curve Planning", ChartNoAxesCombined, "pm.scurve.view"),
];
export const workspacePages = [...allNavigation, ...companyNavigation, ...monitoringNavigation, { title: "", pages: monitoringSubPages }, ...mmNavigation,
  ...safetyNavigation, ...ppmNavigation, ...financeNavigation].flatMap((g) => g.pages).filter((p, i, all) => all.findIndex((x) => x.to === p.to) === i);
/** Module each page belongs to; a module the platform Super Admin disabled is hidden. */
export const PAGE_MODULE: Record<string, string> = {
  "/": "dashboards",
  "/workspace/monthly-update": "kpa",
  "/workspace/kpa": "kpa",
  "/workspace/my-targets": "kpa",
  "/admin/role-targets": "targets",
  "/reviews/midyear": "appraisal",
  "/reviews/annual": "appraisal",
  "/admin/structure": "org_chart",
  "/admin/employees": "directory",
  "/projects": "pms",
  "/team/kpa-roles": "kpa",
  "/setup/monthly-targets": "kpa",
  "/reviews/pending": "kpa",
  "/reports/analytics": "reports",
  "/reports/projects": "reports",
  "/reports/department": "reports",
  "/performance/directory": "kpa",
  "/performance/units": "admin_settings",
  "/admin/weightages": "kpa",
  "/projects/assignments": "pms",
  "/admin/audit": "admin_settings",
  "/admin/evidence-files": "evidence",
  "/admin/storage": "evidence",
  "/admin/backups": "evidence",
  "/admin/kpa-configuration": "kpa",
  "/admin/settings": "admin_settings",
  "/monitoring": "project_monitoring",
};
/** Company Admin control each admin page needs (switched by the platform Super Admin). */
export const PAGE_CONTROL: Record<string, string> = {
  "/performance/directory": "kpa_setup",
  "/admin/kpa-configuration": "kpa_setup",
  "/setup/monthly-targets": "targets",
  "/admin/weightages": "targets",
  "/admin/evidence-files": "storage",
  "/admin/storage": "storage",
  "/reports/analytics": "reports",
  "/reports/projects": "reports",
  "/reports/department": "reports",
};
export function canOpenPage(
  item: WorkspacePage,
  can: (permission: string, organization?: boolean) => boolean,
  _grants: unknown[],
  user?: User | null,
) {
  if (user?.tv_only) return item.to === "/display-unit";
  if (item.custom) return true;
  if (item.to.startsWith("/platform")) return !!user?.super_admin;
  const companyAdminUser = !!user?.super_admin || can("admin.users", true);
  // Admin decides which roles see each page (Administration → Module Access → Page visibility).
  if (!companyAdminUser && user?.hidden_pages?.includes(item.to)) return false;
  if (item.to === "/display-unit" || item.to === "/display-management") {
    if (!companyAdminUser && user?.hidden_pages?.includes("/display-unit")) return false;
    return !!user?.display_unit || companyAdminUser;
  }
  if (isFinancePath(item.to)) {
    if (user && !user.super_admin && user.company?.modules.project_finance === false) return false;
    return companyAdminUser || !!user?.grants.some((g) => g.permissions.some((p) => p.startsWith("finance.capex.")));
  }
  if (isSafetyPath(item.to) || isPpmPath(item.to)) {
    // Allocated by Admin (Module Access / the module's Admin page) and switched on for the company.
    const key = isSafetyPath(item.to) ? "project_safety" : "project_ppm";
    if (user && !user.super_admin && user.company?.modules[key] === false) return false;
    if (item.permission === "admin.users") return companyAdminUser;
    const prefix = isSafetyPath(item.to) ? "safety.reg." : "ppm.reg.";
    return companyAdminUser || !!user?.grants.some((g) => g.permissions.some((p) => p.startsWith(prefix)));
  }
  // Project MM pages that keep Project Monitoring rights (registration, stage management).
  if (isMmPath(item.to) && item.permission.startsWith("pm.")) {
    if (user && !user.super_admin && user.company?.modules.project_mm === false) return false;
    return companyAdminUser || can(item.permission);
  }
  if (item.to === "/admin/structure" && user?.structure_editor) return true;
  if (isMmPath(item.to)) {
    if (user && !user.super_admin && user.company?.modules.project_mm === false) return false;
    return item.permission ? !!user?.super_admin || can(item.permission, item.organization) : true;
  }
  if (isMonitoringPath(item.to)) {
    if (user && !user.super_admin && user.company?.modules.project_monitoring === false) return false;
    // Company administrators hold every Project Monitoring right; Project Managers and people given planning
    // access by Admin open the pages needed for CAPEX and S-Curve planning of their projects.
    return !!user?.super_admin || can("admin.users", true) || can(item.permission) || (!!user?.pm_planner && PLANNER_PERMS.has(item.permission));
  }
  // Company Admins decide on support access; the Super Admin requests it in the portal.
  if (item.to === "/admin/support-access" && (user?.super_admin || user?.support)) return false;
  if (user && !user.super_admin && user.company) {
    const module = PAGE_MODULE[item.to];
    if (module && user.company.modules[module] === false) return false;
    const control = PAGE_CONTROL[item.to];
    const companyAdmin = user.grants.some(g => g.scope === "organization");
    if (control && companyAdmin && user.company.admin_permissions[control] === false) return false;
  }
  if (item.to === "/admin/role-targets")
    return !!user?.super_admin || can("performance.manage", true) || ["targets.rkt.manage", "targets.rkt.approve", "targets.rkt.override"].some((p) => can(p));
  if (user && !can("admin.users", true)) {
    if (item.to === "/" && !user.show_dashboard) return false;
    if (item.to.startsWith("/reports/") && !user.show_reports) return false;
  }
  return !item.permission || can(item.permission, item.organization);
}

/** Pages a Project Manager / planning-access holder opens without a Monitoring role (matches the API's PLANNER_SPEC). */
const PLANNER_PERMS = new Set(["pm.scurve.view", "pm.capex.view", "pm.dashboard.view", "pm.progress_summary.view", "pm.ongoing.view", "pm.projects.view", "pm.contracts.view"]);
