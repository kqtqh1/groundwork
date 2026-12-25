// Source for static/app.js. Edit this file, then run `npm run build`.

type FindingStatus = "agreed" | "conflict" | "single";

interface Statement {
  source: number;
  passage_id: string;
  quote: string;
  says: string;
  verified: boolean;
  passage: string;
  location?: string;
  spans: [number, number][];
}

interface Finding {
  point: string;
  status: FindingStatus;
  statements: Statement[];
  /** Claim-level check from the server; absent in turns saved before it existed. */
  support?: "supported" | "partially supported" | "unsupported";
  strength?: "strong" | "limited" | "contested" | "unverified";
  strength_reason?: string;
  differences?: { source: number; quote: string; numbers: string[]; dates: string[] }[];
}

interface SourceInfo {
  source: string; kind: string; site: string; name: string; title: string; published: string; author: string;
  duplicate_of: number | null;
}

interface AskResult {
  id: number;
  summary: string;
  sizes?: Record<string, number>;
  question: string;
  summary_html: string;
  /** Numbers in the summary that no verified quote contains; absent in turns saved before the check existed. */
  summary_unquoted_numbers?: string[];
  findings: Finding[];
  sources: string[];
  seconds: number;
  cached?: { question: string; similarity: number } | null;
  source_info?: SourceInfo[] | null;
}


/** One line of the /api/process or /api/ask newline-delimited JSON stream. */
interface StreamMessage {
  job?: string;
  step?: string;
  error?: string;
  done?: boolean;
  cancelled?: boolean;
  /** per-source progress from /api/process */
  source?: string;
  state?: SourceState;
  sources?: string[];
  failed?: string[];
  result?: AskResult;
}

type SourceState = "reading" | "read" | "indexing" | "indexed" | "failed";

// ---------- helpers ----------

function $<T extends HTMLElement = HTMLElement>(id: string): T {
  const node = document.getElementById(id);
  if (!node) throw new Error(`Missing element #${id}`);
  return node as T;
}

function el<K extends keyof HTMLElementTagNameMap>(
  tag: K, attrs: Record<string, string> = {}, ...children: (Node | string)[]
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  node.append(...children);
  return node;
}

function icon(id: string, cls = ""): SVGSVGElement {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("aria-hidden", "true");
  if (cls) svg.setAttribute("class", cls);
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", "#" + id);
  svg.append(use);
  return svg;
}

function plural(n: number, one: string, many: string): string { return `${n} ${n === 1 ? one : many}`; }

const fileSizes = new Map<string, number>();
const isUpload = (src: string) => src.startsWith("/api/");

function fileIcon(src: string): SVGSVGElement[] {
  if (!isUpload(src)) return [];
  return [icon(/\.(xlsx?|csv)$/i.test(src) ? "i-grid" : "i-doc", "file-icon")];
}

function splitUrl(src: string): { host: string; path: string } {
  try {
    if (isUpload(src)) {
      const host = decodeURIComponent(src.split("/").pop()!);
      const type = host.split(".").pop()!.toUpperCase();
      const bytes = fileSizes.get(src);
      const size = !bytes ? "" : bytes < 1024 ? bytes + " B" : bytes < 1048576 ?
        (bytes / 1024).toFixed(1) + " KB" : (bytes / 1048576).toFixed(1) + " MB";
      return { host, path: size ? type + " · " + size : type };
    }
    const u = new URL(src);
    const path = decodeURIComponent(u.pathname + u.search).replace(/\/$/, "");
    return { host: u.hostname.replace(/^www\./, ""), path };
  } catch { return { host: src, path: "" }; }
}

/** Column label for a source: its host, or its page name when every source shares that host. */
function shortLabel(src: string, all: string[]): string {
  const { host, path } = splitUrl(src);
  if (isUpload(src)) return host;
  if (new Set(all.map((u) => splitUrl(u).host)).size > 1) return host;
  return (path.split("/").filter(Boolean).pop() ?? host).replace(/[_-]+/g, " ");
}

function errorMessage(err: unknown): string { return err instanceof Error ? err.message : String(err); }

const narrow = matchMedia("(max-width: 1179px)");

/** Run a DOM change as a view transition where supported, so layout changes morph instead of jumping. */
function transition(change: () => void): void {
  const doc = document as Document & { startViewTransition?: (cb: () => void) => unknown };
  if (doc.startViewTransition && !gwReducedMotion()) doc.startViewTransition(change);
  else change();
}

async function errorText(res: Response): Promise<string> {
  try {
    const body: { detail?: unknown } = await res.json();
    if (typeof body.detail === "string") return body.detail;
    if (Array.isArray(body.detail)) return "Check the URLs: each must be a full http(s) address.";
  } catch { /* not JSON */ }
  return `The server returned an error (${res.status}). Try again.`;
}

/** Thrown when the user cancels a run, or the server confirms a cancellation. */
class Cancelled extends Error {
  constructor(readonly sources: string[] | undefined = undefined) { super("Cancelled."); }
}

/** Reads a newline-delimited JSON response, one message at a time. Records the job ID for cancellation. */
async function* readStream(res: Response): AsyncGenerator<StreamMessage> {
  if (!res.ok || !res.body) throw new Error(await errorText(res));
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += value;
    let nl: number;
    while ((nl = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, nl).trim(); buf = buf.slice(nl + 1);
      if (!line) continue;
      const msg = JSON.parse(line) as StreamMessage;
      if (msg.job) activeJob = msg.job;
      if (msg.cancelled) throw new Cancelled(msg.sources);
      yield msg;
    }
  }
}

// ---------- elements ----------

const body = document.body;
const homeEl = $("home");
const workspaceEl = $("workspace");
const composer = $<HTMLFormElement>("composer");
const chipsEl = $<HTMLUListElement>("chips");
const sourceCountEl = $("source-count");
const urlInput = $<HTMLInputElement>("url-input");
const addBtn = $<HTMLButtonElement>("add-btn");
const questionEl = $<HTMLTextAreaElement>("question");
const exampleBtn = $<HTMLButtonElement>("example-btn");
const analyzeBtn = $<HTMLButtonElement>("analyze-btn");
const composerStatus = $("composer-status");
const newBtn = $<HTMLButtonElement>("new-btn");
const navStatus = $("nav-status");
const sourceListEl = $<HTMLUListElement>("source-list");
const addSourceForm = $<HTMLFormElement>("add-source-form");
const sideUrl = $<HTMLInputElement>("side-url");
const sourcesNote = $("sources-note");
const askForm = $<HTMLFormElement>("ask-form");
const askInput = $<HTMLInputElement>("ask-input");
const askBtn = $<HTMLButtonElement>("ask-btn");
const answerEl = $("answer");
const evidenceEl = $("evidence");
const cancelSources = $<HTMLButtonElement>("cancel-sources");
cancelSources.addEventListener("click", () => cancelRun());

// ---------- state ----------

const MAX_SOURCES = 10;
// shortcut: example pages are fixed Wikipedia articles; swap for any two pages on one topic.
const EXAMPLE = {
  urls: ["https://en.wikipedia.org/wiki/Intermittent_fasting", "https://en.wikipedia.org/wiki/Calorie_restriction"],
  question: "Does intermittent fasting work better for weight loss than ordinary calorie restriction?",
};

let session = crypto.randomUUID();
let previous: number | undefined;
let uploading = false;
const toolsBar = $("research-tools");
const contextBox = $<HTMLInputElement>("context");
const filePicker = $<HTMLInputElement>("file-input");
const library = $<HTMLDialogElement>("library");
const exportDialog = $<HTMLDialogElement>("export");
let draft: string[] = [];      // sources the next analysis will use
let indexed: string[] = [];    // sources the server has indexed
let running = false;
let result: AskResult | null = null;
let lastQuestion = "";
let failedUrls: string[] = []; // pages the last indexing run couldn't load
let activeJob: string | null = null;     // server job ID of the running stream, for cancellation
let controller: AbortController | null = null;
const sourceStates = new Map<string, SourceState>(); // live per-source progress from the server

const sameSet = (a: string[], b: string[]) => a.length === b.length && a.every((u) => b.includes(u));
/** True when the draft (ignoring pages that couldn't be loaded) differs from what the server indexed. */
const needsIndex = () => (!indexed.length && draft.length > 0) || !sameSet(draft.filter((u) => !failedUrls.includes(u)), indexed);

// ---------- source entry ----------

/** Splits pasted text into candidate URLs; bare domains get https://. */
function parseUrls(text: string): { ok: string[]; bad: string[] } {
  const ok: string[] = [], bad: string[] = [];
  for (const raw of text.split(/[\s,]+/).map((s) => s.trim()).filter(Boolean)) {
    const candidate = /^[a-z][a-z0-9+.-]*:/i.test(raw) ? raw : `https://${raw}`;
    try {
      const u = new URL(candidate);
      if (!["http:", "https:"].includes(u.protocol) || !(u.hostname.includes(".") || u.hostname === "localhost")) throw new Error();
      ok.push(u.href);
    } catch { bad.push(raw); }
  }
  // nothing valid at all: report what was typed as one entry, not word by word
  return { ok, bad: ok.length || !bad.length ? bad : [text.trim()] };
}

function setStatus(target: HTMLElement, text: string, isError = false): void {
  target.textContent = text;
  target.classList.toggle("error", isError);
}

/** Adds URLs from text to the draft. Returns false when nothing valid was added. */
function addUrls(text: string, statusEl: HTMLElement): boolean {
  if (running || uploading) return false;
  const { ok, bad } = parseUrls(text);
  const fresh = ok.filter((u, i) => !draft.includes(u) && ok.indexOf(u) === i);
  const room = MAX_SOURCES - draft.length;
  const added = fresh.slice(0, room);
  draft.push(...added);
  failedUrls = failedUrls.filter((u) => !added.includes(u));
  renderSources(added);

  const problems: string[] = [];
  if (bad.length) problems.push(`Not a web address: ${bad.join(", ")}.`);
  if (fresh.length > room) problems.push(`Groundwork compares up to ${MAX_SOURCES} pages at once.`);
  if (!ok.length && !bad.length) problems.push("Paste a page URL first.");
  if (problems.length) setStatus(statusEl, problems.join(" "), true);
  else if (added.length) setStatus(statusEl, `${plural(added.length, "source", "sources")} added.`);
  else setStatus(statusEl, "That page is already in the list.");
  return added.length > 0;
}

function removeUrl(url: string): void {
  if (running) return;
  const items = document.querySelectorAll<HTMLElement>(`[data-url="${CSS.escape(url)}"]`);
  const finish = () => { draft = draft.filter((u) => u !== url); renderSources(); };
  if (gwReducedMotion() || !items.length) { finish(); return; }
  // animate the chip out before the list re-renders
  Promise.all([...items].map((item) => item.animate(
    [{ opacity: 1, transform: "scale(1)" }, { opacity: 0, transform: "scale(0.86)" }],
    { duration: 180, easing: "cubic-bezier(0.32, 0.72, 0, 1)", fill: "forwards" }).finished)).then(finish);
}

function removeButton(url: string, n: number): HTMLButtonElement {
  const { host } = splitUrl(url);
  const btn = el("button", { type: "button", class: "icon-btn remove", "aria-label": `Remove source ${n}, ${host}` }, icon("i-cross"));
  btn.disabled = running;
  btn.addEventListener("click", () => {
    // keep keyboard focus in the list after the item disappears
    const list = btn.closest("ul");
    removeUrl(url);
    setTimeout(() => (list?.querySelector<HTMLElement>(".remove") ?? (list === chipsEl ? urlInput : sideUrl)).focus(), 220);
  });
  return btn;
}

