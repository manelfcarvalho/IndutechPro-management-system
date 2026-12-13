"""Operações da oficina."""

from tkinter import messagebox

import customtkinter as ctk

from ui.utils import run_db_operation


def data_menu(page):
    db = page.app.db_manager
    win = window(page, "Dados e cópias", "460x320")

    def backup():
        win.destroy()

        def finish(ok, error):
            if ok:
                messagebox.showinfo("Cópia guardada", db.last_backup)
            else:
                messagebox.showerror("Falha", str(error or db.backup_error))

        run_db_operation(page.app.root, lambda: db.create_backup(full=True), finish)

    from datetime import datetime
    from pathlib import Path

    files = (Path(db.db_path).parent.parent / "backups").glob("**/backup_loja_*.db")
    newest = max(files, key=lambda p: p.stat().st_mtime, default=None)
    status = datetime.fromtimestamp(newest.stat().st_mtime).strftime("%d/%m/%Y %H:%M") if newest else "sem cópias"
    ctk.CTkLabel(win, text=f"Última cópia local · {status}").pack(pady=8)
    for label, fn in [
        ("Criar cópia com anexos", backup),
        ("Exportar Excel", page.export_master_excel),
        ("Restaurar base SQLite", lambda: (win.destroy(), page.restore_backup())),
    ]:
        ctk.CTkButton(win, text=label, command=fn).pack(pady=8, padx=20, fill="x")
    ctk.CTkLabel(
        win,
        text="O Excel serve para consulta. O restauro usa o ficheiro .db.\nOs anexos são repostos separadamente.",
        wraplength=410,
    ).pack()


def window(page, title, size="740x530"):
    win = ctk.CTkToplevel(page)
    win.title(title)
    win.geometry(size)
    win.transient(page.app.root)
    return win


def client_history(page, client):
    win = window(page, client["name"])
    from ui.grid import Grid

    db = page.app.db_manager
    summary = ctk.CTkLabel(win, text="A carregar…")
    summary.pack(pady=12)
    table = Grid(win, "clients", lambda row: job(page, row))
    table.pack(fill="both", expand=True, padx=14)
    bar = ctk.CTkFrame(win, fg_color="transparent")
    bar.pack(fill="x", padx=14, pady=10)
    position = ctk.CTkLabel(bar, text="")
    position.pack(side="left")
    offset = 0
    size = 20

    def load(delta=0):
        nonlocal offset
        offset = max(0, offset + delta * size)
        previous.configure(state="disabled")
        following.configure(state="disabled")

        def fetch():
            with db.get_connection() as conn:
                totals = conn.execute(
                    "SELECT count(*), coalesce(sum(total),0), "
                    "coalesce(sum(CASE WHEN payment_status='Pago' THEN total ELSE 0 END),0) "
                    "FROM repairs WHERE client_id=?",
                    (client["id"],),
                ).fetchone()
                rows = conn.execute(
                    "SELECT id, client, date, problem_summary, device_imei, repair_status, payment_status, "
                    "total, due_date, warranty_until FROM repairs WHERE client_id=? "
                    "ORDER BY date DESC,id DESC LIMIT ? OFFSET ?",
                    (client["id"], size, offset),
                )
                return totals, [dict(row) for row in rows]

        def display(data, error):
            if not win.winfo_exists():
                return
            if error:
                summary.configure(text=str(error))
                return
            from ui.kit import money

            (count, total, paid), rows = data
            summary.configure(
                text=f"{count} obras   ·   Pago {money(paid)}   ·   Por pagar {money(total - paid)}   (sem IVA)"
            )
            table.show(rows, "Sem obras registadas.")
            position.configure(text=f"{offset + 1} – {offset + len(rows)} de {count}" if rows else "")
            previous.configure(state="normal" if offset else "disabled")
            following.configure(state="normal" if offset + len(rows) < count else "disabled")

        run_db_operation(page.app.root, fetch, display)

    following = ctk.CTkButton(bar, text="Seguinte", width=90, command=lambda: load(1))
    following.pack(side="right")
    previous = ctk.CTkButton(bar, text="Anterior", width=90, command=lambda: load(-1))
    previous.pack(side="right", padx=6)
    load()


def job(page, repair):
    from datetime import date

    db = page.app.db_manager
    rid = repair["id"]
    win = window(page, f"Obra #{rid} · {repair['client']}", "400x250")
    fields = {}
    for key, title in [("due_date", "Entrega prevista"), ("warranty_until", "Garantia até")]:
        ctk.CTkLabel(win, text=title + " (AAAA-MM-DD)").pack()
        fields[key] = ctk.CTkEntry(win, width=255)
        fields[key].insert(0, repair.get(key) or "")
        fields[key].pack()

    def save():
        try:
            values = [
                date.fromisoformat(e.get().strip()).isoformat() if e.get().strip() else None for e in fields.values()
            ]
        except ValueError:
            messagebox.showwarning("Data inválida", "Use AAAA-MM-DD.", parent=win)
            return
        with db.get_connection() as conn:
            conn.execute("UPDATE repairs SET due_date=?, warranty_until=? WHERE id=?", (*values, rid))
            conn.commit()
        repair.update(zip(fields, values))
        win.destroy()
        page.refresh_data()

    ctk.CTkButton(win, text="Guardar datas", command=save).pack(pady=8)


