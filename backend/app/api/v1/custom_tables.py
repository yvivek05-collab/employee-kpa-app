"""Custom Table Builder (Administration) and the published custom tables in the module menus.

Who can do what
* Company administrators and the Super Admin: create, edit, duplicate, publish, deactivate,
  archive and delete (draft only) tables, set permissions, and do everything with rows.
* Everyone else: what the table's permission grid gives their Users & Roles roles, plus the two
  derived holders "reporting_manager" (rows entered by people who report to them in the org chart)
  and "row_creator" (their own rows). Rights: view, add, edit, delete, submit, approve, export,
  print, configure. "configure" may change only conditional formatting, alerts and view settings.
* Structure changes to a published table are made in a draft version; publishing it needs the
  administrator's confirmation and a reason, and creates a new version. Rows keep their values by
  permanent column keys, so no data is ever lost; removed columns are retired, not dropped.
* Nothing is physically deleted. Every change is written to custom_table_audit (append-only) and
  the main changes to the company Audit Log."""
from __future__ import annotations

import io
import json
import re
from datetime import date, datetime, timezone
from pathlib import PurePath
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy import func, select
from app.api.v1.auth import ok
from app.core.permissions import current_user, scopes
from app.db.session import get_db
from app.models import (AppraisalCycle, CustomTable, CustomTableAudit, CustomTableFile, CustomTableRow, CustomTableVersion,
                        Employee, OrganizationNode, Project, Role, User)
from app.schemas.foundation import Input
from app.services import custom_formula as F
from app.services import custom_rules as R
from app.services import performance
from app.services.audit import record as audit

router = APIRouter(prefix="/custom-tables", tags=["Custom Tables"])
now = lambda: datetime.now(timezone.utc)  # noqa: E731
CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9_-]{1,39}$")
MAX_DEFINITION_BYTES = 1_000_000
MAX_BULK_ROWS = 2000


# ------------------------------------------------------------------ access
def is_admin(user) -> bool:
    return bool(user.is_super_admin) or "organization" in scopes(user, "admin.users")


def role_label(user) -> str:
    if user.is_super_admin:
        return "Super Admin"
    names = sorted({g.role.name for g in user.grants})
    return ", ".join(names)[:300] or "User"


class Access:
    """One user's rights on one table."""

    def __init__(self, db, user, table: CustomTable):
        self.db, self.user, self.table = db, user, table
        self.admin = is_admin(user)
        self.role_ids = {g.role_id for g in user.grants}
        perms = table.permissions or {}
        self.general = set(R.RIGHTS) if self.admin else {r for rid in self.role_ids for r in perms.get(f"role:{rid}", [])}
        self.rm = set() if self.admin else set(perms.get("reporting_manager", []))
        self.creator = set() if self.admin else set(perms.get("row_creator", []))
        self._reportees = None

    def reportees(self) -> set:
        if self._reportees is None:
            self._reportees = set()
            if self.rm and self.user.employee_id:
                from app.services.reporting import reports_filter
                emps = select(Employee.id).where(Employee.organization_id == self.user.organization_id, Employee.deleted_at.is_(None),
                                                 reports_filter(self.db, self.user, self.user.employee_id))
                self._reportees = set(self.db.scalars(select(User.id).where(User.employee_id.in_(emps))))
        return self._reportees

    def relations(self, created_by) -> set:
        out = set()
        if created_by and created_by == self.user.id:
            out.add("row_creator")
        if self.rm and created_by in self.reportees():
            out.add("reporting_manager")
        return out

    def row_rights(self, created_by) -> set:
        rel = self.relations(created_by)
        rights = set(self.general)
        if "row_creator" in rel:
            rights |= self.creator
        if "reporting_manager" in rel:
            rights |= self.rm
        return rights

    def table_rights(self) -> set:
        rights = set(self.general) | self.creator
        if self.rm and self.reportees():
            rights |= self.rm
        return rights

    def can_open(self) -> bool:
        if self.admin:
            return self.table.status != "Deleted"
        return self.table.status == "Published" and bool(self.table_rights())

    def can_see(self, row) -> bool:
        return bool(self.row_rights(row.created_by))


def _table(db, user, table_id) -> CustomTable:
    t = db.get(CustomTable, table_id)
    if not t or t.organization_id != user.organization_id or t.status == "Deleted":
        raise HTTPException(404, "Table not found")
    return t


def _admin(user):
    if not is_admin(user):
        raise HTTPException(403, "Only a company administrator or the Super Admin can design custom tables")


def _open(db, user, table_id) -> tuple[CustomTable, Access]:
    t = _table(db, user, table_id)
    a = Access(db, user, t)
    if not a.can_open():
        raise HTTPException(403, "You do not have access to this table")
    return t, a


def log(db, user, t, action, row_id=None, field="", old=None, new=None, reason="", version_no=None):
    db.add(CustomTableAudit(organization_id=t.organization_id, table_id=t.id, row_id=row_id,
                            version_no=version_no if version_no is not None else t.current_version,
                            user_id=user.id, user_name=user.full_name, user_role=role_label(user), action=action,
                            field=field[:200], old_value=jsonable_encoder(old), new_value=jsonable_encoder(new), reason=reason or ""))


def _version(db, t, no) -> CustomTableVersion | None:
    return db.scalar(select(CustomTableVersion).where(CustomTableVersion.table_id == t.id, CustomTableVersion.version_no == no)) if no else None


def _draft(db, t) -> CustomTableVersion | None:
    return db.scalar(select(CustomTableVersion).where(CustomTableVersion.table_id == t.id, CustomTableVersion.status == "Draft")
                     .order_by(CustomTableVersion.version_no.desc()).limit(1))


def _published_def(db, t) -> dict | None:
    v = _version(db, t, t.current_version)
    return R.normalize(v.definition) if v else None


def _names(db, org) -> dict:
    return dict(db.execute(select(User.id, User.full_name).where(User.organization_id == org)).all())


# ------------------------------------------------------------------ meta / lookups
@router.get("/meta")
def meta(user=Depends(current_user), db=Depends(get_db, scope="function")):
    roles = [{"id": r.id, "name": r.name} for r in db.scalars(select(Role).where(
        (Role.organization_id == user.organization_id) | (Role.organization_id.is_(None))).order_by(Role.name))]
    return ok({
        "types": [{"value": k, "label": v} for k, v in R.TYPES.items()],
        "result_types": [{"value": k, "label": v} for k, v in R.RESULT_TYPES.items()],
        "rights": [{"value": k, "label": R.RIGHT_LABELS[k]} for k in R.RIGHTS],
        "holders": [{"value": f"role:{r['id']}", "label": r["name"], "kind": "role"} for r in roles]
                   + [{"value": k, "label": v, "kind": "derived"} for k, v in R.DERIVED_HOLDERS.items()],
        "roles": roles,
        "menus": [{"value": k, "module": m, "label": f"{m} → {g}", "group": g, "prefix": p} for k, (m, g, p) in R.MENUS.items()],
        "links": [{"value": k, "label": v} for k, v in R.LINKS.items()],
        "ops": [{"value": k, "label": v, "needs_value": k not in R.NO_VALUE_OPS} for k, v in R.OPS.items()],
        "effects": [{"value": k, "label": v} for k, v in R.EFFECTS.items()],
        "colors": [{"value": k, "background": bg, "text": fg} for k, (bg, fg) in R.COLORS.items()],
        "edit_stages": [{"value": k, "label": v} for k, v in R.EDIT_STAGES.items()],
        "row_facts": [{"value": k, "label": v} for k, v in R.ROW_FACTS.items()],
        "row_statuses": R.ROW_STATUSES,
        "functions": [{"syntax": s, "help": h} for s, h in F.HELP],
        "is_admin": is_admin(user),
    })


