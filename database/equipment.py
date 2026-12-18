"""Look up a serial without merging clients or modifying old identifiers."""

import json
from datetime import date


def serial_key(value):
    serial = (value or "").strip()
    if serial.upper() in {
        "",
        "-",
        "—",
        "N/A",
        "NA",
        "S/N",
        "SEM SÉRIE",
        "SEM SERIE",
        "DESCONHECIDO",
    } or not serial.strip("0 "):
        return ""
    return serial


def matches(db, serial, offset=0, limit=5, summary=False):
    serial = serial_key(serial)
    if not serial:
        return [], 0
    where = "upper(trim(device_imei))=upper(?)"
    with db.get_connection() as conn:
        count = conn.execute(f"SELECT count(*) FROM repairs WHERE {where}", (serial,)).fetchone()[0]
        if summary or not count:
            return [], count
        rows = [
            dict(row)
            for row in conn.execute(
                f"""SELECT id,date,client,problem_summary,description,total,used_parts,pricing,warranty_until,technical_notes
            FROM repairs WHERE {where} ORDER BY date DESC,id DESC LIMIT ? OFFSET ?""",
                (serial, limit, offset),
            )
        ]
    for row in rows:
        try:
            parts = (json.loads(row["pricing"] or "{}") or {}).get("parts", [])
            names = [f"{item['qty']} × {item['name']}" for item in parts]
        except (ValueError, KeyError, TypeError, AttributeError):
            names = []
        used = row["used_parts"]
        if not names and used and used != "Nenhum":
            names = [f"{qty} × {item['name'] if item else ref}" for ref, qty, item in db.repair_parts(used)]
            if not names:
                names = [used]
        row["components"] = " · ".join(names)
        try:
            row["covered"] = date.fromisoformat(row["warranty_until"] or "") >= date.today()
        except ValueError:
            row["covered"] = False
    return rows, count


def save_details(db, row, notes, due, warranty, invoice_ref=None):
    if invoice_ref is None:
        invoice_ref = row.get("invoice_ref")
    invoice_ref = (invoice_ref or "").strip() or None
    with db.get_connection() as conn, conn:
        changed = conn.execute(
            """UPDATE repairs SET technical_notes=?,due_date=?,warranty_until=?,invoice_ref=?
            WHERE id=? AND technical_notes IS ? AND due_date IS ? AND warranty_until IS ? AND invoice_ref IS ?""",
            (
                notes,
                due,
                warranty,
                invoice_ref,
                row["id"],
                row.get("technical_notes"),
                row.get("due_date"),
                row.get("warranty_until"),
                row.get("invoice_ref"),
            ),
        )
        if changed.rowcount != 1:
            raise ValueError("A reparação mudou. Reabra a ficha antes de guardar.")
