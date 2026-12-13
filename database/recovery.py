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
    db._clean_old_backups(str(base / "backups"))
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
