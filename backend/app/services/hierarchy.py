from datetime import date
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select
from app.models import (Employee, OrganizationNode, Project, ProjectAssignment, KpaDefinition,
                        ReportingRelationship, PositionAssignment, Position, NodeVersion,
                        HierarchyState, HierarchyPerson, HierarchyResponsibility)
from app.services import structure
from app.services.performance import is_admin
from app.core.permissions import employee_filter
from app.repositories.foundation import serialize
from app.schemas.hierarchy import PersonInput


def directory(db, user):
    # Everyone sees at least their own card (reporting officers and responsibilities),
    # even with only a KPA role; wider visibility still follows employee.view scopes.
    own = Employee.id == user.employee_id if user.employee_id else None
    visible = employee_filter(db, user, 'employee.view')
    if own is not None:
        visible = visible | (own & Employee.deleted_at.is_(None))
    employees = list(db.scalars(select(Employee).where(visible)))
    if structure.is_structure_admin(user):
        employees = list(db.scalars(select(Employee).where(Employee.organization_id == user.organization_id, Employee.deleted_at.is_(None))))
    masters = list(db.scalars(select(OrganizationNode).where(OrganizationNode.organization_id == user.organization_id)))
    names = {m.id: m.name for m in masters}
    return {
        'employees': [{'id': e.id, 'employee_number': e.employee_number, 'name': e.full_name or e.employee_number,
                       'department_id': e.department_id, 'designation_id': e.designation_id,
                       'department': names.get(e.department_id, ''), 'designation': names.get(e.designation_id, ''),
                       'status': e.status, 'designation_changed_at': e.designation_changed_at.isoformat() if e.designation_changed_at else None} for e in employees],
        'departments': [{'id': m.id, 'name': m.name, 'code': m.code} for m in masters if m.kind == 'department'],
        'designations': [{'id': m.id, 'name': m.name, 'code': m.code} for m in masters if m.kind == 'designation'],
        'projects': [{'id': p.id, 'name': p.name, 'code': p.code} for p in db.scalars(select(Project).where(Project.organization_id == user.organization_id, Project.is_active.is_(True)))] if structure.is_structure_admin(user) else [],
        'kpas': [{'id': k.id, 'name': k.name, 'code': k.code} for k in db.scalars(select(KpaDefinition).where(KpaDefinition.organization_id == user.organization_id))] if structure.is_structure_admin(user) else [],
    }


