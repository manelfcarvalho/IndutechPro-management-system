"""Client record with bounded history and payment actions."""

from tkinter import messagebox
from ui.panel import Panel
from database.office import display_row
from ui import kit as k
from ui.grid import Grid
from ui.utils import run_db_operation


def history(db, client_id, mode, offset, size=20):
    with db.get_connection() as conn:
        total, paid_n, paid, due = conn.execute(
            """
            SELECT count(*),count(*) FILTER(WHERE payment_status='Pago'),
            coalesce(sum(total) FILTER(WHERE payment_status='Pago'),0),
            coalesce(sum(total) FILTER(WHERE payment_status='Pendente'),0)
            FROM repairs WHERE client_id=?""",
            (client_id,),
        ).fetchone()
        count = {"Pago": paid_n, "Pendente": total - paid_n}.get(mode, total)
        offset = min(max(0, offset), max(0, (count - 1) // size) * size)
        where = "client_id=?"
        args = [client_id]
        if mode in ("Pago", "Pendente"):
            where += " AND payment_status=?"
            args.append(mode)
        rows = conn.execute(
            f"""SELECT id,client,date,problem_summary,device_imei,repair_status,payment_status,paid_at,
            total,due_date,warranty_until FROM repairs WHERE {where} ORDER BY date DESC,id DESC LIMIT ? OFFSET ?""",
            (*args, size, offset),
        )
        return (total, paid, due), [display_row(row) for row in rows], count, offset


def client_history(page, client):

    app = page.app
    db = app.db_manager
    if not app.close_panel():
        return
    win = Panel(app, "Ficha de cliente", 665)
    page.grid_view.mark(client["id"])
    win.owner_grid = page.grid_view
    body = k.frame(win)
    body.pack(fill="both", expand=True, padx=19, pady=16)
    top = k.frame(body)
    top.pack(fill="x")

    def leave(action):
        win.destroy()
        action()

    def button(title, fn, role="quiet"):
        k.button(top, title, lambda: leave(fn), role).pack(side="right", padx=3)

    button("Nova reparação", lambda: app.new_for(client), "main")
    button("Editar", lambda: page.open_client_dialog(client), "normal")
    button("Eliminar", lambda: page.delete_client(client), "danger")
    k.label(top, client["name"], 21, k.INK, True, wraplength=225, justify="left").pack(side="left")
    details = [client.get("phone"), "NIF " + client["nif"] if client.get("nif") else "", client.get("address")]
    k.label(body, "    ·    ".join(filter(None, details)), 13, k.MUTED, wraplength=650, justify="left").pack(
        anchor="w", pady=(4, 13)
    )
    cards = k.frame(body)
    cards.pack(fill="x", pady=(0, 12))
    stats = []
    for i, (name, color) in enumerate(
        [("Obras", k.INK), ("Recebido · sem IVA", k.GREEN), ("Por receber · sem IVA", k.GOLD)]
    ):
        cards.grid_columnconfigure(i, weight=1, uniform="stats")
        box = k.card(cards)
        box.grid(row=0, column=i, sticky="ew", padx=(0 if not i else 5, 0 if i == 2 else 5))
        k.label(box, name, 12, k.MUTED, True).pack(anchor="w", padx=13, pady=(11, 4))
        amount = k.label(box, "—", 19, color, True)
        amount.pack(anchor="w", padx=13, pady=(0, 10))
        stats.append(amount)
    panel = k.card(body)
    panel.pack(fill="both", expand=True)
    head = k.frame(panel)
    head.pack(fill="x", padx=12, pady=10)
    k.label(head, "Histórico", 16, k.INK, True).pack(side="left")
    mode = k.menu(head, ["Todas as obras", "Pago", "Pendente"], lambda _: load(0), 156)
    mode.pack(side="right")
    k.label(head, "Clique para alterar o pagamento.", 12, k.MUTED).pack(side="right", padx=8)
    offset = generation = 0
    busy = False

    def quick(row, key, event):
        nonlocal busy
        if key != "payment_status":
            return False
        if busy:
            return True
        old = row["payment_status"]
        new = "Pendente" if old == "Pago" else "Pago"
        prompt = "Voltar a marcar como pendente" if old == "Pago" else "Registar pagamento"
        if messagebox.askyesno(
            prompt, f"{prompt} da obra #{row['id']}?\nValor sem IVA   {k.money(row['total'])}", parent=win
        ):
            busy = True

            def change():
                with db.get_connection() as conn:
                    cursor = conn.execute(
                        "UPDATE repairs SET payment_status=? WHERE client_id=? AND id=? AND payment_status=? AND total=?",
                        (new, client["id"], row["id"], old, row["total"]),
                    )
                    conn.commit()
                    return cursor.rowcount

            def done(ok, error):
                nonlocal busy
                busy = False
                if not ok:
                    messagebox.showwarning("Pagamento", str(error or "O registo já mudou."), parent=app.root)
                if win.winfo_exists():
                    load(offset)
                app.pages[app.current_page_name].refresh_data()

            run_db_operation(app.root, change, done)
        return True

    bar = k.frame(panel)
    bar.pack(side="bottom", fill="x", padx=12, pady=9)
    position = k.label(bar, "", 12, k.MUTED)
    position.pack(side="left")

    def open_repair(row):
        from database.office import Query, read

        def ready(result, error):
            if not win.winfo_exists():
                return
            if error or not result[0]:
                return messagebox.showwarning("Obra", str(error or "Obra indisponível."))
            app.open_result("clients", result[0][0])

        run_db_operation(app.root, lambda: read(db, Query("clients", "#" + str(row["id"]))), ready)

    table = Grid(panel, "history", open_repair, quick=quick)
    table.pack(fill="both", expand=True, padx=2)

    def load(start):
        nonlocal generation
        generation += 1
        token = generation
        selection = mode.get()
        for b in (previous, following):
            b.configure(state="disabled")

        def display(data, error):
            nonlocal offset
            if token != generation or not win.winfo_exists():
                return
            if error:
                table.show([], str(error))
                return
            (total, paid, due), rows, count, offset = data
            for label, value in zip(stats, (str(total), k.money(paid), k.money(due))):
                label.configure(text=value)
            table.show(rows, "Sem obras para este filtro.")
            position.configure(text=f"{offset + 1} – {offset + len(rows)} de {count}" if rows else "0 obras")
            previous.configure(state="normal" if offset else "disabled")
            following.configure(state="normal" if offset + len(rows) < count else "disabled")

        run_db_operation(app.root, lambda: history(db, client["id"], selection, start), display)

    following = k.button(bar, "Seguinte", lambda: load(offset + 20))
    following.pack(side="right")
    previous = k.button(bar, "Anterior", lambda: load(offset - 20), "quiet")
    previous.pack(side="right", padx=6)
    load(0)
    return win
