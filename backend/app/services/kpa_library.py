import hashlib
from sqlalchemy import select, or_, func
from fastapi import HTTPException
from pydantic import Field
from app.schemas.foundation import Input
from app.schemas.performance import KpaInput, MappingInput
from app.models import Role, User, UserRole, BusinessRole, MeasurementUnit, KpaDefinition, RoleKpaMapping, EmployeeBusinessRole
from app.services import performance as perf

HEADERS = ['DARPAN_DEPT_CODE', 'DARPAN_DEPT_NAME', 'KPA_CODE', 'KPA_NAME', 'KPA_UNIT', 'Role']
class LibraryInput(Input):
    DARPAN_DEPT_CODE: str = Field(min_length=0, max_length=40)
    DARPAN_DEPT_NAME: str = Field(min_length=0, max_length=160)
    KPA_CODE: str = Field(min_length=1, max_length=40, pattern=r'^[A-Za-z0-9_-]+$')
    KPA_NAME: str = Field(min_length=2, max_length=160)
    KPA_UNIT: str = Field(min_length=1, max_length=160)
    # Blank means "assign later": the KPA is stored, and reaches employees once a role is set.
    Role: str = Field(default='', max_length=80)
    evidence_required: bool | None = None
    project_wise: bool | None = None
    # Project-wise KPAs only: give the KPA to each project's Project Manager (Project Monitoring)
    assign_to_pm: bool | None = None
    pm_scope: str | None = Field(default=None, pattern=r'^(ongoing|selected)$')
    pm_projects: list[str] | None = Field(default=None, max_length=500)
    version: int | None = None

def roles(db, user):
    return list(db.scalars(select(Role).where(or_(Role.organization_id.is_(None), Role.organization_id == user.organization_id)).order_by(Role.organization_id.is_(None), Role.name)))

def resolve(db, user, data, *, create_unit=False):
    role = None
    if data.Role.strip():
        role = next((r for r in roles(db,user) if r.name.casefold() == data.Role.strip().casefold()), None)
        if not role: raise HTTPException(422, 'Role must match User & Role Management: ' + data.Role)
    units = list(db.scalars(select(MeasurementUnit).where(MeasurementUnit.organization_id == user.organization_id, MeasurementUnit.is_active.is_(True))))
    matches = [u for u in units if u.code.casefold() == data.KPA_UNIT.strip().casefold()]
    if not matches: matches = [u for u in units if u.name.casefold() == data.KPA_UNIT.strip().casefold()]
    if len(matches) > 1: raise HTTPException(422, 'KPA_UNIT matches more than one active unit: ' + data.KPA_UNIT)
    if matches: return role, matches[0]
    if not create_unit: return role, None
    label=data.KPA_UNIT.strip()
    code='CUSTOM_'+hashlib.sha256(label.casefold().encode()).hexdigest()[:24].upper()
    unit=db.scalar(select(MeasurementUnit).where(MeasurementUnit.organization_id==user.organization_id,MeasurementUnit.code==code))
    if unit and unit.name.casefold()!=label.casefold(): raise HTTPException(409,'KPA_UNIT code collision. Contact support.')
    if unit and not unit.is_active: raise HTTPException(422,'KPA_UNIT belongs to an inactive unit: '+label)
    if not unit:
        unit=MeasurementUnit(organization_id=user.organization_id,code=code,name=label,value_type='Number',aggregation='Sum',created_by=user.id,updated_by=user.id)
        db.add(unit);db.flush()
    return role, unit

def role_start(db, actor):
    """A role's KPAs apply for the whole current financial year, so annual targets can
    cover every month even when roles are assigned mid-year. Without a year, start today."""
    from app.models import AppraisalCycle
    day = perf.today(db, actor)
    start = db.scalar(select(func.min(AppraisalCycle.start_date)).where(
        AppraisalCycle.organization_id == actor.organization_id,
        AppraisalCycle.start_date <= day, AppraisalCycle.end_date >= day,
        AppraisalCycle.status.in_(['Draft', 'Open'])))
    return start or day

