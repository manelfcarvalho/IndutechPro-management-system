"""One form for both new parts and stock corrections."""

import os
import subprocess
import sys
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as c

from database import stock_form
from ui import kit as k
from ui.family_picker import FamilyPicker
from ui.panel import Dialog, Scroll
from ui.utils import run_db_operation


def open_editor(page, component_id=None):
    db = page.app.db_manager

    def load():
        row = db.get_component_by_id(component_id) if component_id else None
        if component_id and not row:
            raise ValueError("Este componente já não existe.")
        return row, db.get_setting("default_margin", "30")

    def ready(data, error):
        if error:
            messagebox.showerror("Stock", str(error))
        else:
            StockEditor(page, *data)

    run_db_operation(page.app.root, load, ready)


class StockEditor(Dialog):
    def __init__(self, page, row, margin, *, search="", on_created=None):
        parent = page.winfo_toplevel() if on_created else page.app.root
        super().__init__(parent, fg_color=k.BG)
        self.on_created = on_created
        self.page, self.original, self.db = page, row, page.app.db_manager
        self.entries = {}
        self.pdf = None
        self.saving = False
        self.transient(parent)
        self.geometry(f"785x{min(615, self.winfo_screenheight() - 90)}")
        self.minsize(690, 475)
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.bind("<Escape>", lambda event: self.cancel())
        self.title("Editar componente" if row else "Novo componente")
        footer = k.frame(self)
        footer.pack(side="bottom", fill="x", padx=20, pady=(10, 16))
        self.save_button = k.button(footer, "Guardar alterações" if row else "Criar componente", self.submit, "main", "check")
        self.save_button.pack(side="right")
        k.button(footer, "Cancelar", self.cancel, "quiet").pack(side="right", padx=8)
        self.balance = k.label(footer, "", 13, k.GREEN, True)
        self.balance.pack(side="left")
        head = k.frame(self)
        head.pack(fill="x", padx=20, pady=(15, 12))
        k.label(head, self.title(), 24, k.INK, True).pack(side="left")
        k.label(head, "Preços sem IVA", 12, k.MUTED).pack(side="right")
        body = Scroll(self, fg_color=k.BG, scrollbar_button_color=k.EDGE)
        body.pack(fill="both", expand=True, padx=(13, 4))
        for i in (0, 1):
            body.grid_columnconfigure(i, weight=1, uniform="panels")

        def panel(i, title):
            box = k.card(body)
            box.grid(row=0, column=i, sticky="nsew", padx=5)
            k.label(box, title, 16, k.INK, True).pack(anchor="w", padx=14, pady=(13, 7))
            return box

        left = panel(0, "Identificação")
        right = panel(1, "Preços e existências")
        self.fields(left, ("code", "Código *"), ("family", "Família"))
        self.fields(left, ("name", "Nome do componente *"))
        self.fields(left, ("supplier", "Fornecedor"), ("supplier_ref", "Ref. do fornecedor"))
        self.fields(left, ("location", "Localização"))
        self.fields(right, ("preco_compra", "Compra · €"), ("margin", "Margem · %"))
        self.fields(right, ("price", "Venda · €"))
        self.fields(right, ("qty", "Stock · un."), ("minimum", "Mínimo · un."))
        self.hint = k.label(right, "", 12, k.MUTED, wraplength=275, justify="left")
        self.hint.pack(fill="x", padx=15, pady=(9, 4))
        self.apply_margin = k.button(right, "Aplicar margem ao preço", self.calculate, "normal")
        self.apply_margin.pack(anchor="w", padx=15, pady=(8, 14))
        k.label(left, "Ficha técnica", 12, k.MUTED, True).pack(anchor="w", padx=15, pady=(6, 3))
        attachments = k.frame(left)
        attachments.pack(fill="x", padx=15, pady=(2, 14))
        self.path = (row or {}).get("datasheet_path")
        self.attach_button = k.button(attachments, "Substituir PDF" if self.path else "Anexar PDF", self.attach)
        self.attach_button.pack(side="left")
        self.view = k.button(attachments, "Abrir PDF", self.open_pdf, "quiet")
        if self.path:
            self.view.pack(side="left", padx=5)
        defaults = {"qty": 0, "minimum": 5, "price": 0, "preco_compra": 0, **(row or {}), "margin": margin}
        if on_created:
            defaults["name" if " " in search else "code"] = search
            defaults["qty"] = 1
            self.save_button.configure(text="Criar e adicionar à reparação")
        for key, entry in self.entries.items():
            value = defaults.get(key)
            if key in ("price", "preco_compra"):
                raw = value or 0
                value = (f"{raw:.2f}" if isinstance(raw, (int, float)) and round(raw, 2) == raw else str(raw)).replace(
                    ".", ","
                )
            elif key == "margin":
                value = str(value or 0).replace(".", ",")
            entry.insert(0, str(value if value is not None else ""))
            if key in ("preco_compra", "margin"):
                entry.bind(
                    "<KeyRelease>",
                    lambda e: (
                        self.calculate()
                        if not self.original and e.keysym not in ("Tab", "Left", "Right", "Up", "Down")
                        else self.preview()
                    ),
                )
            elif key in ("qty", "minimum", "price"):
                entry.bind("<KeyRelease>", lambda e: self.preview())
        self.family_picker = FamilyPicker(page.app, left, self.entries["family"])
        self.preview()
        if on_created:
            self.grab_set()
            self.after(120, self.entries["name" if defaults.get("code") else "code"].focus_set)

    def fields(self, parent, *spec):
        row = k.frame(parent)
        row.pack(fill="x", padx=11, pady=(4, 6))
        for i, (name, caption) in enumerate(spec):
            row.grid_columnconfigure(i, weight=1, uniform="fields")
            k.label(row, caption, 12, k.MUTED, True).grid(row=0, column=i, sticky="w", padx=4, pady=(0, 4))
            entry = k.field(row, width=80)
            entry.grid(row=1, column=i, sticky="ew", padx=4)
            self.entries[name] = entry

    def calculate(self):
        try:
            price = stock_form.sale_price(self.entries["preco_compra"].get(), self.entries["margin"].get())
        except (ValueError, ArithmeticError):
            self.preview()
            return
        if not price:
            self.preview()
            return
        entry = self.entries["price"]
        entry.delete(0, "end")
        entry.insert(0, f"{price:.2f}".replace(".", ","))
        self.preview()

    def preview(self):
        fields = {key: entry.get() for key, entry in self.entries.items()}
        try:
            qty = stock_form.units(fields["qty"], "Stock")
            low = stock_form.units(fields["minimum"], "Mínimo")
            self.balance.configure(
                text=f"A encomendar · {low - qty} un." if qty < low else f"Em stock · {qty} un.",
                text_color=k.GOLD if qty < low else k.GREEN,
            )
            suggested = stock_form.sale_price(fields["preco_compra"], fields["margin"])
            self.apply_margin.configure(state="normal" if suggested else "disabled")
            if not suggested:
                self.hint.configure(
                    text="Indique o custo de compra para calcular um preço de venda.", text_color=k.MUTED
                )
                return
            self.hint.configure(
                text=f"Venda sugerida   {k.money(suggested)}\nA margem é uma simulação para este componente.",
                text_color=k.MUTED,
            )
        except (ValueError, ArithmeticError):
            self.apply_margin.configure(state="disabled")
            self.balance.configure(text="Verifique os valores", text_color=k.GOLD)
            self.hint.configure(text="Verifique a compra, a margem e as quantidades.", text_color=k.GOLD)

    def attach(self):
        path = filedialog.askopenfilename(parent=self, filetypes=[("Ficha técnica", "*.pdf")])
        if path:
            self.pdf = path
            self.attach_button.configure(text="PDF selecionado")
            self.view.pack(side="left", padx=5)

    def open_pdf(self):
        path = Path(self.pdf) if self.pdf else stock_form.datasheet_path(self.db, self.path)
        try:
            if not path.is_file() or path.suffix.lower() != ".pdf":
                raise ValueError("Ficha PDF indisponível.")
            if sys.platform == "win32":
                os.startfile(str(path))
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])
        except (OSError, ValueError) as error:
            messagebox.showerror("Ficha técnica", str(error), parent=self)

    def cancel(self):
        if not self.saving:
            self.destroy()
            if self.on_created:
                self.page.stock_editor = None
                self.page.search_entry.focus_set()

    def submit(self):
        if self.saving:
            return
        fields = {key: entry.get() for key, entry in self.entries.items()}
        try:
            stock_form.sale_price(fields["preco_compra"], fields["margin"])
            data = stock_form.values(fields, self.original)
        except (ValueError, ArithmeticError) as exc:
            return messagebox.showwarning("Verificar componente", str(exc), parent=self)
        if self.on_created and not data["qty"]:
            return messagebox.showwarning(
                "Stock em falta", "Indique quantas unidades chegaram para usar uma na reparação.", parent=self
            )
        if self.original and self.original["qty"] != data["qty"]:
            if not messagebox.askyesno(
                "Corrigir stock",
                f"Alterar as existências de {self.original['qty']} para {data['qty']} unidades?",
                parent=self,
            ):
                return
        self.saving = True
        self.save_button.configure(state="disabled")
        pdf = self.pdf

        def finish(key, error):
            self.saving = False
            if error:
                self.save_button.configure(state="normal")
                messagebox.showerror("Guardar componente", str(error), parent=self)
                return
            self.destroy()
            if self.on_created:
                self.page.stock_editor = None
                self.on_created(dict(data, id=key))
            else:
                self.page.refresh_data(force=True)

        run_db_operation(self.page.app.root, lambda: stock_form.save(self.db, fields, self.original, pdf), finish)


