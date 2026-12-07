# Groundwork

See where web pages agree and disagree. Paste two or more pages on the same topic and ask a question. Groundwork gives you a short answer, then lines up what each page says:

- **Where the sources disagree**: conflicting claims side by side, one column per source.
- **Where they agree**: points two or more sources back.
- **Only one source says**: claims nothing else confirms.

Every point is backed by a quote from the page, and every quote is checked against the retrieved text. Quotes the model paraphrased or invented are marked "Quote not found in source" instead of being shown as fact.

It is a retrieval-augmented generation (RAG) project built with LangChain, Chroma, Hugging Face embeddings and Groq, behind a FastAPI app with a hand-built HTML/CSS/JS front end.

## How it works

1. **Process pages.** You paste up to 10 URLs. The app fetches each page (`UnstructuredURLLoader`) and splits the text into chunks of up to 1,000 characters. It embeds the chunks with `Alibaba-NLP/gte-base-en-v1.5` and stores them in a local Chroma collection.
2. **Retrieve per source.** For a question, `compare_sources_steps()` retrieves the 3 most relevant chunks from *each* page separately. A plain top-k search often returns chunks from one page only, which would leave nothing to compare.
3. **Line up the claims.** The numbered passages go to `openai/gpt-oss-20b` on Groq with a strict JSON schema (`Comparison` in `rag.py`). The model returns a summary and a list of points, each with a status (`agreed`, `conflict`, `single`) and one quoted statement per source.
4. **Check the model.** `reconcile()` doesn't trust the output blindly. It checks each quote against its passage, ignoring case, spacing, curly quotes and ellipses. It drops statements that cite unknown passages and removes duplicates. It also corrects statuses: a point marked "agreed" that only one source backs becomes "single".

Progress streams to the page as each real step runs: retrieve pages, extract content, index passages, find passages for the question, compare and draft the answer, verify quotations.

## Requirements

- Python 3.13 and [uv](https://docs.astral.sh/uv/)
- A Groq API key ([console.groq.com](https://console.groq.com))
- About 500 MB of disk space for the embedding model, which downloads on first run

## Setup

```bash
cd groundwork
uv sync
source .venv/bin/activate
```

`.env` is in `.gitignore`.

## Run

```bash
uvicorn app:app --reload
```

Open http://127.0.0.1:8000. Add two or more page URLs on the same topic (paste several at once, or choose **Try an example**), type a question, and choose **Analyze sources**. The page turns into a three-panel workspace: sources on the left, the answer and comparison matrix in the middle, verified quotations on the right.

If port 8000 is taken, add `--port 8001` and open that port instead.

## Project layout

| Path | What it is |
|------|------------|
| `rag.py` | The RAG pipeline: `process_urls()` loads and indexes pages and yields progress messages; `compare_sources_steps()` runs the comparison and yields its progress steps. |
| `test_compare.py` | Offline checks for the quote checker and status correction. Run `python test_compare.py`; no network or API key needed. |
| `app.py` | The FastAPI app. It serves the page and wraps `rag.py` in three endpoints. |
| `static/` | The front end: `index.html`, `styles.css`, `src/app.ts` and the self-hosted Geist font. The compiled `app.js` is committed, so running the app needs no npm. After editing `app.ts`, run `npm install && npm run build`. |
| `pyproject.toml`, `uv.lock` | Python dependencies, pinned by the lockfile. |
| `PRODUCT.md`, `DESIGN.md` | Product notes and the design system. |

## API

| Method and path | Request body | Response |
|-----------------|--------------|----------|
| `GET /api/status` | none | `{"ready": bool, "sources": [url, ...]}` |
| `POST /api/process` | `{"urls": [url, ...]}` (1 to 10 http(s) URLs) | Newline-delimited JSON: `{"step": ...}` lines, then `{"done": true, "sources": [...], "failed": [...]}` or `{"error": ...}`. `sources` lists only pages that produced passages; pages the loader couldn't fetch are listed in `failed` and left out. |
| `POST /api/ask` | `{"question": "..."}` (1 to 1,000 characters) | Newline-delimited JSON: `{"step": "retrieve" \| "compare" \| "verify"}` lines, then `{"result": {"question", "summary_html", "findings", "sources", "seconds"}}` or `{"error": ...}`. Each finding has `point`, `status` and `statements` (`source`, `quote`, `says`, `verified`). Returns 409 before streaming if no pages are indexed. |

The summary is rendered from markdown on the server with raw HTML turned off, and the front end inserts findings as plain text, so the model's output can't inject markup.

## Limitations

- **One user at a time.** The list of indexed pages lives in server memory, and processing a new batch replaces the previous one.
- **More sources means slower, costlier questions.** Each question sends 3 passages per page to the model, so 10 pages means 30 passages. Two to five pages works best.
- **The model sometimes paraphrases quotes.** The checker catches these and marks them unverified, but they still appear, struck through, so you can judge them.
- **Statuses are the model's judgement.** The code corrects only what it can count (how many sources back a point). Whether two statements really agree or conflict is still the model's call.
- **Some pages can't be loaded.** Pages that need a login, block scrapers or render their content with JavaScript may load little or no text.
- **Restarting the server clears the index.** The Chroma collection lives in memory, so process the URLs again after a restart.