def lookups_for(db, org) -> dict:
    from app.models import MmAtRecord, PmContract
    projects = [{"id": p.id, "label": f"{p.code} · {p.name}"} for p in db.scalars(
        select(Project).where(Project.organization_id == org, Project.is_active.is_(True)).order_by(Project.name))]
    nodes = list(db.scalars(select(OrganizationNode).where(OrganizationNode.organization_id == org, OrganizationNode.is_active.is_(True),
                                                           OrganizationNode.kind.in_(("department", "location"))).order_by(OrganizationNode.name)))
    users = [{"id": u.id, "label": u.full_name} for u in db.scalars(select(User).where(
        User.organization_id == org, User.is_active.is_(True), User.is_super_admin.is_(False)).order_by(User.full_name))]
    vendors = set()
    for name in db.scalars(select(PmContract.contractor).join(Project, Project.id == PmContract.project_id).where(Project.organization_id == org)):
        if name and name.strip():
            vendors.add(name.strip())
    for name in db.scalars(select(MmAtRecord.contractor).where(MmAtRecord.organization_id == org)):
        if name and name.strip():
            vendors.add(name.strip())
    if hasattr(Project, "contractor"):
        for name in db.scalars(select(Project.contractor).where(Project.organization_id == org)):
            if name and name.strip():
                vendors.add(name.strip())
    contracts = [{"id": c.id, "label": c.contract_no + (f" · {c.contractor}" if c.contractor else "")}
                 for c in db.scalars(select(PmContract).join(Project, Project.id == PmContract.project_id)
                                     .where(Project.organization_id == org).order_by(PmContract.contract_no))]
    years = [{"id": c.id, "label": c.name} for c in db.scalars(select(AppraisalCycle).where(
        AppraisalCycle.organization_id == org).order_by(AppraisalCycle.start_date.desc()))]
    return {
        "project": projects,
        "department": [{"id": n.id, "label": n.name} for n in nodes if n.kind == "department"],
        "location": [{"id": n.id, "label": n.name} for n in nodes if n.kind == "location"],
        "user": users, "employee": users,
        "vendor": [{"id": v, "label": v} for v in sorted(vendors, key=str.lower)],
        "contract": contracts, "financial_year": years,
    }


@router.get("/lookups")
def lookups(user=Depends(current_user), db=Depends(get_db, scope="function")):
    return ok(lookups_for(db, user.organization_id))


# ------------------------------------------------------------------ tables
def table_json(db, t: CustomTable, a: Access | None = None, names=None) -> dict:
    names = names or {}
    rows = db.scalar(select(func.count()).select_from(CustomTableRow).where(CustomTableRow.table_id == t.id, CustomTableRow.deleted_at.is_(None))) or 0
    draft = _draft(db, t)
    module, group, prefix = R.MENUS.get(t.menu, ("", "", "/reports/custom"))
    d = {"id": t.id, "code": t.code, "name": t.name, "description": t.description, "menu": t.menu, "module": module, "group": group,
         "path": f"{prefix}/{t.code}", "scope": t.scope, "links": t.links or [], "status": t.status, "status_reason": t.status_reason,
         "current_version": t.current_version, "draft_version": draft.version_no if draft else None, "rows": rows,
         "updated_at": t.updated_at, "updated_by": names.get(t.updated_by), "created_by": names.get(t.created_by)}
    if a is not None:
        d["my_rights"] = sorted(a.table_rights())
        d["is_admin"] = a.admin
    return d


@router.get("")
def list_tables(user=Depends(current_user), db=Depends(get_db, scope="function")):
    names = _names(db, user.organization_id)
    out = []
    for t in db.scalars(select(CustomTable).where(CustomTable.organization_id == user.organization_id, CustomTable.status != "Deleted").order_by(CustomTable.name)):
        a = Access(db, user, t)
        if a.can_open() or (a.admin):
            out.append(table_json(db, t, a, names))
        elif "configure" in a.general:
            out.append(table_json(db, t, a, names))
    return ok(out)


@router.get("/menu")
def menu(user=Depends(current_user), db=Depends(get_db, scope="function")):
    """Published tables this user can open, for the module menus."""
    out = []
    for t in db.scalars(select(CustomTable).where(CustomTable.organization_id == user.organization_id, CustomTable.status == "Published").order_by(CustomTable.name)):
        a = Access(db, user, t)
        if a.can_open():
            module, group, prefix = R.MENUS.get(t.menu, ("Reports", "Custom Reports", "/reports/custom"))
            out.append({"id": t.id, "code": t.code, "name": t.name, "menu": t.menu, "module": module, "group": group, "path": f"{prefix}/{t.code}"})
    return ok(out)


class TableIn(Input):
    code: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=4000)
    menu: str
    scope: Literal["common", "project"] = "common"
    links: list[str] = Field(default_factory=list, max_length=10)


def _check_basics(db, user, body: TableIn, table_id=None):
    code = body.code.strip().upper()
    if not CODE_RE.match(code):
        raise HTTPException(422, "Code: 2–40 capital letters, digits, - or _ (for example CAPEX-MIS-01)")
    if body.menu not in R.MENUS:
        raise HTTPException(422, "Choose the module menu where the table is published")
    bad = [l for l in body.links if l not in R.LINKS]
    if bad:
        raise HTTPException(422, f"Unknown linkage: {', '.join(bad)}")
    clash = db.scalar(select(CustomTable.id).where(CustomTable.organization_id == user.organization_id, func.upper(CustomTable.code) == code))
    if clash and clash != table_id:
        raise HTTPException(409, f"The code {code} is already used by another table (codes must be unique, including deleted tables)")
    links = list(dict.fromkeys(body.links))
    if body.scope == "project" and "project" not in links:
        links.insert(0, "project")
    return code, links