/** Re-renders both source lists (home chips and the workspace panel). `added` entries animate in. */
function renderSources(added: string[] = []): void {
  chipsEl.replaceChildren(...draft.map((url, i) => {
    const { host, path } = splitUrl(url);
    const li = el("li", { class: `chip${added.includes(url) ? " is-new" : ""}`, "data-url": url, "data-src": String(i + 1) },
      el("span", { class: "num" }, String(i + 1)),
      ...fileIcon(url), el("span", { class: "chip-text", title: isUpload(url) ? host : url }, el("span", { class: "host" }, host), el("span", { class: "path" }, path)),
      removeButton(url, i + 1));
    return li;
  }));
  sourceCountEl.textContent = draft.length ? String(draft.length) : "";

  sourceListEl.replaceChildren(...draft.map((url, i) => sourceItem(url, i + 1, added.includes(url))));
  if (!draft.length) sourceListEl.append(el("li", { class: "panel-note" }, "No sources. Add a page URL below."));

  const skipped = failedUrls.filter((u) => draft.includes(u)).length;
  setStatus(sourcesNote,
    running ? "" :
    needsIndex() && indexed.length ? "Sources changed. The next analysis will reuse indexed passages." :
    skipped ? `${plural(skipped, "page", "pages")} couldn’t be loaded and ${skipped === 1 ? "was" : "were"} left out. Remove ${skipped === 1 ? "it" : "them"}, or check the address opens in a browser.` : "",
    skipped > 0 && !needsIndex());
  contextBox.disabled = !result || !sameSet(result.sources, draft.filter(u => !failedUrls.includes(u)));
  if (contextBox.disabled && result) contextBox.checked = false;
  field.setSources(draft.length);
}

function sourceItem(url: string, n: number, isNew: boolean): HTMLLIElement {
  const { host, path } = splitUrl(url);
  let state = indexed.includes(url) ? "Indexed" : "Not read yet";
  const live = sourceStates.get(url);
  if (running && live) state = { reading: "Reading…", read: "Read, waiting to index", indexing: "Indexing…", indexed: "Indexed", failed: "Couldn’t load" }[live];
  else if (running && !indexed.includes(url)) state = "Waiting…";
  else if (!running && failedUrls.includes(url)) state = "Couldn’t load";
  if (result && result.sources.includes(url)) {
    const sts = result.findings.flatMap((f) => f.statements).filter((s) => result!.sources[s.source - 1] === url);
    const verified = sts.filter((s) => s.verified).length;
    state = sts.length ? `${plural(sts.length, "quote", "quotes")} · ${verified} verified` : "Not cited in this answer";
  }
  const ref = result ? result.sources.indexOf(url) + 1 : n;
  const li = el("li", { class: `source${isNew ? " is-new" : ""}`, "data-url": url, "data-src": String(ref) },
    el("span", { class: "num" }, ref ? String(ref) : "–"),
    el("div", { class: "source-text" },
      el("a", { href: url, target: "_blank", rel: "noopener noreferrer", class: "source-link" },
        ...fileIcon(url), el("span", { class: "host" }, host), icon("i-out", "out")),
      el("span", { class: "path", title: url }, path || "/"),
      el("span", { class: "source-state" }, state),
      sourceActions(url)),
    removeButton(url, n));
  li.addEventListener("pointerenter", () => field.setFocus(n));
  li.addEventListener("pointerleave", () => field.setFocus(null));
  return li;
}

/** Recovery and inspection actions for one source row. */
function sourceActions(url: string): HTMLElement {
  const box = el("span", { class: "source-actions" });
  const action = (label: string, run: () => void) => {
    const b = el("button", { type: "button", class: "link-btn" }, label);
    b.disabled = running || uploading;
    b.addEventListener("click", run);
    box.append(b);
  };
  const failed = !running && failedUrls.includes(url);
  if (failed) {
    action("Retry", () => void reindex([]));
    action("Replace", () => replaceSource(url));
  } else if (indexed.includes(url) && !isUpload(url)) {
    action("Refresh", () => void reindex([url]));
  }
  if (isUpload(url) || indexed.includes(url) || (result?.sources.includes(url) ?? false)) action("Preview", () => void openPreview(url));
  return box;
}

/** Remove a source and offer its address for editing, or the file picker for uploads. */
function replaceSource(url: string): void {
  draft = draft.filter((u) => u !== url);
  failedUrls = failedUrls.filter((u) => u !== url);
  renderSources();
  if (isUpload(url)) { filePicker.click(); return; }
  setPanel("sources");
  sideUrl.value = url;
  sideUrl.focus();
  sideUrl.select();
  setStatus(sourcesNote, "Edit the address, then add it again.");
}

urlInput.addEventListener("keydown", (e) => {
  if (e.key !== "Enter") return;
  e.preventDefault();
  if (urlInput.value.trim()) { if (addUrls(urlInput.value, composerStatus)) urlInput.value = ""; }
  else questionEl.focus();
});
urlInput.addEventListener("paste", (e) => {
  const text = e.clipboardData?.getData("text") ?? "";
  if (!/\s/.test(text.trim())) return; // a single URL pastes normally
  e.preventDefault();
  addUrls(text, composerStatus);
});
addBtn.addEventListener("click", () => {
  if (addUrls(urlInput.value, composerStatus)) urlInput.value = "";
  urlInput.focus();
});
addSourceForm.addEventListener("submit", (e) => {
  e.preventDefault();
  if (addUrls(sideUrl.value, sourcesNote)) sideUrl.value = "";
});
sideUrl.addEventListener("paste", (e) => {
  const text = e.clipboardData?.getData("text") ?? "";
  if (!/\s/.test(text.trim())) return;
  e.preventDefault();
  addUrls(text, sourcesNote);
});

exampleBtn.addEventListener("click", () => {
  const added = EXAMPLE.urls.filter((u) => !draft.includes(u));
  draft = [...EXAMPLE.urls];
  renderSources(added);
  questionEl.value = EXAMPLE.question;
  setStatus(composerStatus, "Example loaded: two Wikipedia articles and a question. Choose Analyze sources to run it.");
  analyzeBtn.focus();
});

questionEl.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); composer.requestSubmit(); }
});

// ---------- views ----------

function setView(view: "home" | "workspace"): void {
  transition(() => {
    body.dataset.view = view;
    homeEl.hidden = view !== "home";
    workspaceEl.hidden = view !== "workspace";
    newBtn.hidden = view !== "workspace";
    field.setLayout(view);
  });
}

newBtn.addEventListener("click", () => {
  session = crypto.randomUUID();
  result = null;
  previous = undefined;
  draft = []; indexed = []; failedUrls = [];
  navStatus.textContent = questionEl.value = urlInput.value = sideUrl.value = askInput.value = "";
  setStatus(composerStatus, "");
  renderSources();
  setView("home");
  questionEl.focus();
});

// Narrow screens show one panel at a time, picked with the segmented control.
const segButtons = [...document.querySelectorAll<HTMLButtonElement>(".segmented button")];
function setPanel(panel: string): void {
  workspaceEl.dataset.panel = panel;
  segButtons.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.panel === panel)));
}
segButtons.forEach((b, i) => {
  b.addEventListener("click", () => setPanel(b.dataset.panel ?? "answer"));
  b.addEventListener("keydown", (e) => {
    const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    const next = segButtons[(i + step + segButtons.length) % segButtons.length];
    next.focus(); next.click();
  });
});
setPanel("answer");

// Collapsible side panels (wide screens).
document.querySelectorAll<HTMLButtonElement>(".collapse-btn").forEach((btn) => {
  btn.addEventListener("click", () => setCollapsed(btn.closest<HTMLElement>(".panel")!, btn.getAttribute("aria-expanded") === "true"));
});
function setCollapsed(panel: HTMLElement, collapsed: boolean): void {
  const btn = panel.querySelector<HTMLButtonElement>(".collapse-btn")!;
  const name = panel.id === "panel-sources" ? "sources" : "evidence";
  transition(() => {
    panel.dataset.collapsed = String(collapsed);
    workspaceEl.dataset[name === "sources" ? "leftCollapsed" : "rightCollapsed"] = String(collapsed);
    btn.setAttribute("aria-expanded", String(!collapsed));
    btn.setAttribute("aria-label", `${collapsed ? "Expand" : "Collapse"} ${name} panel`);
  });
}

// ---------- pipeline ----------

const STAGES = [
  { id: "retrieve", label: "Retrieve sources" },
  { id: "extract", label: "Extract content" },
  { id: "index", label: "Index passages" },
  { id: "search", label: "Find passages for the question" },
  { id: "compare", label: "Compare sources and draft the answer" },
  { id: "verify", label: "Verify quotations" },
] as const;
type StageId = typeof STAGES[number]["id"];

// rag.process_urls yields these messages; map each to the stage it belongs to
function processStage(step: string): { id: StageId; detail: string } {
  if (/^Loading/i.test(step)) return { id: "retrieve", detail: "Reading new sources" };
  if (/^Splitting/i.test(step)) return { id: "extract", detail: "Splitting page text into passages" };
  if (/^(Adding|Done)/i.test(step)) return { id: "index", detail: "Embedding passages for search" };
  return { id: "retrieve", detail: "Preparing the index" };
}
const ASK_STAGE: Record<string, { id: StageId; detail: string }> = {
  retrieve: { id: "search", detail: "Searching each page separately" },
  compare: { id: "compare", detail: "The language model lines up what each page says" },
  verify: { id: "verify", detail: "Checking every quote word for word against its page" },
};

let stageList: HTMLOListElement | null = null;
let timer = 0;

function renderProgress(question: string, n: number): void {
  stageList = el("ol", { class: "stages", "aria-label": "Analysis progress" },
    ...STAGES.map((s) => el("li", { "data-stage": s.id },
      el("span", { class: "stage-dot", "aria-hidden": "true" }),
      el("span", { class: "stage-text" }, el("span", { class: "stage-label" }, s.label), el("span", { class: "stage-detail" })))));
  const clock = el("span", { class: "clock" }, "0.0 s");
  const t0 = performance.now();
  clearInterval(timer);
  timer = window.setInterval(() => { clock.textContent = `${((performance.now() - t0) / 1000).toFixed(1)} s`; }, 100);

  answerEl.replaceChildren(
    el("div", { class: "progress" },
      el("h2", { class: "question" }, question),
      el("p", { class: "dateline" }, `Analyzing ${plural(n, "source", "sources")} · `, clock, cancelButton()),
      convergence(n),
      stageList,
      el("p", { class: "stage-status visually-hidden", role: "status", "aria-live": "polite", id: "stage-status" })));
  evidenceEl.replaceChildren(el("p", { class: "panel-note" }, "Quotations appear here after they’ve been checked against their pages."));
}

/** The processing diagram: one line per source converging on the comparison node. */
function convergence(n: number): SVGSVGElement {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  const h = Math.max(96, n * 26 + 20);
  svg.setAttribute("viewBox", `0 0 320 ${h}`);
  svg.setAttribute("class", "converge");
  svg.setAttribute("aria-hidden", "true");
  const cy = h / 2;
  for (let i = 0; i < n; i++) {
    const y = n === 1 ? cy : 16 + (i * (h - 32)) / (n - 1);
    const path = document.createElementNS(ns, "path");
    path.setAttribute("d", `M28 ${y} C150 ${y} 170 ${cy} 272 ${cy}`);
    path.setAttribute("pathLength", "100");
    path.setAttribute("style", `--i:${i}`);
    const dot = document.createElementNS(ns, "circle");
    dot.setAttribute("cx", "20"); dot.setAttribute("cy", String(y)); dot.setAttribute("r", "9");
    const label = document.createElementNS(ns, "text");
    label.setAttribute("x", "20"); label.setAttribute("y", String(y)); label.textContent = String(i + 1);
    svg.append(path, dot, label);
  }
  const node = document.createElementNS(ns, "circle");
  node.setAttribute("cx", "286"); node.setAttribute("cy", String(cy)); node.setAttribute("r", "14");
  node.setAttribute("class", "node");
  svg.append(node);
  return svg;
}

