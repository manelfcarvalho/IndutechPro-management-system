"""One form for both new parts and stock corrections."""

import os
import subprocess
import sys
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as c

from database import stock_form
from ui import kit as k
from ui.utils import run_db_operation


def open_editor(page, component_id=None):
    db = page.app.db_manager

    def load():
        row = db.get_component_by_id(component_id) if component_id else None
        if component_id and not row:
            raise ValueError("Esta peça já não existe.")
        return row, db.get_setting("default_margin", "30")

    def ready(data, error):
        if error:
            messagebox.showerror("Stock", str(error))
        else:
            StockEditor(page, *data)

    run_db_operation(page.app.root, load, ready)


class StockEditor(c.CTkToplevel):
    def __init__(self, page, row, margin):
        super().__init__(page.app.root, fg_color=k.BG)
        self.page, self.original, self.db = page, row, page.app.db_manager
        self.entries = {}
        self.pdf = None
        self.saving = False
        self.transient(page.app.root)
        self.geometry(f"785x{min(615, self.winfo_screenheight() - 90)}")
        self.minsize(690, 475)
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.bind("<Escape>", lambda event: self.cancel())
        self.title("Editar peça" if row else "Nova peça")
        footer = k.frame(self)
        footer.pack(side="bottom", fill="x", padx=20, pady=(10, 16))
        self.save_button = k.button(footer, "Guardar alterações" if row else "Criar peça", self.submit, "main", "check")
        self.save_button.pack(side="right")
        k.button(footer, "Cancelar", self.cancel, "quiet").pack(side="right", padx=8)
        self.balance = k.label(footer, "", 13, k.GREEN, True)
        self.balance.pack(side="left")
        head = k.frame(self)
        head.pack(fill="x", padx=20, pady=(15, 12))
        k.label(head, self.title(), 24, k.INK, True).pack(side="left")
        k.label(head, "Preços sem IVA", 12, k.MUTED).pack(side="right")
        body = c.CTkScrollableFrame(self, fg_color=k.BG, scrollbar_button_color=k.EDGE)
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
        self.fields(left, ("name", "Nome da peça *"))
        self.fields(left, ("supplier", "Fornecedor"), ("supplier_ref", "Ref. do fornecedor"))
        self.fields(left, ("location", "Localização"))
        self.fields(right, ("preco_compra", "Compra · €"), ("margin", "Margem · %"))
        self.fields(right, ("price", "Venda · €"))
        self.fields(right, ("qty", "Stock · un."), ("minimum", "Mínimo · un."))
        self.hint = k.label(right, "", 12, k.MUTED, wraplength=275, justify="left")
        self.hint.pack(fill="x", padx=15, pady=(9, 4))
        k.button(right, "Aplicar margem ao preço", self.calculate, "normal").pack(anchor="w", padx=15, pady=(8, 14))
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
        for key, entry in self.entries.items():
            value = defaults.get(key)
            if key in ("price", "preco_compra", "margin"):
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
        self.preview()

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
            self.hint.configure(text="Verifique a compra e a margem.", text_color=k.RED)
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
            self.hint.configure(
                text=f"Venda sugerida   {k.money(suggested)}\nA margem é uma simulação para esta peça.",
                text_color=k.MUTED,
            )
        except (ValueError, ArithmeticError):
            self.balance.configure(text="Verifique os valores", text_color=k.GOLD)
            self.hint.configure(text="Verifique a compra, a margem e as quantidades.", text_color=k.GOLD)

    def attach(self):
        path = filedialog.askopenfilename(parent=self, filetypes=[("Ficha técnica", "*.pdf")])
        if path:
            self.pdf = path
            self.attach_button.configure(text="PDF selecionado")
            self.view.pack(side="left", padx=5)

    def open_pdf(self):
        path = Path(self.pdf or self.path)
        if not path.is_absolute():
            path = Path(self.db.db_path).parent.parent / path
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

    def submit(self):
        if self.saving:
            return
        fields = {key: entry.get() for key, entry in self.entries.items()}
        try:
            stock_form.sale_price(fields["preco_compra"], fields["margin"])
            data = stock_form.values(fields, self.original)
        except (ValueError, ArithmeticError) as exc:
            return messagebox.showwarning("Verificar peça", str(exc), parent=self)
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
                messagebox.showerror("Guardar peça", str(error), parent=self)
                return
            self.destroy()
            self.page.refresh_data(force=True)

        run_db_operation(self.page.app.root, lambda: stock_form.save(self.db, fields, self.original, pdf), finish)
