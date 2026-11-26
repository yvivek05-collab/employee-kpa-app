import { describe, it, expect } from 'vitest';
import { canMove, chartLayout, stage, undo, redo, type Person, type History } from '../src/modules/performance/hierarchyState';
const person = (employee_id: string, manager_id: string | null): Person => ({ employee_id, manager_id, position: 'Engineer', node_id: null, department_id: null, designation_id: null, project_ids: [], responsibilities: [] });
describe('employee hierarchy changes', () => {
  const people = [person('a', null), person('b', 'a'), person('c', 'b')];
  it('rejects circular and missing managers and allows promoting a subordinate', () => {
    expect(canMove(people, 'a', 'c')).toBe(false);
    expect(canMove(people, 'b', 'b')).toBe(false);
    expect(canMove(people, 'c', 'missing')).toBe(false);
    expect(canMove(people, 'c', null)).toBe(true);
  });
  it('restores reporting edits and clears redo after a new change', () => {
    const start: History = { past: [], present: people, future: [] };
    const next = stage(start, people.map(p => p.employee_id === 'c' ? { ...p, manager_id: 'a' } : p));
    expect(undo(next).present).toEqual(people);
    expect(redo(undo(next)).present).toEqual(next.present);
    expect(stage(undo(next), []).future).toEqual([]);
  });
  it('lays out managers above reports and hides collapsed descendants', () => {
    const layout = chartLayout(people, new Set());
    expect(layout.points.get('a')!.y).toBeLessThan(layout.points.get('b')!.y);
    expect(chartLayout(people, new Set(['b'])).points.has('c')).toBe(false);
  });
});

