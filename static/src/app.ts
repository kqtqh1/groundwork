// Source for static/app.js. Edit this file, then run `npm run build`.

type FindingStatus = "agreed" | "conflict" | "single";

interface Statement {
  source: number;
  passage_id: string;
  quote: string;
  says: string;
  verified: boolean;
}

interface Finding {
  point: string;
  status: FindingStatus;
  statements: Statement[];
}

interface AskResult {
  question: string;
  summary_html: string;
  findings: Finding[];
  sources: string[];
  seconds: number;
}

interface StatusResponse {
  ready: boolean;
  sources: string[];
}

/** One line of the /api/process or /api/ask newline-delimited JSON stream. */
interface StreamMessage {
  step?: string;
  error?: string;
  done?: boolean;
  sources?: string[];
  failed?: string[];
  result?: AskResult;
}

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

function splitUrl(src: string): { host: string; path: string } {
  try {
    const u = new URL(src);
    const path = decodeURIComponent(u.pathname + u.search).replace(/\/$/, "");
    return { host: u.hostname.replace(/^www\./, ""), path };
  } catch { return { host: src, path: "" }; }
}

/** Column label for a source: its host, or its page name when every source shares that host. */
function shortLabel(src: string, all: string[]): string {
  const { host, path } = splitUrl(src);
  if (new Set(all.map((u) => splitUrl(u).host)).size > 1) return host;
  return (path.split("/").filter(Boolean).pop() ?? host).replace(/[_-]+/g, " ");
}

function errorMessage(err: unknown): string { return err instanceof Error ? err.message : String(err); }

const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const narrow = matchMedia("(max-width: 1179px)");

/** Run a DOM change as a view transition where supported, so layout changes morph instead of jumping. */
function transition(change: () => void): void {
  const doc = document as Document & { startViewTransition?: (cb: () => void) => unknown };
  if (doc.startViewTransition && !reducedMotion.matches) doc.startViewTransition(change);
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

/** Reads a newline-delimited JSON response, one message at a time. */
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
      if (line) yield JSON.parse(line) as StreamMessage;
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

// ---------- state ----------

const MAX_SOURCES = 10;
// shortcut: example pages are fixed Wikipedia articles; swap for any two pages on one topic.
const EXAMPLE = {
  urls: ["https://en.wikipedia.org/wiki/Intermittent_fasting", "https://en.wikipedia.org/wiki/Calorie_restriction"],
  question: "Does intermittent fasting work better for weight loss than ordinary calorie restriction?",
};

let draft: string[] = [];      // sources the next analysis will use
let indexed: string[] = [];    // sources the server has indexed
let running = false;
let result: AskResult | null = null;
let lastQuestion = "";
let failedUrls: string[] = []; // pages the last indexing run couldn't load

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
  if (reducedMotion.matches || !items.length) { finish(); return; }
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
      el("span", { class: "chip-text", title: url }, el("span", { class: "host" }, host), el("span", { class: "path" }, path)),
      removeButton(url, i + 1));
    return li;
  }));
  sourceCountEl.textContent = draft.length ? String(draft.length) : "";

  sourceListEl.replaceChildren(...draft.map((url, i) => sourceItem(url, i + 1, added.includes(url))));
  if (!draft.length) sourceListEl.append(el("li", { class: "panel-note" }, "No sources. Add a page URL below."));

  const skipped = failedUrls.filter((u) => draft.includes(u)).length;
  setStatus(sourcesNote,
    running ? "" :
    needsIndex() && indexed.length ? "Sources changed. The next analysis re-reads every page." :
    skipped ? `${plural(skipped, "page", "pages")} couldn’t be loaded and ${skipped === 1 ? "was" : "were"} left out. Remove ${skipped === 1 ? "it" : "them"}, or check the address opens in a browser.` : "",
    skipped > 0 && !needsIndex());
  field.setSources(draft.length);
}

function sourceItem(url: string, n: number, isNew: boolean): HTMLLIElement {
  const { host, path } = splitUrl(url);
  let state = indexed.includes(url) ? "Indexed" : "Not read yet";
  if (running && !indexed.includes(url)) state = "Reading…";
  else if (!running && failedUrls.includes(url)) state = "Couldn’t load";
  if (result && indexed.includes(url)) {
    const sts = result.findings.flatMap((f) => f.statements).filter((s) => result!.sources[s.source - 1] === url);
    const verified = sts.filter((s) => s.verified).length;
    state = sts.length ? `${plural(sts.length, "quote", "quotes")} · ${verified} verified` : "Not cited in this answer";
  }
  const li = el("li", { class: `source${isNew ? " is-new" : ""}`, "data-url": url, "data-src": String(n) },
    el("span", { class: "num" }, String(n)),
    el("div", { class: "source-text" },
      el("a", { href: url, target: "_blank", rel: "noopener noreferrer", class: "source-link" },
        el("span", { class: "host" }, host), icon("i-out", "out")),
      el("span", { class: "path", title: url }, path || "/"),
      el("span", { class: "source-state" }, state)),
    removeButton(url, n));
  li.addEventListener("pointerenter", () => field.setFocus(n));
  li.addEventListener("pointerleave", () => field.setFocus(null));
  return li;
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
  questionEl.value = "";
  setStatus(composerStatus, indexed.length ? `${plural(indexed.length, "page is", "pages are")} still indexed. Add or remove pages, or ask a new question.` : "");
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
  { id: "retrieve", label: "Retrieve pages" },
  { id: "extract", label: "Extract content" },
  { id: "index", label: "Index passages" },
  { id: "search", label: "Find passages for the question" },
  { id: "compare", label: "Compare sources and draft the answer" },
  { id: "verify", label: "Verify quotations" },
] as const;
type StageId = typeof STAGES[number]["id"];