def inventory(page, initial=None):
    from tkinter import ttk

    db = page.app.db_manager
    win = window(page, "Inventário · fornecedores e movimentos", "870x590")
    query = ctk.CTkEntry(win, placeholder_text="Código, fornecedor, referência ou localização")
    query.pack(fill="x", padx=14, pady=10)
    cols = ("Código", "Nome", "Fornecedor", "Ref.", "Local", "Stock", "Mínimo", "Pedir")
    table = ttk.Treeview(win, columns=cols, show="headings", height=10)
    for col, width in zip(cols, (95, 160, 130, 90, 90, 60, 65, 60)):
        table.heading(col, text=col)
        table.column(col, width=width)
    table.pack(fill="both", expand=True, padx=14)
    bar = ctk.CTkFrame(win, fg_color="transparent")
    bar.pack(fill="x", padx=14, pady=4)
    status = ctk.CTkLabel(bar, text="")
    status.pack(side="left")
    offset = generation = 0
    size = 40
    timer = None
    form = ctk.CTkFrame(win)
    form.pack(fill="x", padx=14, pady=6)
    fields = []
    for label in ("Local", "Mínimo", "Fornecedor", "Referência"):
        ctk.CTkLabel(form, text=label).pack(side="left", padx=4)
        entry = ctk.CTkEntry(form, width=100)
        fields.append(entry)
        entry.pack(side="left")
    log_bar = ctk.CTkFrame(win, fg_color="transparent")
    log_bar.pack(fill="x", padx=14)
    log_title = ctk.CTkLabel(log_bar, text="Movimentos")
    log_title.pack(side="left")
    log_start = log_generation = 0
    log = ctk.CTkTextbox(win, height=105)
    log.pack(fill="x", padx=14, pady=8)

    def load(event=None, delta=0, focus_id=None):
        nonlocal timer, generation, offset
        generation += 1
        request = generation
        if timer:
            win.after_cancel(timer)
        offset = 0 if event else max(0, offset + delta * size)
        term, low, start = query.get(), page.low.get(), offset
        previous.configure(state="disabled")
        following.configure(state="disabled")

        def run():
            run_db_operation(
                page.app.root,
                lambda: db.search_stock_smart(term, size + 1, start, low),
                lambda rows, error: display(rows, error, request, focus_id),
            )

        timer = win.after(150 if event else 0, run)

    def display(rows, error, request, focus_id):
        if request != generation or not win.winfo_exists():
            return
        if error:
            status.configure(text=str(error))
            return
        table.delete(*table.get_children())
        log_title.configure(text="Movimentos")
        newer.configure(state="disabled")
        older.configure(state="disabled")
        log.configure(state="normal")
        log.delete("1.0", "end")
        log.configure(state="disabled")
        for field in fields:
            field.delete(0, "end")
        previous.configure(state="normal" if offset else "disabled")
        following.configure(state="normal" if len(rows) > size else "disabled")
        status.configure(text=f"Peças {offset + 1} – {offset + min(len(rows), size)}" if rows else "Sem resultados")
        for part in rows[:size]:
            table.insert(
                "",
                "end",
                iid=str(part["id"]),
                values=(
                    part["code"],
                    part["name"],
                    part["supplier"] or "",
                    part["supplier_ref"] or "",
                    part["location"] or "",
                    part["qty"],
                    part["minimum"],
                    max(0, part["minimum"] - part["qty"]),
                ),
            )

        if focus_id and table.exists(str(focus_id)):
            table.selection_set(str(focus_id))
            table.see(str(focus_id))

    def select(event):
        if not table.selection():
            return
        row = table.item(table.selection()[0], "values")
        for field, index in zip(fields, (4, 6, 2, 3)):
            field.delete(0, "end")
            field.insert(0, row[index])
        movements()

    def movements(direction=0):
        nonlocal log_start, log_generation
        selection = table.selection()
        if not selection:
            return
        code = table.item(selection[0], "values")[0]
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
            if not win.winfo_exists() or token != log_generation or table.selection() != selection:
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
                    f"{r['created']}    {r['reason']}    {r['delta']:+d}    Saldo {r['balance']}\n" for r in rows[:100]
                ),
            )
            log.configure(state="disabled")

        run_db_operation(page.app.root, fetch, display)

    older = ctk.CTkButton(log_bar, text="Mais antigos", width=110, state="disabled", command=lambda: movements(1))
    older.pack(side="right")
    newer = ctk.CTkButton(log_bar, text="Mais recentes", width=110, state="disabled", command=lambda: movements(-1))
    newer.pack(side="right", padx=6)

    def save():
        if not table.selection():
            return
        local, minimum, supplier, ref = [field.get().strip() for field in fields]
        if not minimum.isdecimal() or len(minimum) > 8:
            messagebox.showwarning("Mínimo inválido", "Indique um número inteiro positivo ou zero.", parent=win)
            return
        with db.get_connection() as conn:
            conn.execute(
                "UPDATE components SET location=?,minimum=?,supplier=?,supplier_ref=? WHERE id=?",
                (local, int(minimum), supplier, ref, table.selection()[0]),
            )
            conn.commit()
        page.refresh_data(force=True)
        load(focus_id=table.selection()[0])

    following = ctk.CTkButton(bar, text="Seguinte", width=90, command=lambda: load(delta=1))
    following.pack(side="right")
    previous = ctk.CTkButton(bar, text="Anterior", width=90, command=lambda: load(delta=-1))
    previous.pack(side="right", padx=6)
    ctk.CTkButton(form, text="Guardar", width=85, command=save).pack(side="right", padx=6)
    table.bind("<<TreeviewSelect>>", select)
    query.bind("<KeyRelease>", load)
    if initial:
        query.insert(0, initial["code"])
    load(focus_id=initial["id"] if initial else None)
