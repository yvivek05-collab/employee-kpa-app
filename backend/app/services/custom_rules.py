"""Custom Tables: table definition (columns, rules, formulas, formatting, alerts), its checks before
publishing, value checks when a row is saved, and the per-row evaluation the grid shows.

A definition is plain JSON kept in custom_table_versions.definition:
  columns    [{key, header, type, width, align, frozen, hidden, required, default, readonly, min, max,
               min_length, max_length, precision, currency, date_min, date_max, options, unique,
               edit_stage, edit_roles, edit_users, required_if, formula, result_type, aggregate, help}]
  cell_rules [{id, name, when, columns, effect, roles, value}]
  formats    [{id, name, when, columns, color, background, text, bold}]
  alerts     [{id, name, when, level, message}]
  settings   {workflow, group_by, sort_by, sort_dir}
A condition ("when") is {match: all|any, items: [{field, op, value, value_field}]} where field is a
column key or one of the row facts _status, _project, _department, _role, _user, _creator.
Columns keep a permanent key, so renaming or reordering headers never touches stored data."""
from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta

from app.services import custom_formula as F

TYPES = {
    "text": "Text", "longtext": "Long Text", "integer": "Integer", "decimal": "Decimal", "currency": "Currency (₹)",
    "percentage": "Percentage", "date": "Date", "datetime": "Date-Time", "yesno": "Yes/No", "dropdown": "Dropdown",
    "multiselect": "Multi-select", "attachment": "Attachment", "hyperlink": "Hyperlink", "user": "User / Employee",
    "project": "Project", "department": "Department", "vendor": "Vendor / Contractor", "formula": "Formula",
}
NUMERIC = {"integer", "decimal", "currency", "percentage"}
RESULT_TYPES = {"number": "Number", "currency": "Currency (₹)", "percentage": "Percentage", "date": "Date", "text": "Text", "yesno": "Yes/No"}
RIGHTS = ["view", "add", "edit", "delete", "submit", "approve", "export", "print", "configure"]
RIGHT_LABELS = {"view": "View", "add": "Add Row", "edit": "Edit Row", "delete": "Delete Row", "submit": "Submit", "approve": "Approve",
                "export": "Export", "print": "Print", "configure": "Configure Rules"}
DERIVED_HOLDERS = {"reporting_manager": "Reporting Manager (from the org chart)", "row_creator": "Row creator (own rows)"}
# menu key -> (module, menu group, page label, route prefix)
MENUS = {
    "reports.custom": ("Reports", "Custom Reports", "/reports/custom"),
    "mm.registers": ("Project MM", "Custom Registers", "/mm/custom"),
    "monitoring.projects": ("Projects", "Project-wise Tracker", "/monitoring/custom"),
    "monitoring.capex": ("CAPEX", "Custom MIS", "/monitoring/custom"),
    "monitoring.dpr": ("DPR / Progress", "Custom Progress Format", "/monitoring/custom"),
}
LINKS = {"project": "Project", "department": "Department", "employee": "Employee", "vendor": "Vendor / Contractor",
         "contract": "Contract", "financial_year": "Financial Year", "location": "Location"}
ROW_FACTS = {"_status": "Row status", "_project": "Project", "_department": "Department", "_role": "User's role",
             "_user": "Current user", "_creator": "Row created by"}
OPS = {"eq": "equals", "ne": "not equal to", "gt": "greater than", "gte": "greater than or equal to", "lt": "less than",
       "lte": "less than or equal to", "empty": "is empty", "not_empty": "is not empty", "in": "is one of",
       "not_in": "is not one of", "contains": "contains", "date_passed": "date has passed",
       "within_days": "date falls within the next N days"}
NO_VALUE_OPS = {"empty", "not_empty", "date_passed"}
EFFECTS = {"mandatory": "Make mandatory", "readonly": "Make read-only", "editable": "Make editable",
           "hidden": "Hide", "show_only": "Show only when the condition holds",
           "enable_only": "Editable only when the condition holds", "editable_by": "Editable only by roles",
           "set_value": "Fill in a value automatically"}
