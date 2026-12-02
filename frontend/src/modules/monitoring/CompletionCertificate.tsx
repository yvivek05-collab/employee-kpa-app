import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Alert, Button } from "@mui/material";
import { api, get, errorMessage } from "../../api/client";

type Details = { corporate: boolean; admin: boolean; canUpload: boolean; files: { id: string; file_name: string }[] };

export function CompletionCertificate({ pid }: { pid: string }) {
  const path = "/monitoring/projects/" + pid + "/completion-certificates";
  const query = useQuery({ queryKey: ["completion-certificates", pid], queryFn: () => get<Details>(path) });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const data = query.data;
  if (query.error) return <Alert severity="warning">{errorMessage(query.error)}</Alert>;
  if (!data?.corporate) return null;
  async function upload(file: File) {
    setBusy(true); setError("");
    try {
      await api.post(path, file, { params: { filename: file.name }, headers: { "Content-Type": "application/octet-stream" } });
      await query.refetch();
    } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  }
  async function view(id: string, name: string) {
    try {
      const r = await api.get(path + "/" + id, { responseType: "blob" });
      const url = URL.createObjectURL(r.data);
      const link = document.createElement("a");
      link.href = url; link.rel = "noopener noreferrer";
      if (r.data.type === "application/pdf" || ["image/png","image/jpeg"].includes(r.data.type)) link.target = "_blank";
      else link.download = name;
      link.click(); setTimeout(() => URL.revokeObjectURL(url), 300000);
    } catch (e) { setError(errorMessage(e)); }
  }
  return <div><strong>Completion certificate</strong>
    {data.files.map(f => <div key={f.id}>{f.file_name} <Button onClick={() => view(f.id, f.file_name)}>View</Button></div>)}
    {!data.files.length && <p>{data.admin ? "Optional for Admin" : "Required before saving actual completion"}</p>}
    {data.canUpload && <Button component="label" disabled={busy}>Upload certificate<input hidden type="file" onChange={e => {
      const file = e.target.files?.[0]; if (file) void upload(file); e.target.value = "";
    }} /></Button>}
    {error && <Alert severity="error">{error}</Alert>}
  </div>;
}
