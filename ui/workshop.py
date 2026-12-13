"""Operações da oficina."""

from tkinter import messagebox

import customtkinter as ctk


def data_menu(page):
    from ui.utils import run_db_operation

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
    with page.app.db_manager.get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM repairs WHERE client_id=? ORDER BY date DESC,id DESC", (client["id"],)
        ).fetchall()
    paid = sum(r["total"] for r in rows if r["payment_status"] == "Pago")
    unpaid = sum(r["total"] for r in rows) - paid
    ctk.CTkLabel(
        win, text=f"{len(rows)} obras   ·   Pago {paid:.2f} €   ·   Por pagar {unpaid:.2f} €   (sem IVA)"
    ).pack(pady=12)
    box = ctk.CTkScrollableFrame(win)
    box.pack(fill="both", expand=True, padx=14, pady=10)
    for row in rows:
        label = f"#{row['id']}   {row['date'][:10]}   {row['problem_summary']}   {row['device_imei']}   {row['repair_status']}   {row['total']:.2f} €"
        ctk.CTkButton(box, anchor="w", text=label, command=lambda r=dict(row): job(page, r)).pack(fill="x", pady=3)


def job(page, repair):
    from datetime import date
    from pathlib import Path
    from tkinter import filedialog
    from uuid import uuid4

    from PIL import Image, ImageOps

    db = page.app.db_manager
    rid = repair["id"]
    win = window(page, f"Obra #{rid} · {repair['client']}", "570x540")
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
    folder = Path(db.db_path).parent.parent / "assets" / "repairs" / str(rid)
    box = ctk.CTkScrollableFrame(win, orientation="horizontal", height=175)

    def show(path):
        with Image.open(path) as src:
            image = ImageOps.contain(src, (200, 150))
        preview = ctk.CTkImage(light_image=image, dark_image=image, size=image.size)
        ctk.CTkButton(box, image=preview, text="", command=lambda: Image.open(path).show()).pack(side="left", padx=6)

    def add():
        path = filedialog.askopenfilename(parent=win, filetypes=[("Imagens", "*.png *.jpg *.jpeg")])
        if path:
            try:
                folder.mkdir(parents=True, exist_ok=True)
                dest = folder / (uuid4().hex + ".jpg")
                with Image.open(path) as src:
                    ImageOps.exif_transpose(src).convert("RGB").save(dest, quality=92)
                show(dest)
            except OSError as exc:
                messagebox.showerror("Fotografia", str(exc), parent=win)

    ctk.CTkButton(win, text="Adicionar fotografia", command=add).pack(pady=8)
    box.pack(fill="x", padx=16)
    for path in folder.glob("*.jpg"):
        show(path)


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
    form = ctk.CTkFrame(win)
    form.pack(fill="x", padx=14, pady=6)
    fields = []
    for label in ("Local", "Mínimo", "Fornecedor", "Referência"):
        ctk.CTkLabel(form, text=label).pack(side="left", padx=4)
        entry = ctk.CTkEntry(form, width=100)
        fields.append(entry)
        entry.pack(side="left")
    log = ctk.CTkTextbox(win, height=140)
    log.pack(fill="x", padx=14, pady=8)

    def load(event=None):
        table.delete(*table.get_children())
        for part in db.search_stock_smart(query.get(), -1, low=page.low.get()):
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

    def select(event):
        if not table.selection():
            return
        row = table.item(table.selection()[0], "values")
        for field, index in zip(fields, (4, 6, 2, 3)):
            field.delete(0, "end")
            field.insert(0, row[index])
        log.configure(state="normal")
        log.delete("1.0", "end")
        with db.get_connection() as conn:
            for r in conn.execute("SELECT * FROM movements WHERE code=? ORDER BY id DESC", (row[0],)):
                log.insert("end", f"{r['created']}    {r['reason']}    {r['delta']:+d}    Saldo {r['balance']}\n")
        log.configure(state="disabled")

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
        load()

    ctk.CTkButton(form, text="Guardar", width=85, command=save).pack(side="right", padx=6)
    table.bind("<<TreeviewSelect>>", select)
    query.bind("<KeyRelease>", load)
    if initial:
        query.insert(0, initial["code"])
    load()
    if initial and table.exists(str(initial["id"])):
        table.selection_set(str(initial["id"]))
        table.see(str(initial["id"]))
