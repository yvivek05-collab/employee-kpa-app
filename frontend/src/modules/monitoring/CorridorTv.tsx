import { useLayoutEffect, type ReactNode } from "react";
import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Alert, Button, CircularProgress, Dialog, MenuItem, Stack, TextField } from "@mui/material";
import { api, errorMessage, get } from "../../api/client";
import { Card } from "./components";

import { type ProgressData } from "./ActivityProgressTable";
import { Bar, CartesianGrid, ComposedChart, Legend, Line, ReferenceDot, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { fmtDate, pct, num } from "./pm";

import "./corridorCountdown.css";
import { TvRedesign } from "./TvRedesign";
import { GreetingCutout } from "./GreetingCutout";
import { SafetyCard } from "./SafetyCard";
import { useAuth } from "../../context/AuthContext";
import { Layers, Monitor, ListOrdered, Volume2, Users, Search } from "lucide-react";

type DisplayPage = { title: string; text: string; holiday?: string; inSlideshow?: boolean; safety?: boolean; lastLti?: string; birthday?: boolean; template?: number; retirement?: boolean; designation?: string; slideImage?: string; portrait?: string; portraitX?: number; portraitY?: number; portraitZoom?: number; inauguration?: boolean; eventDate?: string; eventTime?: string; inauguratedBy?: string; eventDepartment?: string; projectPhotos?: (string | null)[] };

const holidays = [
  {id:"new-year", name:"New Year", date:"1 January", text:"Wishing everyone a happy, healthy and prosperous New Year."},
  {id:"republic-day", name:"Republic Day", date:"26 January", text:"Celebrating the spirit of our Constitution and the unity of our nation."},
  {id:"independence-day", name:"Independence Day", date:"15 August", text:"Celebrating the freedom, unity and spirit of India."},
  {id:"gandhi-jayanti", name:"Gandhi Jayanti", date:"2 October", text:"Remembering Mahatma Gandhi and his message of truth and non-violence."},
  {id:"diwali", name:"Diwali", date:"", text:"Wishing everyone a joyful and bright Diwali."},
  {id:"holi", name:"Holi", date:"", text:"Wishing everyone a happy and colourful Holi."},
  {id:"eid", name:"Eid", date:"", text:"Wishing everyone peace, joy and happiness on Eid."},
  {id:"durga-puja", name:"Durga Puja", date:"", text:"Warm wishes to everyone on Durga Puja."},
  {id:"christmas", name:"Christmas", date:"25 December", text:"Wishing everyone a joyful Christmas filled with peace and happiness."},
  {id:"guru-nanak-jayanti", name:"Guru Nanak Jayanti", date:"", text:"Warm wishes to everyone on Guru Nanak Jayanti."},
  {id:"makar-sankranti", name:"Makar Sankranti", date:"", text:"Wishing everyone a joyful Makar Sankranti."},
  {id:"raksha-bandhan", name:"Raksha Bandhan", date:"", text:"Warm wishes to everyone on Raksha Bandhan."},
];

function SteelworksNewYearCard({page}: {page: DisplayPage}) {
  const message = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const element = message.current;
    if (!element) return;
    const fit = () => {
      let size = Math.max(8, element.clientWidth / 17);
      element.style.fontSize = `${size}px`;
      while (size > 6 && (element.scrollHeight > element.clientHeight || element.scrollWidth > element.clientWidth)) element.style.fontSize = `${--size}px`;
    };
    const observer = new ResizeObserver(fit);
    observer.observe(element); fit();
    return () => observer.disconnect();
  }, [page.text]);
  return <article className="tv-newyear-steelworks" aria-label="Steelworks New Year card"><div ref={message} className="tv-newyear-message">{page.text}</div></article>;
}

function ProjectsMinesNewYearCard({page}: {page: DisplayPage}) {
  const message = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const element = message.current;
    if (!element) return;
    const fit = () => {
      let size = Math.max(8, element.clientWidth / 30);
      element.style.fontSize = `${size}px`;
      while (size > 6 && (element.scrollHeight > element.clientHeight || element.scrollWidth > element.clientWidth)) element.style.fontSize = `${--size}px`;
    };
    fit();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(fit); observer.observe(element);
    return () => observer.disconnect();
  }, [page.text]);
  return <article className="tv-newyear-projects" aria-label="Projects Mines CMLO New Year card">
    <img src="/branding/new-year-projects-mines-cmlo.jpg" alt="Happy New Year 2027 from Projects, Mines and CMLO, Raurkela Steel Plant"/>
    <div ref={message} className="tv-newyear-projects-message">{page.text}</div>
  </article>;
}

function HolidayCard({page}: {page: DisplayPage}) {
  if (page.holiday === "new-year" && page.template === 1) return <SteelworksNewYearCard page={page} />;
  if (page.holiday === "new-year" && page.template === 2) return <ProjectsMinesNewYearCard page={page} />;
  const holiday = holidays.find(item => item.id === page.holiday);
  const date = page.eventDate && /^\d{4}-\d{2}-\d{2}$/.test(page.eventDate) ? new Date(`${page.eventDate}T00:00:00`).toLocaleDateString("en-IN", {day:"numeric",month:"long",year:"numeric"}) : holiday?.date;
  return <article className="tv-holiday" aria-label={`${page.title} holiday card`}>
    <div className="tv-holiday-inner"><span className="tv-holiday-brand">RAURKELA STEEL PLANT</span>
      {date && <span className="tv-holiday-date">{date}</span>}<h1>{page.title}</h1><div className="tv-holiday-divider" />
      <p>{page.text}</p><span className="tv-holiday-footer">WARM WISHES FROM THE PROJECTS FAMILY</span>
    </div>
  </article>;
}

function InaugurationCard({page}: {page: DisplayPage}) {
  const date = page.eventDate && /^\d{4}-\d{2}-\d{2}$/.test(page.eventDate) ? new Date(`${page.eventDate}T00:00:00`).toLocaleDateString("en-IN", {day:"numeric",month:"long",year:"numeric"}) : page.eventDate;
  const time = page.eventTime && /^\d{2}:\d{2}$/.test(page.eventTime) ? new Date(`2000-01-01T${page.eventTime}:00`).toLocaleTimeString("en-IN", {hour:"numeric",minute:"2-digit",hour12:true}) : page.eventTime;
  return <article className="tv-inauguration" aria-label="Inauguration card preview">
    <main><div className="tv-inauguration-details">
      <header><strong>RAURKELA STEEL PLANT</strong><span>{page.eventDepartment || "INTEGRATED PROJECTS DEPARTMENT"}</span></header>
      <div className="tv-inauguration-banner">Inauguration Ceremony</div>
      <h1>{page.title}</h1><p>{page.text}</p>
      <div className="tv-inauguration-date">{date || "EVENT DATE"} <em>•</em> {time || "EVENT TIME"}</div>
      <div className="tv-inauguration-by"><span>Inaugurated by</span><strong>{page.inauguratedBy && page.inauguratedBy !== "Inauguration by" ? page.inauguratedBy : "Guest of honour"}</strong></div>
    </div><div className="tv-inauguration-photos">{[0,1,2].map(i => <div key={i}>{page.projectPhotos?.[i] ? <img src={page.projectPhotos[i]!} alt={`Project photo ${i+1}`} /> : <span>PROJECT PHOTO {i+1}</span>}</div>)}</div></main>
  </article>;
}

async function readPortrait(file: File, keepTransparency = false) {
  const bitmap = await createImageBitmap(file);
  try {
    const canvas = document.createElement("canvas");
    const scale = Math.min(1, 720 / Math.max(bitmap.width, bitmap.height));
    canvas.width = Math.max(1, Math.round(bitmap.width * scale));
    canvas.height = Math.max(1, Math.round(bitmap.height * scale));
    const context = canvas.getContext("2d");
    if (!context) throw new Error("Image processing unavailable");
    context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    if (keepTransparency && file.type === "image/png") return canvas.toDataURL("image/png");
    return canvas.toDataURL("image/jpeg", 0.82);
  } finally { bitmap.close(); }
}

async function readFullSlide(file: File): Promise<string> {
  if (!["image/png","image/jpeg","image/webp"].includes(file.type))
    throw new Error("Choose a PNG, JPEG or WebP slide.");
  const bitmap = await createImageBitmap(file);
  bitmap.close();
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error("Could not read the image."));
    reader.readAsDataURL(file);
  });
}