def snapshot(db, user, key, as_of=None):
    version = structure.version(db, user, key)
    day = as_of or max(date.today(), version.effective_from)
    people = structure.rows(db, HierarchyPerson, key)
    if db.get(HierarchyState, key):
        result = []
        bullets = list(db.scalars(select(HierarchyResponsibility).join(HierarchyPerson, HierarchyPerson.id == HierarchyResponsibility.person_id).where(HierarchyPerson.structure_id == key).order_by(HierarchyResponsibility.display_order)))
        for person in people:
            result.append({**serialize(person), 'responsibilities': [{'id': r.id, 'text': r.text, 'kpa_ids': r.kpa_ids} for r in bullets if r.person_id == person.id]})
    else:
        active = lambda r: r.effective_from <= day and (r.effective_to is None or r.effective_to >= day)
        assignments = [a for a in structure.rows(db, PositionAssignment, key) if active(a)]
        reporting = [r for r in structure.rows(db, ReportingRelationship, key) if active(r) and r.relationship_type == 'REPORTING_OFFICER' and r.is_primary]
        positions = {p.id: p for p in structure.rows(db, Position, key)}
        ids = {a.employee_id for a in assignments} | {r.employee_id for r in reporting} | {r.manager_id for r in reporting}
        projects = list(db.scalars(select(ProjectAssignment).where(ProjectAssignment.organization_id == user.organization_id, ProjectAssignment.status == 'Active')))
        result = []
        for employee_id in sorted(ids):
            e = db.get(Employee, employee_id)
            if not e or e.deleted_at:
                continue
            a = next((a for a in assignments if a.employee_id == employee_id and a.assignment_type == 'Primary'), None)
            p = positions.get(a.position_id) if a else None
            result.append({'employee_id': e.id, 'manager_id': next((r.manager_id for r in reporting if r.employee_id == e.id), None),
                           'node_id': p.node_id if p else None, 'department_id': e.department_id, 'designation_id': e.designation_id,
                           'position': p.name if p else 'Employee', 'project_ids': sorted({a.project_id for a in projects if a.employee_id == e.id and active(a)}), 'responsibilities': []})
    if db.get(HierarchyState, key):
        edges = {r.employee_id: r.manager_id for r in structure.rows(db, ReportingRelationship, key) if r.is_primary and r.relationship_type == 'REPORTING_OFFICER' and r.effective_from <= day and (r.effective_to is None or r.effective_to >= day)}
        for row in result:
            row['manager_id'] = edges.get(row['employee_id'])
    if as_of and as_of < version.effective_from:
        result = []
    secondary = {r.employee_id: r.manager_id for r in structure.rows(db, ReportingRelationship, key) if not r.is_primary and r.relationship_type == 'REPORTING_OFFICER' and r.effective_from <= day and (r.effective_to is None or r.effective_to >= day)}
    for row in result:
        row['secondary_manager_id'] = secondary.get(row['employee_id'])
    lookup = directory(db, user)
    employees = {e['id']: e for e in lookup['employees']}
    result = [r for r in result if r['employee_id'] in employees]
    for row in result:
        row.update(name=employees[row['employee_id']]['name'], employee_number=employees[row['employee_id']]['employee_number'])
        if not as_of:
            master = employees[row['employee_id']]
            row['designation_id'] = master['designation_id']
            row['designation_changed_at'] = master.get('designation_changed_at')
            row['position'] = master['designation'] or row['position']

        manager = db.get(Employee, row['manager_id']) if row['manager_id'] else None
        row['manager_name'] = (manager.full_name or manager.employee_number) if manager and manager.organization_id == user.organization_id else ''
        second = db.get(Employee, row['secondary_manager_id']) if row.get('secondary_manager_id') else None
        row['secondary_manager_name'] = (second.full_name or second.employee_number) if second and second.organization_id == user.organization_id else ''
    if not structure.is_structure_admin(user):
        project_ids = {p for r in result for p in r['project_ids']}
        kpa_ids = {k for r in result for a in r['responsibilities'] for k in a['kpa_ids']}
        lookup['projects'] = [{'id': p.id, 'code': p.code, 'name': p.name} for p in db.scalars(select(Project).where(Project.organization_id == user.organization_id, Project.id.in_(project_ids)))]
        lookup['kpas'] = [{'id': k.id, 'code': k.code, 'name': k.name} for k in db.scalars(select(KpaDefinition).where(KpaDefinition.organization_id == user.organization_id, KpaDefinition.id.in_(kpa_ids)))]
    return {'structure': {'number': version.number, 'effective_from': str(version.effective_from)}, 'people': result, 'directory': lookup, 'version': version.version, 'can_edit': structure.is_structure_admin(user) and version.status == 'Draft' and not as_of and chart_control(db, user)}


def chart_control(db, user):
    """Organisation chart management may be switched off for Company Admins."""
    if user.is_super_admin:
        return True
    from app.models import Organization
    from app.services.tenancy import admin_controls
    return admin_controls(db.get(Organization, user.organization_id))['org_chart_manage']


