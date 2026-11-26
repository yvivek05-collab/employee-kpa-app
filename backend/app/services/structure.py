from datetime import date
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select, func
from app.models import (
    Organization,
    Employee,
    OrganizationNode,
    OrganizationLevelType,
    StructureVersion,
    NodeVersion,
    Position,
    PositionAssignment,
    ReportingRelationship,
    StructureChange,
)
from app.services.foundation import scoped, version_check
from app.services.projects import active_employee, overlaps
from app.repositories.foundation import serialize
from app.core.permissions import scopes, employee_filter
from app.db.base import utcnow
from app.services.audit import record

MODELS = {
    "nodes": NodeVersion,
    "positions": Position,
    "assignments": PositionAssignment,
    "reporting": ReportingRelationship,
}


def version(db, user, key, edit=False, expected=None):
    row = scoped(db, StructureVersion, key, user)
    from app.models.hierarchy import DeletedStructure
    if db.get(DeletedStructure, key):
        raise HTTPException(404, "Structure not found")
    if edit:
        db.refresh(row, with_for_update=True)
        version_check(row, expected)
        if row.status != "Draft":
            raise HTTPException(
                409, "Only draft structures can be edited. Create a new version first"
            )
    elif row.status not in visible_statuses(user):
        raise HTTPException(404, "Structure not found")
    return row


def is_structure_admin(user):
    """Organisation Structure creation / editing (2026-11-19): Admin (company administrators and the
    existing organisation-wide administrators) plus the employees Admin nominated as Structure Editors."""
    if getattr(user, "is_super_admin", False) or "organization" in scopes(user, "performance.manage") \
            or "organization" in scopes(user, "admin.users"):
        return True
    return is_nominated_editor(user)


def is_nominated_editor(user) -> bool:
    cached = getattr(user, "_structure_editor", None)
    if cached is not None:
        return cached
    from sqlalchemy.orm import object_session
    from app.models import StructureEditor
    db = object_session(user)
    result = bool(user.employee_id and db is not None and db.scalar(select(StructureEditor.id).where(
        StructureEditor.organization_id == user.organization_id, StructureEditor.employee_id == user.employee_id,
        StructureEditor.is_active.is_(True)).limit(1)))
    try:
        user._structure_editor = result
    except AttributeError:
        pass
    return result


def editor(user):
    """FastAPI-style guard used by the Organisation Structure endpoints."""
    if not is_structure_admin(user):
        raise HTTPException(403, "Organisation Structure can be edited only by Admin and the employees Admin nominated")
    return user


def is_structure_approver(db, user):
    """Structure approval authority: every Department Head by default, plus the alternate
    Structure Approvers a Company Admin / Super Admin assigned (Organisation Structure →
    Structure Approvers). No role is needed for it."""
    cached = getattr(user, "_structure_approver", None)
    if cached is not None:
        return cached
    result = False
    if user.employee_id and db is not None:
        from app.models import StructureApprover
        from app.core.permissions import derived_scopes
        result = "department" in derived_scopes(user) or bool(db.scalar(select(StructureApprover.id).where(
            StructureApprover.organization_id == user.organization_id, StructureApprover.employee_id == user.employee_id,
            StructureApprover.is_active.is_(True)).limit(1)))
    try:
        user._structure_approver = result
    except AttributeError:
        pass
    return result


def can_approve(user):
    """Department Heads and alternate Structure Approvers approve or return versions;
    administrators always can (override)."""
    from sqlalchemy.orm import object_session
    return is_structure_admin(user) or bool(scopes(user, "structure.approve")) or is_structure_approver(object_session(user), user)


def visible_statuses(user):
    if is_structure_admin(user):
        return ("Draft", "Pending Approval", "Approved", "Published", "Archived")
    if can_approve(user):
        return ("Pending Approval", "Approved", "Published", "Archived")
    return ("Published", "Archived")


def rows(db, model, key):
    return list(db.scalars(select(model).where(model.structure_id == key)))


