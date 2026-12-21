"""Validate the entire workbook selection before applying a single batch."""

import math
import re
import unicodedata
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook

from database import pricing, stock_form
from database.excel_export import CLIENTS, REPAIRS, STOCK

SHEETS = {"clients": ("Clientes", CLIENTS), "components": ("Stock", STOCK), "repairs": ("Reparacoes", REPAIRS)}
ALIASES = {
    "clients": {"telefone": "phone"},
    "components": {
        "nome": "name",
        "custo": "preco_compra",
        "supplier ref": "supplier_ref",
        "minimo": "minimum",
        "stock": "qty",
        "qtd": "qty",
        "preco de compra": "preco_compra",
        "preco de venda": "price",
    },
}
IDENTIFIERS = {"phone", "nif", "code", "supplier_ref", "device_imei", "warranty_number", "invoice_ref"}


def normalize(text):
    return "".join(
        c
        for c in unicodedata.normalize("NFD", str(text).strip().lower().replace("_", " "))
        if not unicodedata.combining(c)
    )


def headers(row, table):
    title, mapping = SHEETS[table]
    lookup = {normalize(label): key for key, name in mapping.items() for label in (key, name)}
    lookup.update(ALIASES.get(table, {}))
    keys = []
    for cell in row:
        label = normalize(cell.value or "")
        key = lookup.get(label)
        if table == "repairs" and key is None:
            key = label or None
        if key and key in keys:
            raise ValueError(f"{title} · coluna repetida: {cell.value}.")
        keys.append(key)
    required = {"clients": ("phone", "name"), "components": ("code", "name"), "repairs": tuple(mapping)}[table]
    missing = [mapping[key] for key in required if key not in keys]
    if missing:
        if table == "repairs":
            raise ValueError(
                "Esta folha não contém o histórico completo. Use uma exportação recente ou restaure uma cópia SQLite."
            )
        raise ValueError(f"{title} · faltam colunas: {', '.join(missing)}.")
    return keys


def read_row(keys, cells):
    data = {}
    for key, cell in zip(keys, cells):
        if not key or cell.value is None:
            continue
        if cell.data_type in ("f", "e", "b"):
            raise ValueError(f"{cell.coordinate} · use um valor, sem fórmulas, erros ou valores lógicos.")
        value = cell.value
        if isinstance(value, date):
            if key not in ("date", "paid_at", "due_date", "warranty_until"):
                raise ValueError(f"{cell.coordinate} · guarde a referência como texto.")
            value = value.isoformat().replace("T", " ")
        if isinstance(value, (int, float)):
            if key in IDENTIFIERS or key.startswith("codigo "):
                if not float(value).is_integer() or len(str(abs(int(value)))) > 15:
                    raise ValueError(f"{cell.coordinate} · guarde o identificador como texto.")
                value = str(int(value))
                if re.fullmatch("0+", cell.number_format):
                    value = value.zfill(len(cell.number_format))
            else:
                value = format(Decimal(str(value)), "f")
        text = str(value).strip()
        if text:
            data[key] = text
    return data


def number(value, label):
    if not re.fullmatch(r"[0-9]+(?:[.,][0-9]+)?", value):
        raise ValueError(f"{label} · indique um número não negativo, por exemplo 12,50.")
    parsed = pricing.quantity(value, label)
    if parsed == 0 and Decimal(value.replace(",", ".")) != 0:
        raise ValueError(f"{label} · valor fora do intervalo permitido.")
    return parsed


def units(text, label):
    return stock_form.units(re.sub(r"[.,]0+$", "", text), label)


def same_value(left, right):
    """Excel stores 15 significant digits. Ignore only serialization noise, including saved part prices."""
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(same_value(left[k], right[k]) for k in left)
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(same_value(a, b) for a, b in zip(left, right))
    if isinstance(left, (float, int)) and isinstance(right, (float, int)):
        return math.isclose(left, right, rel_tol=5e-15, abs_tol=0)
    return left == right


class Duplicate(ValueError):
    pass


@dataclass
class Plan:
    table: str
    revision: tuple
    inserts: list = field(default_factory=list)
    updates: list = field(default_factory=list)
    unchanged: int = 0
    duplicates: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    changes: list = field(default_factory=list)

    @property
    def ready(self):
        return not (self.duplicates or self.errors) and bool(self.inserts or self.updates)

    def add(self, line, label, values, previous):
        if previous is None:
            self.inserts.append(values)
            self.changes.append(f"Linha {line} · Novo · {label}")
            return
        delta = {key: value for key, value in values.items() if not same_value(previous[key], value)}
        if not delta:
            self.unchanged += 1
            return
        self.updates.append((previous["id"], delta))
        mapping = SHEETS[self.table][1]
        detail = " · ".join(
            f"{mapping[key]}: {previous[key] if previous[key] is not None else '—'} → {v}" for key, v in delta.items()
        )
        self.changes.append(f"Linha {line} · {label} · {detail}")


def revision(conn):
    return (id(conn), conn.total_changes, conn.execute("PRAGMA data_version").fetchone()[0])


def unique(seen, field, value, line):
    if value:
        first = seen.setdefault((field, value), line)
        if first != line:
            raise Duplicate(f"{field} repetido na linha {first}.")


