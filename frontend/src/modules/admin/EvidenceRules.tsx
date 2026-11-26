import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Checkbox, Chip, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, LinearProgress, MenuItem, TextField } from "@mui/material";
import { api, get, errorMessage } from "../../api/client";

type ModuleRule = { extensions: string[]; mandatory: string; max_files: number };
type Effective = { modules: Record<string, ModuleRule>; max_mb: Record<string, number>; max_video_seconds: number; retention_days: number; permitted: string[] };
type Policy = {
  max_mb: number; extensions: string[]; rating_scale?: string[] | null; effective: Effective; modules: Record<string, string>;
  catalog: Record<string, { label: string; extensions: string[]; default_mb: number; hard_max_mb: number }>;
};
const MANDATORY: Record<string, string> = { per_kpa: "As set on each KPA", mandatory: "Always mandatory", optional: "Optional" };

/** Company Admin evidence rules, limited to the formats the platform Super Admin permits. */
export function EvidenceRules() {
  const cache = useQueryClient();
  const query = useQuery({ queryKey: ["evidence-policy"], queryFn: () => get<Policy>("/performance/workflow/policy") });
  const p = query.data;
  const [modules, setModules] = useState<Record<string, ModuleRule>>({}), [maxMb, setMaxMb] = useState<Record<string, string>>({});
  const [videoMin, setVideoMin] = useState(""), [retention, setRetention] = useState(""), [scale, setScale] = useState("");
  const [confirm, setConfirm] = useState(false), [busy, setBusy] = useState(false), [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => {
    if (!p) return;
    setModules(structuredClone(p.effective.modules));
    setMaxMb(Object.fromEntries(Object.entries(p.effective.max_mb).map(([k, v]) => [k, String(v)])));
    setVideoMin(String(Math.round((p.effective.max_video_seconds / 60) * 10) / 10));
    setRetention(String(p.effective.retention_days));
    setScale((p.rating_scale || []).join(", "));
  }, [p]);
  if (query.isLoading) return <LinearProgress />;
  if (query.error) return <Alert severity="error">{errorMessage(query.error)}</Alert>;
  if (!p) return null;
  const permitted = new Set(p.effective.permitted);
  const toggle = (module: string, ext: string, on: boolean) =>
    setModules(m => ({ ...m, [module]: { ...m[module], extensions: on ? [...m[module].extensions, ext].sort() : m[module].extensions.filter(e => e !== ext) } }));
  const setRule = (module: string, patch: Partial<ModuleRule>) => setModules(m => ({ ...m, [module]: { ...m[module], ...patch } }));
  const kpaFormats = modules.kpa?.extensions || [];
  const problems = [
    !kpaFormats.length && "Choose at least one format for KPA evidence.",
    ...Object.entries(maxMb).map(([k, v]) => (!(Number(v) >= 1 && Number(v) <= p.catalog[k].hard_max_mb) ? `${p.catalog[k].label}: size must be 1–${p.catalog[k].hard_max_mb} MB.` : "")),
    !(Number(videoMin) > 0 && Number(videoMin) <= 120) && "Maximum video length must be between 0.1 and 120 minutes.",
    !(Number(retention) >= 0 && Number(retention) <= 3650) && "Retention must be 0–3650 days.",
  ].filter(Boolean) as string[];
  const save = async () => {
    setBusy(true); setMessage(null);
    try {
      await api.put("/performance/workflow/policy", {
        max_mb: Math.min(50, Number(maxMb.pdf) || 10),
        extensions: kpaFormats,
        rating_scale: scale.split(",").map(v => v.trim()).filter(Boolean),
        rules: {
          modules: Object.fromEntries(Object.entries(modules).map(([k, v]) => [k, { extensions: v.extensions, mandatory: v.mandatory, max_files: Number(v.max_files) }])),
          max_mb: Object.fromEntries(Object.entries(maxMb).map(([k, v]) => [k, Number(v)])),
          max_video_seconds: Math.round(Number(videoMin) * 60),
          retention_days: Number(retention),
        },
      });
      setConfirm(false);
      setMessage({ ok: true, text: "Evidence rules saved. They apply to new uploads at once." });
      await cache.invalidateQueries();
    } catch (e) { setConfirm(false); setMessage({ ok: false, text: errorMessage(e) }); } finally { setBusy(false); }
  };
  return <div className="evidence-rules">
    <div className="content-card">
      <h2 style={{ marginTop: 0 }}>Evidence rules</h2>
      <p className="muted">Formats permitted for your company by the platform administrator:{" "}
        {p.effective.permitted.map(e => <Chip key={e} size="small" label={e.toUpperCase()} sx={{ mr: .5, mb: .5 }} />)}</p>
      <p className="muted">Uploads are checked for extension, real file type, size, video length and (when the server's scanner is installed) malware. Anything else is refused with “This file type is not permitted by your organisation administrator.”</p>
    </div>
    {message && <Alert severity={message.ok ? "success" : "error"} onClose={() => setMessage(null)}>{message.text}</Alert>}
    <div className="evidence-rules-grid">
      {Object.entries(p.modules).map(([key, label]) => modules[key] && (
        <section className="content-card" key={key}>
          <h3 style={{ marginTop: 0 }}>{label}</h3>
          {key !== "kpa" && <p className="muted" style={{ marginTop: 0 }}>Applies when uploads for this module are used.</p>}
          {Object.entries(p.catalog).map(([cat, item]) => {
            const options = item.extensions.filter(e => permitted.has(e));
            if (!options.length) return null;
            return <div key={cat} className="evidence-rule-row"><strong>{item.label}</strong>
              {options.map(ext => <FormControlLabel key={ext} control={<Checkbox size="small" checked={modules[key].extensions.includes(ext)} onChange={(_, on) => toggle(key, ext, on)} />} label={ext.toUpperCase()} />)}
            </div>;
          })}
          <div className="form-grid" style={{ marginTop: 8 }}>
            <TextField select size="small" label="Evidence status" value={modules[key].mandatory} onChange={e => setRule(key, { mandatory: e.target.value })}>
              {Object.entries(MANDATORY).filter(([k]) => key === "kpa" || k !== "per_kpa").map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}
            </TextField>
            <TextField size="small" type="number" label="Max files per KPA / month" value={modules[key].max_files} onChange={e => setRule(key, { max_files: Number(e.target.value) })} slotProps={{ htmlInput: { min: 1, max: 100 } }} />
          </div>
        </section>
      ))}
    </div>
    <section className="content-card">
      <h3 style={{ marginTop: 0 }}>Limits by file type</h3>
      <div className="form-grid">
        {Object.entries(p.catalog).map(([cat, item]) => <TextField key={cat} size="small" type="number" label={`${item.label}: max size (MB)`} value={maxMb[cat] ?? ""} onChange={e => setMaxMb(m => ({ ...m, [cat]: e.target.value }))} slotProps={{ htmlInput: { min: 1, max: item.hard_max_mb } }} helperText={`Up to ${item.hard_max_mb} MB`} />)}
        <TextField size="small" type="number" label="Max video length (minutes)" value={videoMin} onChange={e => setVideoMin(e.target.value)} slotProps={{ htmlInput: { min: 0.1, max: 120, step: 0.5 } }} />
        <TextField size="small" type="number" label="Keep files at least (days)" value={retention} onChange={e => setRetention(e.target.value)} helperText="Files younger than this cannot be permanently deleted. 0 = no minimum." />
      </div>
      <TextField fullWidth size="small" sx={{ mt: 2 }} label="Optional review rating labels (comma-separated)" value={scale} onChange={e => setScale(e.target.value)} />
      {problems.length > 0 && <Alert severity="warning" sx={{ mt: 2 }}>{problems.join(" ")}</Alert>}
      <div style={{ display: "flex", justifyContent: "flex-end", marginTop: 12 }}><Button variant="contained" disabled={busy || problems.length > 0} onClick={() => setConfirm(true)}>Save evidence rules</Button></div>
    </section>
    <Dialog open={confirm} onClose={() => !busy && setConfirm(false)}>
      <DialogTitle>Save evidence rules?</DialogTitle>
      <DialogContent>New uploads must follow these rules at once. Evidence already uploaded is not changed.</DialogContent>
      <DialogActions><Button disabled={busy} onClick={() => setConfirm(false)}>Cancel</Button><Button variant="contained" disabled={busy} onClick={save}>Save</Button></DialogActions>
    </Dialog>
  </div>;
}
