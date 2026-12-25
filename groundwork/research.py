"""Local, single-user research library. No API keys or model state on disk."""
import json
import os
import re
import sqlite3
from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path
from urllib.parse import quote, unquote

from groundwork.documents import extract

DB = Path(os.environ.get("GROUNDWORK_DB") or Path(__file__).resolve().parents[1] / "resources" / "research.sqlite3")
MAX_BYTES = 15 * 1024 * 1024
MAX_TITLE = 120
MAX_FOLDER = 60


class NotFound(LookupError):
    pass


class InUse(ValueError):
    pass


def _base_tables(db):
    # Version 0 databases already have these tables; IF NOT EXISTS keeps them intact.
    db.execute("""CREATE TABLE IF NOT EXISTS turns (
        id INTEGER PRIMARY KEY, session TEXT, question TEXT,
        answer TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP)""")
    db.execute("CREATE TABLE IF NOT EXISTS documents (source TEXT PRIMARY KEY, content BLOB, extracted TEXT)")
    db.execute("""CREATE TABLE IF NOT EXISTS snapshots (
        session TEXT, source TEXT, passages TEXT, PRIMARY KEY(session, source))""")


def _session_metadata(db):
    db.execute("""CREATE TABLE sessions (
        id TEXT PRIMARY KEY, title TEXT NOT NULL, folder TEXT NOT NULL DEFAULT '',
        pinned INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL, updated TEXT NOT NULL)""")
    db.execute("CREATE INDEX turns_session ON turns(session, id)")
    db.execute("CREATE INDEX snapshots_source ON snapshots(source)")
    db.execute("ALTER TABLE documents ADD COLUMN created TEXT")
    rows = db.execute("""SELECT session, MIN(created), MAX(created),
        (SELECT question FROM turns f WHERE f.session = t.session ORDER BY id LIMIT 1)
        FROM turns t WHERE session IS NOT NULL GROUP BY session""").fetchall()
    db.executemany("INSERT INTO sessions(id, title, created, updated) VALUES (?,?,?,?)",
                   [(s, make_title(q or ""), first, last) for s, first, last, q in rows])


def _benchmark_history(db):
    db.execute("""CREATE TABLE benchmark_runs (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, created TEXT NOT NULL, status TEXT NOT NULL,
        dataset_version TEXT, split TEXT, embedding_model TEXT, generation_model TEXT, reranker TEXT,
        config TEXT NOT NULL, summary TEXT NOT NULL, duration_s REAL, input_tokens INTEGER,
        output_tokens INTEGER, cost_usd REAL, error TEXT)""")
    db.execute("CREATE INDEX benchmark_runs_created ON benchmark_runs(created)")
    db.execute("""CREATE TABLE benchmark_results (
        run_id TEXT NOT NULL REFERENCES benchmark_runs(id) ON DELETE CASCADE,
        case_id TEXT NOT NULL, row TEXT NOT NULL, PRIMARY KEY (run_id, case_id))""")


# Append only. Each entry runs once, in its own transaction, and bumps PRAGMA user_version.
MIGRATIONS = [_base_tables, _session_metadata, _benchmark_history]


def migrate(db):
    db.isolation_level = None  # manual transactions, so DDL and the version bump commit together
    try:
        if db.execute("PRAGMA user_version").fetchone()[0] >= len(MIGRATIONS):
            return
        while True:
            # read the version inside the write lock, so concurrent first requests can't both migrate
            db.execute("BEGIN IMMEDIATE")
            try:
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if version >= len(MIGRATIONS):
                    db.execute("COMMIT")
                    return
                MIGRATIONS[version](db)
                db.execute(f"PRAGMA user_version = {version + 1}")
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
    finally:
        db.isolation_level = "DEFERRED"


@contextmanager
def database():
    DB.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DB, timeout=10)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        migrate(db)
        db.row_factory = sqlite3.Row
        with db:
            yield db


FILLER = re.compile(r"^(?:what|how) (?:do|does) (?:these|the|this|both) (?:sources?|pages?|documents?|files?) say (?:about|on) ", re.I)


def make_title(question):
    """A short session title from the first question, without a model call."""
    text = FILLER.sub("", " ".join(question.split())).rstrip("?.!:; ")
    if len(text) > 60:
        text = text[:60].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return (text[:1].upper() + text[1:]) or "Untitled research"


