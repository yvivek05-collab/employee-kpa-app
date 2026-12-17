import {
  BrowserRouter,
  Routes,
  Route,
  Navigate,
  Outlet,
  useLocation,
  useParams,
} from "react-router-dom";
import { lazy, Suspense, useMemo, type ComponentType } from "react";
import { Alert, CircularProgress, Box, ThemeProvider } from "@mui/material";
import { useBranding, rememberCompany } from "./context/branding";
import { makeTheme } from "./theme/appTheme";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { PasswordPage } from "./modules/auth/LoginPage";
import { LoginPage } from "./modules/auth/SignIn";
import { AppLayout } from "./layouts/AppLayout";
import { ReportingProvider } from "./context/ReportingContext";
import { workspacePages, canOpenPage } from "./navigation";

// Pages load on first visit so sign-in and the first dashboard do not wait
// for every module (charts, structure designer, workbooks) to download.
function page<T extends Record<string, unknown>, K extends keyof T>(
  load: () => Promise<T>,
  name: K,
) {
  return lazy(async () => ({ default: (await load())[name] as ComponentType<any> }));
}
const AdminPage = page(() => import("./modules/admin/AdminPage"), "AdminPage");
const UserRoleManagement = page(() => import("./modules/admin/UserRoleManagement"), "UserRoleManagement");
const MasterPage = page(() => import("./modules/performance/KpaWorkspace"), "MasterPage");
const KpaWorkspace = page(() => import("./modules/performance/KpaWorkspace"), "KpaWorkspace");
const StructureDesigner = page(() => import("./modules/performance/StructureDesigner"), "StructureDesigner");
const EnterpriseDashboard = page(() => import("./modules/performance/EnterprisePage"), "EnterpriseDashboard");
const MonthlyWorkspace = page(() => import("./modules/performance/EnterprisePage"), "MonthlyWorkspace");
const FormalReviewPage = page(() => import("./modules/performance/ReviewProjectPage"), "FormalReviewPage");
const ProjectMapping = page(() => import("./modules/performance/ReviewProjectPage"), "ProjectMapping");
const ProjectWorkspace = page(() => import("./modules/performance/ReviewProjectPage"), "ProjectWorkspace");
const ProjectAssignmentBoard = page(() => import("./modules/performance/ProjectAssignmentBoard"), "ProjectAssignmentBoard");
const TargetManagement = page(() => import("./modules/performance/TargetManagement"), "TargetManagement");
const RoleTargetMaster = page(() => import("./modules/performance/RoleTargetMaster"), "RoleTargetMaster");
const MyRoleTargets = page(() => import("./modules/performance/MyRoleTargets"), "MyRoleTargets");
const KpaConfiguration = page(() => import("./modules/performance/ConfigurationPage"), "KpaConfiguration");
const KpaUpdate = page(() => import("./modules/performance/KpaUpdate"), "KpaUpdate");
const AnnualKpa = page(() => import("./modules/performance/AnnualKpa"), "AnnualKpa");
const TeamKpaRoles = page(() => import("./modules/performance/TeamKpaRoles"), "TeamKpaRoles");
const IndividualDashboard = page(() => import("./modules/performance/IndividualDashboard"), "IndividualDashboard");
const DepartmentHeadDashboard = page(() => import("./modules/performance/DepartmentHeadDashboard"), "DepartmentHeadDashboard");
const AdminDashboard = page(() => import("./modules/admin/AdminDashboard"), "AdminDashboard");
const WeightageMaster = page(() => import("./modules/admin/WeightageMaster"), "WeightageMaster");
const SystemSettings = page(() => import("./modules/admin/SystemSettings"), "SystemSettings");
const AuditDownload = page(() => import("./modules/admin/DataAdmin"), "AuditDownload");
const EvidenceFiles = page(() => import("./modules/admin/DataAdmin"), "EvidenceFiles");
const SuperAdminPortal = page(() => import("./modules/platform/SuperAdminPortal"), "SuperAdminPortal");
const CompanyStorage = page(() => import("./modules/platform/StorageDashboard"), "CompanyStorage");
const SupportAccess = page(() => import("./modules/admin/SupportAccess"), "SupportAccess");
const AuditIntegrity = page(() => import("./modules/admin/SupportAccess"), "AuditIntegrity");
const EvidenceBackupPage = page(() => import("./modules/admin/EvidenceBackup"), "EvidenceBackupPage");
const ModuleLauncher = page(() => import("./modules/home/ModuleLauncher"), "ModuleLauncher");
const UpcomingModule = page(() => import("./modules/home/ModuleLauncher"), "UpcomingModule");
const MonitoringDashboard = page(() => import("./modules/monitoring/MonitoringDashboard"), "MonitoringDashboard");
const RegisterProject = page(() => import("./modules/monitoring/Registration"), "RegisterProject");
const PmProjectDetails = page(() => import("./modules/monitoring/Registration"), "ProjectDetails");
const StageManagement = page(() => import("./modules/monitoring/Registration"), "StageManagement");
const WorkflowAdmin = page(() => import("./modules/monitoring/Admin"), "WorkflowAdmin");
const CorridorTv = page(() => import("./modules/monitoring/CorridorTv"), "CorridorTv");
const MonitoringSettings = page(() => import("./modules/monitoring/Admin"), "MonitoringSettings");
const MonitoringPermissions = page(() => import("./modules/monitoring/Admin"), "MonitoringPermissions");
const OngoingProjects = page(() => import("./modules/monitoring/Projects"), "OngoingProjects");
const ContractWindow = page(() => import("./modules/monitoring/Projects"), "ContractWindow");
const CorporateAmrMaster = page(() => import("./modules/monitoring/Projects"), "CorporateAmrMaster");
const PlantAmrMaster = page(() => import("./modules/monitoring/Projects"), "PlantAmrMaster");
const PlantAmrScheme = page(() => import("./modules/monitoring/Projects"), "PlantAmrScheme");
const SCurvePlanning = page(() => import("./modules/monitoring/Planning"), "SCurvePlanning");
const DprPage = page(() => import("./modules/monitoring/Planning"), "DprPage");
const ProgressSummary = page(() => import("./modules/monitoring/Planning"), "ProgressSummary");
const CapexPage = page(() => import("./modules/monitoring/Capex"), "CapexPage");
const NoteSheetPage = page(() => import("./modules/monitoring/Comms"), "NoteSheetPage");
const ContactsPage = page(() => import("./modules/monitoring/Comms"), "ContactsPage");
const AtDashboard = page(() => import("./modules/mm/AtRegister"), "AtDashboard");
const AtRegisterPage = page(() => import("./modules/mm/AtRegister"), "AtRegisterPage");
const MmAdmin = page(() => import("./modules/mm/AtRegister"), "MmAdmin");
const PlanningAccess = page(() => import("./modules/monitoring/AdminExtras"), "PlanningAccess");
const FinanceCapex = page(() => import("./modules/finance/FinanceCapex"), "FinanceCapex");
const MonitorSelection = page(() => import("./modules/monitoring/AdminExtras"), "MonitorSelection");
const ProjectApprovals = page(() => import("./modules/mm/Approvals"), "ProjectApprovals");
const IndentProgress = page(() => import("./modules/mm/Indents"), "IndentProgress");
const MmRegistration = page(() => import("./modules/mm/Chain"), "MmRegistration");
const MmStages = page(() => import("./modules/mm/Chain"), "MmStages");
const IndentSummary = page(() => import("./modules/mm/Chain"), "IndentSummary");
const TimelineMis = page(() => import("./modules/mm/Chain"), "TimelineMis");
const MmMasters = page(() => import("./modules/mm/Chain"), "MmMasters");
const RegisterDashboard = page(() => import("./modules/registers/Registers"), "RegisterDashboard");
const RegisterPage = page(() => import("./modules/registers/Registers"), "RegisterPage");
const RegisterAdmin = page(() => import("./modules/registers/Registers"), "RegisterAdmin");
const ModuleAccess = page(() => import("./modules/admin/ModuleAccess"), "ModuleAccess");
const TargetManagementHub = page(() => import("./modules/performance/TargetManagementHub"), "TargetManagementHub");
const CustomTableBuilder = page(() => import("./modules/customTables/Builder"), "CustomTableBuilder");
const CustomTablePage = page(() => import("./modules/customTables/Grid"), "CustomTablePage");
const ReportsPage = page(() => import("./modules/reports/Reports"), "ReportsPage");
const loadingPage = (
  <Box sx={{ display: "grid", placeItems: "center", minHeight: 240 }}>
    <CircularProgress size={28} aria-label="Loading page" />
  </Box>
);
function Protected() {
  const { user, loading } = useAuth();
  const { pathname } = useLocation();
  if (user?.tv_only && pathname !== '/display-unit') return <Navigate to="/display-unit" replace />;
  // Accounts created with the default password can only open Change password.
  if (user?.must_change_password && pathname !== "/account/change-password")
    return <Navigate to="/account/change-password" replace />;
  return loading ? (
    loadingPage
  ) : user ? (
    <Outlet />
  ) : (
    <Navigate to="/login" replace />
  );
}
function Allowed({
  path,
  children,
}: {
  path: string;
  children: React.ReactNode;
}) {
  const auth = useAuth();
  const item = workspacePages.find((p) => p.to === path);
  if (path === "/" && auth.user && ((!auth.user.show_dashboard && !auth.can("admin.users", true)) || !auth.moduleOn("dashboards"))) {
    return <Navigate to="/workspace/monthly-update" replace />;
  }
  return !item || canOpenPage(item, auth.can, auth.user?.grants || [], auth.user) ? (
    <Suspense fallback={loadingPage}>{children}</Suspense>
  ) : (
    <Alert severity="warning">You do not have access to this page.</Alert>
  );
}
export default function App() {
  return <BrowserRouter><AuthProvider><BrandTheme><AppRoutes /></BrandTheme></AuthProvider></BrowserRouter>;
}

