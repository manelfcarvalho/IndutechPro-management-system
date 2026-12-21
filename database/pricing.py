"""Cálculo comum à reparação e ao documento. Os valores SQLite são líquidos."""

import json
from decimal import ROUND_HALF_UP, Decimal


def money(value):
    amount = Decimal(str(value))
    if not amount.is_finite():
        raise ValueError("Montante inválido")
    return float(amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def unit_amount(value):
    """Keep sub-cent prices visible. Only extended line amounts are rounded to cents."""
    amount = Decimal(format(float(value or 0), ".15g"))
    if not amount.is_finite():
        raise ValueError("Preço inválido")
    whole, _, digits = format(amount, "f").partition(".")
    return whole + "." + digits.rstrip("0").ljust(2, "0")


def line(quantity, price):
    return money(Decimal(str(quantity)) * Decimal(str(price)))


def totals(*items, vat=23):
    net = money(sum(Decimal(str(v)) for v in items))
    tax = line(net, Decimal(str(vat)) / 100)
    return net, tax, money(net + tax)


def vat_rate(db):
    value = quantity(db.get_setting("vat_rate", "23"), "IVA")
    if value > 100:
        raise ValueError("IVA superior a 100%.")
    return value


def saved_pricing(row):
    """Read both generations of saved prices without changing the original repair."""
    if row.get("pricing"):
        return json.loads(row["pricing"]) or {}
    if not row.get("parts_snapshot"):
        return {}
    try:
        old = json.loads(row["parts_snapshot"])
        if old["version"] != 1:
            return {}
        parts = []
        for item in old["components"]:
            qty = item["qty"]
            if type(qty) is not int or qty <= 0 or type(item["id"]) is not int:
                return {}
            price = quantity(item["sale_price"], "Venda")
            parts.append(
                dict(
                    id=item["id"],
                    code=item["code"],
                    name=item["name"],
                    qty=qty,
                    price=price,
                    total=line(qty, price),
                    cost=quantity(item["purchase_price"], "Compra"),
                )
            )
        # A previous Excel import may have replaced the component list.
        refs = (row.get("used_parts") or "").replace(" ", "")
        if ("" if refs == "Nenhum" else refs) != ",".join(f"{p['id']}:{p['qty']}" for p in parts):
            return {}
        return {"parts": parts, "rate": quantity(old["labor"]["rate"], "Mão de obra")}
    except (ValueError, KeyError, TypeError, ArithmeticError, RecursionError):
        return {}


def freeze(db, conn, repair_id, expected_vat=None):
    """Guardar a composição do orçamento na mesma transação que a reparação."""
    row = dict(conn.execute("SELECT * FROM repairs WHERE id=?", (repair_id,)).fetchone())
    parts = []
    for ref, qty, part in db.repair_parts(row["used_parts"]):
        if not part:
            raise ValueError(f"Componente desconhecido: {ref}")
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
    vat = vat_rate(db)
    if expected_vat is not None and vat != expected_vat:
        raise ValueError("O IVA mudou. Reveja o orçamento antes de guardar.")
    snapshot = dict(parts=parts, rate=rate, electricity=electricity, vat=vat)
    net = totals(
        *(p["total"] for p in parts),
        line(row["hours_worked"], rate),
        line(row["electricity_hours"], electricity),
        row["transport_cost"],
        line(row["horas_teste"], row["preco_hora_teste"]),
    )[0]
    conn.execute("UPDATE repairs SET pricing=?,total=? WHERE id=?", (json.dumps(snapshot), net, repair_id))
    return net


def quantity(raw, name):
    """Ler números portugueses sem converter valores inválidos em zero."""
    import math

    try:
        value = float(str(raw).strip().replace(",", "."))
    except ValueError:
        value = -1
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"{name} · indique um número igual ou superior a zero.")
    return value


def shipping(weight, rules):
    if not rules or not weight:
        return 0.0
    steps = sorted((float(r.get("max", r.get("max_weight", 0))), float(r["price"])) for r in rules)
    return next((price for limit, price in steps if weight <= limit), steps[-1][1])


def estimate(parts, labor, hours, electricity, weight, tests, rates, rules, vat=23):
    lines = (
        totals(*(line(n, price) for n, price in parts))[0],
        line(hours, rates[labor]),
        line(electricity, rates["electricity"]),
        shipping(weight, rules),
        line(tests, rates["test"]),
    )
    return lines + totals(*lines, vat=vat)


def rates_for(db):
    return {
        name: float(db.get_setting(key, default))
        for name, key, default in [
            ("labor1", "labor_rate_1", "30"),
            ("labor2", "labor_rate_2", "45"),
            ("placas", "placas_price", "50"),
            ("electricity", "electricity_rate", "0.5"),
            ("test", "test_hourly_rate", "20"),
        ]
    }
