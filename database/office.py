"""Read models for the workshop. No Tk or mutations here."""

import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta

OVERDUE = "r.due_date<>'' AND r.due_date<date('now','localtime') AND r.repair_status NOT IN ('Entregue','Concluído')"
STAGES = ("Em Análise", "Aguardar Peças", "Pronto a Entregar", "Entregue")


def normalize(value):
    return "".join(c for c in unicodedata.normalize("NFD", str(value or "").casefold()) if not unicodedata.combining(c))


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
        "name code qty price supplier location preco_compra",
    ),
    "client_list": ("clients r", "r.*", "r.name r.phone r.nif r.address", "r.id DESC", "name phone nif id"),
}


def read(db, q):
    source, columns, fields, default, sorts = SOURCES[q.section]
    where, args = [], []
    for word in q.term.split()[:12]:
        key = word.lstrip("#")
        if word.startswith("#") and key.isdecimal():
            where.append("r.id=?")
            args.append(key)
        else:
            where.append("(" + " OR ".join(f"instr(fold({field}),?)" for field in fields.split()) + ")")
            args.extend([normalize(word)] * len(fields.split()))
    if q.section == "stock" and q.mode:
        where.append("r.qty=0" if q.mode == "Esgotado" else "r.qty < r.minimum")
    if q.section == "clients":
        if q.mode == "Em atraso":
            where.append(OVERDUE)
        elif q.mode == "Em curso":
            where.append("r.repair_status NOT IN ('Entregue','Concluído','Pronto a Entregar')")
        elif q.mode:
            where.append("r.repair_status=?")
            args.append(q.mode)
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
    with db.get_connection() as conn:
        conn.create_function("fold", 1, normalize, deterministic=True)
        total = conn.execute(f"SELECT count(*) FROM {source}{condition}", args).fetchone()[0]
        offset = min(max(0, q.offset), max(0, (total - 1) // q.size) * q.size)
        rows = [
            dict(r)
            for r in conn.execute(
                f"SELECT {columns} FROM {source}{condition} ORDER BY {order} LIMIT ? OFFSET ?", (*args, q.size, offset)
            )
        ]
    return rows, total, offset


def overview(db, days):
    today = date.today()
    start = today - timedelta(days=days - 1)
    with db.get_connection() as conn:
        stages = dict(conn.execute("SELECT repair_status,count(*) FROM repairs GROUP BY repair_status"))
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
            dict(r)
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