def sync_account(db, request, actor, account):
    if not account.employee_id or not account.is_active: return
    ids = list(db.scalars(select(UserRole.role_id).where(UserRole.user_id == account.id)))
    for role_id in ids:
        business = db.scalar(select(BusinessRole).where(BusinessRole.organization_id == account.organization_id, BusinessRole.code == 'SEC_' + role_id))
        if not business: continue
        assignment = db.scalar(select(EmployeeBusinessRole).where(EmployeeBusinessRole.organization_id == account.organization_id, EmployeeBusinessRole.employee_id == account.employee_id, EmployeeBusinessRole.role_id == business.id, EmployeeBusinessRole.effective_to.is_(None)))
        if not assignment:
            assignment = EmployeeBusinessRole(organization_id=account.organization_id, employee_id=account.employee_id, role_id=business.id, effective_from=role_start(db,actor), created_by=actor.id, updated_by=actor.id)
            db.add(assignment); db.flush()
        perf.sync_assignment(db,request,actor,assignment)
    sync_projects(db, request, actor, account)


def current_projects(db, account, day):
    from app.models import ProjectAssignment, Project
    return list(db.scalars(select(ProjectAssignment).join(Project, Project.id == ProjectAssignment.project_id).where(
        ProjectAssignment.organization_id == account.organization_id,
        ProjectAssignment.employee_id == account.employee_id,
        ProjectAssignment.status == 'Active',
        ProjectAssignment.effective_from <= day,
        or_(ProjectAssignment.effective_to.is_(None), ProjectAssignment.effective_to >= day),
        Project.is_active.is_(True))))


def sync_projects(db, request, actor, account):
    """For each active project assignment, materialise the account's role KPAs for that project
    (project-wise KPAs become "<KPA> (<Project>)"). Existing plan snapshots are retained."""
    if not account.employee_id or not account.is_active:
        return
    role_ids = set(db.scalars(select(UserRole.role_id).where(UserRole.user_id == account.id)))
    businesses = [b for b in db.scalars(select(BusinessRole).where(BusinessRole.organization_id == account.organization_id, BusinessRole.is_active.is_(True)))
                  if b.code.startswith('SEC_') and b.code[4:] in role_ids]
    for business in businesses:
        for project in current_projects(db, account, perf.today(db, actor)):
            assignment = db.scalar(select(EmployeeBusinessRole).where(
                EmployeeBusinessRole.organization_id == account.organization_id,
                EmployeeBusinessRole.employee_id == account.employee_id,
                EmployeeBusinessRole.role_id == business.id,
                EmployeeBusinessRole.project_id == project.project_id,
                EmployeeBusinessRole.effective_from == project.effective_from))
            if not assignment:
                assignment = EmployeeBusinessRole(organization_id=account.organization_id, employee_id=account.employee_id,
                    role_id=business.id, project_id=project.project_id, effective_from=project.effective_from,
                    effective_to=project.effective_to, created_by=actor.id, updated_by=actor.id)
                db.add(assignment); db.flush()
            perf.sync_assignment(db, request, actor, assignment)

def forget(db, deleted):
    """Drop the session's copies of rows deleted directly in the database."""
    for obj in list(db.identity_map.values()):
        table = getattr(obj, '__tablename__', None)
        if table in deleted and getattr(obj, 'id', None) in deleted[table]:
            db.expunge(obj)


