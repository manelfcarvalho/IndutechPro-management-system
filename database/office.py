"""Read models for the company. No Tk or mutations here."""

from array import array
from functools import lru_cache
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta


def display_row(row):
    data = dict(row)
    data.pop("repair_status", None)  # Keep the compatibility column out of list and dashboard data.
    return data


def normalize(value):
    text = str(value or "").casefold()
    if text.isascii():
        return text
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))


_SEPARATORS = re.compile(r"(?<=\w)[\s_‐‑–—-]+(?=\w)")
_DECIMAL_COMMA = re.compile(r"(?<=\d),(?=\d)")


def stock_key(text):
    """Match common ways of writing part numbers without dropping decimal points or polarity."""
    return _SEPARATORS.sub("", _DECIMAL_COMMA.sub(".", text))


def component_families(db):
    with db.get_connection() as conn:
        rows = conn.execute("SELECT DISTINCT trim(family) FROM components WHERE trim(family) <> ''")
        names = {row[0].strip() for row in rows if row[0].strip()}
    # Preserve the spelling used in the catalogue, including accents.
    unique = {}
    for name in sorted(names):
        unique.setdefault(normalize(name), name)
    return sorted(unique.items())


@dataclass(frozen=True)
class Query:
    section: str
    term: str = ""
    mode: str = ""
    payment: str = ""
    start: str = ""
    end: str = ""
    order: str = ""
    desc: bool = False
    offset: int = 0
    size: int = 20


# The only valid identifiers for sorting are declared here.
SOURCES = {
    "clients": (
        "repairs r LEFT JOIN clients c ON c.id=r.client_id",
        "r.*, c.phone, c.nif",
        "r.client c.name c.phone c.nif r.description r.problem_summary r.device_imei r.warranty_number",
        "r.date DESC, r.id DESC",
        "id date client problem_summary total payment_status due_date",
    ),
    "stock": (
        "components r",
        "r.*",
        "r.code r.name r.family r.supplier r.supplier_ref r.location",
        "r.name COLLATE NOCASE,r.id",
        "name code qty price supplier supplier_ref location preco_compra minimum",
    ),
    "client_list": ("clients r", "r.*", "r.name r.phone r.nif r.address", "r.id DESC", "name phone nif id address"),
}


