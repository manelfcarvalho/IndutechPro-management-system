"""Run with python -m scripts.benchmark in a fresh process. Only synthetic data."""

from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from database.db_manager import DatabaseManager
from database.office import Query, read


def measure(label, action, iterations=25):
    action()
    samples = []
    for _ in range(iterations):
        start = perf_counter()
        action()
        samples.append((perf_counter() - start) * 1000)
    print(f"{label} · median {median(samples):.3f} ms ({iterations} runs)")


def main():
    if DatabaseManager._instance is not None:
        raise RuntimeError("Run in a separate process")
    with TemporaryDirectory() as tmp:
        db = DatabaseManager(str(Path(tmp) / "database" / "synthetic.db"))
        try:
            with db.get_connection() as conn:
                conn.executemany(
                    """INSERT INTO repairs(client,description,total,date,device_imei,problem_summary)
                VALUES(?,?,?,?,?,?)""",
                    (
                        (
                            f"Empresa {i % 2000}",
                            "Diagnóstico da alimentação",
                            i % 250,
                            f"2026-01-{i % 28 + 1:02d}",
                            f"SN-{i % 2500:05d}",
                            "Fonte",
                        )
                        for i in range(10000)
                    ),
                )
                conn.commit()
                measure(
                    "Serial (4 matches)",
                    lambda: conn.execute(
                        "SELECT id,date FROM repairs WHERE upper(trim(device_imei))=? ORDER BY date DESC,id DESC LIMIT 10",
                        ("SN-00456",),
                    ).fetchall(),
                )
            for q in (Query("clients"), Query("clients", "SN-00456"), Query("clients", "alimentacao")):
                measure(q.term or "Page 1", lambda: read(db, q), 10)
        finally:
            db.close_connection()


if __name__ == "__main__":
    main()
