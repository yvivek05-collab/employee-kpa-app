"""Project Monitoring business rules, taken from the Project Monitoring draft (domain.py),
which follows Sutradhar PM (Project Brain).

- Lifecycle: Registration → Under Formulation → Stage-1 → Tendering → Stage-2 → Ongoing
  → Completed → Commissioned → Archived, plus "Project Dropped".
- Stage-wise approval processes (configurable by Admin; defaults = the 37 Sutradhar steps)
  applicable per approval route (Plant Level / Corporate / Board).
- Report cost: Stage-2 cost, else Stage-1 cost, else Formulation amount, else registered estimate.
- Corporate AMR when the report cost exceeds the admin threshold (₹0–50 Cr, default 30).
- Delay buckets: On Time / Delay < 1 Yr. / Delay > 1 Yr. (+ Yet To Start, Expected Finish Missing).
- FY classification: Ongoing Since Last FY / Started during FY / Future Start.
- Access: permissions "pm.<window>.<action>" (view/create/edit/delete/approve) on the
  company's roles (Users & Roles), plus project assignment.
"""
from __future__ import annotations

from datetime import date

STAGES = ["Registration", "Under Formulation", "Stage-1", "Tendering", "Stage-2",
          "Ongoing", "Completed", "Commissioned", "Archived"]
(REGISTRATION, FORMULATION, STAGE1, TENDERING, STAGE2,
 ONGOING, COMPLETED, COMMISSIONED, ARCHIVED) = range(9)

ROUTES = {"plant": "Plant Level", "corporate": "Corporate", "board": "Board"}

APPROVAL_STAGE_DEFS = [
    ("formulation", FORMULATION, "Formulation Stage"),
    ("stage1", STAGE1, "Stage-1 Clearance"),
    ("tendering", TENDERING, "Tendering Stage"),
    ("stage2", STAGE2, "Stage-2 Clearance"),
]
STAGE_KEY_TO_STAGE = {k: s for k, s, _ in APPROVAL_STAGE_DEFS}
STAGE_TO_KEY = {s: k for k, s, _ in APPROVAL_STAGE_DEFS}
STAGE_LABEL = {k: l for k, _, l in APPROVAL_STAGE_DEFS}