function setStage(id: StageId, detail: string): void {
  if (!stageList?.isConnected) return;
  const at = STAGES.findIndex((s) => s.id === id);
  stageList.querySelectorAll<HTMLLIElement>("li").forEach((li, i) => {
    li.classList.toggle("done", i < at);
    li.classList.toggle("active", i === at);
    if (i === at) li.querySelector(".stage-detail")!.textContent = detail;
    if (i < at && !li.querySelector(".stage-detail")!.textContent) li.querySelector(".stage-detail")!.textContent = "Done";
  });
  answerEl.dataset.stage = id;
  const live = document.getElementById("stage-status");
  if (live) live.textContent = `${STAGES[at].label}…`;
}

function skipIndexStages(): void {
  stageList?.querySelectorAll<HTMLLIElement>("li").forEach((li, i) => {
    if (i < 3) { li.classList.add("done"); li.querySelector(".stage-detail")!.textContent = "Already indexed"; }
  });
}

/** Marks a stage failed; stages after it go back to pending. `at` defaults to the running stage. */
function failProgress(message: string, at?: StageId): void {
  clearInterval(timer);
  const items = [...(stageList?.querySelectorAll<HTMLLIElement>("li") ?? [])];
  const idx = at ? STAGES.findIndex((s) => s.id === at) : items.findIndex((li) => li.classList.contains("active"));
  items.forEach((li, i) => {
    if (i < idx) return;
    li.classList.remove("active", "done");
    if (i === idx) li.classList.add("failed");
    else li.querySelector(".stage-detail")!.textContent = "";
  });
  const clock = answerEl.querySelector(".clock");
  if (clock) clock.replaceWith(el("span", { class: "fail-clock" }, "stopped"));
  answerEl.querySelector(".cancel-run")?.remove();
  const retry = el("button", { type: "button", class: "btn btn-glass btn-sm" }, icon("i-retry"), "Try again");
  retry.addEventListener("click", () => analyze(lastQuestion));
  answerEl.querySelector(".progress")?.append(el("div", { class: "fail", role: "alert" }, el("p", {}, message), retry));
  delete answerEl.dataset.stage;
}

/** Indexing failed because no page could be loaded. */
class LoadError extends Error {}

const STATE_DETAIL: Record<SourceState, string> = {
  reading: "Reading", read: "Read", indexing: "Embedding passages for", indexed: "Indexed", failed: "Couldn’t load",
};

async function processSources(urls: string[], refresh: string[] = []): Promise<void> {
  setStage("retrieve", "Preparing the index");
  indexed = [];
  failedUrls = [];
  sourceStates.clear();
  renderSources();
  const res = await fetch("/api/process", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ urls, session, refresh }), signal: controller?.signal });
  try {
    await readProcess(res, urls);
  } catch (err) {
    // the server keeps sources that finished before a cancel; show them as indexed
    if (err instanceof Cancelled && err.sources) indexed = err.sources;
    throw err;
  }
}

async function readProcess(res: Response, urls: string[]): Promise<void> {
  for await (const msg of readStream(res)) {
    // only a load failure names failed sources; a busy server or other error marks none
    if (msg.error) { failedUrls = msg.failed ?? []; throw new LoadError(msg.error); }
    if (msg.step) { const s = processStage(msg.step); setStage(s.id, s.detail); }
    if (msg.source && msg.state) {
      sourceStates.set(msg.source, msg.state);
      const n = urls.indexOf(msg.source) + 1;
      const id: StageId = msg.state === "indexing" || msg.state === "indexed" ? "index" : "retrieve";
      setStage(id, `${STATE_DETAIL[msg.state]} source ${n} of ${urls.length}: ${splitUrl(msg.source).host}`);
      renderSources();
    }
    if (msg.done) { indexed = msg.sources ?? urls; failedUrls = msg.failed ?? []; return; }
  }
  throw new Error("Processing stopped before it finished. Try again.");
}

async function askQuestion(question: string): Promise<AskResult> {
  const res = await fetch("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, session, sources: indexed, previous: contextBox.checked ? previous : undefined,
      ...answerSettings() }),
    signal: controller?.signal });
  for await (const msg of readStream(res)) {
    if (msg.error) throw new Error(msg.error);
    if (msg.step && ASK_STAGE[msg.step]) setStage(ASK_STAGE[msg.step].id, ASK_STAGE[msg.step].detail);
    if (msg.result) return msg.result;
  }
  throw new Error("The comparison stopped before it finished. Try again.");
}

function setRunning(on: boolean): void {
  running = on;
  if (on) controller = new AbortController();
  else { controller = null; activeJob = null; }
  cancelSources.hidden = !on;
  toolsBar.hidden = on || !result;
  lockActions(on);
  [analyzeBtn, askBtn, addBtn].forEach((b) => { b.disabled = on; b.toggleAttribute("aria-busy", on); });
  askBtn.textContent = on ? "Analyzing…" : "Analyze sources";
  navStatus.textContent = on ? "Analyzing" : indexed.length ? plural(indexed.length, "source indexed", "sources indexed") : "";
  body.classList.toggle("is-running", on);
  field.setMode(on ? "working" : "idle");
  renderSources();
}

async function analyze(question: string): Promise<void> {
  if (running || uploading || !draft.length) return;
  lastQuestion = question;
  askInput.value = question;
  const fromHome = body.dataset.view === "home";
  result = null;
  setRunning(true);
  renderProgress(question, draft.length);
  if (fromHome) setView("workspace");
  setPanel("answer");

  try {
    // Another tab or a server restart can replace the in-memory collection.
    if (!needsIndex()) {
      const status = await fetch("/api/status", { cache: "no-store" });
      if (!status.ok) throw new Error(await errorText(status));
      const active = await status.json();
      if (active.session !== session || !sameSet(active.sources, indexed)) indexed = [];
      else indexed = active.sources;
    }
    if (needsIndex()) await processSources([...draft]);
    else skipIndexStages();
    renderSources();
    const res = await askQuestion(question);
    clearInterval(timer);
    result = res;
    previous = res.id;
    askInput.value = "";
    contextBox.checked = true;
    setRunning(false);
    transition(() => renderAnswer(res));
    answerEl.focus({ preventScroll: true });
  } catch (err) {
    setRunning(false);
    if (wasCancelled(err)) { stopProgress(); return; }
    // a failed load means the pages never arrived, whichever stage the last progress message named
    const loadFailed = err instanceof LoadError;
    failProgress(errorMessage(err), loadFailed ? "retrieve" : undefined);
  }
}

const wasCancelled = (err: unknown) => err instanceof Cancelled || (err instanceof DOMException && err.name === "AbortError");

function cancelButton(): HTMLButtonElement {
  const btn = el("button", { type: "button", class: "btn btn-glass btn-sm cancel-run" }, "Cancel");
  btn.addEventListener("click", cancelRun);
  return btn;
}

/** Stops the running stream now. The server stops at its next checkpoint; a model call in flight finishes first. */
function cancelRun(): void {
  if (!running) return;
  if (activeJob) void fetch(`/api/jobs/${activeJob}/cancel`, { method: "POST" }).catch(() => undefined);
  controller?.abort();
}

/** Progress view after a cancellation: neutral, not a failure. Finished sources stay indexed on the server. */
function stopProgress(): void {
  clearInterval(timer);
  stageList?.querySelectorAll<HTMLLIElement>("li.active").forEach((li) => {
    li.classList.remove("active");
    li.querySelector(".stage-detail")!.textContent = "Cancelled";
  });
  answerEl.querySelector(".clock")?.replaceWith(el("span", { class: "fail-clock" }, "cancelled"));
  answerEl.querySelector(".cancel-run")?.remove();
  const again = el("button", { type: "button", class: "btn btn-glass btn-sm" }, icon("i-retry"), "Run again");
  again.addEventListener("click", () => analyze(lastQuestion));
  answerEl.querySelector(".progress")?.append(el("div", { class: "stopped", role: "status" },
    el("p", {}, "Analysis cancelled. Sources that finished indexing are kept for the next run."), again));
  delete answerEl.dataset.stage;
  setStatus(sourcesNote, "");
}

/** Index the draft again without asking a question: retries failed sources and refetches `refresh`. */
async function reindex(refresh: string[]): Promise<void> {
  if (running || uploading || !draft.length) return;
  setRunning(true);
  setStatus(sourcesNote, refresh.length ? "Fetching the page again…" : "Retrying sources that couldn’t load…");
  let message = "", isError = false;
  try {
    await processSources([...draft], refresh);
    const missing = failedUrls.filter((u) => draft.includes(u)).length;
    message = missing ? `${plural(missing, "source still couldn’t", "sources still couldn’t")} be loaded.` : "Sources are up to date.";
    isError = missing > 0;
  } catch (err) {
    if (wasCancelled(err)) message = "Cancelled. Sources that finished indexing are kept.";
    else { message = errorMessage(err); isError = true; }
  }
  setRunning(false);
  setStatus(sourcesNote, message, isError);
}

composer.addEventListener("submit", (e) => {
  e.preventDefault();
  if (urlInput.value.trim()) { if (addUrls(urlInput.value, composerStatus)) urlInput.value = ""; else return urlInput.focus(); }
  const question = questionEl.value.trim();
  if (!draft.length) { setStatus(composerStatus, "Add a URL or file.", true); urlInput.focus(); return; }
  if (!question) { setStatus(composerStatus, "Type the question you want the pages compared on.", true); questionEl.focus(); return; }
  setStatus(composerStatus, "");
  analyze(question);
});

askForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const question = askInput.value.trim();
  if (!question) { askInput.focus(); return; }
  if (!draft.length) { setStatus(sourcesNote, "Add a URL or file first.", true); setPanel("sources"); sideUrl.focus(); return; }
  analyze(question);
});

// ---------- results ----------

const MARK: Record<"supports" | "contradicts" | "none", string> = {
  supports: "Supports", contradicts: "Contradicts", none: "Not mentioned",
};

function cite(fi: number, si: number, st: Statement): HTMLButtonElement {
  const btn = el("button", {
    type: "button", class: `cite${st.verified ? "" : " unverified"}`, "data-ref": `${fi}-${si}`, "data-src": String(st.source),
    "aria-label": `Show quote from source ${st.source}${st.verified ? "" : " (not verified)"}`,
  }, String(st.source));
  return btn;
}

function summaryWarning(numbers: string[] = []): string {
  return numbers.length ? `Check before relying on this summary. Not found in any verified quote: ${numbers.join(", ")}.` : "";
}

