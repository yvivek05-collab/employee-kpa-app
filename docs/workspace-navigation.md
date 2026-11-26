# Workspace navigation

The administrator sidebar has six top-level choices: Dashboard, People & Organization, KPA Setup, Performance, Reports, Administration. Categories expand one at a time and open automatically for the current page. The employee sidebar contains only Dashboard and My KPA (plans, targets, monthly updates, evidence, history).

Duplicates and unfinished system settings were removed from the sidebar. Organization identity and cycle settings remain available in their respective categories. Existing KPA-library and assignment links redirect to the redesigned pages.

The Python API enforces employee ownership independently of React navigation. Business roles map KPAs; security roles grant permissions. Normal employee accounts must use self scope. The system administrator has organization-level performance administration access.

Add/Edit Employee and the employee table contain exactly SAIL PL NO, RSP PL NO, NAME, DEPARTMENT, DESIGNATION and MOBILE NO. The import template uses the same six columns. Email is optional in storage and is not requested in the employee form. Existing email and officer data are retained when omitted from an update. Plant is inferred from the selected department; department and designation import values resolve against existing active masters by code or unique name. Linked accounts without email sign in using SAIL PL NO.

Reporting and Reviewing Officers are assigned separately through Organization Structure / Reporting Hierarchy. Basic employee edits preserve those assignments. Published dated relationships override legacy officer values for the configured employee and relationship type.
