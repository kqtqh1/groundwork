const $ = (id) => document.getElementById(id);
function el(tag, attrs = {}, ...kids) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs))
        node.setAttribute(k, v);
    node.append(...kids);
    return node;
}
async function api(url, init) {
    const res = await fetch(url, init);
    if (!res.ok) {
        let detail = `The server returned an error (${res.status}).`;
        try {
            const body = await res.json();
            if (typeof body.detail === "string")
                detail = body.detail;
        }
        catch { /* not JSON */ }
        throw new Error(detail);
    }
    return (res.status === 204 ? undefined : await res.json());
}
const NA = "Not measured";
const pct = (v) => v == null ? NA : `${Math.round(v * 100)}%`;
const num = (v, digits = 2) => v == null ? NA : v.toFixed(digits);
const ms = (v) => v == null ? NA : `${v.toFixed(v < 10 ? 1 : 0)} ms`;
const when = (s) => s ? new Date(s.includes("T") ? s : s.replace(" ", "T") + "Z").toLocaleString() : "";
const secs = (v) => v < 90 ? `${Math.round(v)} s` : `${Math.floor(v / 60)} min ${Math.round(v % 60)} s`;
const runBtn = $("run");
const message = $("message");
let report = null;
let history = [];
const picked = new Set();
const METRICS = [
    ["recall", "Recall@3", "Expected passages found in each source's top three"],
    ["precision", "Precision@3", "Retrieved passages that were expected"],
    ["rr", "MRR", "1 ÷ rank of the best expected passage"],
    ["ndcg", "NDCG@3", "Rank-weighted gain, binary relevance"],
    ["hit", "Hit rate", "Questions with any expected passage retrieved"],
];
/** The completed run before this one with the same model, split and dataset version, for regression indicators. */
function baseline(r) {
    const at = history.findIndex((h) => h.id === r.id);
    return history.slice(at + 1).find((h) => h.status === "done" && h.split === r.split && h.embedding_model === r.config.embedding_model
        && h.dataset_version === r.config.dataset_version);
}
function delta(now, before, lowerIsBetter = false) {
    if (now == null || before == null)
        return "";
    const d = now - before;
    // scores move in whole points; latency jitters, so it needs at least 5% and 1 ms to count
    if (lowerIsBetter ? Math.abs(d) < Math.max(1, 0.05 * before) : Math.abs(d) < 0.005)
        return el("span", { class: "delta" }, "no change");
    const better = lowerIsBetter ? d < 0 : d > 0;
    const text = lowerIsBetter ? `${d > 0 ? "+" : ""}${d.toFixed(1)} ms` : `${d > 0 ? "+" : ""}${Math.round(d * 100)} pts`;
    return el("span", { class: `delta ${better ? "up" : "down"}`, title: "Change from the previous comparable run" }, `${better ? "▲" : "▼"} ${text}${better ? "" : " regression"}`);
}
function renderScores() {
    const metrics = $("metrics"), answers = $("answer-metrics");
    if (!report?.summary) {
        metrics.replaceChildren(el("p", { class: "empty" }, "No completed run yet. Run the benchmark to measure retrieval locally; no API key is needed."));
        answers.replaceChildren();
        $("run-label").textContent = "";
        return;
    }
    const r = report, base = baseline(r), summary = report.summary;
    $("run-label").textContent = `· ${r.name ?? "Latest run"} · ${when(r.time)} · ${r.config.embedding_model} · ${r.split ?? "all"} split`;
    metrics.replaceChildren(...METRICS.map(([key, label, help]) => el("div", { class: "metric" }, el("span", { class: "metric-label", title: help }, label), el("strong", {}, pct(r.summary.hybrid[key])), el("span", { class: "metric-sub" }, `Hybrid · dense ${pct(r.summary.dense[key])}${r.summary.rerank ? ` · cross-encoder ${pct(r.summary.rerank[key])}` : ""} `, delta(r.summary.hybrid[key], base?.summary?.hybrid[key])), el("div", { class: "track", "aria-hidden": "true" }, el("span", { style: `width:${(r.summary.hybrid[key] ?? 0) * 100}%` })))), el("div", { class: "metric" }, el("span", { class: "metric-label" }, "Retrieval latency"), el("strong", {}, ms(summary.hybrid.latency_ms.median)), el("span", { class: "metric-sub" }, `Hybrid median · p95 ${ms(summary.hybrid.latency_ms.p95)} · dense median ${ms(summary.dense.latency_ms.median)} `, delta(summary.hybrid.latency_ms.median, base?.summary?.hybrid.latency_ms.median, true))), el("p", { class: "metric-foot" }, `${summary.hybrid.scored} of ${summary.hybrid.cases} questions have expected evidence and are scored; the others have none and are excluded from retrieval averages.`));
    const a = r.answers;
    answers.replaceChildren(...[
        ["Quote verification", pct(a?.verified_rate)], ["Label accuracy", pct(a?.classification_accuracy)],
        ["Contradiction accuracy", pct(a?.contradiction_accuracy)], ["Abstention accuracy", pct(a?.abstention_accuracy)],
        ["Generation time", ms(a?.generation_ms)], ["Tokens", a?.tokens == null ? NA : a.tokens.toLocaleString()],
        ["Estimated cost", r.usage?.cost_usd != null ? `$${r.usage.cost_usd.toFixed(4)}` : NA],
        ["Faithfulness (LLM-judged)", NA], ["Answer relevance (LLM-judged)", NA],
    ].map(([label, value]) => el("div", { class: `metric small${value === NA ? " na" : ""}` }, el("span", { class: "metric-label" }, label), el("strong", {}, value))));
    if (!a)
        answers.prepend(el("p", { class: "metric-foot" }, "Answer metrics need generated answers. Select “Include Groq answers” to measure them."));
    else if (r.usage?.cost_note)
        answers.append(el("p", { class: "metric-foot" }, r.usage.cost_note));
}
function table(head, rows) {
    return el("div", { class: "table-scroll", tabindex: "0", role: "region", "aria-label": head[0] }, el("table", { class: "data" }, el("thead", {}, el("tr", {}, ...head.map((h) => el("th", { scope: "col" }, h)))), el("tbody", {}, ...rows.map((cells) => el("tr", {}, ...cells.map((c, i) => i ? el("td", {}, c) : el("th", { scope: "row" }, c)))))));
}
function renderBreakdown() {
    const box = $("breakdown");
    if (!report?.by_category) {
        box.replaceChildren(el("p", { class: "empty" }, "Appears after a run."));
        return;
    }
    const group = (title, data) => [el("h3", {}, title),
        table([title, "Questions", "Hybrid recall", "Dense recall", "Hybrid MRR", "Hybrid median latency"], Object.entries(data.hybrid).map(([name, s]) => [name, String(s.cases), pct(s.recall), pct(data.dense[name]?.recall), num(s.rr), ms(s.latency_ms.median)]))];
    const r = report;
    // six equal-width bins from zero to the slowest question, so the chart fits whatever the hardware measures
    const times = (m) => r.rows.map((row) => row[`${m}_ms`]).filter((v) => v != null);
    const top = Math.max(1, ...times("dense"), ...times("hybrid"));
    const width = top / 6;
    const histogram = (mode) => Array.from({ length: 6 }, (_, i) => times(mode).filter((t) => Math.min(5, Math.floor(t / width)) === i).length);
    const max = Math.max(1, ...histogram("dense"), ...histogram("hybrid"));
    const latency = el("div", { class: "histogram", role: "img", "aria-label": "Retrieval latency distribution per question" }, ...histogram("dense").map((_, i) => el("div", { class: "bin" }, el("div", { class: "bars" }, ...["dense", "hybrid"].map((m) => el("span", { class: `bar ${m}`, style: `height:${(histogram(m)[i] / max) * 100}%`, title: `${m}: ${histogram(m)[i]} questions` }))), el("span", { class: "bin-label" }, `${Math.round(i * width)}–${Math.round((i + 1) * width)} ms`))));
    box.replaceChildren(...group("Category", r.by_category), ...group("Language", r.by_language), ...group("Split", r.by_split), el("h3", {}, "Latency distribution"), el("p", { class: "legend" }, el("span", { class: "key dense" }), "Dense ", el("span", { class: "key hybrid" }), "Hybrid"), latency);
}
function failed(row) {
    return (row.hybrid?.recall != null && row.hybrid.recall < 1) || row.answer?.classification_correct === false || row.answer?.abstention_correct === false;
}
function renderCases() {
    const box = $("cases");
    if (!report)
        return;
    const r = report;
    const only = $("failed-only").checked;
    const rows = r.rows.filter((row) => !only || failed(row));
    box.replaceChildren(el("div", { class: "columns", "aria-hidden": "true" }, el("span", {}, "Question"), el("span", {}, "Dense"), el("span", {}, "Hybrid"), el("span", {}, "Answer")), ...(rows.length ? rows.map((row) => {
        const passage = (pid) => el("li", { class: row.expected_evidence.includes(pid) ? "expected" : "" }, el("code", {}, pid), " ", r.passages[pid] ?? "");
        const ranked = (mode) => el("div", {}, el("h4", {}, { dense: "Dense results", hybrid: "Hybrid results", rerank: "Cross-encoder results" }[mode]), ...Object.entries(row[`${mode}_ranked`] ?? {}).map(([src, ids]) => el("div", {}, el("p", { class: "src" }, src), el("ol", {}, ...ids.map(passage)))));
        return el("details", {}, el("summary", {}, el("span", {}, el("span", { class: `tag ${row.language}` }, row.language.toUpperCase()), " ", row.question), ...["dense", "hybrid"].map((m) => el("span", {}, row.answerable || row.expected_evidence.length ? pct(row[m]?.recall) : "n/a")), el("span", { class: failed(row) ? "bad" : "" }, row.answer ? row.answer.predicted : row.answerable ? "—" : "unanswerable")), el("div", { class: "case-body" }, el("p", {}, `${row.id} · ${row.category} · ${row.scenario} · ${row.difficulty} · ${row.split} split · expected ${row.expected_classification}`), el("p", {}, el("strong", {}, "Expected answer: "), row.expected_answer), ...(row.summary ? [el("p", {}, el("strong", {}, "Generated summary: "), row.summary)] : []), el("h4", {}, "Expected evidence"), row.expected_evidence.length ? el("ul", {}, ...row.expected_evidence.map(passage)) : el("p", {}, "None: the sources can't answer this question."), ...(row.dense_ranked ? [el("div", { class: "ranked" }, ranked("dense"), ranked("hybrid"), ...(row.rerank_ranked ? [ranked("rerank")] : []))] : [])));
    }) : [el("p", { class: "empty" }, "No questions to show.")]));
}
function renderHistory() {
    const models = [...new Set(history.map((h) => h.embedding_model).filter(Boolean))];
    const filter = $("filter-model");
    const keep = filter.value;
    filter.replaceChildren(el("option", { value: "" }, "All"), ...models.map((m) => el("option", { value: m }, m)));
    filter.value = models.includes(keep) ? keep : "";
    for (const id of [...picked])
        if (!history.some((h) => h.id === id))
            picked.delete(id);
    $("compare-runs").disabled = picked.size !== 2;
    if (!history.length) {
        $("history").replaceChildren(el("p", { class: "empty" }, "No runs yet."));
        $("trend").replaceChildren();
        return;
    }
    $("history").replaceChildren(table(["Run", "Date", "Status", "Model", "Dataset", "Split", "Hybrid recall", "MRR", "Time", "Actions"], history.map((h) => {
        const check = el("input", { type: "checkbox", "aria-label": `Select ${h.name} for comparison` });
        check.checked = picked.has(h.id);
        check.disabled = h.status !== "done";
        check.addEventListener("change", () => {
            if (check.checked && picked.size >= 2) {
                check.checked = false;
                return;
            }
            if (check.checked)
                picked.add(h.id);
            else
                picked.delete(h.id);
            $("compare-runs").disabled = picked.size !== 2;
        });
        const action = (label, run) => { const b = el("button", { type: "button", class: "link-btn" }, label); b.addEventListener("click", run); return b; };
        const actions = el("span", { class: "row-actions" }, ...(h.status === "done" ? [action("View", () => void show(h.id)),
            el("a", { class: "link-btn", href: `/api/evaluation/runs/${h.id}/export?format=csv` }, "CSV"),
            el("a", { class: "link-btn", href: `/api/evaluation/runs/${h.id}/export?format=json` }, "JSON")] : []), action("Rename", () => {
            const name = prompt("Run name", h.name);
            if (name?.trim())
                void api(`/api/evaluation/runs/${h.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name }) })
                    .then(refresh).catch((e) => say(String(e.message), true));
        }), action("Delete", () => {
            if (confirm(`Delete the run “${h.name}”? This can’t be undone.`))
                void api(`/api/evaluation/runs/${h.id}`, { method: "DELETE" })
                    .then(async () => { if (report?.id === h.id)
                    report = null; await refresh(); }).catch((e) => say(String(e.message), true));
        }));
        return [el("span", {}, check, " ", h.name), when(h.created), h.status + (h.error ? ` (${h.error})` : ""), h.embedding_model ?? "", h.dataset_version ?? "", h.split ?? "",
            pct(h.summary?.hybrid.recall), num(h.summary?.hybrid.rr), h.duration_s != null ? secs(h.duration_s) : "", actions];
    })));
    renderTrend();
    renderModels();
}
/** Latest completed run of each embedding model on the shown run's dataset version and split. */
function renderModels() {
    const box = $("models");
    const latest = new Map();
    for (const h of history) {
        if (h.status === "done" && h.embedding_model && h.summary && h.dataset_version === report?.config?.dataset_version
            && h.split === (report?.split ?? "all") && !latest.has(h.embedding_model))
            latest.set(h.embedding_model, h);
    }
    if (latest.size < 2) {
        box.replaceChildren(el("p", { class: "empty" }, "Compare embedding models by running “uv run python compare_models.py”. Results for two or more models on the same dataset and split appear here."));
        return;
    }
    const bar = (v) => el("span", { class: "cell-bar" }, pct(v), el("span", { class: "track", "aria-hidden": "true" }, el("span", { style: `width:${(v ?? 0) * 100}%` })));
    const runs = [...latest.values()].sort((a, b) => (b.summary.hybrid.rr ?? -1) - (a.summary.hybrid.rr ?? -1));
    box.replaceChildren(table(["Model (hybrid)", "Recall@3", "MRR", "NDCG@3", "Filipino recall", "Median latency", "Load", "Index", "Peak memory"], runs.map((r) => [r.embedding_model, bar(r.summary.hybrid.recall), bar(r.summary.hybrid.rr), bar(r.summary.hybrid.ndcg),
        pct(r.by_language?.hybrid?.fil?.recall), ms(r.summary.hybrid.latency_ms.median),
        r.resources ? secs(r.resources.load_s) : NA, r.resources ? secs(r.resources.index_s) : NA,
        r.resources?.peak_rss_mb != null ? `${r.resources.peak_rss_mb.toLocaleString()} MB` : NA])), el("p", { class: "metric-foot" }, `Dataset ${report.config.dataset_version}, ${report.split ?? "all"} split, latest completed run per model. Pick models on the dev split; keep the test split for final reporting.`));
}
function renderTrend() {
    // runs without a measured value are left out, never plotted as zero
    // only runs comparable with the one shown: scores from another dataset version or model are not a trend
    const done = history.filter((h) => h.status === "done" && h.summary?.hybrid.recall != null && h.summary.hybrid.rr != null
        && (!report?.config || (h.dataset_version === report.config.dataset_version && h.embedding_model === report.config.embedding_model
            && h.split === (report.split ?? "all")))).reverse();
    const box = $("trend");
    if (done.length < 2) {
        box.replaceChildren(el("p", { class: "empty" }, "The trend chart appears after two completed runs with the same dataset and model."));
        return;
    }
    const w = 640, h = 140, pad = 24;
    const x = (i) => pad + (i * (w - 2 * pad)) / (done.length - 1);
    const y = (v) => h - pad - v * (h - 2 * pad);
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", `Hybrid recall and MRR across ${done.length} completed runs`);
    for (const [key, cls] of [["recall", "line-recall"], ["rr", "line-mrr"]]) {
        const path = document.createElementNS(ns, "polyline");
        path.setAttribute("points", done.map((r, i) => `${x(i)},${y(r.summary.hybrid[key] ?? 0)}`).join(" "));
        path.setAttribute("class", cls);
        svg.append(path);
        done.forEach((r, i) => {
            const dot = document.createElementNS(ns, "circle");
            dot.setAttribute("cx", String(x(i)));
            dot.setAttribute("cy", String(y(r.summary.hybrid[key] ?? 0)));
            dot.setAttribute("r", "3");
            dot.setAttribute("class", cls);
            const tip = document.createElementNS(ns, "title");
            tip.textContent = `${r.name}: ${key === "rr" ? "MRR" : "recall"} ${pct(r.summary.hybrid[key])}`;
            dot.append(tip);
            svg.append(dot);
        });
    }
    box.replaceChildren(svg, el("p", { class: "legend" }, el("span", { class: "key recall" }), "Hybrid recall@3 ", el("span", { class: "key mrr" }), "Hybrid MRR", report?.config ? ` · dataset ${report.config.dataset_version} · ${report.config.embedding_model}` : ""));
}
async function compareRuns() {
    // older run first, so "Change" always reads from before to after
    const [a, b] = (await Promise.all([...picked].map((id) => api(`/api/evaluation/runs/${id}`))))
        .sort((x, y) => (x.created ?? x.time ?? "").localeCompare(y.created ?? y.time ?? ""));
    const mixed = a.config.dataset_version !== b.config.dataset_version || (a.split ?? "all") !== (b.split ?? "all");
    const change = (now, before, lowerIsBetter = false) => mixed ? "" : delta(now, before, lowerIsBetter);
    const label = (r) => `${r.name} (${r.config.embedding_model})`;
    const rows = METRICS.map(([key, name]) => [name, pct(a.summary.hybrid[key]), pct(b.summary.hybrid[key]), change(b.summary.hybrid[key], a.summary.hybrid[key])]);
    rows.push(["Median latency", ms(a.summary.hybrid.latency_ms.median), ms(b.summary.hybrid.latency_ms.median), change(b.summary.hybrid.latency_ms.median, a.summary.hybrid.latency_ms.median, true)]);
    const changed = a.rows.filter((ra) => { const rb = b.rows.find((x) => x.id === ra.id); return rb && ra.hybrid?.recall !== rb.hybrid?.recall; });
    $("comparison").replaceChildren(el("h3", {}, "Comparison"), ...(mixed ? [el("p", { class: "metric-foot" }, `These runs use different datasets or splits (${a.config.dataset_version} ${a.split ?? "all"}, ${b.config.dataset_version} ${b.split ?? "all"}), so their scores are shown side by side without changes.`)] : []), table(["Metric (hybrid)", label(a), label(b), "Change"], rows), ...(mixed ? [] : [el("p", {}, changed.length ? `Recall changed on ${changed.length} questions: ${changed.map((r) => r.id).join(", ")}.` : "No question changed recall.")]));
}
function say(text, error = false) { message.textContent = text; message.classList.toggle("error", error); }
async function show(id) {
    report = await api(id ? `/api/evaluation/runs/${id}` : "/api/evaluation");
    const cases = report.rows.length;
    $("dataset-note").textContent = `Dataset ${report.config.dataset_version}: ${cases} questions across eight domains in English and Filipino, with a held-out test split. Retrieval runs locally; no API key is needed.`;
    renderScores();
    renderBreakdown();
    renderCases();
    renderTrend();
    renderModels();
}
async function refresh() {
    const params = new URLSearchParams();
    const model = $("filter-model").value, since = $("filter-since").value;
    if (model)
        params.set("model", model);
    if (since)
        params.set("since", since);
    history = await api("/api/evaluation/runs?" + params);
    renderHistory();
    if (!report || (report.id && !history.some((h) => h.id === report.id) && !model && !since))
        await show();
    else
        renderScores();
}
let polling = 0;
async function watch(job) {
    runBtn.disabled = true;
    $("progress").hidden = false;
    const cancel = $("cancel");
    cancel.disabled = false;
    cancel.onclick = () => { cancel.disabled = true; void fetch(`/api/jobs/${job}/cancel`, { method: "POST" }); $("progress-stage").textContent = "Cancelling after the current question…"; };
    clearInterval(polling);
    const tick = async () => {
        let p;
        try {
            p = await api(`/api/evaluation/jobs/${job}`);
        }
        catch (e) {
            stop();
            say(e.message, true);
            return;
        }
        if (p.state === "running") {
            if (!cancel.disabled)
                $("progress-stage").textContent = p.stage ?? "Starting…";
            $("progress-count").textContent = p.total ? `${p.done} of ${p.total} questions` : "";
            const bar = $("progress-bar");
            if (p.total) {
                bar.max = p.total;
                bar.value = p.done;
            }
            else
                bar.removeAttribute("value");
            $("progress-time").textContent = `Elapsed ${secs(p.elapsed_s)}${p.remaining_s != null ? ` · about ${secs(p.remaining_s)} remaining` : ""}`;
            return;
        }
        stop();
        if (p.state === "done") {
            say("Benchmark complete.");
            report = null;
            await refresh();
        }
        else if (p.state === "cancelled") {
            say("Benchmark cancelled. Partial results are saved in the history; the scores above still show the last completed run.");
            await refresh();
        }
        else {
            say(p.error ?? "Benchmark failed.", true);
            await refresh();
        }
    };
    const stop = () => { clearInterval(polling); $("progress").hidden = true; runBtn.disabled = false; };
    polling = window.setInterval(tick, 700);
    await tick();
}
runBtn.addEventListener("click", async () => {
    runBtn.disabled = true;
    say("");
    const params = new URLSearchParams({ split: $("split").value, generate: String($("generate").checked), rerank: String($("rerank").checked) });
    try {
        const { job } = await api("/api/evaluation?" + params, { method: "POST" });
        await watch(job);
    }
    catch (e) {
        runBtn.disabled = false;
        say(e.message, true);
    }
});
$("failed-only").addEventListener("change", renderCases);
$("filter-model").addEventListener("change", () => void refresh());
$("filter-since").addEventListener("change", () => void refresh());
$("compare-runs").addEventListener("click", () => void compareRuns().catch((e) => say(String(e.message), true)));
// reattach to a benchmark that is still running, e.g. after a reload
refresh().catch((e) => say(e.message, true))
    .then(() => api("/api/evaluation/active"))
    .then((active) => active?.job ? watch(active.job) : void (runBtn.disabled = false))
    .catch(() => { runBtn.disabled = false; });
export {};