def purge_kpas(db, request, user, rows, action='kpa.library.deleted'):
    """Delete KPAs completely with every linked record (see services/kpa_purge.py).
    2026-11-28 (user's decision): no trace is kept anywhere — the audit entries about the KPA and its
    deleted rows, upload-history rows and chart links naming it are removed too, and the deletion itself
    is not written to the audit log. Only the number of KPAs deleted is logged, without any KPA detail."""
    from app.services.audit import record
    from app.services.evidence_files import base_dir
    from app.services.kpa_purge import purge, scrub
    kpas = [(row.id, row.code) for row in rows]
    db.flush()
    counts, deleted = purge(db.connection(), [row.id for row in rows], str(base_dir()))
    forget(db, deleted)
    scrubbed = scrub(db.connection(), kpas, {i for ids in deleted.values() for i in ids})
    from app.models import AuditLog
    for obj in list(db.identity_map.values()):  # audit rows removed directly in the database
        if isinstance(obj, AuditLog):
            db.expunge(obj)
    from app.models import Organization
    record(db, request, user, 'kpa.library.purged', db.get(Organization, user.organization_id), None,
           {'kpas_deleted': len(kpas)})
    return {**counts, **{f'scrub:{k}': v for k, v in scrubbed.items()}}

def save(db, request, user, data, key=None, replace_role=False):
    """replace_role (the Modify dialog): the chosen Role replaces the KPA's other roles instead of
    being added to them. Imports keep adding, so one KPA can belong to several roles."""
    perf.admin(user); perf.lock(db,user)
    role,unit=resolve(db,user,data,create_unit=True)
    by_code=db.scalar(select(KpaDefinition).where(KpaDefinition.organization_id==user.organization_id,func.lower(KpaDefinition.code)==data.KPA_CODE.casefold()))
    existing=db.get(KpaDefinition,key) if key else by_code
    if key and (not existing or existing.organization_id != user.organization_id):
        raise HTTPException(404,'KPA not found')
    if key and by_code and by_code.id != key:
        raise HTTPException(409,'KPA_CODE already exists. Choose a unique code.')
    if existing and not existing.is_active:
        # A KPA deleted before complete deletion existed (2026-11-20): remove its leftovers so the
        # code is reused as typed, never as "<code>-1".
        if key: raise HTTPException(409,'Deleted KPAs cannot be edited')
        purge_kpas(db,request,user,[existing],'kpa.library.purged')
        existing=None
    code=data.KPA_CODE
    if existing and data.version is not None and existing.version != data.version: raise HTTPException(409,'KPA changed. Reload before saving.')
    values = dict(code=code, name=data.KPA_NAME, unit_id=unit.id, darpan_dept_code=data.DARPAN_DEPT_CODE, darpan_dept_name=data.DARPAN_DEPT_NAME)
    if existing:
        values.update(description=existing.description, evidence_required=existing.evidence_required, project_wise=existing.project_wise, assign_to_pm=bool(existing.assign_to_pm), pm_scope=existing.pm_scope or 'ongoing', category=existing.category, financial_year=existing.financial_year, reporting_frequency=existing.reporting_frequency, aggregation_method=existing.aggregation_method, is_active=existing.is_active, version=existing.version)
    if data.evidence_required is not None: values["evidence_required"] = data.evidence_required
    if data.project_wise is not None: values["project_wise"] = data.project_wise
    if data.assign_to_pm is not None: values["assign_to_pm"] = data.assign_to_pm
    if data.pm_scope is not None: values["pm_scope"] = data.pm_scope
    if not values.get("project_wise"): values["assign_to_pm"] = False  # only project-wise KPAs go to Project Managers
    if values.get("assign_to_pm") and values.get("pm_scope") == "selected" and data.pm_projects is not None and not data.pm_projects:
        raise HTTPException(422, 'Choose at least one project, or apply the KPA to all ongoing projects')
    project_wise_changed = bool(existing) and data.project_wise is not None and data.project_wise != existing.project_wise
    pm_changed = (bool(existing) and bool(values.get("assign_to_pm")) != bool(existing.assign_to_pm)) or (not existing and bool(values.get("assign_to_pm")))
    kpa=perf.save_master(db,request,user,KpaDefinition,KpaInput(**values),existing.id if existing else None)
    sync_evidence_requirement(db,request,user,kpa)
    affected_roles = set()
    if replace_role and role:
        # Deactivate the KPA's mappings to other security roles; their holders stop seeing it.
        for old in db.scalars(select(RoleKpaMapping).join(BusinessRole, BusinessRole.id == RoleKpaMapping.role_id).where(
                RoleKpaMapping.organization_id == user.organization_id, RoleKpaMapping.kpa_id == kpa.id,
                RoleKpaMapping.is_active.is_(True), BusinessRole.code.startswith('SEC_'), BusinessRole.code != 'SEC_' + role.id)):
            perf.save_master(db,request,user,RoleKpaMapping,MappingInput(role_id=old.role_id,kpa_id=kpa.id,is_active=False,version=old.version),old.id)
    if role:
        business=db.scalar(select(BusinessRole).where(BusinessRole.organization_id==user.organization_id,BusinessRole.code=='SEC_'+role.id))
        if not business:
            business=BusinessRole(organization_id=user.organization_id,code='SEC_'+role.id,name=role.name,created_by=user.id,updated_by=user.id)
            db.add(business);db.flush()
        mapping=db.scalar(select(RoleKpaMapping).where(RoleKpaMapping.role_id==business.id,RoleKpaMapping.kpa_id==kpa.id))
        if not mapping or not mapping.is_active:
            perf.save_master(db,request,user,RoleKpaMapping,MappingInput(role_id=business.id,kpa_id=kpa.id,version=mapping.version if mapping else None),mapping.id if mapping else None)
        affected_roles.add(role.id)
    if project_wise_changed:
        # Regenerate per-project (or general) copies for everyone holding a role that carries this KPA.
        for business in db.scalars(select(BusinessRole).join(RoleKpaMapping, RoleKpaMapping.role_id == BusinessRole.id).where(
                RoleKpaMapping.kpa_id == kpa.id, RoleKpaMapping.is_active.is_(True), BusinessRole.code.startswith('SEC_'))):
            affected_roles.add(business.code[4:])
    pending = perf.deferred_state()  # batch save (upload / bulk modify): follow-up work runs once at the end
    if affected_roles:
        accounts=db.scalars(select(User).join(UserRole,UserRole.user_id==User.id).where(User.organization_id==user.organization_id,UserRole.role_id.in_(affected_roles))).unique().all()
        for account in accounts:
            if pending is not None: pending["accounts"].add(account.id)
            else: sync_account(db,request,user,account)
    if data.pm_projects is not None:
        save_pm_projects(db, request, user, kpa, data.pm_projects)
    if kpa.assign_to_pm or pm_changed or data.pm_projects is not None:
        if pending is not None:
            pending["pm"] = True
        else:
            from app.services import project_kpa
            project_kpa.sync(db, request, user)
    return kpa