function renderAnswer({ question, summary_html, summary_unquoted_numbers, findings, sources, seconds, cached, source_info }: AskResult): void {
  const n = sources.length;
  const count = (s: FindingStatus) => findings.filter((f) => f.status === s).length;

  const answer = el("div", { class: "short-answer" });
  answer.innerHTML = summary_html; // server renders markdown with raw HTML disabled
  answer.querySelectorAll("a").forEach((a) => { a.target = "_blank"; a.rel = "noopener noreferrer"; });

  const warning = summaryWarning(summary_unquoted_numbers);

  const dateline = el("p", { class: "dateline" },
    `${plural(n, "source", "sources")} · ${plural(findings.length, "point", "points")} · ${plural(count("conflict"), "conflict", "conflicts")} · ${seconds.toFixed(1)} s`);

  const out: Node[] = [el("header", { class: "answer-head" }, el("h2", { class: "question" }, question), dateline),
    el("section", { class: "block", "aria-labelledby": "h-short" }, el("h3", { id: "h-short" }, "Short answer"), answer,
      ...(warning ? [el("p", { class: "notice" }, warning)] : []))];

  if (cached) out.push(el("p", { class: "notice" }, `Reused the answer to “${cached.question}”, an equivalent question about the same sources. To get a fresh answer, choose “Always ask again” or clear saved answers in Settings.`));
  if (n === 1) out.push(el("p", { class: "notice" }, "This answer uses one source. Add another to compare their claims."));
  if (!findings.length) out.push(el("p", { class: "notice" }, "The pages don’t address this question directly. Try rephrasing it, or add a page that covers it."));

  if (findings.length && n > 1) out.push(matrix(findings, sources));

  const numbered = findings.map((f, fi) => ({ f, fi }));
  const group = (status: FindingStatus, title: string, id: string, render: (f: Finding, fi: number) => HTMLElement) => {
    const items = numbered.filter(({ f }) => f.status === status);
    if (!items.length) return;
    out.push(el("section", { class: `block group-${status}`, "aria-labelledby": id },
      el("h3", { id }, title, el("span", { class: "count" }, String(items.length))),
      el("div", { class: "findings" }, ...items.map(({ f, fi }) => render(f, fi)))));
  };
  group("agreed", "Common ground", "h-agreed", agreedCard);
  group("conflict", "Contradictions", "h-conflict", conflictCard);
  group("single", "Unique perspectives", "h-single", singleCard);

  if (source_info?.length) {
    const known = (v: string) => v === "unknown" ? "not stated" : v;
    out.push(el("section", { class: "block", "aria-labelledby": "h-about" },
      el("h3", { id: "h-about" }, "About the sources"),
      el("p", { class: "block-note" }, "Read from each source’s address and opening text. Sources that repeat another count once toward agreement."),
      el("ol", { class: "source-info" }, ...source_info.map((info) => el("li", {},
        el("strong", {}, info.title === "unknown" ? info.name : info.title),
        el("span", {}, ` · ${info.kind}${info.site !== "unknown" ? ` · ${info.site}` : ""} · published ${known(info.published)} · author ${known(info.author)}`),
        ...(info.duplicate_of ? [el("span", { class: "dup-note" }, ` · repeats source ${info.duplicate_of}`)] : []))))));
  }

  const follow = followUps(findings);
  if (follow.length) {
    out.push(el("section", { class: "block", "aria-labelledby": "h-follow" },
      el("h3", { id: "h-follow" }, "Follow-up questions"),
      el("p", { class: "block-note" }, "Suggested from the points above. Each runs a new comparison on the same sources."),
      el("ul", { class: "follow" }, ...follow.map((q) => {
        const b = el("button", { type: "button", class: "follow-btn" }, q, icon("i-retry", "follow-icon"));
        b.addEventListener("click", () => analyze(q));
        return el("li", {}, b);
      }))));
  }

  answerEl.replaceChildren(...out);
  delete answerEl.dataset.stage;
  renderEvidence(findings, sources);
  renderSources();
}

function statementsBySource(f: Finding, fi: number): Map<number, { st: Statement; si: number }[]> {
  const map = new Map<number, { st: Statement; si: number }[]>();
  f.statements.forEach((st, si) => map.set(st.source, [...(map.get(st.source) ?? []), { st, si }]));
  return new Map([...map.entries()].sort((a, b) => a[0] - b[0]));
}

function matrix(findings: Finding[], sources: string[]): HTMLElement {
  const head = el("tr", {}, el("th", { scope: "col", class: "claim-col" }, "Point"),
    ...sources.map((s, i) => el("th", { scope: "col", "data-src": String(i + 1), title: s },
      el("span", { class: "num" }, String(i + 1)), el("span", { class: "col-host" }, shortLabel(s, sources)))));
  const rows = findings.map((f, fi) => {
    const by = statementsBySource(f, fi);
    return el("tr", { "data-finding": String(fi) },
      el("th", { scope: "row" }, el("a", { href: `#finding-${fi}`, class: "claim" }, f.point)),
      ...sources.map((_, i) => {
        const src = i + 1, sts = by.get(src);
        const kind = !sts ? "none" : f.status === "conflict" ? "contradicts" : "supports";
        const label = `${MARK[kind]}${sts && sts.every(({ st }) => !st.verified) ? ", quote not verified" : ""}`;
        const mark = el("span", { class: `mark mark-${kind}`, "aria-hidden": "true" });
        if (!sts) return el("td", { "data-src": String(src) }, mark, el("span", { class: "visually-hidden" }, label));
        const btn = el("button", { type: "button", class: "cell-btn", "data-ref": `${fi}-${sts[0].si}`, "data-src": String(src),
          "aria-label": `Source ${src}: ${label}. Show quote.`, title: label }, mark,
          el("span", { class: "cell-label" }, MARK[kind]));
        if (label !== MARK[kind]) btn.classList.add("unverified");
        return el("td", { "data-src": String(src) }, btn);
      }));
  });
  return el("section", { class: "block", "aria-labelledby": "h-matrix" },
    el("h3", { id: "h-matrix" }, "Comparison matrix"),
    el("ul", { class: "matrix-legend", "aria-label": "Legend" },
      el("li", {}, el("span", { class: "mark mark-supports", "aria-hidden": "true" }), "Supports"),
      el("li", {}, el("span", { class: "mark mark-contradicts", "aria-hidden": "true" }), "Contradicts another source"),
      el("li", {}, el("span", { class: "mark mark-none", "aria-hidden": "true" }), "Not mentioned"),
      el("li", {}, el("span", { class: "mark mark-supports mark-flagged", "aria-hidden": "true" }), "Quote not found in the page")),
    el("div", { class: "matrix-scroll", tabindex: "0", role: "region", "aria-label": "Comparison matrix, scrolls sideways" },
      el("table", { class: "matrix" }, el("thead", {}, head), el("tbody", {}, ...rows))));
}

function unverifiedNote(f: Finding): HTMLElement | null {
  const n = f.statements.filter((s) => !s.verified).length;
  if (n) return el("span", { class: "unverified-count" }, plural(n, "quote not found in its page", "quotes not found in their pages"));
  // quotes check out, but the claim or a paraphrase states a number its quotes don't contain
  return f.support === "partially supported"
    ? el("span", { class: "unverified-count", title: "A number in this claim does not appear in its quotes. Check the quotes before relying on it." }, "Partially supported")
    : null;
}

/** Evidence strength label with its reason; turns saved before labels existed have none. */
function strengthLine(f: Finding): HTMLElement[] {
  return f.strength ? [el("p", { class: `strength strength-${f.strength}` }, el("strong", {}, f.strength[0].toUpperCase() + f.strength.slice(1)), ` · ${f.strength_reason ?? ""}`)] : [];
}

function agreedCard(f: Finding, fi: number): HTMLElement {
  const by = statementsBySource(f, fi);
  const note = unverifiedNote(f);
  return el("article", { class: "finding", id: `finding-${fi}`, tabindex: "-1" },
    el("h4", {}, f.point), ...strengthLine(f),
    el("p", { class: "agree-by" }, `${plural(by.size, "source agrees", "sources agree")}`, ...(note ? [" · ", note] : [])),
    el("ul", { class: "says-list" }, ...[...by.values()].flat().map(({ st, si }) =>
      el("li", { "data-ref": `${fi}-${si}` }, cite(fi, si, st), el("span", {}, st.says)))));
}

function conflictCard(f: Finding, fi: number): HTMLElement {
  const by = statementsBySource(f, fi);
  const note = unverifiedNote(f);
  return el("article", { class: "finding conflict", id: `finding-${fi}`, tabindex: "-1" },
    el("h4", {}, f.point), ...strengthLine(f),
    ...(note ? [el("p", { class: "agree-by" }, note)] : []),
    el("div", { class: "versus", style: `--cols:${Math.min(by.size, 3)}` }, ...[...by.entries()].map(([src, items]) =>
      el("div", { class: "side", "data-src": String(src) },
        el("p", { class: "side-head" }, el("span", { class: "num" }, String(src)), shortLabel(result?.sources[src - 1] ?? "", result?.sources ?? [])),
        ...items.map(({ st, si }) => el("div", { class: "side-statement", "data-ref": `${fi}-${si}` },
          el("p", { class: "says" }, st.says),
          el("blockquote", { class: st.verified ? "" : "unverified" }, `“${st.quote}”`),
          ...(st.verified ? [] : [el("p", { class: "flag" }, "Not found in the page")]),
          ...stated(f, st),
          cite(fi, si, st)))))));
}

/** The numbers and dates a conflicting quote states, so the disagreement is easy to see. */
function stated(f: Finding, st: Statement): HTMLElement[] {
  const d = f.differences?.find((x) => x.source === st.source && x.quote === st.quote);
  if (!d || !(d.numbers.length || d.dates.length)) return [];
  return [el("p", { class: "stated" }, [d.dates.length ? `Dates: ${d.dates.join(", ")}` : "", d.numbers.length ? `Numbers: ${d.numbers.join(", ")}` : ""].filter(Boolean).join(" · "))];
}

function singleCard(f: Finding, fi: number): HTMLElement {
  const [{ st, si }] = [...statementsBySource(f, fi).values()].flat();
  const note = unverifiedNote(f);
  return el("article", { class: "finding single", id: `finding-${fi}`, tabindex: "-1" },
    el("h4", {}, f.point), ...strengthLine(f),
    ...(note ? [el("p", { class: "agree-by" }, note)] : []),
    el("p", { class: "single-says", "data-ref": `${fi}-${si}` }, cite(fi, si, st), el("span", {}, st.says)),
    ...(f.statements.length > 1 ? [el("p", { class: "block-note" }, `${f.statements.length} statements from this source.`)] : []));
}

/** Follow-up questions built from the real findings: open conflicts and single-source claims first. */
function followUps(findings: Finding[]): string[] {
  const strip = (p: string) => p.replace(/[.?!]+$/, "");
  const qs = [
    ...findings.filter((f) => f.status === "conflict").map((f) => `Which source gives stronger evidence on this point: ${strip(f.point)}?`),
    ...findings.filter((f) => f.status === "single").map((f) => `Do the other sources say anything about this: ${strip(f.point)}?`),
    ...findings.filter((f) => f.status === "agreed").map((f) => `What evidence do the sources give for this: ${strip(f.point)}?`),
  ];
  return [...new Set(qs)].slice(0, 4);
}

