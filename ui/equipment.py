"""Equipment history, without changing the owner or the draft."""

from database.equipment import matches, serial_key
from database.office import read, Query
from ui import kit as k
from ui.panel import Panel, Scroll, short_date
from ui.utils import run_db_operation


def show_equipment(app, serial):
    serial = serial_key(serial)
    if not serial or not app.close_panel():
        return
    panel = Panel(app, "Histórico do equipamento", 525)
    k.label(panel, serial, 21, k.INK, True, wraplength=455).pack(anchor="w", padx=18)
    summary = k.label(panel, "A consultar…", 13, k.MUTED)
    summary.pack(anchor="w", padx=18, pady=(4, 10))
    footer = k.frame(panel, height=1)
    footer.pack(side="bottom", fill="x", padx=15, pady=12)
    body = Scroll(panel, fg_color=k.BG, scrollbar_button_color=k.EDGE)
    body.pack(fill="both", expand=True, padx=12)

    def open_job(rid):
        def ready(data, error):
            if panel.winfo_exists():
                if error or not data[0]:
                    summary.configure(text="Reparação indisponível.")
                else:
                    app.open_result("clients", data[0][0])

        run_db_operation(app.root, lambda: read(app.db_manager, Query("clients", f"#{rid}")), ready)

    def load(offset):
        for widget in footer.winfo_children():
            widget.destroy()

        def display(result, error):
            if not panel.winfo_exists():
                return
            if error:
                summary.configure(text=str(error))
                return
            rows, count = result
            summary.configure(
                text=("1 registo" if count == 1 else f"{count} registos")
                + " com esta série ou IMEI · confirme o cliente"
                if count
                else "Sem registos anteriores."
            )
            for child in body.winfo_children():
                child.destroy()
            for row in rows:
                box = k.card(body)
                box.pack(fill="x", padx=5, pady=5)

                def line(text, color=k.INK, bold=False):
                    k.label(box, text, 13, color, bold, wraplength=412, justify="left").pack(
                        anchor="w", padx=13, pady=3
                    )

                top = k.frame(box)
                top.pack(fill="x", padx=12, pady=8)
                k.button(top, f"Reparação #{row['id']}", lambda rid=row["id"]: open_job(rid), "normal", "arrow").pack(
                    side="left"
                )
                k.label(top, short_date(row["date"]), 13, k.MUTED).pack(side="right")
                line(f"{row['client']}   ·   {row['problem_summary'] or 'Equipamento'}", bold=True)
                line(row["description"] or "Sem descrição", k.MUTED)
                if row["components"]:
                    line("Componentes · " + row["components"])
                if row["technical_notes"]:
                    line("Notas internas · " + row["technical_notes"], k.BLUE)
                if row["warranty_until"]:
                    line(
                        ("Garantia em vigor até " if row["covered"] else "Fim da garantia · ")
                        + short_date(row["warranty_until"]),
                        k.GREEN if row["covered"] else k.MUTED,
                    )
                k.label(box, k.money(row["total"]) + " sem IVA", 14, k.INK, True).pack(
                    anchor="w", padx=13, pady=(5, 12)
                )
            body._parent_canvas.yview_moveto(0)
            if offset:
                k.button(footer, "Anterior", lambda: load(offset - 5)).pack(side="left")
            if offset + 5 < count:
                k.button(footer, "Seguinte", lambda: load(offset + 5)).pack(side="right")

        run_db_operation(app.root, lambda: matches(app.db_manager, serial, offset), display)

    load(0)
    return panel