def upload(data, name):
    parts = extract(data, name)
    ext = Path(name).suffix.lower()
    # Retain the original PDF addresses for saved research.
    kind = "pdfs" if ext == ".pdf" else "files"
    key = sha256(data if kind == "pdfs" else ext.encode() + data).hexdigest()
    prefix = f"/api/{kind}/{key}/"
    source = prefix + quote(name, safe="")
    with database() as db:
        old = db.execute("SELECT source FROM documents WHERE source LIKE ?", (prefix + "%",)).fetchone()
        if old:
            return old[0]
        db.execute("INSERT INTO documents(source, content, extracted, created) VALUES (?,?,?,datetime('now'))",
                   (source, data, json.dumps(parts)))
    return source


def sizes(sources):
    if not any(s.startswith("/api/") for s in sources):
        return {}
    placeholders = ",".join("?" for _ in sources)
    with database() as db:
        return dict(db.execute(f"SELECT source,length(content) FROM documents WHERE source IN ({placeholders})", sources))


def document(source, *, original=False):
    column = "content" if original else "extracted"
    with database() as db:
        row = db.execute(f"SELECT {column} FROM documents WHERE source=?", (source,)).fetchone()
    if row:
        if original:
            return row[0]
        parts = json.loads(row[0])
        if parts and isinstance(parts[0], str):  # PDFs uploaded before multi-format support
            return [(f"Page {i}", text) for i, text in enumerate(parts, 1) if text]
        return parts


def snapshot(session, source):
    with database() as db:
        row = db.execute("SELECT passages FROM snapshots WHERE session=? AND source=?", (session, source)).fetchone()
    return json.loads(row[0]) if row else None


def remember(session, source, texts):
    with database() as db:
        db.execute("INSERT OR REPLACE INTO snapshots VALUES (?,?,?)", (session, source, json.dumps(texts)))


def forget(session, source):
    """Drop a saved copy so the next analysis fetches the source again."""
    with database() as db:
        db.execute("DELETE FROM snapshots WHERE session=? AND source=?", (session, source))


def save(session, answer):
    with database() as db:
        cursor = db.execute("INSERT INTO turns(session,question,answer) VALUES (?,?,?)",
                            (session, answer["question"], json.dumps(answer)))
        db.execute("""INSERT INTO sessions(id, title, created, updated) VALUES (?, ?, datetime('now'), datetime('now'))
                      ON CONFLICT(id) DO UPDATE SET updated = excluded.updated""",
                   (session, make_title(answer["question"])))
        return cursor.lastrowid


def sessions():
    with database() as db:
        return [dict(row) for row in db.execute(
            "SELECT session,id,question,created FROM turns ORDER BY id DESC")]


def turn(session, turn_id):
    with database() as db:
        row = db.execute("SELECT answer FROM turns WHERE session=? AND id=?", (session, turn_id)).fetchone()
    return json.loads(row[0]) if row else None


# ---------- session library ----------

def _like(text):
    return "%" + re.sub(r"([\\%_])", r"\\\1", text) + "%"


def _session_sources(db, ids):
    found = {i: [] for i in ids}
    if ids:
        marks = ",".join("?" for _ in ids)
        for session, source in db.execute(f"""SELECT DISTINCT t.session, j.value FROM turns t, json_each(t.answer, '$.sources') j
                                               WHERE t.session IN ({marks}) ORDER BY t.id""", ids):
            found[session].append(source)
    return found


