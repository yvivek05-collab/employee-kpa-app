"""Safety and Project PPM modules (suite modules on the company Home; 2026-11-19).

Both modules keep project-wise registers whose kinds, fields and workflows are defined in
app/services/registers.py. Only projects released to Project Monitoring (Stage-II approval date and
cost, LOA date and contract effective date saved by Project MM) can be chosen.

Access
* Company administrators / Super Admin: everything (and they allocate the module to roles in
  Administration → Module Access, or tick rights per role on the module's Admin page).
* Other users: the rights of their roles, <prefix>.reg.view / create / edit / approve / all / archive.
  "all" sees every record; everyone else sees records of projects assigned to them and records they
  created or own.
* Records are never deleted (archive / restore); every change goes to the append-only history and the
  company audit log."""
from __future__ import annotations

import io
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy import select, func, or_
from app.api.v1.auth import ok
from app.core.permissions import current_user, scopes
from app.db.session import get_db
from app.models import (
    Organization, Permission, PmProject, PpmHistory, PpmRecord, Project, ProjectAssignment, Role, RolePermission,
    SafetyHistory, SafetyRecord, User,
)
from app.schemas.foundation import Input
from app.services import performance
from app.services import registers as REG
from app.services.audit import record as audit

now = lambda: datetime.now(timezone.utc)  # noqa: E731
MODELS = {"safety": (SafetyRecord, SafetyHistory), "ppm": (PpmRecord, PpmHistory)}


class RegAccess:
    def __init__(self, db, user, mod: str):
        self.mod, self.spec = mod, REG.MODULES[mod]
        self.prefix = self.spec["prefix"]
        self.user, self.id, self.name, self.org = user, user.id, user.full_name, user.organization_id
        self.admin = bool(user.is_super_admin) or "organization" in scopes(user, "admin.users")
        own = {p.permission.code for g in user.grants for p in g.role.permissions if p.permission.code.startswith(self.prefix + ".reg.")}
        self.codes = set(REG.codes(self.prefix)) if self.admin else own
        self.today = performance.today(db, user)
        mine: set[str] = set()
        if user.employee_id:
            mine |= set(db.scalars(select(Project.id).where(Project.organization_id == self.org, or_(
                Project.manager_id == user.employee_id, Project.head_id == user.employee_id, Project.spoc_id == user.employee_id))))
            mine |= set(db.scalars(select(ProjectAssignment.project_id).where(
                ProjectAssignment.organization_id == self.org, ProjectAssignment.employee_id == user.employee_id,
                ProjectAssignment.status == "Active")))
        self.mine = mine

    def has(self, action: str) -> bool:
        return self.admin or f"{self.prefix}.reg.{action}" in self.codes

    @property
    def all(self) -> bool:
        return self.has("all")

    def visible(self, model):
        base = model.organization_id == self.org
        if self.all:
            return base
        return base & or_(model.created_by == self.id, model.owner_id == self.id, model.project_id.in_(self.mine or {""}))

    def can_edit(self, r) -> bool:
        if r.status != "Active" or not self.has("edit"):
            return False
        kind = self.spec["kinds"][r.kind]
        if r.state in kind["closed"] and not self.has("approve"):
            return False
        return self.all or r.created_by == self.id or r.owner_id == self.id or r.project_id in self.mine


def access_for(mod: str):
    def dep(user=Depends(current_user), db=Depends(get_db, scope="function")) -> RegAccess:
        org = db.get(Organization, user.organization_id)
        key = REG.MODULES[mod]["key"]
        if org and (org.modules or {}).get(key, True) is False and not user.is_super_admin:
            raise HTTPException(403, f"The {REG.MODULES[mod]['label']} module is not enabled for your company")
        a = RegAccess(db, user, mod)
        if not a.codes:
            raise HTTPException(403, f"The {REG.MODULES[mod]['label']} module has not been allocated to you. Ask Admin for access.")
        return a
    return dep


# ------------------------------------------------------------------ helpers
def released_projects(db, a: RegAccess) -> list[dict]:
    """Projects released to Project Monitoring (contract effective date saved; below 30 Cr also selected by Admin)."""
    from app.api.v1.monitoring import materialize, approval_map, monitor_missing, display_no
    materialize(db, a.org, a.today)
    rows = db.execute(select(Project, PmProject).join(PmProject, PmProject.project_id == Project.id)
                      .where(Project.organization_id == a.org, Project.is_active.is_(True), PmProject.dropped.is_(False))
                      .order_by(PmProject.project_no)).all()
    vals = approval_map(db, [p.id for p, _ in rows])
    return [{"id": p.id, "code": display_no(p, m), "reg_no": m.project_no, "name": p.name, "mine": p.id in a.mine}
            for p, m in rows if not monitor_missing(db, p, m, vals.get(p.id, {}))]