COLORS = {"red": ("#fdecea", "#b71c1c"), "amber": ("#fff4e5", "#8a5300"), "green": ("#e8f5e9", "#1b5e20"),
          "blue": ("#e3f2fd", "#0d47a1"), "grey": ("#f2f2f2", "#424242")}
EDIT_STAGES = {"draft": "Before submission", "after_submit": "After submission (reviewer)", "always": "Always (even after approval)"}
ROW_STATUSES = ["Draft", "Submitted", "Approved", "Rejected"]
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
MAX_COLUMNS = 200


def new_key(prefix="c"):
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def empty_definition():
    return {"columns": [], "cell_rules": [], "formats": [], "alerts": [],
            "settings": {"workflow": False, "group_by": None, "sort_by": None, "sort_dir": "asc"}}


# ------------------------------------------------------------------ normalising
def _cond(c):
    if not isinstance(c, dict) or not c.get("items"):
        return None
    items = []
    for it in c.get("items") or []:
        if not isinstance(it, dict):
            continue
        items.append({"field": str(it.get("field") or ""), "op": str(it.get("op") or "eq"),
                      "value": it.get("value"), "value_field": it.get("value_field") or None})
    return {"match": "any" if c.get("match") == "any" else "all", "items": items} if items else None


def normalize(defn: dict | None) -> dict:
    """Fill in defaults and give every column / rule a permanent key."""
    d = empty_definition()
    defn = defn or {}
    for raw in (defn.get("columns") or [])[: MAX_COLUMNS + 1]:
        if not isinstance(raw, dict):
            continue
        col = {
            "key": str(raw.get("key") or new_key()), "header": str(raw.get("header") or "").strip()[:200],
            "type": raw.get("type") if raw.get("type") in TYPES else "text",
            "width": max(60, min(int(raw.get("width") or 160), 800)),
            "align": raw.get("align") if raw.get("align") in ("left", "center", "right") else None,
            "frozen": bool(raw.get("frozen")), "hidden": bool(raw.get("hidden")),
            "required": bool(raw.get("required")), "readonly": bool(raw.get("readonly")), "unique": bool(raw.get("unique")),
            "default": raw.get("default") if raw.get("default") not in ("",) else None,
            "min": _float_or_none(raw.get("min")), "max": _float_or_none(raw.get("max")),
            "min_length": _int_or_none(raw.get("min_length")), "max_length": _int_or_none(raw.get("max_length")),
            "precision": _int_or_none(raw.get("precision")),
            "date_min": raw.get("date_min") or None, "date_max": raw.get("date_max") or None,
            "options": [str(o).strip() for o in (raw.get("options") or []) if str(o).strip()][:500],
            "edit_stage": raw.get("edit_stage") if raw.get("edit_stage") in EDIT_STAGES else "draft",
            "edit_roles": [str(r) for r in (raw.get("edit_roles") or [])],
            "edit_users": [str(u) for u in (raw.get("edit_users") or [])],
            "required_if": _cond(raw.get("required_if")),
            "formula": (str(raw.get("formula")).strip() or None) if raw.get("formula") else None,
            "result_type": raw.get("result_type") if raw.get("result_type") in RESULT_TYPES else "number",
            "aggregate": raw.get("aggregate") if raw.get("aggregate") in ("sum", "avg", "min", "max", "count") else None,
            "help": str(raw.get("help") or "")[:500],
            "retired": bool(raw.get("retired")),
        }
        if col["align"] is None:
            col["align"] = "right" if col["type"] in NUMERIC or (col["type"] == "formula" and col["result_type"] in ("number", "currency", "percentage")) else "left"
        d["columns"].append(col)
    for raw in defn.get("cell_rules") or []:
        if isinstance(raw, dict):
            d["cell_rules"].append({"id": str(raw.get("id") or new_key("r")), "name": str(raw.get("name") or "")[:200],
                                    "when": _cond(raw.get("when")), "columns": [str(c) for c in raw.get("columns") or []],
                                    "effect": raw.get("effect") if raw.get("effect") in EFFECTS else "readonly",
                                    "roles": [str(r) for r in raw.get("roles") or []], "value": raw.get("value")})
    for raw in defn.get("formats") or []:
        if isinstance(raw, dict):
            color = raw.get("color") if raw.get("color") in (*COLORS, "custom") else "red"
            d["formats"].append({"id": str(raw.get("id") or new_key("f")), "name": str(raw.get("name") or "")[:200],
                                 "when": _cond(raw.get("when")), "columns": [str(c) for c in raw.get("columns") or []],
                                 "color": color, "background": raw.get("background") if HEX.match(str(raw.get("background") or "")) else None,
                                 "text": raw.get("text") if HEX.match(str(raw.get("text") or "")) else None, "bold": bool(raw.get("bold"))})
    for raw in defn.get("alerts") or []:
        if isinstance(raw, dict):
            d["alerts"].append({"id": str(raw.get("id") or new_key("a")), "name": str(raw.get("name") or "")[:200],
                                "when": _cond(raw.get("when")), "level": raw.get("level") if raw.get("level") in ("red", "amber", "info") else "red",
                                "message": str(raw.get("message") or "")[:500]})
    s = defn.get("settings") or {}
    d["settings"] = {"workflow": bool(s.get("workflow")), "group_by": s.get("group_by") or None,
                     "sort_by": s.get("sort_by") or None, "sort_dir": "desc" if s.get("sort_dir") == "desc" else "asc"}
    return d


