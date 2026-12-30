import { useEffect, useState } from "react";
import { Inauguration as Ceremony, INAUGURATION_MESSAGE, type InaugurationVoice } from "../../components/Inauguration";
import { Alert, Button, MenuItem, Tabs, Tab, TextField } from "@mui/material";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, get, errorMessage } from "../../api/client";
import { ResourcePage } from "../../components/ResourcePage";
import { AdminPage, resources } from "./AdminPage";
import { ProcessFlow } from "./ProcessFlow";
import { EvidenceRules } from "./EvidenceRules";
import type { Page, RecordRow } from "../../types";
import { useAuth } from "../../context/AuthContext";
import { BrandingSettings } from "./BrandingSettings";

/** Settings that were built but had no screen: masters, financial years and the evidence policy. */
export function SystemSettings() {
  const [tab, setTab] = useState(0);
  const auth = useAuth();
  const superAdmin = !!auth.user?.super_admin;
  // Company Admins brand their own company when the Super Admin allows it.
  const canBrand = superAdmin || (auth.can("admin.users", true) && auth.control("branding"));
  return (
    <>
      <Tabs
        value={tab}
        onChange={(_, value: number) => setTab(value)}
        variant="scrollable"
        scrollButtons="auto"
        aria-label="System settings"
        sx={{ mb: 2 }}
      >
        <Tab label="Organisation Masters" />
        <Tab label="Financial Years" />
        <Tab label="Evidence Rules" />
        <Tab label="Process Flow" />
        <Tab label="Portal Inauguration" />
        {canBrand && <Tab label="Branding" />}
        {superAdmin && <Tab label="Mail Service" />}
      </Tabs>
      {tab === 0 && <OrganisationMasters />}
      {tab === 1 && (
        <>
          <Alert severity="info" sx={{ mb: 2 }}>
            Year selectors list only financial years that run 1 April to 31
            March (the current year and the two before it). Set status to Open
            when employees should start entering actuals.
          </Alert>
          <AdminPage name="cycles" />
        </>
      )}
      {tab === 2 && (auth.control("evidence_formats") || superAdmin ? <EvidenceRules /> : <Alert severity="info">Evidence format control is not enabled for your company's administrators. Contact the platform administrator.</Alert>)}
      {tab === 3 && <ProcessFlow />}
      {tab === 4 && <PortalInauguration />}
      {tab === 5 && canBrand && <BrandingSettings />}
      {tab === 6 && superAdmin && <MailService />}
    </>
  );
}

function MailService() {
  const {data, error, refetch} = useQuery({queryKey:["admin", "smtp"], queryFn:() => get<{configured:boolean;host:string;port:number;security:string;username:string;sender:string;password_set:boolean;test_recipient:string|null}>("/admin/smtp")});
  const [busy,setBusy] = useState(false);
  const [notice,setNotice] = useState<{ok:boolean;text:string}|null>(null);
  const sendTest = async () => {
    setBusy(true); setNotice(null);
    try { const response = await api.post("/admin/smtp/test"); setNotice({ok:true,text:response.data.message}); }
    catch (err) { setNotice({ok:false,text:errorMessage(err)}); }
    finally { setBusy(false); }
  };
  return <section style={{maxWidth:800}}>
    <h2>Mail Service (SMTP)</h2>
    {error && <Alert severity="error" action={<Button onClick={() => void refetch()}>Retry</Button>}>{errorMessage(error)}</Alert>}
    {notice && <Alert severity={notice.ok ? "success" : "error"} onClose={() => setNotice(null)}>{notice.text}</Alert>}
    {data ? <><Alert severity={data.configured ? "success" : "warning"} sx={{mb:2}}>{data.configured ? "SMTP server settings are present. Send a test email to verify delivery." : "SMTP is not configured on the server."}</Alert>
      <p><b>Server:</b> {data.host || "Not configured"} · <b>Port:</b> {data.port} · <b>Security:</b> {data.security.toUpperCase()}</p>
      <p><b>Sender:</b> {data.sender} · <b>Username:</b> {data.username || "Not configured"}</p>
      <p><b>Mail password:</b> {data.password_set ? "Set" : "Not set"}</p>
      <p>SMTP settings and the app password are configured privately on the application server. Contact the server administrator to update them.</p>
      <Button variant="contained" disabled={busy || !data.configured || !data.test_recipient} onClick={sendTest}>Send test email</Button>
      <p className="pm-small pm-muted">The test is sent to your administrator account: {data.test_recipient || "no email address set"}.</p></> : !error && <p>Loading mail settings…</p>}
  </section>;
}

type Inauguration = {
  user_id: string | null;
  user_name: string | null;
  selected_at: string | null;
  inaugurated_at: string | null;
  accounts: { id: string; name: string }[];
  voice_settings: InaugurationVoice;
};

const when = (value: string | null) =>
  value ? new Date(value).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "";

/** Choose who inaugurates the portal: on their next sign-in flowers fall and the message is spoken. */
function PortalInauguration() {
  const cache = useQueryClient();
  const { data, error } = useQuery({
    queryKey: ["inauguration"],
    queryFn: () => get<Inauguration>("/performance/workflow/inauguration"),
  });
  const [picked, setPicked] = useState<string | null>(null),
    [busy, setBusy] = useState(false),
    [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const [voice, setVoice] = useState<InaugurationVoice>({mode:"system", voice:"", message:INAUGURATION_MESSAGE, audio:null});
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [preview, setPreview] = useState(false);
  useEffect(() => { if (data?.voice_settings) setVoice(data.voice_settings); }, [data?.voice_settings]);
  useEffect(() => {
    const synth = window.speechSynthesis;
    if (!synth) return;
    const update = () => setVoices(synth.getVoices());
    update(); synth.addEventListener("voiceschanged", update);
    return () => synth.removeEventListener("voiceschanged", update);
  }, []);
  const saveVoice = async () => {
    setBusy(true); setNotice(null);
    try { await api.put("/performance/workflow/inauguration/voice", voice); setNotice({ok:true,text:"Inauguration voice settings saved."}); await cache.invalidateQueries({queryKey:["inauguration"]}); }
    catch(e) { setNotice({ok:false,text:errorMessage(e)}); } finally { setBusy(false); }
  };
  const value = picked ?? data?.user_id ?? "";
  const save = async (user_id: string | null, done: string) => {
    setBusy(true);
    setNotice(null);
    try {
      await api.put("/performance/workflow/inauguration", { user_id });
      setPicked(null);
      setNotice({ ok: true, text: done });
      await cache.invalidateQueries({ queryKey: ["inauguration"] });
    } catch (e) {
      setNotice({ ok: false, text: errorMessage(e) });
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="content-card" style={{ maxWidth: 720 }}>
      <h2 style={{ marginTop: 0 }}>Portal Inauguration</h2>
      <p className="muted">
        Choose the user who will inaugurate the portal. The next time that user
        signs in, flowers fall and the saved voice thanks them and introduces the system.
        The ceremony plays once; use Trial run to preview it without completing the inauguration.
      </p>
      {error && <Alert severity="error">{errorMessage(error)}</Alert>}
      {notice && <Alert severity={notice.ok ? "success" : "error"} sx={{ mb: 2 }}>{notice.text}</Alert>}
      {data?.user_id && (
        <Alert severity={data.inaugurated_at ? "success" : "info"} sx={{ mb: 2 }}>
          {data.inaugurated_at
            ? `Inaugurated by ${data.user_name} on ${when(data.inaugurated_at)}.`
            : `Waiting for ${data.user_name} to sign in and inaugurate the portal.`}
        </Alert>
      )}
      <TextField
        select
        fullWidth
        label="User who inaugurates the portal"
        value={value}
        onChange={(e) => setPicked(e.target.value)}
        disabled={busy || !data}
      >
        <MenuItem value="">Not chosen</MenuItem>
        {(data?.accounts || []).map((a) => (
          <MenuItem key={a.id} value={a.id}>{a.name}</MenuItem>
        ))}
      </TextField>
      <div style={{display:"grid", gap:12, marginTop:16}}>
        <TextField select label="Inauguration voice" value={voice.mode} onChange={e => setVoice({...voice,mode:e.target.value as InaugurationVoice["mode"]})}>
          <MenuItem value="system">System voice</MenuItem><MenuItem value="recording">Uploaded voice recording</MenuItem>
        </TextField>
        {voice.mode === "system" ? <TextField select label="System voice" value={voice.voice} onChange={e => setVoice({...voice,voice:e.target.value})} helperText="Available voices depend on the device used for the inauguration; its default is used if this voice is unavailable.">
          <MenuItem value="">System default</MenuItem>
          {voice.voice && !voices.some(v => v.voiceURI === voice.voice) && <MenuItem value={voice.voice}>{voice.voice} (unavailable on this device)</MenuItem>}
          {voices.map(v => <MenuItem key={v.voiceURI} value={v.voiceURI}>{v.name} · {v.lang}</MenuItem>)}
        </TextField> : <div><Button component="label" variant="outlined">Upload voice recording<input type="file" hidden accept="audio/mpeg,audio/wav,audio/x-wav,audio/ogg,audio/webm,audio/mp4,audio/x-m4a" onChange={e => {
          const file = e.target.files?.[0]; e.target.value = ""; if (!file) return;
          if (file.size > 2 * 1024 * 1024) { setNotice({ok:false,text:"Choose an audio recording of 2 MB or less."}); return; }
          const reader = new FileReader(); reader.onload = () => setVoice(v => ({...v,audio:String(reader.result)})); reader.onerror = () => setNotice({ok:false,text:"Could not read the audio recording."}); reader.readAsDataURL(file);
        }}/></Button> {voice.audio && <><span>Recording ready</span> <Button color="error" onClick={() => setVoice({...voice,audio:null})}>Remove recording</Button></>}<div className="muted">MP3, WAV, OGG, WebM or M4A · maximum 2 MB. The recording should include the thank-you and introduction.</div></div>}
        <TextField label="Inauguration message" multiline minRows={4} value={voice.message} onChange={e => setVoice({...voice,message:e.target.value})} helperText="Use {name} to insert the selected person's name. For a recording, this text is shown on screen." inputProps={{maxLength:3000}} />
        <div style={{display:"flex", gap:8, flexWrap:"wrap"}}><Button variant="outlined" disabled={busy || !voice.message.trim() || (voice.mode === "recording" && !voice.audio)} onClick={() => setPreview(true)}>Trial run</Button><Button variant="outlined" disabled={busy || !voice.message.trim() || (voice.mode === "recording" && !voice.audio)} onClick={saveVoice}>Save voice settings</Button></div>
      </div>
      {preview && <Ceremony preview settings={voice} person={data?.accounts.find(a => a.id === value)?.name || "the inaugurating person"} onClose={() => setPreview(false)} />}
      <div style={{ display: "flex", gap: 8, marginTop: 16, flexWrap: "wrap" }}>
        <Button
          variant="contained"
          disabled={busy || !value || (value === data?.user_id && !data?.inaugurated_at)}
          onClick={() =>
            save(value, "Saved. The inauguration will play when this user next signs in.")
          }
        >
          {value === data?.user_id && data?.inaugurated_at ? "Play again on next sign-in" : "Save"}
        </Button>
        {data?.user_id && (
          <Button color="inherit" disabled={busy} onClick={() => save(null, "Inauguration cleared.")}>
            Clear
          </Button>
        )}
      </div>
    </div>
  );
}

/** Plants, departments, designations and the other lists the Employee form picks from. */
function OrganisationMasters() {
  const cache = useQueryClient();
  const [plant, setPlant] = useState(""),
    [busy, setBusy] = useState(false),
    [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const { data: plants } = useQuery({
    queryKey: ["/organization-nodes", "plants"],
    queryFn: () => get<Page<RecordRow>>("/organization-nodes", { kind: "plant", page_size: 100 }),
  });
  const chosen = plant || plants?.items[0]?.id || "";
  return (
    <>
      {notice && <Alert severity={notice.ok ? "success" : "error"} sx={{ mb: 2 }}>{notice.text}</Alert>}
      <ResourcePage
        config={resources.structure}
        actions={
          <>
            <TextField
              select
              size="small"
              label="Plant"
              value={chosen}
              onChange={(e) => setPlant(e.target.value)}
              sx={{ minWidth: 180 }}
            >
              {!plants?.items.length && <MenuItem disabled value="">Add a plant first</MenuItem>}
              {(plants?.items || []).map((p) => (
                <MenuItem key={p.id} value={p.id}>{String(p.name)}</MenuItem>
              ))}
            </TextField>
            <Button
              variant="outlined"
              disabled={busy || !chosen}
              onClick={async () => {
                setBusy(true);
                setNotice(null);
                try {
                  const result = await api.post(`/organization-nodes/${chosen}/standard-departments`);
                  const { created, reused } = result.data.data;
                  setNotice({ ok: true, text: `Standard departments loaded: ${created} added, ${reused} already present.` });
                  await cache.invalidateQueries();
                } catch (e) {
                  setNotice({ ok: false, text: errorMessage(e) });
                } finally {
                  setBusy(false);
                }
              }}
            >
              {busy ? "Loading…" : "Load standard departments"}
            </Button>
          </>
        }
      />
    </>
  );
}
