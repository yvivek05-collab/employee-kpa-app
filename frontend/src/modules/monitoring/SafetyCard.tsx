import { useEffect, useState } from "react";

type Props = { lastLti?: string; serverTime?: string; serverReceivedAt?: number };
const DAY = 86400000;

/** Calendar days and elapsed hours since the last LTI, based on the server clock. */
export function SafetyCard({lastLti, serverTime, serverReceivedAt}: Props) {
  const server = Date.parse(serverTime || "");
  const clock = () => Number.isFinite(server) && serverReceivedAt != null ? server + Math.max(0, performance.now() - serverReceivedAt) : NaN;
  const [now, setNow] = useState(clock);
  useEffect(() => { setNow(clock()); const timer = window.setInterval(() => setNow(clock()), 60000); return () => window.clearInterval(timer); }, [serverTime, serverReceivedAt]);
  const dateParts = Number.isFinite(now) ? new Intl.DateTimeFormat("en-GB", {timeZone:"Asia/Kolkata", year:"numeric", month:"2-digit", day:"2-digit"}).formatToParts(new Date(now)) : [];
  const part = (type: string) => dateParts.find(p => p.type === type)?.value || "";
  const today = dateParts.length ? `${part("year")}-${part("month")}-${part("day")}` : "";
  const valid = (value: string) => { const d = new Date(value + "T00:00:00Z"); return !Number.isNaN(d.valueOf()) && d.toISOString().slice(0,10) === value; };
  const days = lastLti && valid(lastLti) && today && valid(today) && lastLti <= today ? Math.floor((Date.parse(today + "T00:00:00Z") - Date.parse(lastLti + "T00:00:00Z")) / DAY) : null;
  const format = (value?: string) => value && valid(value) ? new Date(value + "T00:00:00Z").toLocaleDateString("en-GB", {day:"2-digit",month:"short",year:"numeric",timeZone:"UTC"}).toUpperCase() : "—";
  const max = Math.max(1200, Math.ceil((days || 0) / 200) * 200);
  const angle = Math.PI + Math.PI * Math.min(1, (days || 0) / max);
  const nx = 408 + Math.cos(angle) * 290, ny = 506 + Math.sin(angle) * 290;
  const marks = Array.from({length:13}, (_, i) => { const a = Math.PI + Math.PI * i / 12; return { x:408 + Math.cos(a)*315, y:506 + Math.sin(a)*315, label:Math.round(max*i/12) }; });
  return <svg role="img" aria-label={`Lost time injury free: ${days == null ? "last LTI date not set" : `${days} days since last LTI`}`} viewBox="0 0 1200 650" style={{display:"block",width:"100%",height:"100%",maxHeight:"100%"}} preserveAspectRatio="xMidYMid meet">
    <defs><linearGradient id="safety-bg" x2="0" y2="1"><stop stopColor="#f4f9ff"/><stop offset="1" stopColor="#bfd5e4"/></linearGradient><linearGradient id="safety-metal"><stop stopColor="#506277"/><stop offset=".3" stopColor="#f5fcff"/><stop offset=".6" stopColor="#66788a"/><stop offset="1" stopColor="#eef8ff"/></linearGradient><radialGradient id="safety-dial"><stop stopColor="#173b59"/><stop offset="1" stopColor="#03162a"/></radialGradient></defs>
    <rect width="1200" height="650" rx="24" fill="url(#safety-bg)"/>
    <image href="/branding/corridor-steel-plant.png" x="0" y="75" width="1200" height="470" opacity=".20" preserveAspectRatio="xMidYMid slice"/>
    <text x="55" y="68" fill="#062344" fontSize="51" fontWeight="900">LOST TIME INJURY FREE</text>
    <path d="M55 83H745" stroke="#72c72a" strokeWidth="7"/>
    <rect x="795" y="24" width="375" height="57" rx="12" fill="#062746" stroke="#69c927" strokeWidth="5"/><text x="982" y="61" fill="white" fontSize="27" fontWeight="bold" textAnchor="middle">LAST LTI: {format(lastLti)}</text>
    <path d="M55 530 A353 353 0 0 1 761 530" fill="none" stroke="url(#safety-metal)" strokeWidth="38"/>
    <path d="M82 530 A326 326 0 0 1 734 530" fill="none" stroke="#64c725" strokeWidth="11"/>
    <path d="M122 530 A286 286 0 0 1 694 530" fill="none" stroke="#d5e6ef" strokeWidth="54"/>
    {marks.map((mark,i) => <text key={i} x={mark.x} y={mark.y} fill="#0a243d" fontSize="23" fontWeight="bold" textAnchor="middle">{mark.label.toLocaleString("en-IN")}</text>)}
    <circle cx="408" cy="506" r="205" fill="url(#safety-dial)" stroke="url(#safety-metal)" strokeWidth="17"/>
    <text x="408" y="412" fill="white" fontSize="96" fontWeight="900" textAnchor="middle">{days == null ? "—" : days.toLocaleString("en-IN")}</text>
    <path d="M250 429H566" stroke="#80d72c" strokeWidth="5"/><text x="408" y="466" fill="white" fontSize="27" fontWeight="bold" textAnchor="middle">DAYS WITHOUT LTI</text>
    <path d={`M408 506 L${nx} ${ny} L425 518 Z`} fill="#76d628" stroke="#173e19" strokeWidth="3"/><circle cx="408" cy="506" r="34" fill="url(#safety-metal)" stroke="#344659" strokeWidth="8"/>
    <rect x="810" y="239" width="345" height="150" rx="22" fill="url(#safety-dial)" stroke="url(#safety-metal)" strokeWidth="12"/><text x="982" y="315" fill="white" fontSize="71" fontWeight="900" textAnchor="middle">{days == null ? "—" : (days * 24).toLocaleString("en-IN")}</text><path d="M846 329H1118" stroke="#ffb900" strokeWidth="5"/><text x="982" y="364" fill="white" fontSize="28" fontWeight="bold" textAnchor="middle">SAFE HOURS</text>
    <path d="M918 497 Q918 418 995 418 Q1070 418 1073 497 L1091 513 H900 Z" fill="#f6bb1b" stroke="#b87d00" strokeWidth="5"/><path d="M995 418V492 M950 428 L960 494 M1038 429 L1028 494" stroke="#d99900" strokeWidth="5"/>
    <rect x="0" y="560" width="1200" height="90" rx="12" fill="#062746"/><path d="M27 641L70 568 M52 641L95 568" stroke="#78cf2e" strokeWidth="11"/><text x="116" y="615" fill="white" fontSize="38" fontWeight="900">SAFETY IS EVERYONE’S RESPONSIBILITY</text><text x="1174" y="620" fill="#b8ddf0" fontSize="19" textAnchor="end">AS OF {format(today)}</text>
  </svg>;
}
