"""One preferences window for all company settings."""

from ui.panel import Panel, Scroll
from tkinter import messagebox

import customtkinter as c

from database import preferences as prefs
from ui import kit as k


def show_settings(app, tab="Empresa", source=None):
    if app.restoring:
        return
    window = getattr(app, "settings_window", None)
    if window and window.winfo_exists():
        window.tabs.set(tab)
        window.focus_set()
        return
    if app.close_panel():
        app.settings_window = Settings(app, tab, source)
        editor = getattr(source, "win", None)
        if editor and editor.winfo_exists():
            editor.withdraw()

            def resume(event):
                if event.widget is app.settings_window and editor.winfo_exists():
                    editor.deiconify()

            import tkinter as tk

            tk.Misc.bind(app.settings_window, "<Destroy>", resume, add="+")


class Settings(Panel):
    def __init__(self, app, tab, source):
        super().__init__(app, "Definições da empresa", 665)
        self.app, self.db, self.source = app, app.db_manager, source
        self.entries = {}
        self.rules = []
        self.data = prefs.read(self.db, {**prefs.COMPANY, **prefs.RATES})
        footer = k.frame(self)
        footer.pack(side="bottom", fill="x", padx=20, pady=14)
        k.button(footer, "Guardar definições", self.save, "main", "check").pack(side="right")
        k.button(footer, "Cancelar", self.dismiss, "quiet").pack(side="right", padx=6)
        self.tabs = c.CTkTabview(
            self,
            fg_color=k.PANEL,
            segmented_button_selected_color="#6A3928",
            segmented_button_selected_hover_color="#81422A",
            segmented_button_unselected_color=k.SOFT,
            segmented_button_unselected_hover_color=k.HOVER,
            text_color=k.INK,
        )
        self.tabs.pack(fill="both", expand=True, padx=19)
        for name in ("Empresa", "Tarifas", "Transporte"):
            self.tabs.add(name)
        k.tab_cursors(self.tabs._segmented_button)
        self.tabs.set(tab)
        company = self.panel("Empresa", "Dados a incluir na folha de obra")
        self.fields(company, ("company_name", "Nome da empresa"), ("company_tax_id", "NIF"))
        self.fields(company, ("company_address", "Morada"))
        self.fields(company, ("company_contact", "Telefone e e-mail"))
        self.note(company, "Os campos em branco não aparecem no PDF. As reimpressões usam os contactos atuais.")
        rates = self.panel("Tarifas", "Preços sem IVA")
        self.fields(rates, ("labor_rate_1", "Mão de obra 1 · €/h"), ("labor_rate_2", "Mão de obra 2 · €/h"))
        self.fields(rates, ("placas_price", "Placa · €/un."), ("test_hourly_rate", "Testes · €/h"))
        self.fields(rates, ("electricity_rate", "Eletricidade · €/h"), ("vat_rate", "IVA · %"))
        self.note(rates, "As alterações aplicam-se a novas obras e a orçamentos recalculados com confirmação.")
        transport = self.panel("Transporte", "Escalões de transporte")
        self.note(
            transport,
            "Indique o peso máximo de cada escalão por ordem crescente. Acima do último limite aplica-se o último preço. Sem escalões, o transporte é gratuito.",
        )
        self.rows = k.frame(transport, height=1)
        self.rows.pack(fill="x")
        k.button(transport, "Adicionar escalão", self.add_rule, "normal", "plus").pack(anchor="w", pady=8)
        for rule in sorted(self.db.get_transport_rules(), key=lambda r: float(r.get("max", r.get("max_weight", 0)))):
            self.add_rule(rule.get("max", rule.get("max_weight")), rule["price"])

        def values():
            return ([field.get() for field in self.entries.values()], [(a.get(), b.get()) for a, b in self.rules])

        initial = values()
        self.before_close = lambda: (
            values() == initial
            or messagebox.askyesno("Alterações por guardar", "Descartar alterações às definições?", default="no")
        )

    def panel(self, name, title):
        panel = Scroll(self.tabs.tab(name), fg_color=k.PANEL, scrollbar_button_color=k.EDGE)
        panel.pack(fill="both", expand=True, padx=10, pady=6)
        k.label(panel, title, 17, k.INK, True).pack(anchor="w", pady=(9, 12))
        return panel

    def note(self, body, text):
        k.label(body, text, 13, k.MUTED, wraplength=476, justify="left").pack(anchor="w", pady=9)

    def fields(self, parent, *pairs):
        row = k.frame(parent)
        row.pack(fill="x", pady=6)
        for i, (key, title) in enumerate(pairs):
            row.grid_columnconfigure(i, weight=1, uniform="cols")
            k.label(row, title, 12, k.MUTED, True).grid(row=0, column=i, sticky="w", padx=4, pady=(0, 5))
            field = k.field(row, width=80)
            field.grid(row=1, column=i, sticky="ew", padx=4)
            value = self.data[key]
            if key in prefs.RATES and key != "vat_rate":
                try:
                    if float(value) == round(float(value), 2):
                        value = f"{float(value):.2f}"
                except ValueError:
                    pass
            field.insert(0, value if key in prefs.COMPANY else value.replace(".", ","))
            self.entries[key] = field

    def add_rule(self, weight="", price=""):
        row = k.frame(self.rows)
        row.pack(fill="x", pady=6)
        values = []
        for title, initial in (("Até · kg", weight), ("Preço · €", price)):
            k.label(row, title, 12, k.MUTED).pack(side="left", padx=6)
            field = k.field(row, width=100)
            field.insert(0, str(initial).replace(".", ","))
            field.pack(side="left")
            values.append(field)
        self.rules.append(values)

        def remove():
            self.rules.remove(values)
            row.destroy()
            if not self.rules:
                self.rows.configure(height=1)

        k.button(row, "Remover", remove, "danger").pack(side="right", padx=5)

    def save(self):
        try:
            prefs.save(
                self.db,
                {key: entry.get() for key, entry in self.entries.items()},
                [(a.get(), b.get()) for a, b in self.rules],
            )
        except Exception as error:
            return messagebox.showwarning("Verificar definições", str(error), parent=self)
        for page in {self.source, self.app.pages.get("service")}:
            if page and page.winfo_exists():
                page.load_rates()
                page.update_total()
        self.destroy()