def users_of(db, org) -> list[dict]:
    return [{"id": u.id, "name": u.full_name} for u in db.scalars(select(User).where(
        User.organization_id == org, User.is_active.is_(True), User.is_super_admin.is_(False)).order_by(User.full_name))]


def kind_spec(a: RegAccess, kind: str) -> dict:
    k = a.spec["kinds"].get(kind)
    if not k:
        raise HTTPException(422, "Unknown register")
    return k


def clean_values(db, a: RegAccess, kind: dict, values: dict[str, Any]) -> dict:
    out: dict[str, Any] = {}
    errors = []
    users = None
    for fd in kind["fields"]:
        key, typ, label = fd["key"], fd["type"], fd["label"]
        v = values.get(key)
        if isinstance(v, str):
            v = v.strip()
        if v in (None, ""):
            if fd["required"] and not (key == "title" and kind.get("path") == "manhours"):
                errors.append(f"{label} is required")
            out[key] = None
            continue
        try:
            if typ in ("number", "money"):
                n = Decimal(str(v))
                if n < 0:
                    raise ValueError
                out[key] = float(n)
            elif typ == "date":
                out[key] = date.fromisoformat(str(v)[:10])
            elif typ == "select":
                if v not in fd["options"]:
                    raise ValueError
                out[key] = v
            elif typ == "user":
                users = users or {u["id"] for u in users_of(db, a.org)}
                if v not in users:
                    raise ValueError
                out[key] = v
            else:
                limit = 300 if typ == "text" else 8000
                if len(str(v)) > limit:
                    errors.append(f"{label}: at most {limit} characters")
                out[key] = str(v)
        except (ValueError, InvalidOperation):
            errors.append(f"{label}: invalid value")
    if out.get("event_date") and out["event_date"] > a.today and kind["ref"] in ("INC", "OBS", "MH", "TRN", "SR"):
        errors.append("The date cannot be in the future")
    for start, end, label in (("event_date", "valid_to", "Valid to"), ("event_date", "to_date", "To")):
        if out.get(start) and out.get(end) and out[end] < out[start]:
            errors.append(f"{label} cannot be before the start date")
    if errors:
        raise HTTPException(422, "; ".join(errors))
    if kind["ref"] == "MH" and not out.get("title"):
        out["title"] = "Man-hours " + out["event_date"].strftime("%b %Y")
    return out


def to_json(v):
    return v.isoformat() if isinstance(v, date) else v


def apply_values(r, cleaned: dict) -> dict:
    """Write cleaned values to the record; return {field: [old, new]} for what changed."""
    changes = {}
    data = dict(r.data or {})
    for key, v in cleaned.items():
        old = getattr(r, key) if key in REG.COMMON else data.get(key)
        if to_json(old) != to_json(v):
            changes[key] = [to_json(old), to_json(v)]
        if key in REG.COMMON:
            setattr(r, key, v if v is not None or key in ("owner_id", "due_date") else getattr(r, key))
        else:
            data[key] = to_json(v)
    r.data = data
    return changes


def row_json(a: RegAccess, r, names: dict, projects: dict) -> dict:
    kind = a.spec["kinds"][r.kind]
    d = {"id": r.id, "kind": r.kind, "ref_no": r.ref_no, "project_id": r.project_id, "project": projects.get(r.project_id, ""),
         "title": r.title, "event_date": to_json(r.event_date), "owner_id": r.owner_id, "owner": names.get(r.owner_id),
         "due_date": to_json(r.due_date), "closed_on": to_json(r.closed_on), "state": r.state, "status": r.status,
         "archive_reason": r.archive_reason, "data": r.data or {}, "version": r.version,
         "created_by": names.get(r.created_by), "created_at": r.created_at.isoformat() if r.created_at else None,
         "updated_by": names.get(r.updated_by), "updated_at": r.updated_at.isoformat() if r.updated_at else None,
         "overdue": bool(r.status == "Active" and r.due_date and r.due_date < a.today and r.state not in kind["closed"]),
         "can_edit": a.can_edit(r), "can_archive": a.has("archive")}
    d["moves"] = [{"to": to, "right": right} for fr, to, right in kind["moves"]
                  if fr == r.state and r.status == "Active" and (a.has("approve") if right == "approve" else a.can_edit(r))]
    if r.kind == "risk":
        d["data"] = {**d["data"], "rating": REG.risk_rating(d["data"].get("probability"), d["data"].get("impact"))[1]}
    return d