def margin_settings(page):
    db = page.app.db_manager
    win = Dialog(page.app.root, fg_color=k.BG)
    win.transient(page.app.root)
    win.geometry("480x335")
    win.minsize(465, 330)
    win.title("Margem de venda")
    body = k.card(win)
    body.pack(fill="both", expand=True, padx=16, pady=16)
    k.label(body, "Margem de venda", 20, k.INK, True).pack(anchor="w", padx=20, pady=(15, 5))
    k.label(body, "Percentagem a acrescentar ao custo de compra", 13, k.MUTED).pack(anchor="w", padx=20)
    entry = k.field(body, width=130)
    entry.pack(anchor="w", padx=20, pady=10)
    entry.insert(0, str(db.get_setting("default_margin", "30")).replace(".", ","))
    bulk = c.CTkSwitch(
        body, text="Recalcular preços dos componentes existentes", font=k.font(13, True), progress_color=k.ORANGE
    )
    bulk.pack(anchor="w", padx=20, pady=(4, 6))
    k.label(
        body,
        "Por defeito, só muda a sugestão para novos componentes.\nA atualização ignora componentes sem custo de compra.",
        12,
        k.MUTED,
        justify="left",
    ).pack(anchor="w", padx=20)
    footer = k.frame(body)
    footer.pack(side="bottom", fill="x", padx=20, pady=16)

    def save():
        value = entry.get()
        try:
            stock_form.sale_price(1, value)
        except (ValueError, ArithmeticError):
            return messagebox.showwarning(
                "Margem inválida", "Indique uma percentagem válida, igual ou superior a zero.", parent=win
            )
        apply_all = bool(bulk.get())
        if apply_all and not messagebox.askyesno(
            "Recalcular preços",
            f"Substituir os preços de venda, incluindo os manuais, aplicando {value}% ao custo de compra positivo?",
            parent=win,
        ):
            return

        def done(count, error):
            if error:
                submit.configure(state="normal")
                messagebox.showerror("Margem", str(error), parent=win)
                return
            win.destroy()
            if apply_all:
                page.refresh_data(force=True)
                messagebox.showinfo("Margem de venda", f"Preços atualizados · {count}", parent=page.app.root)

        submit.configure(state="disabled")
        run_db_operation(page.app.root, lambda: stock_form.set_margin(db, value, reprice=apply_all), done)

    def close():
        if submit.cget("state") == "normal":
            win.destroy()

    submit = k.button(footer, "Guardar", save, "main", width=100)
    submit.pack(side="right")
    k.button(footer, "Cancelar", close, "quiet").pack(side="right", padx=6)
    win.protocol("WM_DELETE_WINDOW", close)
