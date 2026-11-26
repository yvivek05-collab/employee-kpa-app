/** Home dashboard: exception / delay alerts and pending approvals from published custom tables. */
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { get } from "../../api/client";
import type { TableInfo } from "./shared";
import "../monitoring/pm.css";
import "./custom-tables.css";

type Summary = TableInfo & { alerts: { id: string; name: string; level: string; message: string; count: number }[]; pending_approval: number };

export function CustomTableAlerts() {
  const { data } = useQuery({ queryKey: ["custom-alerts"], staleTime: 60_000, queryFn: () => get<Summary[]>("/custom-tables/alerts/summary") });
  if (!data?.length) return null;
  return (
    <section className="pm-card" style={{ marginTop: 16 }}>
      <header className="pm-card-head"><div><h2>Custom table alerts</h2><p>Exceptions, delays and rows waiting for your approval.</p></div></header>
      <div style={{ display: "grid", gap: 10 }}>
        {data.map((t) => (
          <div key={t.id} className="ct-alerts" style={{ alignItems: "center" }}>
            <Link to={t.path} style={{ minWidth: 200, fontWeight: 600, color: "#1b4f9c" }}>{t.name}</Link>
            {t.alerts.map((a) => <Link key={a.id} to={t.path} className={`ct-alert ${a.level}`} title={a.message} style={{ textDecoration: "none" }}><strong>{a.count}</strong> {a.name}</Link>)}
            {t.pending_approval > 0 && <Link to={t.path} className="ct-alert info" style={{ textDecoration: "none" }}><strong>{t.pending_approval}</strong> pending approval</Link>}
          </div>
        ))}
      </div>
    </section>
  );
}
