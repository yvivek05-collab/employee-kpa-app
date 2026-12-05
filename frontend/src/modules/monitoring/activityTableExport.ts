// Used when the reporting API is unavailable. Only the displayed selection is exported.
function rtfText(value: string) {
  return value.replace(/[\\{}]|[^\x20-\x7e]/g, c => {
    if (c === "\n") return "\\line ";
    if ("\\{}".includes(c)) return "\\" + c;
    const code = c.charCodeAt(0);
    return `\\u${code > 32767 ? code - 65536 : code}?`;
  });
}

function projectTables(table: HTMLTableElement) {
  return Array.from(table.tBodies, body => {
    const project = table.cloneNode(false) as HTMLTableElement;
    if (table.tHead) project.append(table.tHead.cloneNode(true));
    project.append(body.cloneNode(true));
    return project;
  });
}

function wordTable(table: HTMLTableElement, heading: string) {
  const widths = [3000, 900, 700, 1300, 1050, 1050, 1050, 1050, 1100, 1100];
  const border = ["t", "l", "b", "r"].map(side => `\\clbrdr${side}\\brdrs\\brdrw8`).join("");
  const rows: string[] = [];
  for (const [index, project] of projectTables(table).entries()) {
    if (index) rows.push("\\pard\\page\\par ");
    for (const section of [project.tHead, project.tBodies[0]]) {
      if (!section) continue;
      const spans = Array(widths.length).fill(0);
      for (const row of Array.from(section.rows)) {
        const cells = Array.from(row.cells);
        let index = 0, end = 0, props = "", content = "";
        for (let col = 0; col < widths.length;) {
          const continuation = spans[col] > 0;
          const cell = continuation ? undefined : cells[index++];
          const count = cell?.colSpan || 1;
          if (continuation) spans[col]--;
          else spans[col] = (cell?.rowSpan || 1) - 1;
          const vertical = continuation ? "\\clvmrg" : spans[col] ? "\\clvmgf" : "";
          end += widths.slice(col, col + count).reduce((sum, width) => sum + width, 0);
          props += vertical + border + "\\cellx" + end;
          content += "\\pard\\intbl " + rtfText(cell?.textContent || "") + "\\cell ";
          col += count;
        }
        rows.push("\\trowd" + props + " " + content + "\\row");
      }
    }
  }
  return "{\\rtf1\\ansi\\uc1\\landscape\\paperw16840\\paperh11907\\margl720\\margr720\\fs18 " +
    "\\b Activity-group progress\\b0\\par " + rtfText(heading) + "\\par " + rows.join("\n") + "}";
}

export async function exportDisplayedActivityTable(table: HTMLTableElement, heading: string, filename: string, format: "pdf" | "docx") {
  if (format === "docx") {
    const url = URL.createObjectURL(new Blob([wordTable(table, heading)], {type: "application/rtf"}));
    const link = document.createElement("a");
    link.href = url;
    link.download = filename + ".rtf";
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
    return;
  }
  const frame = document.createElement("iframe");
  frame.style.cssText = "position:fixed;left:-10000px;top:0;width:1100px;height:800px;border:0";
  frame.title = "Activity-group progress print preview";
  document.body.append(frame);
  const doc = frame.contentDocument, win = frame.contentWindow;
  if (!doc || !win) { frame.remove(); throw new Error("Print preview unavailable"); }
  doc.title = filename;
  const style = doc.createElement("style");
  style.textContent = "@page{size:A3 landscape;margin:10mm}body{font:10pt Arial,sans-serif}section+section{break-before:page;page-break-before:always}table{border-collapse:collapse;width:100%}th,td{border:1px solid #708292;padding:4px}thead{display:table-header-group}th{background:#e1eaf1}tr{break-inside:avoid}.num{text-align:right}";
  doc.head.append(style);
  const title = doc.createElement("h2"), subtitle = doc.createElement("p");
  title.textContent = "Activity-group progress";
  subtitle.textContent = heading;
  for (const project of projectTables(table)) {
    const section = doc.createElement("section");
    section.append(title.cloneNode(true), subtitle.cloneNode(true), doc.importNode(project, true));
    doc.body.append(section);
  }
  win.addEventListener("afterprint", () => setTimeout(() => frame.remove(), 0), {once:true});
  await new Promise<void>(resolve => requestAnimationFrame(() => resolve()));
  win.focus();
  win.print();
}
