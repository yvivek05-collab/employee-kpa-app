export type Responsibility = { id: string; text: string; kpa_ids: string[] };
export type Person = { employee_id: string; manager_id: string | null; secondary_manager_id?: string | null; remarks?: string | null; designation_changed_at?: string | null; node_id: string | null; department_id: string | null; designation_id: string | null; position: string; project_ids: string[]; responsibilities: Responsibility[]; name?: string; employee_number?: string; manager_name?: string };
export type History = { past: Person[][]; present: Person[]; future: Person[][] };
export function stage(history: History, people: Person[]): History {
  return { past: [...history.past.slice(-49), history.present], present: people, future: [] };
}
export function undo(history: History): History {
  if (!history.past.length) return history;
  return { past: history.past.slice(0, -1), present: history.past.at(-1)!, future: [history.present, ...history.future] };
}
export function redo(history: History): History {
  if (!history.future.length) return history;
  return { past: [...history.past, history.present], present: history.future[0], future: history.future.slice(1) };
}
export function canMove(people: Person[], employee: string, manager: string | null): boolean {
  const parents = new Map(people.map(p=>[p.employee_id,[p.manager_id,p.secondary_manager_id].filter(Boolean) as string[]]));
  const visit=(id:string,path:Set<string>):boolean=>{
    if(path.has(id)||!parents.has(id))return false;
    return (parents.get(id)||[]).every(parent=>visit(parent,new Set([...path,id])));
  };
  return !manager || visit(manager,new Set([employee]));
}
export function chartLayout(people: Person[], collapsed: Set<string>) {
  const ids = new Set(people.map(p => p.employee_id));
  const children = new Map<string | null, Person[]>();
  for (const p of people) {
    const parent = p.manager_id && ids.has(p.manager_id) ? p.manager_id : null;
    children.set(parent, [...(children.get(parent) || []), p]);
  }
  const points = new Map<string, { x: number; y: number }>();
  const visited = new Set<string>(); let leaf = 0;
  const visit = (p: Person, depth: number): number => {
    if (visited.has(p.employee_id)) return 0;
    visited.add(p.employee_id);
    const descendants = collapsed.has(p.employee_id) ? [] : children.get(p.employee_id) || [];
    const xs = descendants.map(child => visit(child, depth + 1));
    const x = xs.length ? (Math.min(...xs) + Math.max(...xs)) / 2 : leaf++ * 214 + 24;
    points.set(p.employee_id, { x, y: depth * 166 + 28 });
    return x;
  };
  for (const root of children.get(null) || []) visit(root, 0);
  return { points, width: Math.max(420, leaf * 214 + 24), height: Math.max(280, ...[...points.values()].map(p => p.y + 156)) };
}
