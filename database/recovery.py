"""Cópias SQLite verificadas. Nunca substituir o ficheiro de uma ligação ativa."""

import re
import shutil
from uuid import uuid4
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
    folder = backup_folder(db)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S-%f")
    name = f"backup_loja_{stamp}.db"
    target = folder / ("completa_" + stamp) / name if full else folder / name
    # Publish a full backup only after every attachment has been copied.
    with TemporaryDirectory(dir=folder) as temp:
        stage = Path(temp) / "copy"
        stage.mkdir()
        with db.get_connection() as source, closing(sqlite3.connect(stage / name)) as dest:
            if source.in_transaction:
                raise RuntimeError("Existem alterações por guardar")
            source.backup(dest)
            validate(dest)
        if full:
            for kind in ("components", "datasheets", "repairs"):
                src = folder.parent / "assets" / kind
                if src.is_dir():
                    shutil.copytree(src, stage / "assets" / kind)
            stage.rename(target.parent)
        else:
            (stage / name).replace(target)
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
    return snapshots(backup_folder(db) / "automaticas")


def snapshots(folder):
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
    rotate(target, count, budget)
    return target


def rotate(target, count, budget):
    remaining = budget - target.stat().st_size
    kept = 1
    for old in snapshots(target.parent):
        if old == target:
            continue
        size = old.stat().st_size
        if kept < count and remaining >= size:
            remaining -= size
            kept += 1
        else:
            old.unlink()


class SecondaryError(Exception):
    """The local snapshot is safe, only the secondary write failed."""


def destination(db):
    # Machine-specific. Never accept a path supplied by a restored SQLite file.
    config = backup_folder(db) / "destino.txt"
    try:
        folder = Path(config.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    if not folder.is_absolute() or not re.fullmatch(r"IndutechPro-[a-f0-9]{32}", folder.name):
        raise ValueError("Volte a escolher a pasta secundária.")
    return folder


def configure_destination(db, selected):
    local = backup_folder(db)
    config = local / "destino.txt"
    if selected is None:
        config.unlink(missing_ok=True)
        return
    parent = Path(selected).resolve(strict=True)
    if (
        not parent.is_dir()
        or parent.is_relative_to(local.resolve())
        or parent.is_relative_to(local.parent.resolve() / "assets")
    ):
        raise ValueError("Escolha outra pasta fora das cópias locais e dos anexos.")
    local.mkdir(parents=True, exist_ok=True)
    # A unique directory isolates retention from other PCs and existing files.
    folder = parent / ("IndutechPro-" + uuid4().hex)
    folder.mkdir()
    try:
        with TemporaryDirectory(dir=local) as tmp:
            stage = Path(tmp) / "destino.txt"
            stage.write_text(str(folder), encoding="utf-8")
            stage.replace(config)
    except Exception:
        folder.rmdir()
        raise
    return folder


def check_folder(folder):
    if folder.is_symlink() or not folder.is_dir() or folder.resolve() != folder:
        raise OSError("Pasta secundária indisponível. Verifique a ligação ao disco ou à pasta sincronizada.")


def scheduled(db):
    local = automatic(db)
    try:
        folder = destination(db)
        if folder:
            check_folder(folder)
            target = folder / local.name
            with TemporaryDirectory(dir=folder) as temp:
                stage = Path(temp) / "copy.tmp"
                shutil.copyfile(local, stage)
                counts = inspect_backup(stage)
                stage.replace(target)
            if any(counts[:3]):
                from database.preferences import BACKUPS, read

                limits = read(db, BACKUPS)
                rotate(target, max(1, int(limits["backup_count"])), max(1, int(limits["backup_mib"])) * 1024**2)
    except Exception as error:
        raise SecondaryError(f"Cópia local guardada. Falha na segunda localização. {error}") from error
    return local


def history(db):
    local = backup_folder(db)
    records = []

    def add(path, kind):
        if path.is_symlink() or path.parent.is_symlink():
            return
        try:
            info = path.stat()
        except FileNotFoundError:
            return
        if path.is_file():
            records.append((info.st_mtime, kind, info.st_size, path))

    for path in managed_files(db):
        add(path, "Automática")
    for path in local.glob("backup_loja_*.db"):
        add(path, "Local")
    for path in local.glob("completa_*/backup_loja_*.db"):
        add(path, "Completa")
    folder = error = None
    try:
        folder = destination(db)
        if folder:
            check_folder(folder)
            for path in snapshots(folder):
                add(path, "Secundária")
    except (OSError, ValueError) as exc:
        error = str(exc)
    return sorted(records, reverse=True), folder, error
