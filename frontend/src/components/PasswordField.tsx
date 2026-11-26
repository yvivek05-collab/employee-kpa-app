import { useState } from "react";
import { IconButton, InputAdornment, TextField, type TextFieldProps } from "@mui/material";
import { Check, Eye, EyeOff, X } from "lucide-react";

// Mirrors backend hash_password(): 12-256 characters, uppercase, lowercase, a number and a symbol.
export const passwordRules: { label: string; ok: (value: string) => boolean }[] = [
  { label: "At least 12 characters", ok: (v) => v.length >= 12 && v.length <= 256 },
  { label: "An uppercase letter (A–Z)", ok: (v) => /\p{Lu}/u.test(v) },
  { label: "A lowercase letter (a–z)", ok: (v) => /\p{Ll}/u.test(v) },
  { label: "A number (0–9)", ok: (v) => /\p{Nd}/u.test(v) },
  { label: "A symbol (e.g. ! @ # $ %)", ok: (v) => /[^\p{L}\p{N}]/u.test(v) },
];

export const passwordValid = (value: string) => passwordRules.every((rule) => rule.ok(value));

type Props = Omit<TextFieldProps, "type" | "value" | "onChange"> & {
  value?: string;
  onChange?: (value: string) => void;
  /** Show the live requirement checklist under the field (for new passwords). */
  showRules?: boolean;
};

export function PasswordField({ value, onChange, showRules = false, slotProps, ...rest }: Props) {
  const [visible, setVisible] = useState(false);
  const [own, setOwn] = useState("");
  const current = value ?? own;
  return (
    <div className="password-field" style={{ flex: 1, minWidth: 0 }}>
      <TextField
        {...rest}
        fullWidth={rest.fullWidth ?? true}
        type={visible ? "text" : "password"}
        value={current}
        onChange={(e) => {
          setOwn(e.target.value);
          onChange?.(e.target.value);
        }}
        slotProps={{
          ...slotProps,
          input: {
            endAdornment: (
              <InputAdornment position="end">
                <IconButton
                  aria-label={visible ? "Hide password" : "Show password"}
                  onClick={() => setVisible((v) => !v)}
                  onMouseDown={(e) => e.preventDefault()}
                  edge="end"
                  size="small"
                >
                  {visible ? <EyeOff size={18} /> : <Eye size={18} />}
                </IconButton>
              </InputAdornment>
            ),
          },
        }}
      />
      {showRules && current.length > 0 && (
        <ul className="password-rules" aria-label="Password requirements">
          {passwordRules.map((rule) => {
            const ok = rule.ok(current);
            return (
              <li key={rule.label} style={{ color: ok ? "#1b7f3b" : "#b42318", display: "flex", alignItems: "center", gap: 6, fontSize: 13 }}>
                {ok ? <Check size={14} /> : <X size={14} />}
                {rule.label}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