def library(query="", sort="updated", direction="desc", folder=None):
    """Session summaries, pinned first. Matches title, any question, or any source address or file name."""
    # timestamps have one-second resolution, so ties fall back to insertion or latest-answer order
    order = {"updated": "s.updated {0}, latest {0}", "created": "s.created {0}, s.rowid {0}",
             "title": "s.title COLLATE NOCASE {0}"}[sort]
    direction = {"asc": "ASC", "desc": "DESC"}[direction]
    query = " ".join(query.split())
    where, params = [], {}
    if query:
        params.update(p=_like(query), pq=_like(quote(query, safe="")))
        where.append(r"""(s.title LIKE :p ESCAPE '\' OR EXISTS (
            SELECT 1 FROM turns t WHERE t.session = s.id AND (t.question LIKE :p ESCAPE '\' OR EXISTS (
                SELECT 1 FROM json_each(t.answer, '$.sources') j WHERE j.value LIKE :p ESCAPE '\' OR j.value LIKE :pq ESCAPE '\'))))""")
    if folder is not None:
        params["folder"] = folder
        where.append("s.folder = :folder")
    with database() as db:
        rows = [dict(r) for r in db.execute(f"""
            SELECT s.id, s.title, s.folder, s.pinned, s.created, s.updated,
                   (SELECT COUNT(*) FROM turns t WHERE t.session = s.id) AS questions,
                   (SELECT MAX(id) FROM turns t WHERE t.session = s.id) AS latest
            FROM sessions s {"WHERE " + " AND ".join(where) if where else ""}
            ORDER BY s.pinned DESC, {order.format(direction)}, s.id""", params)]
        sources = _session_sources(db, [r["id"] for r in rows])
        folders = [r[0] for r in db.execute("SELECT DISTINCT folder FROM sessions WHERE folder != '' ORDER BY folder COLLATE NOCASE")]
    for row in rows:
        row["pinned"] = bool(row["pinned"])
        row["sources"] = sources[row["id"]]
    return {"sessions": rows, "folders": folders}


def session_detail(session):
    with database() as db:
        row = db.execute("SELECT id, title, folder, pinned, created, updated FROM sessions WHERE id=?", (session,)).fetchone()
        if not row:
            raise NotFound(session)
        turns = []
        for t in db.execute("SELECT id, question, created, answer FROM turns WHERE session=? ORDER BY id", (session,)):
            answer = json.loads(t["answer"])
            statuses = [f["status"] for f in answer.get("findings", [])]
            turns.append(dict(id=t["id"], question=t["question"], created=t["created"], summary=answer.get("summary", ""),
                              sources=answer.get("sources", []),
                              counts={s: statuses.count(s) for s in ("agreed", "conflict", "single")}))
        sources = _session_sources(db, [session])[session]
    return dict(row, pinned=bool(row["pinned"]), turns=turns, sources=sources)


def update_session(session, title=None, pinned=None, folder=None):
    changes = {}
    if title is not None:
        title = " ".join(title.split())
        if not 1 <= len(title) <= MAX_TITLE:
            raise ValueError(f"Titles need 1 to {MAX_TITLE} characters.")
        changes["title"] = title
    if folder is not None:
        folder = " ".join(folder.split())
        if len(folder) > MAX_FOLDER:
            raise ValueError(f"Folder names need at most {MAX_FOLDER} characters.")
        changes["folder"] = folder
    if pinned is not None:
        changes["pinned"] = int(bool(pinned))
    with database() as db:
        if not db.execute("SELECT 1 FROM sessions WHERE id=?", (session,)).fetchone():
            raise NotFound(session)
        if changes:
            sets = ", ".join(f"{k} = :{k}" for k in changes)  # keys come from the fixed names above
            db.execute(f"UPDATE sessions SET {sets} WHERE id = :id", dict(changes, id=session))


def delete_session(session):
    """Delete saved answers, passage snapshots and metadata. Uploaded files stay in the file library."""
    with database() as db:
        found = db.execute("DELETE FROM sessions WHERE id=?", (session,)).rowcount
        found += db.execute("DELETE FROM turns WHERE session=?", (session,)).rowcount
        db.execute("DELETE FROM snapshots WHERE session=?", (session,))
    if not found:
        raise NotFound(session)


def compare_sessions(first, second):
    a, b = session_detail(first), session_detail(second)
    shared = [s for s in a["sources"] if s in b["sources"]]
    return {"sessions": [a, b], "shared_sources": shared}


# ---------- file library ----------

def files():
    """Uploaded files with the number of saved sessions that cite each one."""
    with database() as db:
        rows = db.execute("""
            SELECT d.source, length(d.content) AS size, d.created,
                   (SELECT COUNT(DISTINCT t.session) FROM turns t, json_each(t.answer, '$.sources') j
                    WHERE j.value = d.source) AS sessions
            FROM documents d ORDER BY d.created DESC, d.source""").fetchall()
    return [dict(r, name=unquote(r["source"].rsplit("/", 1)[-1])) for r in rows]


