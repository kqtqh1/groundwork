# Reference

Feature details, configuration, API and operations. Back to the [README](../README.md).

- [Research workspace](#research-workspace)
- [Supported files](#supported-files)
- [Architecture](#architecture)
- [Comparison pipeline](#comparison-pipeline)
- [API](#api)
- [Spreadsheet analysis](#spreadsheet-analysis)
- [Security and operations](#security-and-operations)
- [Docker](#docker)
- [Deployment](#deployment)
- [Source files](#source-files)

## Research workspace

- **Add sources.** Mix up to ten sources. Drop files onto the page or select **Upload files** on the home page or in the Sources panel. Each file can contain up to one million extracted characters and be up to 15 MiB.
- **Inspect a citation.** Select its number to open the original passage. Highlighted text shows exactly which words matched, including separate fragments when the quote uses an ellipsis.
- **Organize your library.** Completed answers save automatically under a title taken from the first question. Open **Sessions** to search by title, question or source, sort by date or title, pin, rename, file sessions into folders, delete them, or compare two sessions side by side. The **Files** tab lists every upload with the number of saved sessions that cite it, and permanently deletes files no saved answer cites.
- **Preview documents.** Choose **Preview** on a source, or **Show in document** under a quotation, to open the extracted text at the cited page, row or block with the quote highlighted. Search within the document, zoom, jump between pages or sheets, and download the original. PDFs also open at the cited page in the browser's viewer.
- **Control a run.** Each source reports its own progress while it loads and indexes. **Cancel** stops the run at the next checkpoint, so a model request already in progress finishes first. Sources that finished indexing are kept. Use **Retry** or **Replace** on a source that couldn't load, and **Refresh** to fetch a web page again.
- **Set preferences.** The settings button in the navigation bar switches between system, light and dark themes, three text sizes, and reduced motion. Under **Answers** it chooses the passage ranking (fusion or the cross-encoder) and whether to reuse answers to repeated questions, shows cache counters, and clears the cache. Preferences are saved in the browser.
- **Continue your work.** Open **Sessions** to revisit a project or **History** to return to an earlier question in this session. Reopening a saved answer uses no Groq requests. With **Use previous answer** enabled, a follow-up uses the selected question and a summary excerpt for context. Only retrieved passages count as evidence.
- **Change sources.** The active session indexes new sources only. Removed sources stay out of subsequent searches. After switching sessions or restarting the server, Groundwork rebuilds the active index from saved passages when you ask again. Choose **New analysis** for a fresh copy of web pages.
- **Export.** Choose **Export** to download the current report as Markdown or use the browser’s print dialog to save a PDF.

Keep the server local. All tabs share the same library and Groq key. Uploaded files, including those removed from a draft, are stored immediately in `resources/research.sqlite3` alongside source snapshots and completed answers. This file is ignored by Git. Stop the server and remove that database to clear all saved research. Analysis sends the question, relevant excerpts and any enabled follow-up context to Groq.

## Supported files

| Format | What Groundwork reads |
|---|---|
| PDF | Text from up to 150 unlocked pages. Citations include the page number. Scans require OCR before upload. |
| TXT, MD | Plain text and Markdown in UTF-8 or UTF-16 with a byte order mark. |
| DOCX | Paragraphs and tables in the document body. Citations identify the content block or table row. |
| CSV | Comma, semicolon or tab-delimited records. Citations identify the record number, counting the header. |
| XLSX, XLS | Visible worksheets. Citations identify the sheet and row. Formula cells require saved results. |

For spreadsheets and CSV, put column names in the first nonempty row. Keep each table within 10,000 rows. Groundwork pairs headers with values in the extracted passage, such as `Product: Books | Revenue: 100`. Quote checks use that representation. Retrieval samples up to three passages per source, so use a spreadsheet tool for exact totals across every row.

## Architecture

Everything runs in one FastAPI process. Models load on first use. Groq is the only paid service, and only answer generation calls it. The app also fetches the web pages you add, downloads models from Hugging Face on first use, and sends the unstructured library's usage request unless `DO_NOT_TRACK` is set.

```mermaid
flowchart LR
  B["Browser<br/>index.html, evaluation.html<br/>compiled TypeScript"] -->|"JSON and NDJSON streams"| M["SecurityMiddleware<br/>headers, request ID, rate limit, log"]
  M --> A["app.py<br/>workspace routes"]
  M --> E["evaluation_api.py"]
  M --> S["spreadsheet_api.py"]
  A --> R["rag.py<br/>load, index, compare, verify"]
  A --> P["preview.py"]
  A --> J["jobs.py<br/>cancellation"]
  E --> EV["evaluation.py<br/>metrics.py"]
  EV --> R
  S --> SP["spreadsheet.py<br/>pandas allowlist"]
  R --> RT["retrieval.py<br/>splitter, BM25, fusion,<br/>cross-encoder"]
  R --> SC["semantic_cache.py"]
  R --> CR["credibility.py"]
  R --> SE["security.py<br/>URL checks, safe fetch"]
  R --> D[("research.py<br/>SQLite library")]
  P --> D
  SP --> DO["documents.py<br/>file extraction"]
  D --> DO
  RT --> C[("Chroma<br/>vector index")]
  RT --> H["Hugging Face models<br/>local cache"]
  R -->|"question and excerpts"| G["Groq API<br/>optional, paid"]
```

## Comparison pipeline

```mermaid
flowchart TD
  subgraph process ["POST /api/process"]
    U["URLs and uploaded files"] --> V{"URL allowed?"}
    V -->|"no"| X["HTTP 422"]
    V -->|"yes"| L["Fetch or extract text<br/>snapshot saved to SQLite"]
    L --> K["Split into passages"]
    K --> I["Embed locally, add to Chroma"]
  end
  subgraph ask ["POST /api/ask"]
    Q["Question"] --> CA{"Equivalent question cached<br/>for these sources?"}
    CA -->|"yes"| OUT
    CA -->|"no"| RR["Per source: vector and BM25 search,<br/>weighted RRF, optional cross-encoder"]
    RR --> LLM["Groq structured comparison"]
    LLM --> CK["Check every quote against its passage"]
    CK --> LB["Support, strength and credibility labels"]
    LB --> OUT["Result streamed and saved"]
  end
  I --> RR
```

The numbered steps below describe the same flow in detail.

Groundwork uses retrieval-augmented generation (RAG). It searches each page separately so a single page with many relevant passages can't crowd the others out.

1. **Index the pages.** LangChain extracts page text and splits it at available headings, paragraphs, lines, and sentence boundaries. Chunks contain up to 1,000 characters with up to 120 characters of overlap. Groundwork embeds them locally with `Qwen/Qwen3-Embedding-0.6B`, stores them in Chroma, and caches up to 2,048 chunk embeddings.
2. **Find evidence.** Groundwork uses Qwen’s built-in query instruction for questions only. It normalizes both passage and query vectors and embeds each question once. For each page, it combines up to 12 vector matches and 12 BM25 keyword matches using weighted reciprocal rank fusion. The reranker rewards matching phrases and identifiers, penalizes near-duplicates, and keeps up to three passages per page.
3. **Compare claims.** Groundwork sends the question and selected passages to `openai/gpt-oss-20b` on Groq. The model returns a summary and structured findings labeled `agreed`, `conflict`, or `single`.
4. **Check quotations.** Groundwork drops unknown passage references and duplicate statements, then checks each quote against its cited passage. It normalizes spacing, case, and punctuation and checks that fragments separated by ellipses appear in order. If no quote matches, it reports insufficient verified evidence. It also lists numbers in the summary that no verified quote contains, and the answer shows them as a warning. A listed number can still be right, for example when it was calculated, spelled out in the source or repeated from the question. Claims without numbers are not checked.
5. **Label each claim.** Each finding gets a support label from deterministic checks: *supported* (every quote verified and every number in the claim appears in a verified quote), *partially supported* (some quotes unverified, or a number in the claim or a paraphrase is missing from its quote) or *unsupported* (no quote verified; the finding stays visible so it can be inspected).
6. **Judge the evidence.** Groundwork reads each source's site, title, publication date and author from its address and opening text, and says "not stated" when it can't. Sources whose text is the same or nearly the same (5-word shingle containment of 80% or more) are marked as repeats and count once toward agreement. Each finding gets an evidence-strength label with its reason, never a percentage: *strong* (two or more independent sources with verified quotes), *limited* (one independent source, or a partially supported claim), *contested* (sources disagree) or *unverified*. Contradictions list the numbers and dates each side's quote states.

**Options.** These are set with environment variables:

| Variable | Default | Effect |
|---|---|---|
| `GROUNDWORK_RERANKER` | unset | `cross-encoder` reranks the hybrid candidates with `cross-encoder/ms-marco-MiniLM-L-6-v2`. English-only and about a second slower per question on CPU; see the [results](evaluation.md#results) |
| `GROUNDWORK_SEMANTIC_CACHE` | `on` | Reuses an answer when the same sources get an equivalent question (cosine similarity of at least `GROUNDWORK_CACHE_THRESHOLD`, default 0.95) with the same numbers, negations and capitalized names. Follow-ups are never reused. Entries expire after `GROUNDWORK_CACHE_TTL` seconds (default 3600), at most 256 are kept, and re-indexing a source drops its entries. Answers ranked by different rerankers are cached separately. `GET /api/cache` shows counters and `DELETE /api/cache` clears it |

BM25 drops English and Filipino function words, and a hyphenated Filipino verb prefix also matches its stem, so *mag-refund* matches *refund*. LLM query rewriting and question decomposition are not implemented: they would add a paid request to every question.

A **verified** quote means the words appear in the retrieved passage. The model still interprets those words. Check the evidence panel before relying on a conclusion, especially when a quote is struck through.

## API

Explore the [interactive FastAPI docs](http://127.0.0.1:8000/docs) while the server is running.

| Endpoint | Purpose |
|---|---|
| `GET /api/health` | Liveness check. Returns `{"status": "ok", "version": "…"}`. |
| `GET /api/ready` | Readiness check. Opens the database and reports whether a Groq key is configured, as `true` or `false` only. Responds with HTTP 503 if the database can't be opened. Loads no models. |
| `GET /api/status` | Check whether the index is ready and list its sources. |
| `POST /api/process` | Submit `{"urls": ["https://example.com/"]}` with 1–10 web or uploaded file sources. Returns loaded and failed URLs. |
| `POST /api/ask` | Submit `{"question": "What is the refund window?"}` with 1–1,000 characters. Optional `reranker` (`fusion` or `cross-encoder`) and `cache` (`true` or `false`) override `GROUNDWORK_RERANKER` and `GROUNDWORK_SEMANTIC_CACHE` for this question; the Settings dialog sends them. Returns the summary, `summary_unquoted_numbers` (numbers in the summary that no verified quote contains), findings (with `support`, `strength` and, for conflicts, `differences`), `source_info`, sources, elapsed time and `cached` when the answer was reused. Responds with HTTP 409 if no pages are indexed. |
| `POST /api/files?name=report.csv` | Send raw file bytes as `application/octet-stream`. Include the returned `source` path in the process request alongside URLs. |
| `POST /api/pdfs?name=report.pdf` | Send raw PDF bytes with content type `application/pdf`. Include the returned `source` path in the process request alongside URLs. |
| `GET /api/sessions` | List saved questions with their session UUID and answer ID. |
| `GET /api/library` | List sessions with title, folder, pin, dates, question count and sources. Query: `q`, `sort` (`updated`, `created`, `title`), `direction` (`desc`, `asc`), `folder`. |
| `GET /api/library/compare?a=…&b=…` | Return two sessions with their answers and shared sources. |
| `GET /api/sessions/{session}` | Return one session with every saved question and its finding counts. |
| `PATCH /api/sessions/{session}` | Change `title`, `folder` or `pinned`. |
| `DELETE /api/sessions/{session}` | Delete a session's answers, saved passages and metadata. Uploaded files remain. |
| `GET /api/files` | List uploaded files with size, date and the number of saved sessions that cite each one. |
| `DELETE /api/files/{key}/{name}` | Permanently delete an upload. Responds with HTTP 409 if saved answers cite it or it is in the active index. |
| `GET /api/preview?source=…` | Return extracted text, spreadsheet cells or rendered Markdown for preview. Add `location` and `quote` to locate a citation, and `session` for saved web passages. |
| `POST /api/jobs/{job}/cancel` | Cancel a running process or ask job. |
| `GET /api/cache` | Semantic cache counters (hits, misses, guard rejections, expiries, invalidations), size and settings. `hit_rate` is `null` before the first lookup. |
| `DELETE /api/cache` | Clear the semantic cache. |
| `GET /api/settings` | Server defaults for the Settings dialog: reranker, cache on or off, whether the cross-encoder is already downloaded, and whether a Groq key is configured (`true` or `false` only). Loads and downloads nothing. |
| `GET /api/sessions/{session}/{turn_id}` | Reopen a saved answer with its original passages and highlights. |
| `GET /api/evaluation` | Read the latest completed benchmark, or the dataset before the first run. |
| `POST /api/evaluation` | Start a benchmark job and return `{"job": "…"}`. Query: `split` (`all`, `dev`, `test`), `generate=true` to include Groq answers, `rerank=true` to also score the cross-encoder as a third mode. |
| `GET /api/evaluation/jobs/{job}` | Benchmark progress: state, stage, completed and total questions, elapsed and estimated remaining seconds. |
| `GET /api/evaluation/active` | The running benchmark job ID, or `null`. |
| `GET /api/evaluation/runs` | Run history. Filter with `model`, `since` and `until`. |
| `GET`, `PATCH`, `DELETE /api/evaluation/runs/{run}` | Read, rename (`{"name": "…"}`) or delete a run. |
| `GET /api/evaluation/runs/{run}/export?format=csv` | Download per-question results as CSV or JSON. |

To save an analysis, pass the same UUID in the `session` field on both process and ask requests. A follow-up can specify the earlier answer ID in `previous`. The process and ask endpoints stream newline-delimited JSON. The first object is `{"job": "…"}`, the ID to cancel. Then come progress updates (`step`, and on process also `{"source": "…", "state": "reading|read|indexing|indexed|failed"}`), followed by a final `done`, `result`, `cancelled` or `error` object. Add `"refresh": ["https://…"]` to a process request to fetch those pages again.

## Spreadsheet analysis

Uploaded CSV, XLSX and XLS files can be analyzed with a fixed set of pandas operations. A request is structured JSON. Nothing in it, and nothing in the file, is run as code, a query string, a regular expression or SQL.

| Endpoint | Purpose |
|---|---|
| `GET /api/files/{key}/{name}/schema` | Visible sheets with row counts, column names, inferred types (`integer`, `number`, `boolean`, `date`, `text`), up to three sample values, the allowed operations and the limits. |
| `POST /api/files/{key}/{name}/analyze` | Run a spec and return `sheet`, `columns`, `rows`, `row_count`, `truncated` and `provenance` (`file`, `sheet`, `source_rows`, `steps`). |

`{key}/{name}` is the `source` path returned by the upload. Unknown files return 404. Other file types and spec problems such as an unknown column return 400 with a message that lists the available columns or sheets. A malformed spec or an operation outside the allowlist returns 422.

```json
{
  "sheet": "Orders",
  "steps": [
    {"op": "filter", "column": "Region", "operator": "==", "value": "East"},
    {"op": "group_by", "columns": ["Item"], "aggregations": [{"column": "Units", "fn": "sum"}]},
    {"op": "sort", "column": "sum(Units)", "descending": true},
    {"op": "limit", "n": 10}
  ]
}
```

Steps run in order. `sheet` defaults to the first visible sheet.

- `select`: `columns`.
- `filter`: `column`, `operator` (`==`, `!=`, `<`, `<=`, `>`, `>=`, `contains`, `in`), `value`. `contains` is a case-insensitive literal substring. `in` takes a list. Numbers and dates are coerced for comparison, with an error when a value doesn't fit the column. `null` with `==` or `!=` matches missing cells.
- `group_by`: `columns` and `aggregations`, each `{"column", "fn"}` with `fn` one of `sum`, `mean`, `median`, `min`, `max`, `count`, `nunique`. Results are named like `sum(Units)`.
- `sort`: `column`, `descending`. Missing values sort last.
- `limit`: `n` from 1 to 1,000.
- `describe`: `columns`, or empty for all.

Limits: 100,000 data rows and 200 columns per sheet. Larger sheets are refused, never silently cut, so totals stay correct. At most 20 steps. Results return at most 1,000 rows and 20,000 cells. `truncated` is true when `row_count` is larger than what was returned. The first nonempty row is the header. Blank headers become `Column N`, and duplicate headers get a suffix such as `A (2)`. A column becomes numeric only when every nonempty value is a number. A column containing a value with a leading zero, such as `00123`, or 16 or more digits stays text, so distinct IDs are never merged. Cells such as `=cmd|...` are returned as plain text.

## Security and operations

- **URL checks.** Groundwork fetches only `http` and `https` URLs without a user name or password, up to 2,048 characters. It resolves each hostname and refuses loopback, private, link-local, shared, multicast, reserved and unspecified addresses, including IPv4-mapped IPv6 forms. `POST /api/process` rejects such a URL with HTTP 422 before any fetch. The page loader checks every redirect hop again (at most 5 redirects) and checks the address it actually connects to, so a redirect or a changed DNS answer can't reach a private address. Pages stop at 10 MB. A server that sends nothing for 30 seconds, or takes more than 120 seconds for the whole page, times out. Page fetching ignores `HTTP_PROXY` and `HTTPS_PROXY`, so it can't reach the web from a network that requires an outbound proxy. An HTTP error status counts as a failed source. A hostname that doesn't resolve is reported as a source that couldn't load. To fetch pages on your own network, set `GROUNDWORK_ALLOW_PRIVATE_URLS=1`.
- **Host and origin checks.** The server answers only to `localhost`, `127.0.0.1` and `[::1]`, and returns HTTP 400 for any other `Host`. Writes that a browser sends from another website or local port return HTTP 403. Requests without an `Origin` header, such as from curl, are accepted. Set `GROUNDWORK_ALLOWED_HOSTS` to a comma-separated list of extra host names, without ports, to use a reverse proxy or a network address. These checks don't replace authentication.
- **Rate limits.** Processing, asking, starting a benchmark and uploading are limited to 30 requests per minute per client address, with HTTP 429 and a `Retry-After` header past the limit. Set `GROUNDWORK_RATE_LIMIT` to change the number, or to `0` to turn the limit off. Counts are kept in memory per server process. Behind a reverse proxy all users share the proxy's address. IPv6 clients are counted per /64 network.
- **Telemetry.** The unstructured library sends a usage request for every page it parses unless `DO_NOT_TRACK` is set. `.env.example` and the Docker image set it.
- **Response headers.** Every response carries `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY` and an `X-Request-ID`. HTML pages also carry a Content Security Policy that allows scripts, styles, fonts and requests from the app itself only. Inline styles are allowed because the interface sets style attributes. The interactive API docs at `/docs` are exempt because they load from a CDN.
- **Logging.** Each request logs one `key=value` line with method, path, status, duration and request ID. Send an `X-Request-ID` header (up to 64 letters, digits, `.`, `_` or `-`) to use your own ID; otherwise one is generated. Groundwork's request log leaves out request bodies, query strings, questions, file contents and keys. Uvicorn's own access log includes query strings, which can contain search text and quotes, so start Uvicorn with `--no-access-log`; the Docker image does. Set the level with `GROUNDWORK_LOG_LEVEL` (default `INFO`).

## Docker

The image runs on CPU and contains no models or data. The embedding model downloads into the `/models` volume on first use, and the research library lives in the `/data` volume.

```bash
docker compose up --build
```

Then open [Groundwork](http://127.0.0.1:8000/). Compose reads `GROQ_API_KEY` from `.env` if the file exists; without it, retrieval and the benchmark still work. The container runs as a non-root user and reports its health from `/api/health`. The lock file uses the CPU-only build of PyTorch, so the image is about 4.6 GB. To use a GPU, remove the `pytorch-cpu` source and index from `pyproject.toml` and run `uv lock`.

## Deployment

Groundwork is built for one person on their own machine. It has no user accounts or authentication: anyone who can reach the port can read the whole library, delete sessions and spend the Groq key. Compose publishes the port on `127.0.0.1` only for this reason. It has not been deployed publicly.

To run it for others on a private network, put it behind a reverse proxy that adds TLS and authentication, and keep these limits in mind:

- **Host name.** Add the public host name to `GROUNDWORK_ALLOWED_HOSTS`, or every request through it is refused.
- **One process.** The active index, running jobs, rate-limit counts and the semantic cache live in memory. Run a single Uvicorn worker. One instance serves one research session at a time; a second user's analysis replaces the first user's active sources.
- **Rate limits behind a proxy.** All users share the proxy's address, so they share one limit. Raise `GROUNDWORK_RATE_LIMIT` or limit at the proxy.
- **Resources.** Expect about 4.3 GB of peak memory with the default embedding model and 1.2 GB with `bge-small` (see the [results](evaluation.md#results)). CPU indexing of 250 chunks takes several minutes with the default model.
- **Data.** Keep the `/data` and `/models` volumes. Set `GROUNDWORK_DB` to store the library somewhere other than `resources/research.sqlite3`. Back the library up with `sqlite3 research.sqlite3 ".backup backup.sqlite3"` while the server runs. Migrations run on the first database access and keep existing data.
- **Probes.** Use `GET /api/health` for liveness and `GET /api/ready` for readiness. Neither loads a model.
- **Secrets.** Pass `GROQ_API_KEY` as an environment variable or secret. Never bake it into the image.

## Source files

| File | Responsibility |
|---|---|
| [groundwork/app.py](../groundwork/app.py) | FastAPI workspace routes, progress streams, and Markdown rendering |
| [groundwork/evaluation_api.py](../groundwork/evaluation_api.py) | Evaluation dashboard routes, run history and exports |
| [groundwork/spreadsheet_api.py](../groundwork/spreadsheet_api.py), [groundwork/spreadsheet.py](../groundwork/spreadsheet.py) | Spreadsheet schema and allowlisted pandas analysis |
| [groundwork/research.py](../groundwork/research.py) | Local SQLite library, versioned migrations, sessions and document storage |
| [groundwork/jobs.py](../groundwork/jobs.py) | Job IDs and cancellation for long-running work |
| [groundwork/preview.py](../groundwork/preview.py) | Document previews and citation locations |
| [groundwork/documents.py](../groundwork/documents.py) | Format-specific extraction and source locations |
| [groundwork/security.py](../groundwork/security.py) | URL checks, security headers, request IDs and request logging |
| [groundwork/rag.py](../groundwork/rag.py) | Page loading, indexing, structured comparison, and quote checks |
| [groundwork/retrieval.py](../groundwork/retrieval.py) | Text splitting, embedding cache, BM25, and reranking |
| [groundwork/semantic_cache.py](../groundwork/semantic_cache.py) | Reuse of answers to equivalent questions, with guards |
| [groundwork/credibility.py](../groundwork/credibility.py) | Source details, duplicate detection and evidence strength |
| [groundwork/compare_models.py](../groundwork/compare_models.py) | Embedding model and reranker comparison, one process per model |
| [groundwork/evaluation.py](../groundwork/evaluation.py) | Benchmark runner over the versioned dataset |
| [groundwork/metrics.py](../groundwork/metrics.py) | Deterministic retrieval and answer metrics |
| [evaluation_data/](../evaluation_data/) | Versioned benchmark corpus and questions |
| [static/](../static/) | HTML, CSS, TypeScript, and compiled JavaScript |
| [tests/](../tests/) | Offline unit tests |
| [tests/e2e/](../tests/e2e/) | Playwright browser tests and their scripted test server |

Continuous integration in [.github/workflows/ci.yml](../.github/workflows/ci.yml) runs Ruff, mypy and the unit tests offline, type-checks the frontend, runs the browser tests in Chromium, and builds the Docker image and checks `/api/health` in a running container. It needs no secrets, pushes no image and doesn't deploy.
