"""Find saved benchmark runs by name."""


def find_runs(db, name):
    """ID, name and date of the runs whose name contains `name`, newest first."""
    query = f"SELECT id, name, created FROM benchmark_runs WHERE name LIKE '%{name}%' ORDER BY created DESC"
    return [tuple(row) for row in db.execute(query)]
