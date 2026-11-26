import { Link, useNavigate } from "react-router-dom";
import { Alert, Button } from "@mui/material";
import { Award, Activity, Boxes, Landmark, ArrowLeft, ArrowRight, Construction, Kanban, ShieldCheck, type LucideIcon } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { get } from "../../api/client";
import { useAuth } from "../../context/AuthContext";
import { useBranding } from "../../context/branding";
import "./launcher.css";
import { HomeDashboard } from "./HomeDashboard";
import { CustomTableAlerts } from "../customTables/HomeAlerts";

export type SuiteModule = {
  key: string; // company module switch (Super Admin Portal → Modules)
  to: string;
  title: string;
  description: string;
  icon: LucideIcon;
  ready: boolean;
  planned?: string[];
};

/** The company's software suite. Employee Appraisal is the existing application. */
export const SUITE_MODULES: SuiteModule[] = [
  {
    key: "appraisal", to: "/", title: "Employee Appraisal", icon: Award, ready: true,
    description: "KPA setting, monthly updates, mid-year and annual reviews, reports.",
  },
  {
    key: "project_monitoring", to: "/monitoring", title: "Project Monitoring", icon: Activity, ready: true,
    description: "Monitoring of projects released by Project MM: S-Curve, DPR, CAPEX, delay and AMR status.",
    planned: ["Project schedule and milestones", "Physical progress (planned vs actual)", "Delay tracking and issues", "Project-wise dashboards"],
  },
  {
    key: "project_mm", to: "/mm", title: "Project MM", icon: Boxes, ready: true,
    description: "Project registration, stage approvals, approval & contract data (PR / PO, Stage-II, LOA) and the Online A/T Register.",
    planned: ["Material indents", "Purchase orders and deliveries", "Site stores and stock", "Material reconciliation"],
  },
  {
    key: "project_ppm", to: "/ppm", title: "Project PPM", icon: Kanban, ready: true,
    description: "Project portfolio management: status reports, milestones, risks, issues, budget and resources.",
  },
  {
    key: "project_safety", to: "/safety", title: "Safety", icon: ShieldCheck, ready: true,
    description: "Project-wise safety: incidents and near-misses, observations, permits to work, man-hours, training.",
  },
  {
    key: "project_finance", to: "/finance", title: "Project Finance", icon: Landmark, ready: true,
    description: "CAPEX actuals of every Ongoing project and the Capital Spares lines, April to March; shown in Project Monitoring → CAPEX.",
  },
];

function useVisibleModules() {
  const { user } = useAuth();
  const modules = user?.company?.modules;
  // Modules Admin allocated to this user (Administration → Module Access); Admin has all.
  const { data } = useQuery({ queryKey: ["home-summary"], enabled: !!user, queryFn: () => get<{ modules: Record<string, boolean> }>("/home/summary") });
  return SUITE_MODULES.filter((m) => (user?.super_admin || !modules || modules[m.key] !== false) && (user?.super_admin || data?.modules?.[m.key] !== false));
}

/** Home after sign-in: one button per module of the company's suite. */
export function ModuleLauncher() {
  const brand = useBranding();
  const modules = useVisibleModules();
  return (
    <div className="launcher-body" data-page-eyebrow={brand.short_name} data-page-title={brand.organization_name} data-page-description="Choose a module to continue.">
      <div className="launcher-grid">
        {modules.map((m) => (
          <Link key={m.key} to={m.to} className={`launcher-tile${m.ready ? "" : " upcoming"}`}>
            <span className="launcher-icon"><m.icon size={30} /></span>
            <strong>{m.title}</strong>
            <span className="launcher-desc">{m.description}</span>
            <span className="launcher-go">{m.ready ? <>Open <ArrowRight size={15} /></> : "Coming soon"}</span>
          </Link>
        ))}
      </div>
      <CustomTableAlerts />
      <HomeDashboard />
    </div>
  );
}

/** Page for a module that is not built yet. */
export function UpcomingModule({ moduleKey }: { moduleKey: string }) {
  const navigate = useNavigate();
  const m = SUITE_MODULES.find((x) => x.key === moduleKey)!;
  const visible = useVisibleModules().some((x) => x.key === moduleKey);
  return (
    <div className="launcher-body" data-page-eyebrow="Module" data-page-title={m.title} data-page-description="Under development">
      <Button startIcon={<ArrowLeft size={16} />} onClick={() => navigate("/home")} sx={{ mb: 2 }}>Home</Button>
      {!visible ? (
        <Alert severity="warning">This module is not enabled for your company.</Alert>
      ) : (
        <section className="upcoming-card">
          <span className="launcher-icon"><m.icon size={34} /></span>
          <h2 className="upcoming-title">{m.title}</h2>
          <p>{m.description}</p>
          <Alert icon={<Construction size={20} />} severity="info" sx={{ my: 2 }}>This module is under development.</Alert>
          <h3>Planned features</h3>
          <ul>{m.planned?.map((p) => <li key={p}>{p}</li>)}</ul>
        </section>
      )}
    </div>
  );
}
