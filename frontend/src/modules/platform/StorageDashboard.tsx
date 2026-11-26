import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Chip, LinearProgress, TextField } from "@mui/material";
import { Database, FileStack, HardDrive, PieChart } from "lucide-react";
import { api, get, errorMessage } from "../../api/client";
import "./platform.css";

type Group = { name: string; bytes: number; files: number; note?: string };
export type StorageData = {
  company: string; code: string; allocated_bytes: number | null; used_bytes: number; available_bytes: number | null;
  percent: number | null; files: number; last_upload: string | null; blocked: boolean; alert_levels: number[];
  by_module: Group[]; by_employee: Group[]; by_department: Group[]; by_file_type: Group[];
  large_files: { id: string; file_name: string; bytes: number; employee: string; uploaded: string; older_version: boolean }[];
  recommendations: string[];
};

export const size = (bytes: number | null) =>
  bytes === null ? "Unlimited" : bytes < 1024 * 1024 ? `${(bytes / 1024).toFixed(0)} KB` : bytes < 1024 ** 3 ? `${(bytes / 1024 ** 2).toFixed(1)} MB` : `${(bytes / 1024 ** 3).toFixed(2)} GB`;
export const usageColor = (p: number | null) => (p === null ? "primary" : p >= 100 ? "error" : p >= 80 ? "warning" : "primary") as "primary" | "warning" | "error";

function Breakdown({ title, rows, total }: { title: string; rows: Group[]; total: number }) {
  return <section className="content-card storage-breakdown">
    <h3>{title}</h3>
    {!rows.length ? <p className="muted">No files yet.</p> : <table className="preview-table"><thead><tr><th>Name</th><th>Files</th><th>Size</th><th style={{ width: "30%" }}>Share</th></tr></thead><tbody>
      {rows.map(r => <tr key={r.name}><td>{r.name}{r.note && <small className="muted"> · {r.note}</small>}</td><td>{r.files}</td><td>{size(r.bytes)}</td>
        <td><LinearProgress variant="determinate" value={total ? (r.bytes * 100) / total : 0} /></td></tr>)}
    </tbody></table>}
  </section>;
}

/** Storage dashboard for one company. The Company Admin sees only their own company
 *  (url "/storage"); the Super Admin opens any company from the portal. */
export function StorageDashboard({ url, editableAlerts = false }: { url: string; editableAlerts?: boolean }) {
  const cache = useQueryClient();
  const query = useQuery({ queryKey: ["storage", url], queryFn: () => get<StorageData>(url) });
  const d = query.data;
  const [levels, setLevels] = useState(""), [busy, setBusy] = useState(false), [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => { if (d) setLevels(d.alert_levels.join(", ")); }, [d?.alert_levels.join()]);
  if (query.isLoading) return <LinearProgress />;
  if (query.error) return <Alert severity="error">{errorMessage(query.error)}</Alert>;
  if (!d) return null;
  const saveLevels = async () => {
    setBusy(true); setMessage(null);
    try {
      const values = levels.split(/[ ,]+/).filter(Boolean).map(Number);
      await api.put("/storage/alerts", { alert_levels: values });
      setMessage({ ok: true, text: "Alert levels saved." });
      await cache.invalidateQueries({ queryKey: ["storage", url] });
    } catch (e) { setMessage({ ok: false, text: errorMessage(e) }); } finally { setBusy(false); }
  };
  return <div className="storage-dashboard">
    {d.blocked && <Alert severity="error">New evidence uploads are blocked by the platform administrator. Existing evidence remains viewable and downloadable.</Alert>}
    {!d.blocked && d.percent !== null && d.percent >= 100 && <Alert severity="error">Storage is full: new evidence uploads are refused. Existing evidence remains viewable and downloadable.</Alert>}
    {!d.blocked && d.percent !== null && d.percent >= 80 && d.percent < 100 && <Alert severity="warning">Storage is {d.percent}% used.</Alert>}
    <div className="platform-stats">
      {[
        { label: "Allocated", value: size(d.allocated_bytes), icon: <HardDrive /> },
        { label: "Consumed", value: size(d.used_bytes), icon: <Database /> },
        { label: "Available", value: size(d.available_bytes), icon: <PieChart /> },
        { label: "Evidence files", value: String(d.files), icon: <FileStack /> },
      ].map(s => <div className="platform-stat" key={s.label}><span>{s.icon}</span><div><small>{s.label}</small><strong>{s.value}</strong></div></div>)}
    </div>
    <section className="content-card">
      <strong>{d.percent === null ? "No storage limit set" : `${d.percent}% used`}</strong>
      {d.percent !== null && <LinearProgress sx={{ mt: 1, height: 10, borderRadius: 5 }} variant="determinate" value={Math.min(100, d.percent)} color={usageColor(d.percent)} />}
      <p className="muted" style={{ marginBottom: 0 }}>Last upload: {d.last_upload ? new Date(d.last_upload).toLocaleString("en-IN") : "none"} · Alerts at {d.alert_levels.map(l => `${l}%`).join(", ")}</p>
      {editableAlerts && <div className="storage-alerts">
        <TextField size="small" label="Alert levels (%)" value={levels} onChange={e => setLevels(e.target.value)} helperText="Up to 5 values between 1 and 100, e.g. 80, 90, 100. You and the platform administrator are notified." />
        <Button variant="outlined" disabled={busy} onClick={saveLevels}>Save alert levels</Button>
      </div>}
      {message && <Alert severity={message.ok ? "success" : "error"} sx={{ mt: 1 }}>{message.text}</Alert>}
    </section>
    <section className="content-card">
      <h3 style={{ marginTop: 0 }}>Clean-up recommendations</h3>
      <ul>{d.recommendations.map(r => <li key={r}>{r}</li>)}</ul>
      {d.large_files.length > 0 && <div className="table-scroll"><table className="preview-table"><thead><tr><th>Large file</th><th>Employee</th><th>Size</th><th>Uploaded</th></tr></thead><tbody>
        {d.large_files.map(f => <tr key={f.id}><td>{f.file_name}{f.older_version && <Chip size="small" label="Older version" sx={{ ml: .5 }} />}</td><td>{f.employee}</td><td>{size(f.bytes)}</td><td>{new Date(f.uploaded).toLocaleDateString("en-IN")}</td></tr>)}
      </tbody></table></div>}
    </section>
    <div className="storage-grid">
      <Breakdown title="By module" rows={d.by_module} total={d.used_bytes} />
      <Breakdown title="By file type" rows={d.by_file_type} total={d.used_bytes} />
      <Breakdown title="By department" rows={d.by_department} total={d.used_bytes} />
      <Breakdown title="By employee (top 50)" rows={d.by_employee} total={d.used_bytes} />
    </div>
  </div>;
}

/** Company Admin page: this company's storage only. */
export function CompanyStorage() {
  return <>
    <div className="page-heading"><div><span className="eyebrow">ADMIN</span><h1>Storage</h1>
      <p className="muted">Your company's evidence storage: allocation, usage, breakdowns and clean-up suggestions. Files can be removed in Evidence Files.</p></div></div>
    <StorageDashboard url="/storage" editableAlerts />
  </>;
}