// rag.process_urls yields these messages; map each to the stage it belongs to
function processStage(step: string): { id: StageId; detail: string } {
  if (/^Loading/i.test(step)) return { id: "retrieve", detail: "Downloading each page" };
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
      el("p", { class: "dateline" }, `Analyzing ${plural(n, "source", "sources")} · `, clock),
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
  if (!stageList) return;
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
  const retry = el("button", { type: "button", class: "btn btn-glass btn-sm" }, icon("i-retry"), "Try again");
  retry.addEventListener("click", () => analyze(lastQuestion));
  answerEl.querySelector(".progress")?.append(el("div", { class: "fail", role: "alert" }, el("p", {}, message), retry));
  delete answerEl.dataset.stage;
}

/** Indexing failed because no page could be loaded. */
class LoadError extends Error {}

async function processSources(urls: string[]): Promise<void> {
  setStage("retrieve", "Preparing the index");
  indexed = [];
  failedUrls = [];
  const res = await fetch("/api/process", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ urls }) });
  for await (const msg of readStream(res)) {
    if (msg.error) { failedUrls = msg.failed ?? urls; throw new LoadError(msg.error); }
    if (msg.step) { const s = processStage(msg.step); setStage(s.id, s.detail); }
    if (msg.done) { indexed = msg.sources ?? urls; failedUrls = msg.failed ?? []; return; }
  }
  throw new Error("Processing stopped before it finished. Try again.");
}

