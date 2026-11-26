import { useMemo, useState } from 'react';
import { MenuItem, TablePagination, TextField } from '@mui/material';
import { ArrowDown, ArrowUp, ArrowUpDown, Search } from 'lucide-react';
import type { Person } from './hierarchyState';

type Choice = { id: string; name: string; employee_number?: string; department_id?: string | null; designation?: string; department?: string; status?: string };
type Row = { id: string; name: string; number: string; designation: string; department: string; departmentId: string; manager: string; reports: number; inChart: boolean; status: string };
type Key = 'name' | 'number' | 'designation' | 'department' | 'manager' | 'reports';

/** Complete employee list next to the organisation chart: searchable, filterable, sortable;
 *  a row opens the same employee profile as a chart card. */
export function EmployeeListView({ people, employees, departments, label, onOpen }: {
  people: Person[]; employees: Choice[]; departments: Choice[]; label: (id: string | null) => string; onOpen: (id: string) => void;
}) {
  const [search, setSearch] = useState(''), [department, setDepartment] = useState(''), [chart, setChart] = useState(''), [manager, setManager] = useState('');
  const [sort, setSort] = useState<{ key: Key; asc: boolean }>({ key: 'name', asc: true });
  const [page, setPage] = useState(0), [size, setSize] = useState(25);
  const rows = useMemo<Row[]>(() => {
    const byId = new Map(people.map(p => [p.employee_id, p]));
    return employees.map(e => {
      const p = byId.get(e.id);
      return { id: e.id, name: e.name, number: e.employee_number || '', designation: e.designation || p?.position || '',
        department: e.department || '', departmentId: e.department_id || '', manager: p?.manager_id ? label(p.manager_id) : p ? 'Head of chart' : '',
        reports: people.filter(x => x.manager_id === e.id).length, inChart: !!p, status: e.status || 'Active' };
    });
  }, [people, employees, label]);
  const managers = useMemo(() => Array.from(new Set(rows.map(r => r.manager).filter(Boolean))).sort(), [rows]);
  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = rows.filter(r => (!q || `${r.name} ${r.number} ${r.designation} ${r.department}`.toLowerCase().includes(q))
      && (!department || r.departmentId === department) && (!manager || r.manager === manager)
      && (!chart || (chart === 'in' ? r.inChart : !r.inChart)));
    const dir = sort.asc ? 1 : -1;
    return list.sort((a, b) => sort.key === 'reports' ? (a.reports - b.reports) * dir : String(a[sort.key]).localeCompare(String(b[sort.key]), 'en', { numeric: true, sensitivity: 'base' }) * dir);
  }, [rows, search, department, manager, chart, sort]);
  const head = (key: Key, text: string) => (
    <th aria-sort={sort.key === key ? (sort.asc ? 'ascending' : 'descending') : 'none'}>
      <button type="button" className="employee-list-sort" onClick={() => setSort(s => ({ key, asc: s.key === key ? !s.asc : true }))}>
        {text} {sort.key === key ? (sort.asc ? <ArrowUp size={13}/> : <ArrowDown size={13}/>) : <ArrowUpDown size={13} opacity={.4}/>}
      </button>
    </th>
  );
  const shown = filtered.slice(page * size, page * size + size);
  return <section className="employee-list-view content-card">
    <div className="employee-list-filters">
      <TextField size="small" label="Search name, employee ID, designation" value={search} onChange={e => { setSearch(e.target.value); setPage(0); }} InputProps={{ startAdornment: <Search size={15} style={{ marginRight: 6 }}/> }}/>
      <TextField size="small" select label="Department" value={department} onChange={e => { setDepartment(e.target.value); setPage(0); }}><MenuItem value="">All departments</MenuItem>{departments.map(d => <MenuItem key={d.id} value={d.id}>{d.name}</MenuItem>)}</TextField>
      <TextField size="small" select label="Reporting officer" value={manager} onChange={e => { setManager(e.target.value); setPage(0); }}><MenuItem value="">Any reporting officer</MenuItem>{managers.map(m => <MenuItem key={m} value={m}>{m}</MenuItem>)}</TextField>
      <TextField size="small" select label="Organisation chart" value={chart} onChange={e => { setChart(e.target.value); setPage(0); }}><MenuItem value="">All employees</MenuItem><MenuItem value="in">In the chart</MenuItem><MenuItem value="out">Not yet in the chart</MenuItem></TextField>
    </div>
    <p className="muted employee-list-count">{filtered.length} of {rows.length} employees · click a row to open the employee profile</p>
    <div className="table-scroll"><table className="preview-table employee-list-table"><thead><tr>
      {head('name', 'Employee')}{head('number', 'Employee ID')}{head('designation', 'Designation')}{head('department', 'Department')}{head('manager', 'Reporting officer')}{head('reports', 'Direct reports')}
    </tr></thead><tbody>
      {shown.map(r => <tr key={r.id} tabIndex={0} onClick={() => onOpen(r.id)} onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onOpen(r.id); } }}>
        <td data-label="Employee"><strong>{r.name}</strong>{r.status !== 'Active' && <small className="muted"> · {r.status}</small>}</td>
        <td data-label="Employee ID">{r.number}</td><td data-label="Designation">{r.designation || '—'}</td><td data-label="Department">{r.department || '—'}</td>
        <td data-label="Reporting officer">{r.inChart ? r.manager : <span className="muted">Not in chart</span>}</td><td data-label="Direct reports">{r.reports}</td>
      </tr>)}
      {!shown.length && <tr><td colSpan={6} className="muted" style={{ padding: 20 }}>No employees match these filters.</td></tr>}
    </tbody></table></div>
    <TablePagination component="div" count={filtered.length} page={page} rowsPerPage={size} rowsPerPageOptions={[25, 50, 100]} onPageChange={(_, p) => setPage(p)} onRowsPerPageChange={e => { setSize(Number(e.target.value)); setPage(0); }}/>
  </section>;
}
