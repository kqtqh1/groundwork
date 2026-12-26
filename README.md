# Groundwork

Groundwork compares what web pages, documents and spreadsheets say about a question. It shows where sources agree, where they conflict and which claims appear in only one, and backs each finding with quotes checked against the source text.

![Comparison of two refund policies: a short answer, a matrix marking the refund window as contradicted and the receipt requirement as supported, and verified quotes in the Evidence panel](docs/screenshots/answer.png)

*An unedited answer from `openai/gpt-oss-20b`, using two fictional policies from the evaluation dataset. The sources conflict on the refund window (30 or 60 days) and agree that a receipt is required.*

## Features

- **Source comparison.** Combine up to ten web pages and files (PDF, DOCX, TXT, Markdown, CSV, XLSX, XLS) in one question.
- **Checked quotes.** Each quote is matched against its retrieved passage. Quotes that don't match are marked, and citations open the source at the cited location.
- **Evidence labels.** Findings are rated strong, limited, contested or unverified, with a reason. Near-duplicate sources count once.
- **Local retrieval.** Embedding and search run on your machine. English and Filipino are supported.
- **Research library.** Sessions save automatically and can be searched, organized, compared and exported.
- **Spreadsheet analysis.** Filter, group and sort uploaded tables with a fixed set of pandas operations.
- **Built-in benchmark.** Measure retrieval quality on a versioned dataset from the dashboard.

## Quick start

Requires Python 3.13 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run uvicorn groundwork.app:app --reload --no-access-log
```

To generate answers, create a `.env` file with a [Groq API key](https://console.groq.com/), then restart the server:

```dotenv
GROQ_API_KEY=your_key_here
```

Open <http://127.0.0.1:8000>, select **Try an example** or add your own sources, and ask a question.

Without a key, you can still run the retrieval benchmark at <http://127.0.0.1:8000/evaluation>. The embedding model downloads on first use (about 1.2 GB) and needs about 2.4 GB of RAM for its weights.

### Docker

```bash
docker compose up --build
```

The CPU image is about 4.6 GB. Models and research data persist in named volumes.

## How it works

```mermaid
flowchart LR
  S["Web pages<br/>and files"] --> P["Extract and<br/>split text"]
  P --> I["Embed locally,<br/>index in Chroma"]
  I --> R["Search each source:<br/>vector + BM25"]
  Q["Question"] --> R
  R --> G["Compare claims<br/>(Groq)"]
  G --> V["Check quotes,<br/>label evidence"]
  V --> A["Answer with<br/>citations"]
```

Each source is searched separately, so one long document can't crowd out the others. The language model receives only the question, the selected passages and any follow-up context. Quote checks and evidence labels then run in code, without a model.

A verified quote confirms that the words appear in the source, not that the model interpreted them correctly. Review the evidence before relying on a conclusion.

| Area | Technology |
|---|---|
| Backend | Python, FastAPI, SQLite |
| Retrieval | Qwen3-Embedding-0.6B, Chroma, BM25, optional cross-encoder |
| Generation | `openai/gpt-oss-20b` on Groq |
| Frontend | TypeScript, HTML, CSS |
| Quality | unittest, Playwright, Ruff, mypy, GitHub Actions |

## Evaluation

The benchmark has 67 questions over 19 fictional documents, including conflicting, multi-step, unanswerable and Filipino questions. These are hybrid retrieval results for the default model, measured on CPU on 2026-12-16:

| Split | Recall@3 | MRR |
|---|---|---|
| Development (50 questions) | 88.0% | 0.822 |
| Held-out test (17 questions) | 100% | 0.967 |

These scores cover retrieval only. The quality of generated answers has not been benchmarked yet. See [Evaluation](docs/evaluation.md) for the method, model comparisons and limits.

![Evaluation dashboard with retrieval scores for a saved benchmark run and answer metrics marked Not measured](docs/screenshots/evaluation.png)

## Privacy and security

Groundwork is a single-user, local application with no authentication. **Don't expose it to the internet.** Anyone who can reach the port can read the library and use your Groq key.

- Files, saved text and answers stay in a local SQLite database. Questions, relevant excerpts and follow-up context are sent to Groq.
- Other websites can't read the library or send changes to it: unknown hosts and cross-site writes are refused.
- Requests to private network addresses are blocked by default, including through redirects.
- Set `DO_NOT_TRACK=1` to turn off usage reporting by the `unstructured` library. The Docker image sets it.

See [Security and operations](docs/reference.md#security-and-operations) and [Deployment](docs/reference.md#deployment) before running it for others.

## Development

```bash
# Python checks: offline, no API key needed
uv run python -m unittest discover -s tests
uv run ruff check .
uv run mypy

# Browser tests: require Google Chrome
npm ci
npx playwright test

# Rebuild the checked-in JavaScript after editing static/src
npm run build
```

## Documentation

- [Reference](docs/reference.md): features, configuration, API, deployment and source files
- [Evaluation](docs/evaluation.md): dataset, metrics and full results
- [Roadmap](ROADMAP.md)
- API explorer at <http://127.0.0.1:8000/docs> while the server is running

## Automation

Pull requests are triaged by Shipyard.