P, C, B = "plant", "corporate", "board"
# 2026-11-28: the Project MM revised structure (items 1–38). EC Meeting moved from Formulation (6A) to
# Stage-II Approval (36); Stage-II Approval / Cost renumbered 37 / 38. Keys are unchanged (saved data stays).
DEFAULT_STEPS = {
    "formulation": [
        ("1", "acceptance_assignment_consultant", "Acceptance of Assignment by Consultant", (P, C, B), "Date"),
        ("2", "submission_fr_ts_eligibility", "Submission of FR, TS & Eligibility", (P, C, B), "Date"),
        ("3", "formulation_amount", "Amount", (P, C, B), "Amount"),
        ("4", "finalisation_fr_ts", "Finalisation of FR & TS", (P, C, B), "Date"),
        ("5", "plant_level_pag", "Plant Level PAG", (P, C, B), "Date"),
        ("6", "forwarding_proposal_corporate", "Forwarding Proposal to Corporate", (C, B), "Date"),
    ],
    "stage1": [
        ("7", "cod_corporate_pag", "COD / Corporate PAG", (C, B), "Date"),
        ("8", "financial_concurrence_approval", "Financial Concurrence & Approval", (C,), "Date"),
        ("9", "independent_financial_appraisal", "Independent Financial Appraisal", (B,), "Date"),
        ("10", "agenda_note_chairman", "Approval of Agenda Note by Chairman", (B,), "Date"),
        ("11", "project_committee_sail_board", "Project Committee of SAIL Board", (B,), "Date"),
        ("12", "deliberation_approval_sail_board", "Deliberation & Approval of SAIL Board", (B,), "Date"),
        ("13", "sanction_letter_mandate_tendering", "Issuance of Sanction Letter / Management Approval", (C, B), "Date"),
        ("14", "stage1_approval", "Stage-I Approval", (P, C, B), "Date"),
        ("15", "stage1_cost", "Stage-I Cost", (P, C, B), "Amount"),
    ],
    "tendering": [
        ("16", "receipt_proposal_plant_zone_shop", "Receipt of Proposal in Plant / Zone", (P, C, B), "Date"),
        ("17", "initiation_proposal_nit_approval", "Initiation of Proposal for NIT Approval", (P, C, B), "Date"),
        ("18", "approval_process_nit", "Approval Process for NIT", (P, C, B), "Date"),
        ("19", "uploading_nit", "Uploading of NIT", (P, C, B), "Date"),
        ("20", "opening_offers", "Opening of Offers", (P, C, B), "Date"),
        ("21", "sending_offers_consultant_shop", "Sending Offers to Consultant / Submission", (P, C, B), "Date"),
        ("22", "scrutiny_offers_consultant", "Scrutiny of Offers by Consultant", (P, C, B), "Date"),
        ("23", "issue_ter_tar", "Issue of TBR / TAR", (P, C, B), "Date"),
        ("24", "tec_recommendation", "TEC Recommendation", (P, C, B), "Date"),
        ("25", "cec_recommendation", "CEC Recommendation, if CET constituted", (P, C, B), "Date"),
        ("26", "tc_recommendation", "TC Recommendation", (P, C, B), "Date"),
        ("27", "approval_process_tc", "Approval Process after TC", (P, C, B), "Date"),
        ("28", "letters_revised_price_ra", "Issue of Letters for Revised Price / Offer", (P, C, B), "Date"),
        ("29", "reverse_auction_revised_price", "Reverse Auction / Revised Price Submission", (P, C, B), "Date"),
        ("30", "ra_report_l1_breakup", "Submission of RA Report with L-1", (P, C, B), "Date"),
        ("31", "price_evaluation_consultant", "Price Evaluation by Consultant", (P, C, B), "Date"),
        ("32", "tc_award_work", "TC for Award of Work", (P, C, B), "Date"),
        ("33", "approval_process_award", "Approval Process for Award", (P, C, B), "Date"),
        ("34", "firming_up_cost", "Firming Up of Cost", (P, C, B), "Amount"),
    ],
    "stage2": [
        ("35", "sending_proposal_stage2_approval", "Sending Proposal for Stage-II Approval", (P, C, B), "Date"),
        ("36", "ec_meeting_stage1", "EC Meeting", (C, B), "Date"),
        ("37", "stage2_approval", "Stage-II Approval", (P, C, B), "Date"),
        ("38", "stage2_cost", "Stage-II Cost", (P, C, B), "Amount"),
    ],
}
SYSTEM_STEPS = {"formulation_amount", "stage1_cost", "stage2_cost", "stage1_approval", "stage2_approval", "firming_up_cost",
                "uploading_nit", "opening_offers", "reverse_auction_revised_price", "ra_report_l1_breakup"}
COST_PREFERENCE = [("stage2_cost", "Stage-2 cost"), ("firming_up_cost", "Firmed-up cost"), ("stage1_cost", "Stage-1 cost"),
                   ("formulation_amount", "Formulation amount")]

NEXT_ACTIONS: dict[int, dict] = {
    REGISTRATION: {"label": "Submit for Formulation", "approval": False, "needs100": False, "done": "Submitted for formulation"},
    FORMULATION: {"label": "Clear Formulation", "approval": False, "needs100": False, "done": "Formulation cleared"},
    STAGE1: {"label": "Clear Stage-1", "approval": True, "needs100": False, "done": "Stage-1 cleared"},
    TENDERING: {"label": "Clear Tendering", "approval": False, "needs100": False, "done": "Tendering cleared"},
    STAGE2: {"label": "Clear Stage-2", "approval": True, "needs100": False, "done": "Stage-2 cleared – moved to Ongoing"},
    ONGOING: {"label": "Mark Completed", "approval": False, "needs100": True, "done": "Marked completed"},
    COMPLETED: {"label": "Mark Commissioned", "approval": False, "needs100": False, "done": "Marked commissioned"},
    COMMISSIONED: {"label": "Archive Project", "approval": False, "needs100": False, "done": "Archived"},
}
SEND_BACK_STAGES = {STAGE1, TENDERING, STAGE2}

