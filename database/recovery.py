"""Cópias SQLite verificadas. Nunca substituir o ficheiro de uma ligação ativa."""

import shutil
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

SCHEMA = {
    "clients": {"id", "name", "phone", "address", "nif"},
    "repairs": {"id", "client", "description", "date", "used_parts", "total", "client_id", "payment_status"},
    "components": {"id", "code", "qty", "name", "price"},
    "settings": {"key", "value"},
}


def validate(conn):
    if conn.execute("PRAGMA integrity_check").fetchall()[0][0] != "ok":
        raise ValueError("Base de dados danificada")
    if conn.execute("PRAGMA user_version").fetchone()[0] > 1:
        raise ValueError("Atualize a aplicação antes de restaurar esta cópia.")
    for table, fields in SCHEMA.items():
        if not fields.issubset({r[1] for r in conn.execute(f"PRAGMA table_info({table})")}):
            raise ValueError(f"Formato incompatível em {table}")
    return tuple(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in SCHEMA)


def inspect_backup(path):
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as source:
        return validate(source)


def backup(db, full=False):
    base = Path(db.db_path).parent
    if base.name == "database":
        base = base.parent
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S-%f")
    folder = base / "backups"
    if full:
        folder /= "completa_" + stamp
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"backup_loja_{stamp}.db"
    with db.get_connection() as source, closing(sqlite3.connect(target)) as dest:
        if source.in_transaction:
            raise RuntimeError("Existem alterações por guardar")
        source.backup(dest)
        validate(dest)
        if full:
            for name in ("components", "datasheets", "repairs"):
                src = base / "assets" / name
                if src.is_dir():
                    shutil.copytree(src, folder / "assets" / name)
    db.last_backup = str(target)
    return target


def restore(db, path, expected=None):
    path = Path(path).resolve()
    if path.suffix.lower() != ".db" or path.samefile(db.db_path):
        raise ValueError("Selecione uma cópia diferente da base em uso")
    with db._connection_lock, TemporaryDirectory() as temp:
        stage = Path(temp) / "database" / "stage.db"
        stage.parent.mkdir()
        with (
            closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as src,
            closing(sqlite3.connect(stage)) as dest,
        ):
            src.backup(dest)
            counts = validate(dest)
            if not any(counts[:3]) or (expected is not None and counts != expected):
                raise ValueError("Cópia vazia ou alterada")
        # Aplicar migrações na cópia sem alterar o singleton da aplicação.
        candidate = object.__new__(type(db))
        try:
            candidate.__init__(str(stage))
            with candidate.get_connection() as source, db.get_connection() as live:
                if validate(source) != counts:
                    raise ValueError("A migração alterou as contagens")
                backup(db, full=True)
                # O backup SQLite escreve o destino numa única transação.
                source.backup(live, progress=abort_busy)
        finally:
            candidate.close_connection()


def abort_busy(status, remaining, total):
    if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
        raise RuntimeError("Feche os outros postos antes do restauro.")


def backup_folder(db):
    base = Path(db.db_path).parent
    return (base.parent if base.name == "database" else base) / "backups"


def managed_files(db):
    import re

    folder = backup_folder(db) / "automaticas"
    if folder.is_symlink():
        raise ValueError("A pasta de cópias automáticas é uma ligação.")
    return sorted(
        (
            p
            for p in folder.glob("backup_loja_*.db")
            if not p.is_symlink()
            and p.is_file()
            and re.fullmatch(r"backup_loja_\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d-\d{6}\.db", p.name)
        ),
        reverse=True,
    )


def usage(db):
    files = managed_files(db)
    return len(files), sum(f.stat().st_size for f in files), files[0].stat().st_mtime if files else None


def automatic(db):
    """Only rotate verified automatic copies. Never prune manual or pre-upgrade backups."""
    from database.preferences import BACKUPS, read

    limits = read(db, BACKUPS)
    count = max(1, int(limits["backup_count"]))
    budget = max(1, int(limits["backup_mib"])) * 1024**2
    folder = backup_folder(db) / "automaticas"
    if folder.is_symlink():
        raise ValueError("Verifique a pasta de cópias automáticas.")
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / datetime.now().strftime("backup_loja_%Y-%m-%d_%H-%M-%S-%f.db")
    with TemporaryDirectory(dir=folder) as temp:
        stage = Path(temp) / "copy.db"
        # Separate SQLite reader so the backup and integrity check do not lock the UI connection.
        with (
            closing(sqlite3.connect(Path(db.db_path).resolve().as_uri() + "?mode=ro", uri=True)) as src,
            closing(sqlite3.connect(stage)) as dest,
        ):
            src.backup(dest, pages=256)
            dest.execute("PRAGMA journal_mode=DELETE")
            counts = validate(dest)
        stage.replace(target)
    db.last_backup = str(target)
    if not any(counts[:3]):
        return target
    remaining = budget - target.stat().st_size
    kept = 1
    for old in managed_files(db):
        if old == target:
            continue
        size = old.stat().st_size
        if kept < count and remaining >= size:
            remaining -= size
            kept += 1
        else:
            old.unlink()
    return target
