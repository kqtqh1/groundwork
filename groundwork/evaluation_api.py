"""Benchmark routes: the evaluation page, benchmark jobs, run history and exports."""
import csv
import io
import json
import logging
import time
from pathlib import Path
from threading import Thread
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from groundwork import evaluation
from groundwork import jobs
from groundwork import research

router = APIRouter()
log = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).resolve().parents[1] / "static"


@router.get("/evaluation", include_in_schema=False)
def evaluation_page():
    return FileResponse(STATIC_DIR / "evaluation.html")


class RunRename(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=research.MAX_TITLE)]


@router.get("/api/evaluation")
def evaluation_results():
    """The latest completed benchmark from history, or the dataset before the first run."""
    return research.run() or evaluation.preview()


@router.post("/api/evaluation", status_code=202)
def evaluate(generate: bool = False, split: Literal["all", "dev", "test"] = "all", rerank: bool = False):
    """Start a benchmark job. Poll GET /api/evaluation/jobs/{job} for progress."""
    if not evaluation.running.acquire(blocking=False):
        raise HTTPException(409, "A benchmark is already running. Wait for it or cancel it.")
    try:
        job = jobs.start("benchmark")
    except BaseException:
        evaluation.running.release()
        raise

    def report_progress(**update):
        job.progress = dict(update, elapsed_s=round(time.monotonic() - job.started, 1))

    def work():
        state = "failed"
        try:
            report = evaluation.benchmark(generate, None if split == "all" else split,
                                          cancelled=job.cancelled.is_set, progress=report_progress, rerank=rerank)
            research.save_run(job.id, report)
            job.result = job.id
            state = report["status"]
        except Exception as exc:
            log.exception("benchmark failed")
            job.error = "Benchmark failed. Check the embedding model, Groq settings and server log."
            # keep a record of the failure; the last completed run stays the default view
            research.save_run(job.id, dict(status="failed", split=split, config=evaluation.config(generate, rerank=rerank)), error=type(exc).__name__)
        finally:
            jobs.finish(job, state)
            evaluation.running.release()

    try:
        Thread(target=work, name=f"benchmark-{job.id[:8]}", daemon=True).start()
    except BaseException:
        # the thread never took ownership of the lock
        jobs.finish(job, "failed")
        evaluation.running.release()
        raise
    return {"job": job.id}


@router.get("/api/evaluation/active")
def active_benchmark():
    """The running benchmark job, so a reloaded dashboard can reattach to it."""
    job = next((j for j in list(jobs._jobs.values()) if j.kind == "benchmark" and j.state == "running"), None)
    return {"job": job.id if job else None}


@router.get("/api/evaluation/jobs/{job_id}")
def benchmark_progress(job_id: str):
    job = jobs.get(job_id)
    if not job or job.kind != "benchmark":
        raise HTTPException(404, "Unknown benchmark job.")
    progress = dict(job.progress)
    done, total, elapsed = progress.get("done", 0), progress.get("total", 0), time.monotonic() - job.started
    # estimate only from measured per-case time, after a few cases
    remaining = round(elapsed / done * (total - done), 1) if job.state == "running" and done >= 3 and total else None
    return dict(state=job.state, run=job.result, error=job.error, stage=progress.get("stage"), done=done, total=total,
                elapsed_s=round(elapsed, 1), remaining_s=remaining)


@router.get("/api/evaluation/runs")
def benchmark_runs(model: str | None = None, since: str | None = None, until: str | None = None):
    return research.runs(model, since, until)


@router.get("/api/evaluation/runs/{run_id}")
def benchmark_run(run_id: str):
    report = research.run(run_id)
    if not report:
        raise HTTPException(404, "Benchmark run unavailable.")
    return report


@router.patch("/api/evaluation/runs/{run_id}")
def rename_benchmark(run_id: str, change: RunRename):
    try:
        research.rename_run(run_id, change.name)
    except research.NotFound as exc:
        raise HTTPException(404, "Benchmark run unavailable.") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return research.run(run_id)


@router.delete("/api/evaluation/runs/{run_id}", status_code=204)
def delete_benchmark(run_id: str):
    try:
        research.delete_run(run_id)
    except research.NotFound as exc:
        raise HTTPException(404, "Benchmark run unavailable.") from exc


CSV_FIELDS = ["id", "split", "category", "scenario", "difficulty", "language", "question", "expected_classification",
              "answerable", *[f"{m}_{k}" for m in evaluation.MODES for k in ("recall", "precision", "hit", "rr", "ndcg", "ms")],
              "predicted", "verified_rate", "abstention_correct", "classification_correct", "generation_ms", "tokens"]


@router.get("/api/evaluation/runs/{run_id}/export")
def export_benchmark(run_id: str, format: Literal["json", "csv"] = "json"):
    report = research.run(run_id)
    if not report:
        raise HTTPException(404, "Benchmark run unavailable.")
    name = f"groundwork-benchmark-{run_id[:8]}.{format}"
    headers = {"Content-Disposition": f'attachment; filename="{name}"'}
    if format == "json":
        return Response(json.dumps(report, indent=1), media_type="application/json", headers=headers)
    out = io.StringIO()
    writer = csv.DictWriter(out, CSV_FIELDS, extrasaction="ignore")
    writer.writeheader()
    for row in report["rows"]:
        flat = dict(row)
        for mode in evaluation.MODES:
            flat.update({f"{mode}_{k}": v for k, v in (row.get(mode) or {}).items()}, **{f"{mode}_ms": row.get(mode + "_ms")})
        flat.update(row.get("answer") or {})
        writer.writerow({k: ("" if flat.get(k) is None else flat.get(k)) for k in CSV_FIELDS})
    return Response(out.getvalue(), media_type="text/csv", headers=headers)
