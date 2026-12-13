"""One preferences window for all company settings."""

import sys
from datetime import datetime
from tkinter import messagebox

import customtkinter as c

from database import preferences as prefs, recovery
from ui import kit as k
from ui.utils import run_db_operation


def show_settings(app, tab="Empresa", source=None):
    if app.restoring:
        return
    window = getattr(app, "settings_window", None)
    if window and window.winfo_exists():
        window.tabs.set(tab)
        if window.state() == "iconic":
            window.deiconify()
        window.lift()
        window.focus_set()
        return
    app.settings_window = Settings(app, tab, source)


class SettingsPanel(c.CTkScrollableFrame):
    def bind_all(self, sequence=None, func=None, add=None):
        # CTk 5.2.2 registers wheel and Shift callbacks globally and leaves
        # them behind on close. Let the settings window own their lifetime.
        return self.winfo_toplevel().bind(sequence, func, add)


class Settings(c.CTkToplevel):
    def __init__(self, app, tab, source):
        super().__init__(app.root, fg_color=k.BG)
        self.app, self.db, self.source = app, app.db_manager, source
        self.title("Definições da empresa")
        self.geometry(f"665x{min(590, self.winfo_screenheight() - 70)}")
        self.minsize(575, 455)
        # Keep normal Mac windows independently movable. In full screen the
        # dialog needs its parent to stay in the same macOS Space.
        if sys.platform != "darwin" or app.root.attributes("-fullscreen"):
            self.transient(app.root)
        self.entries = {}
        self.rules = []
        self.data = prefs.read(self.db, {**prefs.COMPANY, **prefs.RATES, **prefs.BACKUPS})
        k.label(self, "Definições", 24, k.INK, True).pack(anchor="w", padx=21, pady=(15, 0))
        footer = k.frame(self)
        footer.pack(side="bottom", fill="x", padx=20, pady=14)
        k.button(footer, "Guardar definições", self.save, "main", "check").pack(side="right")
        k.button(footer, "Cancelar", self.destroy, "quiet").pack(side="right", padx=6)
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
        for name in ("Empresa", "Tarifas", "Transporte", "Cópias"):
            self.tabs.add(name)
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
        backups = self.panel("Cópias", "Cópias automáticas locais")
        self.capacity = k.label(backups, "A consultar…", 13, k.GREEN, True, wraplength=485, justify="left")
        self.capacity.pack(anchor="w", pady=(0, 8))
        run_db_operation(app.root, lambda: recovery.usage(self.db), self.show_usage)
        self.fields(
            backups,
            ("backup_hours", "Intervalo · horas"),
            ("backup_count", "Máximo de cópias"),
            ("backup_mib", "Limite · MiB"),
        )
        self.note(
            backups,
            "A base é copiada enquanto a aplicação está aberta e ao fechar. A próxima cópia válida aplica os limites às automáticas mais antigas. A mais recente fica sempre guardada, mesmo que ultrapasse o limite.",
        )
        self.note(backups, "Use Dados e cópias para criar uma cópia completa com os anexos e guardá-la noutro disco.")
        if getattr(app, "backup_error", None):
            self.note(backups, app.backup_error)

    def panel(self, name, title):
        panel = SettingsPanel(self.tabs.tab(name), fg_color=k.PANEL, scrollbar_button_color=k.EDGE)
        panel.pack(fill="both", expand=True, padx=10, pady=6)
        k.label(panel, title, 17, k.INK, True).pack(anchor="w", pady=(9, 12))
        return panel

    def note(self, body, text):
        k.label(body, text, 13, k.MUTED, wraplength=476, justify="left").pack(anchor="w", pady=9)

    def show_usage(self, data, error):
        if not self.winfo_exists():
            return
        if error:
            self.capacity.configure(text=str(error), text_color=k.RED)
            return
        count, size, stamp = data
        latest = datetime.fromtimestamp(stamp).strftime("%d/%m/%Y · %H:%M") if stamp else "Ainda sem cópias"
        self.capacity.configure(text=f"{count} cópias   ·   {size / 1048576:.2f} MiB   ·   {latest}")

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
        self.app.schedule_backup()
        for page in {self.source, self.app.pages.get("service")}:
            if page and page.winfo_exists():
                page.load_rates()
                page.update_total()
        self.destroy()
