"""Company preferences. No schema migration required."""

import json
from database.pricing import money, quantity

COMPANY = {"company_name": "IndutechPro", "company_tax_id": "", "company_address": "", "company_contact": ""}
RATES = {
    "labor_rate_1": "30",
    "labor_rate_2": "45",
    "placas_price": "50",
    "electricity_rate": "0.50",
    "test_hourly_rate": "20",
    "vat_rate": "23",
}
BACKUPS = {"backup_hours": "4", "backup_count": "30", "backup_mib": "512"}


def read(db, defaults):
    with db.get_connection() as conn:
        return {
            **defaults,
            **dict(
                conn.execute(
                    "SELECT key,value FROM settings WHERE key IN (" + ",".join("?" for _ in defaults) + ")",
                    tuple(defaults),
                )
            ),
        }


def save(db, fields, rules):
    """Save only the sections opened by the user. An empty list explicitly clears transport."""
    data = {}
    if COMPANY.keys() & fields.keys():
        data.update({key: fields[key].strip() for key in COMPANY})
        if not data["company_name"]:
            raise ValueError("Indique o nome da empresa.")
    for key in RATES.keys() & fields.keys():
        number = quantity(fields[key], "IVA" if key == "vat_rate" else "Tarifas")
        if key == "vat_rate" and number > 100:
            raise ValueError("O IVA deve estar entre 0 e 100%.")
        money(number)
        data[key] = str(number)
    if BACKUPS.keys() & fields.keys():
        data.update(backup_values(fields))
    if rules is not None:
        steps = []
        for weight, price in rules:
            maximum = quantity(weight, "Peso máximo")
            if maximum <= (steps[-1]["max"] if steps else 0):
                raise ValueError("Transporte · introduza pesos positivos por ordem crescente.")
            steps.append({"max": maximum, "price": money(quantity(price, "Preço de transporte"))})
        data["transport_rules"] = json.dumps(steps)
    with db.get_connection() as conn:
        conn.executemany("INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)", data.items())
        conn.commit()


def backup_values(fields):
    data = {}
    for key, limit, title in (
        ("backup_hours", 168, "Intervalo em horas"),
        ("backup_count", 1000, "Número de cópias"),
        ("backup_mib", 1048576, "Limite em MiB"),
    ):
        value = fields[key].strip()
        if not value.isdecimal() or not 1 <= int(value) <= limit:
            raise ValueError(f"{title} · indique um número inteiro de 1 a {limit}.")
        data[key] = str(int(value))
    return data


def save_backups(db, fields):
    values = backup_values(fields)
    with db.get_connection() as conn:
        conn.executemany("INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)", values.items())
        conn.commit()