def save_pm_projects(db, request, user, kpa, project_ids):
    """The projects a Project-Manager KPA applies to (scope "selected"). Rows are deactivated, never deleted."""
    from app.models import Project, KpaPmProject
    from app.services.audit import record
    wanted = set(project_ids)
    valid = set(db.scalars(select(Project.id).where(Project.organization_id == user.organization_id, Project.id.in_(list(wanted) or ['-']))))
    if wanted - valid:
        raise HTTPException(422, 'Choose projects from the Project List')
    rows = {r.project_id: r for r in db.scalars(select(KpaPmProject).where(KpaPmProject.kpa_id == kpa.id))}
    before = sorted(p for p, r in rows.items() if r.is_active)
    for pid, row in rows.items():
        active = pid in wanted
        if row.is_active != active:
            row.is_active, row.updated_by = active, user.id
    for pid in wanted - set(rows):
        db.add(KpaPmProject(organization_id=user.organization_id, kpa_id=kpa.id, project_id=pid, created_by=user.id, updated_by=user.id))
    db.flush()
    if before != sorted(wanted):
        record(db, request, user, 'kpa.pm_projects_changed', kpa, {'projects': before}, {'projects': sorted(wanted)})

def listing(db,user):
    role_names={r.id:r.name for r in roles(db,user)}
    units={u.id:(u.name if u.code.startswith('CUSTOM_') else u.code) for u in db.scalars(select(MeasurementUnit).where(MeasurementUnit.organization_id==user.organization_id))}
    business={b.id:b for b in db.scalars(select(BusinessRole).where(BusinessRole.organization_id==user.organization_id))}
    mappings=list(db.scalars(select(RoleKpaMapping).where(RoleKpaMapping.organization_id==user.organization_id,RoleKpaMapping.is_active.is_(True))))
    from app.services.project_kpa import selected_projects
    chosen=selected_projects(db,user.organization_id)
    rows=[]
    for k in db.scalars(select(KpaDefinition).where(KpaDefinition.organization_id==user.organization_id,KpaDefinition.is_active.is_(True)).order_by(KpaDefinition.code)):
        names=sorted({role_names[business[m.role_id].code[4:]] for m in mappings if m.kpa_id==k.id and m.role_id in business and business[m.role_id].code.startswith('SEC_') and business[m.role_id].code[4:] in role_names},key=str.casefold)
        rows.append({'id':k.id,'version':k.version,'evidence_required':k.evidence_required,'evidence_extensions':k.evidence_extensions,'project_wise':bool(k.project_wise),'assign_to_pm':bool(k.assign_to_pm),'pm_scope':k.pm_scope or 'ongoing','pm_projects':sorted(chosen.get(k.id,set())),'DARPAN_DEPT_CODE':k.darpan_dept_code or '', 'DARPAN_DEPT_NAME':k.darpan_dept_name or '', 'KPA_CODE':k.code,'KPA_NAME':k.name,'KPA_UNIT':units.get(k.unit_id,''),'Role':', '.join(names),'roles':names})
    return rows