def child(db, model, key, structure_id):
    row = db.get(model, key)
    if not row or row.structure_id != structure_id:
        raise HTTPException(422, "Reference must belong to this structure version")
    return row


def event(db, request, user, structure, action, reason, snapshot):
    db.add(
        StructureChange(
            structure_id=structure.id,
            action=action,
            reason=reason,
            actor_id=user.id,
            snapshot=snapshot,
        )
    )
    record(
        db,
        request,
        user,
        "structure." + action,
        structure,
        new={"reason": reason, "data": snapshot},
    )


def create(db, request, user, data):
    db.scalar(
        select(Organization)
        .where(Organization.id == user.organization_id)
        .with_for_update()
    )
    source = version(db, user, data.source_id) if data.source_id else None
    number = (
        db.scalar(
            select(func.max(StructureVersion.number)).where(
                StructureVersion.organization_id == user.organization_id
            )
        )
        or 0
    ) + 1
    result = StructureVersion(
        organization_id=user.organization_id,
        number=number,
        effective_from=data.effective_from,
        reason=data.reason,
        approval_required=data.approval_required,
        created_by=user.id,
        updated_by=user.id,
    )
    db.add(result)
    db.flush()
    if source:
        maps = {}
        for kind, model in MODELS.items():
            old = rows(db, model, source.id)
            maps[kind] = {r.id: str(uuid4()) for r in old}
            delayed = []
            for r in old:
                values = {c.name: getattr(r, c.name) for c in model.__table__.columns}
                values.update(id=maps[kind][r.id], structure_id=result.id)
                for field, target in [
                    ("node_id", "nodes"),
                    ("position_id", "positions"),
                ]:
                    if field in values:
                        values[field] = maps[target][values[field]]
                self_field = (
                    "parent_id"
                    if kind == "nodes"
                    else "reports_to_id" if kind == "positions" else None
                )
                target = values.get(self_field) if self_field else None
                if self_field:
                    values[self_field] = None
                new = model(**values)
                db.add(new)
                if target:
                    delayed.append((new, self_field, maps[kind][target]))
            db.flush()
            for new, field, target in delayed:
                setattr(new, field, target)
            db.flush()
        from app.services.hierarchy import clone
        clone(db, source.id, result.id, maps.get('nodes', {}))
    if data.head_employee_id:
        from app.services import hierarchy
        from app.schemas.hierarchy import HierarchyInput, PersonInput
        from app.models import Employee, OrganizationNode
        head = db.get(Employee, data.head_employee_id)
        if not head or head.organization_id != user.organization_id or head.deleted_at:
            raise HTTPException(422, 'Select the head from Employee Master')
        current = hierarchy.snapshot(db, user, result.id)['people']
        people = [PersonInput(**{k:v for k,v in row.items() if k in PersonInput.model_fields}) for row in current]
        by_id = {p.employee_id:p for p in people}
        if head.id not in by_id:
            designation = db.get(OrganizationNode, head.designation_id) if head.designation_id else None
            people.append(PersonInput(employee_id=head.id,position=designation.name if designation else 'Head',department_id=head.department_id,designation_id=head.designation_id))
            for person in people:
                if person.employee_id != head.id and not person.manager_id:
                    person.manager_id = head.id
        else:
            child = head.id
            parent = by_id[child].manager_id
            by_id[child].manager_id = None
            by_id[child].secondary_manager_id = None
            while parent:
                next_parent = by_id[parent].manager_id
                by_id[parent].manager_id = child
                child, parent = parent, next_parent
        hierarchy.save(db,request,user,result.id,HierarchyInput(version=result.version,reason=data.reason,people=people))
    event(
        db, request, user, result, "created", data.reason, {"source_id": data.source_id}
    )
    return result


def check_cycles(edges):
    for start in edges:
        seen = set()
        current = start
        while current in edges:
            if current in seen:
                raise HTTPException(
                    422, "Circular hierarchy or reporting relationship is not allowed"
                )
            seen.add(current)
            current = edges[current]


