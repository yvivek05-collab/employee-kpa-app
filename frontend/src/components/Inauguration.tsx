import { useEffect, useState } from "react";
import { Button, IconButton } from "@mui/material";
import { Volume2, X } from "lucide-react";
import { api } from "../api/client";
import { FallingFlowers } from "./FallingFlowers";
import { useAuth } from "../context/AuthContext";
import { useBranding } from "../context/branding";
import "./inauguration.css";

export const INAUGURATION_MESSAGE =
  "Thank you, {name}, for inaugurating the portal. Welcome to Sutradhar PM. The system helps teams plan and monitor projects, track physical progress and expenditure, record daily progress and manpower, manage approvals and reports, and display project updates on the corridor TV. Together, let's build a smarter, stronger, and performance-driven future.";
export type InaugurationVoice = { mode: "system" | "recording"; voice: string; message: string; audio: string | null };
const SECONDS = 10;

// Sound and the "done" record happen once per page load, even if effects run twice.
let played = false;

/** A short rising chime, made in the browser (no sound file needed on the LAN). */
function chime() {
  try {
    const Ctx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    const ctx = new Ctx();
    [523.25, 659.25, 783.99, 1046.5].forEach((freq, i) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      const at = ctx.currentTime + i * 0.18;
      osc.type = "sine";
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0.0001, at);
      gain.gain.exponentialRampToValueAtTime(0.25, at + 0.03);
      gain.gain.exponentialRampToValueAtTime(0.0001, at + 0.9);
      osc.connect(gain).connect(ctx.destination);
      osc.start(at);
      osc.stop(at + 1);
    });
    window.setTimeout(() => ctx.close().catch(() => undefined), 2500);
  } catch {
    // No audio device: the spoken message still tries on its own.
  }
}

/** Speaks the message with an installed voice (Indian English when available). */
function speak(message: string, voiceName: string, onBlocked: () => void) {
  const synth = window.speechSynthesis;
  if (!synth || typeof SpeechSynthesisUtterance === "undefined") {
    onBlocked();
    return;
  }
  const say = () => {
    const voices = synth.getVoices();
    const local = voices.filter((v) => v.localService);
    const pick = (list: SpeechSynthesisVoice[]) =>
      list.find((v) => v.lang === "en-IN") ||
      list.find((v) => v.lang.startsWith("en-GB")) ||
      list.find((v) => v.lang.startsWith("en"));
    const utterance = new SpeechSynthesisUtterance(message);
    const voice = voices.find(v => v.voiceURI === voiceName || v.name === voiceName) || pick(local) || pick(voices);
    if (voice) utterance.voice = voice;
    utterance.lang = voice?.lang || "en-IN";
    utterance.rate = 0.92;
    utterance.pitch = 1;
    utterance.onerror = (e) => {
      if (e.error !== "interrupted" && e.error !== "canceled") onBlocked();
    };
    synth.cancel();
    synth.speak(utterance);
  };
  // Voices load asynchronously the first time.
  if (synth.getVoices().length) say();
  else {
    let done = false;
    const once = () => {
      if (done) return;
      done = true;
      say();
    };
    synth.addEventListener("voiceschanged", once, { once: true });
    window.setTimeout(once, 700);
  }
}

/**
 * The portal inauguration, played for the user an administrator chose
 * (System Settings → Portal Inauguration): flowers fall for 10 seconds, a chime
 * plays and the message is spoken. It is recorded so it plays only once.
 */
export function Inauguration({ preview = false, settings, person, onClose }: { preview?: boolean; settings?: InaugurationVoice; person?: string; onClose?: () => void }) {
  const brand = useBranding();
  const auth = useAuth();
  const chosen = settings || auth.user?.inauguration_voice || { mode: "system" as const, voice: "", message: INAUGURATION_MESSAGE, audio: null };
  const name = person || auth.user?.full_name || "the inaugurating person";
  const message = (chosen.message || INAUGURATION_MESSAGE).replaceAll("{name}", name);
  const [visible, setVisible] = useState(true);
  const [blocked, setBlocked] = useState(false);
  const [audio] = useState(() => chosen.mode === "recording" && chosen.audio ? new Audio(chosen.audio) : null);
  const play = () => {
    setBlocked(false);
    chime();
    if (audio) { audio.currentTime = 0; audio.play().catch(() => setBlocked(true)); }
    else speak(message, chosen.voice, () => setBlocked(true));
  };
  useEffect(() => {
    if (preview || !played) {
      if (!preview) { played = true; api.post("/auth/inaugurated").catch(() => undefined); }
      play();
    }
    const hide = window.setTimeout(() => { setVisible(false); onClose?.(); }, 60000);
    return () => { window.clearTimeout(hide); audio?.pause(); window.speechSynthesis?.cancel(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return (
    <>
      <FallingFlowers count={70} seconds={SECONDS} />
      {visible && <div className="inauguration-banner" role="status" aria-live="polite">
        <IconButton size="small" className="inauguration-close" aria-label="Close" onClick={() => { audio?.pause(); window.speechSynthesis?.cancel(); setVisible(false); onClose?.(); }}><X size={18} /></IconButton>
        <span className="inauguration-eyebrow">{preview ? "Trial run · " : ""}{brand.application_name} · {brand.short_name}</span>
        <strong className="inauguration-title">Portal Successfully Inaugurated</strong>
        <p>{message}</p>
        {blocked && <Button size="small" variant="contained" startIcon={<Volume2 size={16} />} onClick={play}>Play message</Button>}
      </div>}
    </>
  );
}