# window, action, requires project assignment
ADVANCE_PERM = {
    REGISTRATION: ("projects", "edit", True), FORMULATION: ("formulation", "edit", True),
    STAGE1: ("stage1", "approve", False), TENDERING: ("tendering", "edit", True),
    STAGE2: ("stage2", "approve", False), ONGOING: ("ongoing", "edit", True),
    COMPLETED: ("completed", "edit", True), COMMISSIONED: ("archived", "edit", False),
}
STAGE_WINDOW = {FORMULATION: "formulation", STAGE1: "stage1", TENDERING: "tendering", STAGE2: "stage2"}

# --------------------------------------------------------------------------- access control
# Permission windows of stage 1 (later stages add contracts, scurve, dpr, capex, ...).
SECTIONS = [
    ("dashboard", "Dashboard Overview", [("dashboard", "Dashboard Overview")]),
    ("progress_summary", "Project Progress", [("progress_summary", "Project Progress")]),
    ("registration", "Project Registration", [
        ("projects", "Project Registration & List"), ("formulation", "Stage – Under Formulation"),
        ("stage1", "Stage – Stage-1"), ("tendering", "Stage – Tendering"), ("stage2", "Stage – Stage-2"),
        ("completed", "Completed Projects"), ("archived", "Archived Projects")]),
    ("projects", "Projects", [
        ("ongoing", "Ongoing Projects"), ("contracts", "Contract Details & Appendix-2"),
        ("scurve", "S-Curve Planning"), ("billing", "Billing Schedule"), ("corporate_amr", "Corporate AMR Master"),
        ("plant_amr_master", "Plant Level AMR Master"), ("plant_amr_scheme", "Plant Level AMR Scheme")]),
    ("capex", "CAPEX", [("capex", "CAPEX")]),
    ("dpr", "DPR / Progress", [("dpr", "Daily Progress Report")]),
    ("notesheet", "NoteSheet & Approval", [("notesheet", "NoteSheet & Approval")]),
    ("contacts", "Contacts", [("contacts", "Contacts")]),
    # 2026-11-21: Reports (MoS CAPEX, P&F, PMC, Weekly, DPR, CAPEX, AMR registers) with Excel / Word export.
    ("reports", "Reports", [("reports", "Reports")]),
    ("admin", "Admin Panel", [("admin", "Admin Panel")]),
]
WINDOWS = [w for _, _, ws in SECTIONS for w in ws]
WINDOW_KEYS = [w for w, _ in WINDOWS]
ACTIONS = ["view", "create", "edit", "delete", "approve"]
ALL_PROJECTS = "pm.all_projects"


def code(window: str, action: str) -> str:
    return f"pm.{window}.{action}"


ALL_CODES = [code(w, a) for w in WINDOW_KEYS for a in ACTIONS] + [ALL_PROJECTS]


def _perms(spec: dict[str, str]) -> list[str]:
    m = {"v": "view", "c": "create", "e": "edit", "d": "delete", "a": "approve"}
    return sorted(code(w, m[ch]) for w, letters in spec.items() for ch in letters)


_ALL_VIEW = {w: "v" for w in WINDOW_KEYS if w != "admin"}
# Templates offered in Roles & Permissions (the draft's default roles).
ROLE_TEMPLATES = {
    "Admin": ALL_CODES,
    "Project Manager": _perms({**_ALL_VIEW, "projects": "vce", "formulation": "ve", "stage1": "ve", "tendering": "ve",
                               "stage2": "ve", "ongoing": "ve", "completed": "ve", "contracts": "vced", "billing": "vced",
                               "corporate_amr": "ve", "plant_amr_master": "ve", "plant_amr_scheme": "vce",
                               "scurve": "vce", "dpr": "vce", "capex": "vce", "notesheet": "vcea"}),
    "Approver": _perms({**_ALL_VIEW, "stage1": "vea", "stage2": "vea", "formulation": "va", "tendering": "va", "capex": "va",
                        "notesheet": "vcea"}) + [ALL_PROJECTS],
    "Viewer": _perms(_ALL_VIEW) + [ALL_PROJECTS],
}