function renderEvidence(findings: Finding[], sources: string[]): void {
  if (!sources.length) { evidenceEl.replaceChildren(el("p", { class: "panel-note" }, "No passages were retrieved for this question.")); return; }
  const groups = sources.map((url, i) => {
    const src = i + 1;
    const quotes = findings.flatMap((f, fi) => f.statements.map((st, si) => ({ f, fi, st, si }))).filter(({ st }) => st.source === src);
    const { host, path } = splitUrl(url);
    return el("section", { class: "ev-source", "data-src": String(src), "aria-label": `Source ${src}, ${host}` },
      el("header", { class: "ev-head" }, el("span", { class: "num" }, String(src)),
        el("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, el("span", { class: "host" }, host), el("span", { class: "path" }, path))),
      quotes.length
        ? el("ol", { class: "quotes" }, ...quotes.map(({ f, fi, st, si }) => el("li", { class: `quote${st.verified ? "" : " unverified"}`, id: `ev-${fi}-${si}`, "data-ref": `${fi}-${si}`, "data-src": String(src), tabindex: "-1" },
            el("p", { class: "quote-point" }, el("a", { href: `#finding-${fi}` }, f.point)),
            el("blockquote", {}, `“${st.quote}”`),
            el("p", { class: "quote-check" }, icon(st.verified ? "i-check" : "i-cross"),
              st.verified ? "Matched in the extracted text" : "No match in the extracted text",
              el("span", { class: "pid" }, st.passage_id)), passageView(st),
            el("button", { type: "button", class: "link-btn show-doc", "data-source": url, "data-location": st.location ?? "", "data-quote": st.quote },
              "Show in document"))))
        : el("p", { class: "panel-note" }, "Not quoted in this answer."));
  });
  evidenceEl.replaceChildren(...groups);
}

// ---------- citation linking ----------

function highlight(ref: string | null, src: string | null): void {
  document.querySelectorAll(".is-linked").forEach((n) => n.classList.remove("is-linked"));
  if (ref) document.querySelectorAll(`[data-ref="${ref}"]`).forEach((n) => n.classList.add("is-linked"));
  if (src) document.querySelectorAll(`.source[data-src="${src}"], .ev-source[data-src="${src}"] > .ev-head, .matrix th[data-src="${src}"]`).forEach((n) => n.classList.add("is-linked"));
  field.setFocus(src ? Number(src) : null);
}

function openEvidence(ref: string): void {
  const target = document.getElementById(`ev-${ref}`);
  if (!target) return;
  const panel = $("panel-evidence");
  if (panel.dataset.collapsed === "true") setCollapsed(panel, false);
  if (narrow.matches) setPanel("evidence");
  const passage = target.querySelector("details");
  if (passage) passage.open = true;
  highlight(ref, target.dataset.src ?? null);
  target.classList.remove("flash"); void target.offsetWidth; target.classList.add("flash");
  requestAnimationFrame(() => {
    target.scrollIntoView({ behavior: gwReducedMotion() ? "auto" : "smooth", block: "center" });
    target.focus({ preventScroll: true });
  });
}

workspaceEl.addEventListener("click", (e) => {
  const btn = (e.target as Element).closest<HTMLElement>("button.cite, button.cell-btn");
  if (btn?.dataset.ref) openEvidence(btn.dataset.ref);
});
for (const type of ["pointerover", "focusin"] as const) {
  workspaceEl.addEventListener(type, (e) => {
    const t = (e.target as Element).closest<HTMLElement>("[data-ref]");
    if (t && !t.closest(".evidence")) highlight(t.dataset.ref ?? null, t.dataset.src ?? t.querySelector<HTMLElement>("[data-src]")?.dataset.src ?? null);
  });
}
workspaceEl.addEventListener("pointerleave", () => highlight(null, null));

// ---------- glass: specular highlight follows the pointer ----------

document.addEventListener("pointermove", (e) => {
  const g = (e.target as Element).closest<HTMLElement>(".glass");
  if (!g) return;
  const r = g.getBoundingClientRect();
  g.style.setProperty("--mx", `${e.clientX - r.left}px`);
  g.style.setProperty("--my", `${e.clientY - r.top}px`);
}, { passive: true });

// ---------- the field: source filaments converging on one node ----------

const field = (() => {
  const canvas = $<HTMLCanvasElement>("field");
  const ctx = canvas.getContext("2d")!;
  let w = 0, h = 0, dpr = 1, raf = 0, t = 0;
  let sources = 0, mode: "idle" | "working" = "idle", layout: "home" | "workspace" = "home", focus: number | null = null;
  let ink = "10,10,12", paper = "255,255,255", accent = "214,146,0";
  const pts: { x: number; y: number; tx: number; ty: number; a: number }[] = [];
  const node = { x: 0, y: 0, tx: 0, ty: 0 };
  const ambient = Array.from({ length: 22 }, (_, i) => ({ ang: (i / 22) * Math.PI * 2 + Math.random() * 0.2, len: 0.7 + Math.random() * 0.6, ph: Math.random() * Math.PI * 2 }));

  function readInk(): void {
    const css = getComputedStyle(document.documentElement);
    ink = css.getPropertyValue("--field-ink").trim() || ink;
    paper = css.getPropertyValue("--field-paper").trim() || paper;
    accent = css.getPropertyValue("--field-accent").trim() || accent;
  }

  function targets(): void {
    const compact = w < 800;
    if (layout === "home") { node.tx = compact ? w * 0.78 : w * 0.72; node.ty = compact ? h * 0.12 : h * 0.4; }
    else { node.tx = w * 0.5; node.ty = h * 0.55; }
    const shown = Math.max(sources, 4);
    while (pts.length < shown) pts.push({ x: node.x || w / 2, y: node.y || h / 2, tx: 0, ty: 0, a: 0 });
    pts.length = shown;
    // home (wide): pages fan in from the right, clear of the headline; compact: from below; workspace: a ring
    const home = layout === "home";
    if (!home) {
      pts.forEach((p, i) => {
        const side = i % 2 ? 1 : -1, slot = Math.floor(i / 2), slots = Math.ceil(sources / 2) || 1;
        // pages sit in the strip above the panels, either side of the nav capsule
        p.tx = w / 2 + side * w * (0.42 - (slot * 0.26) / Math.max(slots, 2));
        p.ty = 39;
      });
      return;
    }
    const r = home ? (compact ? w * 0.32 : Math.min(w * 0.2, h * 0.36)) : Math.min(w, h) * 0.42;
    const spread = home ? Math.PI * (compact ? 0.7 : 0.8) : Math.PI * 2;
    const centre = home ? (compact ? Math.PI * 0.62 : 0) : -Math.PI / 2;
    pts.forEach((p, i) => {
      const ang = home ? centre - spread / 2 + (i * spread) / (shown - 1) : centre + (i * spread) / shown;
      p.tx = node.tx + Math.cos(ang) * r;
      p.ty = node.ty + Math.sin(ang) * r;
    });
  }

  function resize(): void {
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    w = innerWidth; h = innerHeight;
    canvas.width = w * dpr; canvas.height = h * dpr;
    targets();
    if (!node.x) { node.x = node.tx; node.y = node.ty; pts.forEach((p) => { p.x = p.tx; p.y = p.ty; }); }
    kick();
  }

  function curve(x0: number, y0: number, x1: number, y1: number, bend: number): [number, number] {
    const mx = (x0 + x1) / 2, my = (y0 + y1) / 2;
    return [mx - (y1 - y0) * bend, my + (x1 - x0) * bend];
  }

  function draw(still: boolean): void {
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const k = still ? 1 : 0.085; // spring toward targets
    node.x += (node.tx - node.x) * k; node.y += (node.ty - node.y) * k;
    const working = mode === "working";
    const far = Math.hypot(w, h);

    // ambient filaments: slow drift, all bending into the node
    ctx.lineWidth = 1.25;
    for (const f of ambient) {
      const ang = f.ang + Math.sin(t * 0.00012 + f.ph) * 0.08;
      const x0 = node.x + Math.cos(ang) * far * f.len, y0 = node.y + Math.sin(ang) * far * f.len;
      const [cx, cy] = curve(x0, y0, node.x, node.y, 0.18 * Math.sin(f.ph));
      ctx.strokeStyle = `rgba(${ink},${working ? 0.16 : 0.12})`;
      ctx.beginPath(); ctx.moveTo(x0, y0); ctx.quadraticCurveTo(cx, cy, node.x, node.y); ctx.stroke();
    }

    // lead filaments: on wide home they sweep up from the lower left through the composer into the node,
    // so the focal glass always has lines to carry
    if (layout === "home") {
      // wide: two from the lower-left edge; compact: one rising from below the composer
      const leads = w >= 1100 ? [[-20, 0.95, 0.06], [-20, 1.06, -0.04]] : w < 800 ? [[w * 0.35, 1.04, -0.08]] : [];
      for (const [x0, y0, bend] of leads) {
        const yy = h * y0;
        const [cx, cy] = curve(x0, yy, node.x, node.y, bend + Math.sin(t * 0.0001) * 0.01);
        ctx.strokeStyle = `rgba(${ink},${working ? 0.42 : 0.34})`; ctx.lineWidth = 1.5;
        ctx.beginPath(); ctx.moveTo(x0, yy); ctx.quadraticCurveTo(cx, cy, node.x, node.y); ctx.stroke();
      }
    }

    // source filaments with travelling light
    pts.forEach((p, i) => {
      p.x += (p.tx - p.x) * k; p.y += (p.ty - p.y) * k;
      const real = i < sources;
      // compact home: the headline owns the space below the node, so only the node and ambient lines show
      const hide = layout === "home" ? w < 800 : !real || w < 1180; // workspace: only real sources, and only on wide screens
      p.a = hide ? 0 : p.a + ((real ? 1 : 0.6) - p.a) * (still ? 1 : 0.06); // hidden pages vanish at once, never smear
      const lit = focus === i + 1;
      const [cx, cy] = curve(p.x, p.y, node.x, node.y, 0.12 * (i % 2 ? 1 : -1));
      ctx.strokeStyle = lit ? `rgba(${accent},${p.a})` : `rgba(${ink},${(working ? 0.5 : 0.4) * p.a})`;
      ctx.lineWidth = lit ? 2.4 : 1.25;
      ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.quadraticCurveTo(cx, cy, node.x, node.y); ctx.stroke();

      if (!still && real && p.a > 0.05) {
        const speed = working ? 0.00055 : 0.00016;
        for (let j = 0; j < (working ? 3 : 1); j++) {
          const u = ((t * speed + i * 0.27 + j / 3) % 1);
          const x = (1 - u) ** 2 * p.x + 2 * (1 - u) * u * cx + u * u * node.x;
          const y = (1 - u) ** 2 * p.y + 2 * (1 - u) * u * cy + u * u * node.y;
          const g = ctx.createRadialGradient(x, y, 0, x, y, working ? 7 : 5);
          const c = lit || working ? accent : ink; // pulses carry the accent while sources are being read
          g.addColorStop(0, `rgba(${c},${lit ? 0.95 : 0.6})`); g.addColorStop(1, `rgba(${c},0)`);
          ctx.fillStyle = g; ctx.beginPath(); ctx.arc(x, y, working ? 7 : 5, 0, Math.PI * 2); ctx.fill();
        }
      }
      if (p.a > 0.05) page(p.x, p.y, i + 1, real, lit, p.a);
    });

    // the node: a soft disc with a ring that breathes while working
    const pulse = still ? 0 : (Math.sin(t * (working ? 0.004 : 0.0012)) + 1) / 2;
    const glow = ctx.createRadialGradient(node.x, node.y, 0, node.x, node.y, 70 + pulse * 18);
    glow.addColorStop(0, `rgba(${accent},0.32)`); glow.addColorStop(1, `rgba(${accent},0)`);
    ctx.fillStyle = glow; ctx.beginPath(); ctx.arc(node.x, node.y, 90, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = `rgba(${accent},${0.45 + pulse * 0.3})`; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.arc(node.x, node.y, 16 + pulse * 6, 0, Math.PI * 2); ctx.stroke();
    ctx.fillStyle = `rgb(${accent})`; ctx.beginPath(); ctx.arc(node.x, node.y, 6, 0, Math.PI * 2); ctx.fill();
  }

  /** A source drawn as a small page: solid and numbered once added, an outline until then. */
  function page(x: number, y: number, n: number, real: boolean, lit: boolean, a: number): void {
    const pw = lit ? 26 : 22, ph = lit ? 32 : 28;
    ctx.save();
    ctx.globalAlpha = real ? a : 0.9 * a;
    ctx.shadowColor = "rgba(0,0,0,0.18)"; ctx.shadowBlur = 14; ctx.shadowOffsetY = 4;
    ctx.fillStyle = real ? `rgb(${ink})` : `rgba(${paper},0.9)`;
    ctx.beginPath(); ctx.roundRect(x - pw / 2, y - ph / 2, pw, ph, 6); ctx.fill();
    ctx.shadowColor = "transparent";
    if (!real) {
      ctx.strokeStyle = `rgba(${ink},0.35)`; ctx.lineWidth = 1; ctx.stroke();
      ctx.fillStyle = `rgba(${ink},0.35)`;
      for (let l = 0; l < 3; l++) ctx.fillRect(x - pw / 2 + 5, y - ph / 2 + 7 + l * 5, l === 2 ? 7 : 12, 1.5);
    } else {
      ctx.fillStyle = `rgb(${paper})`;
      ctx.font = "600 11px Geist, system-ui, sans-serif"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.fillText(String(n), x, y + 0.5);
    }
    ctx.restore();
  }

  function loop(now: number): void {
    t = now;
    draw(false);
    raf = requestAnimationFrame(loop);
  }

  function kick(): void {
    cancelAnimationFrame(raf);
    if (gwReducedMotion() || document.hidden) draw(true);
    else raf = requestAnimationFrame(loop);
  }

  addEventListener("resize", resize);
  document.addEventListener("visibilitychange", kick);
  // prefs.js fires gw-prefs when the theme or motion setting changes, by choice or by the system
  addEventListener("gw-prefs", () => { readInk(); kick(); });
  readInk();
  resize();

  return {
    setSources(n: number) { sources = n; targets(); if (gwReducedMotion()) draw(true); },
    setMode(m: "idle" | "working") { mode = m; if (gwReducedMotion()) draw(true); },
    setLayout(l: "home" | "workspace") { layout = l; targets(); if (gwReducedMotion()) draw(true); },
    setFocus(n: number | null) { focus = n; if (gwReducedMotion()) draw(true); },
  };
})();

// ---------- start ----------

// shortcut: only Chromium renders url() filters inside backdrop-filter; others keep the blur-only lens band.
if ((navigator as Navigator & { userAgentData?: { brands: { brand: string }[] } }).userAgentData?.brands.some((b) => b.brand === "Chromium")) {
  document.documentElement.classList.add("has-lens");
}

renderSources();

// ---------- research workspace ----------

function lockActions(locked: boolean): void {
  for (const b of document.querySelectorAll<HTMLButtonElement>(
    ".upload, #sessions-btn, #history-btn, #new-btn, #example-btn, #add-source-form button, .follow-btn, .remove"
  )) b.disabled = locked;
  sideUrl.disabled = urlInput.disabled = locked;
}

function passageView(st: Statement): HTMLElement {
  const p = el("p");
  // Python offsets count Unicode code points, including non-BMP characters.
  const chars = Array.from(st.passage);
  let cursor = 0;
  for (const [start, end] of st.spans) {
    p.append(chars.slice(cursor, start).join(""), el("mark", {}, chars.slice(start, end).join("")));
    cursor = end;
  }
  p.append(chars.slice(cursor).join(""));
  return el("details", { class: "passage" }, el("summary", {}, st.location ? st.location + " · View passage" : "Original passage"), p);
}

document.querySelectorAll(".upload").forEach(b => b.addEventListener("click", () => filePicker.click()));
filePicker.addEventListener("change", () => {
  const files = Array.from(filePicker.files ?? []);
  filePicker.value = "";
  void uploadFiles(files);
});

const dropHint = $("drop-hint");
document.addEventListener("dragover", event => {
  if (!event.dataTransfer?.types.includes("Files")) return;
  event.preventDefault();
  const blocked = running || uploading || !!document.querySelector("dialog[open]");
  event.dataTransfer.dropEffect = blocked ? "none" : "copy";
  dropHint.hidden = blocked;
});
document.addEventListener("dragleave", event => {
  if (!event.relatedTarget) dropHint.hidden = true;
});
document.addEventListener("drop", event => {
  if (!event.dataTransfer?.types.includes("Files")) return;
  event.preventDefault();
  dropHint.hidden = true;
  if (!document.querySelector("dialog[open]")) void uploadFiles(Array.from(event.dataTransfer.files));
});

async function uploadFiles(files: File[]): Promise<void> {
  if (!files.length || running || uploading) return;
  if (homeEl.hidden) {
    setPanel("sources");
    if ($("panel-sources").dataset.collapsed === "true") setCollapsed($("panel-sources"), false);
  }
  const status = homeEl.hidden ? sourcesNote : composerStatus;
  if (draft.length + files.length > MAX_SOURCES) return setStatus(status, "Choose up to 10 sources in total.", true);
  uploading = true;
  lockActions(true);
  analyzeBtn.disabled = askBtn.disabled = addBtn.disabled = true;
  const added: string[] = [];
  const errors: string[] = [];
  for (const file of files) {
    setStatus(status, "Reading " + file.name + "…");
    try {
      if (!/\.(pdf|txt|md|docx|xlsx?|csv)$/i.test(file.name)) throw new Error("Choose PDF, TXT, MD, DOCX, XLSX, XLS or CSV.");
      if (file.size > 15 * 1024 * 1024) throw new Error("Maximum size is 15 MB.");
      const response = await fetch("/api/files?name=" + encodeURIComponent(file.name), {
        method: "POST", body: file, headers: { "Content-Type": "application/octet-stream" }
      });
      if (!response.ok) throw new Error(await errorText(response));
      const {source, size} = await response.json();
      fileSizes.set(source, size);
      if (!draft.includes(source)) { draft.push(source); added.push(source); }
    } catch (err) { errors.push(file.name + " · " + errorMessage(err)); }
  }
  uploading = false;
  lockActions(false);
  analyzeBtn.disabled = askBtn.disabled = addBtn.disabled = false;
  renderSources(added);
  const message = added.length ? plural(added.length, "file added.", "files added.") : "";
  setStatus(status, [message, ...errors].filter(Boolean).join(" ") || "Already added.", !!errors.length);
}

// ---------- library: sessions and files ----------

interface SessionSummary {
  id: string; title: string; folder: string; pinned: boolean; created: string; updated: string;
  questions: number; latest: number | null; sources: string[];
}
interface SessionTurn {
  id: number; question: string; created: string; summary: string; sources: string[];
  counts: Record<FindingStatus, number>;
}
interface SessionDetail extends Omit<SessionSummary, "questions" | "latest"> { turns: SessionTurn[] }
interface LibraryFile { source: string; name: string; size: number; created: string | null; sessions: number; active: boolean }

async function api<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) throw new Error(await errorText(res));
  return (res.status === 204 ? undefined : await res.json()) as T;
}

const jsonBody = (method: string, body: unknown): RequestInit =>
  ({ method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

/** SQLite timestamps are UTC without a zone marker. */
const when = (stamp: string | null) => stamp ? new Date(stamp.replace(" ", "T") + "Z").toLocaleString() : "Date unknown";

function bytes(n: number): string {
  return n < 1024 ? n + " B" : n < 1048576 ? (n / 1024).toFixed(1) + " KB" : (n / 1048576).toFixed(1) + " MB";
}

const sessionList = $("session-list");
const fileList = $("file-list");
const libSearch = $<HTMLInputElement>("lib-search");
const libFolder = $<HTMLSelectElement>("lib-folder");
const libSort = $<HTMLSelectElement>("lib-sort");
const compareBtn = $<HTMLButtonElement>("compare-btn");
const compareHint = $("compare-hint");
const ALL = " all", UNFILED = " unfiled"; // folder names are trimmed, so a leading space can't clash
const picked = new Set<string>();
let expandSession: string | null = null;

async function openSavedTurn(id: string, turnId: number): Promise<void> {
  const saved = await api<AskResult>(`/api/sessions/${id}/${turnId}`);
  library.close();
  session = id as ReturnType<typeof crypto.randomUUID>;
  previous = saved.id;
  result = saved;
  for (const [source, size] of Object.entries(saved.sizes ?? {})) fileSizes.set(source, size);
  draft = [...saved.sources];
  indexed = [];
  failedUrls = [];
  contextBox.checked = true;
  askInput.value = sideUrl.value = "";
  navStatus.textContent = "Saved";
  toolsBar.hidden = false;
  setView("workspace");
  setPanel("answer");
  renderAnswer(saved);
  answerEl.parentElement!.scrollTop = 0;
  window.scrollTo(0, 0);
}

function setLibTab(tab: "sessions" | "files"): void {
  for (const name of ["sessions", "files"] as const) {
    const button = $(`tab-lib-${name}`);
    button.setAttribute("aria-selected", String(name === tab));
    button.tabIndex = name === tab ? 0 : -1;
    $(`lib-${name}`).hidden = name !== tab;
  }
  void (tab === "sessions" ? loadSessions() : loadFiles());
}
for (const name of ["sessions", "files"] as const) {
  const button = $(`tab-lib-${name}`);
  button.addEventListener("click", () => setLibTab(name));
  button.addEventListener("keydown", (e) => {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    const other = name === "sessions" ? "files" : "sessions";
    setLibTab(other);
    $(`tab-lib-${other}`).focus();
  });
}

function openLibrary(focus: string | null = null): void {
  expandSession = focus;
  picked.clear();
  if (!library.open) library.showModal();
  setLibTab("sessions");
}
$("sessions-btn").onclick = () => openLibrary();
$("history-btn").onclick = () => openLibrary(session);

let searchTimer = 0;
libSearch.addEventListener("input", () => { clearTimeout(searchTimer); searchTimer = window.setTimeout(loadSessions, 200); });
libFolder.addEventListener("change", () => void loadSessions());
libSort.addEventListener("change", () => void loadSessions());

async function loadSessions(): Promise<void> {
  const [sort, direction] = libSort.value.split(":");
  const params = new URLSearchParams({ q: libSearch.value, sort, direction });
  const folder = libFolder.value || ALL;
  if (folder !== ALL) params.set("folder", folder === UNFILED ? "" : folder);
  sessionList.setAttribute("aria-busy", "true");
  try {
    const data = await api<{ sessions: SessionSummary[]; folders: string[] }>("/api/library?" + params);
    libFolder.replaceChildren(el("option", { value: ALL }, "All folders"), el("option", { value: UNFILED }, "Unfiled"),
      ...data.folders.map((f) => el("option", { value: f }, f)));
    libFolder.value = data.folders.includes(folder) || folder === UNFILED ? folder : ALL;
    for (const id of [...picked]) if (!data.sessions.some((s) => s.id === id)) picked.delete(id);
    updateCompare();
    if (!data.sessions.length) {
      sessionList.replaceChildren(el("p", { class: "panel-note" }, libSearch.value || folder !== ALL
        ? "No saved sessions match. Clear the search or choose another folder."
        : "Your first completed analysis will appear here automatically."));
      return;
    }
    sessionList.replaceChildren(el("ul", { class: "lib-list" }, ...data.sessions.map((s) => sessionRow(s, data.folders))));
    if (expandSession) {
      const row = sessionList.querySelector<HTMLDetailsElement>(`[data-id="${CSS.escape(expandSession)}"] details`);
      if (row) { row.open = true; row.scrollIntoView({ block: "nearest" }); }
      else if (expandSession === session) sessionList.prepend(el("p", { class: "notice" }, "This session has no saved answers yet."));
      expandSession = null;
    }
  } catch (err) {
    sessionList.replaceChildren(el("p", { class: "panel-note error" }, errorMessage(err)));
  } finally { sessionList.removeAttribute("aria-busy"); }
}

function updateCompare(): void {
  compareBtn.hidden = picked.size !== 2;
  compareHint.textContent = picked.size === 2 ? "Two sessions selected." : picked.size === 1
    ? "Select one more session to compare." : "Select two sessions to compare them.";
}

function sessionRow(s: SessionSummary, folders: string[]): HTMLLIElement {
  const li = el("li", { class: "lib-item", "data-id": s.id });
  const check = el("input", { type: "checkbox", "aria-label": `Select ${s.title} for comparison` });
  check.checked = picked.has(s.id);
  check.addEventListener("change", () => {
    if (check.checked && picked.size >= 2) { check.checked = false; compareHint.textContent = "Compare two sessions at a time."; return; }
    if (check.checked) picked.add(s.id); else picked.delete(s.id);
    updateCompare();
  });
  const title = el("button", { type: "button", class: "lib-title" }, ...(s.pinned ? [el("span", { class: "pin-mark" }, "Pinned · ")] : []), s.title);
  title.addEventListener("click", () => run(title, () => openSavedTurn(s.id, s.latest!)));
  title.disabled = !s.latest || running;
  const meta = el("p", { class: "lib-meta" },
    [plural(s.questions, "question", "questions"), plural(s.sources.length, "source", "sources"),
      "Updated " + when(s.updated), ...(s.folder ? ["Folder: " + s.folder] : []), ...(s.id === session ? ["Open now"] : [])].join(" · "));
  const turns = el("details", { class: "lib-turns" }, el("summary", {}, "Questions and sources"));
  turns.addEventListener("toggle", () => { if (turns.open && turns.children.length === 1) void fillTurns(turns, s.id); }, { once: false });

  const actions = el("div", { class: "lib-actions" });
  const action = (label: string, handler: () => void, attrs: Record<string, string> = {}) => {
    const b = el("button", { type: "button", class: "link-btn", ...attrs }, label);
    b.addEventListener("click", handler);
    actions.append(b);
    return b;
  };
  action(s.pinned ? "Unpin" : "Pin", () => void patchSession(s.id, { pinned: !s.pinned }), { "aria-pressed": String(s.pinned) });
  action("Rename", () => inlineEdit(li, "Session title", s.title, (v) => patchSession(s.id, { title: v }), 120));
  action("Folder", () => inlineEdit(li, "Folder (leave empty for none)", s.folder, (v) => patchSession(s.id, { folder: v }), 60, folders));
  action("Delete", () => confirmInline(li, `Delete “${s.title}”, its ${plural(s.questions, "answer", "answers")} and saved passages? Uploaded files stay in the Files tab.`,
    "Delete session", async () => {
      await api(`/api/sessions/${s.id}`, { method: "DELETE" });
      picked.delete(s.id);
      if (s.id === session) {
        // the server dropped this session's index; start fresh and keep what is on screen
        session = crypto.randomUUID(); previous = undefined; indexed = [];
        navStatus.textContent = "";
        renderSources();
      }
      await loadSessions();
    }));
  li.append(check, el("div", { class: "lib-main" }, title, meta, turns), actions);
  return li;
}

async function fillTurns(box: HTMLDetailsElement, id: string): Promise<void> {
  const note = el("p", { class: "panel-note" }, "Loading…");
  box.append(note);
  try {
    const detail = await api<SessionDetail>(`/api/sessions/${id}`);
    note.remove();
    box.append(el("ul", { class: "lib-sources", "aria-label": "Sources" },
      ...detail.sources.map((src) => el("li", {}, ...fileIcon(src), isUpload(src) ? splitUrl(src).host : src))));
    for (const t of [...detail.turns].reverse()) {
      const b = el("button", { type: "button", class: "lib-turn" }, t.question,
        el("small", {}, when(t.created) + (t.id === previous && id === session ? " · Viewing" : "")));
      b.addEventListener("click", () => run(b, () => openSavedTurn(id, t.id)));
      b.disabled = running;
      box.append(b);
    }
  } catch (err) { note.textContent = errorMessage(err); note.classList.add("error"); }
}

/** Disable a control while an async action runs, and show its error in the list. */
async function run(control: HTMLButtonElement, action: () => Promise<void>): Promise<void> {
  control.disabled = true;
  try { await action(); }
  catch (err) { sessionList.prepend(el("p", { class: "panel-note error", role: "alert" }, errorMessage(err))); }
  finally { control.disabled = false; }
}

async function patchSession(id: string, changes: Partial<Pick<SessionSummary, "title" | "folder" | "pinned">>): Promise<void> {
  try {
    await api(`/api/sessions/${id}`, jsonBody("PATCH", changes));
    await loadSessions();
  } catch (err) { sessionList.prepend(el("p", { class: "panel-note error", role: "alert" }, errorMessage(err))); }
}

/** Swap a row's actions for a one-field form. Enter saves; Escape cancels. */
function inlineEdit(row: HTMLElement, label: string, value: string, save: (v: string) => Promise<void>, max: number, options: string[] = []): void {
  const input = el("input", { type: "text", value, maxlength: String(max), "aria-label": label, placeholder: label });
  const listId = "folders-" + Math.random().toString(36).slice(2);
  if (options.length) input.setAttribute("list", listId);
  const form = el("form", { class: "inline-edit" }, input,
    ...(options.length ? [el("datalist", { id: listId }, ...options.map((o) => el("option", { value: o })))] : []),
    el("button", { type: "submit", class: "btn btn-glass btn-sm" }, "Save"),
    el("button", { type: "button", class: "link-btn" }, "Cancel"));
  const actions = row.querySelector(".lib-actions")!;
  actions.replaceWith(form);
  const restore = () => form.replaceWith(actions);
  form.querySelector<HTMLButtonElement>(".link-btn")!.addEventListener("click", restore);
  input.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); restore(); } });
  form.addEventListener("submit", (e) => { e.preventDefault(); void save(input.value); });
  input.focus(); input.select();
}

