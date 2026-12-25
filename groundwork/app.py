"""FastAPI front end for the RAG pipeline in rag.py.

Run: uvicorn groundwork.app:app --reload   (from the repository root), then open http://127.0.0.1:8000
"""
import asyncio
import json
from contextlib import contextmanager
import logging
import os
import re
import tomllib
import time
from threading import Lock, Thread
import queue
from urllib.parse import quote
from uuid import UUID
from fastapi import Request, Response
from starlette.concurrency import run_in_threadpool
from groundwork import research
from pathlib import Path
from typing import Annotated, Literal

import groq
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from markdown_it import MarkdownIt
from langchain_core.exceptions import OutputParserException
from pydantic import BaseModel, Field, HttpUrl, ValidationError

from groundwork import rag
from groundwork import retrieval
from huggingface_hub import try_to_load_from_cache
from groundwork import jobs
from groundwork import preview
from groundwork import security
from groundwork import semantic_cache
from groundwork import spreadsheet_api
from groundwork import evaluation_api

logging.basicConfig(level=os.environ.get("GROUNDWORK_LOG_LEVEL", "INFO").upper(),
                    format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("groundwork")
ROOT = Path(__file__).resolve().parents[1]
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
STATIC_DIR = ROOT / "static"

# html=False escapes any raw HTML the model writes, so its output can't inject markup.
md = MarkdownIt("commonmark", {"html": False}).enable("table")

# The model often appends its own "SOURCES" list; the real sources come from retrieval metadata.
MODEL_SOURCES_BLOCK = re.compile(r"\n[ \t#*_]*SOURCES?\b[*_]*:?.*\Z", re.IGNORECASE | re.DOTALL)

ESCAPED_BR = re.compile(r"&lt;br\s*/?&gt;", re.IGNORECASE)

app = FastAPI(title="Groundwork", version=VERSION)
app.add_middleware(security.SecurityMiddleware)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.include_router(spreadsheet_api.router)
app.include_router(evaluation_api.router)

# Only one active in-memory index. Serialize changes with reads across tabs.
index_lock = Lock()
active_session = None
FileSource = Annotated[str, Field(pattern=r"^/api/(pdfs|files)/[a-f0-9]{64}/[a-zA-Z0-9._~%+-]+$")]
indexed_urls: list[str] = []


class ProcessRequest(BaseModel):
    session: UUID | None = None
    urls: Annotated[list[HttpUrl | FileSource], Field(min_length=1, max_length=10)]
    # sources to fetch again instead of reusing indexed or saved passages
    refresh: Annotated[list[HttpUrl | FileSource], Field(max_length=10)] = []


class SessionUpdate(BaseModel):
    title: Annotated[str, Field(min_length=1, max_length=research.MAX_TITLE)] | None = None
    folder: Annotated[str, Field(max_length=research.MAX_FOLDER)] | None = None
    pinned: bool | None = None


class AskRequest(BaseModel):
    session: UUID | None = None
    previous: int | None = None
    sources: list[str] | None = None
    question: Annotated[str, Field(min_length=1, max_length=1000)]
    # advanced settings from the Settings dialog; None uses the server's environment settings
    reranker: Literal["fusion", "cross-encoder"] | None = None
    cache: bool | None = None


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.post("/api/files")
@app.post("/api/pdfs")
async def upload_file(request: Request, name: Annotated[str, Field(min_length=1, max_length=180)]):
    if request.url.path == "/api/pdfs" and (not name.lower().endswith(".pdf") or request.headers.get("content-type") != "application/pdf"):
        raise HTTPException(415, "Choose a PDF file.")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > research.MAX_BYTES:
            raise HTTPException(413, "Files must be 15 MiB or smaller.")
        data.extend(chunk)
    try:
        name = re.sub(r"[/\\\x00-\x1f]", "_", name)
        source = await run_in_threadpool(research.upload, bytes(data), name)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"source": source, "size": len(data)}


@app.get("/api/files/{key}/{name}")
def original_file(key: str, name: str):
    encoded = quote(name, safe="")
    data = research.document(f"/api/files/{key}/{encoded}", original=True)
    if not data:
        raise HTTPException(404, "File unavailable.")
    return Response(data, media_type="application/octet-stream", headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{encoded}",
        "X-Content-Type-Options": "nosniff",
    })


@app.get("/api/pdfs/{key}/{name}")
def original_pdf(key: str, name: str):
    data = research.document(f"/api/pdfs/{key}/{quote(name, safe='')}", original=True)
    if not data:
        raise HTTPException(404, "PDF unavailable.")
    return Response(data, media_type="application/pdf", headers={"X-Content-Type-Options": "nosniff"})


@app.get("/api/sessions")
def saved_sessions():
    return research.sessions()


@app.get("/api/sessions/{session}/{turn_id}")
def saved_answer(session: UUID, turn_id: int):
    answer = research.turn(str(session), turn_id)
    if not answer:
        raise HTTPException(404, "Saved answer unavailable.")
    return {**answer, "id": turn_id}