# --------------------------------------------------------------------------- DPR manpower (2026-11-21)
# Categories of Sutradhar's Daily Progress manpower grid; the PMC / DPR reports group by them.
MANPOWER_CATEGORIES = ["RSP - Executive", "RSP - Non Executive", "Agency - Executive", "Agency - Non Executive",
                       "Contractor - Supervisor", "Contractor - Labour"]
_OLD_MANPOWER = {"Skilled": "Contractor - Labour", "Semi-skilled": "Contractor - Labour", "Unskilled": "Contractor - Labour",
                 "Supervisory": "Contractor - Supervisor", "Engineer": "Contractor - Supervisor"}


def manpower_category(cat: str) -> str:
    """Category as reported (entries saved before 2026-11-21 used trade-type categories)."""
    return cat if cat in MANPOWER_CATEGORIES else _OLD_MANPOWER.get(cat, "Contractor - Labour")


# --------------------------------------------------------------------------- dates & FY
def fy_long(d: date) -> str:
    y = d.year if d.month >= 4 else d.year - 1
    return f"{y}-{y + 1}"


def fy_short(d: date) -> str:
    y = d.year if d.month >= 4 else d.year - 1
    return f"{y}-{(y + 1) % 100:02d}"


def fy_classification(start: date | None, as_on: date) -> dict:
    if not start:
        return {"label": "Not scheduled", "color": "grey"}
    y = as_on.year if as_on.month >= 4 else as_on.year - 1
    cur_start, last_end, cur_end = date(y, 4, 1), date(y, 3, 31), date(y + 1, 3, 31)
    if start <= last_end:
        label = "Ongoing Since Last FY"
    elif start > cur_end:
        label = "Future Start"
    else:
        label = f"Started during FY {y}-{str(y + 1)[-2:]}"
    return {"label": label, "color": "green" if start >= cur_start else "orange"}


MONTHS = ["Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec", "Jan", "Feb", "Mar"]


def fy_start_year(fy: str) -> int:
    return int(fy[:4])


def months_of(fy: str) -> list[str]:
    """'YYYY-MM' for April … March of an FY like 2026-27."""
    y = fy_start_year(fy)
    return [f"{y + (1 if i >= 9 else 0)}-{(i + 3) % 12 + 1:02d}" for i in range(12)]


def month_label(month: str) -> str:
    y, m = int(month[:4]), int(month[5:])
    return f"{MONTHS[(m - 4) % 12]}-{str(y)[-2:]}"


def fy_of(d: date) -> str:
    return fy_short(d)


def fy_start(fy: str) -> date:
    return date(int(fy[:4]), 4, 1)


def fy_end(fy: str) -> date:
    return date(int(fy[:4]) + 1, 3, 31)


def fy_month_start(fy: str, m: int) -> date:
    """m = 0 (April) … 11 (March)."""
    y = int(fy[:4]) + (1 if m >= 9 else 0)
    return date(y, (m + 3) % 12 + 1, 1)


def fy_month_end(fy: str, m: int) -> date:
    import calendar
    s = fy_month_start(fy, m)
    return date(s.year, s.month, calendar.monthrange(s.year, s.month)[1])


def fy_month_label(fy: str, m: int) -> str:
    return f"{MONTHS[m]}-{str(fy_month_start(fy, m).year)[-2:]}"


def month_index(d: date) -> int:
    return (d.month - 4) % 12


def prev_fy(fy: str) -> str:
    y = int(fy[:4]) - 1
    return f"{y}-{(y + 1) % 100:02d}"


def next_fy(fy: str) -> str:
    y = int(fy[:4]) + 1
    return f"{y}-{(y + 1) % 100:02d}"


def month_end(month: str) -> date:
    import calendar
    y, m = int(month[:4]), int(month[5:])
    return date(y, m, calendar.monthrange(y, m)[1])


def month_status(start: date | None, finish: date | None, completed_on: date | None, month: str,
                 expected: date | None, today: date) -> str:
    """Sutradhar project_status_context evaluated at the month end."""
    as_on = min(month_end(month), today)
    if completed_on and completed_on <= as_on:
        return "Completed"
    if start and start > as_on:
        return "Yet To Start"
    if not expected or not finish:
        return "Expected Finish Missing"
    days = (expected - finish).days
    return "Delay > 1 Yr." if days > 365 else "Delay < 1 Yr." if days > 0 else "On Time"


