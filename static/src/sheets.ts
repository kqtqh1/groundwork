// Source for static/sheets.js: the "Analyze table" panel in the document preview.
// Global script that uses el, api, errorMessage and plural from app.ts at run time.
// Every step comes from a dropdown filled from the server's schema; nothing typed here is run as code.

interface SheetColumn { name: string; type: "boolean" | "integer" | "number" | "date" | "text" }
interface SheetSchema {
  sheets: { name: string; row_count?: number; columns?: SheetColumn[]; error?: string }[];
  operations: { filter: { operator: string[] }; group_by: { aggregations: { fn: string[] }[] } };
}
interface SheetResult {
  columns: string[]; rows: unknown[][]; row_count: number; truncated: boolean;
  provenance: { file: string; sheet: string; source_rows: number; steps: unknown[] };
}

let gwSheetSource = "";

/** Show the analysis panel for an uploaded CSV or workbook, or hide it for anything else. */
function gwSheetTool(source: string, enabled: boolean): void {
  const box = document.getElementById("sheet-tool")!;
  box.hidden = !enabled;
  if (!enabled) { gwSheetSource = ""; box.replaceChildren(); return; }
  if (source === gwSheetSource) return; // keep the form when the preview only re-renders
  gwSheetSource = source;
  const details = el("details", { class: "sheet-tool" }, el("summary", {}, "Analyze table"));
  box.replaceChildren(details);
  details.addEventListener("toggle", () => {
    if (details.open && !details.querySelector("form")) {
      details.querySelector(".sheet-status")?.remove(); // a failed load is retried on the next open
      void gwSheetForm(details, source);
    }
  });
}

function gwSelect(label: string, options: [string, string][]): HTMLLabelElement {
  // aria-label: a wrapping label's text would otherwise include every option's text
  const select = el("select", { "aria-label": label }, ...options.map(([value, text]) => el("option", { value }, text)));
  return el("label", {}, el("span", {}, label), select);
}