def read(db, q, *, suggestions=False):
    """Count and page exact results, or stop at the first page for autocomplete."""
    source, columns, fields, default, sorts = SOURCES[q.section]
    where, args, words = [], [], []
    for word in q.term.split()[:12]:
        key = word.lstrip("#")
        literal_code = q.section == "stock" and word == q.term.strip()
        if not literal_code and word.startswith("#") and key.isdecimal():
            where.append("r.id=?")
            args.append(key)
        else:
            words.append(normalize(word))
    if words:
        match = "matches(" + ",".join(fields.split()) + ")"
        if q.section == "stock" and len(words) == 1 and words[0].startswith("#") and words[0][1:].isdecimal():
            # A printed reference can itself be "#123". Keep the ID shortcut as well.
            match = f"({match} OR r.id=?)"
            args.append(words[0][1:])
        where.append(match)
    if q.section == "stock" and q.mode in ("A encomendar", "Esgotado"):
        where.append("r.qty=0" if q.mode == "Esgotado" else "r.qty < r.minimum")
    if q.section == "clients":
        if q.payment:
            where.append("r.payment_status=?")
            args.append(q.payment)
        if q.start:
            where.append("r.date>=?")
            args.append(q.start)
        if q.end:
            where.append("r.date<?")
            args.append(q.end + " 99")
    condition = " WHERE " + " AND ".join(where) if where else ""
    order = default
    if q.order in sorts.split():
        order = f"r.{q.order} COLLATE NOCASE {'DESC' if q.desc else 'ASC'},r.id DESC"
    elif q.section == "stock" and q.order == "needed":
        order = f"max(0,r.minimum-r.qty) {'DESC' if q.desc else 'ASC'},r.id DESC"
    stock_search = q.section == "stock" and bool(words)
    with db.get_connection() as conn:
        if stock_search:
            term = normalize(q.term.strip())
            compact = stock_key(term)
            tokens = [stock_key(word) for word in words]

            def rank(code, name):
                if code == q.term.strip():
                    return 0
                code, name = normalize(code), normalize(name)
                if code == term:
                    return 1
                if name == term:
                    return 2
                if compact in (stock_key(code), stock_key(name)):
                    return 3
                if code.startswith(term) or name.startswith(term):
                    return 4
                return 5

            conn.create_function("stock_rank", 2, rank)
            if order == default:
                order = "stock_rank(r.code,r.name)," + order
        if words:
            # Cache repeated names and descriptions for this scan only.
            folded = lru_cache(maxsize=2048)(normalize)

            def matches(*values):
                text = ("\0" if stock_search else " ").join(
                    folded(v) if isinstance(v, str) and len(v) <= 160 else normalize(v) for v in values if v is not None
                )
                if all(word in text for word in words):
                    return True
                if not stock_search:
                    return False
                # Keep field boundaries so a code and a name cannot form a spurious part number.
                flat = stock_key(text)
                return all(token in flat for token in tokens)

            conn.create_function("matches", -1, matches)
        try:
            if suggestions:
                rows = conn.execute(
                    f"SELECT {columns} FROM {source}{condition} ORDER BY {order} LIMIT ? OFFSET ?",
                    (*args, q.size, max(0, q.offset)),
                ).fetchall()
                return [display_row(row) for row in rows], len(rows), 0
            if words:
                # A compact 8-byte ID per hit avoids scanning the same text twice.
                ids = array(
                    "q", (r[0] for r in conn.execute(f"SELECT r.id FROM {source}{condition} ORDER BY {order}", args))
                )
                total = len(ids)
            else:
                table = source.split(" LEFT JOIN")[0]
                total = conn.execute(f"SELECT count(*) FROM {table}{condition}", args).fetchone()[0]
            offset = min(max(0, q.offset), max(0, (total - 1) // q.size) * q.size)
            if not total:
                return [], 0, 0
            if words:
                args = ids[offset : offset + q.size]
                condition = " WHERE r.id IN (" + ",".join("?" for _ in args) + ")"
            rows = conn.execute(
                f"SELECT {columns} FROM {source}{condition} ORDER BY {order} LIMIT ? OFFSET ?",
                (*args, q.size, 0 if words else offset),
            ).fetchall()
            return [display_row(row) for row in rows], total, offset
        finally:
            if words:
                conn.create_function("matches", -1, None)
            if stock_search:
                conn.create_function("stock_rank", 2, None)


def overview(db, days):
    today = date.today()
    start = today - timedelta(days=days - 1)
    with db.get_connection() as conn:
        repairs = conn.execute("SELECT count(*) FROM repairs").fetchone()[0]
        customers = conn.execute("SELECT count(*) FROM clients").fetchone()[0]
        low = conn.execute("SELECT count(*) FROM components WHERE qty<minimum").fetchone()[0]
        unpaid = conn.execute("SELECT coalesce(sum(total),0) FROM repairs WHERE payment_status='Pendente'").fetchone()[
            0
        ]
        payments = dict(
            conn.execute(
                """SELECT substr(coalesce(paid_at,date),1,10) day, sum(total)
            FROM repairs WHERE payment_status='Pago' AND coalesce(paid_at,date)>=? GROUP BY day""",
                (start.isoformat(),),
            )
        )
        recent = [
            display_row(r)
            for r in conn.execute("""SELECT r.*,c.phone FROM repairs r LEFT JOIN clients c ON c.id=r.client_id
            ORDER BY r.date DESC,r.id DESC LIMIT 8""")
        ]
    series = [
        (start + timedelta(days=i), payments.get((start + timedelta(days=i)).isoformat(), 0)) for i in range(days)
    ]
    return dict(
        repairs=repairs,
        customers=customers,
        low=low,
        unpaid=unpaid,
        series=series,
        recent=recent,
    )