def project_labels(db, org) -> dict:
    from app.api.v1.monitoring import display_no
    return {p.id: f"{display_no(p, m)} · {p.name}" for p, m in db.execute(
        select(Project, PmProject).join(PmProject, PmProject.project_id == Project.id).where(Project.organization_id == org)).all()}


def user_names(db, org) -> dict:
    return {u.id: u.full_name for u in db.scalars(select(User).where(User.organization_id == org))}


class CreateIn(Input):
    kind: str
    project_id: str
    values: dict[str, Any]


class UpdateIn(Input):
    values: dict[str, Any]
    version: int


class MoveIn(Input):
    to: str = Field(min_length=1, max_length=30)
    remark: str = Field(default="", max_length=2000)


class ReasonIn(Input):
    reason: str = Field(min_length=3, max_length=2000)


class CodesIn(Input):
    codes: list[str]


# ------------------------------------------------------------------ router factory
def build(mod: str) -> APIRouter:
    spec = REG.MODULES[mod]
    Model, History = MODELS[mod]
    router = APIRouter(prefix=f"/{spec['prefix']}", tags=[spec["label"]])
    acc = access_for(mod)

    def own(db, a: RegAccess, rid) -> Any:
        r = db.scalar(select(Model).where(Model.id == rid, a.visible(Model)))
        if not r:
            raise HTTPException(404, "Record not found")
        return r

    def hist(db, a, r, action, changes=None, remark=""):
        db.add(History(record_id=r.id, by_id=a.id, by_name=a.name, action=action, changes=changes or {}, remark=remark))

    @router.get("/me")
    def me(a: RegAccess = Depends(acc), db=Depends(get_db, scope="function")):
        kinds = [{"key": k, **{x: v[x] for x in ("label", "single", "ref", "path", "fields", "states", "closed")}}
                 for k, v in spec["kinds"].items()]
        return ok({"module": spec["label"], "admin": a.admin, "codes": sorted(a.codes), "all": a.all,
                   "can": {x: a.has(x) for x in REG.ACTIONS}, "kinds": kinds, "projects": released_projects(db, a),
                   "users": users_of(db, a.org), "today": a.today.isoformat()})

    @router.get("/records")
    def records(kind: str, project_id: str | None = None, state: str | None = None, archived: bool = False,
                a: RegAccess = Depends(acc), db=Depends(get_db, scope="function")):
        kind_spec(a, kind)
        q = select(Model).where(a.visible(Model), Model.kind == kind, Model.status == ("Archived" if archived else "Active"))
        if project_id:
            q = q.where(Model.project_id == project_id)
        if state:
            q = q.where(Model.state == state)
        names, projects = user_names(db, a.org), project_labels(db, a.org)
        rows = [row_json(a, r, names, projects) for r in db.scalars(q.order_by(Model.event_date.desc(), Model.seq.desc()))]
        return ok({"rows": rows})

    @router.get("/records/{rid}")
    def detail(rid: str, a: RegAccess = Depends(acc), db=Depends(get_db, scope="function")):
        r = own(db, a, rid)
        out = row_json(a, r, user_names(db, a.org), project_labels(db, a.org))
        out["history"] = [{"at": h.at.isoformat() if h.at else None, "by": h.by_name, "action": h.action, "changes": h.changes,
                           "remark": h.remark} for h in db.scalars(select(History).where(History.record_id == r.id).order_by(History.at.desc()))]
        return ok(out)

    @router.post("/records", status_code=201)
    def create(body: CreateIn, request: Request, a: RegAccess = Depends(acc), db=Depends(get_db, scope="function")):
        if not a.has("create"):
            raise HTTPException(403, "Your role cannot add records here")
        kind = kind_spec(a, body.kind)
        if body.project_id not in {p["id"] for p in released_projects(db, a)}:
            raise HTTPException(422, "Choose a project released to Project Monitoring (Stage-II, LOA and contract details entered by Project MM)")
        performance.lock(db, a.user)
        cleaned = clean_values(db, a, kind, body.values)
        if kind["ref"] == "MH":  # one man-hours entry per project and month
            d = cleaned["event_date"]
            dup = db.scalar(select(Model.id).where(Model.organization_id == a.org, Model.kind == body.kind, Model.project_id == body.project_id,
                                                   Model.status == "Active", func.extract("year", Model.event_date) == d.year,
                                                   func.extract("month", Model.event_date) == d.month).limit(1))
            if dup:
                raise HTTPException(409, f"Man-hours for {d:%b %Y} are already recorded for this project – edit that entry")
        seq = (db.scalar(select(func.max(Model.seq)).where(Model.organization_id == a.org, Model.kind == body.kind)) or 0) + 1
        r = Model(organization_id=a.org, project_id=body.project_id, kind=body.kind, seq=seq, ref_no=f"{kind['ref']}-{seq:04d}",
                  title="", event_date=cleaned["event_date"], state=kind["states"][0], data={}, status="Active",
                  created_by=a.id, updated_by=a.id, created_at=now(), updated_at=now(), version=1)
        apply_values(r, cleaned)
        db.add(r)
        db.flush()
        hist(db, a, r, "Created")
        audit(db, request, a.user, f"{spec['prefix']}.record_created", r, new={"ref": r.ref_no, "kind": body.kind, "project": body.project_id})
        return ok(row_json(a, r, user_names(db, a.org), project_labels(db, a.org)), f"{kind['single']} {r.ref_no} saved")

    @router.put("/records/{rid}")
    def update(rid: str, body: UpdateIn, request: Request, a: RegAccess = Depends(acc), db=Depends(get_db, scope="function")):
        r = own(db, a, rid)
        if not a.can_edit(r):
            raise HTTPException(403, "You cannot edit this record")
        if body.version != r.version:
            raise HTTPException(409, "This record changed meanwhile. Refresh and try again")
        kind = kind_spec(a, r.kind)
        changes = apply_values(r, clean_values(db, a, kind, body.values))
        if not changes:
            return ok(row_json(a, r, user_names(db, a.org), project_labels(db, a.org)), "No changes")
        r.version += 1
        r.updated_by, r.updated_at = a.id, now()
        db.flush()
        hist(db, a, r, "Updated", changes)
        audit(db, request, a.user, f"{spec['prefix']}.record_updated", r, old={k: v[0] for k, v in changes.items()}, new={k: v[1] for k, v in changes.items()})
        return ok(row_json(a, r, user_names(db, a.org), project_labels(db, a.org)), f"{r.ref_no} updated")

    @router.post("/records/{rid}/move")
    def move(rid: str, body: MoveIn, request: Request, a: RegAccess = Depends(acc), db=Depends(get_db, scope="function")):
        r = own(db, a, rid)
        kind = kind_spec(a, r.kind)
        if r.status != "Active":
            raise HTTPException(400, "Restore the record first")
        rule = next((m for m in kind["moves"] if m[0] == r.state and m[1] == body.to), None)
        if not rule:
            raise HTTPException(422, f"Cannot move from {r.state} to {body.to}")
        if not (a.has("approve") if rule[2] == "approve" else a.can_edit(r)):
            raise HTTPException(403, "Your role cannot make this change")
        labels = {f["key"]: f["label"] for f in kind["fields"]}
        need = [labels.get(k, k) for k in kind.get("close_needs", {}).get(body.to, [])
                if (getattr(r, k) if k in REG.COMMON else (r.data or {}).get(k)) in (None, "")]
        if need:
            raise HTTPException(422, f"Enter {', '.join(need)} before marking it {body.to}")
        old = r.state
        r.state = body.to
        r.closed_on = a.today if body.to in kind["closed"] else None
        r.version += 1
        r.updated_by, r.updated_at = a.id, now()
        db.flush()
        hist(db, a, r, f"{old} → {body.to}", {"state": [old, body.to]}, body.remark.strip())
        audit(db, request, a.user, f"{spec['prefix']}.record_moved", r, old={"state": old}, new={"state": body.to, "remark": body.remark.strip()})
        return ok(row_json(a, r, user_names(db, a.org), project_labels(db, a.org)), f"{r.ref_no}: {body.to}")

    @router.post("/records/{rid}/archive")
    def archive(rid: str, body: ReasonIn, request: Request, a: RegAccess = Depends(acc), db=Depends(get_db, scope="function")):
        r = own(db, a, rid)
        if not a.has("archive"):
            raise HTTPException(403, "Your role cannot archive records")
        r.status, r.archive_reason, r.version, r.updated_by, r.updated_at = "Archived", body.reason.strip(), r.version + 1, a.id, now()
        db.flush()
        hist(db, a, r, "Archived", remark=body.reason.strip())
        audit(db, request, a.user, f"{spec['prefix']}.record_archived", r, new={"reason": body.reason.strip()})
        return ok({"id": r.id}, f"{r.ref_no} archived")

    @router.post("/records/{rid}/restore")
    def restore(rid: str, body: ReasonIn, request: Request, a: RegAccess = Depends(acc), db=Depends(get_db, scope="function")):
        r = own(db, a, rid)
        if not a.has("archive"):
            raise HTTPException(403, "Your role cannot restore records")
        r.status, r.archive_reason, r.version, r.updated_by, r.updated_at = "Active", None, r.version + 1, a.id, now()
        db.flush()
        hist(db, a, r, "Restored", remark=body.reason.strip())
        audit(db, request, a.user, f"{spec['prefix']}.record_restored", r, new={"reason": body.reason.strip()})
        return ok({"id": r.id}, f"{r.ref_no} restored")

    @router.get("/dashboard")
    def dashboard(project_id: str | None = None, a: RegAccess = Depends(acc), db=Depends(get_db, scope="function")):
        q = select(Model).where(a.visible(Model), Model.status == "Active")
        if project_id:
            q = q.where(Model.project_id == project_id)
        rows = list(db.scalars(q))
        kinds = {}
        for k, ks in spec["kinds"].items():
            mine = [r for r in rows if r.kind == k]
            kinds[k] = {"label": ks["label"], "total": len(mine), "open": sum(1 for r in mine if r.state not in ks["closed"] and len(ks["states"]) > 1),
                        "overdue": sum(1 for r in mine if r.due_date and r.due_date < a.today and r.state not in ks["closed"]),
                        "states": {s: sum(1 for r in mine if r.state == s) for s in ks["states"]}}
        out: dict[str, Any] = {"kinds": kinds}
        fy0 = date(a.today.year if a.today.month >= 4 else a.today.year - 1, 4, 1)
        if mod == "safety":
            inc = [r for r in rows if r.kind == "incident"]
            mh = sum(float((r.data or {}).get("man_hours") or 0) for r in rows if r.kind == "manhours")
            mh_fy = sum(float((r.data or {}).get("man_hours") or 0) for r in rows if r.kind == "manhours" and r.event_date >= fy0)
            lti = [r for r in inc if (r.data or {}).get("incident_type") in REG.LTI]
            lti_fy = [r for r in lti if r.event_date >= fy0]
            rec_fy = [r for r in inc if (r.data or {}).get("incident_type") in REG.RECORDABLE and r.event_date >= fy0]
            last = max((r.event_date for r in lti), default=None)
            by_type = {t: sum(1 for r in inc if (r.data or {}).get("incident_type") == t and r.event_date >= fy0) for t in REG.INCIDENT_TYPES}
            out["safety"] = {"man_hours": mh, "man_hours_fy": mh_fy, "lti_fy": len(lti_fy), "recordable_fy": len(rec_fy),
                             "ltifr": round(len(lti_fy) * 1_000_000 / mh_fy, 2) if mh_fy else None,
                             "trir": round(len(rec_fy) * 200_000 / mh_fy, 2) if mh_fy else None,
                             "days_since_lti": (a.today - last).days if last else None, "last_lti": to_json(last),
                             "incidents_by_type": by_type,
                             "training_participants_fy": sum(int(float((r.data or {}).get("participants") or 0)) for r in rows if r.kind == "training" and r.event_date >= fy0),
                             "fy_start": fy0.isoformat()}
        else:
            latest: dict[str, Any] = {}
            for r in sorted((r for r in rows if r.kind == "status"), key=lambda r: (r.event_date, r.seq)):
                latest[r.project_id] = r
            labels = project_labels(db, a.org)
            out["ppm"] = {
                "health": [{"project_id": pid, "project": labels.get(pid, ""), "date": to_json(r.event_date), "overall": (r.data or {}).get("overall"),
                            "schedule": (r.data or {}).get("schedule_rag"), "cost": (r.data or {}).get("cost_rag"),
                            "progress": (r.data or {}).get("progress")} for pid, r in latest.items()],
                "high_risks": sum(1 for r in rows if r.kind == "risk" and r.state != "Closed"
                                  and REG.risk_rating((r.data or {}).get("probability"), (r.data or {}).get("impact"))[1] == "High"),
                "milestones_due_30": sum(1 for r in rows if r.kind == "milestone" and r.state in ("Planned", "In Progress")
                                         and 0 <= (date.fromisoformat((r.data or {}).get("forecast_date") or r.event_date.isoformat()) - a.today).days <= 30),
                "budget": {x: round(sum(float((r.data or {}).get(x) or 0) for r in rows if r.kind == "budget"), 2) for x in ("approved", "committed", "actual")},
            }
        return ok(out)

    @router.get("/export")
    def export(kind: str, project_id: str | None = None, a: RegAccess = Depends(acc), db=Depends(get_db, scope="function")):
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        ks = kind_spec(a, kind)
        q = select(Model).where(a.visible(Model), Model.kind == kind)
        if project_id:
            q = q.where(Model.project_id == project_id)
        names, projects = user_names(db, a.org), project_labels(db, a.org)
        wb = Workbook()
        ws = wb.active
        ws.title = ks["label"][:30]
        heads = ["Ref No.", "Project", *[f["label"] for f in ks["fields"]], "State", "Record status", "Created by", "Updated"]
        ws.append(heads)
        for c in ws[1]:
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0F2A4A")
        for r in db.scalars(q.order_by(Model.seq)):
            vals = []
            for f in ks["fields"]:
                v = getattr(r, f["key"]) if f["key"] in REG.COMMON else (r.data or {}).get(f["key"])
                vals.append(names.get(v, v) if f["type"] == "user" else to_json(v))
            ws.append([r.ref_no, projects.get(r.project_id, ""), *vals, r.state, r.status, names.get(r.created_by, ""),
                       r.updated_at.strftime("%d-%m-%Y %H:%M") if r.updated_at else ""])
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = min(45, max(12, *(len(str(c.value or "")) for c in col)))
        buf = io.BytesIO()
        wb.save(buf)
        name = f"{spec['label'].replace(' ', '_')}_{ks['label'].replace(' ', '_').replace('&', 'and')}_{a.today:%Y%m%d}.xlsx"
        return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    # ---------------- module admin: role rights
    @router.get("/permissions")
    def permissions(a: RegAccess = Depends(acc), db=Depends(get_db, scope="function")):
        if not a.admin:
            raise HTTPException(403, "Only a company administrator can manage module access")
        roles = [{"id": r.id, "name": r.name, "codes": sorted(p.permission.code for p in r.permissions if p.permission.code.startswith(a.prefix + ".reg."))}
                 for r in db.scalars(select(Role).where(Role.organization_id == a.org).order_by(Role.name))]
        return ok({"codes": REG.codes(a.prefix), "templates": REG.templates(a.prefix), "roles": roles})

    @router.put("/permissions/{role_id}")
    def set_permissions(role_id: str, body: CodesIn, request: Request, a: RegAccess = Depends(acc), db=Depends(get_db, scope="function")):
        if not a.admin:
            raise HTTPException(403, "Only a company administrator can manage module access")
        role = db.get(Role, role_id)
        if not role or role.organization_id != a.org:
            raise HTTPException(404, "Role not found")
        allowed = set(REG.codes(a.prefix))
        wanted = set(body.codes)
        if wanted - allowed:
            raise HTTPException(422, "Unknown permission")
        perms = {p.code: p for p in db.scalars(select(Permission).where(Permission.code.in_(allowed)))}
        for c in wanted - set(perms):
            perms[c] = Permission(code=c)
            db.add(perms[c])
        db.flush()
        current = {p.permission.code: p for p in role.permissions if p.permission.code in allowed}
        for c, link in current.items():
            if c not in wanted:
                db.delete(link)
        for c in wanted - set(current):
            db.add(RolePermission(role_id=role.id, permission_id=perms[c].id))
        db.flush()
        audit(db, request, a.user, f"{a.prefix}.permissions_saved", role, old={"codes": sorted(current)}, new={"codes": sorted(wanted)})
        return ok({"id": role.id, "codes": sorted(wanted)}, f"{spec['label']} access saved for {role.name}")

    return router


safety_router = build("safety")
ppm_router = build("ppm")
