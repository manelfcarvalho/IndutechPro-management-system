"""Rebuild historical links only from a complete export with matching closing stock."""

import json
from datetime import datetime

from database import pricing
from database.excel_export import LABOR, PART, REPAIRS
from database.excel_import import headers, normalize, number, read_row, same_value, unique, units


def required(data, key):
    if not data.get(key):
        raise ValueError(f"Falta {REPAIRS.get(key, key)}. Use uma exportação completa.")
    return data[key]


def closing_stock(book):
    if "Stock" not in book.sheetnames:
        raise ValueError("É necessária a folha Stock da mesma exportação.")
    book["Stock"].reset_dimensions()
    stock_rows = book["Stock"].iter_rows()
    keys = headers(next(stock_rows, ()), "components")
    balances = {}
    for index, cells in enumerate(stock_rows, 2):
        data = read_row(keys, cells)
        if not data:
            continue
        code = data.get("code")
        if not code or code in balances:
            raise ValueError(f"Stock · linha {index} · código em falta ou repetido.")
        balances[code] = units(data.get("qty", ""), f"Stock · linha {index}")
    return balances


def history(conn, balances):
    clients = {r["phone"]: r["id"] for r in conn.execute("SELECT id,phone FROM clients")}
    stock = {r["code"]: r for r in conn.execute("SELECT id,code,qty FROM components")}
    existing = {r["id"]: r for r in conn.execute("SELECT * FROM repairs")}
    if any(code not in stock or stock[code]["qty"] != qty for code, qty in balances.items()):
        raise ValueError("As quantidades não coincidem. Confirme a folha Stock antes de importar o histórico.")
    seen = {}

    def check(plan, line, data):
        ident = units(required(data, "id"), "ID")
        unique(seen, "ID", ident, line)
        if not ident or (existing and ident not in existing):
            raise ValueError("Só é possível carregar histórico numa base sem reparações.")
        phone = required(data, "phone")
        if phone not in clients:
            raise ValueError("Importe primeiro o cliente com este telemóvel.")
        for key in ("client", "date", "description", "payment_status", "labor_type"):
            required(data, key)
        row = {
            key: data.get(key)
            for key in (
                "date",
                "client",
                "description",
                "problem_summary",
                "device_imei",
                "warranty_number",
                "invoice_ref",
                "payment_status",
                "paid_at",
                "due_date",
                "warranty_until",
                "technical_notes",
            )
        }
        row.update(
            id=ident, client_id=clients[phone], labor_type={v: k for k, v in LABOR.items()}.get(data["labor_type"])
        )
        if not row["labor_type"] or row["payment_status"] not in ("Pago", "Pendente"):
            raise ValueError("Verifique a mão de obra e o pagamento.")
        if row["payment_status"] == "Pendente" and row["paid_at"]:
            raise ValueError("Uma reparação pendente não pode ter data de pagamento.")
        for key in ("date", "due_date", "paid_at", "warranty_until"):
            if row[key]:
                try:
                    datetime.fromisoformat(row[key])
                except ValueError:
                    raise ValueError(f"{REPAIRS[key]} · data inválida.") from None
        for key in (
            "total",
            "hours_worked",
            "electricity_hours",
            "package_weight",
            "transport_cost",
            "horas_teste",
            "preco_hora_teste",
        ):
            row[key] = number(required(data, key), REPAIRS[key])
        prices = {key: number(required(data, key), REPAIRS[key]) for key in ("rate", "electricity", "vat")}
        if prices["vat"] > 100:
            raise ValueError("IVA superior a 100%.")
        parts = []
        count = units(required(data, "part_count"), "Nº componentes")
        if count > len(data) // len(PART):
            raise ValueError("Componentes incompletos.")
        for i in range(1, count + 1):
            code, name, qty, price, cost = (required(data, f"{normalize(label)} {i}") for label in PART)
            qty = units(qty, "Quantidade")
            if code not in balances or not qty:
                raise ValueError(f"Verifique o componente {i} e a quantidade.")
            price = number(price, "Venda unitária")
            parts.append(
                dict(
                    id=stock[code]["id"],
                    code=code,
                    name=name,
                    qty=qty,
                    price=price,
                    cost=number(cost, "Compra unitária"),
                    total=pricing.line(qty, price),
                )
            )
        if any(k.startswith("codigo ") and k.split()[-1].isdigit() and int(k.split()[-1]) > count for k in data):
            raise ValueError("O número de componentes não coincide com as colunas preenchidas.")
        charges = dict(
            labor=pricing.line(row["hours_worked"], prices["rate"]),
            energy=pricing.line(row["electricity_hours"], prices["electricity"]),
            tests=pricing.line(row["horas_teste"], row["preco_hora_teste"]),
        )
        net, tax, gross = pricing.totals(
            *(p["total"] for p in parts), *charges.values(), row["transport_cost"], vat=prices["vat"]
        )
        if any(
            number(required(data, key), REPAIRS[key]) != value
            for key, value in dict(charges, total=net, tax=tax, gross=gross).items()
        ):
            raise ValueError("Os custos, o IVA ou os totais não coincidem com o orçamento.")
        row["used_parts"] = ",".join(f"{p['id']}:{p['qty']}" for p in parts) or "Nenhum"
        prices["parts"] = parts
        if existing:
            old = existing[ident]
            saved = pricing.saved_pricing(dict(old))
            # The workbook links to today's stock code. The receipt keeps the code at sale.
            for part, original in zip(parts, saved.get("parts", [])):
                if part["id"] == original.get("id"):
                    part["code"] = original.get("code")
            if any(not same_value(old[k] if old[k] != "" else None, v) for k, v in row.items()) or not same_value(
                saved, prices
            ):
                raise ValueError(f"A reparação #{ident} já existe com outros dados. Edite-a na aplicação.")
            plan.unchanged += 1
        else:
            row["pricing"] = json.dumps(prices)
            plan.add(line, f"#{ident} · {row['client']}", row, None)

    return check
