"""
Folhas de reparação em PDF
Gera documentos profissionais usando reportlab
"""

import os
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from database import preferences
from database.pricing import line, money, rates_for, saved_pricing, totals, unit_amount
from ui.utils import resource_path


def _numeric_cells(part):
    qty, price, total = part.get("qty", ""), part.get("price"), part.get("total")
    return (
        f"{qty:.15g}" if isinstance(qty, float) else str(qty),
        unit_amount(price) + " €" if price is not None else "—",
        format_currency(total) if total is not None else "—",
    )


def _calculate_items_table_widths(parts_list: list, available_width_pt: float) -> list:
    """Fit long codes and precise prices while reserving space for the description."""
    numeric = [34.0, 70.0, 70.0]
    for part in parts_list:
        for index, value in enumerate(_numeric_cells(part)):
            measured = pdfmetrics.stringWidth(value, "Helvetica", 9) + 14
            numeric[index] = max(numeric[index], min(measured, 100.0))
    qty_width, unit_price_width, total_width = numeric
    min_code_width = 60.0
    min_description_width = 145.0

    max_code_width = max(
        min_code_width,
        available_width_pt - min_description_width - qty_width - unit_price_width - total_width,
    )

    code_values = ["Codigo"]
    code_values.extend(str(part.get("code", "")) for part in parts_list)

    code_width = min_code_width
    for code in code_values:
        font_name = "Helvetica-Bold" if code == "Codigo" else "Helvetica"
        font_size = 10 if code == "Codigo" else 9
        measured_width = pdfmetrics.stringWidth(code, font_name, font_size) + 18.0
        code_width = max(code_width, measured_width)

    code_width = min(code_width, max_code_width)
    description_width = available_width_pt - code_width - qty_width - unit_price_width - total_width

    return [code_width, description_width, qty_width, unit_price_width, total_width]


def format_currency(value: float) -> str:
    """
    Formata um valor como moeda

    Args:
        value: Valor numérico

    Returns:
        String formatada: "X.XX €"
    """
    try:
        return f"{float(value):.2f} €"
    except (ValueError, TypeError):
        return "0.00 €"