function CelebrationCard({page}: {page: DisplayPage}) {
  const area = useRef<HTMLDivElement>(null);
  const personName = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const box = area.current;
    if (!box) return;
    const fit = () => {
      let size = Math.max(12, box.clientWidth / 12);
      box.style.fontSize = size + "px";
      while (size > 1 && box.scrollHeight > box.clientHeight) box.style.fontSize = --size + "px";
    };
    const observer = new ResizeObserver(fit);
    observer.observe(box);
    fit();
    return () => observer.disconnect();
  }, [page.title, page.text, page.designation, page.template]);
  useLayoutEffect(() => {
    const box = personName.current;
    if (!box) return;
    const fit = () => {
      let size = Math.max(8, box.clientWidth / 10);
      box.style.fontSize = `${size}px`;
      while (size > 1 && box.scrollWidth > box.clientWidth) box.style.fontSize = `${--size}px`;
    };
    const observer = new ResizeObserver(fit);
    observer.observe(box); fit();
    return () => observer.disconnect();
  }, [page.title, page.template]);
  return <article className={page.retirement ? `tv-birthday tv-retirement ${page.template ? `tv-retirement-${page.template}` : ""}` : `tv-birthday ${page.template ? `tv-birthday-${page.template}` : ""}`} aria-label={page.retirement ? "Happy retirement" : "Happy birthday"}>
    {page.portrait && <div className="tv-birthday-photo"><img src={page.portrait} alt="Honoree portrait" style={{objectPosition:`${page.portraitX ?? 50}% ${page.portraitY ?? 50}%`, transform:`scale(${page.portraitZoom ?? 1})`, transformOrigin:`${page.portraitX ?? 50}% ${page.portraitY ?? 50}%`}} /></div>}
    {page.retirement && page.template === 1 && <>
      <div className="tv-retirement-happy">Happy</div>
      <div className="tv-retirement-heading">Superannuation</div>
      <div className="tv-retirement-thanks">Thank You for Your<br />Valuable Service</div>
      <div className="tv-retirement-wishes">With Gratitude &amp; Best Wishes<br />from the entire Projects Family.</div>
    </>}
    {page.retirement && page.template === 2 && <>
      <div className="tv-retirement-plant"><img src="/branding/sail-logo.jpg" alt="SAIL" /><span>Raurkela Steel Plant<br />SAIL</span></div>
      <div className="tv-retirement-department">Projects Department</div>
      <div className="tv-retirement-congratulations">Heartfelt Congratulations</div>
      <div className="tv-retirement-onyour">on your</div>
      <div className="tv-retirement-superannuation">Superannuation</div>
      {page.title !== "Happy retirement!" && <div ref={personName} className="tv-retirement-person-name">{page.title}</div>}
      {page.designation && <div className="tv-retirement-person-designation">{page.designation}</div>}
      <div className="tv-retirement-farewell">Thank You</div>
      <div className="tv-retirement-farewell-message">for your exemplary service, ownership,<br />team spirit and valuable contributions<br />to the Projects Department.</div>
      <div className="tv-retirement-next-chapter">Wishing you a joyful and fulfilling<br />second innings, more enriching and<br />rewarding than the first.</div>
    </>}
    <div ref={area} className="tv-birthday-message">
      {!(page.retirement && page.template === 2) && page.title !== (page.retirement ? "Happy retirement!" : "Happy birthday!") && <strong>{page.title}</strong>}
      {page.retirement && page.template !== 2 && page.designation && <span>{page.designation}</span>}
      <div>{page.text}</div>
    </div>
  </article>;
}
function RetirementTemplateChoices({template, onChange}: {template?: number; onChange:(template:number) => void}) {
  const choices = [
    {id:0, name:"Retirement template", image:"/branding/corridor-retirement.png"},
    {id:1, name:"Superannuation template", image:"/branding/retirement-1-clean.png"},
    {id:2, name:"Projects retirement template", image:"/branding/retirement-2-clean.png"},
  ];
  return <div><strong>Retirement template</strong><div className="tv-template-choices">{choices.map(choice => <button type="button" key={choice.id} aria-label={choice.name}
    aria-pressed={(template || 0) === choice.id} onClick={() => onChange(choice.id)}><img src={choice.image} alt={choice.name} /></button>)}</div></div>;
}
function PortraitControls({page, onChange}: {page: DisplayPage; onChange: (patch: Partial<DisplayPage>) => void}) {
  return <div className="tv-portrait-controls" aria-label="Adjust photo">
    <strong>Adjust photo in frame</strong>
    {([['portraitX','Horizontal position',0,100,1,50],['portraitY','Vertical position',0,100,1,50],['portraitZoom','Zoom',1,2.5,0.05,1]] as const).map(([key,label,min,max,step,fallback]) =>
      <label key={key}>{label}<input type="range" min={min} max={max} step={step} value={page[key] ?? fallback} onChange={e => onChange({[key]:Number(e.target.value)})} /></label>)}
    <Button size="small" onClick={() => onChange({portraitX:50,portraitY:50,portraitZoom:1})}>Reset photo position</Button>
  </div>;
}
const announcementTemplates = [
  { name: "Birthday", title: "Happy birthday!", text: "Wishing you a wonderful birthday and a happy year ahead." },
  { name: "Retirement", title: "Happy retirement!", text: "Thank you for your service. We wish you a happy and fulfilling retirement." },
  { name: "Safety", title: "Safety reminder", text: "Follow the safety procedures for your work area and report unsafe conditions." },
];
const projectsRetirementMessage = "A sincere appreciation for your valuable contribution to the successful execution of numerous projects at Raurkela Steel Plant.\n\nYou are one of those rare professionals who preferred to work behind the scenes, yet your dedication, technical insight and unwavering commitment have been instrumental in the successful execution of numerous projects.";
const retirementDefaultMessage = "Thank you for your service. We wish you a happy and fulfilling retirement.";
const chooseRetirementTemplate = (page: DisplayPage, template: number): DisplayPage => ({...page, template, slideImage:undefined,
  text:template === 2 && page.text === retirementDefaultMessage ? projectsRetirementMessage : page.text});
type Slide = { key: string; label: string; project?: ProgressData["projects"][number]; page?: DisplayPage };
const endpoint = "/monitoring/admin/corridor-tv";
type DisplayCharacter = {character: "engineer" | "robot" | "elephant" | "engineer-woman" | "lion" | null; greeting: string};
const characterLibrary = [
  {id:"engineer", name:"Sutradhar engineer", image:"/branding/display-characters/engineer-cutout.png"},
  {id:"robot", name:"Sutradhar robot", image:"/branding/display-characters/robot-cutout.png"},
  {id:"elephant", name:"Sutradhar elephant", image:"/branding/display-characters/elephant-cutout.png"},
  {id:"engineer-woman", name:"Sutradhar woman engineer", image:"/branding/display-characters/engineer-woman-cutout.png"},
  {id:"lion", name:"Sutradhar lion cub", image:"/branding/display-characters/lion-cutout.png"},
] as const;

function progressPeriod(data: ProgressData | undefined) {
  if (!data?.reportMonth) return "Reporting period unavailable";
  const month = data.months.indexOf(data.reportMonth);
  if (month < 0) return data.reportMonth;
  const reportDate = new Date(Date.UTC(Number(data.fy.slice(0, 4)), 3 + month, 1));
  return reportDate.toLocaleDateString("en-IN", {month:"long", year:"numeric", timeZone:"UTC"});
}

function CommissioningCountdown({ name, date }: { name: string; date: string | null }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  // Project milestones have a date only. Allow the full target day in plant time.
  const target = date ? Date.parse(`${date}T00:00:00+05:30`) + 86400000 : NaN;
  const seconds = Math.max(0, Math.ceil((target - now) / 1000));
  const values = [Math.floor(seconds / 86400), Math.floor(seconds / 3600) % 24,
    Math.floor(seconds / 60) % 60, seconds % 60];
  return <header className="tv-countdown">
    <h2>Countdown to commissioning</h2>
    <h3>{name}</h3>
    {Number.isFinite(target) && <div className="tv-clock" role="timer">
      {["Days", "Hours", "Minutes", "Seconds"].map((unit, i) => <div key={unit}>
        <strong>{String(values[i]).padStart(2, "0")}</strong><span>{unit}</span>
      </div>)}
    </div>}
    <div className="tv-target">{date ? `Target commissioning date · ${fmtDate(date)}` : "Target commissioning date unavailable"}
      {target <= now && " · Target date passed"}</div>
  </header>;
}

