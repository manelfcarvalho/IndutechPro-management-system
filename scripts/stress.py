"""Run in a separate process with python -m scripts.stress. Only temporary synthetic data."""

import os
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from database import recovery
from database.db_manager import DatabaseManager
from database.office import Query, overview, read

JOBS = 10_000
CLIENTS = 2_000
CYCLES = 2_000


def register(db, number):
    client = number % CLIENTS
    return db.add_repair_with_stock_update(
        f"Empresa {client}",
        f"{client:09}",
        "",
        "",
        "Diagnóstico da alimentação",
        "1:1,2:2",
        50,
        [(1, 1), (2, 2)],
        problem_summary="Fonte",
        device_imei=f"SN-{number:05}",
        clear_draft=True,
    )


def crash_before_commit(path):
    # The child has already changed stock and inserted the repair when pricing starts.
    db = DatabaseManager(path)
    with patch("database.db_manager.pricing.freeze", side_effect=lambda *args: os._exit(37)):
        register(db, JOBS)


def verify(db):
    with db.get_connection() as conn:
        counts = recovery.validate(conn)
        assert counts[:3] == (CLIENTS, JOBS, 2), counts
        assert [row[0] for row in conn.execute("SELECT qty FROM components ORDER BY id")] == [100, 100]
        assert conn.execute("SELECT count(*) FROM movements").fetchone()[0] == 2 + JOBS * 2 + CYCLES * 2
        assert not conn.execute("""
            SELECT 1 FROM (
                SELECT balance, sum(delta) OVER (PARTITION BY code ORDER BY id) AS expected
                FROM movements
            ) WHERE balance != expected OR balance < 0 LIMIT 1
        """).fetchone()
        assert conn.execute("SELECT sum(total) FROM repairs").fetchone()[0] == JOBS * 50


def main():
    if DatabaseManager._instance is not None or not __debug__:
        raise RuntimeError("Run in a fresh process with assertions enabled")
    with TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "database" / "stress.db")
        db = DatabaseManager(path)
        try:
            db.add_component("A", "Relé", 10, JOBS + 100)
            db.add_component("B", "Fusível", 5, JOBS * 2 + 100)
            start = perf_counter()
            for i in range(JOBS):
                register(db, i)
            print(f"{JOBS} repairs in {perf_counter() - start:.2f} s", flush=True)

            def cycle(i):
                key = 1 + i % 2
                assert db.add_stock_quantity(key, 1) is not None
                assert db.add_stock_quantity(key, -1) is not None

            with ThreadPoolExecutor(max_workers=3) as pool:
                list(pool.map(cycle, range(CYCLES)))
            assert db.add_stock_quantity(1, -101) is None
            verify(db)
            assert read(db, Query("clients", "SN-09999"))[1] == 1
            assert overview(db, 7)["unpaid"] == JOBS * 50
            backup = recovery.automatic(db)
            db.close_connection()
            child = get_context("spawn").Process(target=crash_before_commit, args=(path,))
            child.start()
            child.join(30)
            if child.is_alive():
                child.terminate()
                child.join()
                raise TimeoutError("Crash test timed out")
            assert child.exitcode == 37, child.exitcode
            verify(db)
            # Several writers compete for the last units. Exactly 100 may succeed.
            with ThreadPoolExecutor(max_workers=3) as pool:
                balances = list(pool.map(lambda _: db.add_stock_quantity(2, -1), range(150)))
            assert sorted(value for value in balances if value is not None) == list(range(100))
            assert balances.count(None) == 50
            assert db.get_component_by_id(2)["qty"] == 0
            recovery.restore(db, backup)
            verify(db)
            print(f"{2 * CYCLES} adjustments, crash recovery, backup restore and all balances OK")
        finally:
            db.close_connection()


if __name__ == "__main__":
    main()
