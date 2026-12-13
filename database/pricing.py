"""Cálculo comum à obra e ao documento. Os valores SQLite são líquidos."""

import json
from decimal import ROUND_HALF_UP, Decimal


def money(value):
    amount = Decimal(str(value))
    if not amount.is_finite():
        raise ValueError("Montante inválido")
    return float(amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def line(quantity, price):
    return money(Decimal(str(quantity)) * Decimal(str(price)))


def totals(*items, vat=23):
    net = money(sum(Decimal(str(v)) for v in items))
    tax = line(net, Decimal(str(vat)) / 100)
    return net, tax, money(net + tax)


def freeze(db, conn, repair_id):
    """Guardar a composição do orçamento na mesma transação que a obra."""
    row = dict(conn.execute("SELECT * FROM repairs WHERE id=?", (repair_id,)).fetchone())
    parts = []
    for ref, qty in db._parse_used_parts(row["used_parts"] or ""):
        part = db.get_component_by_id(ref) if isinstance(ref, int) else db.get_component_by_code(ref)
        if not part:
            raise ValueError(f"Peça desconhecida: {ref}")
        parts.append(
            dict(
                id=part["id"],
                code=part["code"],
                name=part["name"],
                qty=qty,
                price=part["price"],
                cost=part.get("preco_compra") or 0,
                total=line(qty, part["price"]),
            )
        )
    key, default = {"labor2": ("labor_rate_2", "45"), "placas": ("placas_price", "50")}.get(
        row["labor_type"], ("labor_rate_1", "30")
    )
    rate = float(db.get_setting(key, default))
    electricity = float(db.get_setting("electricity_rate", "0.50"))
    snapshot = dict(parts=parts, rate=rate, electricity=electricity, vat=23)
    net = totals(
        *(p["total"] for p in parts),
        line(row["hours_worked"], rate),
        line(row["electricity_hours"], electricity),
        row["transport_cost"],
        line(row["horas_teste"], row["preco_hora_teste"]),
    )[0]
    conn.execute("UPDATE repairs SET pricing=?,total=? WHERE id=?", (json.dumps(snapshot), net, repair_id))
    return net