function confirmInline(row: HTMLElement, message: string, label: string, confirmAction: () => Promise<void>): void {
  const actions = row.querySelector(".lib-actions, .file-actions")!;
  const yes = el("button", { type: "button", class: "btn btn-glass btn-sm danger" }, label);
  const no = el("button", { type: "button", class: "link-btn" }, "Cancel");
  const box = el("div", { class: "confirm", role: "alertdialog", "aria-label": label }, el("p", {}, message), yes, no);
  actions.replaceWith(box);
  no.addEventListener("click", () => box.replaceWith(actions));
  yes.addEventListener("click", async () => {
    yes.disabled = no.disabled = true;
    try { await confirmAction(); }
    catch (err) { box.replaceWith(actions); row.append(el("p", { class: "panel-note error", role: "alert" }, errorMessage(err))); }
  });
  no.focus();
}

compareBtn.addEventListener("click", async () => {
  const [a, b] = [...picked];
  try {
    const data = await api<{ sessions: SessionDetail[]; shared_sources: string[] }>(`/api/library/compare?a=${a}&b=${b}`);
    const back = el("button", { type: "button", class: "btn btn-glass btn-sm" }, "Back to sessions");
    back.addEventListener("click", () => void loadSessions());
    sessionList.replaceChildren(back,
      el("p", { class: "panel-note" }, data.shared_sources.length
        ? `${plural(data.shared_sources.length, "source", "sources")} in common.` : "No sources in common."),
      el("div", { class: "compare-grid" }, ...data.sessions.map((s) => el("section", { class: "compare-col", "aria-label": s.title },
        el("h3", {}, s.title),
        el("p", { class: "lib-meta" }, `${plural(s.turns.length, "question", "questions")} · Updated ${when(s.updated)}`),
        el("h4", {}, "Sources"),
        el("ul", { class: "lib-sources" }, ...s.sources.map((src) => el("li", {},
          isUpload(src) ? splitUrl(src).host : src, ...(data.shared_sources.includes(src) ? [el("span", { class: "shared" }, " · in both")] : [])))),
        el("h4", {}, "Answers"),
        ...s.turns.map((t) => el("article", { class: "compare-turn" },
          el("p", { class: "compare-q" }, t.question),
          el("p", {}, t.summary || "No summary."),
          el("p", { class: "lib-meta" }, `${plural(t.counts.agreed, "agreement", "agreements")} · ${plural(t.counts.conflict, "conflict", "conflicts")} · ${plural(t.counts.single, "single-source point", "single-source points")}`)))))));
    back.focus();
  } catch (err) { sessionList.prepend(el("p", { class: "panel-note error", role: "alert" }, errorMessage(err))); }
});