def validate(db, key):
    nodes = rows(db, NodeVersion, key)
    positions = rows(db, Position, key)
    assignments = rows(db, PositionAssignment, key)
    reporting = rows(db, ReportingRelationship, key)
    check_cycles({n.id: n.parent_id for n in nodes if n.parent_id})
    check_cycles({p.id: p.reports_to_id for p in positions if p.reports_to_id})

    def contains(parent, value):
        if value.effective_from < parent.effective_from or (
            parent.effective_to
            and (not value.effective_to or value.effective_to > parent.effective_to)
        ):
            raise HTTPException(
                422, "Effective dates must fit within the parent record dates"
            )

    node_map = {n.id: n for n in nodes}
    position_map = {p.id: p for p in positions}
    for n in nodes:
        if n.parent_id:
            contains(node_map[n.parent_id], n)
    for p in positions:
        contains(node_map[p.node_id], p)
        if p.reports_to_id:
            contains(position_map[p.reports_to_id], p)
    for a in assignments:
        p = position_map[a.position_id]
        contains(p, a)
        if not p.is_active:
            raise HTTPException(422, "Assignments require an active position")
        for b in assignments:
            if a.id == b.id or not overlaps(
                a.effective_from, a.effective_to, b.effective_from, b.effective_to
            ):
                continue
            if a.employee_id == b.employee_id and (
                a.position_id == b.position_id
                or a.assignment_type == b.assignment_type == "Primary"
            ):
                raise HTTPException(
                    422, "Overlapping duplicate or primary position assignment"
                )
    for p in positions:
        assigned = [a for a in assignments if a.position_id == p.id]
        for day in {a.effective_from for a in assigned}:
            count = sum(
                a.effective_from <= day
                and (not a.effective_to or a.effective_to >= day)
                for a in assigned
            )
            if count > p.sanctioned_strength:
                raise HTTPException(422, "Position sanctioned strength exceeded")
    for kind in {r.relationship_type for r in reporting}:
        typed = [r for r in reporting if r.relationship_type == kind]
        for day in {r.effective_from for r in typed}:
            current = [
                r
                for r in typed
                if r.effective_from <= day
                and (not r.effective_to or r.effective_to >= day)
            ]
            if kind == 'REPORTING_OFFICER':
                for employee_id in {r.employee_id for r in current}:
                    officers = [r.manager_id for r in current if r.employee_id == employee_id]
                    if len(officers) > 2 or len(officers) != len(set(officers)):
                        raise HTTPException(422, 'Maximum two distinct reporting officers per employee')
            primary = [r for r in current if r.is_primary]
            if len({r.employee_id for r in primary}) != len(primary):
                raise HTTPException(
                    422, "Only one primary officer of each type is allowed on a date"
                )
            # Traverse all edges, including secondary reporting relationships.
            graph = {}
            for r in current:
                graph.setdefault(r.employee_id, []).append(r.manager_id)

            def visit(item, path):
                if item in path:
                    raise HTTPException(422, "Circular employee reporting relationship")
                for target in graph.get(item, []):
                    visit(target, path | {item})

            for item in graph:
                visit(item, set())


def save_child(db, request, user, key, kind, data, item=None):
    structure = version(db, user, key, True, data.version)
    model = MODELS[kind]
    row = child(db, model, item, key) if item else model(structure_id=key)
    values = data.model_dump(exclude={"version", "reason"})
    if kind == "nodes":
        level = scoped(db, OrganizationLevelType, data.type_id, user)
        if not level.is_active:
            raise HTTPException(422, "Choose an active level type")
        values["type_name"] = level.name
        if data.parent_id:
            child(db, NodeVersion, data.parent_id, key)
        if data.head_id:
            active_employee(db, user, data.head_id)
    if kind == "positions":
        child(db, NodeVersion, data.node_id, key)
        if data.reports_to_id:
            child(db, Position, data.reports_to_id, key)
        for field, expected in [
            ("designation_id", "designation"),
            ("grade_id", "grade"),
        ]:
            if getattr(data, field):
                master = scoped(db, OrganizationNode, getattr(data, field), user)
                if master.kind != expected:
                    raise HTTPException(422, "Invalid " + expected)
    if kind in ("assignments", "reporting"):
        active_employee(db, user, data.employee_id)
    if kind == "assignments":
        child(db, Position, data.position_id, key)
    if kind == "reporting":
        active_employee(db, user, data.manager_id)
    for field, value in values.items():
        setattr(row, field, value)
    db.add(row)
    db.flush()
    validate(db, key)
    from app.services.hierarchy import sync_legacy_member
    sync_legacy_member(db, key, kind, row)
    structure.version += 1
    structure.updated_by = user.id
    event(
        db,
        request,
        user,
        structure,
        kind + "." + ("updated" if item else "created"),
        data.reason,
        serialize(row),
    )
    db.flush()
    return row


