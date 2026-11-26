import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { vi, it, expect, afterEach } from 'vitest';
import { AddHierarchyLevel } from '../src/modules/performance/AddHierarchyLevel';
afterEach(() => { cleanup(); vi.clearAllMocks(); });
const { get, put } = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn() }));
vi.mock('../src/api/client', () => ({ get, api: { put }, errorMessage: String }));
it('uses Employee Master names and designations and saves the officer, employee and responsibility', async () => {
  const employees = [
    { id: 'employee', name: 'Asha Sharma', employee_number: '12345', designation: 'Engineer', designation_id: 'eng', department_id: null, status: 'Active' },
    { id: 'officer', name: 'Bina Singh', employee_number: '54321', designation: 'General Manager', designation_id: 'gm', department_id: null, status: 'Active' },
  ];
  get.mockImplementation((url: string) => Promise.resolve(url.endsWith('hierarchy-directory') ? { employees, projects:[{id:'p1',code:'P1',name:'Project One'},{id:'p2',code:'P2',name:'Project Two'}] } : { people: [{employee_id:'officer',manager_id:null,position:'General Manager',project_ids:[],responsibilities:[]}], version: 2 }));
  put.mockResolvedValue({ data: {} });
  const onSaved = vi.fn().mockResolvedValue(undefined);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><AddHierarchyLevel structureId="draft" onClose={() => {}} onSaved={onSaved}/></QueryClientProvider>);
  const employee = await screen.findByRole('combobox', { name: 'Employee SAIL Personal Number / Name' });
  fireEvent.change(employee, { target: { value: '12345' } });
  fireEvent.click(await screen.findByRole('option', { name: 'Asha Sharma - 12345' }));
  expect(screen.getByLabelText('Employee name (Employee Master)')).toHaveValue('Asha Sharma');
  expect(screen.getByLabelText('Designation (Employee Master)')).toHaveValue('Engineer');
  fireEvent.change(screen.getByRole('combobox', { name: 'Reporting officer 1 · SAIL Personal Number / Name' }), { target: { value: 'Bina' } });
  fireEvent.click(await screen.findByRole('option', { name: 'Bina Singh - 54321' }));
  fireEvent.change(screen.getByRole('combobox',{name:'Projects (Project Master)'}),{target:{value:'Project One'}});
  fireEvent.click(await screen.findByRole('option',{name:'P1 · Project One'}));
  fireEvent.change(screen.getByRole('combobox',{name:'Projects (Project Master)'}),{target:{value:'Project Two'}});
  fireEvent.click(await screen.findByRole('option',{name:'P2 · Project Two'}));
  fireEvent.change(screen.getByLabelText('Remarks / Area (optional)'),{target:{value:'Area A'}});
  fireEvent.change(screen.getByLabelText('Area of Responsibility 1'), { target: { value: 'Monitor project milestones' } });
  fireEvent.change(screen.getByLabelText(/Reason for saving/), { target: { value: 'Assign reporting officer' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save & show organisation chart' }));
  await waitFor(() => expect(onSaved).toHaveBeenCalledWith('draft'));
  const payload = put.mock.calls[0][1];
  expect(payload.people).toHaveLength(2);
  expect(payload.people[0]).toMatchObject({ employee_id: 'officer', position: 'General Manager', manager_id: null });
  expect(payload.people[1]).toMatchObject({ employee_id: 'employee', position: 'Engineer', designation_id: 'eng', manager_id: 'officer', project_ids:['p1','p2'], remarks:'Area A', responsibilities: [{ text: 'Monitor project milestones', kpa_ids: [] }] });
});

it('selects the head first without a Top Position checkbox', async () => {
 const employee={id:'head',name:'Head Employee',employee_number:'100',designation:'Manager',designation_id:null,department_id:null,status:'Active'};
 get.mockImplementation((url:string)=>Promise.resolve(url.endsWith('hierarchy-directory')?{employees:[employee],projects:[]}:{people:[],version:1}));
 put.mockResolvedValue({data:{}});
 const onSaved=vi.fn().mockResolvedValue(undefined);
 render(<QueryClientProvider client={new QueryClient()}><AddHierarchyLevel structureId="draft" onClose={()=>{}} onSaved={onSaved}/></QueryClientProvider>);
 fireEvent.change(await screen.findByRole('combobox',{name:'Head Position · SAIL Personal Number / Name'}),{target:{value:'100'}});
 fireEvent.click(await screen.findByRole('option',{name:'Head Employee - 100'}));
 expect(screen.queryByRole('checkbox')).toBeNull();
 fireEvent.click(screen.getByRole('button',{name:'Save & show organisation chart'}));
 await waitFor(()=>expect(onSaved).toHaveBeenCalledWith('draft'));
 expect(put.mock.calls[0][1].people[0]).toMatchObject({employee_id:'head',manager_id:null,secondary_manager_id:null});
});

it('keeps an existing employee responsibilities, KPA links and second officer when adding one more', async () => {
  const employees = [
    { id: 'head', name: 'Head One', employee_number: '1', designation: 'GM', designation_id: null, department_id: null, status: 'Active' },
    { id: 'second', name: 'Second Officer', employee_number: '2', designation: 'DGM', designation_id: null, department_id: null, status: 'Active' },
    { id: 'member', name: 'Member Three', employee_number: '3', designation: 'Engineer', designation_id: null, department_id: null, status: 'Active' },
  ];
  const people = [
    { employee_id: 'head', manager_id: null, position: 'GM', project_ids: [], responsibilities: [] },
    { employee_id: 'second', manager_id: 'head', position: 'DGM', project_ids: [], responsibilities: [] },
    { employee_id: 'member', manager_id: 'head', secondary_manager_id: 'second', position: 'Engineer', project_ids: [], responsibilities: [{ id: 'r1', text: 'Existing duty', kpa_ids: ['k1'] }] },
  ];
  get.mockImplementation((url: string) => Promise.resolve(url.endsWith('hierarchy-directory') ? { employees, projects: [] } : { people, version: 4 }));
  put.mockResolvedValue({ data: {} });
  const onSaved = vi.fn().mockResolvedValue(undefined);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><AddHierarchyLevel structureId="draft" onClose={() => {}} onSaved={onSaved}/></QueryClientProvider>);
  fireEvent.change(await screen.findByRole('combobox', { name: 'Employee SAIL Personal Number / Name' }), { target: { value: 'Member' } });
  fireEvent.click(await screen.findByRole('option', { name: 'Member Three - 3' }));
  expect(screen.getByLabelText('Area of Responsibility 1')).toHaveValue('Existing duty');
  expect(screen.getByRole('combobox', { name: 'Reporting officer 2 · SAIL Personal Number / Name' })).toHaveValue('Second Officer - 2');
  fireEvent.click(screen.getByRole('button', { name: 'Add responsibility' }));
  fireEvent.change(screen.getByLabelText('Area of Responsibility 2'), { target: { value: 'New duty' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save & show organisation chart' }));
  await waitFor(() => expect(onSaved).toHaveBeenCalledWith('draft'));
  const saved = put.mock.calls[0][1].people.find((p: { employee_id: string }) => p.employee_id === 'member');
  expect(saved).toMatchObject({ manager_id: 'head', secondary_manager_id: 'second', responsibilities: [{ id: 'r1', text: 'Existing duty', kpa_ids: ['k1'] }, { text: 'New duty', kpa_ids: [] }] });
});
