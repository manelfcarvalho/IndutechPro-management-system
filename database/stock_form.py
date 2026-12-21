"""Validate the part form and commit with an optimistic concurrency check."""

import sqlite3
from decimal import Decimal
from pathlib import Path
from shutil import copyfile
from uuid import uuid4

from database.pricing import money, quantity


MAX_UNITS = 999_999_999


def datasheet_path(db, stored):
    """Relative paths in Windows installations use backslashes even on a copied drive."""
    path = Path(stored)
    if path.is_absolute():
        return path
    return Path(db.db_path).parent.parent / str(stored).replace("\\", "/")


def units(text, name):
    text = str(text).strip()
    if not text.isdecimal() or len(text) > 9:
        raise ValueError(f"{name} · indique um número inteiro de 0 a 999 999 999.")
    return int(text)


def sale_price(cost, margin):
    cost = quantity(cost, "Preço de compra")
    margin = quantity(margin, "Margem")
    return money(Decimal(str(cost)) * (1 + Decimal(str(margin)) / 100))


def values(fields, original=None):
    data = {key: fields[key].strip() for key in ("code", "name", "family", "supplier", "supplier_ref", "location")}
    if not data["code"] or not data["name"]:
        raise ValueError("Preencha o código e o nome do componente.")
    data["qty"] = units(fields["qty"], "Stock")
    data["preco_compra"] = quantity(fields["preco_compra"], "Compra")
    data["price"] = quantity(fields["price"], "Venda")
    if original:
        for key in ("price", "preco_compra"):
            if quantity(fields[key], key) == (original[key] or 0):
                data[key] = original[key]
    return data


def save(db, fields, original=None, pdf=None):
    data = values(fields, original)
    copied = None
    try:
        if pdf:
            source = Path(pdf)
            if source.suffix.lower() != ".pdf":
                raise ValueError("Selecione uma ficha em PDF.")
            with source.open("rb") as stream:
                if not stream.read(5) == b"%PDF-":
                    raise ValueError("A ficha selecionada não é um PDF válido.")
            relative = Path("assets", "datasheets", uuid4().hex + ".pdf")
            copied = Path(db.db_path).parent.parent / relative
            copied.parent.mkdir(exist_ok=True, parents=True)
            copyfile(source, copied)
            data["datasheet_path"] = str(relative)
        with db.get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if original:
                key = original["id"]
                if db.get_component_by_id(key) != original:
                    raise ValueError("O componente ou o stock mudou entretanto. Reabra a ficha para confirmar os valores.")
                db.prepare_code_change(conn, original, data["code"])
                columns = ", ".join(f"{key}=?" for key in data)
                conn.execute(f"UPDATE components SET {columns} WHERE id=?", (*data.values(), key))
            else:
                columns = ", ".join(data)
                marks = ", ".join("?" for _ in data)
                key = conn.execute(
                    f"INSERT INTO components ({columns}) VALUES ({marks})", tuple(data.values())
                ).lastrowid
            conn.commit()
            return key
    except Exception as exc:
        if copied:
            copied.unlink(missing_ok=True)
        if isinstance(exc, sqlite3.IntegrityError) and "components.code" in str(exc):
            raise ValueError("Já existe um componente com esse código.") from exc
        raise


def set_margin(db, text, *, reprice=False):
    """Keep the default and optional catalogue update in one transaction."""
    margin = quantity(text, "Margem")
    sale_price(1, margin)
    with db.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('default_margin', ?)", (str(margin),))
        changed = 0
        if reprice:
            conn.create_function("suggested_price", 1, lambda cost: sale_price(cost, margin))
            try:
                changed = conn.execute(
                    "UPDATE components SET price=suggested_price(preco_compra) "
                    "WHERE preco_compra>0 AND suggested_price(preco_compra)>0 AND price<>suggested_price(preco_compra)"
                ).rowcount
            finally:
                conn.create_function("suggested_price", 1, None)
        conn.commit()
        return changed
