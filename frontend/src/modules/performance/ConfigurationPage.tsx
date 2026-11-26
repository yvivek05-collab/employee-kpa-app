import { useState, useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Button,
  TextField,
  MenuItem,
  Checkbox,
  FormControlLabel,
} from "@mui/material";
import { api, get, errorMessage } from "../../api/client";
import { Lookup } from "../../components/ResourcePage";
import { EnterpriseTable } from "../../components/EnterpriseTable";
import { Heading } from "./EnterprisePage";
import { download } from "../../api/download";
import type { RecordRow, Page } from "../../types";
const base = "/performance/workflow";

export function MultipleProjects() {
  const cache = useQueryClient();
  const [employee, setEmployee] = useState(""),
    [from, setFrom] = useState(""),
    [to, setTo] = useState(""),
    [reason, setReason] = useState(""),
    [chosen, setChosen] = useState<Record<string, string>>({}),
    [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null),
    [busy, setBusy] = useState(false);
  const { data: projects } = useQuery({
    queryKey: ["all-projects"],
    queryFn: () =>
      get<Page<RecordRow>>("/performance/projects", { page_size: 100 }),
  });
  // Roles are the ones created in Users & Roles; the API offers no built-in project roles.
  const { data: roles } = useQuery({
    queryKey: ["project-roles"],
    queryFn: () =>
      get<Page<RecordRow>>("/performance/project-masters/roles", {
        page_size: 100,
      }),
  });
  // The employee's current projects, so they can be changed one at a time.
  const { data: current } = useQuery({
    queryKey: ["employee-projects", employee],
    queryFn: () =>
      get<Page<RecordRow>>("/performance/project-assignments", {
        employee_id: employee,
        status: "Active",
        page_size: 100,
      }),
    enabled: !!employee,
  });
  const saved: Record<string, string> = Object.fromEntries(
    (current?.items || []).map((a) => [String(a.project_id), String(a.role_id)]),
  );
  const savedNames: Record<string, string> = Object.fromEntries(
    (current?.items || []).map((a) => [String(a.role_id), String(a.role_name || "Old role")]),
  );
  useEffect(() => {
    setChosen(employee && current ? { ...saved } : {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [employee, current]);
  const added = Object.keys(chosen).filter((p) => !(p in saved));
  const removed = Object.keys(saved).filter((p) => !(p in chosen));
  const changed = Object.keys(chosen).filter(
    (p) => p in saved && saved[p] !== chosen[p],
  );
  const dirty = added.length + removed.length + changed.length > 0;
  const needsDate = added.length + removed.length > 0;
  const roleList = roles?.items || [];
  return (
    <>
      <Heading
        title="Project-wise Assignment"
        description="Choose an employee to see their current projects. Tick, untick or change the role of one project or several, then save. Roles come from Users & Roles."
      />
      <div className="content-card">
        <Lookup
          field={{
            key: "employee",
            label: "Employee",
            lookup: "/employees",
            required: true,
          }}
          value={employee}
          onChange={(v) => {
            setEmployee(v);
            setNotice(null);
          }}
        />
        <div className="enterprise-filters">
          <TextField
            label="Effective from (added / removed projects)"
            type="date"
            value={from}
            onChange={(e) => setFrom(e.target.value)}
            slotProps={{ inputLabel: { shrink: true } }}
          />
          <TextField
            label="Effective to (optional, added projects)"
            type="date"
            value={to}
            onChange={(e) => setTo(e.target.value)}
            slotProps={{ inputLabel: { shrink: true } }}
          />
          <TextField
            label="Reason for change"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
        </div>
        {roles && !roleList.length && (
          <Alert severity="warning">
            No roles yet. Create roles in Users &amp; Roles first; they are
            used here and everywhere else.
          </Alert>
        )}
        {projects?.items.map((p) => (
          <div className="evidence-row" key={p.id}>
            <FormControlLabel
              control={
                <Checkbox
                  disabled={!employee}
                  checked={p.id in chosen}
                  onChange={(e) => {
                    if (e.target.checked)
                      setChosen({
                        ...chosen,
                        [p.id]: saved[p.id] || roleList[0]?.id || "",
                      });
                    else {
                      const next = { ...chosen };
                      delete next[p.id];
                      setChosen(next);
                    }
                  }}
                />
              }
              label={
                String(p.name) +
                (p.id in saved && !(p.id in chosen) ? " (will be removed)" : "") +
                (!(p.id in saved) && p.id in chosen ? " (new)" : "")
              }
            />
            {p.id in chosen && (
              <TextField
                select
                label="Role"
                value={
                  roleList.some((r) => r.id === chosen[p.id]) ||
                  chosen[p.id] === saved[p.id]
                    ? chosen[p.id]
                    : ""
                }
                onChange={(e) =>
                  setChosen({ ...chosen, [p.id]: e.target.value })
                }
              >
                {saved[p.id] &&
                  !roleList.some((r) => r.id === saved[p.id]) && (
                    <MenuItem value={saved[p.id]} disabled>
                      {savedNames[saved[p.id]]} (old role — choose one from Users &amp; Roles to change)
                    </MenuItem>
                  )}
                {roleList.map((r) => (
                  <MenuItem key={r.id} value={r.id}>
                    {String(r.name)}
                  </MenuItem>
                ))}
              </TextField>
            )}
          </div>
        ))}
        <Button
          variant="contained"
          disabled={
            busy ||
            !employee ||
            !dirty ||
            (needsDate && !from) ||
            reason.trim().length < 3 ||
            Object.entries(chosen).some(
              ([p, r]) =>
                saved[p] !== r && !roleList.some((role) => role.id === r),
            )
          }
          onClick={async () => {
            setBusy(true);
            setNotice(null);
            try {
              await api.post(base + "/project-assignments/batch", {
                employee_id: employee,
                effective_from: from || null,
                effective_to: to || null,
                reason,
                projects: Object.entries(chosen).map(
                  ([project_id, role_id]) => ({ project_id, role_id }),
                ),
              });
              setNotice({
                ok: true,
                text: `Saved: ${added.length} added, ${changed.length} role changed, ${removed.length} removed. KPA lines follow the employee's projects.`,
              });
              setReason("");
              await cache.invalidateQueries();
            } catch (e) {
              setNotice({ ok: false, text: errorMessage(e) });
            } finally {
              setBusy(false);
            }
          }}
        >
          Save changes
        </Button>
        {employee && !dirty && (
          <p className="muted">No changes yet. Tick, untick or change a role to save.</p>
        )}
        {notice && (
          <Alert severity={notice.ok ? "success" : "error"}>{notice.text}</Alert>
        )}
      </div>
    </>
  );
}

export function KpaConfiguration() {
  const cache = useQueryClient();
  const [kpa, setKpa] = useState(""),
    [type, setType] = useState("Number"),
    [minimum, setMinimum] = useState(""),
    [maximum, setMaximum] = useState(""),
    [threshold, setThreshold] = useState(""),
    [weights, setWeights] = useState("{}"),
    [notice, setNotice] = useState("");
  const { data: detail } = useQuery({
    queryKey: ["kpa-config", kpa],
    queryFn: () => get<RecordRow>(base + `/kpa/${kpa}`),
    enabled: !!kpa,
  });
  useEffect(() => {
    const rules = (detail?.validation_rules || {}) as Record<string, unknown>;
    setType(String(rules.data_type || "Number"));
    setMinimum(
      rules.minimum === undefined || rules.minimum === null
        ? ""
        : String(rules.minimum),
    );
    setMaximum(
      rules.maximum === undefined || rules.maximum === null
        ? ""
        : String(rules.maximum),
    );
    setThreshold(
      rules.variance_threshold === undefined ||
        rules.variance_threshold === null
        ? ""
        : String(rules.variance_threshold),
    );
    setWeights(JSON.stringify(rules.weights || {}, null, 2));
  }, [detail]);
  return (
    <>
      <Heading
        title="KPA Validation & Aggregation Rules"
        description="Configure data types, bounds, variance reasons and reporting-month weights. Existing assignment snapshots retain their rules."
      />
      <div className="content-card">
        <Lookup
          field={{
            key: "kpa",
            label: "Original KPA",
            lookup: "/performance/directory",
          }}
          value={kpa}
          onChange={(v) => {
            setKpa(v);
            setNotice("");
          }}
        />
        {detail && (
          <p>
            {String(detail.code)} · {String(detail.description || detail.name)}
          </p>
        )}
        <TextField
          select
          label="Data type"
          value={type}
          onChange={(e) => setType(e.target.value)}
        >
          {[
            "Number",
            "Percentage",
            "Money",
            "Days",
            "Date",
            "Text",
            "Boolean",
            "Ratio",
          ].map((v) => (
            <MenuItem key={v} value={v}>
              {v}
            </MenuItem>
          ))}
        </TextField>
        <div className="enterprise-filters">
          <TextField
            label="Minimum (optional)"
            type="number"
            value={minimum}
            onChange={(e) => setMinimum(e.target.value)}
          />
          <TextField
            label="Maximum (optional)"
            type="number"
            value={maximum}
            onChange={(e) => setMaximum(e.target.value)}
          />
          <TextField
            label="Variance reason below achievement (%)"
            type="number"
            value={threshold}
            onChange={(e) => setThreshold(e.target.value)}
          />
        </div>
        <TextField
          label="Monthly aggregation weights (JSON: YYYY-MM to weight)"
          multiline
          minRows={3}
          value={weights}
          onChange={(e) => setWeights(e.target.value)}
        />
        <p className="muted">
          Percentage achievements may exceed 100%. Leave bounds empty unless
          your KPA policy defines them. Weighted aggregation requires a positive
          configured weight for each reporting month.
        </p>
        <Button
          variant="contained"
          disabled={!detail}
          onClick={async () => {
            try {
              await api.put(base + `/kpa/${kpa}/rules`, {
                data_type: type,
                minimum: minimum ? Number(minimum) : null,
                maximum: maximum ? Number(maximum) : null,
                variance_threshold: threshold ? Number(threshold) : null,
                weights: JSON.parse(weights),
                version: detail?.version,
              });
              setNotice("Rules saved for new KPA assignments");
              cache.invalidateQueries();
            } catch (e) {
              setNotice(errorMessage(e));
            }
          }}
        >
          Save rules
        </Button>
        {notice && <Alert>{notice}</Alert>}
      </div>
    </>
  );
}