def s_curve(t: float) -> float:
    if t <= 0:
        return 0.0
    if t >= 1:
        return 1.0
    return 3 * t * t - 2 * t * t * t


def fy_range(a: date, b: date) -> list[str]:
    y0, y1 = int(fy_short(a)[:4]), int(fy_short(b)[:4])
    return [f"{y}-{(y + 1) % 100:02d}" for y in range(y0, y1 + 1)]


def phase_budget(cost: float, start: date, finish: date) -> dict[str, float]:
    """Registered cost phased by financial year along the S-curve (initial BE = RE)."""
    from datetime import timedelta
    span = max((finish - start).days, 1)
    out: dict[str, float] = {}
    for fy in fy_range(start, finish):
        a = (max(fy_start(fy), start) - start).days / span
        b = (min(fy_end(fy) + timedelta(days=1), finish) - start).days / span
        out[fy] = round(cost * (s_curve(b) - s_curve(a)), 2)
    return out


def monthly_split(amount: float, fy: str, start: date, finish: date) -> list[float]:
    """Split an FY amount across months following the project S-curve."""
    from datetime import timedelta
    span = max((finish - start).days, 1)
    w = []
    for m in range(12):
        a = (max(fy_month_start(fy, m), start) - start).days / span
        b = (min(fy_month_end(fy, m) + timedelta(days=1), finish) - start).days / span
        w.append(max(s_curve(b) - s_curve(a), 0.0))
    tot = sum(w)
    return [round(amount * x / tot, 2) if tot else 0.0 for x in w]


def planned_pct(start: date | None, finish: date | None, on: date) -> float:
    if not start or not finish:
        return 0.0
    span = max((finish - start).days, 1)
    return s_curve((on - start).days / span) * 100


def delay_status(stage: int, dropped: bool, start: date | None, finish: date | None,
                 expected: date | None, today: date) -> tuple[str, int]:
    if dropped:
        return "Project Dropped", 0
    if stage == ARCHIVED:
        return "Archived", 0
    if stage == COMMISSIONED:
        return "Commissioned", 0
    if stage == COMPLETED:
        return "Completed", 0
    if stage < ONGOING:
        return "Pre-Execution", 0
    if start and today < start:
        return "Yet To Start", 0
    if not expected or not finish:
        return "Expected Finish Missing", 0
    days = (expected - finish).days
    if days > 365:
        return "Delay > 1 Yr.", days
    if days > 0:
        return "Delay < 1 Yr.", days
    return "On Time", 0


# --------------------------------------------------------------------------- approvals & cost
def step_done(step, value) -> bool:
    if not value:
        return False
    if step.data_field == "Amount":
        return value.gross is not None and value.gross > 0
    return bool(value.on_date)


def effective_cost(values: dict, registered: float) -> tuple[float, str]:
    for key, label in COST_PREFERENCE:
        v = values.get(key)
        if v is not None and v.gross:
            return float(v.gross), label
    return float(registered), "Registered estimate"


# 2026-11-20: gross cost of 30 Cr or more is Corporate AMR; below 30 Cr is Plant Level AMR.
def category(cost: float, threshold: float) -> str:
    return "Corporate AMR" if cost >= threshold else "Plant Level AMR"


def default_route(cost: float, threshold: float) -> str:
    return "corporate" if cost >= threshold else "plant"


def project_code(prefix: str, fy: str, seq: int) -> str:
    return f"{prefix}/Proj/{fy}/{seq:03d}"


# Project List phase (projects.lifecycle_status) that matches a monitoring stage, and back.
def lifecycle_status(stage: int) -> str:
    if stage <= STAGE1:
        return "Formulation"
    if stage <= STAGE2:
        return "Tendering"
    return "Ongoing"


def stage_from_project(project, closed: bool) -> int:
    """Starting stage for a Project List project that has no monitoring record yet."""
    if closed or project.actual_completion_date:
        return COMPLETED
    phase = project.lifecycle_status
    if phase == "Formulation":
        return FORMULATION
    if phase == "Tendering":
        return TENDERING
    if phase == "Ongoing" or project.start_date:
        return ONGOING
    return REGISTRATION