async function askQuestion(question: string): Promise<AskResult> {
  const res = await fetch("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question }) });
  for await (const msg of readStream(res)) {
    if (msg.error) throw new Error(msg.error);
    if (msg.step && ASK_STAGE[msg.step]) setStage(ASK_STAGE[msg.step].id, ASK_STAGE[msg.step].detail);
    if (msg.result) return msg.result;
  }
  throw new Error("The comparison stopped before it finished. Try again.");
}

function setRunning(on: boolean): void {
  running = on;
  [analyzeBtn, askBtn, addBtn].forEach((b) => { b.disabled = on; b.toggleAttribute("aria-busy", on); });
  askBtn.textContent = on ? "Analyzing…" : "Analyze sources";
  navStatus.textContent = on ? "Analyzing" : indexed.length ? plural(indexed.length, "source indexed", "sources indexed") : "";
  body.classList.toggle("is-running", on);
  field.setMode(on ? "working" : "idle");
  renderSources();
}

async function analyze(question: string): Promise<void> {
  if (running) return;
  lastQuestion = question;
  askInput.value = question;
  const fromHome = body.dataset.view === "home";
  result = null;
  setRunning(true);
  renderProgress(question, draft.length);
  if (fromHome) setView("workspace");
  setPanel("answer");

  try {
    if (needsIndex()) await processSources([...draft]);
    else skipIndexStages();
    renderSources();
    const res = await askQuestion(question);
    clearInterval(timer);
    result = res;
    setRunning(false);
    transition(() => renderAnswer(res));
    answerEl.focus({ preventScroll: true });
  } catch (err) {
    // a failed load means the pages never arrived, whichever stage the last progress message named
    const loadFailed = err instanceof LoadError;
    setRunning(false);
    failProgress(errorMessage(err), loadFailed ? "retrieve" : undefined);
  }
}

composer.addEventListener("submit", (e) => {
  e.preventDefault();
  if (urlInput.value.trim()) { if (addUrls(urlInput.value, composerStatus)) urlInput.value = ""; else return urlInput.focus(); }
  const question = questionEl.value.trim();
  if (!draft.length) { setStatus(composerStatus, "Add at least one page URL.", true); urlInput.focus(); return; }
  if (!question) { setStatus(composerStatus, "Type the question you want the pages compared on.", true); questionEl.focus(); return; }
  setStatus(composerStatus, "");
  analyze(question);
});

askForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const question = askInput.value.trim();
  if (!question) { askInput.focus(); return; }
  if (!draft.length) { setStatus(sourcesNote, "Add at least one page URL first.", true); setPanel("sources"); sideUrl.focus(); return; }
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

function renderAnswer({ question, summary_html, findings, sources, seconds }: AskResult): void {
  const n = sources.length;
  const count = (s: FindingStatus) => findings.filter((f) => f.status === s).length;

  const answer = el("div", { class: "short-answer" });
  answer.innerHTML = summary_html; // server renders markdown with raw HTML disabled
  answer.querySelectorAll("a").forEach((a) => { a.target = "_blank"; a.rel = "noopener noreferrer"; });

  const dateline = el("p", { class: "dateline" },
    `${plural(n, "source", "sources")} · ${plural(findings.length, "point", "points")} · ${plural(count("conflict"), "conflict", "conflicts")} · ${seconds.toFixed(1)} s`);

  const out: Node[] = [el("header", { class: "answer-head" }, el("h2", { class: "question" }, question), dateline),
    el("section", { class: "block", "aria-labelledby": "h-short" }, el("h3", { id: "h-short" }, "Short answer"), answer)];

  if (n === 1) out.push(el("p", { class: "notice" }, "Only one page had passages on this question, so there is nothing to compare. Add pages that cover it to see where they agree and disagree."));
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
  return n ? el("span", { class: "unverified-count" }, plural(n, "quote not found in its page", "quotes not found in their pages")) : null;
}

function agreedCard(f: Finding, fi: number): HTMLElement {
  const by = statementsBySource(f, fi);
  const note = unverifiedNote(f);
  return el("article", { class: "finding", id: `finding-${fi}`, tabindex: "-1" },
    el("h4", {}, f.point),
    el("p", { class: "agree-by" }, `${plural(by.size, "source agrees", "sources agree")}`, ...(note ? [" · ", note] : [])),
    el("ul", { class: "says-list" }, ...[...by.values()].flat().map(({ st, si }) =>
      el("li", { "data-ref": `${fi}-${si}` }, cite(fi, si, st), el("span", {}, st.says)))));
}

function conflictCard(f: Finding, fi: number): HTMLElement {
  const by = statementsBySource(f, fi);
  const note = unverifiedNote(f);
  return el("article", { class: "finding conflict", id: `finding-${fi}`, tabindex: "-1" },
    el("h4", {}, f.point),
    ...(note ? [el("p", { class: "agree-by" }, note)] : []),
    el("div", { class: "versus", style: `--cols:${Math.min(by.size, 3)}` }, ...[...by.entries()].map(([src, items]) =>
      el("div", { class: "side", "data-src": String(src) },
        el("p", { class: "side-head" }, el("span", { class: "num" }, String(src)), shortLabel(result?.sources[src - 1] ?? "", result?.sources ?? [])),
        ...items.map(({ st, si }) => el("div", { class: "side-statement", "data-ref": `${fi}-${si}` },
          el("p", { class: "says" }, st.says),
          el("blockquote", { class: st.verified ? "" : "unverified" }, `“${st.quote}”`),
          ...(st.verified ? [] : [el("p", { class: "flag" }, "Not found in the page")]),
          cite(fi, si, st)))))));
}

function singleCard(f: Finding, fi: number): HTMLElement {
  const [{ st, si }] = [...statementsBySource(f, fi).values()].flat();
  return el("article", { class: "finding single", id: `finding-${fi}`, tabindex: "-1" },
    el("h4", {}, f.point),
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
              st.verified ? "Found word for word in the page" : "Not found in the page. The model may have paraphrased it.",
              el("span", { class: "pid" }, st.passage_id)))))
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
  highlight(ref, target.dataset.src ?? null);
  target.classList.remove("flash"); void target.offsetWidth; target.classList.add("flash");
  requestAnimationFrame(() => {
    target.scrollIntoView({ behavior: reducedMotion.matches ? "auto" : "smooth", block: "center" });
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
    if (reducedMotion.matches || document.hidden) draw(true);
    else raf = requestAnimationFrame(loop);
  }

  addEventListener("resize", resize);
  document.addEventListener("visibilitychange", kick);
  reducedMotion.addEventListener("change", kick);
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { readInk(); kick(); });
  readInk();
  resize();

  return {
    setSources(n: number) { sources = n; targets(); if (reducedMotion.matches) draw(true); },
    setMode(m: "idle" | "working") { mode = m; if (reducedMotion.matches) draw(true); },
    setLayout(l: "home" | "workspace") { layout = l; targets(); if (reducedMotion.matches) draw(true); },
    setFocus(n: number | null) { focus = n; if (reducedMotion.matches) draw(true); },
  };
})();

// ---------- start ----------

// shortcut: only Chromium renders url() filters inside backdrop-filter; others keep the blur-only lens band.
if ((navigator as Navigator & { userAgentData?: { brands: { brand: string }[] } }).userAgentData?.brands.some((b) => b.brand === "Chromium")) {
  document.documentElement.classList.add("has-lens");
}

renderSources();
// Restore state after a page reload
fetch("/api/status").then((r) => r.json() as Promise<StatusResponse>).then(({ sources }) => {
  if (!sources.length) return;
  indexed = [...sources];
  draft = [...sources];
  renderSources(sources);
  navStatus.textContent = plural(indexed.length, "source indexed", "sources indexed");
  setStatus(composerStatus, `${plural(sources.length, "page from your last session is", "pages from your last session are")} still indexed. Ask a question, or change the pages.`);
}).catch(() => { /* server not ready; keep the empty state */ });
