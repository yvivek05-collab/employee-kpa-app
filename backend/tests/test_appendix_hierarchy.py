from datetime import date
from decimal import Decimal
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from app.api.v1.monitoring_execution import AppendixRow, appendix_hierarchy, appendix_schedule_date
from app.models import Organization, PmProject, Project, ProjectStatus
from app.services import monitoring_rules as R


def item(name, level, start_month=None, finish_month=None, **kwargs):
    return AppendixRow(name=name, indent_level=level, scope_qty=0, weight=0,
                       start_month=start_month, finish_month=finish_month, **kwargs)


def test_nested_parents_take_child_bounds_and_zero_origin():
    effective = date(2024, 10, 4)
    source = [item('Parent', 0, 9, 9), item('Child', 1, 2, 10), item('Sub-parent', 1), item('Grandchild', 2, 0, Decimal('5.5'))]
    result, origin, children = appendix_hierarchy(source, effective, 1, choose_origin=True)
    assert origin == 1 and children == [[1, 2], [], [3], []]
    assert result[0].start_month == 0 and result[0].finish_month == 10
    assert result[0].start == effective
    assert result[0].finish == appendix_schedule_date(effective, Decimal(10), True, 0)
    assert result[2].start == result[3].start and result[2].finish == result[3].finish
    assert source[0].start_month == 9


def test_zero_and_one_start_have_identical_dates_without_changing_finish():
    effective = date(2024, 10, 4)
    for finish in (Decimal('6'), Decimal('17.5')):
        zero, _, _ = appendix_hierarchy([item('Activity', 0, 0, finish)], effective, 0, choose_origin=True)
        one, _, _ = appendix_hierarchy([item('Activity', 0, 1, finish)], effective, 1, choose_origin=True)
        assert zero[0].start == one[0].start == effective
        assert zero[0].finish == one[0].finish == appendix_schedule_date(effective, finish, True, 1)
    assert appendix_schedule_date(effective, Decimal('6'), True, 0) == date(2025, 4, 3)


def test_parent_includes_legacy_dates_without_a_month_number():
    effective = date(2024, 10, 4)
    rows = [item('Parent', 0), item('Legacy child', 1, start=date(2024, 9, 1), finish=date(2025, 3, 1)), item('Scheduled child', 1, 2, 8)]
    result, _, _ = appendix_hierarchy(rows, effective, 1)
    assert result[0].start == date(2024, 9, 1)
    assert result[0].start_month is None and result[0].finish_month is None
    assert result[0].finish == appendix_schedule_date(effective, Decimal(8), True, 1)


def test_invalid_hierarchy_or_missing_effective_date_is_rejected():
    with pytest.raises(HTTPException):
        appendix_hierarchy([item('Root', 0), item('Skipped level', 2, 1, 2)], date(2024, 10, 4), 1)
    with pytest.raises(HTTPException):
        appendix_hierarchy([item('Root', 0), item('Child', 1, 1, 2)], None, 1)


def test_cleared_nested_dates_do_not_leave_stale_parent_months():
    old = date(2024, 10, 4)
    rows = [item('Root', 0), item('Sub-parent', 1, start=old, finish=old),
            item('Cleared child', 2), item('Scheduled child', 1, 1, 6)]
    result, _, _ = appendix_hierarchy(rows, old, 1)
    assert result[1].start is None and result[1].finish is None
    assert result[0].start_month == 1 and result[0].finish_month == 6


def test_appendix_save_reload_and_plan_include_derived_parent_dates(admin, db):
    org = db.scalar(select(Organization).where(Organization.code == 'DEMO'))
    status = ProjectStatus(organization_id=org.id, code='TREE_TEST', name='Tree test')
    db.add(status); db.flush()
    project = Project(organization_id=org.id, code='TREE_PROJECT', name='Hierarchy test', status_id=status.id,
                      start_date=date(2024, 10, 4), planned_completion_date=date(2027, 10, 4))
    db.add(project); db.flush()
    db.add(PmProject(project_id=project.id, organization_id=org.id, project_no='TREE-001', stage=R.ONGOING,
                     route='corporate', admin_released=True, appendix_month_origin=1))
    db.commit()
    url = f'/api/v1/monitoring/projects/{project.id}/appendix'
    def row(name, level, start, finish):
        return dict(name=name, grp='Test', indent_level=level, scope_qty=0, weight=0, start_month=start, finish_month=finish)
    payload = {'rows': [row('Parent', 0, 9, 9), row('Child A', 1, 1, 6), row('Child B', 1, 2, 29)]}
    saved = admin.put(url, json=payload)
    assert saved.status_code == 200, saved.text
    rows = saved.json()['data']['appendix']
    assert [r['indent_level'] for r in rows] == [0, 1, 1]
    assert (rows[0]['start_month'], rows[0]['finish_month']) == (1.0, 29.0)
    assert (rows[0]['start'], rows[0]['finish']) == ('2024-10-04', '2027-03-03')
    rows[2]['finish_month'] = 35
    changed = admin.put(url, json={'rows': rows})
    assert changed.status_code == 200, changed.text
    assert changed.json()['data']['appendix'][0]['finish'] == '2027-09-03'
    bad = changed.json()['data']['appendix']
    bad[1]['indent_level'] = 2
    refused = admin.put(url, json={'rows': bad})
    assert refused.status_code == 422
    loaded = admin.get(f'/api/v1/monitoring/projects/{project.id}/contracts')
    assert loaded.status_code == 200, loaded.text
    assert loaded.json()['data']['appendix'][0]['finish'] == '2027-09-03'
    plan = admin.post(f'/api/v1/monitoring/projects/{project.id}/scurve', json={'fy':'2026-27', 'kind':'original'})
    assert plan.status_code == 201, plan.text
    parent = next(a for a in plan.json()['data']['activities'] if a['name'] == 'Parent')
    assert (parent['start'], parent['finish']) == ('2024-10-04', '2027-09-03')