function ProjectDashboardLegacy({project, data}: {project: ProgressData["projects"][number]; data: ProgressData}) {
  const [activityIndex, setActivityIndex] = useState(0);
  const activityList = useRef<HTMLDivElement>(null);
  useEffect(() => {
    setActivityIndex(0);
    const timer = window.setInterval(() => setActivityIndex(i => Math.min(i + 1, project.activities.length - 1)), 3000);
    return () => window.clearInterval(timer);
  }, [project.id, project.activities.length]);
  useEffect(() => {
    const area = activityList.current;
    const current = area?.querySelector<HTMLElement>('[aria-current="true"]');
    if (area && current) {
      const top = current.offsetTop - area.offsetTop;
      if (top + current.offsetHeight > area.scrollTop + area.clientHeight || top < area.scrollTop)
        area.scrollTo({top:Math.max(0,top), behavior:"smooth"});
    }
  }, [activityIndex]);
  const activity = project.activities[activityIndex];
  const percent = (value: number | null, scope: number) => value == null || !scope ? "—" : `${(value * 100 / scope).toFixed(2)}%`;
  const todayIndex = activity?.daily?.filter(point => point.actual != null).length || 0;
  const monthActual = activity?.monthActual ?? 0;
  const baseline = Math.max(0, (activity?.cumulativeActual ?? 0) - monthActual);
  const balance = Math.max(0, (activity?.scope ?? 0) - (activity?.cumulativeActual ?? 0));
  const deadline = project.expectedFinish ? new Date(project.expectedFinish + "T00:00:00") : null;
  const today = new Date(); today.setHours(0,0,0,0);
  const daysLeft = deadline ? Math.max(0, Math.ceil((deadline.getTime() - today.getTime()) / 86400000)) : null;
  const required = daysLeft && balance ? balance / daysLeft : 0;
  const rate = todayIndex ? monthActual / todayIndex : 0;
  const projectedDays = rate > 0 ? Math.ceil(balance / rate) : null;
  const late = daysLeft != null && projectedDays != null ? Math.max(0, projectedDays - daysLeft) : null;
  const manpowerEntries = Object.values(project.manpowerDaily || {});
  const manpowerAverage = manpowerEntries.length ? manpowerEntries.reduce((sum, value) => sum + value, 0) / manpowerEntries.length : null;
  const manpowerTrend = manpowerAverage && project.manpowerToday != null ? (project.manpowerToday / manpowerAverage - 1) * 100 : null;
  const chartPoints = activity?.daily?.map((point, index) => {
    const day = index + 1;
    const actual = point.actual == null || !activity.scope ? null : baseline + point.actual * activity.scope / 100;
    const remaining = day - todayIndex;
    const previous = index ? activity.daily[index - 1]?.actual : 0;
    const dailyQuantity = point.actual == null || !activity.scope ? null : Math.max(0, (point.actual - (previous || 0)) * activity.scope / 100);
    return {label:point.label, actual, dailyQuantity, manpower:project.manpowerDaily?.[point.label] ?? null, required:day < todayIndex || daysLeft == null ? null : Math.min(activity.scope, activity.cumulativeActual + remaining * required),
      forecast:day < todayIndex || !rate ? null : Math.min(activity.scope, activity.cumulativeActual + remaining * rate)};
  }) || [];
  const reportMonthIndex = data.reportMonth ? data.months.indexOf(data.reportMonth) : -1;
  const reportDate = reportMonthIndex < 0 ? null : new Date(Number(data.fy.slice(0, 4)), 3 + reportMonthIndex, 1);
  const todayPoint = reportDate && reportDate.getFullYear() === today.getFullYear() && reportDate.getMonth() === today.getMonth()
    ? chartPoints[today.getDate() - 1] : undefined;
  const variance = project.planned == null ? "—" : `${(project.actual - project.planned).toFixed(2)} pp`;
  return <section className="tv-dashboard">
    <header className="tv-dashboard-header"><div className="tv-brand"><img src="/branding/sail-logo.jpg" alt="SAIL" /><strong>Steel Authority of India Limited<br/>Raurkela Steel Plant</strong></div><div className="tv-project-title"><strong>{project.name}</strong><span>PROJECT PROGRESS DASHBOARD</span></div><CommissioningCountdown name={project.name} date={project.expectedFinish || project.scheduledFinish}/></header>
    <div className="tv-summary-row"><div className="tv-finish-box">
      <div>Scheduled finish<strong>{fmtDate(project.scheduledFinish)}</strong></div>
      <div>Expected finish<strong className={project.expectedFinish && project.scheduledFinish
        ? project.expectedFinish > project.scheduledFinish ? "tv-negative" : project.expectedFinish === project.scheduledFinish ? "tv-positive" : ""
        : ""}>{fmtDate(project.expectedFinish)}</strong></div>
    </div>
      <div className="tv-progress-strip"><strong>Overall physical progress</strong><span>Plan <b>{pct(project.planned)}</b></span><span>Actual <b>{pct(project.actual)}</b></span><span>Variance <b className={project.planned == null ? "" : project.actual < project.planned ? "tv-negative" : project.actual > project.planned ? "tv-positive" : ""}>{variance}</b></span><small>Through {progressPeriod(data)}</small></div>
      <div className="tv-manpower-summary"><strong>Contractor manpower (DPR)</strong><div><span>Today deployed<b>{project.manpowerToday == null ? "—" : num(project.manpowerToday)}</b></span><span>Monthly average<b>{manpowerAverage == null ? "—" : num(manpowerAverage)}</b></span></div>
        </div></div>
    <div className="tv-dashboard-body tv-activity-layout">
      <section className="tv-activity-list"><h3>Activity-wise progress</h3><div className="tv-table-viewport" ref={activityList}>
        {project.activities.map((item, i) => {
          const actual = item.scope ? Math.min(100, Math.max(0, 100 * item.cumulativeActual / item.scope)) : 0;
          return <div key={item.id} className="tv-activity-item" aria-current={i === activityIndex}>
            <div><strong>{item.group}</strong><br/>{item.name}<small>Scope · {num(item.scope)} {item.uom}</small></div>
            <div className="tv-bar"><span style={{width:`${actual}%`}} /></div><b>{percent(item.cumulativeActual,item.scope)}</b>
          </div>;
        })}
      </div></section>
      {activity && <section className="tv-activity-detail"><h3>{activity.group} · {activity.name} <small>Scope · {num(activity.scope)} {activity.uom}</small></h3>
        <div className="tv-activity-metrics">
          <div>Cumulative plan<strong>{percent(activity.cumulativePlan,activity.scope)}</strong></div>
          <div>Cumulative actual<strong>{percent(activity.cumulativeActual,activity.scope)}</strong></div>
          <div>Variance<strong className={activity.cumulativeActual < activity.cumulativePlan ? "tv-negative" : activity.cumulativeActual > activity.cumulativePlan ? "tv-positive" : ""}>{activity.scope ? `${((activity.cumulativeActual-activity.cumulativePlan)*100/activity.scope).toFixed(2)} pp` : "—"}</strong></div>
          <div>{data.reportMonth} plan<strong>{percent(activity.monthPlan,activity.scope)}</strong></div>
          <div>{data.reportMonth} actual<strong>{percent(activity.monthActual,activity.scope)}</strong></div>
        </div>
        <h3>Daily physical progress & contractor manpower · {progressPeriod(data)} <small className={balance === 0 ? "tv-risk-good" : "tv-risk"}>{balance === 0 ? "Completed" : late == null ? "Forecast unavailable" : late > 0 ? `At risk · ${late} days late at current rate` : "On time at current rate"}</small></h3>
        <div className="tv-recovery-metrics">
          <div>Days left<strong>{daysLeft ?? "—"}</strong><small>Target · {fmtDate(project.expectedFinish)}</small></div>
          <div>Balance quantity<strong>{num(balance)} {activity.uom}</strong><small>{activity.scope ? `${(balance*100/activity.scope).toFixed(2)}%` : "—"}</small></div>
          <div>Required / current<strong>{daysLeft == null ? "—" : num(required)} / {num(rate)}</strong><small>{activity.uom || "Units"}/day</small></div>
          <div>Contractor manpower<strong>{project.manpowerToday == null ? "—" : num(project.manpowerToday)}</strong><small>Monthly average · {manpowerAverage == null ? "—" : num(manpowerAverage)} {manpowerTrend == null ? "" : `· ${manpowerTrend >= 0 ? "+" : ""}${manpowerTrend.toFixed(1)}%`}</small></div>
        </div>
        <div className="tv-recovery-main">
          <div className="tv-recovery-chart"><h4>Actual, required and forecast ({activity.uom || "units"})</h4><div className="tv-graph-space"><ResponsiveContainer width="100%" height="100%"><ComposedChart data={chartPoints} margin={{top:8,right:10,left:0,bottom:0}}>
          <CartesianGrid stroke="#d3e0ec"/><XAxis dataKey="label" tick={{fontSize:10}}/><YAxis yAxisId="quantity" domain={["auto","auto"]} tick={{fontSize:10}}/><YAxis yAxisId="manpower" orientation="right" domain={[0,"auto"]} tick={{fontSize:10,fill:"#780db0"}}/>
          <Tooltip/><Legend wrapperStyle={{fontSize:10}}/><Bar yAxisId="quantity" dataKey="dailyQuantity" name="Daily physical progress" fill="#37b454"/><Bar yAxisId="manpower" dataKey="manpower" name="Daily contractor manpower" fill="#8007ae" isAnimationActive={false}/><Line yAxisId="quantity" dataKey="actual" name="Cumulative actual" stroke="#0756ac" strokeWidth={3} isAnimationActive={false}/>
          {todayPoint?.actual != null && <ReferenceDot yAxisId="quantity" x={todayPoint.label} y={todayPoint.actual} r={6} fill="#0756ac" stroke="white" strokeWidth={2} label={{ value: `Today: ${num(todayPoint.actual)} ${activity.uom || ""}`, position: "top", fill: "#0756ac", fontSize: 12, fontWeight: 700 }} />}
          <Line yAxisId="quantity" dataKey="required" name="Required" stroke="#f28a00" strokeDasharray="5 3" isAnimationActive={false}/>
          <Line yAxisId="quantity" dataKey="forecast" name="Forecast at current rate" stroke="#e21d1d" strokeDasharray="3 3" isAnimationActive={false}/></ComposedChart></ResponsiveContainer></div></div>

        </div>
        <div className="tv-checkpoints"><strong>FY plan vs actual<br/>{percent(activity.fyPlan,activity.scope)} / {percent(activity.fyActual,activity.scope)}</strong><strong>Recovery checkpoints</strong>{[5,10,15,20].filter(d => daysLeft != null && d < daysLeft).slice(0,3).concat(daysLeft == null ? [] : [daysLeft]).map((day,i) => {
          const amount = Math.min(activity.scope, activity.cumulativeActual + required * day);
          const targetDate = new Date(today.getTime() + day * 86400000);
          return <div key={i}>By {targetDate.toLocaleDateString("en-GB",{day:"2-digit",month:"short"})}<b>{num(amount)} {activity.uom}</b><small>+{num(amount-activity.cumulativeActual)} in {day} days</small></div>;
        })}</div>
      </section>}
    </div>
  </section>;
}

