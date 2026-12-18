"""Operações da empresa."""

from tkinter import messagebox

import customtkinter as ctk

from ui.panel import Dialog
from ui.utils import run_db_operation
from ui.customer import client_history as client_history


def movement_label(reason):
    # Preserve the original audit trail in the database.
    for prefix in ("Obra #", "Edição da obra #", "Reposição da obra #"):
        if reason.startswith(prefix) and reason[len(prefix):].isdigit():
            return reason.replace("Obra", "Reparação").replace("obra", "reparação")
    return reason


def window(page, title, size="740x530"):
    win = Dialog(page)
    win.title(title)
    win.geometry(size)
    win.transient(page.app.root)
    return win


def job(page, repair):
    from datetime import datetime
    from database.equipment import save_details
    from ui import kit as k
    from ui.panel import Panel, short_date

    app = page.app
    if not app.close_panel():
        return
    win = Panel(app, f"Prazos e notas · Reparação #{repair['id']}")
    dates = k.frame(win)
    dates.pack(fill="x", padx=12, pady=(8, 0))
    fields = []
    for i, (key, title) in enumerate((("due_date", "Entrega prevista"), ("warranty_until", "Garantia até"))):
        dates.grid_columnconfigure(i, weight=1, uniform="dates")
        k.label(dates, title, 12, k.MUTED).grid(row=0, column=i, sticky="w", padx=4, pady=(0, 3))
        field = k.field(dates, "DD/MM/AAAA")
        if repair.get(key):
            field.insert(0, short_date(repair[key]))
        field.grid(row=1, column=i, sticky="ew", padx=4)
        fields.append(field)
    k.label(win, "Associar fatura", 13, k.INK, True).pack(anchor="w", padx=16, pady=(14, 4))
    win.invoice = k.field(win, "Ex. FT 2026/00123")
    if repair.get("invoice_ref"):
        win.invoice.insert(0, repair["invoice_ref"])
    win.invoice.pack(fill="x", padx=16)
    k.label(win, "Opcional. A referência aparece no PDF.", 12, k.MUTED).pack(anchor="w", padx=16, pady=(3, 0))
    fields.append(win.invoice)
    k.label(win, "Notas técnicas internas · excluídas do PDF", 13, k.INK, True).pack(anchor="w", padx=16, pady=(15, 5))
    notes = ctk.CTkTextbox(win, fg_color=k.FIELD, text_color=k.INK, font=k.font(), wrap="word")
    notes.insert("1.0", repair.get("technical_notes") or "")

    def values():
        return [field.get().strip() for field in fields] + [notes.get("1.0", "end-1c")]

    initial = values()
    win.before_close = lambda: (
        values() == initial
        or messagebox.askyesno("Alterações por guardar", "Descartar as alterações desta ficha?", default="no")
    )

    def save():
        a, b, invoice, text = values()
        try:
            due, warranty = [datetime.strptime(raw, "%d/%m/%Y").date().isoformat() if raw else None for raw in (a, b)]
        except ValueError:
            return messagebox.showwarning("Data inválida", "Use DD/MM/AAAA ou deixe o campo vazio.")
        try:
            save_details(app.db_manager, repair, text, due, warranty, invoice)
        except Exception as error:
            return messagebox.showerror("Prazos e notas", str(error))
        win.destroy()
        page.refresh_data()

    win.save_button = k.button(win, "Guardar alterações", save, "main", "check")
    win.save_button.pack(side="bottom", pady=14, padx=16, anchor="e")
    notes.pack(fill="both", expand=True, padx=16)
    return win