def transition(db, request, user, key, action, data):
    db.scalar(
        select(Organization)
        .where(Organization.id == user.organization_id)
        .with_for_update()
    )
    structure = version(db, user, key)
    version_check(structure, data.version)
    transitions = {
        "submit": ("Draft", "Pending Approval"),
        "approve": ("Pending Approval", "Approved"),
        "reject": ("Pending Approval", "Draft"),
    }
    if action in transitions:
        before, after = transitions[action]
        if structure.status != before:
            raise HTTPException(409, "Invalid structure status for this action")
        if action == "approve":
            structure.approved_by = user.id
        structure.status = after
    elif action == "publish":
        if structure.status != "Approved" and not (
            structure.status == "Draft" and not structure.approval_required
        ):
            raise HTTPException(
                409, "Submit and approve this structure before publishing"
            )
        # The Organisation Structure screen builds an employee chart (head and
        # reporting officers) without separate unit nodes; either is enough to publish.
        from app.models import HierarchyPerson
        from app.models.hierarchy import DeletedStructure

        if not rows(db, NodeVersion, key) and not rows(db, HierarchyPerson, key):
            raise HTTPException(
                422, "Add at least one employee to the organisation chart before publishing"
            )
        duplicate = db.scalar(
            select(StructureVersion).where(
                StructureVersion.organization_id == user.organization_id,
                StructureVersion.status == "Published",
                StructureVersion.effective_from == structure.effective_from,
                ~StructureVersion.id.in_(select(DeletedStructure.structure_id)),
            )
        )
        if duplicate:
            raise HTTPException(409, "A published version already starts on this date")
        validate(db, key)
        structure.status = "Published"
        structure.published_at = utcnow()
    else:
        raise HTTPException(422, "Unknown transition")
    structure.updated_by = user.id
    event(
        db, request, user, structure, action, data.reason, {"status": structure.status}
    )
    db.flush()
    return structure


def snapshot(db, user, key, as_of=None):
    structure = version(db, user, key)
    data = {"structure": serialize(structure)}
    for kind, model in MODELS.items():
        data[kind] = [
            serialize(r)
            for r in rows(db, model, key)
            if not as_of
            or (
                r.effective_from <= as_of
                and (not r.effective_to or r.effective_to >= as_of)
            )
        ]
    employees = {
        e.id: e for e in db.scalars(select(Employee).where(employee_filter(db, user)))
    }
    for n in data["nodes"]:
        e = employees.get(n["head_id"])
        n["head_name"] = (e.full_name or e.employee_number) if e else None
        if not e:
            n["head_id"] = None
    data["assignments"] = [
        a for a in data["assignments"] if a["employee_id"] in employees
    ]
    data["reporting"] = [
        r
        for r in data["reporting"]
        if r["employee_id"] in employees and r["manager_id"] in employees
    ]
    for kind in ["assignments", "reporting"]:
        for r in data[kind]:
            e = employees[r["employee_id"]]
            r.update(
                employee_name=e.full_name or e.employee_number,
                employee_number=e.employee_number,
            )
            if kind == "reporting":
                r["manager_name"] = (
                    employees[r["manager_id"]].full_name
                    or employees[r["manager_id"]].employee_number
                )
    return data
