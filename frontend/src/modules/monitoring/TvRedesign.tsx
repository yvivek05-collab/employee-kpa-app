import { useEffect, useRef, useState, type ReactNode } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, XAxis, YAxis } from "recharts";
import { BarChart3, Users, Coins, CalendarDays, Layers, Target, TriangleAlert, Settings, HardHat, Truck, Wrench, Package, Cable, BrickWall, Flame, Factory, ClipboardList, ChevronLeft, ChevronRight, Pause, Play, type LucideIcon } from "lucide-react";
import type { ProgressData } from "./ActivityProgressTable";
import { fmtDate, num, pct } from "./pm";
import "./tvRedesign.css";
import { DelayReasonDisplay, reasonText } from "./DelayReason";

type Project = ProgressData["projects"][number];
const ratio = (actual: number | null, plan: number | null) => actual == null || plan == null || plan <= 0 ? null : 100 * actual / plan;
const label = (n: number | null) => n == null ? "-" : `${n.toFixed(0)}% of plan`;

/** Choose an icon from the actual activity description; unknown activities use a neutral symbol. */
function activityIcon(group: string, name: string): LucideIcon {
  const text = `${group} ${name}`.toLowerCase();
  if (/design|engineer/.test(text)) return Settings;
  if (/civil|rcc|foundation|piling/.test(text)) return HardHat;
  if (/refractor|furnace/.test(text)) return Flame;
  if (/brick|masonry/.test(text)) return BrickWall;
  if (/electrical|cable/.test(text)) return Cable;
  if (/erection|installation/.test(text)) return Wrench;
  if (/supply|delivery/.test(text)) return Truck;
  if (/purchase|procurement|order/.test(text)) return ClipboardList;
  if (/commission/.test(text)) return Factory;
  return Package;
}