function FittedSlide({ children, isProject, duration }: { children: ReactNode; isProject: boolean; duration: number }) {
  const frame = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const area = frame.current;
    const slide = content.current;
    if (!area || !slide) return;
    if (isProject) return;
    const fit = () => {
      if (!area.clientWidth || !area.clientHeight) return;
      const scale = Math.min(1, area.clientWidth / Math.max(1, slide.scrollWidth),
        area.clientHeight / Math.max(1, slide.offsetHeight, slide.scrollHeight));
      slide.style.transform = `scale(${scale})`;
    };
    fit();
    const observer = new ResizeObserver(fit);
    observer.observe(area);
    observer.observe(slide);
    return () => observer.disconnect();
  }, [isProject, duration]);
  return <div className="tv-fit-frame" ref={frame}><div className={isProject ? "tv-fit-content tv-project-content" : "tv-fit-content"} ref={content}>{children}</div></div>;
}

const TV_RESUME_KEY = "corridor-tv-deployment-resume";
function readTvResume(): {selected: string[]; index: number; cardChoices?: Record<string, boolean>} | null {
  try {
    const saved = sessionStorage.getItem(TV_RESUME_KEY);
    sessionStorage.removeItem(TV_RESUME_KEY);
    if (!saved) return null;
    const value = JSON.parse(saved);
    return Array.isArray(value.selected) && value.selected.every((v: unknown) => typeof v === "string") && Number.isInteger(value.index) && value.index >= 0 ? value : null;
  } catch { return null; }
}

