import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Alert, Button, CircularProgress, MenuItem, TextField } from "@mui/material";
import { useSearchParams } from "react-router-dom";
import { get, errorMessage } from "../../api/client";
import { download } from "../../api/download";
import { Card, Empty, Pill } from "../monitoring/components";
import "../monitoring/pm.css";
import "./reports.css";

/** Project Monitoring / Project PPM → Reports (2026-11-21).
 *  Formats of SutradharPM (MoS CAPEX, Physical & Financial, CAPEX PMC, Weekly, Physical Progress PMC, DPR, CAPEX,
 *  AMR registers). One report model from the API is rendered here and exported as Excel (.xlsx) or Word (.docx). */
type Cell = { t: string; cs?: number; rs?: number };
type Col = { fmt: string; w?: number };
type Table = { title?: string | null; head: Cell[][]; cols: Col[]; rows: { c: (string | number | null)[]; k?: string }[]; note?: string | null };
export type ReportModel = { key: string; title: string; subtitle: string[]; tables: Table[]; footer?: string; generated?: string };
type Spec = { key: string; group: string; title: string; params: string[]; description: string; projects?: "corporate" | "planned" };
type Catalog = { reports: Spec[]; projects: { id: string; name: string; no: string; category: string; hasPlan: boolean; ongoing: boolean }[];
  today: string; fys: string[]; fy: string; month: number; months: string[] };

const base = (module: "monitoring" | "ppm") => (module === "monitoring" ? "/monitoring/reports" : "/ppm/reports");

export function fmtCell(v: string | number | null | undefined, fmt: string): string {
  if (v === null || v === undefined || v === "") return "";
  if (typeof v === "number") {
    if (fmt === "cr") return v.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    if (fmt === "pct") return `${v.toFixed(2)}%`;
    if (fmt === "int") return Math.round(v).toLocaleString("en-IN");
    if (fmt === "num") return v.toLocaleString("en-IN", { maximumFractionDigits: 2 });
  }
  return String(v);
}

/** Renders a report model (same data the Excel / Word files are built from). */
export function ReportView({ report }: { report: ReportModel }) {
  return (
    <div className="rp-report">
      <h2 className="rp-title">{report.title}</h2>
      {report.subtitle.map((s) => <div key={s} className="rp-sub">{s}</div>)}
      {report.tables.map((t, ti) => (
        <div key={ti} className="rp-block">
          {t.title && <h3>{t.title}</h3>}
          <div className="pm-table-wrap"><table className="rp-table">
            <colgroup>{t.cols.map((c, ci) => <col key={ci} style={{ width: `${Math.max(c.w || 12, 5) * 0.95}ch` }} />)}</colgroup>
            <thead>{t.head.map((r, ri) => <tr key={ri}>{r.map((c, ci) => <th key={ci} colSpan={c.cs || 1} rowSpan={c.rs || 1}>{c.t}</th>)}</tr>)}</thead>
            <tbody>{t.rows.map((r, ri) => (
              <tr key={ri} className={`k-${r.k || "item"}`}>
                {r.c.map((v, ci) => {
                  const fmt = t.cols[ci]?.fmt || "text";
                  return <td key={ci} className={["cr", "pct", "int", "num"].includes(fmt) ? "num" : ""}>{fmtCell(v, fmt)}</td>;
                })}
              </tr>))}
              {!t.rows.length && <tr><td colSpan={t.cols.length}><Empty>No data</Empty></td></tr>}
            </tbody>
          </table></div>
          {t.note && <div className="rp-note">{t.note}</div>}
        </div>
      ))}
      {report.footer && <div className="rp-note">{report.footer}</div>}
      {report.generated && <div className="rp-note">{report.generated}</div>}
    </div>
  );
}

/** Excel / Word buttons for a report (used on the Reports page and on the module screens). */
export function ReportButtons({ module = "monitoring", report, params, label }: { module?: "monitoring" | "ppm"; report: string; params: Record<string, unknown>; label?: string }) {
  const [busy, setBusy] = useState(""), [err, setErr] = useState("");
  const run = async (format: "xlsx" | "docx" | "pptx" | "pdf") => {
    setBusy(format); setErr("");
    try {
      const clean = Object.fromEntries(Object.entries(params).filter(([, v]) => v !== "" && v !== undefined && v !== null));
      await download(`${base(module)}/${report}`, `${label || report}.${format}`, { ...clean, format });
    } catch (e) { setErr(errorMessage(e)); } finally { setBusy(""); }
  };
  return (
    <span className="rp-buttons">
      {([["xlsx", "Excel"], ["docx", "Word"], ["pptx", "PPT"], ["pdf", "PDF"]] as const).map(([format, name]) =>
        <Button key={format} size="small" variant="outlined" aria-label={`Export ${name}`} disabled={!!busy} onClick={() => run(format)}>
          {busy === format ? "…" : `⬇ ${name}`}
        </Button>)}
      {err && <span className="pm-small" style={{ color: "#b3261e" }}>{err}</span>}
    </span>
  );
}

