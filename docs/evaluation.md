# Evaluation

How Groundwork measures retrieval quality, and the full results. Back to the [README](../README.md).

The [dashboard](http://127.0.0.1:8000/evaluation) benchmarks retrieval on a versioned dataset. The current version, [evaluation_data/v2](../evaluation_data/v2), has 67 questions over 19 fictional markdown documents in eight domains. Each document is about 9,000 to 11,000 characters, which the app's own splitter turns into 12 to 15 chunks (250 in total), with near-miss sections that share keywords with the questions but do not answer them. Evidence is stored as exact quotes and resolved to chunks when the dataset loads; loading fails if a quote is cut across two chunks. [evaluation_data/build_v2.py](../evaluation_data/build_v2.py) regenerates v2. v1 (the same questions over 102 short pre-split passages) stays loadable so older runs remain comparable with each other. All organizations, people and figures are invented. They are technology, e-commerce, business, education, science, product documentation, research papers and company policies. Questions cover exact keywords, paraphrases, conflicting claims, numerical and date discrepancies, ambiguity, distractors, a duplicated source, unanswerable questions, multi-hop reasoning, and English and Filipino. A held-out test split (17 questions on the kettle, research-paper and Filipino store documents) shares no document with the development split and is reserved for final reporting, not tuning.

Benchmarks run as background jobs with live progress and can be cancelled. Every run is saved to SQLite with its configuration and per-question results. The history table supports filtering by model and date, renaming, deleting, CSV and JSON export, and comparing two runs. Scores show the change from the previous comparable run, and the last completed run stays on screen if a later run fails.

| Metric | Type | Calculation |
|---|---|---|
| Recall@3 | Deterministic | Expected passages retrieved ÷ expected passages, with up to three passages per source |
| Precision@3 | Deterministic | Expected passages retrieved ÷ passages retrieved |
| Hit rate | Deterministic | Share of questions with at least one expected passage retrieved |
| MRR | Deterministic | Mean of 1 ÷ the rank of the best expected passage within its source, 0 for a miss |
| NDCG@3 | Deterministic | Discounted gain with binary relevance, averaged over sources that hold evidence |
| Latency | Measured | Retrieval time per question, including query embedding (mean, median, p95) |
| Quote verification, label, contradiction and abstention accuracy | Deterministic, needs generated answers | See [metrics.py](../groundwork/metrics.py) |
| Tokens and cost | Measured, needs generated answers | Token counts from Groq. Cost appears only when `GROQ_INPUT_PRICE_PER_M` and `GROQ_OUTPUT_PRICE_PER_M` are set |
| Faithfulness, answer relevance, context precision and recall | LLM-judged | Not measured yet. Shown as “Not measured” |

Unanswerable questions have no expected passages, so retrieval averages exclude them and never count them as zero.

## Results

Measured on 2026-12-16 on CPU (WSL2 laptop), dataset v2, no generated answers. Choose settings on the dev split (50 questions, 46 with expected evidence); the test split (17 questions) is for final reporting only and was not used to choose anything. Latency is the median retrieval time per question, including the query embedding.

**Embedding models** (`uv run python -m groundwork.compare_models`, each model in a fresh offline process):

| Model | Dev recall@3 | Dev MRR | Dev NDCG@3 | Test recall@3 | Filipino recall | Median latency | Index 250 chunks | Peak memory |
|---|---|---|---|---|---|---|---|---|
| Qwen/Qwen3-Embedding-0.6B (default) | 88.0% | 0.822 | 0.797 | 100% | 100% | 268 ms | 401 s | 4.3 GB |
| BAAI/bge-small-en-v1.5 | 88.0% | 0.797 | 0.786 | 86.7% | 64.3% | 36 ms | 19 s | 1.2 GB |
| Alibaba-NLP/gte-base-en-v1.5 | 85.9% | 0.837 | 0.798 | 96.7% | 71.4% | 72 ms | 64 s | 1.7 GB |
| BAAI/bge-m3 | Not measured: not in the local model cache, and the comparison does not download models | | | | | | | |

Hybrid retrieval is shown; dense-only scores were within one point on dev for every model. On dev, the three models are within about one expected passage of each other, which is noise at this size. The clear difference is Filipino: the English-only models miss Filipino evidence that Qwen finds. Qwen stays the default. bge-small is a reasonable choice for English-only collections on slow hardware: it indexes about 20 times faster and uses a quarter of the memory. Quality columns come from the final runs after the last label and tokenizer fixes (`python -m groundwork.compare_models --rerank`). Latency, index time and peak memory come from the earlier runs without the cross-encoder loaded: the final runs overlapped with other work and held a second model in memory. Qwen's timing was measured with nothing else running; the others overlapped with other work, so their latency is approximate.

**Cross-encoder reranking** (`python -m groundwork.compare_models --rerank`, `cross-encoder/ms-marco-MiniLM-L-6-v2` over the hybrid candidates, Qwen embeddings):

| Reranker | Dev recall@3 | Dev MRR | Dev NDCG@3 | Filipino recall | Median latency |
|---|---|---|---|---|---|
| Groundwork fusion (default) | 88.0% | 0.822 | 0.797 | 100% | 421 ms |
| Cross-encoder | 89.1% | 0.895 | 0.848 | 85.7% | 1,790 ms |

The cross-encoder puts the right passage first more often (MRR +7 points), but adds over a second per question on CPU and loses Filipino evidence, because the model is English-only. It stays off by default. Set `GROUNDWORK_RERANKER=cross-encoder` for English collections where ranking quality matters more than speed. The latencies in this table come from one run under other load; the gap between them, not the absolute values, is the useful number. On the test split (17 questions) the cross-encoder scored 96.7% recall and 0.967 MRR, against 100% and 0.967 for fusion. With bge-small or gte, the cross-encoder gives the same dev scores, because the candidate pool already holds the expected passages.

Select **Include Groq answers** to also score generated comparisons. This sends one request per question plus possible retries and may incur charges.