def validate(db, user, key, people):
    ids = [p.employee_id for p in people]
    if len(ids) != len(set(ids)):
        raise HTTPException(422, 'An employee can appear only once. Use multiple project assignments instead.')
    valid_employees = {e.id for e in db.scalars(select(Employee).where(Employee.organization_id == user.organization_id, Employee.deleted_at.is_(None)))}
    if set(ids) - valid_employees:
        raise HTTPException(422, 'Choose employees from this organisation’s existing Employee Directory.')
    roots = [p for p in people if not p.manager_id]
    if people and len(roots) != 1:
        raise HTTPException(422, 'Choose exactly one head. Every other employee needs one or two reporting officers.')
    graph = {p.employee_id: [m for m in [p.manager_id, p.secondary_manager_id] if m] for p in people}
    for p in people:
        if p.secondary_manager_id and (not p.manager_id or p.secondary_manager_id == p.manager_id):
            raise HTTPException(422, 'Choose two different officers; the head cannot have a reporting officer.')
        if any(m not in ids for m in graph[p.employee_id]):
            raise HTTPException(422, 'Reporting officers must belong to this chart.')
    def visit(item, path):
        if item in path:
            raise HTTPException(422, 'Circular reporting relationship')
        for manager in graph.get(item, []):
            visit(manager, path | {item})
    for item in graph:
        visit(item, set())
    nodes = {n.id for n in structure.rows(db, NodeVersion, key)}
    masters = {m.id: m for m in db.scalars(select(OrganizationNode).where(OrganizationNode.organization_id == user.organization_id))}
    projects = set(db.scalars(select(Project.id).where(Project.organization_id == user.organization_id)))
    kpas = set(db.scalars(select(KpaDefinition.id).where(KpaDefinition.organization_id == user.organization_id)))
    seen_bullets = set()
    old = {a.id: p.employee_id for p in structure.rows(db, HierarchyPerson, key) for a in db.scalars(select(HierarchyResponsibility).where(HierarchyResponsibility.person_id == p.id))}
    for p in people:
        if p.manager_id and p.manager_id not in ids:
            raise HTTPException(422, 'Reassign subordinates before removing their manager.')
        if p.node_id and p.node_id not in nodes:
            raise HTTPException(422, 'Department / unit must belong to this structure version.')
        for field, kind in [('department_id', 'department'), ('designation_id', 'designation')]:
            value = getattr(p, field)
            if value and (value not in masters or masters[value].kind != kind):
                raise HTTPException(422, 'Invalid ' + kind)
        if set(p.project_ids) - projects or len(p.project_ids) != len(set(p.project_ids)):
            raise HTTPException(422, 'Invalid or duplicate project assignment.')
        for a in p.responsibilities:
            if a.id in seen_bullets or (a.id in old and old[a.id] != p.employee_id):
                raise HTTPException(422, 'Duplicate or reassigned responsibility identifier.')
            if a.id not in old and db.get(HierarchyResponsibility, a.id):
                raise HTTPException(422, 'Responsibility belongs to another version.')
            seen_bullets.add(a.id)
            if set(a.kpa_ids) - kpas or len(a.kpa_ids) != len(set(a.kpa_ids)):
                raise HTTPException(422, 'Invalid or duplicate KPA link.')


def save(db, request, user, key, data, meta=None):
    version = structure.version(db, user, key, True, data.version)
    validate(db, user, key, data.people)
    before = snapshot(db, user, key)['people']
    old = {p.employee_id: p for p in structure.rows(db, HierarchyPerson, key)}
    ids = {p.employee_id for p in data.people}
    for employee_id, row in old.items():
        if employee_id not in ids:
            for a in db.scalars(select(HierarchyResponsibility).where(HierarchyResponsibility.person_id == row.id)):
                db.delete(a)
            db.flush()
            db.delete(row)
    for p in data.people:
        row = old.get(p.employee_id) or HierarchyPerson(structure_id=key, employee_id=p.employee_id)
        for field, value in p.model_dump(exclude={'responsibilities', 'secondary_manager_id'}).items():
            setattr(row, field, value)
        db.add(row)
        db.flush()
        current = {a.id: a for a in db.scalars(select(HierarchyResponsibility).where(HierarchyResponsibility.person_id == row.id))}
        incoming = {a.id for a in p.responsibilities}
        for aid, a in current.items():
            if aid not in incoming:
                db.delete(a)
        for index, a in enumerate(p.responsibilities):
            record = current.get(a.id) or HierarchyResponsibility(id=a.id, person_id=row.id)
            record.text, record.kpa_ids, record.display_order = a.text, a.kpa_ids, index
            db.add(record)
    if not db.get(HierarchyState, key):
        db.add(HierarchyState(structure_id=key))
    removed_ids = {p['employee_id'] for p in before} - ids
    for assignment in structure.rows(db, PositionAssignment, key):
        if assignment.employee_id in removed_ids:
            db.delete(assignment)
    # Only draft reporting edges are replaced. Published history, employee masters,
    # KPA plans, monthly actuals, evidence and global project allocations are untouched.
    existing = structure.rows(db, ReportingRelationship, key)
    for r in existing:
        if r.relationship_type == 'REPORTING_OFFICER':
            db.delete(r)
    db.flush()
    for p in data.people:
        if p.manager_id:
            db.add(ReportingRelationship(structure_id=key, employee_id=p.employee_id, manager_id=p.manager_id,
                                         relationship_type='REPORTING_OFFICER', is_primary=True, effective_from=version.effective_from))
        if p.secondary_manager_id:
            db.add(ReportingRelationship(structure_id=key, employee_id=p.employee_id, manager_id=p.secondary_manager_id, relationship_type='REPORTING_OFFICER', is_primary=False, effective_from=version.effective_from))
    db.flush()
    structure.validate(db, key)
    version.version += 1
    version.updated_by = user.id
    structure.event(db, request, user, version, 'hierarchy.saved', data.reason,
                    {'before': before, 'after': [p.model_dump() for p in data.people]})
    log_reporting_changes(db, user, key, before, data.people, meta or {'source': 'structure_save', 'reason': data.reason})
    db.flush()
    return snapshot(db, user, key)


