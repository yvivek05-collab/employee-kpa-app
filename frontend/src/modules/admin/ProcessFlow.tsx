import { useState } from 'react';
import { Button, Tabs, Tab } from '@mui/material';
import { Link } from 'react-router-dom';
import './ProcessFlow.css';

type Step = { id:string; title:string; subtitle:string; x:number; y:number; rules:string[]; path?:string };
type Flow = { label:string; steps:Step[]; edges:[string,string,string?][] };
const flows:Flow[]=[
 {label:'Employee to KPA',steps:[
 {id:'employee',title:'Employee Master',subtitle:'SAIL No. · Name · Designation',x:30,y:30,path:'/admin/employees',rules:['Employee Master supplies employee identity, department and designation to related screens.','SAIL Personal Number is the employee login ID.']},
 {id:'role',title:'Role Creation',subtitle:'Create and save custom roles',x:385,y:30,path:'/admin/accounts',rules:['Enter a role name and save.','Only created custom roles appear in assignment lists. Admin can delete custom roles.']},
 {id:'library',title:'KPA Library',subtitle:'KPA name · Role · Attachment',x:740,y:30,path:'/performance/directory',rules:['Assign KPAs to created roles.','Attachment Required makes valid evidence mandatory before submission.']},
 {id:'assign',title:'Assign Role to Employee',subtitle:'Employee + selected custom role',x:385,y:180,path:'/admin/accounts',rules:['Select the employee and role, then save.','KPA roles apply personal access automatically. Review roles (Reporting Officer, Department Head) allow approving other employees.','The first password is the SAIL Personal Number; the employee must set a new one at first sign-in.','Remove a role from one employee in Manage roles. Saved KPA records are kept.']},
 {id:'projects',title:'Project Assignments',subtitle:'Project Master + employee allocation',x:30,y:330,rules:['Project-specific KPAs use active project allocations and applicable mappings.','Selecting a project in the organisation chart does not create this allocation.']},
 {id:'personal',title:'Personal KPA',subtitle:'Eligible KPAs for the signed-in employee',x:385,y:330,path:'/workspace/kpa',rules:['KPAs are filtered by assigned roles, active mappings and effective dates.','Project-specific entries also depend on valid project assignments.','The table remains visible when no KPAs are assigned.']},
 {id:'target',title:'Monthly Target',subtitle:'Target must exist before actuals',x:740,y:330,rules:['An administrator sets the monthly target.','Actual updates require an open cycle and an eligible reporting period.']},
 {id:'update',title:'KPA Update',subtitle:'Enter actuals and upload evidence',x:385,y:480,path:'/workspace/monthly-update',rules:['Enter actual achievement for each changed KPA.','Checked Attachment Required: upload at least one current, non-rejected file.','Save persists and submits the changed entries for review.']}
 ],edges:[['employee','assign'],['role','assign'],['library','assign'],['assign','personal'],['projects','personal'],['target','personal'],['personal','update']]},
 {label:'Submission & review',steps:[
 {id:'target',title:'Monthly Target Exists',subtitle:'Open cycle · Eligible month',x:30,y:30,rules:['Employees can update from period start through the fifth day after month-end.','Administrative corrections use a separate controlled path.']},
 {id:'actual',title:'Enter Actuals',subtitle:'Validate values and explanations',x:385,y:30,rules:['Value type and configured validation rules must pass.','A configured variance threshold can require an explanation.']},
 {id:'evidence',title:'Attachment Required?',subtitle:'Yes: valid file · No: optional',x:740,y:30,rules:['Required evidence must be present and not rejected.','Unsupported, empty or oversized files are rejected.']},
 {id:'submit',title:'Save & Submit',subtitle:'Stored monthly update',x:740,y:180,rules:['The update and submission are saved to the database.','Stale edits and duplicate monthly entries are rejected.']},
 {id:'review',title:'Authorised Review',subtitle:'Reporting scope + approval permission',x:385,y:180,rules:['A reporting relationship alone does not grant approval rights.','Reviewers cannot approve their own submissions.']},
 {id:'return',title:'Return for Correction',subtitle:'Reason required',x:30,y:330,rules:['Reviewer supplies correction remarks.','Employee corrects actuals/evidence and resubmits within the permitted workflow.']},
 {id:'approve',title:'Approve',subtitle:'Verify current evidence',x:740,y:330,rules:['Required evidence must exist. All current evidence must be verified.','Approval records the workflow event and locks the target.']},
 {id:'report',title:'KPA & Reports',subtitle:'Saved results and audit history',x:740,y:480,rules:['Stored results feed eligible KPA views and reports.','Authorised corrections preserve workflow history.']}
 ],edges:[['target','actual'],['actual','evidence'],['evidence','submit'],['submit','review'],['review','return','Return'],['return','actual','Resubmit'],['review','approve','Approve'],['approve','report']]},
 {label:'Organisation structure',steps:[
 {id:'master',title:'Employee Master',subtitle:'Employee and reporting-officer lookup',x:30,y:30,path:'/admin/employees',rules:['Employees and designation details come from Employee Master.']},
 {id:'draft',title:'Create Draft Chart',subtitle:'Select head · Add hierarchy levels',x:385,y:30,path:'/admin/structure',rules:['Exactly one head; the head has no reporting officer.','Other employees need one primary officer and may have a second distinct officer.','Duplicate employees and circular reporting are blocked.']},
 {id:'save',title:'Save Structure',subtitle:'Persist a dated draft version',x:740,y:30,rules:['Saving stores the chart in the database before approval.','Existing versions and change history are retained.']},
 {id:'submit',title:'Submit for Approval',subtitle:'Draft → Pending Approval',x:740,y:180,rules:['Submission changes the saved version status to Pending Approval.','Current approval actions are administrator-only.']},
 {id:'approve',title:'Administrator Approval',subtitle:'Pending Approval → Approved',x:385,y:180,rules:['Approval stores Approved status and the approver. Audit history records the event time.','Top-position/delegate routing is not yet implemented.']},
 {id:'return',title:'Return to Draft',subtitle:'Revise and submit again',x:30,y:330,rules:['Rejection returns the version to Draft for editing.']},
 {id:'publish',title:'Publish Version',subtitle:'Separate action after approval',x:385,y:330,rules:['Publishing validates the structure and effective date.','Approved status alone does not activate reporting relationships.']},
 {id:'effective',title:'Effective Reporting',subtitle:'Published chart drives officer lookup',x:385,y:480,rules:['The latest Published version effective today supplies reporting relationships.','Reviewer permissions are checked separately.']}
 ],edges:[['master','draft'],['draft','save'],['save','submit'],['submit','approve'],['approve','return','Reject'],['return','draft'],['approve','publish','Approve'],['publish','effective']]}
];
export function ProcessFlow(){
 const [index,setIndex]=useState(0),[selected,setSelected]=useState('employee');
 const flow=flows[index], detail=flow.steps.find(s=>s.id===selected)||flow.steps[0];
 return <section className="system-process"><div className="page-heading"><div><h1>System Settings</h1><p className="muted">Process flow · Select a step to see its rules and data connections.</p></div></div>
 <div className="content-card"><Tabs value={index} onChange={(_,value:number)=>{setIndex(value);setSelected(flows[value].steps[0].id);}} variant="scrollable" scrollButtons="auto" aria-label="Process flows">{flows.map(f=><Tab key={f.label} label={f.label}/>)}</Tabs>
 <div className="process-canvas"><svg viewBox="0 0 1060 610" role="group" aria-label={`${flow.label} process flow`}><defs><marker id="process-arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0 0 L8 4 L0 8 Z" fill="#8f9bab"/></marker></defs>
 {flow.edges.map(([from,to,label],i)=>{const a=flow.steps.find(s=>s.id===from)!,b=flow.steps.find(s=>s.id===to)!;const horizontal=a.y===b.y;const x1=horizontal?(a.x<b.x?a.x+280:a.x):a.x+140,y1=horizontal?a.y+44:(a.y<b.y?a.y+88:a.y),x2=horizontal?(a.x<b.x?b.x:b.x+280):b.x+140,y2=horizontal?b.y+44:(a.y<b.y?b.y:b.y+88);return <g key={i}><path d={horizontal?`M${x1} ${y1} H${x2}`:`M${x1} ${y1} V${(y1+y2)/2} H${x2} V${y2}`} fill="none" stroke="#8f9bab" strokeWidth="2" markerEnd="url(#process-arrow)"/>{label&&<text x={(x1+x2)/2+7} y={(y1+y2)/2-7} className="process-edge-label">{label}</text>}</g>;})}
 {flow.steps.map((s,i)=><g key={s.id} role="button" aria-label={s.title} aria-pressed={selected===s.id} tabIndex={0} onClick={()=>setSelected(s.id)} onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();setSelected(s.id);}}} className={`process-step ${selected===s.id?'selected':''}`}><rect x={s.x} y={s.y} width="280" height="88" rx="10"/><text x={s.x+16} y={s.y+25} className="process-number">STEP {i+1}</text><text x={s.x+16} y={s.y+47} className="process-title">{s.title}</text><text x={s.x+16} y={s.y+69} className="process-subtitle">{s.subtitle}</text></g>)}
 </svg></div><div className="process-detail" aria-live="polite"><div><h2>{detail.title}</h2><ul>{detail.rules.map(rule=><li key={rule}>{rule}</li>)}</ul></div>{detail.path&&<Button component={Link} to={detail.path} variant="outlined">Open screen</Button>}</div></div></section>;
}
