import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Badge, IconButton, Menu } from "@mui/material";
import { Bell } from "lucide-react";
import { get } from "../../api/client";
import "./pm.css";

type Item = { id: string; kind: string; priority: number; title: string; detail: string; at: string | null; route: string };
const DOT: Record<number, string> = { 1: "#b3261e", 2: "#c77700", 3: "#7f95ab" };

/** Header bell on Project Monitoring pages: pending actions; each opens the exact window and record. */
export function MonitoringBell() {
  const nav = useNavigate();
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const { data } = useQuery({ queryKey: ["pm", "notifications"], refetchInterval: 120_000, retry: false,
    queryFn: () => get<{ count: number; items: Item[] }>("/monitoring/notifications") });
  return (
    <>
      <IconButton aria-label="Notifications & pending actions" onClick={(e) => setAnchor(e.currentTarget)}>
        <Badge badgeContent={data?.count || 0} color="primary"><Bell size={20} /></Badge>
      </IconButton>
      <Menu anchorEl={anchor} open={!!anchor} onClose={() => setAnchor(null)}>
        <div className="pm-bell-list">
          <div style={{ padding: "8px 12px", fontWeight: 600, color: "#0f2a4a" }}>Notifications & Pending Actions</div>
          {!data?.items.length && <div className="pm-empty">Nothing is waiting for you.</div>}
          {data?.items.map((i) => (
            <div key={i.id} className="pm-bell-item" role="menuitem" tabIndex={0}
              onClick={() => { setAnchor(null); nav(i.route); }} onKeyDown={(e) => e.key === "Enter" && (setAnchor(null), nav(i.route))}>
              <span style={{ display: "flex", gap: 8, alignItems: "center" }}>
                <span style={{ width: 8, height: 8, borderRadius: "50%", background: DOT[i.priority] || DOT[3], flexShrink: 0 }} />
                <b style={{ fontSize: 13 }}>{i.title}</b>
              </span>
              <span className="pm-small pm-muted">{i.detail}</span>
            </div>
          ))}
        </div>
      </Menu>
    </>
  );
}