def _float_or_none(v):
    try:
        return None if v in (None, "") else float(v)
    except (TypeError, ValueError):
        return None


def _int_or_none(v):
    try:
        return None if v in (None, "") else int(v)
    except (TypeError, ValueError):
        return None


def active_columns(defn):
    return [c for c in defn["columns"] if not c.get("retired")]


def header_map(defn) -> dict:
    m = {}
    for c in active_columns(defn):
        m[c["key"].lower()] = c["key"]
        if c["header"]:
            m[c["header"].lower()] = c["key"]
    return m


def rewrite_renames(old: dict | None, new: dict) -> dict:
    """A header renamed in the draft: rewrite [Old Header] to [New Header] in every formula."""
    if not old:
        return new
    before = {c["key"]: c["header"] for c in old.get("columns", [])}
    renames = {before[c["key"]]: c["header"] for c in new["columns"]
               if c["key"] in before and before[c["key"]] and c["header"] and before[c["key"]] != c["header"]}
    if not renames:
        return new
    for c in new["columns"]:
        if c.get("formula"):
            text = c["formula"]
            for o, n in renames.items():
                text = re.sub(r"\[\s*" + re.escape(o) + r"\s*\]", lambda _m, n=n: f"[{n}]", text, flags=re.I)
            c["formula"] = text
    return new