@router.post("", status_code=201)
def create_table(body: TableIn, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    _admin(user)
    code, links = _check_basics(db, user, body)
    t = CustomTable(organization_id=user.organization_id, code=code, name=body.name, description=body.description, menu=body.menu,
                    scope=body.scope, links=links, status="Draft", permissions={}, created_by=user.id, updated_by=user.id)
    db.add(t)
    db.flush()
    db.add(CustomTableVersion(table_id=t.id, version_no=1, status="Draft", definition=R.empty_definition(), created_by=user.id))
    log(db, user, t, "table_created", new={"code": code, "name": body.name, "menu": body.menu, "scope": body.scope, "links": links}, version_no=1)
    audit(db, request, user, "custom_table.created", t, new={"code": code, "name": body.name})
    db.flush()
    return ok(table_json(db, t, Access(db, user, t)), "Table created as a draft")


@router.get("/{table_id}")
def get_table(table_id: str, user=Depends(current_user), db=Depends(get_db, scope="function")):
    t = _table(db, user, table_id)
    a = Access(db, user, t)
    if not (a.admin or "configure" in a.general or a.can_open()):
        raise HTTPException(403, "You do not have access to this table")
    draft = _draft(db, t)
    published = _published_def(db, t)
    names = _names(db, user.organization_id)
    versions = [{"version_no": v.version_no, "status": v.status, "reason": v.reason, "created_at": v.created_at,
                 "created_by": names.get(v.created_by), "published_at": v.published_at, "published_by": names.get(v.published_by)}
                for v in db.scalars(select(CustomTableVersion).where(CustomTableVersion.table_id == t.id).order_by(CustomTableVersion.version_no.desc()))]
    working = R.normalize(draft.definition) if draft else published
    errors, warnings = R.validate(working) if working else ([], [])
    return ok({**table_json(db, t, a, names), "permissions": (t.permissions or {}) if a.admin else None,
               "draft": R.normalize(draft.definition) if draft else None, "published": published,
               "versions": versions, "validation": {"errors": errors, "warnings": warnings}})


@router.put("/{table_id}")
def update_table(table_id: str, body: TableIn, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    _admin(user)
    t = _table(db, user, table_id)
    code, links = _check_basics(db, user, body, t.id)
    old = {"code": t.code, "name": t.name, "description": t.description, "menu": t.menu, "scope": t.scope, "links": t.links}
    new = {"code": code, "name": body.name, "description": body.description, "menu": body.menu, "scope": body.scope, "links": links}
    if t.current_version and code != t.code:
        raise HTTPException(409, "The code of a published table cannot change (it is used in links and exports)")
    changed = {k: [old[k], new[k]] for k in old if old[k] != new[k]}
    if not changed:
        return ok(table_json(db, t, Access(db, user, t)), "No changes")
    t.code, t.name, t.description, t.menu, t.scope, t.links = code, body.name, body.description, body.menu, body.scope, links
    t.updated_by, t.updated_at = user.id, now()
    for k, (o, n) in changed.items():
        log(db, user, t, "table_updated", field=k, old=o, new=n)
    audit(db, request, user, "custom_table.updated", t, old={k: v[0] for k, v in changed.items()}, new={k: v[1] for k, v in changed.items()})
    return ok(table_json(db, t, Access(db, user, t)), "Table details saved")


class DefinitionIn(Input):
    definition: dict


def _structure_summary(old: dict | None, new: dict) -> dict:
    old_cols = {c["key"]: c for c in (old or {}).get("columns", [])}
    out = {"added": [], "retired": [], "renamed": [], "type_changed": [], "formula_changed": [], "rules_changed": []}
    for c in new["columns"]:
        o = old_cols.get(c["key"])
        if o is None:
            out["added"].append(c["header"])
            continue
        if c.get("retired") and not o.get("retired"):
            out["retired"].append(c["header"])
        if o["header"] != c["header"]:
            out["renamed"].append(f"{o['header']} → {c['header']}")
        if o["type"] != c["type"]:
            out["type_changed"].append(f"{c['header']}: {R.TYPES.get(o['type'])} → {R.TYPES.get(c['type'])}")
        if (o.get("formula") or "") != (c.get("formula") or ""):
            out["formula_changed"].append(c["header"])
    for part in ("cell_rules", "formats", "alerts", "settings"):
        if (old or {}).get(part) != new.get(part):
            out["rules_changed"].append(part)
    return {k: v for k, v in out.items() if v}


@router.put("/{table_id}/definition")
def save_definition(table_id: str, body: DefinitionIn, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    t = _table(db, user, table_id)
    a = Access(db, user, t)
    if not a.admin and "configure" not in a.general:
        raise HTTPException(403, "Only a company administrator can change the table structure")
    if len(json.dumps(body.definition, default=str)) > MAX_DEFINITION_BYTES:
        raise HTTPException(413, "The table definition is too large")
    published = _published_def(db, t)
    draft = _draft(db, t)
    base = R.normalize(draft.definition) if draft else published
    new = R.normalize(body.definition)
    new = R.rewrite_renames(base, new)
    # Columns that were ever published are never dropped: they are retired and keep their data.
    if published:
        present = {c["key"] for c in new["columns"]}
        for c in published["columns"]:
            if c["key"] not in present:
                new["columns"].append({**c, "retired": True})
    if not a.admin:
        scope = R.diff_scope(base or R.empty_definition(), new)
        if scope - {"formats", "alerts", "settings"}:
            raise HTTPException(403, "With Configure Rules you may change only formatting, alerts and view settings")
    if draft is None:
        last = db.scalar(select(func.max(CustomTableVersion.version_no)).where(CustomTableVersion.table_id == t.id)) or 0
        draft = CustomTableVersion(table_id=t.id, version_no=last + 1, status="Draft", definition=new, created_by=user.id)
        db.add(draft)
    else:
        draft.definition = new
    draft.updated_at = now()
    t.updated_by, t.updated_at = user.id, now()
    summary = _structure_summary(base, new)
    if summary:
        log(db, user, t, "draft_saved", new=summary, version_no=draft.version_no)
    db.flush()
    errors, warnings = R.validate(new)
    return ok({"draft": new, "draft_version": draft.version_no, "validation": {"errors": errors, "warnings": warnings}, "changes": summary}, "Draft saved")


class ValidateIn(Input):
    definition: dict | None = None


@router.post("/{table_id}/validate")
def validate_definition(table_id: str, body: ValidateIn, user=Depends(current_user), db=Depends(get_db, scope="function")):
    t = _table(db, user, table_id)
    defn = R.normalize(body.definition) if body.definition is not None else (R.normalize(_draft(db, t).definition) if _draft(db, t) else _published_def(db, t))
    errors, warnings = R.validate(defn or R.empty_definition())
    return ok({"errors": errors, "warnings": warnings})


class PreviewIn(Input):
    definition: dict
    rows: list[dict] = Field(default_factory=list, max_length=200)


@router.post("/{table_id}/preview")
def preview(table_id: str, body: PreviewIn, user=Depends(current_user), db=Depends(get_db, scope="function")):
    """Live preview with sample rows: values are checked, formulas worked out, rules and colours applied."""
    t = _table(db, user, table_id)
    a = Access(db, user, t)
    if not a.admin and "configure" not in a.general:
        raise HTTPException(403, "Only a company administrator can preview the table design")
    defn = R.normalize(body.definition)
    cols = {c["key"]: c for c in R.active_columns(defn)}
    rows, input_errors = [], []
    for raw in body.rows:
        data, errs = {}, {}
        for k, v in (raw.get("data") or {}).items():
            if k in cols and cols[k]["type"] not in ("formula", "attachment"):
                val, err = R.coerce(cols[k], v)
                if err:
                    errs[k] = err
                data[k] = val
        rows.append({"data": data, "status": raw.get("status") if raw.get("status") in R.ROW_STATUSES else "Draft", "created_by": user.id})
        input_errors.append(errs)
    today = performance.today(db, user)
    evaluated = R.evaluate_rows(defn, rows, today, user.id, a.role_ids, True, lambda r: {"row_creator"}, apply_auto=True)
    for e, errs in zip(evaluated, input_errors):
        e["issues"].update(errs)
    errors, warnings = R.validate(defn)
    return ok({"rows": evaluated, "validation": {"errors": errors, "warnings": warnings}})


class PublishIn(Input):
    reason: str = Field(default="", max_length=2000)
    confirm: bool = False


@router.post("/{table_id}/publish")
def publish(table_id: str, body: PublishIn, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    t = _table(db, user, table_id)
    a = Access(db, user, t)
    if not a.admin and "configure" not in a.general:
        raise HTTPException(403, "Only a company administrator can publish custom tables")
    draft = _draft(db, t)
    if draft is None:
        raise HTTPException(409, "There are no unpublished changes")
    defn = R.normalize(draft.definition)
    published = _published_def(db, t)
    if not a.admin:
        if "configure" not in a.general or not published or R.diff_scope(published, defn) - {"formats", "alerts", "settings"}:
            raise HTTPException(403, "Only a company administrator can publish structure changes")
    errors, warnings = R.validate(defn)
    if errors:
        raise HTTPException(422, "Fix these before publishing: " + "; ".join(f"{e['where']}: {e['message']}" for e in errors[:8]))
    if published:
        if not body.confirm:
            raise HTTPException(409, "This table is already published. Confirm that a new version should be created")
        if len(body.reason.strip()) < 5:
            raise HTTPException(422, "Give the reason for changing a published table (at least 5 characters)")
        old = _version(db, t, t.current_version)
        old.status = "Superseded"
    draft.status, draft.published_at, draft.published_by = "Published", now(), user.id
    draft.reason = body.reason.strip()
    draft.definition = defn
    summary = _structure_summary(published, defn)
    previous = t.current_version
    t.current_version = draft.version_no
    if t.status == "Draft":
        t.status = "Published"
    t.updated_by, t.updated_at = user.id, now()
    log(db, user, t, "published", old={"version": previous}, new={"version": draft.version_no, "changes": summary}, reason=body.reason, version_no=draft.version_no)
    audit(db, request, user, "custom_table.published", t, old={"version": previous}, new={"version": draft.version_no, "reason": body.reason})
    db.flush()
    return ok(table_json(db, t, a), f"Version {draft.version_no} published" + (f" ({len(warnings)} warning(s))" if warnings else ""))


@router.post("/{table_id}/discard-draft")
def discard_draft(table_id: str, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    t = _table(db, user, table_id)
    a = Access(db, user, t)
    if not a.admin and "configure" not in a.general:
        raise HTTPException(403, "Only a company administrator can discard changes")
    draft = _draft(db, t)
    if draft is None:
        raise HTTPException(409, "There are no unpublished changes")
    if not t.current_version:
        raise HTTPException(409, "This table has never been published; edit the draft instead")
    draft.status = "Discarded"
    log(db, user, t, "draft_discarded", old={"version": draft.version_no}, version_no=draft.version_no)
    return ok(None, "Unpublished changes discarded")


class PermissionsIn(Input):
    permissions: dict[str, list[str]]


@router.put("/{table_id}/permissions")
def set_permissions(table_id: str, body: PermissionsIn, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    _admin(user)
    t = _table(db, user, table_id)
    roles = set(db.scalars(select(Role.id).where((Role.organization_id == user.organization_id) | (Role.organization_id.is_(None)))))
    clean = {}
    for holder, rights in body.permissions.items():
        if holder not in R.DERIVED_HOLDERS and not (holder.startswith("role:") and holder[5:] in roles):
            raise HTTPException(422, "Permissions refer to a role that does not exist in Users & Roles")
        bad = [r for r in rights if r not in R.RIGHTS]
        if bad:
            raise HTTPException(422, f"Unknown right: {', '.join(bad)}")
        rights = [r for r in R.RIGHTS if r in rights]
        if rights and "view" not in rights:
            rights.insert(0, "view")  # every other right needs View
        if rights:
            clean[holder] = rights
    old = t.permissions or {}
    if old == clean:
        return ok(clean, "No changes")
    t.permissions = clean
    t.updated_by, t.updated_at = user.id, now()
    for holder in sorted(set(old) | set(clean)):
        if old.get(holder) != clean.get(holder):
            log(db, user, t, "permissions_changed", field=holder, old=old.get(holder), new=clean.get(holder))
    audit(db, request, user, "custom_table.permissions", t, old=old, new=clean)
    return ok(clean, "Permissions saved")


class StatusIn(Input):
    action: Literal["deactivate", "activate", "archive", "restore", "delete"]
    reason: str = Field(default="", max_length=2000)


@router.post("/{table_id}/status")
def change_status(table_id: str, body: StatusIn, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    _admin(user)
    t = _table(db, user, table_id)
    old = t.status
    if body.action in ("archive", "delete", "deactivate") and len(body.reason.strip()) < 5:
        raise HTTPException(422, "Give a reason (at least 5 characters)")
    if body.action == "deactivate":
        if t.status != "Published":
            raise HTTPException(409, "Only a published table can be deactivated")
        t.status = "Inactive"
    elif body.action == "activate":
        if t.status != "Inactive":
            raise HTTPException(409, "Only an inactive table can be activated")
        t.status = "Published"
    elif body.action == "archive":
        if t.status == "Archived":
            raise HTTPException(409, "The table is already archived")
        t.status = "Archived"
    elif body.action == "restore":
        if t.status != "Archived":
            raise HTTPException(409, "Only an archived table can be restored")
        t.status = "Inactive" if t.current_version else "Draft"
    else:  # delete
        has_rows = db.scalar(select(CustomTableRow.id).where(CustomTableRow.table_id == t.id).limit(1))
        if t.current_version or has_rows:
            raise HTTPException(409, "A table that was published or has data cannot be deleted. Archive it instead")
        t.status = "Deleted"
    t.status_reason = body.reason.strip()
    t.updated_by, t.updated_at = user.id, now()
    log(db, user, t, f"table_{body.action}", field="status", old=old, new=t.status, reason=body.reason)
    audit(db, request, user, f"custom_table.{body.action}", t, old={"status": old}, new={"status": t.status, "reason": body.reason})
    return ok({"status": t.status}, {"deactivate": "Table deactivated", "activate": "Table activated", "archive": "Table archived",
                                       "restore": "Table restored", "delete": "Draft table deleted"}[body.action])


class DuplicateIn(Input):
    code: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=1, max_length=160)


@router.post("/{table_id}/duplicate", status_code=201)
def duplicate_table(table_id: str, body: DuplicateIn, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    _admin(user)
    src = _table(db, user, table_id)
    code, links = _check_basics(db, user, TableIn(code=body.code, name=body.name, description=src.description, menu=src.menu,
                                                  scope=src.scope, links=src.links or []))
    draft = _draft(db, src)
    defn = R.normalize(draft.definition) if draft else (_published_def(db, src) or R.empty_definition())
    defn["columns"] = [c for c in defn["columns"] if not c.get("retired")]
    t = CustomTable(organization_id=user.organization_id, code=code, name=body.name, description=src.description, menu=src.menu,
                    scope=src.scope, links=links, status="Draft", permissions=dict(src.permissions or {}), created_by=user.id, updated_by=user.id)
    db.add(t)
    db.flush()
    db.add(CustomTableVersion(table_id=t.id, version_no=1, status="Draft", definition=defn, created_by=user.id))
    log(db, user, t, "table_duplicated", new={"from": src.code, "code": code, "name": body.name}, version_no=1)
    log(db, user, src, "table_copied", new={"to": code})
    audit(db, request, user, "custom_table.duplicated", t, new={"from": src.code, "code": code})
    db.flush()
    return ok(table_json(db, t, Access(db, user, t)), "Table duplicated as a draft")


@router.get("/{table_id}/versions/{version_no}")
def get_version(table_id: str, version_no: int, user=Depends(current_user), db=Depends(get_db, scope="function")):
    _admin(user)
    t = _table(db, user, table_id)
    v = _version(db, t, version_no)
    if not v:
        raise HTTPException(404, "Version not found")
    return ok({"version_no": v.version_no, "status": v.status, "reason": v.reason, "definition": R.normalize(v.definition)})


@router.get("/{table_id}/audit")
def table_audit(table_id: str, row_id: str | None = None, limit: int = Query(500, le=5000),
                user=Depends(current_user), db=Depends(get_db, scope="function")):
    t = _table(db, user, table_id)
    a = Access(db, user, t)
    q = select(CustomTableAudit).where(CustomTableAudit.table_id == t.id)
    if row_id:
        row = _row(db, t, row_id)
        if not (a.admin or (a.can_open() and a.can_see(row))):
            raise HTTPException(403, "You do not have access to this row")
        q = q.where(CustomTableAudit.row_id == row_id)
    elif not a.admin:
        raise HTTPException(403, "Only a company administrator can see the full audit trail")
    return ok([{"id": e.id, "at": e.at, "user": e.user_name, "role": e.user_role, "action": e.action, "field": e.field,
                "old": e.old_value, "new": e.new_value, "reason": e.reason, "row_id": e.row_id, "version_no": e.version_no}
               for e in db.scalars(q.order_by(CustomTableAudit.at.desc()).limit(limit))])


# ------------------------------------------------------------------ rows
def _row(db, t, row_id) -> CustomTableRow:
    r = db.get(CustomTableRow, row_id)
    if not r or r.table_id != t.id:
        raise HTTPException(404, "Row not found")
    return r


def _live_def(db, t) -> dict:
    defn = _published_def(db, t)
    if defn is None:
        raise HTTPException(409, "This table has not been published yet")
    return defn


def _row_input(r: CustomTableRow) -> dict:
    return {"id": r.id, "data": dict(r.data or {}), "status": r.status, "project_id": r.project_id,
            "department_id": r.department_id, "created_by": r.created_by}


def _effective_rights(a: Access, t, defn, r: CustomTableRow) -> list[str]:
    rights = a.row_rights(r.created_by)
    wf = defn["settings"]["workflow"]
    live = t.status == "Published" and r.deleted_at is None
    out = []
    if "view" in rights or rights:
        out.append("view")
    if live and "edit" in rights and (not wf or r.status != "Approved" or any(c["edit_stage"] == "always" for c in R.active_columns(defn))):
        out.append("edit")
    if live and "delete" in rights and (a.admin or not wf or r.status in ("Draft", "Rejected")):
        out.append("delete")
    if live and wf and "submit" in rights and r.status in ("Draft", "Rejected"):
        out.append("submit")
    if live and wf and "approve" in rights and r.status == "Submitted":
        out += ["approve", "reject"]
    if live and wf and a.admin and r.status in ("Approved", "Submitted"):
        out.append("reopen")
    if live and "add" in a.table_rights():
        out.append("duplicate")
    return out


def _evaluate(db, user, a, t, defn, rows: list[CustomTableRow], today):
    return R.evaluate_rows(defn, [_row_input(r) for r in rows], today, user.id, a.role_ids, a.admin,
                           lambda ri: a.relations(ri.get("created_by")))


def _visible_rows(db, a, t, deleted=False) -> list[CustomTableRow]:
    q = select(CustomTableRow).where(CustomTableRow.table_id == t.id)
    q = q.where(CustomTableRow.deleted_at.is_not(None)) if deleted else q.where(CustomTableRow.deleted_at.is_(None))
    rows = list(db.scalars(q.order_by(CustomTableRow.serial_no)))
    return rows if a.admin else [r for r in rows if a.can_see(r)]


def _files_by_row(db, t) -> dict:
    out: dict = {}
    for f in db.scalars(select(CustomTableFile).where(CustomTableFile.table_id == t.id, CustomTableFile.removed_at.is_(None)).order_by(CustomTableFile.created_at)):
        out.setdefault(f.row_id, []).append({"id": f.id, "name": f.file_name, "size": f.size, "column_key": f.column_key, "media_type": f.media_type})
    return out


@router.get("/{table_id}/rows")
def list_rows(table_id: str, deleted: bool = False, user=Depends(current_user), db=Depends(get_db, scope="function")):
    t, a = _open(db, user, table_id)
    if deleted and not a.admin:
        raise HTTPException(403, "Only a company administrator can see deleted rows")
    defn = _published_def(db, t)
    names = _names(db, user.organization_id)
    base = {**table_json(db, t, a, names), "definition": defn}
    if defn is None:
        return ok({**base, "rows": [], "alerts": [], "pending_approval": 0})
    today = performance.today(db, user)
    # Formulas over whole columns (COLSUM, [Col]@N) always see every live row.
    all_live = list(db.scalars(select(CustomTableRow).where(CustomTableRow.table_id == t.id, CustomTableRow.deleted_at.is_(None)).order_by(CustomTableRow.serial_no)))
    rows = _visible_rows(db, a, t, deleted) if deleted else [r for r in all_live if a.admin or a.can_see(r)]
    evaluated = _evaluate(db, user, a, t, defn, rows if deleted else all_live, today)
    by_id = {r.id: e for r, e in zip(rows if deleted else all_live, evaluated)}
    files = _files_by_row(db, t)
    out = []
    for r in rows:
        e = by_id[r.id]
        out.append({"id": r.id, "serial_no": r.serial_no, "status": r.status, "links": r.links or {}, "project_id": r.project_id,
                    "department_id": r.department_id, "remarks": r.remarks, "version_no": r.version_no, "lock": r.lock,
                    "created_at": r.created_at, "created_by": names.get(r.created_by), "created_by_id": r.created_by,
                    "updated_at": r.updated_at, "updated_by": names.get(r.updated_by),
                    "submitted_at": r.submitted_at, "approved_at": r.approved_at, "approved_by": names.get(r.approved_by),
                    "deleted_at": r.deleted_at, "deleted_by": names.get(r.deleted_by), "delete_reason": r.delete_reason,
                    "files": files.get(r.id, []), "rights": [] if deleted else _effective_rights(a, t, defn, r), **e})
    alerts = []
    for al in defn["alerts"]:
        count = sum(1 for x in out if al["id"] in x["alerts"])
        alerts.append({"id": al["id"], "name": al["name"], "level": al["level"], "message": al["message"], "count": count})
    pending = sum(1 for x in out if "approve" in x["rights"])
    return ok({**base, "rows": out, "alerts": alerts, "pending_approval": pending})


class RowIn(Input):
    data: dict = Field(default_factory=dict)
    links: dict = Field(default_factory=dict)
    reason: str = Field(default="", max_length=2000)
    lock: int | None = None


def _check_links(db, user, t, links_in: dict) -> dict:
    out = {}
    lk = lookups_for(db, user.organization_id) if links_in else {}
    for kind, v in (links_in or {}).items():
        if kind not in (t.links or []):
            continue
        if v in (None, ""):
            continue
        if kind == "vendor":
            out[kind] = str(v).strip()[:300]
            continue
        if not any(x["id"] == v for x in lk.get(kind, [])):
            raise HTTPException(422, f"Choose a valid {R.LINKS[kind]}")
        out[kind] = v
    if t.scope == "project" and not out.get("project"):
        raise HTTPException(422, "This is a project-specific table: choose the project")
    return out


def _apply(db, user, a, t, defn, row: CustomTableRow | None, body: RowIn, today, check_required=None) -> tuple[dict, dict]:
    """Validate a create/update; returns (new data, changes {key: [old, new]}). Raises 422 with all problems."""
    cols = {c["key"]: c for c in defn["columns"]}
    active = {c["key"]: c for c in R.active_columns(defn)}
    old = dict(row.data or {}) if row else {}
    problems = []
    new = dict(old)
    if row is None:
        for c in active.values():
            if c["default"] is not None and c["type"] not in ("formula", "attachment"):
                v = today.isoformat() if c["default"] == "today" and c["type"] in ("date", "datetime") else c["default"]
                new[c["key"]], _ = R.coerce(c, v)
    status = row.status if row else "Draft"
    rel = a.relations(row.created_by if row else user.id)
    ctx = R.RowCtx({k: R.to_python(cols[k], v) for k, v in (old if row else new).items() if k in cols}, status,
                   row.project_id if row else (body.links or {}).get("project"), row.department_id if row else (body.links or {}).get("department"),
                   row.created_by if row else user.id, user.id, a.role_ids, rel, a.admin)
    states = R.cell_states(defn, ctx, cols, today, defn["settings"]["workflow"])
    for k, raw in (body.data or {}).items():
        c = active.get(k)
        if c is None or c["type"] in ("formula", "attachment"):
            continue
        v, err = R.coerce(c, raw)
        if err:
            problems.append(f"{c['header']}: {err}")
            continue
        if v == old.get(k) and row is not None:
            continue
        if row is None and v == new.get(k):
            continue
        st = states.get(k, {})
        if st.get("ro") or st.get("hidden"):
            problems.append(f"{c['header']}: you cannot change this cell")
            continue
        new[k] = v
    links = _check_links(db, user, t, body.links if body.links or row is None else (row.links or {}))
    # auto-populate rules + formulas + rule checks, against every live row (for column formulas)
    others = list(db.scalars(select(CustomTableRow).where(CustomTableRow.table_id == t.id, CustomTableRow.deleted_at.is_(None)).order_by(CustomTableRow.serial_no)))
    inputs = []
    me = {"id": row.id if row else None, "data": new, "status": status, "project_id": links.get("project"),
          "department_id": links.get("department"), "created_by": row.created_by if row else user.id}
    placed = False
    for o in others:
        if row is not None and o.id == row.id:
            inputs.append(me)
            placed = True
        else:
            inputs.append(_row_input(o))
    if not placed:
        inputs.append(me)
    idx = inputs.index(me)
    # set_value rules apply only to the row being saved
    ctx_me = R.RowCtx({k: R.to_python(cols[k], v) for k, v in new.items() if k in cols}, status, me["project_id"], me["department_id"],
                      me["created_by"], user.id, a.role_ids, rel, a.admin)
    R.apply_set_values(defn, ctx_me, new, cols, today)
    evaluated = R.evaluate_rows(defn, inputs, today, user.id, a.role_ids, a.admin, lambda ri: a.relations(ri.get("created_by")))
    mine = evaluated[idx]
    required_now = check_required if check_required is not None else not (defn["settings"]["workflow"] and status in ("Draft", "Rejected"))
    for k, msg in mine["issues"].items():
        if msg == "required" and not required_now:
            continue
        c = active.get(k)
        if c and c["type"] == "attachment" and msg == "required" and row is None:
            continue  # files are attached after the row is created
        if c:
            problems.append(f"{c['header']}: {'is mandatory' if msg == 'required' else msg}")
    for c in active.values():
        if c["unique"] and c["type"] not in ("attachment", "formula", "multiselect", "yesno") and not R.blank(new.get(c["key"])):
            mine_v = str(new.get(c["key"])).strip().lower()
            for o in others:
                if (row is None or o.id != row.id) and str((o.data or {}).get(c["key"], "")).strip().lower() == mine_v:
                    problems.append(f"{c['header']}: '{new.get(c['key'])}' already exists in row {o.serial_no} (must be unique)")
                    break
    if problems:
        raise HTTPException(422, "; ".join(problems[:12]))
    changes = {k: [old.get(k), new.get(k)] for k in set(old) | set(new) if old.get(k) != new.get(k)}
    return new, changes, links


def _header(defn, key):
    for c in defn["columns"]:
        if c["key"] == key:
            return c["header"]
    return key


def _audit_changes(db, user, t, defn, row, action, changes, reason):
    if not changes:
        log(db, user, t, action, row_id=row.id, reason=reason)
    for k, (o, n) in changes.items():
        log(db, user, t, action, row_id=row.id, field=_header(defn, k), old=o, new=n, reason=reason)


def _need(a, t, right, row=None):
    rights = a.row_rights(row.created_by) if row is not None else a.table_rights()
    if right not in rights:
        raise HTTPException(403, "You do not have permission for this action on this table")
    if t.status != "Published":
        raise HTTPException(409, f"This table is {t.status.lower()}: data cannot be changed")


@router.post("/{table_id}/rows", status_code=201)
def add_row(table_id: str, body: RowIn, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    t, a = _open(db, user, table_id)
    _need(a, t, "add")
    defn = _live_def(db, t)
    today = performance.today(db, user)
    data, changes, links = _apply(db, user, a, t, defn, None, body, today)
    serial = (db.scalar(select(func.max(CustomTableRow.serial_no)).where(CustomTableRow.table_id == t.id)) or 0) + 1
    r = CustomTableRow(table_id=t.id, organization_id=t.organization_id, serial_no=serial, data=data, links=links,
                       project_id=links.get("project"), department_id=links.get("department"), status="Draft",
                       version_no=t.current_version, created_by=user.id, updated_by=user.id)
    db.add(r)
    db.flush()
    _audit_changes(db, user, t, defn, r, "row_added", {k: [None, v] for k, v in data.items() if v not in (None, "", [])}, body.reason)
    if links:
        log(db, user, t, "row_added", row_id=r.id, field="Linkage", new=links)
    return ok({"id": r.id, "serial_no": serial}, "Row added")


@router.put("/{table_id}/rows/{row_id}")
def update_row(table_id: str, row_id: str, body: RowIn, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    t, a = _open(db, user, table_id)
    r = _row(db, t, row_id)
    if r.deleted_at:
        raise HTTPException(409, "This row was deleted")
    _need(a, t, "edit", r)
    if body.lock is not None and body.lock != r.lock:
        raise HTTPException(409, "This row was changed by someone else. Refresh before editing")
    defn = _live_def(db, t)
    today = performance.today(db, user)
    data, changes, links = _apply(db, user, a, t, defn, r, body, today)
    link_changes = {k: [(r.links or {}).get(k), links.get(k)] for k in set(r.links or {}) | set(links) if (r.links or {}).get(k) != links.get(k)}
    if not changes and not link_changes:
        return ok({"id": r.id}, "No changes")
    r.data, r.links = data, links
    r.project_id, r.department_id = links.get("project"), links.get("department")
    r.version_no, r.updated_by, r.updated_at = t.current_version, user.id, now()
    _audit_changes(db, user, t, defn, r, "row_edited", changes, body.reason)
    for k, (o, n) in link_changes.items():
        log(db, user, t, "row_edited", row_id=r.id, field=R.LINKS.get(k, k), old=o, new=n, reason=body.reason)
    db.flush()
    return ok({"id": r.id, "lock": r.lock}, "Row saved")


class BulkIn(Input):
    rows: list[RowIn] = Field(max_length=MAX_BULK_ROWS)
    commit: bool = False


@router.post("/{table_id}/rows/bulk")
def bulk_rows(table_id: str, body: BulkIn, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    """Paste / import: checks every row; with commit=true saves the rows that pass."""
    t, a = _open(db, user, table_id)
    _need(a, t, "add")
    defn = _live_def(db, t)
    today = performance.today(db, user)
    results, saved = [], 0
    serial = db.scalar(select(func.max(CustomTableRow.serial_no)).where(CustomTableRow.table_id == t.id)) or 0
    for i, item in enumerate(body.rows, 1):
        try:
            data, _, links = _apply(db, user, a, t, defn, None, item, today)
        except HTTPException as e:
            results.append({"row": i, "ok": False, "error": e.detail})
            continue
        results.append({"row": i, "ok": True, "error": None})
        if body.commit:
            serial += 1
            r = CustomTableRow(table_id=t.id, organization_id=t.organization_id, serial_no=serial, data=data, links=links,
                               project_id=links.get("project"), department_id=links.get("department"), status="Draft",
                               version_no=t.current_version, created_by=user.id, updated_by=user.id)
            db.add(r)
            db.flush()
            saved += 1
            log(db, user, t, "row_imported", row_id=r.id, new=data, reason=item.reason or "Bulk import / paste")
    if body.commit and saved:
        audit(db, request, user, "custom_table.rows_imported", t, new={"rows": saved})
    return ok({"results": results, "saved": saved, "failed": sum(1 for x in results if not x["ok"])},
              f"{saved} row(s) saved" if body.commit else "Checked")


class ReasonIn(Input):
    reason: str = Field(default="", max_length=2000)


@router.post("/{table_id}/rows/{row_id}/delete")
def delete_row(table_id: str, row_id: str, body: ReasonIn, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    t, a = _open(db, user, table_id)
    r = _row(db, t, row_id)
    if r.deleted_at:
        raise HTTPException(409, "This row is already deleted")
    _need(a, t, "delete", r)
    defn = _live_def(db, t)
    if "delete" not in _effective_rights(a, t, defn, r):
        raise HTTPException(409, "A submitted or approved row cannot be deleted")
    if len(body.reason.strip()) < 3:
        raise HTTPException(422, "Give the reason for deleting the row")
    r.deleted_at, r.deleted_by, r.delete_reason = now(), user.id, body.reason.strip()
    log(db, user, t, "row_deleted", row_id=r.id, old=r.data, reason=body.reason)
    audit(db, request, user, "custom_table.row_deleted", t, old={"row": r.serial_no}, new={"reason": body.reason})
    return ok(None, "Row deleted (kept in the deleted rows list)")


@router.post("/{table_id}/rows/{row_id}/restore")
def restore_row(table_id: str, row_id: str, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    _admin(user)
    t = _table(db, user, table_id)
    r = _row(db, t, row_id)
    if not r.deleted_at:
        raise HTTPException(409, "This row is not deleted")
    r.deleted_at, r.deleted_by = None, None
    log(db, user, t, "row_restored", row_id=r.id)
    return ok(None, "Row restored")


@router.post("/{table_id}/rows/{row_id}/duplicate", status_code=201)
def duplicate_row(table_id: str, row_id: str, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    t, a = _open(db, user, table_id)
    src = _row(db, t, row_id)
    if not a.can_see(src) and not a.admin:
        raise HTTPException(403, "You do not have access to this row")
    defn = _live_def(db, t)
    data = {k: v for k, v in (src.data or {}).items()
            if any(c["key"] == k and c["type"] not in ("attachment", "formula") for c in R.active_columns(defn))}
    return add_row(table_id, RowIn(data=data, links=dict(src.links or {}), reason=f"Copied from row {src.serial_no}"), request, user, db)


class ActionIn(Input):
    action: Literal["submit", "approve", "reject", "reopen"]
    remark: str = Field(default="", max_length=2000)


@router.post("/{table_id}/rows/{row_id}/action")
def row_action(table_id: str, row_id: str, body: ActionIn, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    t, a = _open(db, user, table_id)
    r = _row(db, t, row_id)
    if r.deleted_at:
        raise HTTPException(409, "This row was deleted")
    defn = _live_def(db, t)
    if not defn["settings"]["workflow"]:
        raise HTTPException(409, "Submit / approve is not enabled for this table")
    allowed = _effective_rights(a, t, defn, r)
    if body.action not in allowed:
        raise HTTPException(403, f"You cannot {body.action} this row now")
    today = performance.today(db, user)
    old = r.status
    if body.action == "submit":
        _apply(db, user, a, t, defn, r, RowIn(), today, check_required=True)
        r.status, r.submitted_at, r.submitted_by = "Submitted", now(), user.id
    elif body.action == "approve":
        r.status, r.approved_at, r.approved_by = "Approved", now(), user.id
    elif body.action == "reject":
        if len(body.remark.strip()) < 3:
            raise HTTPException(422, "Give the reason for returning the row")
        r.status = "Rejected"
    else:
        if len(body.remark.strip()) < 3:
            raise HTTPException(422, "Give the reason for reopening the row")
        r.status = "Draft"
    if body.remark:
        r.remarks = body.remark.strip()
    r.updated_by, r.updated_at = user.id, now()
    log(db, user, t, f"row_{body.action}", row_id=r.id, field="Status", old=old, new=r.status, reason=body.remark)
    if body.action in ("approve", "reject", "reopen"):
        audit(db, request, user, f"custom_table.row_{body.action}", t, old={"row": r.serial_no, "status": old}, new={"status": r.status})
    return ok({"status": r.status}, {"submit": "Submitted for approval", "approve": "Approved", "reject": "Returned for correction",
                                       "reopen": "Reopened for editing"}[body.action])


# ------------------------------------------------------------------ files
@router.post("/{table_id}/rows/{row_id}/files", status_code=201)
async def upload_file(table_id: str, row_id: str, request: Request, filename: str = Query(min_length=1, max_length=240),
                      column: str | None = Query(None, max_length=40), user=Depends(current_user), db=Depends(get_db, scope="function")):
    from app.services import evidence_files, evidence_rules, storage
    t, a = _open(db, user, table_id)
    r = _row(db, t, row_id)
    if r.deleted_at:
        raise HTTPException(409, "This row was deleted")
    _need(a, t, "edit", r)
    defn = _live_def(db, t)
    if column:
        col = next((c for c in R.active_columns(defn) if c["key"] == column), None)
        if not col or col["type"] != "attachment":
            raise HTTPException(422, "This column does not take attachments")
        today = performance.today(db, user)
        cols = {c["key"]: c for c in defn["columns"]}
        ctx = R.RowCtx({k: R.to_python(cols[k], v) for k, v in (r.data or {}).items() if k in cols}, r.status, r.project_id,
                       r.department_id, r.created_by, user.id, a.role_ids, a.relations(r.created_by), a.admin)
        st = R.cell_states(defn, ctx, cols, today, defn["settings"]["workflow"]).get(column, {})
        if st.get("ro"):
            raise HTTPException(403, "You cannot change this cell")
    elif "edit" not in _effective_rights(a, t, defn, r):
        raise HTTPException(409, "This row is locked")
    filename = PurePath(filename.replace("\\", "/")).name
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    rules = evidence_rules.for_upload(db, user.organization_id, extension, "kpa")
    upload = await evidence_files.Upload().receive(request.stream(), rules["max_bytes"])
    try:
        if not upload.size:
            raise HTTPException(422, "File is empty")
        if not evidence_files.detected_ok(extension, upload.head):
            raise HTTPException(422, "The file's content does not match its type (." + extension + "). Upload the original file.")
        storage.check_upload(db, user.organization_id, upload.size)
        scan_status = evidence_files.scan(upload.path)
        if scan_status == "infected":
            raise HTTPException(422, "This file failed the security (malware) scan and was not uploaded.")
        f = CustomTableFile(organization_id=t.organization_id, table_id=t.id, row_id=r.id, column_key=column, file_name=filename,
                            media_type=rules["mime"], size=upload.size, stored_bytes=upload.size, sha256=upload.sha.hexdigest(),
                            scan_status=scan_status, created_by=user.id)
        db.add(f)
        db.flush()
        f.storage_path = upload.keep(user.organization_id, f.id)
        db.flush()
    finally:
        upload.discard()
    if column:
        data = dict(r.data or {})
        data[column] = list(data.get(column) or []) + [f.id]
        r.data = data
        r.updated_by, r.updated_at = user.id, now()
    log(db, user, t, "file_attached", row_id=r.id, field=_header(defn, column) if column else "Row attachment", new={"file": filename, "size": f.size})
    return ok({"id": f.id, "name": filename, "size": f.size, "column_key": column}, "File attached")


def _file(db, user, file_id) -> tuple[CustomTableFile, CustomTable, Access, CustomTableRow]:
    f = db.get(CustomTableFile, file_id)
    if not f or f.organization_id != user.organization_id or f.removed_at:
        raise HTTPException(404, "File not found")
    t, a = _open(db, user, f.table_id)
    r = _row(db, t, f.row_id)
    if not a.admin and not a.can_see(r):
        raise HTTPException(403, "You do not have access to this file")
    return f, t, a, r


@router.get("/files/{file_id}/download")
def download_file(file_id: str, user=Depends(current_user), db=Depends(get_db, scope="function")):
    from app.services import evidence_files
    return evidence_files.response(_file(db, user, file_id)[0])


@router.get("/files/{file_id}/preview")
def preview_file(file_id: str, user=Depends(current_user), db=Depends(get_db, scope="function")):
    from app.services import evidence_files
    f = _file(db, user, file_id)[0]
    if f.media_type not in evidence_files.PREVIEWABLE:
        raise HTTPException(415, "This file type cannot be previewed. Download it instead.")
    return evidence_files.response(f, inline=True)


@router.post("/files/{file_id}/remove")
def remove_file(file_id: str, body: ReasonIn, user=Depends(current_user), db=Depends(get_db, scope="function")):
    """Detach a file (the stored file and its audit entry are kept)."""
    f, t, a, r = _file(db, user, file_id)
    _need(a, t, "edit", r)
    defn = _live_def(db, t)
    if "edit" not in _effective_rights(a, t, defn, r):
        raise HTTPException(409, "This row is locked")
    f.removed_at, f.removed_by = now(), user.id
    if f.column_key:
        data = dict(r.data or {})
        data[f.column_key] = [x for x in (data.get(f.column_key) or []) if x != f.id] or None
        r.data = data
    log(db, user, t, "file_removed", row_id=r.id, field=_header(defn, f.column_key) if f.column_key else "Row attachment",
        old={"file": f.file_name}, reason=body.reason)
    return ok(None, "File removed")


# ------------------------------------------------------------------ import / export
def _labels(db, org) -> dict:
    lk = lookups_for(db, org)
    return {kind: {x["id"]: x["label"] for x in items} for kind, items in lk.items()}


def display(col, v, labels, files=None) -> str:
    if R.blank(v):
        return ""
    t = col["type"]
    if t == "formula":
        t = {"number": "decimal", "currency": "currency", "percentage": "percentage", "date": "date", "text": "text", "yesno": "yesno"}[col["result_type"]]
    if t == "yesno":
        return "Yes" if v is True else "No" if v is False else str(v)
    if t == "date":
        d = R._parse_date(v)
        return d.strftime("%d-%m-%Y") if d else str(v)
    if t == "datetime":
        d = R._parse_dt(v)
        return d.strftime("%d-%m-%Y %H:%M") if d else str(v)
    if t in ("currency", "decimal"):
        places = col["precision"] if col["precision"] is not None else 2
        try:
            return f"{float(v):,.{places}f}"
        except (TypeError, ValueError):
            return str(v)
    if t == "percentage":
        try:
            return f"{float(v):g}%"
        except (TypeError, ValueError):
            return str(v)
    if t == "multiselect":
        return ", ".join(map(str, v)) if isinstance(v, list) else str(v)
    if t == "attachment":
        return f"{len(v)} file(s)" if isinstance(v, list) else ""
    if t in ("user", "project", "department"):
        return labels.get(t, {}).get(v, str(v))
    return str(v)


class ExportIn(Input):
    format: Literal["xlsx", "pdf"] = "xlsx"
    row_ids: list[str] | None = None
    columns: list[str] | None = None
    include_retired: bool = False


@router.post("/{table_id}/export")
def export(table_id: str, body: ExportIn, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    t, a = _open(db, user, table_id)
    if "export" not in a.table_rights():
        raise HTTPException(403, "You do not have the Export right on this table")
    defn = _live_def(db, t)
    today = performance.today(db, user)
    all_live = list(db.scalars(select(CustomTableRow).where(CustomTableRow.table_id == t.id, CustomTableRow.deleted_at.is_(None)).order_by(CustomTableRow.serial_no)))
    evaluated = dict(zip([r.id for r in all_live], _evaluate(db, user, a, t, defn, all_live, today)))
    visible = [r for r in all_live if a.admin or a.can_see(r)]
    if body.row_ids is not None:
        order = {rid: i for i, rid in enumerate(body.row_ids)}
        visible = sorted([r for r in visible if r.id in order], key=lambda r: order[r.id])
    cols = [c for c in defn["columns"] if (body.include_retired or not c.get("retired"))]
    if body.columns is not None:
        by_key = {c["key"]: c for c in cols}
        cols = [by_key[k] for k in body.columns if k in by_key]
    labels = _labels(db, user.organization_id)
    link_kinds = list(t.links or [])
    wf = defn["settings"]["workflow"]
    headers = ["Sl. No."] + [R.LINKS[k] for k in link_kinds] + [c["header"] + (" (retired)" if c.get("retired") else "") for c in cols] + (["Status"] if wf else [])
    lines = []
    for r in visible:
        e = evaluated[r.id]
        hidden = {k for k, s in e["cells"].items() if s["hidden"]}
        line = [str(r.serial_no)] + [labels.get(k, {}).get((r.links or {}).get(k), (r.links or {}).get(k) or "") for k in link_kinds]
        line += ["" if c["key"] in hidden else display(c, e["values"].get(c["key"]), labels) for c in cols]
        if wf:
            line.append(r.status)
        lines.append(line)
    totals = None
    if any(c["aggregate"] for c in cols):
        totals = ["Total"] + [""] * len(link_kinds)
        for c in cols:
            nums = []
            for r in visible:
                v = evaluated[r.id]["values"].get(c["key"])
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    nums.append(float(v))
            agg = c["aggregate"]
            if not agg:
                totals.append("")
            elif agg == "count":
                totals.append(str(sum(1 for r in visible if not R.blank(evaluated[r.id]["values"].get(c["key"])))))
            elif not nums:
                totals.append("")
            else:
                val = {"sum": sum(nums), "avg": sum(nums) / len(nums), "min": min(nums), "max": max(nums)}[agg]
                totals.append(display({**c, "type": "decimal" if c["type"] not in ("currency", "percentage") else c["type"]}, val, labels))
        if wf:
            totals.append("")
    log(db, user, t, "exported", new={"format": body.format, "rows": len(lines), "columns": len(cols)})
    audit(db, request, user, "custom_table.exported", t, new={"format": body.format, "rows": len(lines)})
    stamp = f"{t.code}_{today.isoformat()}"
    if body.format == "xlsx":
        content = _xlsx(t, defn, headers, lines, totals, cols, len(link_kinds))
        return Response(content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{stamp}.xlsx"'})
    content = _pdf(t, headers, lines, totals, user, today)
    return Response(content, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{stamp}.pdf"'})


def _xlsx(t, defn, headers, lines, totals, cols, nlinks) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = re.sub(r"[\[\]\*\?/\\:]", "", t.code)[:31] or "Table"
    ws.append([t.name])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append(headers)
    for cell in ws[2]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E79")
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    for line in lines:
        ws.append(line)
    if totals:
        ws.append(totals)
        for cell in ws[ws.max_row]:
            cell.font = Font(bold=True)
    for i, h in enumerate(headers, 1):
        ws.column_dimensions[get_column_letter(i)].width = min(max(len(h) + 2, 10), 45)
    ws.freeze_panes = "B3"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _pdf(t, headers, lines, totals, user, today) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, A3, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    size = landscape(A3 if len(headers) > 10 else A4)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=size, leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24,
                            title=t.name, author=user.full_name)
    styles = getSampleStyleSheet()
    cell = styles["BodyText"].clone("cell", fontSize=7, leading=9)
    head = styles["BodyText"].clone("head", fontSize=7, leading=9, textColor=colors.white, fontName="Helvetica-Bold")
    esc = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("₹", "Rs ")  # noqa: E731
    data = [[Paragraph(esc(h), head) for h in headers]] + [[Paragraph(esc(v), cell) for v in line] for line in lines]
    if totals:
        data.append([Paragraph("<b>" + esc(v) + "</b>", cell) for v in totals])
    width = size[0] - 48
    tbl = Table(data, repeatRows=1, colWidths=[width / len(headers)] * len(headers))
    tbl.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F4E79")), ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                             ("VALIGN", (0, 0), (-1, -1), "TOP"), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F3F6FA")])]))
    story = [Paragraph(esc(t.name), styles["Title"]),
             Paragraph(esc(f"{t.code} · {len(lines)} row(s) · exported by {user.full_name} on {today.strftime('%d-%m-%Y')}"), styles["Normal"]),
             Spacer(1, 8), tbl]
    doc.build(story)
    return buf.getvalue()


@router.post("/{table_id}/printed")
def printed(table_id: str, user=Depends(current_user), db=Depends(get_db, scope="function")):
    """Record a print in the audit trail (printing itself happens in the browser)."""
    t, a = _open(db, user, table_id)
    if "print" not in a.table_rights():
        raise HTTPException(403, "You do not have the Print right on this table")
    log(db, user, t, "printed")
    return ok(None, "Print recorded")


@router.get("/{table_id}/template")
def template(table_id: str, user=Depends(current_user), db=Depends(get_db, scope="function")):
    """Excel template for importing rows: one column per entry field, plus a help sheet."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    t, a = _open(db, user, table_id)
    defn = _live_def(db, t)
    cols = [c for c in R.active_columns(defn) if c["type"] not in ("formula", "attachment")]
    wb = Workbook()
    ws = wb.active
    ws.title = "Data"
    ws.append([R.LINKS[k] for k in (t.links or [])] + [c["header"] for c in cols])
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="DDEBF7")
    help_ws = wb.create_sheet("Help")
    help_ws.append(["Column", "Type", "Mandatory", "Allowed values / notes"])
    for k in t.links or []:
        help_ws.append([R.LINKS[k], "Link", "Yes" if (k == "project" and t.scope == "project") else "No", "Write the name exactly as in the master list"])
    for c in cols:
        notes = ", ".join(c["options"]) if c["options"] else ("dd-mm-yyyy or yyyy-mm-dd" if c["type"] in ("date", "datetime") else c["help"])
        help_ws.append([c["header"], R.TYPES[c["type"]], "Yes" if c["required"] else "No", notes])
    buf = io.BytesIO()
    wb.save(buf)
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{t.code}_template.xlsx"'})


def _cell_text(v):
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date().isoformat() if (v.hour, v.minute) == (0, 0) else v.isoformat(timespec="minutes")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, (int, float, bool)):
        return v
    s = str(v).strip()
    m = re.match(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})$", s)
    if m:
        return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    return s


@router.post("/{table_id}/import")
async def import_rows(table_id: str, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    """Read an Excel file (first sheet, header row 1) into rows for checking; nothing is saved here.
    The page then sends the rows to /rows/bulk with commit=true."""
    from openpyxl import load_workbook
    t, a = _open(db, user, table_id)
    _need(a, t, "add")
    defn = _live_def(db, t)
    body = await request.body()
    if len(body) > 20 * 1024 * 1024:
        raise HTTPException(413, "The Excel file is larger than 20 MB")
    if not body.startswith(b"PK"):
        raise HTTPException(422, "Upload an Excel workbook (.xlsx)")
    try:
        wb = load_workbook(io.BytesIO(body), read_only=True, data_only=True)
    except Exception:
        raise HTTPException(422, "The Excel file could not be read")
    ws = wb.worksheets[0]
    it = ws.iter_rows(values_only=True)
    header = next(it, None) or []
    cols = {c["header"].strip().lower(): c for c in R.active_columns(defn) if c["type"] not in ("formula", "attachment")}
    link_by_label = {R.LINKS[k].lower(): k for k in (t.links or [])}
    mapping, unknown = {}, []
    for i, h in enumerate(header):
        name = str(h or "").strip().lower()
        if not name:
            continue
        if name in cols:
            mapping[i] = ("col", cols[name]["key"])
        elif name in link_by_label:
            mapping[i] = ("link", link_by_label[name])
        else:
            unknown.append(str(h))
    labels = _labels(db, user.organization_id)
    reverse = {kind: {str(v).strip().lower(): k for k, v in m.items()} for kind, m in labels.items()}
    col_by_key = {c["key"]: c for c in cols.values()}
    rows = []
    for values in it:
        if values is None or all(v in (None, "") for v in values):
            continue
        data, links = {}, {}
        for i, (kind, key) in mapping.items():
            v = _cell_text(values[i] if i < len(values) else None)
            if v in (None, ""):
                continue
            if kind == "link":
                links[key] = v if key == "vendor" else reverse.get(key, {}).get(str(v).lower(), v)
            else:
                c = col_by_key[key]
                if c["type"] in ("user", "project", "department"):
                    v = reverse.get(c["type"], {}).get(str(v).lower(), v)
                data[key] = v
        rows.append({"data": data, "links": links})
        if len(rows) > MAX_BULK_ROWS:
            raise HTTPException(422, f"At most {MAX_BULK_ROWS} rows can be imported at once")
    if not mapping:
        raise HTTPException(422, "No column headers in row 1 match this table. Download the template")
    return ok({"rows": rows, "unknown_headers": unknown, "matched": len(mapping)})


# ------------------------------------------------------------------ alerts for dashboards
@router.get("/alerts/summary")
def alerts_summary(user=Depends(current_user), db=Depends(get_db, scope="function")):
    """Exception / delay alerts and pending approvals across the published tables this user can open."""
    out = []
    names = _names(db, user.organization_id)
    for t in db.scalars(select(CustomTable).where(CustomTable.organization_id == user.organization_id, CustomTable.status == "Published")):
        a = Access(db, user, t)
        if not a.can_open():
            continue
        defn = _published_def(db, t)
        if not defn:
            continue
        today = performance.today(db, user)
        live = list(db.scalars(select(CustomTableRow).where(CustomTableRow.table_id == t.id, CustomTableRow.deleted_at.is_(None)).order_by(CustomTableRow.serial_no)))
        ev = _evaluate(db, user, a, t, defn, live, today)
        visible = [(r, e) for r, e in zip(live, ev) if a.admin or a.can_see(r)]
        alerts = [{"id": al["id"], "name": al["name"], "level": al["level"], "message": al["message"],
                   "count": sum(1 for _, e in visible if al["id"] in e["alerts"])} for al in defn["alerts"]]
        pending = sum(1 for r, _ in visible if "approve" in _effective_rights(a, t, defn, r))
        if any(x["count"] for x in alerts) or pending:
            out.append({**table_json(db, t, a, names), "alerts": [x for x in alerts if x["count"]], "pending_approval": pending})
    return ok(out)
