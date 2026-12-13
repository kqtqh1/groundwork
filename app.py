"""FastAPI front end for the RAG pipeline in rag.py.

Run: uvicorn app:app --reload   (from this folder), then open http://127.0.0.1:8000
"""
import json
import logging
import re
import time
from pathlib import Path
from typing import Annotated

import groq
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from markdown_it import MarkdownIt
from langchain_core.exceptions import OutputParserException
from pydantic import BaseModel, Field, HttpUrl, ValidationError

import rag
import evaluation

log = logging.getLogger("groundwork")
STATIC_DIR = Path(__file__).parent / "static"

# html=False escapes any raw HTML the model writes, so its output can't inject markup.
md = MarkdownIt("commonmark", {"html": False}).enable("table")

# The model often appends its own "SOURCES" list; the real sources come from retrieval metadata.
MODEL_SOURCES_BLOCK = re.compile(r"\n[ \t#*_]*SOURCES?\b[*_]*:?.*\Z", re.IGNORECASE | re.DOTALL)

ESCAPED_BR = re.compile(r"&lt;br\s*/?&gt;", re.IGNORECASE)

app = FastAPI(title="Groundwork")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# shortcut: single-user state in process memory (matches rag.py's module globals); use a session store if this ever serves several users.
indexed_urls: list[str] = []


class ProcessRequest(BaseModel):
    urls: Annotated[list[HttpUrl], Field(min_length=1, max_length=10)]


class AskRequest(BaseModel):
    question: Annotated[str, Field(min_length=1, max_length=1000)]


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/status")
def status():
    return {"ready": bool(indexed_urls), "sources": indexed_urls}


@app.post("/api/process")
def process(req: ProcessRequest):
    urls = list(dict.fromkeys(str(u) for u in req.urls))

    def stream():
        # newline-delimited JSON so the page can show each pipeline step as it happens
        indexed_urls.clear()
        try:
            for step in rag.process_urls(urls):
                yield json.dumps({"step": step}) + "\n"
        except Exception:
            log.exception("processing failed")
            yield json.dumps({"error": "Couldn't load those pages. Check that each URL opens in a browser without a login, then try again."}) + "\n"
            return
        # the URL loader skips pages it can't fetch without raising, so check which pages produced passages
        loaded = [u for u in urls if rag.vector_store.get(where={"source": u}, limit=1)["ids"]]
        failed = [u for u in urls if u not in loaded]
        if not loaded:
            yield json.dumps({"error": "Couldn't load those pages. Check that each URL opens in a browser without a login, then try again.", "failed": failed}) + "\n"
            return
        indexed_urls.extend(loaded)
        yield json.dumps({"done": True, "sources": loaded, "failed": failed}) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson")


@app.post("/api/ask")
def ask(req: AskRequest):
    question = req.question.strip()
    if not question:
        raise HTTPException(422, "Type a question first.")
    if not indexed_urls:
        raise HTTPException(409, "No pages are indexed yet. Add URLs and process them first.")

    urls = list(indexed_urls)

    def stream():
        # newline-delimited JSON: {"step": ...} as each real stage starts, then {"result": ...} or {"error": ...}
        start = time.perf_counter()
        try:
            for kind, value in rag.compare_sources_steps(question, urls):
                if kind == "step":
                    yield json.dumps({"step": value}) + "\n"
                else:
                    result = value
        except RuntimeError:
            yield json.dumps({"error": "No pages are indexed yet. Add URLs and process them first."}) + "\n"
            return
        # Groq rejects schema-invalid JSON with a 400, so BadRequestError counts as malformed output too
        except (OutputParserException, ValidationError, groq.BadRequestError):
            log.exception("comparison returned malformed output")
            yield json.dumps({"error": "The language model returned a malformed comparison three times in a row. Ask again."}) + "\n"
            return
        except groq.AuthenticationError:
            log.exception("comparison failed")
            yield json.dumps({"error": "Groq rejected the API key. Check GROQ_API_KEY in .env, then restart the server."}) + "\n"
            return
        except Exception:
            log.exception("comparison failed")
            yield json.dumps({"error": "The comparison failed. Check your connection and the server log, then ask again."}) + "\n"
            return

        summary = MODEL_SOURCES_BLOCK.sub("", result["summary"]).strip().replace("\u202f", " ")
        yield json.dumps({"result": {
            "question": question,
            "summary_html": ESCAPED_BR.sub("<br>", md.render(summary)),
            "findings": result["findings"],
            "sources": result["sources"],
            "seconds": round(time.perf_counter() - start, 1),
        }}) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson")


@app.get("/evaluation", include_in_schema=False)
def evaluation_page():
    return FileResponse(STATIC_DIR / "evaluation.html")


@app.get("/api/evaluation")
def evaluation_results():
    return evaluation.latest or evaluation.preview()


@app.post("/api/evaluation")
def evaluate(generate: bool = False):
    if not evaluation.running.acquire(blocking=False):
        raise HTTPException(409, "A benchmark is already running. Try again shortly.")
    try:
        evaluation.latest = evaluation.benchmark(generate)
        return evaluation.latest
    except Exception as exc:
        log.exception("benchmark failed")
        raise HTTPException(503, "Benchmark failed. Check the embedding model, Groq settings and server log.") from exc
    finally:
        evaluation.running.release()
