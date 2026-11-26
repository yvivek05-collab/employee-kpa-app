"""Resolve dated, published reporting relationships without rewriting employee identity."""
from datetime import datetime
from zoneinfo import ZoneInfo
from sqlalchemy import select, or_, and_, exists, func
from app.models import Organization, StructureVersion, ReportingRelationship, Employee, NodeVersion, OrganizationNode, Position, PositionAssignment


def published_context(db, user):
    organization=db.get(Organization,user.organization_id)
    day=datetime.now(ZoneInfo(organization.timezone)).date()
    from app.models.hierarchy import DeletedStructure
    # A deleted version stays Published in its row (history is kept); it must no longer apply.
    version=db.scalar(select(StructureVersion).where(StructureVersion.organization_id==user.organization_id,StructureVersion.status=='Published',StructureVersion.effective_from<=day,~StructureVersion.id.in_(select(DeletedStructure.structure_id))).order_by(StructureVersion.effective_from.desc(),StructureVersion.number.desc()).limit(1))
    return version,day


def has_direct_reports(db, user, employee_id):
    """True when someone reports to this employee (officer 1 or 2) in the chart in effect."""
    version, day = published_context(db, user)
    if not version:
        return bool(db.scalar(select(Employee.id).where(Employee.organization_id == user.organization_id,
                                                         Employee.reporting_officer_id == employee_id,
                                                         Employee.deleted_at.is_(None)).limit(1)))
    return bool(db.scalar(select(ReportingRelationship.id).where(
        ReportingRelationship.structure_id == version.id, ReportingRelationship.manager_id == employee_id,
        ReportingRelationship.relationship_type == 'REPORTING_OFFICER', ReportingRelationship.effective_from <= day,
        or_(ReportingRelationship.effective_to.is_(None), ReportingRelationship.effective_to >= day)).limit(1)))


def headed_department(db, user):
    """Return the department led by this employee in the current published structure."""
    if not user.employee_id:
        return None, None
    version, day = published_context(db, user)
    if not version:
        return None, None
    department = db.scalar(select(OrganizationNode).join(Employee, Employee.department_id == OrganizationNode.id).where(
        Employee.id == user.employee_id, Employee.organization_id == user.organization_id,
        OrganizationNode.kind == 'department', OrganizationNode.is_active.is_(True)))
    if not department:
        return version, None
    # Standard departments carry generated codes, so a structure node also matches by name.
    nodes = list(db.scalars(select(NodeVersion).where(
        NodeVersion.structure_id == version.id,
        or_(NodeVersion.code == department.code,
            func.lower(func.trim(NodeVersion.name)) == department.name.strip().lower()),
        NodeVersion.is_active.is_(True), NodeVersion.effective_from <= day,
        or_(NodeVersion.effective_to.is_(None), NodeVersion.effective_to >= day))))
    if any(node.head_id == user.employee_id for node in nodes):
        return version, department
    for node in nodes:
        assignment = db.scalar(select(PositionAssignment).join(Position, PositionAssignment.position_id == Position.id).where(
            PositionAssignment.structure_id == version.id, Position.node_id == node.id,
            PositionAssignment.employee_id == user.employee_id, PositionAssignment.assignment_type == 'Primary',
            Position.position_type.in_(['Head of Department', 'Department Head']),
            PositionAssignment.effective_from <= day,
            or_(PositionAssignment.effective_to.is_(None), PositionAssignment.effective_to >= day)))
        if assignment:
            return version, department
    if not nodes:
        # Employee-chart structures have no unit nodes. There, the department head is
        # the department's top person: in the chart, with direct reports, and not
        # reporting to anyone else from the same department.
        from app.models import HierarchyPerson
        people = {p.employee_id: p for p in db.scalars(select(HierarchyPerson).where(HierarchyPerson.structure_id == version.id))}
        me = people.get(user.employee_id)
        if me:
            members = set(db.scalars(select(Employee.id).where(
                Employee.organization_id == user.organization_id, Employee.department_id == department.id,
                Employee.deleted_at.is_(None), Employee.id.in_(people))))
            leads = [p for p in people.values() if p.manager_id == user.employee_id and p.employee_id in members]
            if leads and me.manager_id not in members:
                return version, department
    return version, None


def apply_officers(db,user,rows):
    version,day=published_context(db,user)
    if not version or not rows:return
    by_id={row['id']:row for row in rows}
    relations=db.scalars(select(ReportingRelationship).where(ReportingRelationship.structure_id==version.id,ReportingRelationship.employee_id.in_(by_id),ReportingRelationship.is_primary.is_(True),ReportingRelationship.relationship_type.in_(['REPORTING_OFFICER','REVIEWING_OFFICER']))).all()
    for relation in relations:
        field=relation.relationship_type.lower()+'_id'
        by_id[relation.employee_id][field]=None
    for relation in relations:
        if relation.effective_from<=day and (not relation.effective_to or relation.effective_to>=day):
            by_id[relation.employee_id][relation.relationship_type.lower()+'_id']=relation.manager_id


def reports_filter(db,user,manager_id):
    version,day=published_context(db,user)
    clauses=[]
    for kind,legacy in [('REPORTING_OFFICER',Employee.reporting_officer_id),('REVIEWING_OFFICER',Employee.reviewing_officer_id)]:
        if not version:
            clauses.append(legacy==manager_id);continue
        base=(ReportingRelationship.structure_id==version.id,ReportingRelationship.employee_id==Employee.id,ReportingRelationship.relationship_type==kind,or_(ReportingRelationship.is_primary.is_(True),ReportingRelationship.relationship_type=='REPORTING_OFFICER'))
        configured=exists(select(ReportingRelationship.id).where(*base))
        current=exists(select(ReportingRelationship.id).where(*base,ReportingRelationship.manager_id==manager_id,ReportingRelationship.effective_from<=day,or_(ReportingRelationship.effective_to.is_(None),ReportingRelationship.effective_to>=day)))
        clauses.append(or_(current,and_(~configured,legacy==manager_id)))
    return or_(*clauses)
