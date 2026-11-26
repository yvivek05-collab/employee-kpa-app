import { useState } from "react";
import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  IconButton,
  TextField,
} from "@mui/material";
import { Trash2 } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { api, errorMessage } from "../../api/client";
import type { RecordRow } from "../../types";
import { useAuth } from "../../context/AuthContext";
export function DeleteEmployeeButton({ employee }: { employee: RecordRow }) {
  const { can, user, clear } = useAuth();
  const cache = useQueryClient();
  const [open, setOpen] = useState(false),
    [reason, setReason] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  if (!can("employee.delete", true)) return null;
  return (
    <>
      <IconButton
        aria-label={`Delete ${String(employee.full_name || employee.employee_number)}`}
        color="error"
        size="small"
        onClick={() => {
          setOpen(true);
          setReason("");
          setError("");
        }}
      >
        <Trash2 size={16} />
      </IconButton>
      <Dialog
        open={open}
        onClose={() => {
          if (!busy) setOpen(false);
        }}
        maxWidth="sm"
        fullWidth
      >
        <DialogTitle>Delete employee?</DialogTitle>
        <DialogContent>
          <p>
            <strong>
              {String(employee.full_name || employee.employee_number)}
            </strong>{" "}
            · SAIL ID {String(employee.employee_number)}
          </p>
          <Alert severity="warning" sx={{ mb: 2 }}>
            This employee will be removed from the directory and their linked
            login will be disabled. Existing history and audit records will be
            retained.
          </Alert>
          {user?.employee_id === employee.id && (
            <Alert severity="warning" sx={{ mb: 2 }}>
              This is your own employee record. Deleting it will sign you out
              and disable your account.
            </Alert>
          )}
          {error && (
            <Alert severity="error" sx={{ mb: 2 }}>
              {error}
            </Alert>
          )}
          <TextField
            label="Reason for deletion"
            fullWidth
            required
            multiline
            minRows={2}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            inputProps={{ maxLength: 2000 }}
            disabled={busy}
          />
        </DialogContent>
        <DialogActions>
          <Button disabled={busy} onClick={() => setOpen(false)}>
            Cancel
          </Button>
          <Button
            color="error"
            variant="contained"
            disabled={busy || reason.trim().length < 3}
            onClick={async () => {
              setBusy(true);
              setError("");
              try {
                await api.delete(`/employees/${employee.id}`, {
                  data: { version: employee.version, reason: reason.trim() },
                });
                setOpen(false);
                if (user?.employee_id === employee.id) clear();
                else await cache.invalidateQueries();
              } catch (e) {
                setError(errorMessage(e));
              } finally {
                setBusy(false);
              }
            }}
          >
            {busy ? "Deleting…" : "Delete employee"}
          </Button>
        </DialogActions>
      </Dialog>
    </>
  );
}