def clients(conn):
    rows = {r["id"]: r for r in conn.execute("SELECT id,name,phone,nif,address FROM clients")}
    phones = {r["phone"]: r for r in rows.values()}
    nifs = defaultdict(list)
    for r in rows.values():
        if r["nif"]:
            nifs[r["nif"]].append(r)
    seen = {}

    def check(plan, line, data):
        ident = data.pop("id", None)
        phone, nif = data.get("phone"), data.get("nif")
        if not phone or not data.get("name"):
            raise ValueError("Indique o nome e o telemóvel.")
        unique(seen, "Telemóvel", phone, line)
        unique(seen, "NIF", nif, line)
        current = phones.get(phone)
        if ident:
            ident = units(ident, "ID")
            if not ident:
                raise ValueError("ID inválido.")
            unique(seen, "ID", ident, line)
            by_id = rows.get(ident)
            if by_id and by_id is not current:
                raise ValueError("O ID pertence a outro telemóvel. Confirme a ficha do cliente.")
        if nif and nifs[nif] and (len(nifs[nif]) != 1 or nifs[nif][0] is not current):
            raise ValueError("O NIF não identifica o mesmo cliente que o telemóvel.")
        if current and nif and current["nif"] and nif != current["nif"]:
            raise ValueError("O telemóvel está associado a outro NIF.")
        plan.add(line, f"{data['name']} · {phone}", data, current)

    return check


def components(conn):
    items = {r["code"]: r for r in conn.execute(f"SELECT {','.join(STOCK)} FROM components")}
    seen = {}
    margin = conn.execute("SELECT value FROM settings WHERE key='default_margin'").fetchone()

    def check(plan, line, data):
        data.pop("id", None)
        code = data.get("code")
        unique(seen, "Código", code, line)
        current = items.get(code)
        issues = [f"Falta {STOCK[key]}." for key in ("code", "name") if not data.get(key)]
        if not current and "price" not in data and "preco_compra" not in data:
            issues.append("Indique Preço Venda ou Preço Compra para o novo componente.")
        for key in ("qty", "minimum", "price", "preco_compra"):
            if key in data:
                parse = units if key in ("qty", "minimum") else number
                try:
                    data[key] = parse(data[key], STOCK[key])
                except ValueError as exc:
                    issues.append(str(exc))
        if issues:
            raise ValueError(" ".join(issues))
        if not current and "price" not in data:
            data["price"] = stock_form.sale_price(data["preco_compra"], margin[0] if margin else 30)
        label = f"{code} · {data['name']}"
        if not current:
            label += f" · {data.get('qty', 0)} un. · {data['price']:.2f} €"
        plan.add(line, label, data, current)

    return check


def preview(db, filename, table):
    title = SHEETS[table][0]
    from zipfile import BadZipFile

    try:
        workbook = load_workbook(Path(filename), read_only=True, data_only=False)
    except BadZipFile as exc:
        raise ValueError("Ficheiro inválido ou danificado. Selecione um livro Excel .xlsx.") from exc
    with closing(workbook) as book:
        matches = [s for s in book.sheetnames if normalize(s) == normalize(title)]
        if len(matches) == 1:
            sheet = book[matches[0]]
        elif len(book.sheetnames) == 1 and table != "repairs":
            sheet = book.active
        else:
            raise ValueError(f"Selecione um ficheiro com uma única folha «{title}» identificável.")
        sheet.reset_dimensions()
        rows = sheet.iter_rows()
        keys = headers(next(rows, ()), table)
        if table == "repairs":
            from database.excel_history import closing_stock, history

            balances = closing_stock(book)
        with db.get_connection() as conn:
            plan = Plan(table, revision(conn))
            if table == "repairs":
                check = history(conn, balances)
            else:
                check = clients(conn) if table == "clients" else components(conn)
        for line, cells in enumerate(rows, 2):
            if not any(c.value is not None and str(c.value).strip() for c in cells):
                continue
            try:
                check(plan, line, read_row(keys, cells))
            except Duplicate as exc:
                plan.duplicates.append(f"Linha {line} · {exc}")
            except (ValueError, ArithmeticError) as exc:
                plan.errors.append(f"Linha {line} · {exc}")
    return plan


def apply(db, plan):
    if plan.errors or plan.duplicates:
        raise ValueError("\n".join((plan.errors + plan.duplicates)[:10]))
    counts = dict(imported=len(plan.inserts), updated=len(plan.updates), unchanged=plan.unchanged, errors=0)
    if not plan.ready:
        return counts
    table = plan.table
    if table not in SHEETS:
        raise ValueError("Folha desconhecida.")
    with db.get_connection() as conn:

        def check_revision():
            if revision(conn) != plan.revision:
                raise ValueError("Os dados mudaram durante a análise. Volte a importar o ficheiro.")

        check_revision()
        if not db.create_backup():
            raise ValueError(f"Não foi possível criar a cópia de segurança. {db.backup_error}")
        conn.execute("BEGIN IMMEDIATE")
        check_revision()
        inserts, updates = defaultdict(list), defaultdict(list)
        for data in plan.inserts:
            inserts[tuple(data)].append(tuple(data.values()))
        for ident, delta in plan.updates:
            updates[tuple(delta)].append((*delta.values(), ident))
        for keys, values in inserts.items():
            marks = ",".join("?" for _ in keys)
            conn.executemany(f"INSERT INTO {table} ({','.join(keys)}) VALUES ({marks})", values)
        for keys, values in updates.items():
            fields = ",".join(f"{key}=?" for key in keys)
            conn.executemany(f"UPDATE {table} SET {fields} WHERE id=?", values)
        if table == "repairs":
            # The normal insert trigger records today's payment time. Keep historical dates instead.
            conn.executemany("UPDATE repairs SET paid_at=? WHERE id=?", ((r["paid_at"], r["id"]) for r in plan.inserts))
        conn.commit()
        counts["backup"] = db.last_backup
    return counts