async function gwSheetForm(details: HTMLDetailsElement, source: string): Promise<void> {
  const status = el("p", { class: "panel-note sheet-status", role: "status" }, "Reading columns…");
  details.append(status);
  let schema: SheetSchema;
  try { schema = await api<SheetSchema>(`${source}/schema`); }
  catch (err) { status.textContent = `${errorMessage(err)} Close and reopen “Analyze table” to try again.`; status.setAttribute("role", "alert"); return; }
  const sheets = schema.sheets.filter((s) => s.columns?.length);
  if (!sheets.length) { status.textContent = "This file has no rows to analyze."; return; }
  status.remove();

  const form = el("form", { class: "sheet-form" });
  const output = el("div", { class: "sheet-output" });
  const sheetPick = gwSelect("Sheet", sheets.map((s) => [s.name, s.name]));
  sheetPick.hidden = sheets.length < 2;
  const none = (text: string): [string, string] => ["", text];
  const ops = schema.operations;
  const filterCol = gwSelect("Filter", [none("No filter")]);
  const operator = gwSelect("Condition", ops.filter.operator.map((o) => [o, o === "in" ? "is one of (comma separated)" : o]));
  const value = el("label", {}, el("span", {}, "Value"),
    el("input", { type: "text", autocomplete: "off", "aria-describedby": "sheet-value-hint" }));
  const hint = el("p", { class: "panel-note", id: "sheet-value-hint" }, "For “is one of”, separate values with commas. Dates: YYYY-MM-DD.");
  const groupCol = gwSelect("Group by", [none("No grouping")]);
  const fn = gwSelect("Calculate", ops.group_by.aggregations[0].fn.map((f) => [f, f]));
  const fnCol = gwSelect("Of", []);
  const sortCol = gwSelect("Sort by", [none("Original order")]);
  const descending = el("label", { class: "check" }, el("input", { type: "checkbox" }), " Descending");
  const run = el("button", { type: "submit", class: "btn btn-primary btn-sm" }, "Run");
  const pick = (label: HTMLLabelElement) => label.querySelector("select")!;

  const columns = () => sheets.find((s) => s.name === pick(sheetPick).value)!.columns!;
  const fillColumns = () => {
    const names = columns().map((c): [string, string] => [c.name, c.name]);
    for (const [label, first] of [[filterCol, "No filter"], [groupCol, "No grouping"], [sortCol, "Original order"]] as const) {
      pick(label).replaceChildren(...[none(first), ...names].map(([v, t]) => el("option", { value: v }, t)));
    }
    pick(fnCol).replaceChildren(...names.map(([v, t]) => el("option", { value: v }, t)));
  };
  const sync = () => {
    operator.hidden = value.hidden = hint.hidden = !pick(filterCol).value;
    fn.hidden = fnCol.hidden = !pick(groupCol).value;
    descending.hidden = !pick(sortCol).value;
  };
  fillColumns(); sync();
  form.addEventListener("change", (e) => {
    if ((e.target as Element).closest("label") === sheetPick) fillColumns();
    output.replaceChildren(); // a result for other settings would be misleading
    sync();
  });

  const typed = (column: string, raw: string): unknown => {
    const kind = columns().find((c) => c.name === column)?.type;
    if ((kind === "number" || kind === "integer") && raw.trim() !== "" && Number.isFinite(Number(raw))) return Number(raw);
    if (kind === "boolean" && /^(true|false)$/i.test(raw.trim())) return raw.trim().toLowerCase() === "true";
    return raw;
  };
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const steps: unknown[] = [];
    const column = pick(filterCol).value, op = pick(operator).value, raw = value.querySelector("input")!.value;
    if (column) steps.push({ op: "filter", column, operator: op,
      value: op === "in" ? raw.split(",").map((v) => typed(column, v.trim())) : op === "contains" ? raw : typed(column, raw) });
    if (pick(groupCol).value) steps.push({ op: "group_by", columns: [pick(groupCol).value],
      aggregations: [{ column: pick(fnCol).value, fn: pick(fn).value }] });
    if (pick(sortCol).value) steps.push({ op: "sort", column: pick(sortCol).value, descending: descending.querySelector("input")!.checked });
    run.disabled = true;
    output.replaceChildren(el("p", { class: "panel-note" }, "Running…"));
    try {
      const res = await api<SheetResult>(`${source}/analyze`, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sheet: pick(sheetPick).value, steps }) });
      output.replaceChildren(gwSheetTable(res));
    } catch (err) {
      output.replaceChildren(el("p", { class: "panel-note error", role: "alert" }, errorMessage(err)));
    } finally { run.disabled = false; }
  });

  form.append(sheetPick, filterCol, operator, value, hint, groupCol, fn, fnCol, sortCol, descending, run);
  details.append(form, output);
}

function gwSheetTable(res: SheetResult): HTMLElement {
  const p = res.provenance;
  const shown = res.truncated ? `showing ${res.rows.length} of ${plural(res.row_count, "row", "rows")}` : plural(res.row_count, "row", "rows");
  const note = el("p", { class: "panel-note", role: "status" },
    `${shown} from ${plural(p.source_rows, "row", "rows")} of ${p.sheet || p.file}, computed by Groundwork (${plural(p.steps.length, "step", "steps")}).`);
  if (!res.rows.length) { note.textContent += " No rows match."; return el("div", {}, note); }
  const cell = (v: unknown) => (v === null || v === undefined ? "" : String(v));
  const table = el("table", { class: "pv-table" },
    el("thead", {}, el("tr", {}, ...res.columns.map((c) => el("th", { scope: "col" }, cell(c))))),
    el("tbody", {}, ...res.rows.map((r) => el("tr", {}, ...r.map((v) => el("td", {}, cell(v)))))));
  return el("div", {}, note, el("div", { class: "pv-table-scroll sheet-scroll", tabindex: "0", role: "region", "aria-label": "Analysis result" }, table));
}
