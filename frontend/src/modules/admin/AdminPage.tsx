import dayjs from "dayjs";
import {
  ResourcePage,
  statusColumn,
  type Resource,
  type Field,
} from "../../components/ResourcePage";
const activeField: Field = {
  key: "is_active",
  label: "Active (true / false)",
  type: "select",
  options: ["true", "false"],
  default: "true",
  required: true,
};
export const resources: Record<string, Resource> = {
  employees: {
    title: "Employee List",
    eyebrow: "PEOPLE & ORGANIZATION",
    description:
      "Employee identity, department, designation, email ID and mobile number. Reporting officers are assigned through Organization Structure.",
    endpoint: "/employees",
    permission: "employee.create",
    editPermission: "employee.edit",
    columns: [
      { key: "employee_number", label: "SAIL Personal Number" },
      { key: "full_name", label: "Employee Name" },
      { key: "department_name", label: "DEPARTMENT" },
      { key: "designation_name", label: "DESIGNATION" },
      { key: "email", label: "Email ID" },
      { key: "mobile", label: "MOBILE NO" },
    ],
    fields: [
      { key: "employee_number", label: "SAIL Personal Number", required: true },
      { key: "full_name", label: "Employee Name", required: true },
      {
        key: "department_id",
        label: "DEPARTMENT",
        type: "lookup",
        lookup: "/organization-nodes?kind=department",
        required: true,
      },
      {
        key: "designation_id",
        label: "DESIGNATION",
        type: "lookup",
        lookup: "/organization-nodes?kind=designation",
        required: true,
      },
      { key: "email", label: "Email ID", type: "email" },
      {
        key: "status",
        label: "Employment status",
        type: "select",
        options: ["Active", "Inactive", "Transferred", "Retired", "Separated"],
        default: "Active",
        required: true,
      },
      { key: "mobile", label: "MOBILE NO" },
    ],
  },
  organizations: {
    title: "Organization",
    eyebrow: "ADMINISTRATION",
    description: "Maintain your organization identity and display timezone.",
    endpoint: "/organizations",
    permission: "organization.create",
    editPermission: "organization.edit",
    columns: [
      { key: "code", label: "Code" },
      { key: "name", label: "Organization" },
      { key: "timezone", label: "Timezone" },
    ],
    fields: [
      activeField,
      { key: "code", label: "Organization code", required: true },
      { key: "name", label: "Organization name", required: true },
      {
        key: "timezone",
        label: "IANA timezone",
        default: "Asia/Kolkata",
        required: true,
      },
    ],
  },
  structure: {
    title: "Organization structure",
    eyebrow: "ADMINISTRATION",
    description:
      "Define plants, departments, sections and supporting employee masters.",
    endpoint: "/organization-nodes",
    permission: "organization.edit",
    columns: [
      { key: "code", label: "Code" },
      { key: "name", label: "Name" },
      { key: "kind", label: "Master type" },
    ],
    fields: [
      activeField,
      {
        key: "kind",
        label: "Master type",
        type: "select",
        options: [
          "plant",
          "department",
          "section",
          "designation",
          "grade",
          "location",
        ],
        default: "plant",
        required: true,
      },
      { key: "code", label: "Code", required: true },
      { key: "name", label: "Name", required: true },
      {
        key: "parent_id",
        label: "Parent (department → plant; section → department)",
        type: "lookup",
        lookup: "/organization-nodes",
      },
    ],
  },
  cycles: {
    title: "Financial Year Management",
    eyebrow: "PERFORMANCE SETUP",
    description:
      "Configure April–March financial years, monthly periods and reporting deadlines. Opened years retain their configuration.",
    endpoint: "/appraisal-cycles",
    permission: "cycle.manage",
    detail: "periods",
    columns: [
      { key: "name", label: "Cycle" },
      { key: "start_date", label: "Start date" },
      { key: "end_date", label: "End date" },
      statusColumn(),
      { key: "submission_frequency", label: "Frequency" },
    ],
    fields: [
      { key: "name", label: "Cycle name", required: true },
      { key: "start_date", label: "Start date", type: "date", required: true },
      { key: "end_date", label: "End date", type: "date", required: true },
      {
        key: "status",
        label: "Status",
        type: "select",
        options: ["Draft", "Open", "Closed", "Archived"],
        default: "Draft",
        required: true,
      },
      {
        key: "submission_frequency",
        label: "Submission frequency",
        type: "select",
        options: ["Monthly", "Quarterly"],
        default: "Monthly",
        required: true,
      },
      {
        key: "deadline_day",
        label: "Deadline day in following month",
        type: "number",
        min: 1,
        max: 28,
        default: 5,
        required: true,
      },
      {
        key: "grace_days",
        label: "Grace period (days)",
        type: "number",
        min: 0,
        max: 31,
        default: 3,
        required: true,
      },
    ],
  },
  audit: {
    title: "Audit trail",
    eyebrow: "GOVERNANCE",
    description:
      "A read-only record of account activity and changes within your organization.",
    endpoint: "/audit-logs",
    permission: "audit.view",
    readonly: true,
    fields: [],
    columns: [
      {
        key: "created_at",
        label: "Time (UTC)",
        render: (r) =>
          dayjs(String(r.created_at)).format("DD MMM YYYY, HH:mm:ss"),
      },
      { key: "action", label: "Action" },
      { key: "entity_type", label: "Entity" },
      { key: "user_id", label: "Actor ID" },
      { key: "request_id", label: "Request ID" },
    ],
  },
};
export function AdminPage({
  name,
  autoCreate = false,
}: {
  name: string;
  autoCreate?: boolean;
}) {
  return (
    <ResourcePage
      key={`${name}-${autoCreate}`}
      autoCreate={autoCreate}
      config={resources[name]}

    />
  );
}