async function loadFiles(): Promise<void> {
  fileList.setAttribute("aria-busy", "true");
  try {
    const files = await api<LibraryFile[]>("/api/files");
    if (!files.length) { fileList.replaceChildren(el("p", { class: "panel-note" }, "No uploaded files.")); return; }
    fileList.replaceChildren(el("ul", { class: "lib-list" }, ...files.map((f) => {
      const inDraft = draft.includes(f.source) || f.active;
      const usage = f.sessions ? `Cited in ${plural(f.sessions, "saved session", "saved sessions")}` : "Not cited by saved research";
      const li = el("li", { class: "lib-item file-item" });
      const name = el("button", { type: "button", class: "lib-title" }, ...fileIcon(f.source), f.name);
      name.addEventListener("click", () => void openPreview(f.source));
      const actions = el("div", { class: "file-actions" },
        el("a", { class: "link-btn", href: f.source, download: f.name }, "Download"));
      const del = el("button", { type: "button", class: "link-btn" }, "Delete");
      del.disabled = f.sessions > 0 || inDraft || running;
      del.title = f.sessions ? "Delete the sessions that cite this file first." : inDraft ? "Remove it from the current sources first." : "";
      del.addEventListener("click", () => confirmInline(li, `Permanently delete ${f.name}? This can’t be undone.`, "Delete file", async () => {
        await api(f.source, { method: "DELETE" });
        await loadFiles();
      }));
      actions.append(del);
      li.append(el("div", { class: "lib-main" }, name,
        el("p", { class: "lib-meta" }, [f.name.split(".").pop()!.toUpperCase(), bytes(f.size), "Added " + when(f.created), usage,
          ...(inDraft ? ["In the current workspace"] : [])].join(" · "))), actions);
      return li;
    })));
  } catch (err) {
    fileList.replaceChildren(el("p", { class: "panel-note error" }, errorMessage(err)));
  } finally { fileList.removeAttribute("aria-busy"); }
}

// ---------- document preview ----------

interface PreviewFocus { index: number; spans: [number, number][]; sheet?: string; row?: number | null }
interface PreviewData {
  source: string; name: string; kind: "pdf" | "text" | "markdown" | "docx" | "table" | "web";
  download: string | null; blocks: { location: string; text: string }[]; html?: string;
  sheets?: { name: string; rows: { n: number; cells: string[] }[]; truncated: boolean }[];
  focus: PreviewFocus | null;
}

const previewDialog = $<HTMLDialogElement>("preview");
const previewBody = $("preview-body");
const previewFind = $<HTMLInputElement>("preview-find");
const previewNav = $<HTMLSelectElement>("preview-nav");
const previewMode = $<HTMLButtonElement>("preview-mode");
const previewCount = $("preview-count");
let doc: PreviewData | null = null;
let showSource = false;
let zoom = 1;
let matches: HTMLElement[] = [];
let matchAt = 0;

const KIND_LABEL: Record<PreviewData["kind"], string> = {
  pdf: "PDF · extracted text", text: "Text", markdown: "Markdown", docx: "Word document", table: "Table", web: "Saved web passages",
};

let previewSeq = 0;
async function openPreview(source: string, location = "", quote = ""): Promise<void> {
  const seq = ++previewSeq; // a slow earlier preview must not replace a later one
  doc = null;
  previewFind.value = "";
  previewBody.replaceChildren(el("p", { class: "panel-note" }, "Loading…"));
  $("preview-title").textContent = isUpload(source) ? splitUrl(source).host : source;
  if (!previewDialog.open) previewDialog.showModal();
  try {
    const params = new URLSearchParams({ source, session, location, quote });
    const loaded = await api<PreviewData>("/api/preview?" + params);
    if (seq !== previewSeq) return;
    doc = loaded;
    showSource = doc.kind === "markdown" && !!doc.focus;
    renderPreview();
  } catch (err) {
    if (seq === previewSeq) previewBody.replaceChildren(el("p", { class: "panel-note error", role: "alert" }, errorMessage(err)));
  }
}

