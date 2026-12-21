"""Stream a consistent SQLite snapshot to a styled, atomically replaced workbook."""

import sqlite3
from contextlib import closing
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from xlsxwriter import Workbook
from xlsxwriter.utility import cell_autofit_width

from database import pricing

CLIENTS = {"id": "ID", "name": "Nome", "phone": "Telemóvel", "nif": "NIF", "address": "Morada"}
STOCK = {
    "id": "ID",
    "code": "Código",
    "name": "Designação",
    "family": "Família",
    "supplier": "Fornecedor",
    "supplier_ref": "Ref. Fornecedor",
    "qty": "Quantidade",
    "minimum": "Stock mínimo",
    "location": "Localização",
    "preco_compra": "Preço Compra",
    "price": "Preço Venda",
}
REPAIRS = {
    "id": "ID",
    "date": "Data",
    "client": "Cliente",
    "phone": "Telemóvel",
    "problem_summary": "Tipo de Equipamento",
    "description": "Descrição",
    "device_imei": "IMEI",
    "warranty_number": "Nº Garantia",
    "invoice_ref": "Fatura",
    "payment_status": "Estado Pagamento",
    "paid_at": "Pago em",
    "total": "Total s/ IVA",
    "vat": "IVA (%)",
    "tax": "Valor IVA",
    "gross": "Total c/ IVA",
    "due_date": "Entrega prevista",
    "warranty_until": "Garantia até",
    "technical_notes": "Notas técnicas",
    "labor_type": "Tipo Mão de Obra",
    "hours_worked": "Horas / unidades",
    "rate": "Tarifa de mão de obra",
    "labor": "Mão de obra",
    "electricity_hours": "Horas Eletricidade",
    "electricity": "Tarifa de eletricidade",
    "energy": "Eletricidade",
    "package_weight": "Peso (kg)",
    "transport_cost": "Custo Transporte",
    "horas_teste": "Horas Teste",
    "preco_hora_teste": "Preço Hora Teste",
    "tests": "Testes",
    "part_count": "Nº componentes",
}
LABOR = {"labor1": "Mão de obra 1", "labor2": "Mão de obra 2", "placas": "Placas"}
PART = ("Código", "Componente", "Qtd", "Venda unitária", "Compra unitária")
MONEY = {"price", "preco_compra", "total", "tax", "gross", "labor", "energy", "transport_cost", "tests"}
RATES = {"rate", "electricity", "preco_hora_teste"}
NUMERIC = (
    MONEY
    | RATES
    | {
        "id",
        "qty",
        "minimum",
        "part_count",
        "vat",
        "package_weight",
        "horas_teste",
        "hours_worked",
        "electricity_hours",
    }
)
WIDE = {"name", "client", "description", "address", "technical_notes", "problem_summary", "supplier", "device_imei"}


def repair_data(db, row, by_id, by_code):
    saved = pricing.saved_pricing(row)
    parts = []
    refs = db._parse_used_parts(row["used_parts"], valid_codes=by_code if "(" in (row["used_parts"] or "") else None)
    for i, (ref, qty) in enumerate(refs):
        item = by_id.get(ref) if isinstance(ref, int) else by_code.get(ref)
        original = saved["parts"][i] if i < len(saved.get("parts", [])) else {}
        code = item["code"] if item else original.get("code", str(ref))
        name = original.get("name") or (item["name"] if item else "Referência em falta")
        parts.extend((code, name, qty, original.get("price"), original.get("cost")))
    vat = saved.get("vat", 23)
    net, tax, gross = pricing.totals(row["total"], vat=vat)
    rate, electricity = saved.get("rate"), saved.get("electricity")
    row.update(
        vat=vat,
        total=net,
        tax=tax,
        gross=gross,
        rate=rate,
        electricity=electricity,
        part_count=len(refs),
        labor_type=LABOR.get(row["labor_type"], row["labor_type"]),
        labor=pricing.line(row["hours_worked"] or 0, rate) if rate is not None else None,
        energy=pricing.line(row["electricity_hours"] or 0, electricity) if electricity is not None else None,
        tests=pricing.line(row["horas_teste"] or 0, row["preco_hora_teste"] or 0),
    )
    return [row[key] for key in REPAIRS] + parts


