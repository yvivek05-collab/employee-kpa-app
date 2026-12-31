import { useEffect, useRef, type ClipboardEvent } from "react";

const prefix = "[formatted-reason]";
const allowed = new Set(["B", "STRONG", "I", "EM", "U", "UL", "OL", "LI", "P", "DIV", "BR"]);

// Keep text and basic formatting only. Never copy attributes, links, scripts or embedded content.
function safeHtml(html: string): string {
  const doc = new DOMParser().parseFromString(html, "text/html");
  const clean = (node: Node): string => {
    if (node.nodeType === Node.TEXT_NODE) return (node.textContent || "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
    if (!(node instanceof Element)) return "";
    if (["SCRIPT", "STYLE", "IFRAME", "OBJECT", "SVG", "IMG"].includes(node.tagName)) return "";
    let children = Array.from(node.childNodes).map(clean).join("");
    const style = (node.getAttribute("style") || "").toLowerCase();
    if (/font-weight\s*:\s*(bold|[6-9]00)/.test(style)) children = `<strong>${children}</strong>`;
    if (/font-style\s*:\s*italic/.test(style)) children = `<em>${children}</em>`;
    if (/text-decoration[^:]*:\s*[^;]*underline/.test(style)) children = `<u>${children}</u>`;
    if (!allowed.has(node.tagName)) return children;
    const tag = node.tagName.toLowerCase();
    return tag === "br" ? "<br>" : `<${tag}>${children}</${tag}>`;
  };
  return Array.from(doc.body.childNodes).map(clean).join("");
}

function reasonHtml(value: string): string {
  if (value.startsWith(prefix)) return safeHtml(value.slice(prefix.length));
  const div = document.createElement("div");
  div.textContent = value;
  return div.innerHTML.replaceAll("\n", "<br>");
}

export function reasonText(value: string): string {
  const div = document.createElement("div");
  div.innerHTML = reasonHtml(value).replace(/<br\s*\/?\s*>/gi, "\n").replace(/<\/(p|div|li)>/gi, "\n</$1>");
  return (div.textContent || "").replaceAll("\u00a0", " ").trim();
}

export function DelayReasonDisplay({value}: {value: string}) {
  return <div className="pm-delay-reason-display" dangerouslySetInnerHTML={{__html:reasonHtml(value)}} />;
}

export function DelayReasonEditor({value, onChange, required = false}: {value: string; onChange:(value:string) => void; required?: boolean}) {
  const editor = useRef<HTMLDivElement>(null);
  const lastValue = useRef(value);
  useEffect(() => {
    if (editor.current && (lastValue.current !== value || !editor.current.dataset.initialized)) {
      editor.current.innerHTML = reasonHtml(value);
      editor.current.dataset.initialized = "true";
      lastValue.current = value;
    }
  }, [value]);
  const update = () => { if (editor.current) { const next = prefix + safeHtml(editor.current.innerHTML); lastValue.current = next; onChange(next); } };
  const command = (name: string) => { editor.current?.focus(); document.execCommand(name); update(); };
  const paste = (event: ClipboardEvent<HTMLDivElement>) => {
    event.preventDefault();
    const html = event.clipboardData.getData("text/html");
    const plain = event.clipboardData.getData("text/plain");
    const inserted = html ? safeHtml(html) : reasonHtml(plain);
    document.execCommand("insertHTML", false, inserted);
    update();
  };
  return <div className="full pm-delay-editor"><label id="delay-reason-label">Reason for delay (Board Note){required ? " *" : ""}</label>
    <div className="pm-delay-toolbar" role="toolbar" aria-label="Delay reason formatting">
      {[["bold","Bold"],["italic","Italic"],["underline","Underline"],["insertUnorderedList","Bullet list"],["insertOrderedList","Numbered list"]].map(([cmd,label]) => <button key={cmd} type="button" onMouseDown={event => event.preventDefault()} onClick={() => command(cmd)}>{label}</button>)}
    </div>
    <div ref={editor} className="pm-delay-input" role="textbox" aria-labelledby="delay-reason-label" aria-multiline="true" aria-required={required} contentEditable suppressContentEditableWarning onInput={update} onPaste={paste} />
    {required && <small>Required when expected completion is after scheduled completion.</small>}
  </div>;
}
