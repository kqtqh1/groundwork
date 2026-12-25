# Groundwork Roadmap

This roadmap turns Groundwork into a production-ready research and source comparison application. Each phase lists its tasks, dependencies and acceptance criteria. A task is checked only when it works through the UI or API, has passing tests, handles errors, and is documented.

## Baseline (2026-12-16)

- 20 `unittest` tests and `test_compare.py` pass offline.
- `tsc` compiles `static/src/*.ts` without errors.
- Local models cached: `Qwen/Qwen3-Embedding-0.6B`, `Alibaba-NLP/gte-base-en-v1.5`, `BAAI/bge-small-en-v1.5`, `cross-encoder/ms-marco-MiniLM-L-6-v2`. `BAAI/bge-m3`, `BAAI/bge-reranker-v2-m3` and `Qwen/Qwen3-Reranker-0.6B` are not downloaded.
- Tesseract is not installed. Docker is installed.

## Dependency order

```
Phase 6.2 migrations ─┬─> Phase 1 workspace ─> Phase 7 UI refinement
Phase 6.3 job registry┘          │
                                 ├─> Phase 2 evaluation ─> Phase 3 advanced RAG ─> Phase 5 evidence intelligence
                                 └─> Phase 4 document intelligence (spreadsheets, OCR)
Phase 6.4–6.7 (security, logging, Docker, CI) run alongside; Phase 8 docs close each phase.
```

Versioned SQLite migrations and a small in-process job registry come first because session management, cancellation and benchmark history all depend on them.

## Phase 1: Research workspace

### 1.1 Session management
- [x] Versioned migration that adds a `sessions` table and backfills it from existing saved answers
- [x] Automatically generated session titles from the first question
- [x] Rename, pin and file sessions into folders
- [x] Delete a session, its answers and its passage snapshots, with confirmation
- [x] Search by title, question and source; sort by created or last updated date
- [x] Source and question counts on every session
- [x] Restore a session at its latest answer
- [x] Compare two saved sessions side by side
- [x] File library: list uploads with reference counts and permanently delete unreferenced files

Acceptance: existing saved research survives the migration; every action works from the Sessions dialog and through the API; tests cover migration, search, deletion and reference checks.

### 1.2 Document preview
- [x] Preview endpoint for uploaded files and saved web passages
- [x] PDF page text with a link to the original page, plain text, safely rendered Markdown, DOCX blocks and tables, worksheet and CSV tables
- [x] Search within the document, zoom, page and sheet navigation
- [x] Jump to and highlight the cited passage from the evidence panel
- [x] Download the original file

Acceptance: uploaded content is never inserted as HTML except Markdown rendered with raw HTML disabled; a citation opens the preview at its page, row or block with the quote highlighted.

### 1.3 Analysis controls
- [x] Job IDs on processing and analysis streams; cancel endpoint
- [x] Cancel restores controls immediately and stops backend work between sources and stages
- [x] Per-source processing status streamed from the backend
- [x] Retry failed sources individually; refresh a web source; remove and replace sources
- [x] Clear the current workspace
- [x] Duplicate submission prevention in the UI and the server lock

Acceptance: no simulated percentages; a cancelled run frees the server lock; tests cover cancellation and per-source status.

### 1.4 User preferences
- [x] Light, dark and system themes
- [x] Text size setting
- [x] Reduced motion setting that also follows the system preference
- [x] Preferences persist in the browser
- [x] Verified one-viewport home at 1366×768, 1440×900 and 1920×1080 (Playwright)

## Phase 2: Evaluation dashboard 2.0

