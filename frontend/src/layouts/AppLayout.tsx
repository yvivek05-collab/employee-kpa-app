import { NavLink, Outlet, Link, useLocation } from "react-router-dom";
import { useEffect, useRef, useState } from "react";
import {
  Avatar,
  Button,
  IconButton,
  Alert,
  TextField,
  MenuItem,
  Badge,
  Menu as AccountMenu,
} from "@mui/material";
import { Menu, LogOut, ChevronDown, Bell, KeyRound, LayoutGrid } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { get } from "../api/client";
import { useReporting } from "../context/ReportingContext";
import { useAuth } from "../context/AuthContext";
import { errorMessage } from "../api/client";
import { PlantBrand } from "../components/PlantBrand";
import { AppFooter } from "../components/AppFooter";
import { SupportBanner } from "../components/SupportBanner";
import { useBranding } from "../context/branding";
import { Inauguration } from "../components/Inauguration";
import { MonitoringBell } from "../modules/monitoring/Bell";
import { navigation, companyNavigation, monitoringNavigation, mmNavigation, safetyNavigation, ppmNavigation, financeNavigation, isSafetyPath, isPpmPath, isMonitoringPath, isMmPath, isFinancePath, COMPANY_PATHS, canOpenPage, withCustomTables, type CustomMenuItem } from "../navigation";
import { reportingMonthLabel } from "../context/financialYears";
export function AppLayout() {
  const brand = useBranding();
  const auth = useAuth(),
    [collapsed, setCollapsed] = useState(false),
    [error, setError] = useState("");
  const [accountAnchor, setAccountAnchor] = useState<HTMLElement | null>(null);
  const [mobileOpen, setMobileOpen] = useState(false);
  const admin = auth.can("performance.manage", true);
  const { pathname, search } = useLocation();
  // Company home and shared data (Organisation Structure, Employee List) use the company menu;
  // everything else is the Employee Appraisal module.
  const companyMenu = COMPANY_PATHS.has(pathname);
  const monitoringMenu = isMonitoringPath(pathname);
  const mmMenu = isMmPath(pathname);
  const safetyMenu = isSafetyPath(pathname), ppmMenu = isPpmPath(pathname), financeMenu = isFinancePath(pathname);
  // Published custom tables join the menu of the module they were published to.
  const { data: customMenu } = useQuery({
    queryKey: ["custom-menu"],
    enabled: !!auth.user && !auth.user.must_change_password && !auth.user.tv_only,
    staleTime: 60_000,
    queryFn: () => get<CustomMenuItem[]>("/custom-tables/menu"),
  });
  const groups = companyMenu ? companyNavigation : withCustomTables(monitoringMenu ? monitoringNavigation : mmMenu ? mmNavigation : safetyMenu ? safetyNavigation : ppmMenu ? ppmNavigation : financeMenu ? financeNavigation : navigation, customMenu);
  const reportsPage = ppmNavigation.flatMap(group => group.pages).find(page => page.to === "/ppm/reports")!;
  const { data: reportMenu } = useQuery({
    queryKey: ["reports", "ppm", "catalog"],
    enabled: ppmMenu && canOpenPage(reportsPage, auth.can, auth.user?.grants || [], auth.user),
    queryFn: () => get<{ reports: { key: string; title: string }[] }>("/ppm/reports/catalog"),
  });
  const selectedReport = new URLSearchParams(search).get("r") || reportMenu?.reports[0]?.key;
  const reporting = useReporting();
  const { data: activity } = useQuery({
    queryKey: ["header-activity", reporting.params],
    enabled: !auth.user?.must_change_password && auth.moduleOn("dashboards") && (!!auth.user?.show_dashboard || auth.can("admin.users", true)),
    queryFn: () =>
      get<{ statuses: Record<string, number>; pending: number }>(
        "/performance/workflow/dashboard",
        { ...reporting.params, scope_mode: "My" },
      ),
  });
  // Notices for company administrators (e.g. user limit reached), from the last 7 days.
  const companyAdmin = !!auth.user?.grants.some(g => g.scope === "organization");
  const [dismissed, setDismissed] = useState<string[]>([]);
  const { data: notices } = useQuery({
    queryKey: ["company-notices"],
    enabled: !auth.user?.must_change_password && companyAdmin && auth.moduleOn("notifications"),
    queryFn: () => get<{ id: string; title: string; message: string; created_at: string }[]>("/notifications"),
  });
  const weekAgo = Date.now() - 7 * 864e5;
  const companyNotices = (notices || []).filter(n => !dismissed.includes(n.id) && new Date(n.created_at).getTime() > weekAgo).slice(0, 3);
  const [expanded, setExpanded] = useState("");
  const mainRef = useRef<HTMLElement>(null);
  const [pageContext, setPageContext] = useState<{ eyebrow: string; title: string; description: string } | null>(null);
  useEffect(() => {
    const active = groups.find((group) =>
      group.pages.some((page) => page.to === pathname),
    );
    setExpanded(active?.title || "");
  }, [pathname, admin]);
  useEffect(() => {
    const main = mainRef.current;
    if (!main) return;
    const updateHeading = () => {
      const explicit = main.querySelector<HTMLElement>("[data-page-title]");
      if (explicit) {
        const next = {eyebrow: explicit.dataset.pageEyebrow || "", title: explicit.dataset.pageTitle || "", description: explicit.dataset.pageDescription || ""};
        setPageContext(previous => previous?.eyebrow === next.eyebrow && previous.title === next.title && previous.description === next.description ? previous : next);
        return;
      }
      const heading = main.querySelector<HTMLElement>(".employee-list-heading, .page-heading, .enterprise-heading, .kpa-library-hero");
      if (!heading) {
        const item = groups.flatMap(group => group.pages).find(page => page.to === pathname);
        // Compare before setting: a new object on every pass would re-render forever.
        setPageContext(previous => !item ? null : previous && !previous.eyebrow && previous.title === item.label && !previous.description ? previous : { eyebrow: "", title: item.label, description: "" });
        return;
      }
      heading.classList.add("heading-moved");
      heading.classList.toggle("heading-moved-empty", heading !== main.querySelector(".employee-list-heading") && heading.children.length < 2);
      const next = {
        eyebrow: heading.querySelector<HTMLElement>(".eyebrow")?.textContent?.trim() || "",
        title: heading.querySelector<HTMLElement>("h1")?.textContent?.trim() || "",
        description: heading.querySelector<HTMLElement>("p")?.textContent?.trim() || "",
      };
      setPageContext(previous => previous?.eyebrow === next.eyebrow && previous.title === next.title && previous.description === next.description ? previous : next);
    };
    updateHeading();
    const observer = new MutationObserver(updateHeading);
    observer.observe(main, { childList: true, subtree: true });
    return () => observer.disconnect();
  }, [pathname, groups]);
  return (
    <div
      className={`shell ${collapsed ? "collapsed" : ""} ${mobileOpen ? "mobile-open" : ""}`}
    >
      {/* Flowers only for the user an administrator chose to inaugurate the portal. */}
      {auth.user?.inaugurate && !auth.user.must_change_password && <Inauguration />}
      {mobileOpen && (
        <button
          className="mobile-nav-backdrop"
          aria-label="Close navigation"
          onClick={() => setMobileOpen(false)}
        />
      )}
      <aside
        className="sidebar"
        onClick={(e) => {
          if ((e.target as HTMLElement).closest("a")) setMobileOpen(false);
        }}
      >
        <PlantBrand to="/home" />
        <div className="workspace-label">{companyMenu ? brand.short_name.toUpperCase() : monitoringMenu ? "PROJECT MONITORING" : mmMenu ? "PROJECT MM" : safetyMenu ? "SAFETY" : ppmMenu ? "PROJECT PPM" : "EMPLOYEE APPRAISAL"}</div>
        <nav aria-label="Main navigation">
          {/* Back to the company's home (module buttons, Organisation Structure, Employee List). */}
          {!companyMenu && <NavLink to="/home" end aria-label="Home" title="Home">
            <LayoutGrid size={19} />
            <span>Home</span>
          </NavLink>}
          {groups.map((group) => {
            const pages = group.pages.filter((page) =>
              canOpenPage(page, auth.can, auth.user?.grants || [], auth.user),
            );
            if (!pages.length) return null;
            const Icon = pages[0].icon;
            const active = pages.some((page) => page.to === pathname);
            const isOpen = expanded === group.title;
            const reportGroup = ppmMenu && pages.some(page => page.to === "/ppm/reports") && !!reportMenu?.reports.length;
            if (pages.length === 1 && !reportGroup && group.title !== "Digital Display")
              return (
                <NavLink
                  key={group.title}
                  to={pages[0].to}
                  end
                  aria-label={pages[0].label}
                  title={pages[0].label}
                >
                  <Icon size={19} />
                  <span>{pages[0].label}</span>
                </NavLink>
              );
            return (
              <section
                className="nav-category"
                key={group.title}
                aria-label={group.title}
              >
                <button
                  type="button"
                  className={`nav-category-toggle ${active ? "current" : ""}`}
                  title={group.title}
                  aria-expanded={isOpen}
                  aria-controls={`nav-${group.title.replaceAll(" ", "-")}`}
                  onClick={() => setExpanded(isOpen ? "" : group.title)}
                >
                  <Icon size={19} />
                  <span>{group.title}</span>
                  <ChevronDown
                    className={isOpen ? "chevron open" : "chevron"}
                    size={15}
                  />
                </button>
                {isOpen && (
                  <div
                    className="nav-children"
                    id={`nav-${group.title.replaceAll(" ", "-")}`}
                  >
                    {reportGroup && reportMenu?.reports.map(report => (
                      <NavLink key={report.key} to={"/ppm/reports?r=" + encodeURIComponent(report.key)}
                        className={() => active && selectedReport === report.key ? "active" : ""}
                        title={report.title}><Icon size={16} /><span>{report.title}</span></NavLink>
                    ))}
                    {pages.filter(page => !reportGroup || page.to !== "/ppm/reports").map((page) => (
                      <NavLink
                        key={page.to}
                        to={page.to}
                        end
                        title={page.label}
                        aria-label={page.label}
                      >
                        <page.icon size={16} />
                        <span>{page.label}</span>
                      </NavLink>
                    ))}
                  </div>
                )}
              </section>
            );
          })}
        </nav>
      </aside>
      <div className="main-shell">
        <SupportBanner />
        <header
          className={`topbar ${pathname === "/workspace/kpa" ? "annual-topbar" : ""}`}
        >
          <div>
            <IconButton
              aria-label="Toggle navigation"
              onClick={() =>
                window.matchMedia("(max-width: 850px)").matches
                  ? setMobileOpen(!mobileOpen)
                  : setCollapsed(!collapsed)
              }
            >
              <Menu size={21} />
            </IconButton>
          </div>
          {pageContext && <div className={`topbar-page-context${pageContext.title === "Organization Structure" ? " topbar-page-context-centered" : ""}`}><span>{pageContext.eyebrow}</span><strong>{pageContext.title}</strong>{pageContext.description && <small>{pageContext.description}</small>}</div>}
          <div>
            {(pathname === "/workspace/monthly-update" || pathname === "/setup/monthly-targets") && <TextField
              select
              label="Financial year"
              value={reporting.cycleId}
              onChange={(e) => reporting.setCycleId(e.target.value)}
              className="header-select"
            >
              {!reporting.cycles.length && (
                <MenuItem value="">No financial year</MenuItem>
              )}
              {reporting.cycles.map((c) => (
                <MenuItem value={c.id} key={c.id}>
                  {c.name}
                </MenuItem>
              ))}
            </TextField>}
            {pathname === "/workspace/monthly-update" && (
              <TextField
                select
                label="Reporting month"
                value={reporting.periodId}
                onChange={(e) => reporting.setPeriodId(e.target.value)}
                className="header-select"
                slotProps={{
                  inputLabel: { shrink: true },
                  select: { displayEmpty: true },
                }}
              >
                {(
                  reporting.cycles.find((c) => c.id === reporting.cycleId)
                    ?.periods || []
                ).map((p) => (
                  <MenuItem value={p.id} key={p.id}>
                    {reportingMonthLabel(String(p.start_date))}
                  </MenuItem>
                ))}
              </TextField>
            )}
            {mmMenu || safetyMenu || ppmMenu ? null : monitoringMenu ? <MonitoringBell /> : <IconButton
              component={Link}
              to={
                auth.can("performance.approve")
                  ? "/reviews/pending"
                  : "/workspace/monthly-update"
              }
              aria-label="Pending notifications"
            >
              <Badge
                badgeContent={
                  auth.can("performance.approve")
                    ? (activity?.statuses.Submitted || 0) +
                      (activity?.statuses.Resubmitted || 0)
                    : activity?.pending || 0
                }
                color="primary"
              >
                <Bell size={20} />
              </Badge>
            </IconButton>}
            <Button aria-label="User account menu" aria-haspopup="menu" aria-expanded={!!accountAnchor} onClick={e => setAccountAnchor(e.currentTarget)} sx={{ textTransform: 'none', textAlign: 'left', color: 'inherit', gap: 1 }} endIcon={<ChevronDown size={15}/>}>
              <Avatar
                sx={{
                  bgcolor: "#0f2a4a",
                  color: "#fff",
                  width: 32,
                  height: 32,
                  fontSize: 14,
                  fontWeight: 600,
                }}
              >
                {auth.user?.full_name.slice(0, 1)}
              </Avatar>
              <span className="account-identity" title={`Role: ${Array.from(new Set((auth.user?.grants || []).map(g => g.role).filter(Boolean))).join(", ") || "—"}`}><strong>{auth.user?.full_name}</strong>
              <small>
                {[auth.user?.designation, Array.from(new Set((auth.user?.grants || []).map(g => g.role).filter(Boolean))).join(", ")].filter(Boolean).join(" · ")}
                {auth.user?.employee_number
                  ? ` · ${auth.user.employee_number}`
                  : ""}
              </small></span>
            </Button>
            <AccountMenu anchorEl={accountAnchor} open={!!accountAnchor} onClose={() => setAccountAnchor(null)}>
              <MenuItem component={Link} to="/account/change-password" onClick={() => setAccountAnchor(null)}><KeyRound size={16} style={{ marginRight: 10 }} />Change password</MenuItem>
              <MenuItem
                onClick={() => {
                  setAccountAnchor(null);
                  auth.logout().catch((e) => setError(errorMessage(e)));
                }}
              >
                <LogOut size={16} style={{ marginRight: 10 }} />
                Sign out
              </MenuItem>
            </AccountMenu>
          </div>
        </header>
        <main className="page" ref={mainRef}>
          {error && <Alert severity="error">{error}</Alert>}
          {auth.user?.company?.subscription_state === "grace" && !auth.user.super_admin && (
            <Alert severity="warning" sx={{ mb: 2 }}>
              Your company's subscription expired on {auth.user.company.subscription_end}. Access continues during the grace period until {auth.user.company.grace_ends}. Contact the platform administrator to renew.
            </Alert>
          )}
          {companyNotices.map(n => (
            <Alert key={n.id} severity="info" sx={{ mb: 1 }} onClose={() => setDismissed(d => [...d, n.id])}>
              <strong>{n.title}.</strong> {n.message}
            </Alert>
          ))}
          <Outlet />
          <AppFooter brand={brand} />
        </main>
      </div>
    </div>
  );
}