def delete_file(source):
    """Permanently remove an upload that no saved answer cites, with its passage snapshots."""
    with database() as db:
        if not db.execute("SELECT 1 FROM documents WHERE source=?", (source,)).fetchone():
            raise NotFound(source)
        used = db.execute("""SELECT COUNT(DISTINCT t.session) FROM turns t, json_each(t.answer, '$.sources') j
                             WHERE j.value = ?""", (source,)).fetchone()[0]
        if used:
            raise InUse(f"Saved research cites this file in {used} session{'s' if used != 1 else ''}. Delete those sessions first.")
        db.execute("DELETE FROM documents WHERE source=?", (source,))
        db.execute("DELETE FROM snapshots WHERE source=?", (source,))


# ---------- benchmark history ----------

SUMMARY_KEYS = ("summary", "by_category", "by_scenario", "by_language", "by_split", "answers", "usage", "generated", "passages",
                "resources")


def save_run(run_id, report, error=None):
    """Store a finished, cancelled or failed benchmark with its per-case rows."""
    cfg = report.get("config", {})
    usage = report.get("usage") or {}
    with database() as db:
        db.execute("""INSERT INTO benchmark_runs VALUES (?,?,strftime('%Y-%m-%d %H:%M:%S','now'),?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (run_id, report.get("name") or f"{cfg.get('embedding_model', 'Run')} · {report.get('split', 'all')}",
                    report.get("status", "failed"), cfg.get("dataset_version"), report.get("split"),
                    cfg.get("embedding_model"), cfg.get("generation_model"), cfg.get("reranker"), json.dumps(cfg),
                    json.dumps({k: report.get(k) for k in SUMMARY_KEYS}), report.get("duration_s"),
                    usage.get("input_tokens"), usage.get("output_tokens"), usage.get("cost_usd"), error))
        db.executemany("INSERT INTO benchmark_results VALUES (?,?,?)",
                       [(run_id, row["id"], json.dumps(row)) for row in report.get("rows", [])])


def _run_row(row):
    run = dict(row)
    run["config"] = json.loads(run["config"])
    summary = json.loads(run.pop("summary"))
    run["summary"] = summary.get("summary")
    run["answers"] = summary.get("answers")
    run["resources"] = summary.get("resources")
    run["by_language"] = summary.get("by_language")
    return run


def runs(model=None, since=None, until=None):
    where, params = [], []
    # dates are inclusive whole days: until=2026-12-16 includes runs from that day
    for clause, value in (("embedding_model = ?", model), ("created >= ?", since), ("created < date(?, '+1 day')", until)):
        if value:
            where.append(clause)
            params.append(value)
    with database() as db:
        rows = db.execute(f"""SELECT id, name, created, status, dataset_version, split, embedding_model, generation_model,
                                     reranker, config, summary, duration_s, input_tokens, output_tokens, cost_usd, error
                              FROM benchmark_runs {"WHERE " + " AND ".join(where) if where else ""}
                              ORDER BY created DESC, rowid DESC""", params).fetchall()
    return [_run_row(r) for r in rows]


def run(run_id=None):
    """A full report by ID, or the latest completed run when no ID is given."""
    with database() as db:
        row = db.execute("SELECT * FROM benchmark_runs WHERE id = ?" if run_id else
                         "SELECT * FROM benchmark_runs WHERE status = 'done' ORDER BY created DESC, rowid DESC LIMIT 1",
                         (run_id,) if run_id else ()).fetchone()
        if not row:
            return None
        results = [json.loads(r[0]) for r in db.execute("SELECT row FROM benchmark_results WHERE run_id = ? ORDER BY rowid", (row["id"],))]
    report = dict(row)
    report["config"] = json.loads(report["config"])
    report.update(json.loads(report.pop("summary")))
    report["rows"] = results
    report["time"] = report["created"]
    return report


def rename_run(run_id, name):
    name = " ".join(name.split())
    if not 1 <= len(name) <= MAX_TITLE:
        raise ValueError(f"Names need 1 to {MAX_TITLE} characters.")
    with database() as db:
        if not db.execute("UPDATE benchmark_runs SET name = ? WHERE id = ?", (name, run_id)).rowcount:
            raise NotFound(run_id)


def delete_run(run_id):
    with database() as db:
        db.execute("DELETE FROM benchmark_results WHERE run_id = ?", (run_id,))
        if not db.execute("DELETE FROM benchmark_runs WHERE id = ?", (run_id,)).rowcount:
            raise NotFound(run_id)
