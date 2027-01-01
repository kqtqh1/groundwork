import sqlite3
from contextlib import closing
from unittest import TestCase

from groundwork.run_search import find_runs


class FindRunsTests(TestCase):
    def test_matches_part_of_the_name_newest_first(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE benchmark_runs (id TEXT, name TEXT, created TEXT)")
            db.executemany("INSERT INTO benchmark_runs VALUES (?, ?, ?)", [
                ("a", "hybrid baseline", "2026-12-01"), ("b", "dense only", "2026-12-02"), ("c", "hybrid rerank", "2026-12-03")])
            self.assertEqual([run[0] for run in find_runs(db, "hybrid")], ["c", "a"])
            self.assertEqual(find_runs(db, "missing"), [])
