"""In-process registry of long-running jobs, so clients can cancel them by ID.

Work checks `job.cancelled` between stages. A stage already running, such as a
model request, finishes before the job stops.
"""
from threading import Event, Lock
from time import monotonic
from uuid import uuid4

KEEP = 200


class Job:
    def __init__(self, kind):
        self.id = uuid4().hex
        self.kind = kind
        self.cancelled = Event()
        self.state = "running"
        self.started = monotonic()
        self.progress = {}  # stage, done, total: real counts reported by the work
        self.result = None  # e.g. a benchmark run ID
        self.error = None


_jobs: dict[str, Job] = {}
_lock = Lock()


def start(kind):
    job = Job(kind)
    with _lock:
        _jobs[job.id] = job
        # Forget the oldest finished jobs; running ones stay cancellable.
        finished = [j for j in _jobs.values() if j.state != "running"]
        for old in finished[:max(0, len(_jobs) - KEEP)]:
            del _jobs[old.id]
    return job


def finish(job, state="done"):
    job.state = "cancelled" if job.cancelled.is_set() and state == "done" else state


def cancel(job_id):
    """Request cancellation. Returns False for unknown or already finished jobs."""
    job = _jobs.get(job_id)
    if not job or job.state != "running":
        return False
    job.cancelled.set()
    return True


def stopping(kinds=("process", "ask")):
    """True while a cancelled job that uses the index is still winding down."""
    return any(j.kind in kinds and j.state == "running" and j.cancelled.is_set() for j in list(_jobs.values()))


def get(job_id):
    return _jobs.get(job_id)
