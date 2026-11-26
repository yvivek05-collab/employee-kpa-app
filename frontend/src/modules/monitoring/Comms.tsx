import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Alert, Autocomplete, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, TextField } from "@mui/material";
import { get } from "../../api/client";
import { useAuth } from "../../context/AuthContext";
import { download } from "../../api/download";
import { Card, Empty, Pill } from "./components";
import { usePmMe, usePmMutate, useProjects } from "./pm";

const page = (eyebrow: string, title: string, description: string) => ({ "data-page-eyebrow": eyebrow, "data-page-title": title, "data-page-description": description });
const TONE: Record<string, string> = { Draft: "grey", Pending: "amber", Returned: "amber", Approved: "green", Rejected: "red", Closed: "blue" };
const when = (s?: string | null) => (s ? new Date(s).toLocaleString("en-IN", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "");
type Msg = { ok: boolean; text: string } | null;
type Item = { id: string; ref_no: string; subject: string; status: string; created_by: string; holder: string | null; updated_at: string; trashed?: boolean };
type Ns = { id: string; ref_no: string; format_id: string | null; subject: string; body: string; project_id: string | null; status: string; created_by_name: string; holder_name: string | null;
  project: string | null; format: string | null; history: { id: string; at: string; action: string; comment: string; from: string; to: string | null }[];
  can: Record<"edit" | "send" | "forward" | "approve" | "reject" | "send_back" | "comment" | "close" | "trash" | "restore" | "delete", boolean> };
type Person = { id: string; name: string; role: string };

const useParticipants = () => useQuery({ queryKey: ["pm", "participants"], staleTime: 300_000, queryFn: () => get<Person[]>("/monitoring/participants") });
function PersonPicker({ value, onChange, label }: { value: string; onChange: (id: string) => void; label: string }) {
  const { user } = useAuth();
  const { data = [] } = useParticipants();
  const list = data.filter((p) => p.id !== user?.id);
  return <Autocomplete size="small" sx={{ minWidth: 280 }} options={list} value={list.find((p) => p.id === value) || null} getOptionLabel={(p) => `${p.name}${p.role ? ` · ${p.role}` : ""}`}
    onChange={(_, v) => onChange(v?.id || "")} renderInput={(params) => <TextField {...params} label={label} />} />;
}

const BOX_INFO: Record<string, [string, string]> = {
  inbox: ["Inbox", "NoteSheets received and awaiting your action"],
  outbox: ["Outbox", "Sent / forwarded NoteSheets and your drafts"],
  trash: ["Trash", "Deleted / discarded NoteSheets – restorable until purged by the retention rule"],
  backup: ["Backup", "Every NoteSheet retained for you, including drafts and trash, with full history"],
};

/** NoteSheet & Approval (tabs: Inbox, Outbox, Trash, Backup). */
export function NoteSheetPage() {
  const { can } = usePmMe();
  const [params, setParams] = useSearchParams();
  const box = params.get("box") || "inbox";
  const sel = params.get("id") || "";
  const [compose, setCompose] = useState<null | "new" | Ns>(null);
  const [msg, setMsg] = useState<Msg>(null);
  const primary = useQuery({ queryKey: ["pm", "ns", box], queryFn: () => get<{ items: Item[] }>("/monitoring/notesheets", { box: box === "outbox" ? "sent" : box }) });
  const drafts = useQuery({ queryKey: ["pm", "ns", "drafts"], enabled: box === "outbox", queryFn: () => get<{ items: Item[] }>("/monitoring/notesheets", { box: "drafts" }) });
  const items = primary.data ? [...(box === "outbox" ? drafts.data?.items || [] : []), ...primary.data.items] : null;
  const set = (next: Record<string, string>) => setParams(Object.fromEntries(Object.entries({ box, id: sel, ...next }).filter(([, v]) => v)));
  const [title, sub] = BOX_INFO[box] || BOX_INFO.inbox;
  const exp = async (format: "json" | "csv") => {
    try { await download("/monitoring/notesheets/backup/export", `NoteSheet_backup.${format}`, { format }); setMsg({ ok: true, text: "Backup downloaded" }); }
    catch { setMsg({ ok: false, text: "The backup could not be downloaded" }); }
  };
  return (
    <div className="pm-page" {...page("NoteSheet & Approval", title, sub)}>
      <Card>
        <div className="pm-tabs" style={{ marginBottom: 10 }}>
          {Object.entries(BOX_INFO).map(([k, [l]]) => <button key={k} type="button" className={`pm-tab ${k === box ? "active" : ""}`} onClick={() => { setCompose(null); setParams({ box: k }); }}>{l}</button>)}
        </div>
        <div className="pm-actions">
          <span className="pm-small pm-muted">{sub}</span>
          {box === "backup" && <><Button size="small" onClick={() => exp("json")}>⤓ Download backup (JSON)</Button><Button size="small" onClick={() => exp("csv")}>⤓ CSV</Button></>}
          {can("notesheet:create") && <Button variant="contained" onClick={() => { setCompose("new"); set({ id: "" }); }}>＋ Compose</Button>}
        </div>
      </Card>
      {msg && <Alert severity={msg.ok ? "success" : "error"} onClose={() => setMsg(null)}>{msg.text}</Alert>}
      <div className="pm-grid g-12">
        <Card title={`${title}${items ? ` · ${items.length}` : ""}`}>
          {!items ? <CircularProgress size={24} /> : !items.length ? <Empty>No NoteSheets</Empty> : (
            <ul className="pm-mail-list">{items.map((n) => (
              <li key={n.id} className={n.id === sel ? "active" : ""} onClick={() => { setCompose(null); set({ id: n.id }); }}>
                <div className="pm-mail-top"><span className="pm-code">{n.ref_no}</span><span><Pill tone={TONE[n.status]}>{n.status}</Pill>{n.trashed && <> <Pill>in trash</Pill></>}</span></div>
                <b>{n.subject}</b>
                <div className="pm-small pm-muted">{n.created_by}{n.holder && n.status === "Pending" ? ` → ${n.holder}` : ""} · {when(n.updated_at)}</div>
              </li>))}</ul>)}
        </Card>
        {compose ? <Compose ns={compose === "new" ? null : compose} onDone={(id) => { setCompose(null); set({ id: id || "" }); }} />
          : sel ? <Detail key={sel} id={sel} onEdit={(ns) => setCompose(ns)} onClosed={() => set({ id: "" })} />
          : <Card><Empty>Select a NoteSheet, or compose a new one.</Empty></Card>}
      </div>
    </div>
  );
}

function Compose({ ns, onDone }: { ns: Ns | null; onDone: (id: string | null) => void }) {
  const mutate = usePmMutate();
  const { data: projects = [] } = useProjects();
  const { data: formats = [] } = useQuery({ queryKey: ["pm", "ns-formats"], queryFn: () => get<{ id: string; name: string; template: string }[]>("/monitoring/notesheets/formats") });
  const [f, setF] = useState({ format_id: ns?.format_id || "", subject: ns?.subject || "", body: ns?.body || "", project_id: ns?.project_id || "" });
  const [to, setTo] = useState(""), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const applyFormat = (id: string) => {
    const fm = formats.find((x) => x.id === id), p = projects.find((x) => x.id === f.project_id);
    setF((x) => ({ ...x, format_id: id, body: fm && (!x.body.trim() || window.confirm("Replace the body with the format template?"))
      ? fm.template.replace("{subject}", x.subject).replace("{project}", p ? `${p.code} · ${p.name}` : "") : x.body }));
  };
  const save = async (send: boolean) => {
    setBusy(true); setError("");
    const payload = { format_id: f.format_id || null, subject: f.subject, body: f.body, project_id: f.project_id || null };
    try {
      const saved = ns ? await mutate<Ns>("put", `/notesheets/${ns.id}`, payload) : await mutate<Ns>("post", "/notesheets", payload);
      if (send) await mutate("post", `/notesheets/${saved.data.id}/send`, { to_user: to, comment: "" });
      onDone(saved.data.id);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Card title={ns ? `Edit ${ns.ref_no}` : "Compose NoteSheet"}>
      {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
      <div className="pm-form-grid">
        <TextField className="full" required label="Subject" value={f.subject} onChange={(e) => setF({ ...f, subject: e.target.value })} />
        <TextField select label="Format" value={f.format_id} onChange={(e) => applyFormat(e.target.value)} SelectProps={{ displayEmpty: true }} InputLabelProps={{ shrink: true }}>
          <MenuItem value="">— free text —</MenuItem>{formats.map((x) => <MenuItem key={x.id} value={x.id}>{x.name}</MenuItem>)}</TextField>
        <TextField select label="Project context" value={f.project_id} onChange={(e) => setF({ ...f, project_id: e.target.value })} SelectProps={{ displayEmpty: true }} InputLabelProps={{ shrink: true }}>
          <MenuItem value="">— none —</MenuItem>{projects.map((p) => <MenuItem key={p.id} value={p.id}>{p.code} · {p.name}</MenuItem>)}</TextField>
        <TextField className="full pm-note-body" multiline minRows={12} label="Note" value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} />
        <PersonPicker label="Send to" value={to} onChange={setTo} />
      </div>
      <div className="pm-actions" style={{ marginTop: 12 }}>
        <Button onClick={() => onDone(ns?.id || null)}>Cancel</Button>
        <Button variant="outlined" disabled={busy || f.subject.trim().length < 3} onClick={() => save(false)}>Save draft</Button>
        <Button variant="contained" disabled={busy || !to || f.subject.trim().length < 3} onClick={() => save(true)}>Send</Button>
      </div>
    </Card>
  );
}

function Detail({ id, onEdit, onClosed }: { id: string; onEdit: (ns: Ns) => void; onClosed: () => void }) {
  const mutate = usePmMutate();
  const { data: ns, error } = useQuery({ queryKey: ["pm", "ns-detail", id], queryFn: () => get<Ns>(`/monitoring/notesheets/${id}`), retry: false });
  const [comment, setComment] = useState(""), [to, setTo] = useState(""), [msg, setMsg] = useState<Msg>(null);
  useEffect(() => { setComment(""); setTo(""); setMsg(null); }, [id]);
  if (error) return <Card><Empty>This NoteSheet is no longer available.</Empty></Card>;
  if (!ns) return <CircularProgress size={24} />;
  const run = async (fn: () => Promise<{ message: string }>, after?: () => void) => {
    setMsg(null);
    try { const r = await fn(); setMsg({ ok: true, text: r.message }); setComment(""); after?.(); } catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
  };
  const act = (action: string, withTo = false) => run(() => mutate("post", `/notesheets/${id}/act`, { action, to_user: withTo ? to : null, comment }));
  const c = ns.can;
  return (
    <Card title={`${ns.ref_no} · ${ns.subject}`} sub={`${ns.format || "Free text"}${ns.project ? ` · ${ns.project}` : ""} · originated by ${ns.created_by_name}`}
      actions={<Pill tone={TONE[ns.status]}>{ns.status}{ns.holder_name && ["Pending", "Returned"].includes(ns.status) ? ` · with ${ns.holder_name}` : ""}</Pill>}>
      {msg && <Alert severity={msg.ok ? "success" : "error"} sx={{ mb: 1 }} onClose={() => setMsg(null)}>{msg.text}</Alert>}
      <pre className="pm-note-view">{ns.body || "(empty)"}</pre>
      {(c.forward || c.approve || c.send_back || c.comment) && (
        <div className="pm-inset">
          <TextField fullWidth multiline minRows={2} label="Remark / comment" value={comment} onChange={(e) => setComment(e.target.value)} />
          <div className="pm-actions" style={{ marginTop: 8 }}>
            {c.approve && <Button variant="contained" color="secondary" onClick={() => act("approve")}>Approve</Button>}
            {c.reject && <Button color="error" variant="outlined" disabled={!comment.trim()} onClick={() => act("reject")}>Reject</Button>}
            {c.send_back && <Button color="error" variant="outlined" disabled={!comment.trim()} onClick={() => act("send_back")}>Send back</Button>}
            {c.forward && <><PersonPicker label="Forward to…" value={to} onChange={setTo} /><Button variant="outlined" disabled={!to} onClick={() => act("forward", true)}>Forward</Button></>}
            {c.comment && <Button disabled={!comment.trim()} onClick={() => act("comment")}>Add comment</Button>}
          </div>
          <p className="pm-small pm-muted">A remark is required to reject or send back.</p>
        </div>
      )}
      <div className="pm-actions" style={{ marginTop: 12 }}>
        {(c.edit || c.send) && <Button variant="outlined" onClick={() => onEdit(ns)}>Edit / resend</Button>}
        {c.close && <Button onClick={() => run(() => mutate("post", `/notesheets/${id}/close`))}>Close</Button>}
        {c.trash && <Button onClick={() => run(() => mutate("post", `/notesheets/${id}/trash`), onClosed)}>Move to trash</Button>}
        {c.restore && <Button onClick={() => run(() => mutate("post", `/notesheets/${id}/restore`))}>Restore</Button>}
        {c.delete && <Button color="error" onClick={() => window.confirm("Delete this NoteSheet permanently?") && run(() => mutate("delete", `/notesheets/${id}`), onClosed)}>Delete</Button>}
      </div>
      <h3 className="pm-subhead">History</h3>
      <ul className="pm-timeline">{ns.history.map((h) => (
        <li key={h.id} className={["Rejected", "Sent back"].includes(h.action) ? "rej" : ""}>
          <b>{h.action}</b>{h.to ? ` → ${h.to}` : ""}<div className="pm-small pm-muted">{h.from} · {when(h.at)}</div>{h.comment && <div className="pm-small">“{h.comment}”</div>}
        </li>))}</ul>
    </Card>
  );
}

// ------------------------------------------------------------------ Contacts
type Contact = { id: string; name: string; designation: string; dept: string; organisation: string; phone: string; mobile: string; email: string; category: string; remarks: string };
const FIELDS: [keyof Contact, string, boolean?][] = [["name", "Name", true], ["designation", "Designation"], ["dept", "Department"], ["organisation", "Organisation"],
  ["phone", "Phone"], ["mobile", "Mobile"], ["email", "E-mail"], ["category", "Category"], ["remarks", "Remarks"]];
const CATS = ["Internal", "Contractor", "Consultant", "Vendor", "Emergency", "Other"];

/** Contacts → Contact Directory with a details panel. */
export function ContactsPage() {
  const mutate = usePmMutate();
  const [q, setQ] = useState(""), [cat, setCat] = useState(""), [sel, setSel] = useState(""), [edit, setEdit] = useState<Partial<Contact> | null>(null), [msg, setMsg] = useState<Msg>(null);
  const { data } = useQuery({ queryKey: ["pm", "contacts", q], queryFn: () => get<{ contacts: Contact[]; can: { create: boolean; edit: boolean; delete: boolean } }>("/monitoring/contacts", { q }) });
  const list = (data?.contacts || []).filter((c) => !cat || c.category === cat);
  const c = list.find((x) => x.id === sel) || null;
  const run = async (fn: () => Promise<{ message: string }>) => { setMsg(null); try { const r = await fn(); setMsg({ ok: true, text: r.message }); return true; } catch (e) { setMsg({ ok: false, text: (e as Error).message }); return false; } };
  return (
    <div className="pm-page" {...page("Contacts", "Contact Directory", "Project contacts: officers, contractors, consultants, vendors and emergency numbers")}>
      <Card>
        <div className="pm-actions">
          <TextField size="small" label="Search name, organisation, department…" value={q} onChange={(e) => setQ(e.target.value)} sx={{ minWidth: 260 }} />
          <TextField select size="small" label="Category" value={cat} onChange={(e) => setCat(e.target.value)} sx={{ minWidth: 160 }} SelectProps={{ displayEmpty: true }} InputLabelProps={{ shrink: true }}>
            <MenuItem value="">All categories</MenuItem>{CATS.map((x) => <MenuItem key={x} value={x}>{x}</MenuItem>)}</TextField>
          {data?.can.create && <Button variant="contained" onClick={() => setEdit({ category: "Internal" })}>＋ Contact</Button>}
        </div>
      </Card>
      {msg && <Alert severity={msg.ok ? "success" : "error"} onClose={() => setMsg(null)}>{msg.text}</Alert>}
      {!data ? <CircularProgress size={24} /> : (
        <div className="pm-grid g-12">
          <Card title={`Contact Directory · ${list.length}`}>
            {!list.length ? <Empty>No contacts</Empty> : (
              <ul className="pm-mail-list">{list.map((x) => (
                <li key={x.id} className={x.id === sel ? "active" : ""} onClick={() => setSel(x.id)}>
                  <div className="pm-mail-top"><b>{x.name}</b><Pill tone={x.category === "Emergency" ? "red" : x.category === "Internal" ? "blue" : "grey"}>{x.category}</Pill></div>
                  <div className="pm-small pm-muted">{x.designation}{x.organisation ? ` · ${x.organisation}` : ""}</div>
                </li>))}</ul>)}
          </Card>
          {!c ? <Card><Empty>Select a contact to see the details.</Empty></Card> : (
            <Card title={c.name} sub={`${c.designation}${c.dept ? ` · ${c.dept}` : ""}`}
              actions={<>{data.can.edit && <Button size="small" onClick={() => setEdit(c)}>Edit</Button>}
                {data.can.delete && <Button size="small" color="error" onClick={async () => { if (window.confirm(`Remove ${c.name}?`) && await run(() => mutate("delete", `/contacts/${c.id}`))) setSel(""); }}>Remove</Button>}
                <Button size="small" onClick={() => setSel("")}>✕ Close</Button></>}>
              <dl className="pm-dl">
                <dt>Organisation</dt><dd>{c.organisation || "—"}</dd><dt>Department</dt><dd>{c.dept || "—"}</dd>
                <dt>Phone</dt><dd>{c.phone ? <a href={`tel:${c.phone}`}>{c.phone}</a> : "—"}</dd>
                <dt>Mobile</dt><dd>{c.mobile ? <a href={`tel:${c.mobile}`}>{c.mobile}</a> : "—"}</dd>
                <dt>E-mail</dt><dd>{c.email ? <a href={`mailto:${c.email}`}>{c.email}</a> : "—"}</dd>
                <dt>Category</dt><dd>{c.category}</dd><dt>Remarks</dt><dd className="pm-pre">{c.remarks || "—"}</dd>
              </dl>
            </Card>)}
        </div>
      )}
      {edit && <ContactDialog c={edit} onClose={() => setEdit(null)} onSave={async (v) => { if (await run(() => edit.id ? mutate("put", `/contacts/${edit.id}`, v) : mutate("post", "/contacts", v))) setEdit(null); }} />}
    </div>
  );
}

function ContactDialog({ c, onClose, onSave }: { c: Partial<Contact>; onClose: () => void; onSave: (v: Record<string, string>) => void }) {
  const [v, setV] = useState<Record<string, string>>(Object.fromEntries(FIELDS.map(([k]) => [k, String(c[k] ?? (k === "category" ? "Internal" : ""))])));
  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>{c.id ? "Edit contact" : "Add contact"}</DialogTitle>
      <DialogContent><div className="pm-form-grid">{FIELDS.map(([k, label, req]) => k === "category"
        ? <TextField key={k} select label={label} value={v[k]} onChange={(e) => setV({ ...v, [k]: e.target.value })}>{CATS.map((x) => <MenuItem key={x} value={x}>{x}</MenuItem>)}</TextField>
        : <TextField key={k} className={k === "name" || k === "remarks" ? "full" : ""} required={req} type={k === "email" ? "email" : "text"} label={label} value={v[k]} onChange={(e) => setV({ ...v, [k]: e.target.value })} />)}
      </div></DialogContent>
      <DialogActions><Button onClick={onClose}>Cancel</Button><Button variant="contained" disabled={(v.name || "").trim().length < 2} onClick={() => onSave(v)}>Save</Button></DialogActions>
    </Dialog>
  );
}