# ------------------------------------------------------------------ checks before publishing
def validate(defn: dict) -> tuple[list[dict], list[dict]]:
    """(errors, warnings); each {"where", "message"}. Errors block publishing."""
    errors, warnings = [], []
    cols = active_columns(defn)
    keys = {c["key"] for c in cols}
    if not cols:
        errors.append({"where": "Columns", "message": "Add at least one column"})
    if len(cols) > MAX_COLUMNS:
        errors.append({"where": "Columns", "message": f"A table can have at most {MAX_COLUMNS} columns"})
    seen = {}
    for i, c in enumerate(cols, 1):
        where = f"Column {i}" + (f" [{c['header']}]" if c["header"] else "")
        if not c["header"]:
            errors.append({"where": where, "message": "Header text is missing"})
        elif "[" in c["header"] or "]" in c["header"]:
            errors.append({"where": where, "message": "Header text cannot contain [ or ]"})
        elif c["header"].lower() in seen:
            errors.append({"where": where, "message": f"Header repeats column {seen[c['header'].lower()]}"})
        else:
            seen[c["header"].lower()] = i
        if c["type"] in ("dropdown", "multiselect") and not c["options"]:
            errors.append({"where": where, "message": "Add the dropdown values"})
        if c["min"] is not None and c["max"] is not None and c["min"] > c["max"]:
            errors.append({"where": where, "message": "Minimum is greater than maximum"})
        if c["min_length"] is not None and c["max_length"] is not None and c["min_length"] > c["max_length"]:
            errors.append({"where": where, "message": "Minimum length is greater than maximum length"})
        if c["precision"] is not None and not 0 <= c["precision"] <= 6:
            errors.append({"where": where, "message": "Decimal places must be between 0 and 6"})
        for bound in ("date_min", "date_max"):
            v = c[bound]
            if v and v != "today" and _parse_date(v) is None:
                errors.append({"where": where, "message": f"{'Earliest' if bound == 'date_min' else 'Latest'} date is not a valid date"})
        if c["type"] == "formula" and not c["formula"]:
            errors.append({"where": where, "message": "Write the formula for this column"})
        if c["default"] is not None and c["type"] not in ("formula", "attachment"):
            _, err = coerce(c, c["default"])
            if err:
                errors.append({"where": where, "message": f"Default value: {err}"})
        _check_cond(c["required_if"], keys, where + " → mandatory when", errors)
        if c["unique"] and c["type"] in ("attachment", "formula", "multiselect", "yesno"):
            warnings.append({"where": where, "message": "Unique check is not applied to this data type"})
    # formulas
    hm = header_map(defn)
    graph = {}
    for c in cols:
        if c["type"] == "formula" and c["formula"]:
            try:
                graph[c["key"]] = F.compile_formula(c["formula"], hm).deps
            except F.FormulaError as e:
                errors.append({"where": f"Formula [{c['header']}]", "message": str(e)})
    if graph:
        try:
            F.order_formulas(graph)
        except F.FormulaError as e:
            errors.append({"where": "Formulas", "message": str(e)})
    for r in defn["cell_rules"]:
        where = f"Cell rule '{r['name'] or r['id']}'"
        if not r["columns"]:
            errors.append({"where": where, "message": "Choose the column(s) the rule applies to"})
        for k in r["columns"]:
            if k not in keys:
                errors.append({"where": where, "message": "It refers to a column that no longer exists"})
                break
        if r["effect"] == "editable_by" and not r["roles"]:
            errors.append({"where": where, "message": "Choose who may edit"})
        if not r["when"] and r["effect"] not in ("editable_by",):
            warnings.append({"where": where, "message": "No condition: the rule always applies"})
        _check_cond(r["when"], keys, where, errors)
    for f in defn["formats"]:
        where = f"Formatting '{f['name'] or f['id']}'"
        if not f["when"]:
            errors.append({"where": where, "message": "Add the condition that colours the cells"})
        if f["color"] == "custom" and not f["background"] and not f["text"]:
            errors.append({"where": where, "message": "Pick the custom colour"})
        if any(k not in keys for k in f["columns"]):
            errors.append({"where": where, "message": "It refers to a column that no longer exists"})
        _check_cond(f["when"], keys, where, errors)
    for a in defn["alerts"]:
        where = f"Alert '{a['name'] or a['id']}'"
        if not a["name"]:
            errors.append({"where": where, "message": "Give the alert a name"})
        if not a["when"]:
            errors.append({"where": where, "message": "Add the condition that raises the alert"})
        _check_cond(a["when"], keys, where, errors)
    s = defn["settings"]
    for k in ("group_by", "sort_by"):
        if s.get(k) and s[k] not in keys:
            warnings.append({"where": "Settings", "message": f"Default {'grouping' if k == 'group_by' else 'sorting'} column no longer exists"})
    return errors, warnings


def _check_cond(cond, keys, where, errors):
    if not cond:
        return
    for it in cond["items"]:
        if it["field"] not in keys and it["field"] not in ROW_FACTS:
            errors.append({"where": where, "message": "A condition refers to a column that no longer exists"})
        if it["op"] not in OPS:
            errors.append({"where": where, "message": f"Unknown condition '{it['op']}'"})
        if it["value_field"] and it["value_field"] not in keys:
            errors.append({"where": where, "message": "A condition compares with a column that no longer exists"})
        if it["op"] == "within_days" and _float_or_none(it["value"]) is None:
            errors.append({"where": where, "message": "Enter the number of days"})