export function CorridorTv({management = false}: {management?: boolean}) {
  const auth = useAuth();
  const canArrange = !!auth.user?.super_admin || auth.can("admin.users", true) || (!!auth.user?.tv_only && auth.user.email?.toLowerCase() === "digital");
  const [resume] = useState(readTvResume);
  const [playing, setPlaying] = useState(!!resume);
  const [index, setIndex] = useState(resume?.index ?? 0);
  const [draft, setDraft] = useState<DisplayPage[] | null>(null);
  const [previous, setPrevious] = useState<DisplayPage[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [soundFile, setSoundFile] = useState<File | null>(null);
  const [soundUrl, setSoundUrl] = useState<string | null>(null);
  const [soundMessage, setSoundMessage] = useState("");
  const [soundProgress, setSoundProgress] = useState<number | null>(null);
  const [soundBlocked, setSoundBlocked] = useState(false);
  const [cardSearch, setCardSearch] = useState("");
  const [cardCategory, setCardCategory] = useState("All categories");
  const [previewIndex, setPreviewIndex] = useState<number | null>(null);
  const [greetingFits, setGreetingFits] = useState(true);
  const [characterDraft, setCharacterDraft] = useState<DisplayCharacter>({character:null,greeting:""});
  const [characterNotice, setCharacterNotice] = useState("");
  const characterQuery = useQuery({queryKey:["display-unit", "character"], queryFn:() => get<DisplayCharacter>(`${endpoint}/character`), refetchInterval:playing ? 60000 : false, refetchIntervalInBackground:true});
  useEffect(() => {
    const value = characterQuery.data;
    if (value && !Array.isArray(value) && (value.character === null || characterLibrary.some(item => item.id === value.character))) setCharacterDraft(value);
  }, [characterQuery.data]);
  const activeCharacter = characterLibrary.find(item => item.id === characterQuery.data?.character);
  const audioRef = useRef<HTMLAudioElement>(null);
  const sound = useQuery({queryKey:["display-unit", "sound"], queryFn: async () => {
    const response = await api.get(`${endpoint}/audio`, {responseType:"blob"});
    return response.status === 204 ? null : response.data as Blob;
  }, refetchOnWindowFocus:false});
  useEffect(() => {
    if (!sound.data || !(sound.data instanceof Blob)) { setSoundUrl(null); return; }
    const url = URL.createObjectURL(sound.data);
    setSoundUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [sound.data]);
  const playSound = () => {
    const audio = audioRef.current;
    if (audio && soundUrl) void audio.play().then(() => setSoundBlocked(false)).catch(() => setSoundBlocked(true));
  };
  useEffect(() => { if (playing && soundUrl) playSound(); }, [playing, soundUrl]);
  const query = useQuery({ queryKey: ["pm", "corridor-tv"], queryFn: () => get<DisplayPage[]>(endpoint),
    refetchInterval: playing ? 60000 : false, refetchIntervalInBackground: true });
  const saved = query.data ?? [];
  const progress = useQuery({ queryKey: ["display-unit", "progress"], enabled: query.isSuccess,
    queryFn: async () => ({...await get<ProgressData>("/monitoring/display-unit/progress"), serverReceivedAt: performance.now()}),
    refetchInterval: playing ? 60000 : false, refetchIntervalInBackground: true });
  const projects = progress.data?.projects.filter(project => project.activities.length) ?? [];
  const [selected, setSelected] = useState<Set<string>>(() => new Set(resume?.selected ?? []));
  const [cardChoices, setCardChoices] = useState<Record<string, boolean>>(() => resume?.cardChoices ?? {});
  const [slideOrder, setSlideOrder] = useState<string[]>(() => {
    try { const order = JSON.parse(localStorage.getItem("corridor-tv-slide-order") || "[]"); return Array.isArray(order) ? order.filter((key): key is string => typeof key === "string") : []; }
    catch { return []; }
  });

  const resumeState = useRef({selected, index, cardChoices});
  resumeState.current = {selected, index, cardChoices};
  const [greeting, setGreeting] = useState<{key:string; page:DisplayPage} | null>(null);
  const [holidayDialog, setHolidayDialog] = useState(false);
  const [chosenHolidays, setChosenHolidays] = useState<string[]>([]);
  const projectSlides: Slide[] = projects.map(project => ({
    key: `project:${project.id}`, label: project.name, project,
  }));
  const copies = new Map<string, number>();
  const savedSlides: Slide[] = saved.filter(page => page.inSlideshow !== false).map(page => {
    const content = JSON.stringify([page.title, page.text]);
    const copy = copies.get(content) ?? 0;
    copies.set(content, copy + 1);
    return {key: `saved:${content}:${copy}`, label: page.title, page};
  });
  const cardSelected = (slide: Slide) => !!slide.page && !(slide.page.safety && !slide.page.lastLti) && (cardChoices[slide.key] ?? (slide.page.inSlideshow !== false));
  const chosenSlides = [...projectSlides.filter(slide => selected.has(slide.key)), ...savedSlides.filter(cardSelected)];
  const playlist = [...chosenSlides].sort((a,b) => {
    const ai = slideOrder.indexOf(a.key), bi = slideOrder.indexOf(b.key);
    return (ai < 0 ? Number.MAX_SAFE_INTEGER : ai) - (bi < 0 ? Number.MAX_SAFE_INTEGER : bi);
  });
  const moveSlide = (position: number, direction: number) => {
    const next = playlist.map(slide => slide.key);
    const target = position + direction;
    if (target < 0 || target >= next.length) return;
    [next[position], next[target]] = [next[target], next[position]];
    const all = [...next, ...slideOrder.filter(key => !next.includes(key))];
    setSlideOrder(all);
    try { localStorage.setItem("corridor-tv-slide-order", JSON.stringify(all)); } catch { /* Current order remains available for this session. */ }
  };
  const count = playlist.length;
  const choose = (keys: string[], checked: boolean) => setSelected(current => {
    const next = new Set(current);
    for (const key of keys) {
      if (checked) next.add(key);
      else next.delete(key);
    }
    return next;
  });
  const pages = draft ?? saved;
  const categoryOf = (page: DisplayPage) => page.safety ? "Safety" : page.retirement ? "Retirement" : page.birthday ? "Birthday" : page.inauguration ? "Inauguration" : page.holiday === "new-year" ? "New Year" : page.holiday ? "Festival" : "Announcement";
  const previewPage = previewIndex == null ? undefined : pages[previewIndex];
  const edit = (next: DisplayPage[]) => {
    if (draft === null) setPrevious(saved);
    setDraft(next);
    setMessage("");
  };
  const stop = () => {
    try { sessionStorage.removeItem(TV_RESUME_KEY); } catch { /* storage unavailable */ }
    setPlaying(false);
    audioRef.current?.pause();
    if (audioRef.current) audioRef.current.currentTime = 0;
    setSoundBlocked(false);
    if (document.fullscreenElement) void document.exitFullscreen().catch(() => {});
  };
  const save = async () => {
    setBusy(true);
    try {
      await api.put(endpoint, {pages, previous});
      await query.refetch({throwOnError:true});
      setDraft(null);
      setMessage("Cards and slideshow sequence saved.");
    } catch (e) { setMessage(errorMessage(e)); } finally { setBusy(false); }
  };
  const move = (i: number, offset: number) => {
    const next = [...pages];
    let target = i + offset;
    while (target >= 0 && target < next.length && next[target].inSlideshow === false) target += offset;
    if (target < 0 || target >= next.length) return;
    [next[i], next[target]] = [next[target], next[i]];
    edit(next);
  };
  const position = index % (count || 1);
  const project = playlist[position]?.project;
  const active = playlist[position]?.page;
  const slideKey = playlist[position]?.key;
  useEffect(() => { setGreetingFits(true); }, [slideKey, index]);
  const duration = project ? Math.max(1000, project.activities.length * (progress.data?.tvActivitySeconds ?? 5) * 1000) : 15000;
  useEffect(() => {
    if (!playing || !slideKey || project) return;
    const nextSlide = window.setTimeout(() => setIndex(i => i + 1), duration);
    return () => window.clearTimeout(nextSlide);
  }, [playing, index, slideKey, duration, project]);
  useEffect(() => {
    if (!playing) return;
    let cancelled = false;
    const checkDeployment = async () => {
      try {
        const response = await fetch(window.location.href, {cache:"no-store", credentials:"same-origin"});
        if (!response.ok || !response.headers.get("content-type")?.includes("text/html")) return;
        const html = new DOMParser().parseFromString(await response.text(), "text/html");
        const asset = (doc: Document) => doc.querySelector<HTMLScriptElement>('script[type="module"][src]')?.getAttribute("src");
        const current = asset(document), next = asset(html);
        if (!cancelled && current && next && current !== next) {
          try { sessionStorage.setItem(TV_RESUME_KEY, JSON.stringify({selected:[...resumeState.current.selected], index:resumeState.current.index, cardChoices:resumeState.current.cardChoices})); }
          catch { return; }
          window.location.reload();
        }
      } catch { /* The current display stays available during a network or deployment interruption. */ }
    };
    const timer = window.setInterval(checkDeployment, 60000);
    void checkDeployment();
    return () => { cancelled = true; window.clearInterval(timer); };
  }, [playing]);
  if (query.isLoading) return <CircularProgress />;
  if (query.isError && !draft) return <Alert severity="error">{errorMessage(query.error)}</Alert>;
  return <div className="pm-page" data-page-eyebrow="Digital Display" data-page-title={management ? "Display Management" : "Live Display"}>
    {!management && <audio ref={audioRef} src={soundUrl || undefined} loop preload="auto" />}
    <Card title={management ? "Display Management" : "Live Display"} sub={management ? "Manage content for your display screens." : "Project slides show a fixed summary and scroll long activity tables automatically."}>
      <Stack spacing={2}>
        {progress.isError && <Alert severity="warning">{errorMessage(progress.error)}</Alert>}
        {!management && <fieldset>
          <legend>Projects and cards to show ({selected.size} projects, {savedSlides.filter(cardSelected).length} cards)</legend>
          {projectSlides.length > 0 && <label style={{display:"block",fontWeight:600}}>
            <input type="checkbox" checked={projectSlides.every(slide => selected.has(slide.key))}
              onChange={e => choose(projectSlides.map(slide => slide.key), e.target.checked)} />
            All projects’ physical progress
          </label>}
          {projectSlides.map(slide => <label key={slide.key} style={{display:"block",marginLeft:slide.project ? 20 : 0}}>
            <input type="checkbox" checked={selected.has(slide.key)} onChange={e => {
              choose([slide.key], e.target.checked);
            }} />
            {slide.label}
          </label>)}
          {savedSlides.length > 0 && <div style={{marginTop:8,fontWeight:600}}>Ready for Display</div>}
          {savedSlides.map(slide => <label key={slide.key} style={{display:"block",marginLeft:20}}>
            <input type="checkbox" checked={cardSelected(slide)} disabled={!!slide.page?.safety && !slide.page.lastLti}
              onChange={e => setCardChoices(current => ({...current, [slide.key]:e.target.checked}))} />
            {slide.label || "Untitled card"}
          </label>)}
        </fieldset>}
        {!management && canArrange && playlist.length > 0 && <section aria-label="Display sequence">
          <h3>Display sequence</h3>
          <p className="pm-small pm-muted">Arrange the selected projects and cards for this display. The order is saved in this browser.</p>
          <ol>{playlist.map((slide,i) => <li key={slide.key}>
            {slide.label} {slide.project ? "(project)" : "(card)"}
            <Button aria-label={`Move ${slide.label} up`} disabled={i === 0} onClick={() => moveSlide(i,-1)}>Move up</Button>
            <Button aria-label={`Move ${slide.label} down`} disabled={i === playlist.length - 1} onClick={() => moveSlide(i,1)}>Move down</Button>
          </li>)}</ol>
        </section>}
        {!management && <Button variant="outlined" sx={{alignSelf:"flex-start"}} disabled={!count} onClick={() => {
          playSound(); setIndex(0); setPlaying(true);
          void document.documentElement.requestFullscreen?.().catch(() => {});
        }}>Start TV display</Button>}
        {management && <div className="dm-workspace">
        <nav className="dm-nav" aria-label="Display management sections"><a href="#dm-library">Display cards</a><a href="#dm-sequence">Slideshow sequence</a><a href="#dm-editors">Saved cards</a><a href="#dm-characters">Characters</a><a href="#dm-sound">Sound</a></nav>
        <section id="dm-characters" className="dm-panel dm-characters tv-character-management" aria-label="Display character library">
          <h3><Users size={19}/> Display character library</h3>
          <p className="pm-small pm-muted">Choose a character and greeting for each TV slide. Choose None to remove it.</p>
          {characterQuery.isError && <Alert severity="warning">Could not load the display character settings.</Alert>}
          <div className="tv-character-choices">
            <button type="button" aria-pressed={characterDraft.character === null} onClick={() => setCharacterDraft({...characterDraft,character:null})}>None</button>
            {characterLibrary.map(item => <button type="button" key={item.id} aria-label={item.name} aria-pressed={characterDraft.character === item.id} onClick={() => setCharacterDraft({...characterDraft,character:item.id})}><img src={item.image} alt=""/><span>{item.name}</span></button>)}
          </div>
          {characterDraft.character && <Stack spacing={1} sx={{mt:1,maxWidth:480}}>
            <TextField select label="Occasion" value={holidays.some(item => `Happy ${item.name}!` === characterDraft.greeting) ? characterDraft.greeting : "custom"} onChange={e => setCharacterDraft({...characterDraft,greeting:e.target.value === "custom" ? "" : e.target.value})}>
              {holidays.map(item => <MenuItem key={item.id} value={`Happy ${item.name}!`}>{item.name}</MenuItem>)}<MenuItem value="custom">Custom greeting</MenuItem>
            </TextField>
            <TextField label="Greeting banner" value={characterDraft.greeting} inputProps={{maxLength:120}} onChange={e => setCharacterDraft({...characterDraft,greeting:e.target.value})} />
          </Stack>}
          <div className="pm-actions"><Button variant="contained" disabled={busy || characterQuery.isLoading || (characterDraft.character !== null && !characterDraft.greeting.trim())} onClick={async () => {
            setBusy(true); setCharacterNotice("");
            try {await api.put(`${endpoint}/character`, characterDraft); await characterQuery.refetch({throwOnError:true}); setCharacterNotice("Display character saved.");}
            catch (error) {setCharacterNotice(errorMessage(error));} finally {setBusy(false);}
          }}>Save display character</Button></div>
          {characterNotice && <div role="status">{characterNotice}</div>}
        </section>
        <section id="dm-sound" className="dm-panel dm-sound" aria-label="Display sound">
          <h3><Volume2 size={19}/> Display sound</h3>
          <p className="pm-small pm-muted">Upload an MP3 or WAV audio file. It repeats while the TV display is running.</p>
          {sound.isError && <Alert severity="warning">Could not load the saved display sound.</Alert>}
          <p>{soundUrl ? "A display sound is saved." : "No display sound saved."}</p>
          {soundUrl && <audio controls src={soundUrl} aria-label="Preview display sound" />}
          <div className="pm-actions">
            <Button component="label" disabled={busy}>Choose sound<input hidden type="file" accept="audio/mpeg,audio/wav,audio/x-wav,.mp3,.wav" onChange={e => {setSoundFile(e.target.files?.[0] || null); setSoundMessage("");}} /></Button>
            {soundFile && <span>{soundFile.name}</span>}
            <Button variant="contained" disabled={!soundFile || busy} onClick={async () => {
              if (!soundFile) return;
              setBusy(true); setSoundMessage(""); setSoundProgress(0);
              try {await api.put(`${endpoint}/audio`, soundFile, {headers:{"Content-Type":soundFile.type || "application/octet-stream"}, onUploadProgress:event => {if (event.total) setSoundProgress(Math.round(event.loaded * 100 / event.total));}}); await sound.refetch(); setSoundFile(null); setSoundMessage("Display sound saved.");}
              catch (e) {setSoundMessage(errorMessage(e));} finally {setBusy(false); setSoundProgress(null);}
            }}>Save sound</Button>
            {soundUrl && <Button color="error" disabled={busy} onClick={async () => {
              setBusy(true); setSoundMessage("");
              try {await api.delete(`${endpoint}/audio`); await sound.refetch(); setSoundMessage("Display sound removed.");}
              catch (e) {setSoundMessage(errorMessage(e));} finally {setBusy(false);}
            }}>Remove sound</Button>}
          </div>
          {soundProgress != null && <div role="status">Uploading sound: {soundProgress}%</div>}
          {soundMessage && <div role="status">{soundMessage}</div>}
        </section>
        <section id="dm-library" className="dm-panel dm-library" aria-label="Card library">
        <div className="dm-panel-heading"><div><h3><Layers size={19}/> Card library</h3><p>Create and manage display cards</p></div><div className="dm-top-actions"><a href="/display-unit">Open Live Display</a><Button variant="contained" disabled={!draft || busy || pages.some(p => !p.title.trim() || !p.text.trim() || (!!p.safety && p.inSlideshow !== false && !p.lastLti))} onClick={save}>Save changes</Button></div></div>
        <div className="dm-library-filters"><label><Search size={16}/><input aria-label="Search cards by title" placeholder="Search cards by title..." value={cardSearch} onChange={e => setCardSearch(e.target.value)} /></label><select aria-label="Filter cards by category" value={cardCategory} onChange={e => setCardCategory(e.target.value)}>{["All categories","Safety","Retirement","Birthday","Announcement","Inauguration","New Year","Festival"].map(category => <option key={category}>{category}</option>)}</select></div>
        <div className="dm-new-cards" aria-label="Add a card">
          {announcementTemplates.filter(t => t.name === "Birthday" || t.name === "Retirement").map(t =>
            <Button key={t.name} aria-label={`Add ${t.name.toLowerCase()} card`} className={`dm-card-type dm-type-${t.name.toLowerCase()}`} disabled={draft !== null} onClick={() => setGreeting({key:t.name,page:{title:t.title,text:t.text,birthday:t.name === "Birthday",retirement:t.name === "Retirement"}})}>
              <span>{t.name}</span><small>＋ Add card</small>
            </Button>)}
          <Button aria-label="Add announcement" className="dm-card-type dm-type-announcement" onClick={() => edit([...pages,{title:"Announcement",text:"Announcement",inSlideshow:true}])}><span>Announcement</span><small>＋ Add card</small></Button>
          <Button aria-label="Add New Year card" className="dm-card-type dm-type-newyear" onClick={() => {setChosenHolidays(pages.some(page => page.holiday === "new-year") ? [] : ["new-year"]); setHolidayDialog(true);}}><span>New Year</span><small>＋ Add card</small></Button>
          <Button aria-label="Add festival and holiday cards" className="dm-card-type dm-type-festival" onClick={() => {setChosenHolidays([]); setHolidayDialog(true);}}><span>Festivals</span><small>＋ Add card</small></Button>
          <Button aria-label="Add inauguration card" className="dm-card-type dm-type-inauguration" onClick={() => edit([...pages,{title:"Project name",text:"You are invited to attend the inauguration ceremony.",inauguration:true,eventDepartment:"INTEGRATED PROJECTS DEPARTMENT",eventDate:"",eventTime:"",inauguratedBy:"",inSlideshow:true}])}><span>Inauguration</span><small>＋ Add card</small></Button>
          <Button aria-label="Add safety card" className="dm-card-type dm-type-safety" onClick={() => edit([...pages,{title:"Safety · Lost Time Injury Free",text:"Safety is everyone’s responsibility",safety:true,inSlideshow:true}])}><span>Safety</span><small>＋ Add card</small></Button>
        </div>
        <div className="dm-saved-list">{pages.map((page,i) => ({page,i})).filter(({page}) => page.title.toLowerCase().includes(cardSearch.toLowerCase()) && (cardCategory === "All categories" || categoryOf(page) === cardCategory)).map(({page,i}) => <button type="button" key={i} onClick={() => setPreviewIndex(i)} aria-label={`Preview ${page.title}`} aria-pressed={previewIndex === i}><span>{page.title}</span><small>{categoryOf(page)} · {page.inSlideshow === false ? "Not ready" : "Ready"}</small></button>)}{pages.length === 0 && <p>No saved cards yet. Choose a card type above to create one.</p>}</div>
        </section>
        <section className="dm-panel dm-preview" aria-label="Selected display preview"><div className="dm-panel-heading"><div><h3><Monitor size={19}/> Card preview</h3><p>Preview a selected saved card</p></div></div>
          {previewPage ? <><div className="dm-preview-surface">{previewPage.safety ? <SafetyCard lastLti={previewPage.lastLti} serverTime={progress.data?.serverTime} serverReceivedAt={progress.data?.serverReceivedAt}/> : previewPage.inauguration ? <InaugurationCard page={previewPage}/> : previewPage.holiday ? <HolidayCard page={previewPage}/> : previewPage.slideImage ? <img src={previewPage.slideImage} alt={previewPage.title}/> : (previewPage.birthday || previewPage.retirement) ? <CelebrationCard page={previewPage}/> : <div className="dm-preview-text"><small>{categoryOf(previewPage)}</small><strong>{previewPage.title}</strong><p>{previewPage.text}</p></div>}</div><a href={`#dm-card-${previewIndex}`}>Edit this card</a></> : <div className="dm-preview-empty"><Monitor size={32}/><strong>Select a card to preview</strong><span>Choose a saved card from the library or sequence.</span></div>}
        </section>
        <section id="dm-sequence" className="dm-panel dm-sequence" aria-label="Slideshow sequence"><div className="dm-panel-heading"><div><h3><ListOrdered size={19}/> Slideshow sequence</h3><p>Set the order and choose which cards are ready for display.</p></div></div>
          <div className="dm-table-wrap"><table><thead><tr><th>#</th><th>Card</th><th>Category</th><th>Status</th><th>Actions</th></tr></thead><tbody>{pages.map((page,i) => <tr key={i}><td>{i+1}</td><td><button className="dm-link" onClick={() => setPreviewIndex(i)}>{page.title}</button></td><td><span className="dm-category">{categoryOf(page)}</span></td><td><button className={`dm-status ${page.inSlideshow === false ? "" : "is-ready"}`} aria-label={`${page.inSlideshow === false ? "Mark ready" : "Remove from ready"}: ${page.title}`} disabled={!!page.safety && !page.lastLti && page.inSlideshow === false} onClick={() => edit(pages.map((item,j) => j === i ? {...item,inSlideshow:item.inSlideshow === false} : item))}>{page.inSlideshow === false ? "Not ready" : "Ready"}</button></td><td><div className="dm-row-actions"><button aria-label={`Move ${page.title} up in sequence`} disabled={page.inSlideshow === false || !pages.slice(0,i).some(item => item.inSlideshow !== false)} onClick={() => {move(i,-1); setPreviewIndex(null);}}>↑</button><button aria-label={`Move ${page.title} down in sequence`} disabled={page.inSlideshow === false || !pages.slice(i+1).some(item => item.inSlideshow !== false)} onClick={() => {move(i,1); setPreviewIndex(null);}}>↓</button><a href={`#dm-card-${i}`}>Edit</a></div></td></tr>)}</tbody></table>{!pages.length && <p className="dm-empty">Cards added to the library will appear here.</p>}</div>
        </section>
        <section id="dm-editors" className="dm-panel dm-editors"><h3>Saved cards</h3>
        {message && <div role="status">{message}</div>}
        <fieldset disabled={busy} style={{border:0, padding:0, margin:0}}>
          {[true, false].map(ready => <section key={String(ready)}>
          <h4>{ready ? "Ready for Display" : "Not ready for display"} ({pages.filter(p => (p.inSlideshow !== false) === ready).length})</h4>
          {pages.map((p,i) => (p.inSlideshow !== false) === ready && <Stack id={`dm-card-${i}`} key={i} spacing={1} sx={{mb:2}}>
            {p.safety ? <div className="tv-safety-editor">
              <TextField label={`Page ${i+1} title`} value={p.title} inputProps={{maxLength:100}}
                onChange={e => edit(pages.map((item,j) => j === i ? {...item,title:e.target.value} : item))} />
              <TextField type="date" label="Last LTI date" value={p.lastLti || ""} onChange={e => edit(pages.map((item,j) => j === i ? {...item,lastLti:e.target.value || undefined} : item))} InputLabelProps={{shrink:true}} helperText="Enter the verified last LTI date. Safe hours are elapsed days × 24." />
              <div aria-label="Safety card preview" className="tv-safety-editor-preview"><SafetyCard lastLti={p.lastLti} serverTime={progress.data?.serverTime} serverReceivedAt={progress.data?.serverReceivedAt} /></div>
            </div> : <TextField label={p.retirement ? "Person's name" : `Page ${i+1} title`} value={p.title} inputProps={{maxLength:100}}
              onChange={e => edit(pages.map((item,j) => j === i ? {...item,title:e.target.value} : item))} />}
            {p.retirement && <TextField label="Designation" value={p.designation || ""} inputProps={{maxLength:160}} onChange={e => edit(pages.map((item,j) => j === i ? {...item,designation:e.target.value || undefined} : item))} />}
            {p.inauguration && <>
              <TextField label="Department" value={p.eventDepartment || ""} inputProps={{maxLength:150}} onChange={e => edit(pages.map((item,j) => j === i ? {...item,eventDepartment:e.target.value} : item))} />
              <div className="tv-inauguration-datetime">
                <TextField type="date" label="Event date" InputLabelProps={{shrink:true}} value={p.eventDate && /^\d{4}-\d{2}-\d{2}$/.test(p.eventDate) ? p.eventDate : ""} helperText={p.eventDate && !/^\d{4}-\d{2}-\d{2}$/.test(p.eventDate) ? `Saved: ${p.eventDate}` : undefined} onChange={e => edit(pages.map((item,j) => j === i ? {...item,eventDate:e.target.value} : item))} />
                <TextField type="time" label="Event time" InputLabelProps={{shrink:true}} value={p.eventTime && /^\d{2}:\d{2}$/.test(p.eventTime) ? p.eventTime : ""} helperText={p.eventTime && !/^\d{2}:\d{2}$/.test(p.eventTime) ? `Saved: ${p.eventTime}` : undefined} onChange={e => edit(pages.map((item,j) => j === i ? {...item,eventTime:e.target.value} : item))} />
              </div>
              <TextField label="Inauguration by" value={p.inauguratedBy || ""} inputProps={{maxLength:200}} onChange={e => edit(pages.map((item,j) => j === i ? {...item,inauguratedBy:e.target.value} : item))} />
              <div className="pm-actions">{[0,1,2].map(photoIndex => <span key={photoIndex}><Button component="label">Upload project photo {photoIndex+1}<input hidden type="file" accept="image/jpeg,image/png,image/webp" onChange={async e => {
                const file = e.target.files?.[0]; e.target.value = ""; if (!file) return;
                setBusy(true); try { const photo = await readPortrait(file); const photos = [...(p.projectPhotos || [null,null,null])]; photos[photoIndex] = photo; edit(pages.map((item,j) => j === i ? {...item,projectPhotos:photos} : item)); }
                catch (err) { setMessage(err instanceof Error ? err.message : "Could not read the image."); } finally { setBusy(false); }
              }} /></Button>{p.projectPhotos?.[photoIndex] && <Button onClick={() => { const photos = [...(p.projectPhotos || [])]; photos[photoIndex] = null; edit(pages.map((item,j) => j === i ? {...item,projectPhotos:photos} : item)); }}>Remove photo {photoIndex+1}</Button>}</span>)}</div>
              <div className="tv-inauguration-preview"><InaugurationCard page={p} /></div>
            </>}
            {p.holiday && <><TextField type="date" label="Holiday date (optional)" InputLabelProps={{shrink:true}} value={p.eventDate || ""} helperText="Set the date for this occasion if needed; cards stay in the display until removed." onChange={e => edit(pages.map((item,j) => j === i ? {...item,eventDate:e.target.value || undefined} : item))} />
              {p.holiday === "new-year" && <div><strong>New Year template</strong><div className="tv-template-choices">
                {[{id:0,label:"Classic New Year template",image:""},{id:1,label:"Steelworks New Year 2027 template",image:"/branding/new-year-steelworks.png"},{id:2,label:"Projects Mines CMLO New Year 2027 template",image:"/branding/new-year-projects-mines-cmlo.jpg"}].map(choice => <button type="button" key={choice.id} aria-label={choice.label} aria-pressed={(p.template || 0) === choice.id} onClick={() => edit(pages.map((item,j) => j === i ? {...item,template:choice.id} : item))}>{choice.image ? <img src={choice.image} alt="" /> : <span>Classic New Year</span>}</button>)}
              </div>{(p.template === 1 || p.template === 2) && <small>The year 2027 is part of the artwork. Edit the message below.</small>}</div>}
              <div className="tv-inauguration-preview"><HolidayCard page={p} /></div></>}
            {!p.safety && !p.inauguration && !p.holiday && <div className="pm-actions">
              {(["portrait", "slideImage"] as const).map(field => <span key={field}>
                {p[field] && <img src={p[field]} width={64} alt={field === "portrait" ? "Selected portrait" : "Complete slide preview"} />}
                <Button component="label">{field === "portrait" ? "Upload portrait" : "Upload complete slide"}
                  <input hidden type="file" accept="image/jpeg,image/png,image/webp" onChange={async e => {
                    const file = e.target.files?.[0];
                    e.target.value = "";
                    if (!file) return;
                    setBusy(true);
                    try {
                      const image = await (field === "portrait" ? readPortrait(file, true) : readFullSlide(file));
                      edit(pages.map((item,j) => j === i ? {...item,[field]:image,...(field === "portrait" ? {portraitX:50,portraitY:50,portraitZoom:1} : {})} : item));
                    } catch (err) { setMessage(err instanceof Error ? err.message : "Could not read the image."); }
                    finally { setBusy(false); }
                  }} />
                </Button>
                {p[field] && <Button onClick={() => edit(pages.map((item,j) => j === i ? {...item,[field]:undefined} : item))}>
                  {field === "portrait" ? "Remove portrait" : "Use template"}
                </Button>}
              </span>)}
            </div>}
            {p.retirement && <RetirementTemplateChoices template={p.template} onChange={template => edit(pages.map((item,j) => j === i ? chooseRetirementTemplate(item,template) : item))} />}
            {p.portrait && (p.retirement || p.birthday) && <>
              <PortraitControls page={p} onChange={patch => edit(pages.map((item,j) => j === i ? {...item,...patch} : item))} />
              <div className="tv-inauguration-preview" aria-label="Card preview"><CelebrationCard page={p} /></div>
            </>}
            {!p.safety && <TextField label={p.inauguration ? "Invitation message" : p.birthday ? "Birthday message" : p.retirement ? "Retirement slogan" : p.holiday ? "Greeting message" : "Information"} multiline minRows={2} value={p.text} inputProps={{maxLength:1200}}
              onChange={e => edit(pages.map((item,j) => j === i ? {...item,text:e.target.value} : item))} />}
            <div className="pm-actions">
              <span>{p.inSlideshow === false ? "Not ready for display" : "Ready for Display"}</span>
              <Button disabled={!!p.safety && !p.lastLti && p.inSlideshow === false} onClick={() => edit(pages.map((item,j) => j === i ? {...item,inSlideshow:item.inSlideshow === false} : item))}>{p.inSlideshow === false ? "Mark ready for display" : "Remove from ready"}</Button>
              {p.inSlideshow !== false && <><Button disabled={!pages.slice(0,i).some(item => item.inSlideshow !== false)} onClick={() => move(i,-1)}>Move up</Button>
              <Button disabled={!pages.slice(i+1).some(item => item.inSlideshow !== false)} onClick={() => move(i,1)}>Move down</Button></>}
              <Button color="error" onClick={() => edit(pages.filter((_,j) => j !== i))}>Delete card</Button>
            </div>
          </Stack>)}
          </section>)}
          <div className="pm-actions">

            <Button variant="contained" disabled={!draft || pages.some(p => !p.title.trim() || !p.text.trim() || (!!p.safety && p.inSlideshow !== false && !p.lastLti))} onClick={save}>Save cards and sequence</Button>
            {draft && <Button onClick={async () => {await query.refetch(); setDraft(null); setMessage("");}}>Reload saved pages</Button>}
          </div>
        </fieldset>
        </section>
        </div>}
      </Stack>
    </Card>
    <Dialog open={holidayDialog} onClose={() => setHolidayDialog(false)} fullWidth maxWidth="sm" aria-labelledby="holiday-card-dialog-title">
      <Stack spacing={2} sx={{p:3}}>
        <h2 id="holiday-card-dialog-title">Select holiday cards</h2>
        <p>Selected cards are added to Ready for Display after you save them. Set festival dates on the cards if needed. Cards remain available until you remove them.</p>
        {holidays.map(holiday => {
          const added = pages.some(page => page.holiday === holiday.id);
          return <label key={holiday.id}><input type="checkbox" disabled={added} checked={added || chosenHolidays.includes(holiday.id)} onChange={e => setChosenHolidays(current => e.target.checked ? [...current,holiday.id] : current.filter(id => id !== holiday.id))} /> {holiday.name}{holiday.date ? ` · ${holiday.date}` : ""}{added ? " (already added)" : ""}</label>;
        })}
        <div className="pm-actions"><Button onClick={() => setHolidayDialog(false)}>Cancel</Button>
          <Button variant="contained" disabled={!chosenHolidays.length} onClick={() => {
            edit([...pages,...holidays.filter(item => chosenHolidays.includes(item.id)).map(item => ({title:item.name,text:item.text,holiday:item.id,inSlideshow:true}))]);
            setHolidayDialog(false);
          }}>Add selected cards</Button></div>
      </Stack>
    </Dialog>
    <Dialog open={!!greeting} onClose={() => { if (!busy) setGreeting(null); }} fullWidth maxWidth="sm" aria-label="Personalize greeting">
      {greeting && <Stack spacing={2} sx={{p:3}}>
        <h2>{greeting.page.birthday ? "Birthday greeting" : "Retirement greeting"}</h2>
        {greeting.page.slideImage && <p>A complete slide image is selected. Upload a portrait or edit the message to use the greeting template.</p>}
        <p>Upload a person's photo and edit the message. The preview updates automatically.</p>
        <div className="pm-actions">
        <Button component="label" disabled={busy}>{greeting.page.portrait ? "Change photo" : "Upload photo"}<input hidden type="file" accept="image/jpeg,image/png,image/webp" onChange={async e => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (!file) return;
          setBusy(true);
          try {
            const portrait = await readPortrait(file, true);
            setGreeting(current => current && {...current,page:{...current.page,portrait,portraitX:50,portraitY:50,portraitZoom:1,slideImage:undefined}});
          } catch { setMessage("Could not read the portrait. Choose a JPEG, PNG or WebP image."); }
          finally { setBusy(false); }
        }} /></Button>
        {greeting.page.portrait && <Button disabled={busy} onClick={() => setGreeting(current =>
          current ? {...current, page:{...current.page, portrait:undefined}} : current)}>Remove photo</Button>}
        </div>
        {greeting.page.portrait && <PortraitControls page={greeting.page} onChange={patch => setGreeting(current => current && {...current,page:{...current.page,...patch}})} />}
        {greeting.page.birthday && <div>
          <strong>Birthday template</strong>
          <div className="tv-template-choices">{[1,2,3].map(template => <button type="button" key={template}
            aria-label={`Birthday template ${template}`} aria-pressed={greeting.page.template === template}
            onClick={() => setGreeting({...greeting,page:{...greeting.page,template,slideImage:undefined}})}>
            <img src={`/branding/birthday-${template}.png`} alt={`Birthday template ${template}`} /></button>)}</div>
        </div>}
        {greeting.page.retirement && <RetirementTemplateChoices template={greeting.page.template} onChange={template => setGreeting({...greeting,page:chooseRetirementTemplate(greeting.page,template)})} />}
        <TextField label="Person's name" value={greeting.page.title === "Happy birthday!" || greeting.page.title === "Happy retirement!" ? "" : greeting.page.title}
          onChange={e => setGreeting({...greeting,page:{...greeting.page,title:e.target.value}})} />
        {greeting.page.retirement && <TextField label="Designation" value={greeting.page.designation || ""} inputProps={{maxLength:160}}
          onChange={e => setGreeting({...greeting,page:{...greeting.page,designation:e.target.value || undefined}})} />}
        <TextField label="Message" multiline minRows={3} inputProps={{maxLength:1200}} value={greeting.page.text}
          onChange={e => setGreeting({...greeting,page:{...greeting.page,text:e.target.value,slideImage:undefined}})} />
        <div aria-label="Slide preview">{greeting.page.slideImage
          ? <img className="tv-uploaded-slide" src={greeting.page.slideImage} alt="Complete slide preview" />
          : <CelebrationCard page={greeting.page} />}</div>
        <div className="pm-actions">
          <Button disabled={busy} onClick={() => setGreeting(null)}>Cancel</Button>
          <Button variant="contained" disabled={busy || !greeting.page.text.trim() || !greeting.page.portrait} onClick={async () => {
            setBusy(true); setMessage("");
            try {
              const page = {...greeting.page, inSlideshow:true, title:greeting.page.title.trim() || (greeting.page.birthday ? "Happy birthday!" : "Happy retirement!")};
              await api.put(endpoint, {pages:[...saved,page], previous:saved});
              await query.refetch({throwOnError:true});
              setGreeting(null); setMessage("Card saved and added to the slideshow.");
            } catch (error) { setMessage(errorMessage(error)); }
            finally { setBusy(false); }
          }}>Save card</Button>
        </div>
      </Stack>}
    </Dialog>
    <Dialog fullScreen open={playing} onClose={stop} aria-label="Live Display">
      <div className="tv-display-viewport" style={{height:"100%",boxSizing:"border-box",background:"linear-gradient(110deg,rgba(7,25,47,.75),rgba(7,25,47,.46)), url(/branding/corridor-steel-plant.png) center / cover",color:"white",padding:"1vh 1.5vw",display:"flex",flexDirection:"column",overflow:"hidden",overflowWrap:"anywhere"}}>
        <div style={{display:"flex",justifyContent:"space-between",alignItems:"center"}}>
          <span>{count ? `Page ${position + 1} of ${count}` : ""}</span>
          {soundBlocked && <Button sx={{color:"white"}} onClick={playSound}>Enable sound</Button>}
          <Button sx={{color:"white"}} onClick={stop}>Exit display</Button>
        </div>
        <div className="tv-slide-body"><FittedSlide key={JSON.stringify([slideKey, index])} isProject={!!project} duration={duration}>
        {project && progress.data ? (project.activities.length ? <TvRedesign project={project} data={progress.data} onComplete={() => setIndex(i => i + 1)} greeting={greetingFits && activeCharacter && characterQuery.data?.greeting ? <GreetingCutout character={activeCharacter} greeting={characterQuery.data.greeting}/> : undefined} onGreetingSpaceUnavailable={() => setGreetingFits(false)} /> : <ProjectDashboardLegacy project={project} data={progress.data} />) : active?.safety ? <SafetyCard lastLti={active.lastLti} serverTime={progress.data?.serverTime} serverReceivedAt={progress.data?.serverReceivedAt} /> : active?.inauguration ? <InaugurationCard page={active} /> : active?.holiday ? <HolidayCard page={active} /> : active?.slideImage ? <img className="tv-uploaded-slide" src={active.slideImage} alt={active.title} /> : (active?.birthday || active?.retirement) ? <CelebrationCard page={active} /> : <>
        <h1 style={{fontSize:"clamp(28px, 4vw, 80px)",marginBottom:"1vh"}}>{active?.title ?? "No display pages"}</h1>
        <div style={{whiteSpace:"pre-wrap",fontSize:active && active.text.length > 500 ? "clamp(16px, 2.6vmin, 40px)" : "clamp(20px, 3.6vmin, 60px)"}}>{active?.text}</div></>}
        </FittedSlide>{(!project || !project.activities.length || !greetingFits) && activeCharacter && characterQuery.data?.greeting && <aside className="tv-character-banner" key={`greeting:${slideKey}:${index}`}><GreetingCutout character={activeCharacter} greeting={characterQuery.data.greeting}/></aside>}</div>
      </div>
    </Dialog>
  </div>;
}
