"""Definitions of the Safety and Project PPM registers: kinds, fields and workflows.

Field types: text, textarea, number, money, date, select, user.
Common fields map to real columns: title, event_date, owner_id, due_date. Others go in ``data``.
Workflow: ``states`` (first = initial), ``moves`` (from, to, right) where right is "edit" or
"approve"; states in ``closed`` set closed_on when reached. A kind with one state has no workflow."""
from __future__ import annotations

SEVERITY = ["Low", "Medium", "High", "Critical"]
RAG = ["Green", "Amber", "Red"]
LMH = ["Low", "Medium", "High"]


def f(key, label, type="text", options=None, required=False, list=False, help=""):
    return {"key": key, "label": label, "type": type, "options": options or [], "required": required, "list": list, "help": help}


COMMON = {"title", "event_date", "owner_id", "due_date"}

# ------------------------------------------------------------------ Safety
INCIDENT_TYPES = ["Near Miss", "First Aid Case", "Medical Treatment Case", "Lost Time Injury", "Fatality",
                  "Property Damage", "Fire", "Environmental", "Dangerous Occurrence"]
RECORDABLE = {"Medical Treatment Case", "Lost Time Injury", "Fatality"}
LTI = {"Lost Time Injury", "Fatality"}

SAFETY = {
    "key": "project_safety", "label": "Safety", "prefix": "safety", "route": "/safety",
    "kinds": {
        "incident": {
            "label": "Incidents & Near-misses", "single": "Incident", "ref": "INC", "path": "incidents",
            "fields": [
                f("incident_type", "Type", "select", INCIDENT_TYPES, True, True),
                f("title", "Short description", required=True, list=True),
                f("event_date", "Date of occurrence", "date", required=True, list=True),
                f("time", "Time"),
                f("location", "Location / area", list=True),
                f("severity", "Severity", "select", SEVERITY, True, True),
                f("injured_person", "Injured / affected person(s)"),
                f("persons_involved", "No. of persons involved", "number"),
                f("man_days_lost", "Man-days lost", "number"),
                f("description", "What happened", "textarea", required=True),
                f("immediate_action", "Immediate action taken", "textarea"),
                f("root_cause", "Root cause (investigation)", "textarea"),
                f("corrective_action", "Corrective & preventive action (CAPA)", "textarea"),
                f("owner_id", "Action owner", "user", list=True),
                f("due_date", "CAPA target date", "date", list=True),
            ],
            "states": ["Reported", "Under Investigation", "Action Pending", "Closed"],
            "moves": [("Reported", "Under Investigation", "edit"), ("Under Investigation", "Action Pending", "edit"),
                      ("Action Pending", "Under Investigation", "edit"), ("Under Investigation", "Closed", "approve"),
                      ("Action Pending", "Closed", "approve"), ("Reported", "Closed", "approve"), ("Closed", "Action Pending", "approve")],
            "closed": ["Closed"],
            "close_needs": {"Closed": ["root_cause", "corrective_action"]},
        },
        "observation": {
            "label": "Observations & Inspections", "single": "Observation", "ref": "OBS", "path": "observations",
            "fields": [
                f("obs_type", "Type", "select", ["Unsafe Act", "Unsafe Condition", "Good Practice", "Inspection", "Audit"], True, True),
                f("title", "Observation / inspection", required=True, list=True),
                f("event_date", "Date", "date", required=True, list=True),
                f("location", "Location / area", list=True),
                f("category", "Category", "select", ["PPE", "Housekeeping", "Working at Height", "Electrical", "Lifting", "Excavation",
                                                     "Fire", "Traffic", "Scaffolding", "Tools & Equipment", "Other"], list=True),
                f("severity", "Risk level", "select", SEVERITY, list=True),
                f("score", "Inspection score (%)", "number", help="For checklist inspections / audits"),
                f("findings", "Findings", "textarea", required=True),
                f("action", "Action required / taken", "textarea"),
                f("owner_id", "Action owner", "user", list=True),
                f("due_date", "Target date", "date", list=True),
            ],
            "states": ["Open", "Action Taken", "Closed"],
            "moves": [("Open", "Action Taken", "edit"), ("Action Taken", "Open", "approve"), ("Action Taken", "Closed", "approve"),
                      ("Open", "Closed", "approve"), ("Closed", "Open", "approve")],
            "closed": ["Closed"],
        },
        "permit": {
            "label": "Permits to Work", "single": "Permit", "ref": "PTW", "path": "permits",
            "fields": [
                f("permit_type", "Permit type", "select", ["Hot Work", "Working at Height", "Confined Space", "Electrical Isolation",
                                                           "Excavation", "Lifting", "General"], True, True),
                f("title", "Work description", required=True, list=True),
                f("event_date", "Valid from", "date", required=True, list=True),
                f("valid_to", "Valid to", "date", required=True, list=True),
                f("location", "Location / equipment", list=True),
                f("contractor", "Contractor / agency", list=True),
                f("workers", "No. of workers", "number"),
                f("hazards", "Hazards identified", "textarea"),
                f("precautions", "Precautions / isolations", "textarea", required=True),
                f("owner_id", "Permit receiver (responsible)", "user"),
            ],
            "states": ["Requested", "Approved", "Closed", "Rejected", "Cancelled"],
            "moves": [("Requested", "Approved", "approve"), ("Requested", "Rejected", "approve"), ("Requested", "Cancelled", "edit"),
                      ("Approved", "Closed", "edit"), ("Approved", "Cancelled", "approve")],
            "closed": ["Closed", "Rejected", "Cancelled"],
        },
        "manhours": {
            "label": "Man-hours", "single": "Man-hours entry", "ref": "MH", "path": "manhours",
            "fields": [
                f("event_date", "Month (any date in it)", "date", required=True, list=True),
                f("title", "Period / remark", list=True, help="Filled automatically when left blank"),
                f("employees", "Own employees (avg.)", "number", list=True),
                f("contract_workers", "Contract workers (avg.)", "number", list=True),
                f("man_hours", "Man-hours worked", "number", required=True, list=True),
            ],
            "states": ["Recorded"], "moves": [], "closed": [],
        },
        "training": {
            "label": "Training & Toolbox Talks", "single": "Training", "ref": "TRN", "path": "training",
            "fields": [
                f("training_type", "Type", "select", ["Toolbox Talk", "Induction", "Safety Training", "Mock Drill", "Safety Meeting"], True, True),
                f("title", "Topic", required=True, list=True),
                f("event_date", "Date", "date", required=True, list=True),
                f("trainer", "Conducted by", list=True),
                f("participants", "Participants", "number", required=True, list=True),
                f("duration_hours", "Duration (hours)", "number", list=True),
                f("remarks", "Remarks", "textarea"),
            ],
            "states": ["Recorded"], "moves": [], "closed": [],
        },
    },
}