def log_reporting_changes(db, user, key, before, people, meta):
    """One append-only ReportingChangeLog row per employee whose reporting officers changed."""
    from app.models import ReportingChangeLog
    old = {p['employee_id']: (p.get('manager_id'), p.get('secondary_manager_id')) for p in before}
    for p in people:
        if p.employee_id not in old and not p.manager_id:
            continue
        o = old.get(p.employee_id, (None, None))
        n = (p.manager_id, p.secondary_manager_id or None)
        if o == n:
            continue
        db.add(ReportingChangeLog(
            organization_id=user.organization_id, structure_id=key, employee_id=p.employee_id,
            old_manager_id=o[0], new_manager_id=n[0], old_secondary_id=o[1], new_secondary_id=n[1],
            area_of_responsibility=meta.get('area') if p.employee_id == meta.get('employee_id') else None,
            effective_date=meta.get('effective_date'), reason=meta.get('reason'),
            source=meta.get('source', 'structure_save'), changed_by=user.id))


def open_version(db, user):
    """The newest structure version that is not yet published (and not deleted)."""
    from app.models import StructureVersion
    from app.models.hierarchy import DeletedStructure
    return db.scalar(select(StructureVersion).where(
        StructureVersion.organization_id == user.organization_id,
        StructureVersion.status.in_(('Draft', 'Pending Approval', 'Approved')),
        ~StructureVersion.id.in_(select(DeletedStructure.structure_id)),
    ).order_by(StructureVersion.number.desc()).limit(1))


def _officers(db, key):
    """employee_id -> (reporting officer 1, reporting officer 2) in one structure version."""
    result = {}
    for r in structure.rows(db, ReportingRelationship, key):
        if r.relationship_type != 'REPORTING_OFFICER' or r.effective_to is not None:
            continue
        primary, secondary = result.get(r.employee_id, (None, None))
        result[r.employee_id] = (r.manager_id, secondary) if r.is_primary else (primary, r.manager_id)
    return result


def _name(db, employee_id):
    e = db.get(Employee, employee_id) if employee_id else None
    return {'id': e.id, 'name': e.full_name or e.employee_number, 'employee_number': e.employee_number} if e else None


def employee_organisation(db, user, employee_id):
    """Reporting officers and responsibilities of one employee: what is in effect
    (published) and what is waiting in the open draft / approval version."""
    from app.services.reporting import published_context
    published, _ = published_context(db, user)
    pending = open_version(db, user)

    def info(version):
        if not version:
            return None
        person = db.scalar(select(HierarchyPerson).where(HierarchyPerson.structure_id == version.id, HierarchyPerson.employee_id == employee_id))
        primary, secondary = _officers(db, version.id).get(employee_id, (None, None))
        bullets = list(db.scalars(select(HierarchyResponsibility).where(HierarchyResponsibility.person_id == person.id).order_by(HierarchyResponsibility.display_order))) if person else []
        return {'structure_id': version.id, 'number': version.number, 'status': version.status, 'effective_from': str(version.effective_from),
                'in_chart': bool(person), 'is_head': bool(person) and not primary,
                'manager': _name(db, primary), 'secondary_manager': _name(db, secondary),
                'responsibilities': [{'id': b.id, 'text': b.text} for b in bullets]}
    # Officers must already be in the chart that the change will be made in.
    target = pending or published
    members = []
    if target:
        ids = [p.employee_id for p in structure.rows(db, HierarchyPerson, target.id)]
        members = sorted((m for m in (_name(db, i) for i in ids if i != employee_id) if m), key=lambda m: m['name'].casefold())
    return {'published': info(published), 'pending': info(pending), 'chart_members': members,
            'pending_locked': bool(pending and pending.status != 'Draft')}


