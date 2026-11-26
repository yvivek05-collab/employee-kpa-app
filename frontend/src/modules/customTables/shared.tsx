/** Custom Table Builder: shared types, value display and the condition editor. */
import { Button, Checkbox, IconButton, ListItemText, MenuItem, TextField } from "@mui/material";
import { Plus, Trash2 } from "lucide-react";
import axios from "axios";
import { errorMessage } from "../../api/client";
import "../monitoring/pm.css";
import "./custom-tables.css";

export type Opt = { value: string; label: string };
export type Lookup = { id: string; label: string };
export type Lookups = Record<string, Lookup[]>;
export type CondItem = { field: string; op: string; value?: unknown; value_field?: string | null };
export type Cond = { match: "all" | "any"; items: CondItem[] } | null;
export type Column = {
  key: string; header: string; type: string; width: number; align: "left" | "center" | "right"; frozen: boolean; hidden: boolean;
  required: boolean; readonly: boolean; unique: boolean; default: unknown; min: number | null; max: number | null;
  min_length: number | null; max_length: number | null; precision: number | null; date_min: string | null; date_max: string | null;
  options: string[]; edit_stage: string; edit_roles: string[]; edit_users: string[]; required_if: Cond; formula: string | null;
  result_type: string; aggregate: string | null; help: string; retired?: boolean;
};
export type CellRule = { id: string; name: string; when: Cond; columns: string[]; effect: string; roles: string[]; value: unknown };
export type Format = { id: string; name: string; when: Cond; columns: string[]; color: string; background: string | null; text: string | null; bold: boolean };
export type AlertRule = { id: string; name: string; when: Cond; level: string; message: string };
export type Definition = {
  columns: Column[]; cell_rules: CellRule[]; formats: Format[]; alerts: AlertRule[];
  settings: { workflow: boolean; group_by: string | null; sort_by: string | null; sort_dir: "asc" | "desc" };
};
export type Issue = { where: string; message: string };
export type Meta = {
  types: Opt[]; result_types: Opt[]; rights: Opt[]; holders: (Opt & { kind: string })[]; roles: { id: string; name: string }[];
  menus: (Opt & { module: string; group: string; prefix: string })[]; links: Opt[]; ops: (Opt & { needs_value: boolean })[];
  effects: Opt[]; colors: { value: string; background: string; text: string }[]; edit_stages: Opt[]; row_facts: Opt[];
  row_statuses: string[]; functions: { syntax: string; help: string }[]; is_admin: boolean;
};
export type TableInfo = {
  id: string; code: string; name: string; description: string; menu: string; module: string; group: string; path: string;
  scope: "common" | "project"; links: string[]; status: string; status_reason: string; current_version: number | null;
  draft_version: number | null; rows: number; updated_at: string; updated_by?: string; my_rights?: string[]; is_admin?: boolean;
};
export type CellState = { ro: boolean; hidden: boolean; req: boolean };
export type Style = { bg: string | null; fg: string | null; bold: boolean; rule: string } | null;
export type EvalRow = {
  values: Record<string, unknown>; cells: Record<string, CellState>; style: Style; cell_styles: Record<string, Style>;
  alerts: string[]; formula_errors: Record<string, string>; issues: Record<string, string>;
};

export const clean = (e: unknown) => errorMessage(e);
export const msgOf = (r: { data: { message: string } }) => r.data.message;
export const isAxiosError = axios.isAxiosError;

export const NUMERIC = new Set(["integer", "decimal", "currency", "percentage"]);
export const LOOKUP_TYPES = new Set(["user", "project", "department", "vendor"]);

export function blank(v: unknown) {
  return v === null || v === undefined || v === "" || (Array.isArray(v) && !v.length);
}

/** The data type a column shows as (a formula shows as its result type). */
export function shownType(c: Column) {
  if (c.type !== "formula") return c.type;
  return ({ number: "decimal", currency: "currency", percentage: "percentage", date: "date", text: "text", yesno: "yesno" } as Record<string, string>)[c.result_type] || "decimal";
}

const inr = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 6 });