def line(**message):
    return json.dumps(message) + "\n"


def locked_stream(kind, work):
    """Run `work(job)` in a worker thread that owns the index lock, and relay its messages.

    The first line names the job for cancellation. The worker, not the HTTP response,
    holds the lock, so a client that disconnects can't leave the lock held."""
    job = jobs.start(kind)
    messages = queue.Queue()

    def worker():
        # a cancelled job may still be finishing a model call; wait for it instead of refusing
        if not (index_lock.acquire(blocking=False) or (jobs.stopping() and index_lock.acquire(timeout=90))):
            jobs.finish(job, "rejected")
            messages.put(line(error="Another analysis is running. Wait for it to finish or cancel it, then try again."))
            messages.put(None)
            return
        state = "failed"
        try:
            for message in work(job):
                messages.put(message)
            state = "done"
        except Exception:
            log.exception("%s job failed", kind)
            messages.put(line(error="Something went wrong. Check the server log, then try again."))
        finally:
            index_lock.release()
            jobs.finish(job, state)
            messages.put(None)

    async def relay():
        yield line(job=job.id)
        Thread(target=worker, name=f"{kind}-{job.id[:8]}", daemon=True).start()
        finished = False
        try:
            while True:
                try:
                    message = messages.get_nowait()
                except queue.Empty:
                    await asyncio.sleep(0.05)  # cancellable, so a disconnect is noticed here
                    continue
                if message is None:
                    finished = True
                    return
                yield message
        finally:
            if not finished:
                job.cancelled.set()  # the client left: stop at the next checkpoint

    return StreamingResponse(relay(), media_type="application/x-ndjson")


@app.get("/api/cache")
def cache_stats():
    """Semantic cache counters: hits, misses, guard rejections, expiries, invalidations and size."""
    return semantic_cache.cache.stats()


@app.get("/api/settings")
def answer_settings():
    """Server defaults for the Settings dialog. Checks the model cache only; loads and downloads nothing."""
    return {"reranker": rag.reranker_setting() or "fusion", "cache": semantic_cache.enabled(),
            "cross_encoder_cached": isinstance(try_to_load_from_cache(retrieval.CROSS_ENCODER, "config.json"), str),
            "groq_key_configured": bool(os.environ.get("GROQ_API_KEY"))}


@app.delete("/api/cache", status_code=204)
def clear_cache():
    semantic_cache.cache.invalidate()


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str):
    if not jobs.cancel(job_id):
        raise HTTPException(404, "That job already finished.")
    return {"cancelled": True}


@app.get("/api/status")
def status():
    return {"ready": bool(indexed_urls), "sources": indexed_urls, "session": active_session}


@app.get("/api/health")
def health():
    """Liveness: the process is up and serving requests."""
    return {"status": "ok", "version": VERSION}


@app.get("/api/ready")
def ready(response: Response):
    """Readiness: the database opens. Does not load models or call Groq."""
    try:
        with research.database():
            database = True
    except Exception:
        log.exception("readiness check: database unavailable")
        database = False
    if not database:
        response.status_code = 503
    return {"ready": database, "database": database, "groq_key_configured": bool(os.environ.get("GROQ_API_KEY"))}


@app.post("/api/process")
def process(req: ProcessRequest):
    session = str(req.session) if req.session else None
    urls = list(dict.fromkeys(str(u) for u in req.urls))
    try:
        for url in urls:
            if not url.startswith("/api/"):
                security.validate_url(url)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    refresh = [u for u in dict.fromkeys(str(u) for u in req.refresh) if u in urls]

    def stream(job):
        # newline-delimited JSON so the page can show each pipeline step as it happens
        global active_session
        if job.cancelled.is_set():
            # the client left while queued: don't disturb another tab's index
            yield line(cancelled=True, sources=list(indexed_urls) if active_session == session else [])
            return
        reset = active_session != session
        indexed_urls.clear()
        active_session = None
        cancelled = False
        try:
            for step in rag.process_urls(urls, session, reset, refresh):
                if job.cancelled.is_set():
                    cancelled = True
                    break
                yield line(**step) if isinstance(step, dict) else line(step=step)
        except Exception:
            log.exception("processing failed")
            yield line(error="Couldn't load those pages. Check that each URL opens in a browser without a login, then try again.", failed=urls)
            return
        # the URL loader skips pages it can't fetch without raising, so check which pages produced passages
        loaded = [u for u in urls if rag.vector_store.get(where={"source": u}, limit=1)["ids"]]
        failed = [u for u in urls if u not in loaded]
        if loaded:
            # keep what finished indexing, so a cancelled run resumes where it stopped
            active_session = session
            indexed_urls.extend(loaded)
        if cancelled:
            yield line(cancelled=True, sources=loaded)
        elif not loaded:
            yield line(error="Couldn't load those pages. Check that each URL opens in a browser without a login, then try again.", failed=failed)
        else:
            yield line(done=True, sources=loaded, failed=failed)

    return locked_stream("process", stream)