# ------------------------------------------------------------------ values
def _parse_date(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        return None


def _parse_dt(v):
    if isinstance(v, datetime):
        return v
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        d = _parse_date(v)
        return datetime(d.year, d.month, d.day) if d else None


def blank(v):
    return v is None or v == "" or v == []


def coerce(col, raw):
    """Value typed by a user -> (stored JSON value, error message or None)."""
    t = col["type"]
    if blank(raw):
        return None, None
    try:
        if t in ("text", "longtext"):
            v = str(raw)
            if t == "text" and "\n" in v:
                v = v.replace("\r", "").replace("\n", " ")
            return v[:20000], None
        if t == "hyperlink":
            v = str(raw).strip()
            if not re.match(r"^(https?://|mailto:)\S+$", v, re.I):
                return None, "enter a full link starting with https://"
            return v[:2000], None
        if t == "integer":
            f = float(str(raw).replace(",", ""))
            if not f.is_integer():
                return None, "enter a whole number"
            return int(f), None
        if t in ("decimal", "currency", "percentage"):
            v = float(str(raw).replace(",", "").replace("₹", "").replace("%", "").strip())
            places = col["precision"] if col["precision"] is not None else 2
            return round(v, places), None
        if t == "date":
            d = _parse_date(raw)
            if d is None:
                return None, "enter a valid date"
            return d.isoformat(), None
        if t == "datetime":
            d = _parse_dt(raw)
            if d is None:
                return None, "enter a valid date and time"
            return d.replace(tzinfo=None, second=0, microsecond=0).isoformat(timespec="minutes"), None
        if t == "yesno":
            if isinstance(raw, bool):
                return raw, None
            s = str(raw).strip().lower()
            if s in ("yes", "y", "true", "1"):
                return True, None
            if s in ("no", "n", "false", "0"):
                return False, None
            return None, "choose Yes or No"
        if t == "dropdown":
            s = str(raw).strip()
            match = next((o for o in col["options"] if o.lower() == s.lower()), None)
            if match is None:
                return None, f"'{s}' is not one of the allowed values"
            return match, None
        if t == "multiselect":
            items = raw if isinstance(raw, list) else [x for x in re.split(r"[;,]", str(raw))]
            out = []
            for x in items:
                x = str(x).strip()
                if not x:
                    continue
                match = next((o for o in col["options"] if o.lower() == x.lower()), None)
                if match is None:
                    return None, f"'{x}' is not one of the allowed values"
                if match not in out:
                    out.append(match)
            return out or None, None
        if t == "attachment":
            return [str(x) for x in raw] if isinstance(raw, list) else None, None
        if t in ("user", "project", "department", "vendor"):
            return str(raw).strip()[:300], None
    except (TypeError, ValueError):
        pass
    return None, "enter a valid " + TYPES[t].lower()


def to_python(col, v):
    """Stored JSON value -> value used in formulas and conditions."""
    if blank(v):
        return None
    t = col["type"]
    if t == "date" or (t == "formula" and col["result_type"] == "date"):
        return _parse_date(v)
    if t == "datetime":
        return _parse_dt(v)
    if t in NUMERIC:
        try:
            return float(v)
        except (TypeError, ValueError):
            return None
    return v


def from_formula(col, v):
    """Formula result -> stored/display JSON value."""
    if v is None:
        return None
    rt = col["result_type"]
    places = col["precision"] if col["precision"] is not None else 2
    if isinstance(v, (date, datetime)):
        return (v.date() if isinstance(v, datetime) else v).isoformat()
    if rt == "date":
        return None
    if rt == "yesno":
        return bool(v) if not isinstance(v, str) else v.upper() in ("TRUE", "YES")
    if rt == "text":
        return F._text(v)
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, str):
        try:
            v = float(v)
        except ValueError:
            return v
    return F._round(float(v), places, "half")


def bound_date(v, today):
    return today if v == "today" else _parse_date(v)


