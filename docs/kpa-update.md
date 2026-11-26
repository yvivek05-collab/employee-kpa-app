# Key Performance Area module

Current specification: the user's attached KPA Module Redesign command prompt. This supersedes the earlier requirement for a fresh evidence upload before every draft save.

The expandable Key Performance Area menu contains KPA Update and KPA. KPA Update is a compact monthly table using the single financial-year/reporting-month selector pair in the top bar, full assigned KPA titles, read-only targets, editable actuals, Upload and View actions, per-row Save, Save All and Complete. Switching months does not change the financial-year assignment list. Stored values remain associated with their own monthly records. Year/month selections persist for refreshes within the browser session.

Draft actuals can be saved without evidence. The displayed states are Not Updated, Draft, Evidence Pending and Completed. Complete submits into the existing review workflow; Submitted/Under Review/Approved retain their underlying states and locks. Completion requires at least one current, non-rejected evidence document. Existing valid files can be reused. Server-side unit validation, versions, permissions, period locks and audit history remain active.

KPA is the read-only annual matrix. All 12 months have exactly Target, Actual and Evidence subcolumns. KPA/UoM columns and month headers remain fixed within the scrollable matrix. It uses the same assigned-plan and monthly sources as the update window. The Excel download preserves all monthly groups and includes evidence filenames, project and role context. Employee and project filters use server-scoped data; employees cannot export another employee's records.

Evidence supports multiple files, filename/date/uploader metadata, PDF/image/text in-app preview, download, and removal for writable draft records. Excel and Word files download for opening in their respective applications. Removal preserves the file bytes and metadata for audit history and excludes the document from current evidence/completion checks. Submitted evidence remains locked.

No migration, data reset or assignment changes were needed. Validation: 43 backend tests passed on dedicated PostgreSQL, production build passed, browser navigation and a synchronized monthly/annual flow passed, including drafts without evidence, separate April/May data, reuse of evidence, refresh persistence, 12 month groups / 36 subcolumns, preview and mobile overflow checks.

Monthly-window cleanup: duplicate in-window year/month, employee and project filters were removed. Evidence uses an attachment icon and View button. View automatically opens the preview for one supported current file, or presents the attachment list when there are multiple files. The annual matrix retains its authorized employee/project filters.


Financial-year selectors now use short April–March labels and show only the current Indian financial year and previous two, newest first. The missing 2025-26 and 2024-25 calendars were added as Draft; existing calendar statuses and records were retained. Current-year calculation is tested at the April 1 India-time boundary.


## Latest save and cutoff policy

The latest user request replaces the separate draft/complete controls with one bottom Save button. Actuals and existing/new evidence are saved through an atomic batch transaction; each saved actual requires valid current evidence. Save submits the entry into the retained review workflow. A failed row prevents the batch of actual changes from committing.

Reporting-month options use April-26, May-26, etc., without an All months option. The selected month persists and defaults to the current available month.

Employees may correct saved actuals and add/remove evidence through the fifth calendar day after month-end, inclusive, using the organization's timezone. From the sixth day onward only Admin may correct records. Admin can correct closed historical years. Correcting a submitted/approved entry records its prior state and reopens it; Save sends it for review again. Approved targets remain locked. Existing records, evidence versions and audit history are retained.

The read API supplies can_edit_actual and edit_deadline. The server enforces date and role checks for actual saves, uploads, replacement and removal. Tests cover fifth/sixth-day boundaries, leap years, submitted/approved corrections, Admin historical edits, and atomic multiple-row saves.

## Annual matrix simplification

The annual KPA window now uses only the top-bar Financial Year selector. Its Reporting Month selector is hidden, and the duplicate in-window year, employee and project controls have been removed. Each Evidence cell retains a paperclip and View option. The paperclip is blue/active only when that month's actual and current attachments have been saved (submitted, under review or approved); otherwise it is grey and View is disabled. Both the active paperclip and View open the same evidence dialog, with automatic single-document preview and a list for multiple attachments. Uploads and edits remain in KPA Update.
