import { useLayoutEffect, useRef } from "react";

export type GreetingCharacter = {id:string; name:string; image:string};

/** The sign is part of the transparent artwork; the greeting stays editable. */
export function GreetingCutout({character, greeting}: {character:GreetingCharacter; greeting:string}) {
  const text = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    const element = text.current;
    if (!element) return;
    const fit = () => {
      let size = Math.max(8, element.clientWidth / 7);
      element.style.fontSize = `${size}px`;
      while (size > 4 && (element.scrollHeight > element.clientHeight || element.scrollWidth > element.clientWidth)) element.style.fontSize = `${--size}px`;
    };
    fit();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(fit);
    observer.observe(element);
    return () => observer.disconnect();
  }, [greeting, character.id]);
  return <div className={`tv-greeting-cutout tv-greeting-${character.id}`} aria-label="Festival greeting">
    <div className="tv-greeting-art"><img src={character.image} alt={character.name}/><span className="tv-greeting-text" ref={text}>{greeting}</span></div>
    <div className="tv-greeting-confetti" aria-hidden="true">{Array.from({length:12}, (_, i) => <i key={i} style={{left:`${i < 6 ? 2+i*2 : 86+(i-6)*2}%`, animationDelay:`${(i%6)*-.7}s`, animationDuration:`${3+(i%3)*.55}s`}}/>)}</div>
  </div>;
}