def write_sheet(book, title, columns, rows, extra=0):
    sheet = book.add_worksheet(title)
    sheet.freeze_panes(1, 2 if columns is STOCK else 1)
    sheet.hide_gridlines(2)
    sheet.set_tab_color("#F56A32")
    headers = list(columns.values()) + [f"{name} {i + 1}" for i in range(extra) for name in PART]
    if len(headers) > 16384:
        raise ValueError("Demasiados componentes para as colunas disponíveis no Excel.")
    keys = list(columns) + ["code", "name", "qty", "price", "preco_compra"] * extra
    head = book.add_format({"bold": True, "font_color": "#FFFFFF", "bg_color": "#243344", "valign": "vcenter"})
    sheet.set_row(0, 25)
    sheet.write_row(0, 0, headers, head)

    # Measure while streaming. XlsxWriter cannot autofit a constant-memory worksheet.
    @lru_cache(maxsize=1024)
    def pixels(value, fmt):
        if isinstance(value, str):
            return max((max(7 * len(line), cell_autofit_width(line)) for line in value.splitlines()), default=0)
        if "€" in fmt:
            return cell_autofit_width(f"{value:,.6f} €")
        return cell_autofit_width(str(value))

    widths = []
    styles = {}
    formats = []
    for i, (key, label) in enumerate(zip(keys, headers)):
        width = 46 if key in ("description", "technical_notes") else 30 if key in WIDE else 17
        if key in ("date", "paid_at"):
            width = 23
        widths.append(max(width * 7, cell_autofit_width(label) + 36))
        fmt = "General"
        if key in ("price", "preco_compra"):
            fmt = '#,##0.00#### "€"'
        elif key in MONEY:
            fmt = '#,##0.00 "€"'
        elif key in RATES:
            fmt = '0.00## "€"'
        elif key in ("phone", "code", "supplier_ref", "nif", "device_imei", "warranty_number", "invoice_ref"):
            fmt = "@"
        centered = key in NUMERIC or fmt == "@"
        options = {"num_format": fmt, "valign": "vcenter"}
        if centered:
            options["align"] = "center"
        if key not in NUMERIC:
            options["text_wrap"] = True
        if (fmt, centered) not in styles:
            styles[fmt, centered] = (book.add_format(options), book.add_format({**options, "bg_color": "#EEF3F8"}))
        formats.append((fmt, styles[fmt, centered]))
    last = 0
    for last, values in enumerate(rows, 1):
        if last >= 1048576:
            raise ValueError("Demasiadas linhas para uma folha de Excel.")
        for col, value in enumerate(values):
            fmt, variants = formats[col]
            style = variants[last % 2]
            if value is not None:
                widths[col] = max(widths[col], pixels(value, fmt) + 18)
            if isinstance(value, str):
                # Write literal codes and contacts even when they start with '='.
                if sheet.write_string(last, col, value, style) != 0:
                    raise ValueError(f"{title} · linha {last + 1} · texto demasiado longo para o Excel.")
            elif value is not None:
                sheet.write_number(last, col, value, style)
            elif last % 2:
                sheet.write_blank(last, col, None, style)
    for i, width in enumerate(widths):
        # Excel limits column widths to 255 characters. Longer descriptions wrap.
        sheet.set_column_pixels(i, i, min(width, 1785))
    sheet.autofilter(0, 0, last, len(headers) - 1)


def export(db, filename):
    target = Path(filename).absolute()
    if target.suffix.lower() != ".xlsx":
        raise ValueError("Escolha um ficheiro .xlsx.")
    with TemporaryDirectory() as tmp, closing(sqlite3.connect(str(Path(tmp) / "snapshot.db"))) as conn:
        with db.get_connection() as source:
            if source.in_transaction:
                raise ValueError("Existem alterações por guardar.")
            source.backup(conn)
        conn.row_factory = sqlite3.Row
        with TemporaryDirectory(dir=target.parent) as output:
            temp = Path(output) / "export.xlsx"
            with Workbook(temp, {"constant_memory": True, "tmpdir": tmp}) as book:
                for title, table, columns in (("Clientes", "clients", CLIENTS), ("Stock", "components", STOCK)):
                    records = conn.execute(f"SELECT {','.join(columns)} FROM {table} ORDER BY id")
                    write_sheet(book, title, columns, records)
                by_id = {r["id"]: r for r in conn.execute("SELECT id,code,name FROM components")}
                by_code = {r["code"]: r for r in by_id.values()}
                sizes = conn.execute(
                    "SELECT used_parts FROM repairs WHERE used_parts IS NOT NULL AND used_parts <> 'Nenhum'"
                )
                extra = max(
                    (
                        len(db._parse_used_parts(r[0], valid_codes=by_code)) if "(" in r[0] else r[0].count(",") + 1
                        for r in sizes
                        if r[0]
                    ),
                    default=0,
                )
                rows = conn.execute(
                    "SELECT r.*,c.phone FROM repairs r LEFT JOIN clients c ON c.id=r.client_id ORDER BY r.id"
                )
                write_sheet(
                    book, "Reparacoes", REPAIRS, (repair_data(db, dict(r), by_id, by_code) for r in rows), extra
                )
            temp.replace(target)
    return True
