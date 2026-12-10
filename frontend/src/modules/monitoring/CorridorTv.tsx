import { useLayoutEffect, type ReactNode } from "react";
import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Alert, Button, CircularProgress, Dialog, Stack, TextField } from "@mui/material";
import { api, errorMessage, get } from "../../api/client";
import { Card } from "./components";

import { type ProgressData } from "./ActivityProgressTable";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { fmtDate, pct, num } from "./pm";

import "./corridorCountdown.css";

type DisplayPage = { title: string; text: string; birthday?: boolean; template?: number; retirement?: boolean; slideImage?: string; portrait?: string };

async function readPortrait(file: File) {
  const bitmap = await createImageBitmap(file);
  try {
    const canvas = document.createElement("canvas");
    canvas.width = 320;
    canvas.height = 336;
    const context = canvas.getContext("2d");
    if (!context) throw new Error("Image processing unavailable");
    const scale = Math.max(canvas.width / bitmap.width, canvas.height / bitmap.height);
    const w = bitmap.width * scale, h = bitmap.height * scale;
    context.drawImage(bitmap, (canvas.width-w)/2, (canvas.height-h)/2, w, h);
    return canvas.toDataURL("image/jpeg", 0.82);
  } finally { bitmap.close(); }
}

async function readFullSlide(file: File): Promise<string> {
  if (!["image/png","image/jpeg","image/webp"].includes(file.type) || file.size > 2 * 1024 * 1024)
    throw new Error("Choose a PNG, JPEG or WebP slide up to 2 MB.");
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
  }, [page.title, page.text]);
  return <article className={page.retirement ? `tv-birthday tv-retirement ${page.template === 1 ? "tv-retirement-1" : ""}` : `tv-birthday ${page.template ? `tv-birthday-${page.template}` : ""}`} aria-label={page.retirement ? "Happy retirement" : "Happy birthday"}>
    {page.portrait && <img className="tv-birthday-photo" src={page.portrait} alt="Honoree portrait" />}
    <div ref={area} className="tv-birthday-message">
      {page.title !== (page.retirement ? "Happy retirement!" : "Happy birthday!") && <strong>{page.title}</strong>}
      <div>{page.text}</div>
    </div>
  </article>;
}
const announcementTemplates = [
  { name: "Birthday", title: "Happy birthday!", text: "Wishing you a wonderful birthday and a happy year ahead." },
  { name: "Retirement", title: "Happy retirement!", text: "Thank you for your service. We wish you a happy and fulfilling retirement." },
  { name: "Safety", title: "Safety reminder", text: "Follow the safety procedures for your work area and report unsafe conditions." },
];
type Slide = { key: string; label: string; project?: ProgressData["projects"][number]; page?: DisplayPage };
const endpoint = "/monitoring/admin/corridor-tv";

function progressPeriod(data: ProgressData | undefined) {
  if (!data?.reportMonth) return "Reporting period unavailable";
  const month = data.months.indexOf(data.reportMonth);
  if (month < 0) return data.reportMonth;
  const reportDate = new Date(Date.UTC(Number(data.fy.slice(0, 4)), 3 + month, 1));
  return reportDate.toLocaleDateString("en-IN", {month:"long", year:"numeric", timeZone:"UTC"});
}