def _date(value):
    try:
        return datetime.fromisoformat(str(value)[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return str(value or "—")


def _lines(row, snapshot, db):
    parts = list(snapshot.get("parts", []))
    used = row.get("used_parts") or ""
    if not snapshot and used.strip() not in ("", "Nenhum"):
        refs = db.repair_parts(used) if db else []
        if not refs:
            parts.append(dict(code="—", name=used, qty="", price=None, total=None))
        for ref, n, item in refs:
            item = item or {"code": str(ref), "name": "Referência antiga", "price": None}
            parts.append({**item, "qty": n, "total": line(n, item["price"]) if item["price"] is not None else None})
    labor = row.get("labor_type") or "labor1"
    rate = snapshot.get("rate")
    if rate is None:
        rates = rates_for(db) if db else {"labor1": 30, "labor2": 45, "placas": 50}
        rate = rates.get(labor, rates["labor1"])

    def add(code, title, qty, price):
        if qty:
            parts.append(dict(code=code, name=title, qty=qty, price=price, total=line(qty, price)))

    add("SERV", "Reparação de placa" if labor == "placas" else "Mão de obra · horas", row.get("hours_worked", 1), rate)
    add("TEST", "Testes de diagnóstico · horas", row.get("horas_teste"), row.get("preco_hora_teste") or 0)
    add(
        "ENER",
        "Eletricidade · horas",
        row.get("electricity_hours"),
        snapshot.get("electricity", row.get("electricity_rate", 0.5)),
    )
    if row.get("transport_cost"):
        add("PORT", f"Transporte · {row.get('package_weight') or 0:g} kg", 1, row["transport_cost"])
    return parts


def export_saved_job(db, selected, filename):
    """Read fresh job and contact details, then atomically replace the previous printout."""
    with db.get_connection() as conn:
        row = conn.execute(
            """SELECT r.*, c.phone AS client_phone, c.nif AS client_nif, c.address AS client_address
               FROM repairs r LEFT JOIN clients c ON c.id=r.client_id
               WHERE r.id=? AND r.client_id IS ?""",
            (selected["id"], selected["client_id"]),
        ).fetchone()
    if row is None:
        raise ValueError("A reparação foi eliminada ou mudou de cliente. Volte a abrir a ficha.")
    job = dict(row)
    if not job.get("pricing"):
        job["electricity_rate"] = float(db.get_setting("electricity_rate", "0.50"))
    target = Path(filename).absolute()
    with TemporaryDirectory(dir=target.parent) as folder:
        temp = Path(folder) / "folha.pdf"
        if not generate_repair_pdf(job, str(temp), db_manager=db):
            raise OSError("Não foi possível gerar a folha de reparação.")
        temp.replace(target)
    return target


def generate_repair_pdf(repair_data, filename, db_manager=None):
    """Render from the saved job, never reprice a historic total."""
    row = dict(repair_data)
    company = preferences.read(db_manager, preferences.COMPANY) if db_manager else preferences.COMPANY
    snapshot = saved_pricing(row)
    items = _lines(row, snapshot, db_manager)
    vat = float(snapshot.get("vat", 23))
    net = row.get("total")
    if net is None:
        net = totals(*(p["total"] or 0 for p in items))[0]
    net, tax, gross = totals(net, vat=vat)
    legacy_note = None
    if not row.get("pricing"):
        legacy_note = "Preços unitários indicativos. Prevalece o líquido registado na reparação."
        if items:
            difference = money(net - totals(*(item["total"] or 0 for item in items))[0])
            complete = all(item["price"] is not None for item in items)
            raw = sum(item["qty"] * item["price"] for item in items) if complete else None
            if complete and difference and abs(raw - float(row["total"])) < 0.000001:
                legacy_note = f"Preços indicativos. Ajuste de arredondamento no subtotal: {difference:+.2f} €."
            elif not complete or difference:
                legacy_note = "Preços por linha indisponíveis. O subtotal é o valor registado na reparação."
                items = [dict(item, price=None, total=None) for item in items]
    ref = str(row.get("id", "—"))
    ink = "#18232F"
    muted = "#506073"
    accent = "#C34619"
    line_color = "#DCE2E7"
    pale = "#F1F4F7"
    width = A4[0] - 88

    def para(text, size=10, color=ink, bold=False, right=False):
        style = ParagraphStyle(
            "sheet",
            fontName="Helvetica-Bold" if bold else "Helvetica",
            fontSize=size,
            textColor=colors.HexColor(color),
            leading=size * 1.35,
            alignment=TA_RIGHT if right else 0,
            splitLongWords=True,
        )
        return Paragraph(escape(str(text)).replace(chr(10), "<br/>"), style)

    def grid(rows, widths, style, repeat=0):
        table = Table(rows, colWidths=widths, repeatRows=repeat, hAlign="LEFT", splitInRow=1)
        table.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 7),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                    *style,
                ]
            )
        )
        return table

    doc = SimpleDocTemplate(
        str(filename),
        pagesize=A4,
        leftMargin=38,
        rightMargin=38,
        topMargin=104,
        bottomMargin=64,
        title=f"Folha de reparação #{ref}",
        author=company["company_name"],
    )

    def decorate(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(colors.HexColor("#FF642B"))
        canvas.rect(44, 805, width, 3, fill=1, stroke=0)
        logo = resource_path("assets/logo.png")
        if os.path.isfile(logo):
            canvas.drawImage(logo, 44, 747, width=184, height=35, mask="auto", preserveAspectRatio=True)
        else:
            canvas.setFont("Helvetica-Bold", 18)
            canvas.drawString(44, 753, "IndutechPro")
        canvas.setFillColor(colors.HexColor(ink))
        canvas.setFont("Helvetica-Bold", 16)
        canvas.drawRightString(44 + width, 772, "FOLHA DE REPARAÇÃO")
        canvas.setFont("Helvetica", 11)
        canvas.drawRightString(44 + width, 752, f"#{ref}     /     {_date(row.get('date'))}")
        canvas.setStrokeColor(colors.HexColor(line_color))
        canvas.line(44, 51, 44 + width, 51)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor(muted))
        canvas.drawString(44, 34, "IndutechPro    /    Folha de reparação    /    Documento processado por computador")
        canvas.drawRightString(44 + width, 34, f"#{ref}     ·     Pág. {doc.page}")
        canvas.restoreState()

    story = []
    business = [company["company_name"]]
    if company["company_tax_id"]:
        business.append("NIF " + company["company_tax_id"])
    story.append(para("   ·   ".join(business), 10, ink, True))
    for key in ("company_address", "company_contact"):
        if company[key]:
            story.append(para(company[key], 9, muted))
    story.append(Spacer(1, 17))
    client = [para("CLIENTE", 8, accent, True), para(row.get("client") or "—", 12, ink, True)]
    machine = [para("EQUIPAMENTO", 8, accent, True), para(row.get("problem_summary") or "—", 12, ink, True)]
    for target, key, label in [
        (client, "client_phone", "Tel. "),
        (client, "client_nif", "NIF "),
        (client, "client_address", ""),
        (machine, "device_imei", "Série / IMEI  "),
        (machine, "warranty_number", "Garantia n.º  "),
    ]:
        if row.get(key):
            target.append(para(label + str(row[key]), 9, muted))
    story.extend(
        [
            grid(
                [[client, machine]],
                [width / 2] * 2,
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(pale)),
                    ("LEFTPADDING", (0, 0), (-1, -1), 12),
                    ("TOPPADDING", (0, 0), (-1, -1), 11),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 11),
                ],
            ),
            Spacer(1, 17),
        ]
    )
    if row.get("description"):
        title = para("DESCRIÇÃO DA AVARIA", 8, accent, True)
        title.keepWithNext = True
        story.extend([title, Spacer(1, 4), para(row["description"]), Spacer(1, 16)])
    if items:
        rows = [
            [
                para(label, 8, "#FFFFFF", True, i > 1)
                for i, label in enumerate(["CÓDIGO", "COMPONENTES E SERVIÇOS", "QTD.", "UNITÁRIO", "LÍQUIDO"])
            ]
        ]
        for item in items:
            rows.append(
                [
                    para(item["code"], 9, muted),
                    para(item["name"], 9),
                    *(para(value, 9, ink, False, True) for value in _numeric_cells(item)),
                ]
            )
        widths = _calculate_items_table_widths(items, width)
        widths[1] -= 10
        widths[2] += 10
        story.append(
            grid(
                rows,
                widths,
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(ink)),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F6F8FA")]),
                    ("LINEBELOW", (0, 1), (-1, -1), 0.4, colors.HexColor(line_color)),
                ],
                1,
            )
        )
    notes = [para("PAGAMENTO", 8, muted, True), para(row.get("payment_status") or "Pendente", 13, accent, True)]
    for key, label in (("paid_at", "Pago em"), ("due_date", "Entrega prevista"), ("warranty_until", "Garantia até")):
        if key == "paid_at" and row.get("payment_status") != "Pago":
            continue
        if row.get(key):
            notes.append(para(label + "  " + _date(row[key]), 9, muted))
    if row.get("invoice_ref"):
        notes.extend([Spacer(1, 5), para("FATURA", 8, muted, True), para(row["invoice_ref"], 10, ink, True)])
    if legacy_note:
        notes.extend([Spacer(1, 6), para(legacy_note, 8, muted)])
    # Never infer historical labour from today's rates or a component's code.
    subtotals = []
    if snapshot.get("rate") is not None and row.get("hours_worked"):
        labor = line(row["hours_worked"], snapshot["rate"])
        if 0 < labor < net and all(item["total"] is not None for item in items):
            subtotals.append(("Líquido sem mão de obra", money(net - labor)))
    subtotals.extend([("Subtotal líquido", net), (f"IVA ({vat:g}%)", tax)])
    summary = grid(
        [
            [para(label), para(format_currency(value), 10, ink, True, True)]
            for label, value in subtotals
        ] + [[para("TOTAL", 12, ink, True), para(format_currency(gross), 12, ink, True, True)]],
        [134, 95],
        [
            ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#FFE7DB")),
            ("LINEABOVE", (0, -1), (-1, -1), 1, colors.HexColor(accent)),
        ],
    )
    story.append(
        KeepTogether(
            [
                Spacer(1, 13),
                grid(
                    [[notes, summary]],
                    [width - 229, 229],
                    [("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)],
                ),
            ]
        )
    )
    doc.build(story, onFirstPage=decorate, onLaterPages=decorate)
    return True
