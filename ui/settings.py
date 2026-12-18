"""One preferences window for all company settings."""

from tkinter import messagebox

from database import preferences as prefs
from ui import kit as k
from ui.panel import Panel, Scroll


def show_settings(app, tab="Empresa", source=None):
    if app.restoring:
        return
    window = getattr(app, "settings_window", None)
    if window and window.winfo_exists():
        window.select(tab)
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
    # Keep the action bar steady when switching between short forms.
    MIN_FORM_HEIGHT = 300

    def __init__(self, app, tab, source):
        super().__init__(app, "Definições da empresa", 665)
        self.app, self.db, self.source = app, app.db_manager, source
        self.entries = {}
        self.rules = []
        self.data = prefs.read(self.db, {**prefs.COMPANY, **prefs.RATES})
        app.highlight_nav("settings", app.current_page_name)
        self.sections = []
        self.compact = None
        self.buttons = {}
        self.pages = {}
        self.active = None
        navigation = k.frame(self)
        navigation.pack(fill="x", pady=(12, 0))
        for name, icon in (("Empresa", "company"), ("Tarifas", "money"), ("Transporte", "truck")):
            slot = k.frame(navigation)
            slot.pack(side="left", padx=(0, 12))
            button = k.button(slot, name, lambda key=name: self.select(key), "quiet", icon, width=126)
            button.configure(font=k.font(14, True))
            button.pack(pady=(0, 5))
            line = k.frame(slot, k.BG, height=2)
            line.pack(fill="x")
            self.buttons[name] = button, line, icon
        k.frame(self, k.EDGE, height=1).pack(fill="x")
        self.card = k.card(self)
        self.card.pack(fill="x", pady=(20, 0))
        footer = k.frame(self.card)
        footer.pack(side="bottom", fill="x", padx=22, pady=16)
        k.button(footer, "Guardar definições", self.save, "main", "check", width=172).pack(side="right")
        k.button(footer, "Cancelar", self.dismiss, "normal", width=102).pack(side="right", padx=10)
        k.frame(self.card, k.EDGE, height=1).pack(side="bottom", fill="x", padx=1)
        self.body = Scroll(
            self.card, height=self.MIN_FORM_HEIGHT, fg_color=k.PANEL, corner_radius=0, scrollbar_button_color=k.EDGE
        )
        self.body.bind("<Configure>", self.fit, add="+")
        self.body._parent_canvas.bind("<Configure>", self.fit, add="+")
        self.body.pack(fill="both", expand=True, padx=10, pady=(10, 0))
        self.original_fields = {}
        self.original_rules = []
        self.card.bind("<Configure>", self.layout, add="+")
        self.select(tab)
        self.before_close = lambda: (
            (self.field_values() == self.original_fields and self.rule_values() == self.original_rules)
            or messagebox.askyesno("Alterações por guardar", "Descartar alterações às definições?", default="no")
        )

    def field_values(self):
        return {key: entry.get() for key, entry in self.entries.items()}

    def rule_values(self):
        return [(a.get(), b.get()) for a, b in self.rules]

    def build_company(self, company):
        identity = self.section(company, "Identificação", "O nome e o NIF aparecem no cabeçalho da folha de reparação.")
        self.fields(identity, ("company_name", "Nome da empresa"), ("company_tax_id", "NIF"))
        contact = self.section(
            company, "Contactos", "As reimpressões usam os contactos atuais. Os campos em branco não aparecem no PDF."
        )
        self.fields(contact, ("company_address", "Morada"))
        self.fields(contact, ("company_contact", "Telefone e e-mail"))

    def build_rates(self, rates):
        work = self.section(
            rates, "Mão de obra", "Preços sem IVA para novas reparações e orçamentos recalculados com confirmação."
        )
        self.fields(work, ("labor_rate_1", "Mão de obra 1 · €/h"), ("labor_rate_2", "Mão de obra 2 · €/h"))
        self.fields(work, ("placas_price", "Placa · €/un."), ("test_hourly_rate", "Testes · €/h"))
        other = self.section(rates, "Eletricidade e IVA", "O IVA aplica-se ao valor líquido da reparação.")
        self.fields(other, ("electricity_rate", "Eletricidade · €/h"), ("vat_rate", "IVA · %"))

    def build_transport(self, body):
        transport = self.section(
            body,
            "Escalões de transporte",
            "Indique os pesos máximos por ordem crescente. Acima do último limite aplica-se o último preço. Sem escalões, o transporte é gratuito.",
        )
        headings = k.frame(transport)
        headings.pack(fill="x")
        headings.grid_columnconfigure((0, 1), weight=1, uniform="limits")
        headings.grid_columnconfigure(2, minsize=94)
        for i, label in enumerate(("Peso máximo · kg", "Preço · €")):
            k.label(headings, label, 13, k.INK, True).grid(row=0, column=i, sticky="w")
        self.rows = k.frame(transport, height=1)
        self.rows.pack(fill="x")
        k.button(transport, "Adicionar escalão", self.add_rule, "normal", "plus").pack(anchor="w", pady=(10, 0))
        for rule in sorted(self.db.get_transport_rules(), key=lambda r: float(r.get("max", r.get("max_weight", 0)))):
            self.add_rule(rule.get("max", rule.get("max_weight")), rule["price"])

        self.original_rules = self.rule_values()

    def build_page(self, name):
        body = k.frame(self.body)
        self.pages[name] = body
        build = {"Empresa": self.build_company, "Tarifas": self.build_rates, "Transporte": self.build_transport}
        build[name](body)

    def header(self, title):
        self.configure(fg_color=k.BG, corner_radius=0, border_width=0)
        bar = k.frame(self)
        bar.pack(fill="x")
        k.label(bar, title, 26, k.INK, True).pack(side="left")
        k.button(bar, "Fechar", self.dismiss, "quiet", "close").pack(side="right")

    def destroy(self):
        if self.app.panel is self and self.app.nav["settings"].winfo_exists():
            self.app.highlight_nav(self.app.current_page_name, "settings")
        super().destroy()
        if getattr(self.app, "settings_window", None) is self:
            self.app.settings_window = None

    def select(self, name):
        if self.active == name:
            return
        if name not in self.pages:
            self.build_page(name)
        if self.active:
            self.pages[self.active].pack_forget()
        self.active = name
        for key, (button, line, icon) in self.buttons.items():
            color = k.ORANGE if key == name else k.MUTED
            button.configure(text_color=color, image=k.icon(icon, color, 17))
            line.configure(fg_color=color if key == name else k.BG)
        self.pages[name].pack(fill="x")
        self.body._parent_canvas.yview_moveto(0)

    def fit(self, event):
        panel = self.body
        height = max(self.MIN_FORM_HEIGHT, round(panel.winfo_height() / panel._get_widget_scaling()))
        if panel.cget("height") != height:
            panel.configure(height=height)
        overflow = panel.winfo_height() > panel._parent_canvas.winfo_height() + 1
        if overflow != bool(panel._scrollbar.winfo_manager()):
            if overflow:
                panel._scrollbar.grid()
            else:
                panel._scrollbar.grid_remove()

    def section(self, parent, title, note):
        if parent.winfo_children():
            k.frame(parent, k.EDGE, height=1).pack(fill="x", padx=16)
        row = k.frame(parent)
        row.pack(fill="x", padx=16, pady=22)
        intro = k.frame(row)
        k.label(intro, title, 17, k.INK, True).pack(anchor="w")
        description = k.label(intro, note, 13, k.MUTED, wraplength=230, justify="left")
        description.pack(anchor="w", pady=(7, 0))
        fields = k.frame(row)
        self.sections.append((intro, description, fields))
        if self.compact is not None:
            self.arrange_section(intro, description, fields)
        return fields

    def layout(self, event):
        compact = event.width / self._get_widget_scaling() < 810
        if compact == self.compact:
            return
        self.compact = compact
        for section in self.sections:
            self.arrange_section(*section)

    def arrange_section(self, intro, description, fields):
        compact = self.compact
        row = intro.master
        row.grid_columnconfigure(0, minsize=0 if compact else 270, weight=int(compact))
        row.grid_columnconfigure(1, weight=int(not compact))
        description.configure(wraplength=494 if compact else 230)
        intro.grid(row=0, column=0, sticky="nw", pady=(0, 12 if compact else 0))
        fields.grid(row=int(compact), column=int(not compact), sticky="new")

    def input(self, row):
        field = k.field(row, width=80)
        field.configure(height=40)
        field.bind("<FocusIn>", lambda e, f=field: f.configure(border_color=k.ORANGE), add="+")
        field.bind("<FocusOut>", lambda e, f=field: f.configure(border_color=k.EDGE), add="+")
        return field

    def fields(self, parent, *pairs):
        row = k.frame(parent)
        row.pack(fill="x", pady=(14 if len(parent.winfo_children()) > 1 else 0, 0))
        for i, (key, title) in enumerate(pairs):
            row.grid_columnconfigure(i, weight=2 if key == "company_name" else 1, uniform="cols")
            pad = (0, 14) if i < len(pairs) - 1 else 0
            k.label(row, title, 13, k.INK, True).grid(row=0, column=i, sticky="w", padx=pad, pady=(0, 6))
            field = self.input(row)
            field.grid(row=1, column=i, sticky="ew", padx=pad)
            value = self.data[key]
            if key in prefs.RATES and key != "vat_rate":
                try:
                    if float(value) == round(float(value), 2):
                        value = f"{float(value):.2f}"
                except ValueError:
                    pass
            field.insert(0, value if key in prefs.COMPANY else value.replace(".", ","))
            self.entries[key] = field
            self.original_fields[key] = field.get()

    def add_rule(self, weight="", price=""):
        row = k.frame(self.rows)
        row.pack(fill="x", pady=6)
        values = []
        row.grid_columnconfigure((0, 1), weight=1, uniform="limits")
        for i, initial in enumerate((weight, price)):
            field = self.input(row)
            field.insert(0, str(initial).replace(".", ","))
            field.grid(row=0, column=i, sticky="ew", padx=(0, 14))
            values.append(field)
        self.rules.append(values)

        def remove():
            self.rules.remove(values)
            row.destroy()
            if not self.rules:
                self.rows.configure(height=1)

        k.button(row, "Remover", remove, "danger", width=94).grid(row=0, column=2)

    def save(self):
        try:
            prefs.save(
                self.db,
                self.field_values(),
                self.rule_values() if "Transporte" in self.pages else None,
            )
        except Exception as error:
            return messagebox.showwarning("Verificar definições", str(error), parent=self)
        for page in {self.source, self.app.pages.get("service")}:
            if page and page.winfo_exists():
                page.load_rates()
                page.update_total()
        self.destroy()