function finishCountdown(date: string | null, days: number | null) {
  if (!date || days == null) return "Date unavailable";
  const unit = Math.abs(days) === 1 ? "day" : "days";
  const remaining = days === 0 ? "Due today" : days > 0 ? `${days} ${unit} left` : `${-days} ${unit} past finish`;
  return `${fmtDate(date)} · ${remaining}`;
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

function Curve({ points, title }: {points: NonNullable<ProgressData["projects"][number]["monthly"]>; title: string}) {
  return <div className="tv-curve-item"><h4>{title}</h4><div className="tv-chart"><ResponsiveContainer width="100%" height="100%">
    <LineChart data={points} margin={{top:8,right:12,left:0,bottom:5}}><CartesianGrid stroke="#dce5ed"/>
      <XAxis dataKey="label" tick={{fontSize:10}}/><YAxis domain={[0,100]} tickFormatter={v => `${v}%`} tick={{fontSize:10}}/>
      <Tooltip formatter={v => `${v}%`}/><Line type="monotone" dataKey="plan" name="Plan" stroke="#8493a5" strokeWidth={2} isAnimationActive={false}/>
      <Line type="monotone" dataKey="actual" name="Actual" stroke="#064581" strokeWidth={3} isAnimationActive={false}/>
    </LineChart></ResponsiveContainer></div><div className="tv-curve-legend"><span>● Plan</span><span>● Actual</span></div></div>;
}

function ProjectDashboard({project, data}: {project: ProgressData["projects"][number]; data: ProgressData}) {
  const [curveIndex, setCurveIndex] = useState(-1);
  const groupSize = project.activities.length > 8 ? 2 : 1;
  useEffect(() => {
    setCurveIndex(-1);
    const timer = window.setInterval(() => setCurveIndex(i => i + 1), 3000);
    return () => window.clearInterval(timer);
  }, [project.id, groupSize]);
  const percent = (value: number | null, scope: number) => value == null || !scope ? "—" : `${(value * 100 / scope).toFixed(2)}%`;
  const variance = project.planned == null ? "—" : `${(project.actual - project.planned).toFixed(2)} pp`;
  return <section className="tv-dashboard">
    <header className="tv-dashboard-header"><div className="tv-brand"><img src="/branding/sail-logo.jpg" alt="SAIL" /><strong>Steel Authority of India Limited<br/>Rourkela Steel Plant</strong></div><div className="tv-project-title"><strong>{project.name}</strong><span>PROJECT PROGRESS DASHBOARD</span></div></header>
    <div className="tv-summary-row"><div className="tv-finish-box">
      <div>Scheduled finish<strong>{fmtDate(project.scheduledFinish)}</strong></div>
      <div>Expected finish<strong>{fmtDate(project.expectedFinish)}</strong><small>{finishCountdown(project.expectedFinish, project.daysToFinish)}</small></div>
    </div><CommissioningCountdown name={project.name} date={project.expectedFinish || project.scheduledFinish}/></div>
    <div className="tv-progress-strip"><strong>Overall physical progress</strong><span>Plan <b>{pct(project.planned)}</b></span><span>Actual <b>{pct(project.actual)}</b></span><span>Variance <b className={project.planned == null ? "" : project.actual < project.planned ? "tv-negative" : project.actual > project.planned ? "tv-positive" : ""}>{variance}</b></span><small>Through {progressPeriod(data)}</small></div>
    <div className="tv-dashboard-body"><section><h3>Activity-wise progress</h3>
      <table className="tv-activity-table"><thead><tr><th rowSpan={2}>Activity / Scope</th><th rowSpan={2}>Scope</th><th rowSpan={2}>UOM</th><th colSpan={2}>Month · {data.reportMonth || "—"}</th><th colSpan={2}>Current FY</th><th rowSpan={2}>Cumulative actual</th></tr><tr><th>Plan</th><th>Actual</th><th>Plan</th><th>Actual</th></tr></thead><tbody>
      {project.activities.map(a => <tr key={a.id}><td><strong>{a.group}</strong><br/>{a.name}</td><td>{num(a.scope)}</td><td>{a.uom || "—"}</td><td>{percent(a.monthPlan,a.scope)}</td><td>{percent(a.monthActual,a.scope)}</td><td>{percent(a.fyPlan,a.scope)}</td><td>{percent(a.fyActual,a.scope)}</td><td>{percent(a.cumulativeActual,a.scope)}</td></tr>)}
      </tbody></table></section>
      <section className="tv-curve"><h3>{curveIndex < 0 ? "Physical progress · Cumulative S-Curve" : "Activity S-Curves"}</h3>
        {curveIndex < 0 ? (project.monthly ? <Curve points={project.monthly} title="Overall project"/> : <p>No S-Curve plan available</p>)
          : project.activities.slice(curveIndex * groupSize, (curveIndex + 1) * groupSize).map(activity =>
            <Curve key={activity.id} points={activity.monthly} title={`${activity.group} · ${activity.name}`} />)}
      </section>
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
    if (isProject) {
      area.scrollTop = 0;
      const start = performance.now() + 3000;
      let frameId = 0;
      const scroll = (now: number) => {
        const fraction = Math.min(1, Math.max(0, (now - start) / Math.max(1000, duration - 4000)));
        area.scrollTop = (area.scrollHeight - area.clientHeight) * fraction;
        if (fraction < 1) frameId = window.requestAnimationFrame(scroll);
      };
      const delay = window.setTimeout(() => { frameId = window.requestAnimationFrame(scroll); }, 3000);
      return () => {
        window.clearTimeout(delay);
        window.cancelAnimationFrame(frameId);
      };
    }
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
  return <div className="tv-fit-frame" ref={frame}><div className="tv-fit-content" ref={content}>{children}</div></div>;
}

export function CorridorTv() {
  const [playing, setPlaying] = useState(false);
  const [index, setIndex] = useState(0);
  const [draft, setDraft] = useState<DisplayPage[] | null>(null);
  const [previous, setPrevious] = useState<DisplayPage[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const query = useQuery({ queryKey: ["pm", "corridor-tv"], queryFn: () => get<DisplayPage[]>(endpoint),
    refetchInterval: playing ? 15000 : false });
  const saved = query.data ?? [];
  const progress = useQuery({ queryKey: ["display-unit", "progress"], enabled: query.isSuccess,
    queryFn: () => get<ProgressData>("/monitoring/display-unit/progress"),
    refetchInterval: playing ? 60000 : false });
  const projects = progress.data?.projects.filter(project => project.activities.length) ?? [];
  const [selected, setSelected] = useState<Set<string>>(() => new Set());
  const [personalized, setPersonalized] = useState<Record<string, DisplayPage>>({});
  const [extraGreetings, setExtraGreetings] = useState<Slide[]>([]);
  const [greeting, setGreeting] = useState<{key:string; page:DisplayPage} | null>(null);
  const projectSlides: Slide[] = projects.map(project => ({
    key: `project:${project.id}`, label: project.name, project,
  }));
  const copies = new Map<string, number>();
  const savedSlides: Slide[] = saved.map(page => {
    const content = JSON.stringify([page.title, page.text]);
    const copy = copies.get(content) ?? 0;
    copies.set(content, copy + 1);
    return {key: `saved:${content}:${copy}`, label: page.title, page};
  });
  const templateSlides: Slide[] = announcementTemplates.filter(template => template.name !== "Birthday" || !saved.some(page => page.birthday && page.title.trim().toLowerCase() === "happy birthday!")).map(template => ({
    key: `template:${template.name}`, label: `${template.name} slide`, page: {...template, birthday: template.name === "Birthday", retirement: template.name === "Retirement"},
  }));
  const slides = [...projectSlides, ...savedSlides, ...templateSlides, ...extraGreetings];
  const playlist = slides.filter(slide => selected.has(slide.key)).map(slide => personalized[slide.key] ? {...slide,page:personalized[slide.key]} : slide);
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
  const edit = (next: DisplayPage[]) => {
    if (draft === null) setPrevious(saved);
    setDraft(next);
    setMessage("");
  };
  const stop = () => {
    setPlaying(false);
    if (document.fullscreenElement) void document.exitFullscreen().catch(() => {});
  };
  const save = async () => {
    setBusy(true);
    try {
      await api.put(endpoint, {pages, previous});
      await query.refetch({throwOnError:true});
      setDraft(null);
      setMessage("Display pages saved.");
    } catch (e) { setMessage(errorMessage(e)); } finally { setBusy(false); }
  };
  const move = (i: number, offset: number) => {
    const next = [...pages];
    [next[i], next[i + offset]] = [next[i + offset], next[i]];
    edit(next);
  };
  const position = index % (count || 1);
  const project = playlist[position]?.project;
  const active = playlist[position]?.page;
  const slideKey = playlist[position]?.key;
  const batchSize = project && project.activities.length > 8 ? 2 : 1;
  const duration = project ? Math.max(6000, (1 + Math.ceil(project.activities.length / batchSize)) * 3000) : 15000;
  useEffect(() => {
    if (!playing || !slideKey) return;
    const nextSlide = window.setTimeout(() => setIndex(i => i + 1), duration);
    return () => window.clearTimeout(nextSlide);
  }, [playing, index, slideKey, duration]);
  if (query.isLoading) return <CircularProgress />;
  if (query.isError && !draft) return <Alert severity="error">{errorMessage(query.error)}</Alert>;
  return <div className="pm-page" data-page-eyebrow="Home" data-page-title="Display Unit">
    <Card title="Display Unit" sub="Project slides show the overall curve and each activity curve for 3 seconds. Long tables scroll automatically.">
      <Stack spacing={2}>
        {progress.isError && <Alert severity="warning">{errorMessage(progress.error)}</Alert>}
        <fieldset>
          <legend>Slides to show ({count} selected)</legend>
          {projectSlides.length > 0 && <label style={{display:"block",fontWeight:600}}>
            <input type="checkbox" checked={projectSlides.every(slide => selected.has(slide.key))}
              onChange={e => choose(projectSlides.map(slide => slide.key), e.target.checked)} />
            All projects’ physical progress
          </label>}
          {slides.map(slide => <label key={slide.key} style={{display:"block",marginLeft:slide.project ? 20 : 0}}>
            <input type="checkbox" checked={selected.has(slide.key)} onChange={e => {
              if (e.target.checked && (slide.page?.birthday || slide.page?.retirement)) {
                setGreeting({key:slide.key, page:personalized[slide.key] ?? slide.page});
              } else choose([slide.key], e.target.checked);
            }} />
            {slide.label}
          </label>)}
        </fieldset>
        {message && <div role="status">{message}</div>}
        <fieldset disabled={busy} style={{border:0, padding:0, margin:0}}>
          {pages.map((p,i) => <Stack key={i} spacing={1} sx={{mb:2}}>
            <TextField label={`Page ${i+1} title`} value={p.title} inputProps={{maxLength:100}}
              onChange={e => edit(pages.map((item,j) => j === i ? {...item,title:e.target.value} : item))} />
            {(p.birthday || p.retirement) && <div className="pm-actions">
              {(["portrait", "slideImage"] as const).map(field => <span key={field}>
                {p[field] && <img src={p[field]} width={64} alt={field === "portrait" ? "Selected portrait" : "Complete slide preview"} />}
                <Button component="label">{field === "portrait" ? "Upload portrait" : "Upload complete slide (up to 2 MB)"}
                  <input hidden type="file" accept="image/jpeg,image/png,image/webp" onChange={async e => {
                    const file = e.target.files?.[0];
                    e.target.value = "";
                    if (!file) return;
                    setBusy(true);
                    try {
                      const image = await (field === "portrait" ? readPortrait(file) : readFullSlide(file));
                      edit(pages.map((item,j) => j === i ? {...item,[field]:image} : item));
                    } catch (err) { setMessage(err instanceof Error ? err.message : "Could not read the image."); }
                    finally { setBusy(false); }
                  }} />
                </Button>
                {p[field] && <Button onClick={() => edit(pages.map((item,j) => j === i ? {...item,[field]:undefined} : item))}>
                  {field === "portrait" ? "Remove portrait" : "Use template"}
                </Button>}
              </span>)}
            </div>}
            <TextField label={p.birthday ? "Birthday message" : p.retirement ? "Retirement slogan" : "Information"} multiline minRows={2} value={p.text} inputProps={{maxLength:1200}}
              onChange={e => edit(pages.map((item,j) => j === i ? {...item,text:e.target.value} : item))} />
            <div className="pm-actions">
              <Button disabled={i === 0} onClick={() => move(i,-1)}>Move up</Button>
              <Button disabled={i === pages.length-1} onClick={() => move(i,1)}>Move down</Button>
              <Button color="error" onClick={() => edit(pages.filter((_,j) => j !== i))}>Remove</Button>
            </div>
          </Stack>)}
          <div className="pm-actions">
            <Button disabled={pages.length >= 100} onClick={() => edit([...pages,{title:"",text:""}])}>Add custom slide</Button>
            {announcementTemplates.map(({name,title,text}) => <Button key={name} disabled={pages.length >= 100}
              onClick={() => edit([...pages, {title,text,...(name === "Birthday" ? {birthday:true} : name === "Retirement" ? {retirement:true} : {})}])}>Customize {name.toLowerCase()} slide</Button>)}
            <Button variant="contained" disabled={!draft || pages.some(p => !p.title.trim() || !p.text.trim())} onClick={save}>Save pages</Button>
            {draft && <Button onClick={async () => {await query.refetch(); setDraft(null); setMessage("");}}>Reload saved pages</Button>}
            <Button variant="outlined" disabled={!count || draft !== null} onClick={() => {
              setIndex(0); setPlaying(true);
              void document.documentElement.requestFullscreen?.().catch(() => {});
            }}>Start TV display</Button>
          </div>
        </fieldset>
      </Stack>
    </Card>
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
            const portrait = await readPortrait(file);
            setGreeting(current => current && {...current,page:{...current.page,portrait,slideImage:undefined}});
          } catch { setMessage("Could not read the portrait. Choose a JPEG, PNG or WebP image."); }
          finally { setBusy(false); }
        }} /></Button>
        {greeting.page.portrait && <Button disabled={busy} onClick={() => setGreeting(current =>
          current ? {...current, page:{...current.page, portrait:undefined}} : current)}>Remove photo</Button>}
        </div>
        {greeting.page.birthday && <div>
          <strong>Birthday template</strong>
          <div className="tv-template-choices">{[1,2,3].map(template => <button type="button" key={template}
            aria-label={`Birthday template ${template}`} aria-pressed={greeting.page.template === template}
            onClick={() => setGreeting({...greeting,page:{...greeting.page,template,slideImage:undefined}})}>
            <img src={`/branding/birthday-${template}.png`} alt={`Birthday template ${template}`} /></button>)}</div>
        </div>}
        {greeting.page.retirement && <div>
          <strong>Retirement template</strong>
          <div className="tv-template-choices">{[0,1].map(template => <button type="button" key={template}
            aria-label={template ? "Superannuation template" : "Retirement template"}
            aria-pressed={(greeting.page.template || 0) === template}
            onClick={() => setGreeting({...greeting,page:{...greeting.page,template,slideImage:undefined}})}>
            <img src={template ? "/branding/retirement-1.png" : "/branding/corridor-retirement.png"} alt={template ? "Superannuation template" : "Retirement template"} />
          </button>)}</div>
        </div>}
        <TextField label="Person's name" value={greeting.page.title === "Happy birthday!" || greeting.page.title === "Happy retirement!" ? "" : greeting.page.title}
          onChange={e => setGreeting({...greeting,page:{...greeting.page,title:e.target.value}})} />
        <TextField label="Message" multiline minRows={3} inputProps={{maxLength:1200}} value={greeting.page.text}
          onChange={e => setGreeting({...greeting,page:{...greeting.page,text:e.target.value,slideImage:undefined}})} />
        <div aria-label="Slide preview">{greeting.page.slideImage
          ? <img className="tv-uploaded-slide" src={greeting.page.slideImage} alt="Complete slide preview" />
          : <CelebrationCard page={greeting.page} />}</div>
        <div className="pm-actions">
          <Button disabled={busy} onClick={() => setGreeting(null)}>Cancel</Button>
          <Button variant="contained" disabled={busy || !greeting.page.text.trim()} onClick={() => {
            const key = `greeting:${crypto.randomUUID()}`;
            setExtraGreetings(current => [...current, {key, label:greeting.page.title || (greeting.page.birthday ? "Birthday greeting" : "Retirement greeting"), page:greeting.page}]);
            choose([key],true);
            setGreeting(null);
          }}>Use in slideshow</Button>
        </div>
      </Stack>}
    </Dialog>
    <Dialog fullScreen open={playing} onClose={stop} aria-label="Display Unit display">
      <div style={{height:"100%",boxSizing:"border-box",background:"linear-gradient(110deg,rgba(7,25,47,.75),rgba(7,25,47,.46)), url(/branding/corridor-steel-plant.png) center / cover",color:"white",padding:"1vh 1.5vw",display:"flex",flexDirection:"column",overflow:"hidden",overflowWrap:"anywhere"}}>
        <div style={{display:"flex",justifyContent:"space-between",alignItems:"center"}}>
          <span>{count ? `Page ${position + 1} of ${count}` : ""}</span>
          <Button sx={{color:"white"}} onClick={stop}>Exit display</Button>
        </div>
        <FittedSlide key={JSON.stringify([slideKey, index])} isProject={!!project} duration={duration}>
        {project && progress.data ? <ProjectDashboard project={project} data={progress.data} /> : active?.slideImage ? <img className="tv-uploaded-slide" src={active.slideImage} alt={active.title} /> : (active?.birthday || active?.retirement) ? <CelebrationCard page={active} /> : <>
        <h1 style={{fontSize:"clamp(28px, 4vw, 80px)",marginBottom:"1vh"}}>{active?.title ?? "No display pages"}</h1>
        <div style={{whiteSpace:"pre-wrap",fontSize:active && active.text.length > 500 ? "clamp(16px, 2.6vmin, 40px)" : "clamp(20px, 3.6vmin, 60px)"}}>{active?.text}</div></>}
        </FittedSlide>
      </div>
    </Dialog>
  </div>;
}
