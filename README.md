# Groundwork

Groundwork compares web pages and shows where they agree, where they disagree, and which claims appear in only one source. Ask a question, read the side-by-side comparison, then select a citation to inspect the evidence.

For example, ask **“How long do I have to request a refund, and what proof do I need?”** These fictional policies from the [evaluation dataset](evaluation.py) illustrate how the same two sources can disagree on one point and agree on another.

| Finding | Aster | Birch |
|---|---|---|
| **Disagree** on the refund window | “Request a refund within 30 days of delivery.” | “We accept refund requests for 60 days after delivery.” |
| **Agree** on proof of purchase | “A receipt is required for returns.” | “Bring your receipt to make a return.” |

## Tools and models

| Area | Tools | Role |
|---|---|---|
| Runtime and setup | Python 3.13, uv, python-dotenv | Run the backend, manage dependencies, and load local settings |
| Web API | FastAPI, Uvicorn, Pydantic | Serve the app, validate requests and model output, and stream progress |
| Page processing | LangChain Community, Unstructured, LangChain Text Splitters | Extract text from URLs and split pages into passages |
| Embeddings | LangChain Hugging Face, Sentence Transformers, [Qwen3 Embedding 0.6B](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B) | Encode multilingual passages and questions locally |
| Vector search | Chroma, LangChain Chroma | Index embeddings and retrieve similar passages per source |
| Hybrid ranking | [Groundwork’s Python implementation](retrieval.py) | Combine BM25 keyword search with vector results using weighted reciprocal rank fusion |
| Answer generation | Groq Python SDK, LangChain Groq, `openai/gpt-oss-20b` | Generate structured comparisons from retrieved passages |
| Evaluation | LangChain Core, [Groundwork’s benchmark](evaluation.py), Python unittest | Track token usage, score retrieval and generated answers, and test pipeline behavior |
| Interface | HTML, CSS, TypeScript, JavaScript, Geist, markdown-it-py | Display comparisons and benchmark results, and render Markdown summaries |
| Frontend build | Node.js, npm, TypeScript compiler | Compile the frontend after source edits |

See [pyproject.toml](pyproject.toml) and [package.json](package.json) for direct dependencies. [uv.lock](uv.lock) and [package-lock.json](package-lock.json) pin the full dependency trees.

## Quick start

You'll need Python 3.13 and [uv](https://docs.astral.sh/uv/). Run these commands from the directory containing `pyproject.toml`.

```bash
uv sync
uv run uvicorn app:app --reload
```

**Try retrieval without an API key.** Open the [evaluation dashboard](http://127.0.0.1:8000/evaluation) and select **Run benchmark**. The first run downloads the embedding model, which takes about 1.2 GB of disk space. On CPU, Groundwork loads the weights in 32-bit precision for faster inference, using about 2.4 GB of RAM for the weights alone.

**Compare live pages.** Get a [Groq API key](https://console.groq.com/) and add it to a local `.env` file alongside `app.py`. Git ignores this file.

```dotenv
GROQ_API_KEY=your_key_here
```

Restart the server after adding the key. Open [Groundwork](http://127.0.0.1:8000/), select **Try an example** or paste two to ten public URLs, enter a question, and select **Analyze sources**. Use the same pages for follow-up questions.

Keep the server local. It uses your Groq key and shares one in-memory index. Processing a new batch replaces the current pages, and restarting clears the index.

## How the comparison works

Groundwork uses retrieval-augmented generation (RAG). It searches each page separately so a single page with many relevant passages can't crowd the others out.

1. **Index the pages.** LangChain extracts page text and splits it at available headings, paragraphs, lines, and sentence boundaries. Chunks contain up to 1,000 characters with up to 120 characters of overlap. Groundwork embeds them locally with `Qwen/Qwen3-Embedding-0.6B`, stores them in Chroma, and caches up to 2,048 chunk embeddings.
2. **Find evidence.** Groundwork uses Qwen’s built-in query instruction for questions only. It normalizes both passage and query vectors and embeds each question once. For each page, it combines up to 12 vector matches and 12 BM25 keyword matches using weighted reciprocal rank fusion. The reranker rewards matching phrases and identifiers, penalizes near-duplicates, and keeps up to three passages per page.
3. **Compare claims.** Groundwork sends the question and selected passages to `openai/gpt-oss-20b` on Groq. The model returns a summary and structured findings labeled `agreed`, `conflict`, or `single`.
4. **Check quotations.** Groundwork drops unknown passage references and duplicate statements, then checks each quote against its cited passage. It normalizes spacing, case, and punctuation and checks that fragments separated by ellipses appear in order. If no quote matches, it reports insufficient verified evidence.

A **verified** quote means the words appear in the retrieved passage. The model still interprets those words. Check the evidence panel before relying on a conclusion, especially when a quote is struck through.

## Evaluation dashboard

The [dashboard](http://127.0.0.1:8000/evaluation) runs vector search and hybrid retrieval on the same eight questions, 31 passages, and 15 labeled evidence targets. It uses a temporary Chroma collection, so you can benchmark retrieval without replacing your research pages.

| Metric | How to read it |
|---|---|
| Recall@3 | What fraction of expected passages appeared in the top three results for their store? |
| Mean reciprocal rank (MRR) | How high did the expected passages rank? Each target scores 1 for first place, ½ for second, ⅓ for third, or 0 for a miss. |
| Average retrieval time | Mean time per question, including query embedding. Vector search runs first, so cold starts can affect the comparison. |

Expand a question to see its expected evidence and ranks. The benchmark uses short, pre-split passages from fictional stores. It isolates retrieval quality and skips live page extraction and chunking.

Select **Include Groq answers** to evaluate generated comparisons. This sends eight requests plus possible retries and may incur charges. The dashboard reports quote matches, generation time, token totals when available, and the share of questions with the correct label backed by all expected passages. Review the summaries manually for accuracy.

## API

Explore the [interactive FastAPI docs](http://127.0.0.1:8000/docs) while the server is running.

| Endpoint | Purpose |
|---|---|
| `GET /api/status` | Check whether the index is ready and list its sources. |
| `POST /api/process` | Submit `{"urls": ["https://example.com/"]}` with 1–10 HTTP or HTTPS URLs. Returns loaded and failed URLs. |
| `POST /api/ask` | Submit `{"question": "What is the refund window?"}` with 1–1,000 characters. Returns the summary, findings, sources, and elapsed time. Responds with HTTP 409 if no pages are indexed. |
| `GET /api/evaluation` | Read the latest successful benchmark or preview the test cases before the first run. |
| `POST /api/evaluation` | Run retrieval locally. Append `?generate=true` to include Groq answers. |

The process and ask endpoints stream newline-delimited JSON. Read one object per line for progress updates, followed by a final `done`, `result`, or `error` object.

## Development

| File | Responsibility |
|---|---|
| [app.py](app.py) | FastAPI routes, progress streams, and Markdown rendering |
| [rag.py](rag.py) | Page loading, indexing, structured comparison, and quote checks |
| [retrieval.py](retrieval.py) | Text splitting, embedding cache, BM25, and reranking |
| [evaluation.py](evaluation.py) | Test policies, expected evidence, and scoring |
| [static/](static/) | HTML, CSS, TypeScript, and compiled JavaScript |

Run the offline checks without a Groq key.

```bash
uv run python test_compare.py
uv run python -m unittest test_evaluation
```

The compiled JavaScript is checked in. If you edit [the TypeScript sources](static/src/), rebuild with Node.js and npm.

```bash
npm ci
npm run build
```
