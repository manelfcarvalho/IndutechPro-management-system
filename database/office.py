"""Read models for the company. No Tk or mutations here."""

from array import array
from functools import lru_cache
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta

OVERDUE = "r.due_date<>'' AND r.due_date<date('now','localtime') AND r.repair_status NOT IN ('Entregue','Concluído')"
STAGES = ("Em Análise", "Aguardar Componentes", "Pronto a Entregar", "Entregue")


# Previous installations stored the displayed label as the workflow state.
WAITING = (STAGES[1], "Aguardar Peças", "Aguardar Pecas")


def stage_values(stage):
    return WAITING if stage in WAITING else (stage,)


def display_row(row):
    data = dict(row)
    if data.get("repair_status") in WAITING:
        data["repair_status"] = STAGES[1]
    return data


def normalize(value):
    text = str(value or "").casefold()
    if text.isascii():
        return text
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))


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
        "id date client problem_summary total repair_status payment_status due_date",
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
        if word.startswith("#") and key.isdecimal():
            where.append("r.id=?")
            args.append(key)
        else:
            words.append(normalize(word))
    if words:
        where.append("matches(" + ",".join(fields.split()) + ")")
    if q.section == "stock" and q.mode:
        where.append("r.qty=0" if q.mode == "Esgotado" else "r.qty < r.minimum")
    if q.section == "clients":
        if q.mode == "Em atraso":
            where.append(OVERDUE)
        elif q.mode == "Em curso":
            where.append("r.repair_status NOT IN ('Entregue','Concluído','Pronto a Entregar')")
        elif q.mode:
            values = stage_values(q.mode)
            where.append("r.repair_status IN (" + ",".join("?" for _ in values) + ")")
            args.extend(values)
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
    with db.get_connection() as conn:
        if words:
            # Cache repeated names and descriptions for this scan only.
            folded = lru_cache(maxsize=2048)(normalize)

            def matches(*values):
                text = " ".join(
                    folded(v) if isinstance(v, str) and len(v) <= 160 else normalize(v) for v in values if v is not None
                )
                return all(word in text for word in words)

            conn.create_function("matches", -1, matches)
        try:
            if suggestions:
                rows = conn.execute(
                    f"SELECT {columns} FROM {source}{condition} ORDER BY {order} LIMIT ?", (*args, q.size)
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


def overview(db, days):
    today = date.today()
    start = today - timedelta(days=days - 1)
    with db.get_connection() as conn:
        stages = dict(conn.execute("SELECT repair_status,count(*) FROM repairs GROUP BY repair_status"))
        for label in WAITING[1:]:
            if label in stages:
                stages[STAGES[1]] = stages.get(STAGES[1], 0) + stages.pop(label)
        overdue = conn.execute(f"SELECT count(*) FROM repairs r WHERE {OVERDUE}").fetchone()[0]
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
        stages=stages,
        low=low,
        unpaid=unpaid,
        overdue=overdue,
        series=series,
        recent=recent,
        active=sum(n for stage, n in stages.items() if stage not in ("Entregue", "Concluído", "Pronto a Entregar")),
    )