def check_value(col, v, today) -> str | None:
    """Range / length checks on a stored value."""
    if blank(v):
        return None
    t = col["type"]
    if t in NUMERIC:
        if col["min"] is not None and v < col["min"]:
            return f"must be at least {col['min']:g}"
        if col["max"] is not None and v > col["max"]:
            return f"must be at most {col['max']:g}"
    if t in ("text", "longtext", "hyperlink"):
        if col["min_length"] is not None and len(v) < col["min_length"]:
            return f"must have at least {col['min_length']} characters"
        if col["max_length"] is not None and len(v) > col["max_length"]:
            return f"must have at most {col['max_length']} characters"
    if t in ("date", "datetime"):
        d = _parse_date(v)
        lo, hi = bound_date(col["date_min"], today), bound_date(col["date_max"], today)
        if lo and d < lo:
            return f"cannot be before {lo.strftime('%d-%m-%Y')}"
        if hi and d > hi:
            return f"cannot be after {hi.strftime('%d-%m-%Y')}"
    return None


# ------------------------------------------------------------------ conditions
class RowCtx:
    """One row as seen by one user."""

    def __init__(self, values: dict, status="Draft", project_id=None, department_id=None, created_by=None,
                 user_id=None, role_ids=(), relations=(), admin=False):
        self.values = values  # column key -> python value
        self.status, self.project_id, self.department_id, self.created_by = status, project_id, department_id, created_by
        self.user_id, self.role_ids, self.relations, self.admin = user_id, set(role_ids), set(relations), admin

    def holder_tokens(self):
        """Role ids plus derived holders (reporting_manager / row_creator / admin)."""
        out = {f"role:{r}" for r in self.role_ids} | set(self.role_ids) | self.relations
        if self.admin:
            out.add("admin")
        return out


def _fact(field, ctx: RowCtx, cols):
    if field == "_status":
        return ctx.status
    if field == "_project":
        return ctx.project_id
    if field == "_department":
        return ctx.department_id
    if field == "_user":
        return ctx.user_id
    if field == "_creator":
        return ctx.created_by
    return ctx.values.get(field)


def _eq(a, b):
    if blank(a) and blank(b):
        return True
    if blank(a) or blank(b):
        return False
    if isinstance(a, bool) or isinstance(b, bool):
        truth = lambda x: x if isinstance(x, bool) else str(x).strip().lower() in ("yes", "true", "1")  # noqa: E731
        return truth(a) == truth(b)
    if isinstance(a, (int, float)) or isinstance(b, (int, float)):
        try:
            return float(a) == float(b)
        except (TypeError, ValueError):
            return False
    if isinstance(a, (date, datetime)) or isinstance(b, (date, datetime)):
        return _parse_date(a) == _parse_date(b)
    if isinstance(a, list):
        return str(b).lower() in [str(x).lower() for x in a]
    return str(a).strip().lower() == str(b).strip().lower()


def _order(a, b):
    """(a, b) made comparable, or None."""
    if blank(a) or blank(b):
        return None
    if isinstance(a, (date, datetime)) or isinstance(b, (date, datetime)) or (isinstance(b, str) and _parse_date(b) and isinstance(a, date)):
        da, db_ = _parse_date(a), _parse_date(b)
        return (da, db_) if da and db_ else None
    try:
        return float(a), float(b)
    except (TypeError, ValueError):
        return str(a).lower(), str(b).lower()


def test_item(it, ctx: RowCtx, cols, today) -> bool:
    field, op = it["field"], it["op"]
    if field == "_role":
        tokens = ctx.holder_tokens()
        wanted = it["value"] if isinstance(it["value"], list) else [it["value"]]
        hit = any(str(w) in tokens for w in wanted)
        return not hit if op in ("ne", "not_in") else hit
    a = _fact(field, ctx, cols)
    b = ctx.values.get(it["value_field"]) if it.get("value_field") else it.get("value")
    if isinstance(b, str) and b.strip().lower() == "today":
        b = today
    if op == "empty":
        return blank(a)
    if op == "not_empty":
        return not blank(a)
    if op == "eq":
        return _eq(a, b)
    if op == "ne":
        return not _eq(a, b)
    if op in ("in", "not_in"):
        options = b if isinstance(b, list) else [x.strip() for x in str(b or "").split(",")]
        hit = any(_eq(a, o) for o in options)
        return hit if op == "in" else not hit
    if op == "contains":
        if isinstance(a, list):
            return any(_eq(x, b) for x in a)
        return not blank(a) and str(b or "").lower() in str(a).lower()
    if op == "date_passed":
        d = _parse_date(a)
        return bool(d and d < today)
    if op == "within_days":
        d, n = _parse_date(a), _float_or_none(b)
        return bool(d and n is not None and 0 <= (d - today).days <= n)
    pair = _order(a, b)
    if pair is None:
        return False
    x, y = pair
    try:
        return {"gt": x > y, "gte": x >= y, "lt": x < y, "lte": x <= y}[op]
    except TypeError:
        return False