export function ReportsPage({ module }: { module: "monitoring" | "ppm" }) {
  const [sp, setSp] = useSearchParams();
  const { data: cat, error } = useQuery({ queryKey: ["reports", module, "catalog"], queryFn: () => get<Catalog>(`${base(module)}/catalog`) });
  const key = sp.get("r") || cat?.reports[0]?.key || "";
  const spec = cat?.reports.find((r) => r.key === key);
  const [fy, setFy] = useState(""), [month, setMonth] = useState<number | "">(""), [pid, setPid] = useState(""), [view, setView] = useState("monthly");
  useEffect(() => { if (cat && !fy) { setFy(cat.fy); setMonth(cat.month); } }, [cat, fy]);
  const projects = useMemo(() => (cat?.projects || []).filter((p) => p.ongoing && (spec?.projects === "corporate" ? p.category === "Corporate AMR" : spec?.projects === "planned" ? true : true)), [cat, spec]);
  useEffect(() => { if (spec?.params.includes("project") && !projects.some((p) => p.id === pid)) setPid(projects.find((p) => p.hasPlan)?.id || projects[0]?.id || ""); }, [spec, projects, pid]);
  const needsProject = !!spec?.params.includes("project");
  const [chosenDate, setChosenDate] = useState("");
  const year = Number(fy.slice(0, 4));
  const offset = Number(month) + 3;
  const isoDay = (day: number, monthOffset: number) => new Date(Date.UTC(year, monthOffset, day)).toISOString().slice(0, 10);
  const firstDay = fy && month !== "" ? isoDay(1, offset) : "";
  const lastDay = firstDay ? isoDay(0, offset + 1) : "";
  const latest = cat?.today && cat.today < lastDay ? cat.today : lastDay;
  const reportDate = firstDay && firstDay <= latest
    ? (chosenDate >= firstDay && chosenDate <= latest ? chosenDate : latest) : "";
  const params = { fy, month, ...(key === "weekly" && reportDate ? { report_date: reportDate } : {}), ...(needsProject ? { project_id: pid } : {}), ...(spec?.params.includes("view") ? { view } : {}) };
  const ready = !!spec && !!fy && month !== "" && (!needsProject || !!pid);
  const { data: report, isFetching, error: rErr } = useQuery({
    queryKey: ["reports", module, key, params], enabled: ready,
    queryFn: () => get<ReportModel>(`${base(module)}/${key}`, params),
  });
  if (error) return <Alert severity="warning">{errorMessage(error)}</Alert>;
  if (!cat) return <CircularProgress size={24} />;
  const groups = [...new Set(cat.reports.map((r) => r.group))];
  const title = module === "monitoring" ? "Project Monitoring" : "Project PPM";
  return (
    <div className="pm-page" data-page-eyebrow={title} data-page-title="Reports" data-page-description="MoS CAPEX, Physical & Financial, PMC, Weekly, DPR, CAPEX and AMR reports with Excel, Word, PPT and PDF export">
      <div className={module === "ppm" ? "rp-main" : "rp-layout"}>
        {module === "monitoring" && <aside className="rp-list">
          {groups.map((g) => (
            <div key={g}>
              <div className="rp-group">{g}</div>
              {cat.reports.filter((r) => r.group === g).map((r) => (
                <button type="button" key={r.key} className={`rp-item ${r.key === key ? "active" : ""}`} onClick={() => setSp({ r: r.key })} title={r.description}>{r.title}</button>
              ))}
            </div>
          ))}
        </aside>}
        <div className="rp-main">
          <Card title={spec?.title} sub={spec?.description}>
            <div className="rp-toolbar">
              <TextField select size="small" label="Financial year" value={fy} onChange={(e) => setFy(e.target.value)} sx={{ width: 135 }}>
                {cat.fys.map((y) => <MenuItem key={y} value={y}>{y}</MenuItem>)}</TextField>
              <TextField select size="small" label="Report month" value={month} onChange={(e) => setMonth(Number(e.target.value))} sx={{ width: 135 }}>
                {cat.months.map((m, i) => <MenuItem key={m} value={i}>{m}-{String(Number(fy.slice(0, 4)) + (i >= 9 ? 1 : 0)).slice(-2)}</MenuItem>)}</TextField>
              {key === "weekly" && <TextField size="small" type="date" label="Report date" value={reportDate}
                disabled={!reportDate} InputLabelProps={{shrink:true}} inputProps={{min:firstDay, max:latest}}
                onChange={e => setChosenDate(e.target.value)} sx={{width:155}} />}
              {needsProject && <TextField select size="small" label="Project" value={projects.some((p) => p.id === pid) ? pid : ""} onChange={(e) => setPid(e.target.value)} sx={{ flex: "1 1 220px", minWidth: 160 }}>
                {projects.map((p) => <MenuItem key={p.id} value={p.id}>{p.no} · {p.name}{p.hasPlan ? "" : " (no S-Curve plan)"}</MenuItem>)}</TextField>}
              {spec?.params.includes("view") && <TextField select size="small" label="View by" value={view} onChange={(e) => setView(e.target.value)} sx={{ width: 135 }}>
                <MenuItem value="monthly">Monthly</MenuItem><MenuItem value="quarterly">Quarterly</MenuItem><MenuItem value="fy">FY Summary</MenuItem></TextField>}
              {ready && <ReportButtons module={module} report={key} params={params} label={spec?.title.replace(/[^A-Za-z0-9]+/g, "_")} />}
            </div>
            <div className="pm-actions">
              {isFetching && <CircularProgress size={18} />}
              <Pill tone="blue">All amounts in ₹ crore</Pill>
            </div>
          </Card>
          {needsProject && !projects.length ? <Card><Empty>No ongoing projects available for this report.</Empty></Card>
            : rErr ? <Alert severity="warning">{errorMessage(rErr)}</Alert>
              : report ? <Card><ReportView report={report} /></Card> : <CircularProgress size={24} />}
        </div>
      </div>
    </div>
  );
}