export function TvRedesign({project, data, onComplete, greeting, onGreetingSpaceUnavailable}: {project: Project; data: ProgressData; onComplete: () => void; greeting?: ReactNode; onGreetingSpaceUnavailable?: () => void}) {
  const activitySeconds = data.tvActivitySeconds && data.tvActivitySeconds >= 1 && data.tvActivitySeconds <= 300 ? data.tvActivitySeconds : 5;
  const [index, setIndex] = useState(0);
  const [paused, setPaused] = useState(false);
  const currentTime = () => {
    const server = Date.parse(data.serverTime || "");
    return Number.isFinite(server) && data.serverReceivedAt != null ? server + Math.max(0, performance.now() - data.serverReceivedAt) : Date.now();
  };
  const [now, setNow] = useState(currentTime);
  const list = useRef<HTMLDivElement>(null);
  const greetingSlot = useRef<HTMLDivElement>(null);
  useEffect(() => { setIndex(0); setPaused(false); }, [project.id]);
  const onCompleteRef = useRef(onComplete);
  onCompleteRef.current = onComplete;
  useEffect(() => {
    if (paused || !project.activities.length) return;
    const timer = window.setTimeout(() => {
      if (index >= project.activities.length - 1) onCompleteRef.current();
      else setIndex(index + 1);
    }, activitySeconds * 1000);
    return () => window.clearTimeout(timer);
  }, [index, paused, project.id, project.activities.length, activitySeconds]);
  useEffect(() => { setNow(currentTime()); const timer = window.setInterval(() => setNow(currentTime()), 1000); return () => window.clearInterval(timer); }, [data.serverTime, data.serverReceivedAt]);
  useEffect(() => { const area = list.current; const selected = area?.querySelector<HTMLElement>('[aria-current="true"]'); if (area && selected && (selected.offsetTop < area.scrollTop || selected.offsetTop + selected.offsetHeight > area.scrollTop + area.clientHeight)) area.scrollTo({top:selected.offsetTop, behavior:"smooth"}); }, [index]);
  useEffect(() => {
    const slot = greetingSlot.current;
    if (!slot || !onGreetingSpaceUnavailable) return;
    const check = () => {
      const bounds = slot.getBoundingClientRect();
      if (bounds.width > 0 && bounds.height > 0 && (bounds.width < 80 || bounds.height < 80)) onGreetingSpaceUnavailable();
    };
    check();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(check);
    observer.observe(slot);
    return () => observer.disconnect();
  }, [greeting, onGreetingSpaceUnavailable, index]);
  const activity = project.activities[index];
  const SelectedActivityIcon = activity ? activityIcon(activity.group, activity.name) : Package;
  const target = project.scheduledFinish ? Date.parse(`${project.scheduledFinish}T00:00:00+05:30`) + 86400000 : NaN;
  const remaining = Number.isFinite(target) ? Math.max(0, Math.floor((target - now) / 1000)) : null;
  const clock = remaining == null ? ["—", "—", "—", "—"] : [Math.floor(remaining / 86400), Math.floor(remaining / 3600) % 24, Math.floor(remaining / 60) % 60, remaining % 60].map(v => String(v).padStart(2,"0"));
  const manpower = Object.values(project.manpowerDaily || {});
  const average = manpower.length ? manpower.reduce((a,b) => a+b,0) / manpower.length : null;
  const delay = project.expectedFinish && project.scheduledFinish ? Math.round((Date.parse(project.expectedFinish) - Date.parse(project.scheduledFinish)) / 86400000) : null;
  // Date-only milestones remain open through the end of the day in plant time.
  const expectedTarget = project.expectedFinish ? Date.parse(`${project.expectedFinish}T00:00:00+05:30`) + 86400000 : NaN;
  const expectedRemaining = Number.isFinite(expectedTarget) ? Math.max(0, Math.floor((expectedTarget - now) / 1000)) : null;
  const expectedClock = expectedRemaining == null ? null : [Math.floor(expectedRemaining / 86400), Math.floor(expectedRemaining / 3600) % 24, Math.floor(expectedRemaining / 60) % 60, expectedRemaining % 60].map(value => String(value).padStart(2,"0"));
  const daily = activity?.daily.map((p,i,arr) => ({day:p.label, actual:p.actual == null ? null : Math.max(0, (p.actual - (i ? arr[i-1].actual ?? 0 : 0)) * activity.scope / 100)})) || [];
  const days = daily.length || 1;
  const dailyTarget = (activity?.monthPlan ?? 0) / days;
  const dayIndex = activity?.daily.filter(p => p.actual != null).length || 0;
  const monthRemaining = Math.max(0, days - dayIndex);
  const monthBalance = activity?.monthPlan == null || activity.monthActual == null ? null : Math.max(0, activity.monthPlan - activity.monthActual);
  const required = monthRemaining && monthBalance != null ? monthBalance / monthRemaining : null;
  const alerts = project.activities.filter(a => !(a.scope > 0 && a.cumulativeActual >= a.scope) && a.monthPlan != null && a.monthPlan > 0 && (a.monthActual ?? 0) < a.monthPlan).slice(0,3);
  const cards = activity ? [
    {title:`MONTH TO DATE · ${data.reportMonth ?? "—"}`, actual:activity.monthActual, plan:activity.monthPlan, style:"month"},
    {title:`FY ${data.fy}`, actual:activity.fyActual, plan:activity.fyPlan, style:"year"},
    {title:"CUMULATIVE", actual:activity.cumulativeActual, plan:activity.cumulativePlan, style:"cumulative"},
  ] : [];
  return <section className="tvr-root">
    <header className="tvr-header"><div className="tvr-identity"><img src="/branding/sail-logo.jpg" alt="SAIL"/><div><small>ROURKELA STEEL PLANT – PROJECTS</small><strong>{project.name}</strong><span>REPORT · {new Date(now).toLocaleString("en-IN", {timeZone:"Asia/Kolkata",dateStyle:"medium",timeStyle:"medium"})}</span></div></div><div className="tvr-clock"><small>COUNTDOWN TO SCHEDULED COMMISSIONING · {fmtDate(project.scheduledFinish)}</small><div>{clock.map((v,i)=><span key={i}><b>{v}</b>{["DAYS","HRS","MIN","SEC"][i]}</span>)}</div></div></header>
    <div className="tvr-summary"><article><small><BarChart3 className="tvr-icon"/> OVERALL PHYSICAL PROGRESS</small><b>{pct(project.actual)}</b><span>Plan {pct(project.planned)} · Variance <b className={project.planned == null ? "" : project.actual >= project.planned ? "tvr-green" : "tvr-red"}>{project.planned == null ? "—" : `${project.actual >= project.planned ? "▲" : "▼"} ${Math.abs(project.actual-project.planned).toFixed(2)} pp`}</b></span></article><article><small><Users className="tvr-icon"/> MANPOWER · WHOLE PROJECT</small><b>{project.manpowerToday == null ? "—" : num(project.manpowerToday)}</b><span>Today deployed · Month avg {average == null ? "—" : num(average)} · Peak {manpower.length ? num(Math.max(...manpower)) : "—"}</span></article><article><small><Coins className="tvr-icon tvr-gold"/> CAPEX · ₹ CR</small><b>{project.capexActual == null ? "" : num(project.capexActual)}</b><span>{project.capexActual == null ? "" : `Actual · FY ${data.fy}`}</span></article>
      <article className={`tvr-commissioning ${delay != null && delay > 0 ? "is-delayed" : ""}`}>
        <div className="tvr-commissioning-header"><small><CalendarDays className="tvr-icon"/> COMMISSIONING STATUS</small>{delay != null && <span className={`tvr-commissioning-badge ${delay > 0 ? "is-delayed" : "is-on-time"}`}>● {delay > 0 ? "DELAYED" : "ON SCHEDULE"}</span>}</div>
        <b className={`tvr-commissioning-status ${delay != null && delay > 0 ? "tvr-red" : "tvr-green"}`}>{delay == null ? "—" : delay > 0 ? `+${delay} DAYS DELAYED` : "On schedule"}</b>
        <div className="tvr-commissioning-details"><div><small>EXPECTED FINISH</small><b>{fmtDate(project.expectedFinish)}</b></div>
          {delay != null && delay > 0 && expectedClock && <div className="tvr-expected-countdown" role="timer" aria-label="Countdown to expected finish"><small>COUNTDOWN TO FINISH</small>{expectedRemaining === 0 ? <span>Expected finish date passed</span> : <div className="tvr-expected-clock">{expectedClock.map((value,i) => <b key={i}>{value}{["D","H","M","S"][i]}</b>)}</div>}</div>}
        </div>
      </article></div>
    <div className="tvr-content"><main className="tvr-main">{activity && <><div className="tvr-active"><b>{String(index+1).padStart(2,"0")}<small>/{String(project.activities.length).padStart(2,"0")}</small></b><SelectedActivityIcon className="tvr-selected-icon"/><div><strong>{activity.group} · {activity.name}</strong><span>Scope {num(activity.scope)} {activity.uom} · {activity.scope ? (activity.cumulativeActual*100/activity.scope).toFixed(1) : "—"}% done · balance {num(Math.max(0,activity.scope-activity.cumulativeActual))}</span></div><div className="tvr-slide-controls"><div className="tvr-dots" aria-label={`Activity ${index + 1} of ${project.activities.length}`}>{project.activities.map((item,i)=><span key={item.id} className={i === index ? "active" : ""}/>)}</div><button type="button" aria-label="Previous activity" onClick={() => setIndex(i => Math.max(0,i-1))}><ChevronLeft/></button><button type="button" aria-label={paused ? "Resume activity rotation" : "Pause activity rotation"} onClick={() => setPaused(p => !p)}>{paused ? <Play/> : <Pause/>}</button><button type="button" aria-label="Next activity" onClick={() => index < project.activities.length - 1 ? setIndex(index+1) : onCompleteRef.current()}><ChevronRight/></button></div><div className="tvr-slide-track"><i key={`${activity.id}-${index}`} style={{animationPlayState:paused ? "paused" : "running", animationDuration:`${activitySeconds}s`}}/></div></div><div className="tvr-cards">{cards.map(c => { const r=ratio(c.actual,c.plan); const completed=c.style === "cumulative" && activity.scope > 0 && activity.cumulativeActual >= activity.scope; const CardIcon=c.style === "cumulative" ? Layers : CalendarDays; return <article key={c.title} className={`tvr-card ${c.style}`}><small><CardIcon className="tvr-card-icon"/> {c.title}</small><strong className={completed ? "tvr-green" : r == null ? "" : r >= 100 ? "tvr-green" : "tvr-red"}>{completed ? "Completed" : <>{r == null ? "" : r >= 100 ? "▲ " : "▼ "}{label(r)}</>}</strong><span>{c.actual == null ? "—" : num(c.actual)} vs plan {c.plan == null ? "—" : num(c.plan)} {activity.uom}</span><div><i className={completed ? "tvr-completed-bar" : ""} style={{width:`${completed ? 100 : Math.min(100,Math.max(0,r ?? 0))}%`}}/></div></article>; })}</div><div className="tvr-bottom"><article className="tvr-chart"><div className="tvr-chart-heading"><strong><BarChart3 className="tvr-icon"/> DAILY PROGRESS · {activity.uom || "UNITS"}/DAY</strong><div className="tvr-chart-key"><span className="met">■ Met</span><span className="missed">■ Below plan</span><span className="plan">╌ Plan</span></div></div><ResponsiveContainer width="100%" height="100%"><BarChart data={daily} margin={{top:10,right:15,left:0,bottom:0}}><CartesianGrid stroke="#dce7f0" vertical={false}/><XAxis dataKey="day" tick={{fill:"#102542",fontSize:10}}/><YAxis tick={{fill:"#102542",fontSize:10}} width={35}/>{activity.monthPlan != null && activity.monthPlan > 0 && <ReferenceLine y={dailyTarget} stroke="#0878d1" strokeDasharray="4 4" label={{value:num(dailyTarget),position:"insideTopRight",fill:"#102542",fontSize:11}}/>}{dayIndex > 0 && <ReferenceLine x={String(dayIndex)} stroke="#f5ae00" strokeDasharray="3 3" label={{value:`${dayIndex}`,position:"insideTop",fill:"#765100",fontSize:10}}/>}<Bar dataKey="actual" isAnimationActive={false}>{daily.map((point,i) => <Cell key={i} fill={point.actual == null || point.actual >= dailyTarget || dailyTarget <= 0 ? "#22b75c" : "#e42f35"}/>)}</Bar></BarChart></ResponsiveContainer></article><article className="tvr-target"><small><Target className="tvr-icon"/> TO HIT MONTH TARGET</small><b>{required == null ? "—" : num(required)}</b><span>{activity.uom || "Units"} per day needed from now</span><hr/><span>Month actual {activity.monthActual == null ? "—" : num(activity.monthActual)}<br/>Target {activity.monthPlan == null ? "—" : num(activity.monthPlan)} {activity.uom}</span>{greeting && <div className="tvr-greeting-slot" ref={greetingSlot}>{greeting}</div>}</article></div></>}</main>
      <aside className="tvr-side"><section><h3><Layers className="tvr-icon"/> ALL ACTIVITIES</h3>
        <div className="tvr-activities-head" aria-label="Activity progress column headings"><span>Activity name</span><span>Progress</span><span>Cumulative<br/>plan (%)</span><span>Cumulative<br/>actual (%)</span></div>
        <div className="tvr-activities" ref={list} aria-label="Cumulative activity progress">{project.activities.map((a,i) => {
          const hasScope = a.scope != null && Number.isFinite(a.scope) && a.scope > 0;
          const plan = hasScope && a.cumulativePlan != null && Number.isFinite(a.cumulativePlan) ? 100*a.cumulativePlan/a.scope : null;
          const actual = hasScope && a.cumulativeActual != null && Number.isFinite(a.cumulativeActual) ? 100*a.cumulativeActual/a.scope : null;
          const completed = actual != null && actual >= 100;
          const Icon=activityIcon(a.group,a.name);
          return <div key={a.id} aria-current={index===i}><span className="tvr-activity-label"><Icon className="tvr-row-icon"/><span className="tvr-activity-name">{a.group} · {a.name}</span></span>
            <div aria-label={actual == null ? "Actual progress unavailable" : `Cumulative actual ${actual.toFixed(0)} percent`}><i className={completed ? "tvr-completed-bar" : ""} style={{width:`${Math.min(100,Math.max(0,actual ?? 0))}%`}}/></div>
            <b className="tvr-activity-plan">{plan == null ? "—" : `${plan.toFixed(0)}%`}</b>
            <b className={actual == null || plan == null ? "" : actual >= plan ? "tvr-green" : "tvr-red"}>{actual == null ? "—" : `${actual.toFixed(0)}%`}</b></div>;
        })}</div></section><section className="tvr-alerts"><h3><TriangleAlert className="tvr-icon"/> NEEDS ATTENTION</h3>{delay != null && delay > 0 && <div><p>▲ Schedule slippage · Expected finish is {delay} days after scheduled finish</p>{project.delayReason && reasonText(project.delayReason) && <div className="tvr-delay-reason"><b>Delay Reason: </b><DelayReasonDisplay value={project.delayReason}/></div>}</div>}{alerts.map(a => <p key={a.id}>▲ {a.group} · {a.name}: {label(ratio(a.monthActual,a.monthPlan))} for {data.reportMonth}</p>)}{!alerts.length && !(delay != null && delay > 0) && <p>No current shortfalls reported.</p>}</section></aside></div>
    <footer>Project data through {data.reportMonth ?? "—"} · Activities change every {activitySeconds} seconds</footer>
  </section>;
}
