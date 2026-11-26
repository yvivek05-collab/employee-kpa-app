import { useEffect, useMemo, useState } from "react";
import "./falling-flowers.css";

const COLORS = [
  ["#ff8fab", "#ffd166"], // pink petals, yellow centre
  ["#ffb703", "#fb8500"], // marigold
  ["#f72585", "#ffe5ec"], // magenta
  ["#ffffff", "#ffd166"], // white jasmine
  ["#ff6b6b", "#fff3b0"], // red
  ["#c77dff", "#fff3b0"], // violet
];

function Flower({ petal, centre }: { petal: string; centre: string }) {
  return (
    <svg viewBox="-20 -20 40 40" aria-hidden="true" focusable="false">
      {[0, 72, 144, 216, 288].map((angle) => (
        <ellipse
          key={angle}
          cx="0"
          cy="-9"
          rx="6.5"
          ry="10"
          fill={petal}
          stroke="rgba(0,0,0,.12)"
          strokeWidth=".6"
          transform={`rotate(${angle})`}
        />
      ))}
      <circle r="5" fill={centre} stroke="rgba(0,0,0,.15)" strokeWidth=".6" />
    </svg>
  );
}

/**
 * Flowers drifting down over the page. Purely decorative: it never takes clicks and
 * is hidden for people who ask the system for reduced motion.
 * With `duration`, new flowers stop after that many milliseconds and the layer removes itself.
 */
export function FallingFlowers({
  count = 26,
  duration,
  seconds,
}: {
  count?: number;
  duration?: number;
  /** Fill the screen at once, keep falling for this long, then fade away. */
  seconds?: number;
}) {
  const [active, setActive] = useState(true);
  const [fading, setFading] = useState(false);
  useEffect(() => {
    if (seconds) {
      const fade = window.setTimeout(() => setFading(true), seconds * 1000);
      const end = window.setTimeout(() => setActive(false), seconds * 1000 + 1200);
      return () => {
        window.clearTimeout(fade);
        window.clearTimeout(end);
      };
    }
    if (!duration) return;
    // Let the last flowers finish falling before removing the layer.
    const timer = window.setTimeout(() => setActive(false), duration + 9000);
    return () => window.clearTimeout(timer);
  }, [duration, seconds]);
  const flowers = useMemo(
    () =>
      Array.from({ length: count }, (_, i) => {
        const [petal, centre] = COLORS[i % COLORS.length];
        return {
          petal,
          centre,
          left: Math.random() * 100,
          size: 14 + Math.random() * 18,
          fall: seconds ? 4 + Math.random() * 4 : 7 + Math.random() * 6,
          // Short show: start everything within the duration; looping: spread over one fall
          // (a negative delay starts a flower part-way down, so the screen fills at once).
          delay: duration ? Math.random() * (duration / 1000) : -Math.random() * (seconds ? 8 : 13),
          sway: 20 + Math.random() * 50,
          spin: (Math.random() > 0.5 ? 1 : -1) * (180 + Math.random() * 360),
        };
      }),
    [count, duration, seconds],
  );
  if (!active) return null;
  return (
    <div className={fading ? "falling-flowers fading" : "falling-flowers"} aria-hidden="true">
      {flowers.map((f, i) => (
        <span
          key={i}
          className={duration ? "flower once" : "flower"}
          style={
            {
              left: `${f.left}%`,
              width: f.size,
              height: f.size,
              animationDuration: `${f.fall}s`,
              animationDelay: `${f.delay}s`,
              "--sway": `${f.sway}px`,
              "--spin": `${f.spin}deg`,
            } as React.CSSProperties
          }
        >
          <Flower petal={f.petal} centre={f.centre} />
        </span>
      ))}
    </div>
  );
}