/** The company's own colours (Company branding) on top of the default theme. */
function BrandTheme({ children }: { children: React.ReactNode }) {
  const brand = useBranding();
  const theme = useMemo(() => makeTheme(brand.primary_color, brand.accent_color), [brand.primary_color, brand.accent_color]);
  return <ThemeProvider theme={theme}>{children}</ThemeProvider>;
}

/** /c/<company code>: remember the company on this device and open its sign-in page. */
/** Redirect keeping the query string (e.g. ?tab=stage2). */
function RedirectWithQuery({ to }: { to: string }) {
  const { search } = useLocation();
  return <Navigate to={to + search} replace />;
}

function CompanyEntry() {
  const { code = "" } = useParams();
  rememberCompany(code);
  return <Navigate to={`/login?company=${encodeURIComponent(code.toUpperCase())}`} replace />;
}
function AppRoutes() {
  const auth = useAuth();
  const pages: Record<string, React.ReactNode> = {
    // Company home: one button per module (Employee Appraisal, Project Monitoring, MM, Finance).
    "/home": <ModuleLauncher />,
    "/project-monitoring": <Navigate to="/monitoring" replace />,
    // Project Monitoring module.
    "/monitoring": <MonitoringDashboard />,
    // Registration, stage management and tendering moved to Project MM (old links still work).
    "/monitoring/register": <Navigate to="/mm/registration" replace />,
    "/monitoring/projects": <Navigate to="/mm/stages" replace />,
    "/monitoring/details": <PmProjectDetails />,
    "/monitoring/stages": <RedirectWithQuery to="/mm/stages" />,
    "/monitoring/tendering": <Navigate to="/mm/stages?tab=tendering" replace />,
    "/monitoring/ongoing": <OngoingProjects />,
    "/monitoring/contract": <ContractWindow />,
    "/monitoring/corporate-amr": <CorporateAmrMaster />,
    "/monitoring/plant-master": <PlantAmrMaster />,
    "/monitoring/plant-scheme": <PlantAmrScheme />,
    "/monitoring/scurve": <SCurvePlanning />,
    "/monitoring/dpr": <DprPage />,
    "/monitoring/progress": <ProgressSummary />,
    "/monitoring/capex": <CapexPage />,
    "/monitoring/notesheet": <NoteSheetPage />,
    "/monitoring/contacts": <ContactsPage />,
    "/monitoring/reports": <ReportsPage module="monitoring" key="mon-reports" />,
    "/monitoring/admin/permissions": <MonitoringPermissions />,
    "/monitoring/admin/workflow": <RedirectWithQuery to="/mm/admin/workflow" />,
    "/mm/admin/workflow": <WorkflowAdmin />,
    "/monitoring/admin/corridor-tv": <RedirectWithQuery to="/display-unit" />,
    "/admin/corridor-tv": <RedirectWithQuery to="/display-unit" />,
    "/display-unit": <CorridorTv />,
    "/display-management": <CorridorTv management />,
    "/monitoring/admin/settings": <MonitoringSettings />,
    "/monitoring/admin/planning-access": <PlanningAccess />,
    "/monitoring/admin/selection": <MonitorSelection />,
    "/project-mm": <Navigate to="/mm" replace />,
    // Project MM module.
    "/mm": <AtDashboard />,
    "/mm/register": <AtRegisterPage />,
    "/mm/admin": <MmAdmin />,
    // 2026-11-28 revised hierarchical structure (modules/mm/Chain.tsx).
    "/mm/registration": <MmRegistration />,
    "/mm/stages": <MmStages />,
    "/mm/indents": <IndentSummary />,
    "/mm/timeline": <TimelineMis />,
    "/mm/masters": <MmMasters />,
    // The earlier screens stay reachable: lifecycle actions (drop / send back) and the old indent sheet.
    "/mm/stage-workflow": <StageManagement />,
    "/mm/registration-classic": <RegisterProject />,
    "/mm/indents-legacy": <IndentProgress />,
    "/mm/projects": <Navigate to="/mm/stages" replace />,
    "/mm/details": <PmProjectDetails />,
    "/mm/tendering": <Navigate to="/mm/stages" replace />,
    "/mm/approvals": <ProjectApprovals />,
    // Safety and Project PPM modules.
    "/safety": <RegisterDashboard mod="safety" key="safety" />,
    ...Object.fromEntries(["incidents", "observations", "permits", "manhours", "training"].map((k) => [`/safety/${k}`, <RegisterPage mod="safety" path={k} key={k} />])),
    "/safety/admin": <RegisterAdmin mod="safety" key="safety-admin" />,
    // PPM Dashboard and registers removed (2026-11-21); old links open Reports.
    "/ppm": <Navigate to="/ppm/reports" replace />,
    ...Object.fromEntries(["status", "milestones", "risks", "issues", "budget", "resources"].map((k) => [`/ppm/${k}`, <Navigate to="/ppm/reports" replace key={k} />])),
    "/ppm/admin": <RegisterAdmin mod="ppm" key="ppm-admin" />,
    "/ppm/reports": <ReportsPage module="ppm" key="ppm-reports" />,
    "/admin/module-access": <ModuleAccess />,
    "/project-finance": <Navigate to="/finance" replace />,
    // Project Finance module (2026-11-20).
    "/finance": <FinanceCapex />,
    "/": auth.can("admin.users", true) ? <AdminDashboard /> : auth.user?.department_head ? <DepartmentHeadDashboard /> : auth.user?.employee_id ? <IndividualDashboard /> : <EnterpriseDashboard />,
    "/performance/directory": <MasterPage kind="directory" />,
    "/roles/mappings": (
      <>
        <MasterPage kind="mappings" />
        <MasterPage kind="roles" />
      </>
    ),
    "/performance/units": <MasterPage kind="units" />,
    "/projects/assignments": (
      <>
        <ProjectAssignmentBoard />
        <MasterPage kind="projectAssignments" />
      </>
    ),
    "/admin/structure": <StructureDesigner />,
    "/admin/employees": <AdminPage name="employees" />,
    "/admin/add-employee": <AdminPage name="employees" autoCreate />,
    "/projects": <MasterPage kind="projects" />,
    // Target Management simplified (2026-11-19): FY KPA target sheet first; employee-wise screens kept below.
    // 2026-11-21: tabs — target sheet, every KPA consolidated, Project-Manager KPAs, employee-wise screens (unchanged).
    "/setup/monthly-targets": (
      <TargetManagementHub employeeWise={<>
        <TargetManagement />
        <KpaWorkspace mode="target-setup" />
      </>} />
    ),
    "/workspace/monthly-update": <KpaUpdate />,
    "/workspace/kpa": <AnnualKpa />,
    "/workspace/my-targets": <MyRoleTargets />,
    "/admin/role-targets": <RoleTargetMaster />,
    "/team/kpa-roles": <TeamKpaRoles />,
    "/reviews/pending": <MonthlyWorkspace mode="reviews" />,
    "/reviews/midyear": <FormalReviewPage type="Mid-Year" />,
    "/reviews/annual": <FormalReviewPage type="Annual" />,
    "/reports/analytics": <MonthlyWorkspace mode="reports" />,
    "/reports/projects": <ProjectWorkspace mode="report" />,
    "/reports/department": <EnterpriseDashboard mode="Department" />,
    "/admin/accounts": <UserRoleManagement />,
    "/admin/audit": (
      <>
        <AuditIntegrity />
        <AuditDownload />
        <AdminPage name="audit" />
      </>
    ),
    "/admin/evidence-files": <EvidenceFiles />,
    "/admin/weightages": <WeightageMaster />,
    "/admin/kpa-configuration": (
      <>
        <KpaConfiguration />
        <ProjectMapping />
      </>
    ),
    "/admin/settings": <SystemSettings />,
    "/platform": <SuperAdminPortal />,
    "/admin/storage": <CompanyStorage />,
    "/admin/support-access": <SupportAccess />,
    "/admin/backups": <EvidenceBackupPage />,
    // Custom Table Builder and the published tables (access per table, checked by the API).
    "/admin/custom-tables": <CustomTableBuilder />,
    "/custom-tables/design": <CustomTableBuilder />,
    "/monitoring/custom/:code": <CustomTablePage />,
    "/mm/custom/:code": <CustomTablePage />,
    "/reports/custom/:code": <CustomTablePage />,
  };
  return (
    <>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/c/:code" element={<CompanyEntry />} />
          {/* Passwords are reset by an administrator (Users & Roles); there is no self-service email reset. */}
          <Route path="/forgot-password" element={<Navigate to="/login" replace />} />
          <Route
            path="/reset-password"
            element={<PasswordPage mode="reset" />}
          />
          <Route element={<Protected />}>
            <Route
              element={
                <ReportingProvider>
                  <AppLayout />
                </ReportingProvider>
              }
            >
              <Route path="/account/change-password" element={<PasswordPage mode="change" />} />
              {Object.entries(pages).map(([path, element]) => (
                <Route
                  key={path}
                  path={path}
                  element={<Allowed path={path}>{element}</Allowed>}
                />
              ))}
            </Route>
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
    </>
  );
}