export function display(c: Column, v: unknown, lookups?: Lookups): string {
  if (blank(v)) return "";
  const t = shownType(c);
  const places = c.precision ?? 2;
  if (t === "yesno") return v === true ? "Yes" : v === false ? "No" : String(v);
  if (t === "date") { const s = String(v).slice(0, 10).split("-"); return s.length === 3 ? `${s[2]}-${s[1]}-${s[0]}` : String(v); }
  if (t === "datetime") { const [d, tm] = String(v).split("T"); const s = d.split("-"); return `${s[2]}-${s[1]}-${s[0]} ${(tm || "").slice(0, 5)}`; }
  if (t === "currency") return "₹ " + Number(v).toLocaleString("en-IN", { minimumFractionDigits: places, maximumFractionDigits: places });
  if (t === "decimal") return Number(v).toLocaleString("en-IN", { minimumFractionDigits: 0, maximumFractionDigits: places });
  if (t === "integer") return inr.format(Number(v));
  if (t === "percentage") return `${Number(v).toLocaleString("en-IN", { maximumFractionDigits: places })}%`;
  if (t === "multiselect") return Array.isArray(v) ? v.join(", ") : String(v);
  if (t === "attachment") return Array.isArray(v) ? `${v.length} file(s)` : "";
  if (LOOKUP_TYPES.has(t) && lookups) return lookups[t]?.find((x) => x.id === v)?.label || String(v);
  return String(v);
}

export function totalOf(c: Column, values: unknown[]): string {
  const agg = c.aggregate;
  if (!agg) return "";
  if (agg === "count") return String(values.filter((v) => !blank(v)).length);
  const nums = values.filter((v) => typeof v === "number") as number[];
  if (!nums.length) return "";
  const val = agg === "sum" ? nums.reduce((a, b) => a + b, 0) : agg === "avg" ? nums.reduce((a, b) => a + b, 0) / nums.length : agg === "min" ? Math.min(...nums) : Math.max(...nums);
  const as: Column = { ...c, type: NUMERIC.has(shownType(c)) ? shownType(c) : "decimal" };
  return (agg === "avg" ? "Avg " : agg === "min" ? "Min " : agg === "max" ? "Max " : "") + display({ ...as, type: as.type === "integer" ? "decimal" : as.type }, val);
}

export function newKey(prefix = "c") {
  return `${prefix}_${Math.random().toString(16).slice(2, 12)}`;
}

export function newColumn(header = ""): Column {
  return {
    key: newKey(), header, type: "text", width: 160, align: "left", frozen: false, hidden: false, required: false, readonly: false,
    unique: false, default: null, min: null, max: null, min_length: null, max_length: null, precision: null, date_min: null, date_max: null,
    options: [], edit_stage: "draft", edit_roles: [], edit_users: [], required_if: null, formula: null, result_type: "number",
    aggregate: null, help: "",
  };
}

/** Columns plus row facts usable in a condition. */
export function fieldOptions(columns: Column[], meta: Meta): Opt[] {
  return [...columns.filter((c) => !c.retired).map((c) => ({ value: c.key, label: c.header || "(no header)" })), ...meta.row_facts];
}