def change_reporting(db, request, user, employee_id, manager_id, secondary_manager_id, reason,
                     area=None, effective_date=None, source='employee_edit', keep_secondary=False):
    """Record a reporting-officer change for one employee in the draft structure version.
    It takes effect when that version is approved and published (existing approval
    workflow); a returned (rejected) version keeps the published officers in effect.
    `area` (Area of Responsibility) is added to the employee's responsibilities; the
    effective date and reason go to the reporting change log. A new draft copy takes the
    effective date as its own date when that date is free."""
    reason = (reason or '').strip() or 'Reporting officer changed in the organisation chart'
    from datetime import timedelta
    from app.models import StructureVersion
    from app.models.hierarchy import DeletedStructure
    from app.schemas.hierarchy import HierarchyInput
    from app.schemas.modules import VersionInput
    from app.services.reporting import published_context
    from app.services import performance as perf
    employee = db.get(Employee, employee_id)
    if not employee or employee.organization_id != user.organization_id or employee.deleted_at:
        raise HTTPException(404, 'Employee not found')
    if manager_id and manager_id == secondary_manager_id:
        raise HTTPException(422, 'Reporting officer 1 and 2 must be different people.')
    if employee_id in (manager_id, secondary_manager_id):
        raise HTTPException(422, 'An employee cannot report to themselves.')
    draft = open_version(db, user)
    if draft and draft.status != 'Draft':
        raise HTTPException(409, f'Structure version V{draft.number} is {draft.status}. Approve and publish it, or return it to draft, before requesting another reporting change.')
    if not draft:
        base, _ = published_context(db, user)
        base = base or db.scalar(select(StructureVersion).where(
            StructureVersion.organization_id == user.organization_id, StructureVersion.status == 'Published',
            ~StructureVersion.id.in_(select(DeletedStructure.structure_id))).order_by(StructureVersion.number.desc()).limit(1))
        if not base:
            raise HTTPException(409, 'Create the organisation chart first (Organisation Structure → Add Hierarchy Level).')
        day = max(effective_date or perf.today(db, user), perf.today(db, user))
        taken = set(db.scalars(select(StructureVersion.effective_from).where(
            StructureVersion.organization_id == user.organization_id, StructureVersion.status == 'Published',
            ~StructureVersion.id.in_(select(DeletedStructure.structure_id)))))
        while day in taken:
            day += timedelta(days=1)
        draft = structure.create(db, request, user, VersionInput(effective_from=day, reason=reason, source_id=base.id))
        db.flush()
    current = snapshot(db, user, draft.id)['people']
    people = [PersonInput(**{k: v for k, v in row.items() if k in PersonInput.model_fields}) for row in current]
    by_id = {p.employee_id: p for p in people}
    person = by_id.get(employee_id)
    if person and not person.manager_id:
        if manager_id or secondary_manager_id:
            raise HTTPException(422, 'This employee is the head of the organisation chart and cannot have a reporting officer.')
    elif not manager_id:
        raise HTTPException(422, 'Reporting officer 1 is required.')
    for officer in (manager_id, secondary_manager_id):
        if officer and officer not in by_id:
            raise HTTPException(422, 'Choose reporting officers who are already in the organisation chart.')
    if not person:
        designation = db.get(OrganizationNode, employee.designation_id) if employee.designation_id else None
        person = PersonInput(employee_id=employee_id, position=designation.name if designation else 'Employee',
                             department_id=employee.department_id, designation_id=employee.designation_id)
        people.append(person)
    if manager_id:
        # A reporting officer cannot be placed under the employee or anyone below them.
        below, frontier = set(), {employee_id}
        while frontier:
            frontier = {p.employee_id for p in people if p.manager_id in frontier and p.employee_id not in below}
            below |= frontier
        if manager_id in below:
            raise HTTPException(422, 'An employee cannot report to someone in their own reporting line (circular reporting).')
    if keep_secondary:
        secondary_manager_id = person.secondary_manager_id if person.secondary_manager_id != manager_id else None
    if person.manager_id or manager_id:
        person.manager_id, person.secondary_manager_id = manager_id, secondary_manager_id or None
    if area and area.strip():
        from app.schemas.hierarchy import ResponsibilityInput
        person.responsibilities = [*person.responsibilities, ResponsibilityInput(id=str(uuid4()), text=area.strip()[:2000], kpa_ids=[])]
    save(db, request, user, draft.id, HierarchyInput(version=draft.version, reason=reason, people=people),
         meta={'source': source, 'reason': reason, 'effective_date': effective_date, 'area': (area or '').strip() or None, 'employee_id': employee_id})
    return employee_organisation(db, user, employee_id)