# ------------------------------------------------------------------ Project PPM
PPM = {
    "key": "project_ppm", "label": "Project PPM", "prefix": "ppm", "route": "/ppm",
    "kinds": {
        "status": {
            "label": "Status Reports", "single": "Status report", "ref": "SR", "path": "status",
            "fields": [
                f("event_date", "Report date", "date", required=True, list=True),
                f("title", "Reporting period", required=True, list=True, help="e.g. Week 46 / Nov 2026"),
                f("overall", "Overall health", "select", RAG, True, True),
                f("schedule_rag", "Schedule", "select", RAG, True, True),
                f("cost_rag", "Cost", "select", RAG, True, True),
                f("scope_rag", "Scope / quality", "select", RAG, list=True),
                f("progress", "Physical progress (%)", "number", list=True),
                f("summary", "Summary", "textarea", required=True),
                f("achievements", "Achievements this period", "textarea"),
                f("next_steps", "Plan for next period", "textarea"),
                f("help_needed", "Decisions / support needed", "textarea"),
            ],
            "states": ["Draft", "Submitted", "Reviewed"],
            "moves": [("Draft", "Submitted", "edit"), ("Submitted", "Draft", "approve"), ("Submitted", "Reviewed", "approve")],
            "closed": ["Reviewed"],
        },
        "milestone": {
            "label": "Milestones", "single": "Milestone", "ref": "MS", "path": "milestones",
            "fields": [
                f("title", "Milestone", required=True, list=True),
                f("event_date", "Baseline date", "date", required=True, list=True),
                f("forecast_date", "Forecast date", "date", list=True),
                f("actual_date", "Actual date", "date", list=True),
                f("weight", "Weight (%)", "number"),
                f("owner_id", "Owner", "user", list=True),
                f("description", "Description / deliverable", "textarea"),
            ],
            "states": ["Planned", "In Progress", "Completed", "Cancelled"],
            "moves": [("Planned", "In Progress", "edit"), ("In Progress", "Completed", "edit"), ("Planned", "Completed", "edit"),
                      ("Completed", "In Progress", "approve"), ("Planned", "Cancelled", "approve"), ("In Progress", "Cancelled", "approve")],
            "closed": ["Completed", "Cancelled"],
            "close_needs": {"Completed": ["actual_date"]},
        },
        "risk": {
            "label": "Risks", "single": "Risk", "ref": "RSK", "path": "risks",
            "fields": [
                f("title", "Risk", required=True, list=True),
                f("event_date", "Raised on", "date", required=True, list=True),
                f("category", "Category", "select", ["Technical", "Schedule", "Cost", "Contractual", "Safety", "Statutory",
                                                     "Land / ROW", "Other"], True, True),
                f("probability", "Probability", "select", LMH, True, True),
                f("impact", "Impact", "select", LMH, True, True),
                f("description", "Description / cause", "textarea"),
                f("mitigation", "Mitigation plan", "textarea", required=True),
                f("owner_id", "Risk owner", "user", list=True),
                f("due_date", "Review / target date", "date", list=True),
            ],
            "states": ["Open", "Mitigating", "Closed"],
            "moves": [("Open", "Mitigating", "edit"), ("Mitigating", "Open", "edit"), ("Open", "Closed", "approve"),
                      ("Mitigating", "Closed", "approve"), ("Closed", "Open", "approve")],
            "closed": ["Closed"],
        },
        "issue": {
            "label": "Issues", "single": "Issue", "ref": "ISS", "path": "issues",
            "fields": [
                f("title", "Issue", required=True, list=True),
                f("event_date", "Raised on", "date", required=True, list=True),
                f("priority", "Priority", "select", SEVERITY, True, True),
                f("description", "Description", "textarea", required=True),
                f("resolution", "Resolution / action", "textarea"),
                f("owner_id", "Owner", "user", list=True),
                f("due_date", "Target date", "date", list=True),
            ],
            "states": ["Open", "In Progress", "Resolved"],
            "moves": [("Open", "In Progress", "edit"), ("In Progress", "Resolved", "edit"), ("Open", "Resolved", "edit"),
                      ("Resolved", "In Progress", "approve")],
            "closed": ["Resolved"],
            "close_needs": {"Resolved": ["resolution"]},
        },
        "budget": {
            "label": "Budget & Cost", "single": "Budget line", "ref": "BUD", "path": "budget",
            "fields": [
                f("title", "Cost head / package", required=True, list=True),
                f("cost_group", "Group", "select", ["Civil", "Mechanical", "Electrical", "Equipment", "Services",
                                                    "Consultancy", "Contingency", "Other"], True, True),
                f("event_date", "As on date", "date", required=True, list=True),
                f("approved", "Approved budget (₹)", "money", required=True, list=True),
                f("committed", "Committed / ordered (₹)", "money", list=True),
                f("actual", "Actual spent (₹)", "money", list=True),
                f("remarks", "Remarks", "textarea"),
            ],
            "states": ["Recorded"], "moves": [], "closed": [],
        },
        "resource": {
            "label": "Resources", "single": "Resource", "ref": "RES", "path": "resources",
            "fields": [
                f("title", "Resource (name / role)", required=True, list=True),
                f("resource_type", "Type", "select", ["Manpower", "Equipment", "Contractor", "Consultant"], True, True),
                f("event_date", "From", "date", required=True, list=True),
                f("to_date", "To", "date", list=True),
                f("allocation", "Allocation (%)", "number", list=True),
                f("quantity", "Quantity / headcount", "number", list=True),
                f("owner_id", "Responsible", "user"),
                f("remarks", "Remarks", "textarea"),
            ],
            "states": ["Active", "Released"],
            "moves": [("Active", "Released", "edit"), ("Released", "Active", "edit")],
            "closed": ["Released"],
        },
    },
}

MODULES = {"safety": SAFETY, "ppm": PPM}
ACTIONS = ["view", "create", "edit", "approve", "all", "archive"]


def codes(prefix: str) -> list[str]:
    return [f"{prefix}.reg.{a}" for a in ACTIONS]


def templates(prefix: str) -> dict[str, list[str]]:
    c = lambda *a: [f"{prefix}.reg.{x}" for x in a]  # noqa: E731
    return {"Viewer": c("view"), "Data Entry": c("view", "create", "edit"), "Approver": c("view", "create", "edit", "approve"),
            "Head": c("view", "create", "edit", "approve", "all"), "Admin": codes(prefix)}


def risk_rating(probability: str | None, impact: str | None) -> tuple[int, str]:
    score = (LMH.index(probability) + 1 if probability in LMH else 0) * (LMH.index(impact) + 1 if impact in LMH else 0)
    return score, ("High" if score >= 6 else "Medium" if score >= 3 else "Low" if score else "")
