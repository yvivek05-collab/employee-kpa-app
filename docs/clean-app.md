# Clean application scope

The application now exposes only the six modules and 23 navigation entries in the supplied hierarchy: Dashboard, KPA Management, Organisation, Monthly KPA, Reports & Analytics, and Admin.

Removed page URLs redirect to the personal dashboard. Workbook import is inside KPA Library; account provisioning and grants are inside User & Role Management; project mappings are inside KPA Configuration; evidence policy and financial-year setup are inside System Settings. Authentication and password recovery remain available.

Standalone bulk actual upload, weightage, target revision, profile, audit, section dashboard, project team, project actual entry, evidence repository, and assignment/history pages are removed. Bulk actual import, assignment weight editing, and target revision endpoints were removed. Project consolidation remains an internal reporting capability. Database records and evidence were preserved without a destructive migration.

Reference workbook: 259 original KPAs retained with source provenance; three project masters and 42 source-validated project mappings. Historical workbook actuals are not attributed to employees.

Validation: 41 PostgreSQL backend tests and four frontend tests passed. Browser navigation verified all 22 tabs and removed-route redirects. Production build passed. Local frontend: http://127.0.0.1:5173; backend: http://127.0.0.1:8017.

Add Employee was added under Admin at the user's request; it opens the existing employee creation dialog directly.