def personal_plans(db, request, user, cycle):
    """Personal KPA feed: never inherit reviewer or administrator visibility."""
    from app.models import ProjectAssignment, ProjectKpaMapping, Project, EmployeeKpaPlan
    if not user.employee_id or not user.is_active:
        return []
    perf.lock(db, user)
    sync_account(db, request, user, user)  # also materialises per-project KPAs
    from app.services import project_kpa
    project_kpa.safe_sync(db, request, user)  # Project Manager KPAs from Project Monitoring
    pm_plans = project_kpa.employee_plan_ids(db, user.organization_id, user.employee_id)
    pm_kpas = project_kpa.pm_kpa_ids(db, user.organization_id)
    day = perf.today(db, user)
    role_ids = set(db.scalars(select(UserRole.role_id).where(UserRole.user_id == user.id)))
    businesses = list(db.scalars(select(BusinessRole).where(BusinessRole.organization_id == user.organization_id, BusinessRole.is_active.is_(True))))
    allowed_roles = {b.id for b in businesses if b.code.startswith('SEC_') and b.code[4:] in role_ids}
    projects = current_projects(db, user, day)
    mappings = list(db.scalars(select(ProjectKpaMapping).where(ProjectKpaMapping.organization_id == user.organization_id)))
    project_wise = set(db.scalars(select(KpaDefinition.id).where(KpaDefinition.organization_id == user.organization_id, KpaDefinition.project_wise.is_(True))))
    pairs = set(db.execute(select(RoleKpaMapping.role_id, RoleKpaMapping.kpa_id).join(KpaDefinition, KpaDefinition.id == RoleKpaMapping.kpa_id).where(
        RoleKpaMapping.organization_id == user.organization_id, RoleKpaMapping.is_active.is_(True), KpaDefinition.is_active.is_(True))).all())
    rows = []
    for row in perf.plan_rows(db, user, [user.employee_id]):
        if row['effective_from'] > str(day) or (row['effective_to'] and row['effective_to'] < str(day)):
            continue
        if row['effective_from'] > str(cycle.end_date) or (row['effective_to'] and row['effective_to'] < str(cycle.start_date)):
            continue
        if row['id'] in pm_plans:
            rows.append(row)  # Project Manager of this project in Project Monitoring
            continue
        if row['kpa_id'] in pm_kpas:
            continue  # now assigned to each project's Project Manager; the old line stays as history
        if row['role_id'] not in allowed_roles or (row['role_id'], row['kpa_id']) not in pairs:
            continue
        relevant = [m for m in mappings if m.role_id == row['role_id']]
        explicitly_mapped = any(m.is_active and m.kpa_id == row['kpa_id'] and m.project_id == row['project_id'] for m in relevant)
        if row['project_id'] and row['kpa_id'] not in project_wise and not explicitly_mapped:
            continue  # a general KPA copied into a project before project-wise KPAs existed
        if not row['project_id'] and row['kpa_id'] in project_wise:
            continue  # project-wise KPAs show only per assigned project
        if row['project_id']:
            assigned = [p for p in projects if p.project_id == row['project_id']]
            if not assigned:
                continue
            if relevant and not any(m.is_active and m.kpa_id == row['kpa_id'] and m.project_id == row['project_id'] and any(p.role_id == m.project_role_id for p in assigned) for m in relevant):
                continue
        elif any(m.kpa_id == row['kpa_id'] for m in relevant):
            continue
        rows.append(row)
    # Show general role KPAs once when no project-specific instance exists.
    project_kpas = {r['kpa_id'] for r in rows if r['project_id']}
    rows = [r for r in rows if r['project_id'] or r['kpa_id'] not in project_kpas]
    # Multiple current roles can yield the same general KPA. Keep a single line per
    # KPA and project, preferring a line with existing performance data.
    from app.models import KpaFyTarget, MonthlyPerformance, AppraisalPeriod
    plan_ids = [r['id'] for r in rows]
    populated = set(db.scalars(select(MonthlyPerformance.plan_id).join(
        AppraisalPeriod, MonthlyPerformance.period_id == AppraisalPeriod.id).where(
        MonthlyPerformance.plan_id.in_(plan_ids), AppraisalPeriod.cycle_id == cycle.id,
        or_(MonthlyPerformance.actual.is_not(None), MonthlyPerformance.target.is_not(None)))))
    chosen = {}
    for row in rows:
        key = (row['kpa_id'], row['project_id'])
        rank = (row['id'] in populated, row['effective_from'], row['id'])
        if key not in chosen or rank > chosen[key][0]:
            chosen[key] = (rank, row)
    targets = {t.kpa_id: t for t in db.scalars(select(KpaFyTarget).where(
        KpaFyTarget.organization_id == user.organization_id, KpaFyTarget.cycle_id == cycle.id))}
    result = []
    for _, row in chosen.values():
        target = targets.get(row['kpa_id'])
        row['sheet_months'] = list(target.months) if target and target.months else None
        row['sheet_annual'] = str(target.annual) if target and target.annual is not None else None
        result.append(row)
    return result


def sync_evidence_requirement(db, request, user, kpa):
    from app.models import EmployeeKpaPlan
    for plan in db.scalars(select(EmployeeKpaPlan).where(EmployeeKpaPlan.organization_id==user.organization_id, EmployeeKpaPlan.kpa_id==kpa.id)):
        if plan.evidence_required != kpa.evidence_required:
            plan.evidence_required = kpa.evidence_required

            plan.updated_by = user.id
            perf.history(db,request,user,plan,'evidence_requirement_changed','KPA Library attachment requirement changed',{'evidence_required':kpa.evidence_required})
    db.flush()


def remove(db, request, user, key, version):
    """Delete a KPA completely: the KPA, its role/project links, employee KPA lines, monthly
    targets/actuals, annual and role targets and evidence files. Only the audit log keeps a record."""
    from app.services.foundation import scoped, version_check
    perf.admin(user)
    perf.lock(db,user)
    row = scoped(db,KpaDefinition,key,user)
    version_check(row,version)
    purge_kpas(db,request,user,[row])
    return key