def changes(db, user, key):
    """What a structure version changes compared with the version now in effect,
    for approvers: reporting officers, people added / removed, responsibilities."""
    from app.services.reporting import published_context
    version = structure.version(db, user, key)
    base, _ = published_context(db, user)
    if not base or base.id == key:
        return {'base': None, 'changes': []}
    old, new = _officers(db, base.id), _officers(db, key)
    def people(vid):
        result = {}
        for p in structure.rows(db, HierarchyPerson, vid):
            result[p.employee_id] = [b.text for b in db.scalars(select(HierarchyResponsibility).where(HierarchyResponsibility.person_id == p.id).order_by(HierarchyResponsibility.display_order))]
        return result
    before, after = people(base.id), people(key)
    rows = []
    for employee_id in sorted(set(before) | set(after), key=lambda i: (_name(db, i) or {}).get('name', '')):
        o, n = old.get(employee_id, (None, None)), new.get(employee_id, (None, None))
        kinds = []
        if employee_id not in before:
            kinds.append('Added to chart')
        elif employee_id not in after:
            kinds.append('Removed from chart')
        else:
            if o[0] != n[0]:
                kinds.append('Reporting officer 1')
            if o[1] != n[1]:
                kinds.append('Reporting officer 2')
            if before[employee_id] != after[employee_id]:
                kinds.append('Responsibilities')
        if kinds:
            rows.append({'employee': _name(db, employee_id), 'changes': kinds,
                         'old_manager': _name(db, o[0]), 'new_manager': _name(db, n[0]),
                         'old_secondary_manager': _name(db, o[1]), 'new_secondary_manager': _name(db, n[1]),
                         'old_responsibilities': before.get(employee_id, []), 'new_responsibilities': after.get(employee_id, [])})
    return {'base': {'id': base.id, 'number': base.number, 'effective_from': str(base.effective_from)},
            'version': {'number': version.number, 'status': version.status}, 'changes': rows}


def clone(db, old_key, new_key, node_map):
    if not db.get(HierarchyState, old_key):
        return
    db.add(HierarchyState(structure_id=new_key))
    for p in structure.rows(db, HierarchyPerson, old_key):
        data = {c.name: getattr(p, c.name) for c in HierarchyPerson.__table__.columns}
        data.update(id=str(uuid4()), structure_id=new_key, node_id=node_map.get(p.node_id))
        new = HierarchyPerson(**data)
        db.add(new)
        db.flush()
        for a in db.scalars(select(HierarchyResponsibility).where(HierarchyResponsibility.person_id == p.id)):
            db.add(HierarchyResponsibility(person_id=new.id, text=a.text, display_order=a.display_order, kpa_ids=list(a.kpa_ids)))


def sync_legacy_member(db, key, kind, row):
    """Keep the employee chart connected to the existing assignment editors."""
    if kind not in ('assignments', 'reporting') or not db.get(HierarchyState, key):
        return
    ids = [row.employee_id] + ([row.manager_id] if kind == 'reporting' else [])
    for employee_id in ids:
        person = db.scalar(select(HierarchyPerson).where(HierarchyPerson.structure_id == key, HierarchyPerson.employee_id == employee_id))
        if not person:
            employee = db.get(Employee, employee_id)
            person = HierarchyPerson(structure_id=key, employee_id=employee_id, department_id=employee.department_id, designation_id=employee.designation_id, position='Employee', project_ids=[])
            db.add(person)
        if kind == 'assignments' and row.assignment_type == 'Primary':
            position = db.get(Position, row.position_id)
            person.position, person.node_id = position.name, position.node_id
        if kind == 'reporting' and employee_id == row.employee_id and row.relationship_type == 'REPORTING_OFFICER' and row.is_primary:
            person.manager_id = row.manager_id
    db.flush()