### 2.1 Dataset
- [x] Move cases into `evaluation_data/` as versioned JSON, separate from scoring code
- [x] At least 50 cases across technology, e-commerce, business, education, science, product documentation, research papers and company policies
- [x] Scenarios: exact keyword, semantic, conflicting claims, numerical, date, ambiguous, multilingual (English and Filipino), distractors, duplicates, unanswerable, multi-hop
- [x] Each case has ID, category, difficulty, question, sources, expected evidence, expected answer, expected classification, answerability, passage IDs
- [x] Held-out test split excluded from tuning
- [x] v2: 19 long markdown documents (12 to 15 chunks each, split by the app's own splitter) with near-miss sections; evidence is stored as exact quotes and resolved to chunks at load time. v1 stays loadable for history

### 2.2 Metrics
- [x] Deterministic: Recall@K, Precision@K, MRR, NDCG@K, Hit Rate, quote verification rate, contradiction accuracy, abstention accuracy, latency, token usage, estimated cost
- [ ] LLM-judged (opt-in, paid): faithfulness, answer relevance, context precision and recall, RAGAS where compatible
- [x] Every metric documented; unavailable metrics shown as unavailable, never zero

### 2.3 Benchmark history
- [x] SQLite tables for runs and per-question results with configuration, models, timing, tokens, cost and status
- [x] List, compare, rename, delete, filter, export CSV and JSON

### 2.4 Dashboard
- [x] Background benchmark job with real progress, elapsed and remaining time, cancel
- [x] Trend, model comparison, latency distribution, per-category accuracy, failures, evidence inspection, regression indicators. Trend and regression deltas only compare runs with the same dataset version and model
- [x] The last successful run stays visible when a later run fails

### 2.5 Embedding model comparison
- [x] Configurable embedding model (`compare_models.py`, `evaluation.benchmark(embedding=...)`) with a temporary collection per run
- [x] Quality per split and language, load time, indexing time, query latency and peak memory, each model in a fresh process
- [ ] Embedding dimensions and download size are not recorded yet
- [x] Lazy loading; comparisons run offline (`HF_HUB_OFFLINE=1`) unless `--allow-download` is passed; Qwen3 stays default

## Phase 3: Advanced RAG pipeline
- [x] Optional cross-encoder reranking with fallback to the current reranker, benchmarked before default (dev MRR +8 points, about 1 s slower, Filipino worse; stays off)
- [ ] Query preprocessing, deterministic expansion, follow-up resolution, decomposition; LLM rewriting only when needed and opt-in (done: stopwords and Filipino prefix stems, existing follow-up context. Not done: decomposition and LLM rewriting, which need paid requests)
- [x] Claim-level verification: supported, partially supported, unsupported per finding; contradicted is the finding status `conflict`; insufficient evidence is the answer-level abstention. Rejected claims stay inspectable
- [x] Semantic cache with expiry, size limits, invalidation, statistics and guards for numbers, dates, entities and negation
- [x] Language-aware tokenization for English, Filipino and mixed text, evaluated separately (`by_language` in every run)

## Phase 4: Document intelligence
- [x] Structured spreadsheet engine (pandas) with allowlisted operations: select, filter, sort, group, sum, mean, median, min, max, count, describe (`spreadsheet.py`, `/api/files/{key}/{name}/schema` and `/analyze`)
- [ ] Percentage change and cross-file comparison operations
- [ ] Route numerical questions to the engine; show result, file, sheet, columns, rows and explanation
- [ ] Optional OCR for scanned PDFs and images with confidence warnings (blocked until Tesseract or PaddleOCR is installed)

## Phase 5: Source credibility and evidence intelligence
- [x] Source metadata extraction with explicit unknowns
- [x] Evidence strength labels with explanations, no percentages
- [x] Exact and near-duplicate detection that cannot inflate agreement
- [x] Contradiction analysis showing claims, quotes, differing numbers and dates
- [ ] Optional source discovery through a configurable search provider (blocked until a provider and key are configured)

## Phase 6: Production engineering
- [x] 6.2 Versioned migrations (started in Phase 1)
- [x] 6.3 In-process job registry with IDs and cancellation (started in Phase 1)
- [x] 6.1 Module structure where it reduces size of `app.py` and `rag.py` (benchmark routes moved to `evaluation_api.py`)
- [x] 6.4 URL validation and private-network blocking, redirect checks, rate limiting, upload limits
- [x] 6.5 Structured logging with request IDs; health and readiness endpoints (logfmt `key=value` line per request)
- [x] 6.6 Dockerfile, docker-compose.yml, .dockerignore, .env.example, CPU default (CPU-only PyTorch in the lock file)
- [x] 6.7 GitHub Actions: Ruff, mypy, unit tests, tsc, Docker build; Playwright layout tests

## Phase 7: UI and UX refinement
- [x] Settings panel for advanced controls (passage ranking, answer reuse, saved-answer stats); keyboard navigation audit; empty and error states (missing Groq key notice)
- [x] Spreadsheet analysis panel in the document preview (Phase 4.1 UI)
- [x] Layout checks at mobile, tablet and desktop widths (Playwright, 375, 768 and 1280 px)

## Phase 8: Documentation
- [x] README with real screenshots, architecture and pipeline diagrams, real benchmark results, API, Docker, tests and deployment
- [x] PRODUCT.md and DESIGN.md updated to match the shipped application

## Known blockers
- Paid Groq calls (generated answers, LLM-judged metrics, LLM query rewriting) are built as opt-in only and are not run during development without authorization.
- OCR needs a local engine. Tesseract is not installed on the development machine.
- Source discovery needs a search provider and credentials.
- Models that are not cached locally are marked pending instead of benchmarked.