def test(cond, ctx: RowCtx, cols, today) -> bool:
    if not cond:
        return True
    results = (test_item(it, ctx, cols, today) for it in cond["items"])
    return any(results) if cond["match"] == "any" else all(results)


# ------------------------------------------------------------------ evaluation
def compute_formulas(defn, rows_py: list[dict], today) -> list[dict]:
    """Work out every formula column (column by column, in dependency order). Fills rows_py in place
    and returns per-row {key: error code}."""
    errors = [dict() for _ in rows_py]
    hm = header_map(defn)
    compiled = {}
    for c in active_columns(defn):
        if c["type"] == "formula" and c["formula"]:
            try:
                compiled[c["key"]] = F.compile_formula(c["formula"], hm)
            except F.FormulaError:
                for i, r in enumerate(rows_py):
                    r[c["key"]] = None
                    errors[i][c["key"]] = "#ERROR!"
    try:
        order = F.order_formulas({k: v.deps for k, v in compiled.items()})
    except F.FormulaError:
        order = []
        for i, r in enumerate(rows_py):
            for k in compiled:
                r[k] = None
                errors[i][k] = "#CIRCULAR!"
    cols = {c["key"]: c for c in defn["columns"]}
    ctx = F.Context(rows_py, today)
    for k in order:
        col = cols[k]
        for i, r in enumerate(rows_py):
            try:
                v = F.evaluate(compiled[k].ast, ctx, i)
                r[k] = to_python(col, from_formula(col, v)) if not isinstance(v, (date, datetime)) else v
            except F.EvalError as e:
                r[k] = None
                errors[i][k] = e.code
            except (RecursionError, OverflowError, ValueError, TypeError):
                r[k] = None
                errors[i][k] = "#VALUE!"
    return errors


def apply_set_values(defn, ctx: RowCtx, data: dict, cols, today) -> dict:
    """Auto-populate rules: fill target columns when the condition holds."""
    for r in defn["cell_rules"]:
        if r["effect"] != "set_value" or not test(r["when"], ctx, cols, today):
            continue
        for k in r["columns"]:
            col = cols.get(k)
            if col is None or col["type"] in ("formula", "attachment"):
                continue
            v, err = coerce(col, r["value"])
            if not err:
                data[k] = v
                ctx.values[k] = to_python(col, v)
    return data


def cell_states(defn, ctx: RowCtx, cols, today, workflow: bool) -> dict:
    """{key: {"ro": bool, "hidden": bool, "req": bool}} for one row and one user."""
    out = {}
    tokens = ctx.holder_tokens()
    for c in active_columns(defn):
        k = c["key"]
        ro = c["type"] in ("formula",) or c["readonly"]
        # workflow stage
        if workflow:
            st = ctx.status
            if st in ("Draft", "Rejected"):
                ro = ro or c["edit_stage"] == "after_submit"
            elif st == "Submitted":
                ro = ro or c["edit_stage"] == "draft"
            else:  # Approved
                ro = ro or c["edit_stage"] != "always"
        if not ctx.admin and (c["edit_roles"] or c["edit_users"]):
            allowed = any(r in tokens or f"role:{r}" in tokens for r in c["edit_roles"]) or ctx.user_id in c["edit_users"]
            ro = ro or not allowed
        req = c["required"] or (c["required_if"] is not None and test(c["required_if"], ctx, cols, today))
        out[k] = {"ro": ro, "hidden": False, "req": req}
    for r in defn["cell_rules"]:
        targets = [k for k in r["columns"] if k in out]
        if not targets or r["effect"] == "set_value":
            continue
        hit = test(r["when"], ctx, cols, today)
        for k in targets:
            s = out[k]
            locked_type = cols[k]["type"] == "formula"
            e = r["effect"]
            if e == "mandatory" and hit:
                s["req"] = True
            elif e == "readonly" and hit:
                s["ro"] = True
            elif e == "editable" and hit and not locked_type:
                s["ro"] = False if not (workflow and ctx.status == "Approved" and cols[k]["edit_stage"] != "always") else s["ro"]
            elif e == "hidden" and hit:
                s["hidden"] = True
            elif e == "show_only" and not hit:
                s["hidden"] = True
            elif e == "enable_only" and not hit:
                s["ro"] = True
            elif e == "editable_by" and hit and not ctx.admin:
                if not any(x in tokens or f"role:{x}" in tokens for x in r["roles"]):
                    s["ro"] = True
    for s in out.values():
        if s["hidden"]:
            s["ro"], s["req"] = True, False
    return out


