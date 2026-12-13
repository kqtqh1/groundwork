export {};

interface Row {
  question: string;
  expected: string;
  evidence: [string, string][];
  dense: (number | null)[];
  hybrid: (number | null)[];
  dense_ms: number;
  hybrid_ms: number;
  predicted: string;
  correct: boolean;
  verified: number;
  quotes: number;
  generation_ms: number;
  tokens: number | null;
  summary: string;
}
interface Report { time?: string; generated?: boolean; rows: Row[] }

const run = document.querySelector<HTMLButtonElement>("#run")!;
const generate = document.querySelector<HTMLInputElement>("#generate")!;
const message = document.querySelector("#message")!;
const metrics = document.querySelector("#metrics")!;
const cases = document.querySelector("#cases")!;

function node(tag: string, text = "", className = "") {
  const el = document.createElement(tag);
  el.textContent = text;
  el.className = className;
  return el;
}

function metric(name: string, hits: number, total: number, note: string) {
  const block = node("div", name, "metric");
  const rate = total ? (100 * hits / total).toFixed(1) + "%" : "—";
  const track = node("div", "", "track");
  const fill = node("span");
  fill.style.width = total ? rate : "0";
  track.append(fill);
  block.append(node("strong", rate), track, node("p", hits + " / " + total + " · " + note));
  metrics.append(block);
}

function render({rows, time, generated}: Report) {
  message.textContent = time ? "Last run · " + new Date(time).toLocaleString() :
    "Ready to test " + rows.length + " questions. The local run uses no Groq requests.";
  metrics.replaceChildren();
  const sum = (value: (row: Row) => number) => rows.reduce((n, row) => n + value(row), 0);
  if (time) {
    const total = sum(r => r.evidence.length);
    for (const mode of ["dense", "hybrid"] as const) {
      const ranks = rows.flatMap(r => r[mode]).filter(rank => rank !== null);
      const mrr = ranks.reduce((s, rank) => s + 1 / rank, 0) / total;
      const ms = sum(r => r[mode === "dense" ? "dense_ms" : "hybrid_ms"]) / rows.length;
      metric((mode === "dense" ? "Vector" : "Hybrid") + " recall@3", ranks.length, total,
        "MRR " + mrr.toFixed(2) + " · " + ms.toFixed(1) + " ms avg");
    }
    if (generated) {
      if (rows.every(r => r.tokens !== null))
        message.textContent += " · " + sum(r => r.tokens ?? 0).toLocaleString() + " tokens";
      metric("Verified quotes", sum(r => r.verified), sum(r => r.quotes), "Exact matches");
      metric("Supported labels", sum(r => Number(r.correct)), rows.length,
        (sum(r => r.generation_ms) / rows.length / 1000).toFixed(1) + " s avg generation");
    }
  }
  const headings = node("div", "", "columns");
  for (const label of ["Question", "Vector", "Hybrid", generated ? "Observed label" : "Expected label"])
    headings.append(node("span", label));
  cases.replaceChildren(headings);
  for (const row of rows) {
    const details = node("details");
    const title = node("summary");
    title.append(node("span", row.question));
    for (const mode of ["dense", "hybrid"] as const)
      title.append(node("span", time ? row[mode].filter(rank => rank !== null).length + " / " + row.evidence.length : "—"));
    title.append(node("span", generated ? row.predicted + (row.correct ? " ✓" : " ✕") : row.expected));
    details.append(title);
    row.evidence.forEach(([source, text], i) => {
      const ranks = time ? ` · Vector ${row.dense[i] ?? "miss"} · Hybrid ${row.hybrid[i] ?? "miss"}` : "";
      details.append(node("p", source + ranks + " · " + text));
    });
    if (generated) details.append(node("p", "Expected label · " + row.expected));
    if (generated) details.append(node("p", row.summary), node("p", row.verified + " of " + row.quotes + " quotes verified"));
    cases.append(details);
  }
}

async function load(start: boolean) {
  run.disabled = generate.disabled = true;
  run.setAttribute("aria-busy", "true");
  const started = performance.now();
  function updateLabel() {
    const seconds = Math.floor((performance.now() - started) / 1000);
    run.textContent = start ? `Running… ${seconds}s` : "Loading…";
  }
  updateLabel();
  const timer = start ? window.setInterval(updateLabel, 1000) : undefined;
  message.textContent = start ? "Running benchmark… The first run may need to download the embedding model." : "Loading tests…";
  try {
    const response = await fetch("/api/evaluation?generate=" + generate.checked, {method: start ? "POST" : "GET"});
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail);
    render(data);
  } catch (error) {
    message.textContent = error instanceof Error ? error.message : "Could not load results.";
  } finally {
    window.clearInterval(timer);
    run.textContent = "Run benchmark";
    run.disabled = generate.disabled = false;
    run.removeAttribute("aria-busy");
  }
}
run.addEventListener("click", () => {
  if (!run.disabled) load(true);
});
load(false);
