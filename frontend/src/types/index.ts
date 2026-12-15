export interface Grant {
  role: string;
  scope: string;
  permissions: string[];
}
export interface User {
  id: string;
  full_name: string;
  email: string | null;
  organization_id: string;
  employee_id: string | null;
  show_dashboard: boolean;
  show_reports: boolean;
  must_change_password?: boolean;
  /** Chosen to inaugurate the portal; the ceremony plays on sign-in. */
  inaugurate?: boolean;
  inauguration_voice?: { mode: "system" | "recording"; voice: string; message: string; audio: string | null } | null;
  /** Super Admin: full rights, and the only one who sees System Settings → Branding. */
  super_admin?: boolean;
  department_head?: boolean;
  /** May create / edit the Organisation Structure (Admin or an employee Admin nominated). */
  display_unit?: boolean;
  tv_only?: boolean;
  structure_editor?: boolean;
  /** Menu pages (tabs) Admin restricted to other roles. */
  hidden_pages?: string[];
  /** Project Manager or given planning access: CAPEX + S-Curve on those projects. */
  pm_planner?: boolean;
  employee_number?: string | null;
  designation?: string | null;
  permissions: string[];
  grants: Grant[];
  /** The user's company and the switches the platform Super Admin set for it. */
  company?: Company;
  /** Super Admin support access in progress for this session. */
  support?: { session_id: string; super_admin: string; started_at: string; ends_at: string; reason: string } | null;
}
export interface Company {
  id: string;
  code: string;
  name: string;
  status: string;
  plan: string;
  subscription_end: string | null;
  subscription_state: "active" | "grace" | "expired";
  grace_ends: string | null;
  user_limit: number | null;
  active_users: number;
  modules: Record<string, boolean>;
  admin_permissions: Record<string, boolean>;
}
export interface RecordRow {
  id: string;
  version?: number;
  [key: string]: unknown;
}
export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}
export interface Envelope<T> {
  success: boolean;
  message: string;
  data: T;
}