def styles(defn, ctx: RowCtx, cols, today):
    """(row style or None, {key: style}) from conditional formatting; the last matching rule wins."""
    row_style, cell_style = None, {}
    for f in defn["formats"]:
        if not f["when"] or not test(f["when"], ctx, cols, today):
            continue
        bg, fg = COLORS.get(f["color"], (None, None))
        style = {"bg": f["background"] or bg, "fg": f["text"] or fg, "bold": f["bold"], "rule": f["name"]}
        if f["columns"]:
            for k in f["columns"]:
                cell_style[k] = style
        else:
            row_style = style
    return row_style, cell_style


def evaluate_rows(defn, rows: list[dict], today, user_id=None, role_ids=(), admin=False, relations_for=None, apply_auto=False):
    """rows: [{"data", "status", "project_id", "department_id", "created_by", ...}].
    Returns one entry per row: {"values", "cells", "style", "cell_styles", "alerts", "formula_errors", "issues"}."""
    cols = {c["key"]: c for c in defn["columns"]}
    workflow = defn["settings"]["workflow"]
    ctxs, rows_py = [], []
    for r in rows:
        data = dict(r.get("data") or {})
        py = {k: to_python(cols[k], v) for k, v in data.items() if k in cols}
        rel = relations_for(r) if relations_for else set()
        ctx = RowCtx(py, r.get("status") or "Draft", r.get("project_id"), r.get("department_id"), r.get("created_by"),
                     user_id, role_ids, rel, admin)
        if apply_auto:
            apply_set_values(defn, ctx, data, cols, today)
            r["data"] = data
        ctxs.append(ctx)
        rows_py.append(py)
    ferrs = compute_formulas(defn, rows_py, today)
    out = []
    for i, r in enumerate(rows):
        ctx = ctxs[i]
        ctx.values = rows_py[i]
        values = dict(r.get("data") or {})
        for c in active_columns(defn):
            if c["type"] == "formula":
                values[c["key"]] = from_formula(c, rows_py[i].get(c["key"]))
        cells = cell_states(defn, ctx, cols, today, workflow)
        row_style, cell_style = styles(defn, ctx, cols, today)
        alerts = [a["id"] for a in defn["alerts"] if a["when"] and test(a["when"], ctx, cols, today)]
        issues = {}
        for c in active_columns(defn):
            k = c["key"]
            if cells[k]["req"] and blank(values.get(k)) and c["type"] not in ("formula",):
                issues[k] = "required"
            else:
                msg = check_value(c, values.get(k), today) if c["type"] != "formula" else None
                if msg:
                    issues[k] = msg
        out.append({"values": values, "cells": cells, "style": row_style, "cell_styles": cell_style,
                    "alerts": alerts, "formula_errors": ferrs[i], "issues": issues})
    return out


def diff_scope(old: dict, new: dict) -> set:
    """Which parts of a definition differ: columns / cell_rules / formats / alerts / settings."""
    return {k for k in ("columns", "cell_rules", "formats", "alerts", "settings") if (old or {}).get(k) != new.get(k)}
