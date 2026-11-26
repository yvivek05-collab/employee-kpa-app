import { useState } from "react";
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
    </>
  );
}

type Inauguration = {
  user_id: string | null;
  user_name: string | null;
  selected_at: string | null;
  inaugurated_at: string | null;
  accounts: { id: string; name: string }[];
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
        signs in, flowers fall for 10 seconds and the portal announces:
        “Together, let's build a smarter, stronger, and performance-driven
        future! Portal successfully inaugurated.” It plays once.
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