def inventory(page, initial=None):
    from database.office import Query, read
    from ui import kit as k
    from ui.grid import Grid
    from ui.panel import Panel, short_date

    app = page.app
    if not app.close_panel():
        return
    db = app.db_manager
    win = Panel(app, "Inventário e movimentos", 920)
    query = k.field(win, "Código, componente, fornecedor, referência ou localização")
    query.pack(fill="x", padx=14, pady=6)
    footer = k.frame(win)
    footer.pack(side="bottom", fill="x", padx=14, pady=8)
    bar = k.frame(footer)
    bar.pack(fill="x")
    status = k.label(bar, "", 12, k.MUTED)
    status.pack(side="left")
    offset = generation = log_start = log_generation = 0
    size = 40
    timer = selected = None
    form = k.frame(footer)
    form.pack(fill="x", pady=6)
    fields = []
    keys = ("location", "minimum", "supplier", "supplier_ref")
    for i, title in enumerate(("Local", "Mínimo", "Fornecedor", "Referência")):
        form.grid_columnconfigure(i, weight=1, uniform="fields")
        k.label(form, title, 12, k.MUTED).grid(row=0, column=i, sticky="w", padx=3)
        field = k.field(form, width=70)
        field.grid(row=1, column=i, sticky="ew", padx=3)
        fields.append(field)
    log_bar = k.frame(footer)
    log_bar.pack(fill="x", pady=4)
    log_title = k.label(log_bar, "Selecione um componente", 13, k.INK, True, wraplength=275)
    log_title.pack(side="left")
    log = ctk.CTkTextbox(footer, height=76, fg_color=k.FIELD, text_color=k.MUTED, font=k.font(12))
    log.pack(fill="x", pady=4)

    def clean():
        return not selected or all(
            f.get() == str(selected[key] if selected[key] is not None else "") for f, key in zip(fields, keys)
        )

    def discard():
        return clean() or messagebox.askyesno(
            "Alterações por guardar", "Descartar alterações ao componente?", default="no"
        )

    win.before_close = discard

    def select(row):
        nonlocal selected, log_generation
        if not discard():
            return
        selected = row
        log_generation += 1
        table.mark(row["id"] if row else None)
        for field, key in zip(fields, keys):
            field.configure(state="normal")
            field.delete(0, "end")
            if row and row.get(key) is not None:
                field.insert(0, str(row[key]))
            if not row:
                field.configure(state="disabled")
        save_button.configure(state="normal" if row else "disabled")
        if row:
            movements()
        else:
            log_title.configure(text="Selecione um componente")
            log.configure(state="normal")
            log.delete("1.0", "end")
            log.configure(state="disabled")
            older.configure(state="disabled")
            newer.configure(state="disabled")

    def load(event=None, delta=0, focus_id=None):
        nonlocal generation, timer, offset
        generation += 1
        token = generation
        if timer:
            win.after_cancel(timer)
        start = 0 if event else max(0, offset + delta * size)
        term = query.get().strip()
        mode = page.mode.get()
        q = Query(
            "stock",
            term,
            "" if mode == "Todo o stock" else mode,
            order=table.order,
            desc=table.desc,
            offset=start,
            size=size,
        )

        def run():
            nonlocal timer
            timer = None
            run_db_operation(app.root, lambda: read(db, q), display)

        def display(result, error):
            nonlocal offset, selected
            if token != generation or not win.winfo_exists():
                return
            if error:
                status.configure(text=str(error))
                return
            if not discard():
                return
            rows, count, offset = result
            table.show(rows)
            selected = None
            select(next((row for row in rows if row["id"] == focus_id), None))
            previous.configure(state="normal" if offset else "disabled")
            following.configure(state="normal" if offset + len(rows) < count else "disabled")
            status.configure(text=f"{offset + 1} – {offset + len(rows)} de {count}" if count else "Sem resultados")

        timer = win.after(160 if event else 0, run)

    table = Grid(win, "inventory", select, lambda: load(True))
    table.pack(fill="both", expand=True, padx=14)
    win.table = table
    win.fields = fields
    win.movements = log

    def movements(direction=0):
        nonlocal log_start, log_generation
        selection = selected
        if not selection:
            return
        code = selection["code"]
        log_generation += 1
        token = log_generation
        log_start = max(0, log_start + 100 * direction) if direction else 0
        start = log_start
        older.configure(state="disabled")
        newer.configure(state="disabled")
        log_title.configure(text=f"{code} · A carregar…")
        log.configure(state="normal")
        log.delete("1.0", "end")
        log.configure(state="disabled")

        def fetch():
            with db.get_connection() as conn:
                return conn.execute(
                    "SELECT created,reason,delta,balance FROM movements WHERE code=? ORDER BY id DESC LIMIT 101 OFFSET ?",
                    (code, start),
                ).fetchall()

        def display(rows, error):
            if not win.winfo_exists() or token != log_generation or selected is not selection:
                return
            if error:
                log_title.configure(text=str(error))
                return
            newer.configure(state="normal" if start else "disabled")
            older.configure(state="normal" if len(rows) > 100 else "disabled")
            log_title.configure(
                text=f"{code} · Movimentos {start + 1} – {start + min(len(rows), 100)}" if rows else "Sem movimentos"
            )
            log.configure(state="normal")
            log.insert(
                "end",
                "".join(
                    f"{short_date(r['created'])} {r['created'][11:16]}    {movement_label(r['reason'])}    {r['delta']:+d}    Saldo {r['balance']}\n"
                    for r in rows[:100]
                ),
            )
            log.configure(state="disabled")

        run_db_operation(page.app.root, fetch, display)

    older = k.button(log_bar, "Mais antigos", lambda: movements(1), "quiet")
    older.pack(side="right")
    newer = k.button(log_bar, "Mais recentes", lambda: movements(-1), "quiet")
    newer.pack(side="right")

    def save():
        if not selected:
            return
        local, minimum, supplier, ref = [f.get().strip() for f in fields]
        if not minimum.isdecimal() or len(minimum) > 8:
            return messagebox.showwarning("Mínimo inválido", "Indique um número inteiro positivo ou zero.")
        try:
            with db.get_connection() as conn, conn:
                cursor = conn.execute(
                    """UPDATE components SET location=?,minimum=?,supplier=?,supplier_ref=?
                    WHERE id=? AND location IS ? AND minimum IS ? AND supplier IS ? AND supplier_ref IS ?""",
                    (local, int(minimum), supplier, ref, selected["id"], *(selected[k] for k in keys)),
                )
                if cursor.rowcount != 1:
                    raise ValueError("O componente foi alterado. Volte a abrir o inventário.")
        except Exception as error:
            return messagebox.showerror("Inventário", str(error))
        selected.update(zip(keys, (local, int(minimum), supplier, ref)))
        for field, key in zip(fields, keys):
            field.delete(0, "end")
            field.insert(0, str(selected[key]))
        page.refresh_data(force=True)
        load(focus_id=selected["id"])

    following = k.button(bar, "Seguinte", lambda: load(delta=1))
    following.pack(side="right")
    previous = k.button(bar, "Anterior", lambda: load(delta=-1), "quiet")
    previous.pack(side="right", padx=6)
    save_button = k.button(form, "Guardar", save, "main")
    save_button.grid(row=1, column=4, padx=4)
    win.save_button = save_button
    select(None)
    query.bind("<KeyRelease>", load)
    if initial:
        query.insert(0, initial["code"])
    load(focus_id=initial["id"] if initial else None)
    return win