export function CondEditor({ value, onChange, columns, meta, lookups, label = "When" }: {
  value: Cond; onChange: (c: Cond) => void; columns: Column[]; meta: Meta; lookups?: Lookups; label?: string;
}) {
  const fields = fieldOptions(columns, meta);
  const items = value?.items || [];
  const set = (items: CondItem[]) => onChange(items.length ? { match: value?.match || "all", items } : null);
  const colOf = (k: string) => columns.find((c) => c.key === k);
  return (
    <div className="ct-cond">
      <div className="ct-cond-head">
        <strong>{label}</strong>
        {items.length > 1 && (
          <TextField select size="small" value={value?.match || "all"} onChange={(e) => onChange({ match: e.target.value as "all" | "any", items })}>
            <MenuItem value="all">all of these hold</MenuItem>
            <MenuItem value="any">any of these holds</MenuItem>
          </TextField>
        )}
        {!items.length && <span className="pm-muted pm-small">always</span>}
      </div>
      {items.map((it, i) => {
        const op = meta.ops.find((o) => o.value === it.op);
        const col = colOf(it.field);
        const upd = (patch: Partial<CondItem>) => set(items.map((x, j) => (j === i ? { ...x, ...patch } : x)));
        return (
          <div className="ct-cond-row" key={i}>
            <TextField select size="small" label="Field" value={it.field} onChange={(e) => upd({ field: e.target.value })} sx={{ minWidth: 170 }}>
              {fields.map((f) => <MenuItem key={f.value} value={f.value}>{f.label}</MenuItem>)}
            </TextField>
            <TextField select size="small" label="Condition" value={it.op} onChange={(e) => upd({ op: e.target.value })} sx={{ minWidth: 170 }}>
              {meta.ops.map((o) => <MenuItem key={o.value} value={o.value}>{o.label}</MenuItem>)}
            </TextField>
            {op?.needs_value !== false && (
              it.field === "_role" ? (
                <TextField select size="small" label="Role" value={String(it.value ?? "")} onChange={(e) => upd({ value: e.target.value })} sx={{ minWidth: 170 }}>
                  {meta.holders.map((h) => <MenuItem key={h.value} value={h.value}>{h.label}</MenuItem>)}
                </TextField>
              ) : it.field === "_status" ? (
                <TextField select size="small" label="Status" value={String(it.value ?? "")} onChange={(e) => upd({ value: e.target.value })} sx={{ minWidth: 140 }}>
                  {meta.row_statuses.map((s) => <MenuItem key={s} value={s}>{s}</MenuItem>)}
                </TextField>
              ) : (it.field === "_project" || it.field === "_department") && lookups ? (
                <TextField select size="small" label="Value" value={String(it.value ?? "")} onChange={(e) => upd({ value: e.target.value })} sx={{ minWidth: 200 }}>
                  {(lookups[it.field.slice(1)] || []).map((x) => <MenuItem key={x.id} value={x.id}>{x.label}</MenuItem>)}
                </TextField>
              ) : col && (col.type === "dropdown" || col.type === "multiselect") && it.op !== "in" && it.op !== "not_in" ? (
                <TextField select size="small" label="Value" value={String(it.value ?? "")} onChange={(e) => upd({ value: e.target.value })} sx={{ minWidth: 150 }}>
                  {col.options.map((o) => <MenuItem key={o} value={o}>{o}</MenuItem>)}
                </TextField>
              ) : (
                <>
                  <TextField size="small" label={it.op === "within_days" ? "Days" : it.op === "in" || it.op === "not_in" ? "Values (comma separated)" : "Value"}
                    value={String(it.value ?? "")} disabled={!!it.value_field} onChange={(e) => upd({ value: e.target.value })} sx={{ minWidth: 140 }}
                    helperText={col && (col.type === "date" || col.type === "datetime") ? "yyyy-mm-dd or today" : undefined} />
                  {it.op !== "within_days" && it.op !== "in" && it.op !== "not_in" && it.op !== "contains" && (
                    <TextField select size="small" label="…or compare with column" value={it.value_field || ""} onChange={(e) => upd({ value_field: e.target.value || null })} sx={{ minWidth: 190 }}>
                      <MenuItem value="">(a fixed value)</MenuItem>
                      {columns.filter((c) => !c.retired && c.key !== it.field).map((c) => <MenuItem key={c.key} value={c.key}>{c.header}</MenuItem>)}
                    </TextField>
                  )}
                </>
              )
            )}
            <IconButton size="small" aria-label="Remove condition" onClick={() => set(items.filter((_, j) => j !== i))}><Trash2 size={16} /></IconButton>
          </div>
        );
      })}
      <Button size="small" startIcon={<Plus size={14} />} onClick={() => set([...items, { field: fields[0]?.value || "_status", op: "eq", value: "" }])}>Add condition</Button>
    </div>
  );
}

export function MultiPick({ label, value, options, onChange, minWidth = 220 }: {
  label: string; value: string[]; options: Opt[]; onChange: (v: string[]) => void; minWidth?: number;
}) {
  return (
    <TextField select size="small" label={label} value={value} sx={{ minWidth }}
      slotProps={{ select: { multiple: true, renderValue: (v) => (v as string[]).map((x) => options.find((o) => o.value === x)?.label || x).join(", ") } }}
      onChange={(e) => onChange(typeof e.target.value === "string" ? e.target.value.split(",") : (e.target.value as string[]))}>
      {options.map((o) => (
        <MenuItem key={o.value} value={o.value}>
          <Checkbox size="small" checked={value.includes(o.value)} />
          <ListItemText primary={o.label} />
        </MenuItem>
      ))}
    </TextField>
  );
}

export function statusPill(status: string) {
  const color = ({ Published: "green", Draft: "grey", Inactive: "amber", Archived: "grey", Submitted: "blue", Approved: "green", Rejected: "red" } as Record<string, string>)[status] || "grey";
  return <span className={`pm-pill ${color}`}>{status}</span>;
}