@app.post("/api/ask")
def ask(req: AskRequest):
    question = req.question.strip()
    if not question:
        raise HTTPException(422, "Type a question first.")
    if not indexed_urls:
        raise HTTPException(409, "No pages are indexed yet. Add URLs and process them first.")

    session = str(req.session) if req.session else None
    urls = list(indexed_urls) if req.sources is None else req.sources
    previous = research.turn(session, req.previous) if session and req.previous else None
    if previous and previous["sources"] != urls:
        previous = None

    def stream(job):
        # newline-delimited JSON: {"step": ...} as each real stage starts, then {"result": ...} or {"error": ...}
        if active_session != session or indexed_urls != urls:
            yield line(error="The active sources changed. Reopen your saved session and retry.")
            return
        start = time.perf_counter()
        result = None
        try:
            for kind, value in rag.compare_sources_steps(question, urls, previous, req.reranker, req.cache):
                if job.cancelled.is_set():
                    break
                if kind == "step":
                    yield line(step=value)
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
            if not os.environ.get("GROQ_API_KEY"):
                yield line(error="No Groq API key is set. Add GROQ_API_KEY to .env, then restart the server.")
            else:
                yield line(error="The comparison failed. Check your connection and the server log, then ask again.")
            return
        if job.cancelled.is_set() or result is None:
            yield line(cancelled=True)
            return

        summary = MODEL_SOURCES_BLOCK.sub("", result["summary"]).strip().replace("\u202f", " ")
        answer = {
            "summary": summary,
            "question": question,
            "summary_html": ESCAPED_BR.sub("<br>", md.render(summary)),
            "summary_unquoted_numbers": rag.unquoted_summary_numbers(summary, result["findings"]),
            "findings": result["findings"],
            "sources": result["sources"],
            "sizes": research.sizes(result["sources"]),
            "seconds": round(time.perf_counter() - start, 1),
            "cached": result.get("cached"),
            "source_info": result.get("source_info"),  # metadata and duplicate links, "unknown" when absent  # set when the semantic cache reused an earlier answer
        }
        if session:
            answer["id"] = research.save(session, answer)
        yield line(result=answer)

    return locked_stream("ask", stream)


# ---------- research library ----------

@contextmanager
def library_change():
    """Deletions wait briefly for a running analysis instead of racing it."""
    if not index_lock.acquire(timeout=5):
        raise HTTPException(409, "An analysis is running. Try again when it finishes.")
    try:
        yield
    finally:
        index_lock.release()


@app.get("/api/library")
def session_library(q: Annotated[str, Query(max_length=200)] = "",
                    sort: Literal["updated", "created", "title"] = "updated",
                    direction: Literal["desc", "asc"] = "desc", folder: str | None = None):
    return research.library(q, sort, direction, folder)


@app.get("/api/library/compare")
def compare_saved(a: UUID, b: UUID):
    try:
        return research.compare_sessions(str(a), str(b))
    except research.NotFound as exc:
        raise HTTPException(404, "Saved session unavailable.") from exc


@app.get("/api/sessions/{session}")
def saved_session(session: UUID):
    try:
        return research.session_detail(str(session))
    except research.NotFound as exc:
        raise HTTPException(404, "Saved session unavailable.") from exc


@app.patch("/api/sessions/{session}")
def edit_session(session: UUID, changes: SessionUpdate):
    try:
        research.update_session(str(session), changes.title, changes.pinned, changes.folder)
        return research.session_detail(str(session))
    except research.NotFound as exc:
        raise HTTPException(404, "Saved session unavailable.") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.delete("/api/sessions/{session}", status_code=204)
def remove_session(session: UUID):
    global active_session
    with library_change():
        try:
            research.delete_session(str(session))
        except research.NotFound as exc:
            raise HTTPException(404, "Saved session unavailable.") from exc
        if active_session == str(session):
            active_session = None
            indexed_urls.clear()


@app.get("/api/files")
def file_library():
    active = set(indexed_urls)
    return [dict(f, active=f["source"] in active) for f in research.files()]


@app.delete("/api/files/{key}/{name}", status_code=204)
@app.delete("/api/pdfs/{key}/{name}", status_code=204)
def remove_file(request: Request, key: str, name: str):
    kind = request.url.path.split("/")[2]
    source = f"/api/{kind}/{key}/{quote(name, safe='')}"
    with library_change():
        if source in indexed_urls:
            raise HTTPException(409, "This file is in the current workspace. Remove it from the sources first.")
        try:
            research.delete_file(source)
        except research.NotFound as exc:
            raise HTTPException(404, "File unavailable.") from exc
        except research.InUse as exc:
            raise HTTPException(409, str(exc)) from exc


@app.get("/api/preview")
def document_preview(source: Annotated[str, Query(min_length=1, max_length=2048)], session: UUID | None = None,
                     location: Annotated[str, Query(max_length=300)] = "",
                     quote: Annotated[str, Query(max_length=2000)] = ""):
    result = preview.build(source, str(session) if session else None, location, quote)
    if result is None:
        raise HTTPException(404, "No saved text for this source. Analyze it again to preview it.")
    return result