function renderPreview(): void {
  if (!doc) return;
  const d = doc;
  const { host } = splitUrl(d.source);
  $("preview-title").textContent = d.kind === "web" ? host : d.name;
  const pages = d.kind === "pdf" ? d.blocks.length : 0;
  $("preview-kind").textContent = KIND_LABEL[d.kind] + (pages ? ` · ${plural(pages, "page", "pages")}` : "");
  const download = $<HTMLAnchorElement>("preview-download");
  download.hidden = !d.download;
  if (d.download) { download.href = d.download; download.download = d.name; }
  const original = $<HTMLAnchorElement>("preview-original");
  const page = d.kind === "pdf" && d.focus ? d.blocks[d.focus.index].location.replace(/\D/g, "") : "";
  original.hidden = !(d.kind === "web" || d.kind === "pdf");
  original.href = d.kind === "web" ? d.source : d.source + (page ? "#page=" + page : "");
  original.textContent = d.kind === "pdf" ? (page ? `Open page ${page} in PDF viewer` : "Open in PDF viewer") : "Open page";
  previewMode.hidden = d.kind !== "markdown";
  previewMode.textContent = showSource ? "Show formatted" : "Show source text";

  const nav: [string, string][] = d.kind === "table"
    ? (d.sheets ?? []).map((s, i) => [`pv-sheet-${i}`, s.name || "Rows"])
    : d.kind === "pdf" ? d.blocks.map((b, i) => [`pv-b${i}`, b.location]) : [];
  previewNav.hidden = nav.length < 2;
  previewNav.replaceChildren(...nav.map(([id, label]) => el("option", { value: id }, label)));

  previewBody.style.setProperty("--pv-zoom", String(zoom));
  gwSheetTool(d.source, d.kind === "table" && d.source.startsWith("/api/files/") && /\.(csv|xlsx|xls)$/i.test(d.name));
  previewBody.replaceChildren(...previewContent(d));
  applyFind(false);
  const target = previewBody.querySelector<HTMLElement>(".cited");
  if (target) {
    const navId = target.closest("[data-nav]")?.id;
    if (navId) previewNav.value = navId;
    requestAnimationFrame(() => target.scrollIntoView({ block: "center" }));
  }
}

function previewContent(d: PreviewData): Node[] {
  if (d.kind === "markdown" && !showSource && d.html !== undefined) {
    const box = el("div", { class: "pv-md" });
    box.innerHTML = d.html; // rendered on the server with raw HTML disabled
    box.querySelectorAll("a").forEach((a) => { a.target = "_blank"; a.rel = "noopener noreferrer"; });
    return [box];
  }
  if (d.kind === "table" && d.sheets) {
    return d.sheets.map((sheet, si) => {
      const [head, ...rows] = sheet.rows;
      const cited = (n: number) => d.focus?.row === n && (d.focus.sheet ?? "") === sheet.name;
      const row = (r: { n: number; cells: string[] }, cell: "td" | "th") =>
        el("tr", { id: `pv-s${si}-r${r.n}`, class: cited(r.n) ? "cited" : "" },
          el("th", { scope: "row", class: "pv-rownum" }, String(r.n)), ...r.cells.map((c) => el(cell, {}, c)));
      return el("section", { class: "pv-sheet", id: `pv-sheet-${si}`, "data-nav": "" },
        ...(sheet.name ? [el("h3", {}, sheet.name)] : []),
        el("div", { class: "pv-table-scroll", tabindex: "0", role: "region", "aria-label": `${sheet.name || "Table"}, scrolls sideways` },
          el("table", { class: "pv-table" },
            ...(head ? [el("thead", {}, row(head, "th"))] : []),
            el("tbody", {}, ...rows.map((r) => row(r, "td"))))),
        ...(sheet.truncated ? [el("p", { class: "panel-note" }, `Showing the first ${sheet.rows.length} rows. Download the file to see the rest.`)] : []));
    });
  }
  return d.blocks.map((b, i) => {
    const focus = d.focus?.index === i ? d.focus : null;
    const text = el("p", { class: "pv-text" });
    const chars = Array.from(b.text); // Python offsets count code points
    let cursor = 0;
    for (const [start, end] of focus?.spans ?? []) {
      text.append(chars.slice(cursor, start).join(""), el("mark", { class: "pv-cite" }, chars.slice(start, end).join("")));
      cursor = end;
    }
    text.append(chars.slice(cursor).join(""));
    return el("section", { class: `pv-block${focus ? " cited" : ""}`, id: `pv-b${i}`, "data-nav": "" },
      ...(b.location ? [el("h3", { class: "pv-loc" }, b.location)] : []), text);
  });
}

/** Wrap matches of the find box in <mark>; `jump` scrolls to the first one. */
function applyFind(jump = true): void {
  const query = previewFind.value.trim().toLocaleLowerCase();
  matches = [];
  matchAt = 0;
  if (query) {
    const walker = document.createTreeWalker(previewBody, NodeFilter.SHOW_TEXT);
    const nodes: Text[] = [];
    while (walker.nextNode()) nodes.push(walker.currentNode as Text);
    for (const node of nodes) {
      const text = node.data, lower = text.toLocaleLowerCase();
      if (!lower.includes(query) || matches.length >= 1000) continue;
      const frag = document.createDocumentFragment();
      let at = 0, hit: number;
      while ((hit = lower.indexOf(query, at)) >= 0 && matches.length < 1000) {
        frag.append(text.slice(at, hit));
        const mark = el("mark", { class: "pv-find" }, text.slice(hit, hit + query.length));
        matches.push(mark);
        frag.append(mark);
        at = hit + query.length;
      }
      frag.append(text.slice(at));
      node.replaceWith(frag);
    }
  }
  previewCount.textContent = !query ? "" : matches.length ? `1 of ${matches.length}${matches.length >= 1000 ? "+" : ""}` : "No matches";
  if (matches.length && jump) showMatch(0);
}

function showMatch(i: number): void {
  if (!matches.length) return;
  matches[matchAt]?.classList.remove("current");
  matchAt = (i + matches.length) % matches.length;
  matches[matchAt].classList.add("current");
  matches[matchAt].scrollIntoView({ block: "center" });
  previewCount.textContent = `${matchAt + 1} of ${matches.length}`;
}

let findTimer = 0;
previewFind.addEventListener("input", () => {
  clearTimeout(findTimer);
  findTimer = window.setTimeout(() => { if (doc) { previewBody.replaceChildren(...previewContent(doc)); applyFind(); } }, 150);
});
previewFind.addEventListener("keydown", (e) => {
  if (e.key === "Enter") { e.preventDefault(); showMatch(matchAt + (e.shiftKey ? -1 : 1)); }
});
$("preview-next").addEventListener("click", () => showMatch(matchAt + 1));
$("preview-prev").addEventListener("click", () => showMatch(matchAt - 1));
previewNav.addEventListener("change", () => document.getElementById(previewNav.value)?.scrollIntoView({ block: "start" }));
previewMode.addEventListener("click", () => { showSource = !showSource; renderPreview(); });
function setZoom(next: number): void {
  zoom = Math.min(2, Math.max(0.7, Math.round(next * 10) / 10));
  previewBody.style.setProperty("--pv-zoom", String(zoom));
  $("zoom-level").textContent = Math.round(zoom * 100) + "%";
}
$("zoom-in").addEventListener("click", () => setZoom(zoom + 0.1));
$("zoom-out").addEventListener("click", () => setZoom(zoom - 0.1));

evidenceEl.addEventListener("click", (e) => {
  const btn = (e.target as Element).closest<HTMLButtonElement>("button.show-doc");
  if (btn) void openPreview(btn.dataset.source ?? "", btn.dataset.location ?? "", btn.dataset.quote ?? "");
});

// ---------- settings ----------

interface ServerSettings { reranker: "fusion" | "cross-encoder"; cache: boolean; cross_encoder_cached: boolean; groq_key_configured: boolean }
interface CacheStats { entries: number; hits: number; hit_rate: number | null }
let serverSettings: ServerSettings | null = null;

/** Answer settings the user chose in this browser; unset ones fall back to the server's settings. */
function answerSettings(): { reranker?: string; cache?: boolean } {
  const prefs = gwPrefs();
  return { ...(prefs.reranker !== "server" && { reranker: prefs.reranker }),
    ...(prefs.cache !== "server" && { cache: prefs.cache === "on" }) };
}

async function showCacheStats(): Promise<void> {
  const out = $("cache-stats");
  try {
    const stats = await api<CacheStats>("/api/cache");
    // no lookups yet means the hit rate is unknown, not zero
    const rate = stats.hit_rate === null ? "no repeats asked yet" : `${Math.round(stats.hit_rate * 100)}% of questions reused`;
    out.textContent = `${plural(stats.entries, "answer saved", "answers saved")}, ${rate}.`;
  } catch { out.textContent = "Saved answers are unavailable."; }
}

const settingsDialog = $<HTMLDialogElement>("settings");
$("settings-btn").addEventListener("click", async () => {
  const prefs = gwPrefs();
  const defaults = serverSettings ?? { reranker: "fusion", cache: true };
  const shown: Record<string, string> = { ...prefs,
    reranker: prefs.reranker === "server" ? defaults.reranker : prefs.reranker,
    cache: prefs.cache === "server" ? (defaults.cache ? "on" : "off") : prefs.cache };
  settingsDialog.querySelectorAll<HTMLInputElement>("input[type=radio]").forEach((input) => {
    input.checked = shown[input.name] === input.value;
  });
  settingsDialog.showModal();
  await showCacheStats();
});
$("clear-cache").addEventListener("click", async () => {
  try { await api("/api/cache", { method: "DELETE" }); } catch { /* the stats line reports it */ }
  await showCacheStats();
});
void api<ServerSettings>("/api/settings").then((settings) => {
  serverSettings = settings;
  if (!settings.cross_encoder_cached) {
    $("reranker-note").textContent += " The model is not downloaded yet: the first question with it downloads about 90 MB.";
  }
  const keyNote = $("key-note");
  keyNote.hidden = settings.groq_key_configured;
}).catch(() => { /* settings keep their defaults */ });
settingsDialog.addEventListener("change", (e) => {
  const input = e.target as HTMLInputElement;
  if (input.type === "radio") gwSavePrefs({ ...gwPrefs(), [input.name]: input.value } as GwPrefs);
});

$("export-btn").onclick = () => exportDialog.showModal();

function report(answer: AskResult): HTMLElement {
  const article = el("article", {}, el("h1", {}, answer.question), el("h2", {}, "Summary"),
    el("p", {}, answer.summary));
  const warning = summaryWarning(answer.summary_unquoted_numbers);
  if (warning) article.append(el("p", {}, warning));
  for (const finding of answer.findings) {
    article.append(el("h2", {}, finding.status.toUpperCase() + " · " + finding.point));
    for (const st of finding.statements) {
      article.append(el("p", {}, `[${st.source}] ${st.location ? st.location + " · " : ""}${st.says}`),
        el("blockquote", {}, `${st.verified ? "Verified" : "Unverified"} · “${st.quote}”`));
    }
  }
  article.append(el("h2", {}, "Sources"));
  answer.sources.forEach((src, i) => article.append(el("p", {},
    `[${i+1}] ${isUpload(src) ? splitUrl(src).host : src}`)));
  return article;
}
$("markdown").onclick = () => {
  if (!result) return;
  const prefix: Record<string,string> = { H1: "# ", H2: "## ", BLOCKQUOTE: "> " };
  const text = Array.from(report(result).children, n =>
    (prefix[n.tagName] ?? "") + (n.textContent ?? "").replaceAll("<", "&lt;")).join("\n\n");
  const url = URL.createObjectURL(new Blob([text], { type: "text/markdown;charset=utf-8" }));
  el("a", { href: url, download: `groundwork-${result.id}.md` }).click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  exportDialog.close();
};
$("print").onclick = () => {
  if (!result) return;
  $("print-report").replaceChildren(report(result));
  exportDialog.close();
  window.print();
};
