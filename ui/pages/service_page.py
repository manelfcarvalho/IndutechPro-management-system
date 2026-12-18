"""
Página de Nova Reparação
Permite registar reparações e utilizar componentes do stock
"""

import json
from tkinter import messagebox

import customtkinter as ctk

from database.office import Query, normalize, read
from database.pricing import estimate, line, quantity
from ui import kit as k
from ui.service_dialogs import ServiceDialogs
from ui.panel import Scroll
from ui.utils import run_db_operation


def _safe_int(value, default=0):
    """Converte valores vindos da BD/importacao para int sem rebentar a UI."""
    try:
        if value is None or value == "":
            return default
        return int(float(str(value).strip().replace(",", ".")))
    except (TypeError, ValueError):
        return default


def _safe_float(value, default=0.0):
    """Converte valores vindos da BD/importacao para float sem rebentar a UI."""
    try:
        if value is None or value == "":
            return default
        return float(str(value).strip().replace(",", "."))
    except (TypeError, ValueError):
        return default


def _normalize_component(component: dict) -> dict:
    """Normaliza um componente para uso seguro na UI."""
    if not component:
        return {}

    normalized = dict(component)
    normalized["id"] = _safe_int(normalized.get("id"), default=None)
    normalized["code"] = str(normalized.get("code") or "N/A")
    normalized["name"] = str(normalized.get("name") or normalized["code"])
    normalized["price"] = _safe_float(normalized.get("price"), default=0.0)
    normalized["qty"] = _safe_int(normalized.get("qty"), default=0)
    return normalized


def _normalize_components_by_id(components: dict) -> dict:
    """Normaliza um dicionario {id: component} e remove entradas sem ID."""
    normalized = {}
    for component in (components or {}).values():
        clean_component = _normalize_component(component)
        comp_id = clean_component.get("id")
        if comp_id is not None:
            normalized[comp_id] = clean_component
    return normalized


def _lookup_rows(db, section, term, submit):
    if section == "stock" and submit and term:
        exact = db.get_component_by_code(term)
        if exact:
            return [exact], 1, 0
    return read(db, Query(section, term, size=5), suggestions=True)


class ServicePage(ServiceDialogs, ctk.CTkFrame):
    """A single draft shared across three sections and a persistent cost summary."""

    draft_fields = (
        "client_name",
        "client_phone",
        "client_nif",
        "client_address",
        "problem_summary",
        "device_imei",
        "warranty_number",
        "hours",
        "electricity_hours",
        "package_weight",
        "horas_teste",
    )
    cost_defaults = {"hours": "1", "horas_teste": "1", "electricity_hours": "0", "package_weight": "0"}
    labor_types = {"Mão de Obra 1": "labor1", "Mão de Obra 2": "labor2", "Placas": "placas"}
    tabs = ("Identificação", "Componentes", "Custos")

    def __init__(self, parent, app):
        super().__init__(parent, fg_color=k.BG, corner_radius=0)
        self.app = app
        self.db = app.db_manager
        self.saving = False
        self.stock_editor = None
        self.stock_suggestions = None
        self.component_rows = {}
        self.empty_label = None
        self.selected_components = []
        self.current_client_id = None
        self.components_cache = {}
        self.lookup_timers = {}
        self.lookup_ids = {"client_list": 0, "stock": 0}
        self.entries = {}
        self.build_header()
        self.summary = k.card(self, width=238)
        self.summary.pack(side="right", fill="y", padx=(14, 0))
        self.summary.pack_propagate(False)
        self.build_summary()
        self.load_rates()
        left = k.card(self)
        left.pack(side="left", fill="both", expand=True)
        self.steps = ctk.CTkSegmentedButton(
            left,
            values=list(self.tabs),
            command=self.select_tab,
            font=k.font(13, True),
            height=37,
            fg_color=k.FIELD,
            selected_color="#473026",
            selected_hover_color="#563526",
            unselected_color=k.FIELD,
            unselected_hover_color=k.SOFT,
            text_color=k.INK,
        )
        k.tab_cursors(self.steps)
        self.steps.pack(fill="x", padx=15, pady=(15, 10))
        self.forms = {
            name: Scroll(left, fg_color=k.PANEL, scrollbar_button_color=k.EDGE) for name in self.tabs[:2]
        }
        self.build_identity(self.forms[self.tabs[0]])
        self.build_parts(self.forms[self.tabs[1]])
        self.select_tab(self.tabs[0])
        self.initialize_form()
        self.update_total()

    def initialize_form(self):
        self.restore_draft()
        self.after(10000, self.autosave)

    def build_header(self):
        head = k.heading(self, "Nova reparação", "A reparação é criada em análise e com pagamento pendente.")
        k.button(head, "Limpar", self.clear, "quiet").pack(side="right")
        self.indicator = k.label(head, "Rascunho local", 11, k.MUTED)
        self.indicator.pack(side="right", padx=5)

    def build_summary(self):
        self.summary_title = k.label(self.summary, "Orçamento", 17, k.INK, True)
        self.summary_title.pack(anchor="w", padx=15, pady=(16, 8))
        self.submit_button = k.button(self.summary, "Registar reparação", self.submit_repair, "main")
        self.submit_button.pack(side="bottom", fill="x", padx=14, pady=(6, 15))
        self.next_step = k.button(self.summary, "Seguinte", self.advance, "normal", "arrow")
        self.next_step.pack(side="bottom", fill="x", padx=14, pady=(0, 2))
        self.total_value_label = k.label(self.summary, "", 22, k.INK, True)
        self.total_value_label.pack(side="bottom", anchor="w", padx=15, pady=(0, 5))
        k.label(self.summary, "Total com IVA", 12, k.MUTED).pack(side="bottom", anchor="w", padx=15)
        self.costs = []
        for i, name in enumerate(
            ("Componentes", "Mão de obra", "Eletricidade", "Transporte", "Testes", "Líquido", "IVA")
        ):
            if i == 5:
                k.frame(self.summary, k.EDGE, height=1).pack(fill="x", padx=15, pady=4)
            row = k.frame(self.summary)
            row.pack(fill="x", padx=15, pady=3)
            label = k.label(row, name, 12, k.MUTED)
            label.pack(side="left")
            if i == 6:
                self.tax_label = label
            value = k.label(row, "", 12, k.INK, True)
            value.pack(side="right")
            self.costs.append(value)

    def section(self, parent, text):
        k.label(parent, text, 15, k.INK, True).pack(anchor="w", padx=10, pady=(12, 7))

    def pair(self, parent, *spec):
        row = k.frame(parent)
        row.pack(fill="x", padx=6, pady=(4, 7))
        for i, (name, title, default) in enumerate(spec):
            row.grid_columnconfigure(i, weight=1, uniform="form")
            caption = k.label(row, title, 12, k.MUTED, True)
            caption.grid(row=0, column=i, sticky="w", padx=5, pady=(1, 5))
            if name == "hours":
                self.labor_qty_label = caption
            entry = k.field(row, width=80)
            entry.grid(row=1, column=i, sticky="ew", padx=5)
            if default:
                entry.insert(0, default)
            if name in self.cost_defaults:
                entry.bind("<KeyRelease>", lambda e: self.update_total())
            self.entries[name] = entry
            setattr(self, name + "_entry", entry)

    def build_identity(self, body):
        self.section(body, "Cliente")
        self.client_search_entry = k.field(body, "Procurar cliente por nome, telefone ou NIF")
        self.client_search_entry.pack(fill="x", padx=11, pady=(0, 4))
        self.client_search_entry.bind("<KeyRelease>", lambda e: self.lookup("client_list", e))
        self.client_results_frame = k.frame(body, height=1)

        self.pair(body, ("client_name", "Nome *", ""), ("client_phone", "Telefone *", ""))
        self.pair(body, ("client_nif", "NIF", ""), ("client_address", "Morada", ""))
        self.client_phone_entry.bind("<KeyRelease>", lambda e: setattr(self, "current_client_id", None), add="+")
        self.build_equipment(body)

    def build_equipment(self, body):
        self.section(body, "Equipamento")
        self.pair(body, ("problem_summary", "Tipo de equipamento *", ""), ("device_imei", "Série ou IMEI", ""))
        if not hasattr(self, "original"):
            self.device_bar = k.frame(body, height=1)
            self.device_bar.pack(fill="x", padx=11)
            self.device_button = k.button(self.device_bar, "", self.open_equipment, "normal", "clock")
            self.device_timer = None
            self.device_imei_entry.bind("<KeyRelease>", self.check_equipment, add="+")
        self.pair(body, ("warranty_number", "N.º de garantia", ""))
        k.label(body, "Descrição da avaria *", 12, k.MUTED, True).pack(anchor="w", padx=11, pady=(4, 5))
        self.description_text = ctk.CTkTextbox(
            body,
            fg_color=k.FIELD,
            border_color=k.EDGE,
            border_width=1,
            text_color=k.INK,
            font=k.font(13),
            height=100,
            wrap="word",
        )
        self.description_text.pack(fill="x", padx=11, pady=(0, 14))

    def check_equipment(self, event=None):
        from database.equipment import matches, serial_key

        if self.device_timer:
            self.after_cancel(self.device_timer)
        self.device_button.pack_forget()
        self.device_bar.configure(height=1)
        serial = serial_key(self.device_imei_entry.get())

        def ready(result, error):
            if not self.winfo_exists() or serial != serial_key(self.device_imei_entry.get()):
                return
            if error or result[1]:
                n = result[1] if result else 0
                text = (
                    "Consultar histórico"
                    if error
                    else ("1 reparação anterior" if n == 1 else f"{n} reparações anteriores") + " · Ver histórico"
                )
                self.device_button.configure(text=text)
                self.device_button.pack(anchor="w", pady=4)

        def search():
            self.device_timer = None
            run_db_operation(self.app.root, lambda: matches(self.db, serial, summary=True), ready)

        self.device_timer = self.after(230, search) if serial else None

    def open_equipment(self):
        from ui.equipment import show_equipment

        show_equipment(self.app, self.device_imei_entry.get())

    def build_parts(self, body):
        self.section(body, "Adicionar componentes")
        self.search_entry = k.field(body, "Procurar código ou nome do componente")
        self.search_entry.pack(fill="x", padx=11, pady=5)
        self.search_entry.bind("<KeyRelease>", lambda e: self.lookup("stock", e))
        self.results = k.frame(body, height=1)
        self.results.pack(fill="x", padx=9)
        self.section(body, "Componentes desta reparação")
        self.selected_list_container = k.frame(body)
        self.selected_list_container.pack(fill="x", padx=8)
        self.refresh_selected_list()

    def ensure_costs(self):
        if "Custos" in self.forms:
            return
        body = self.forms["Custos"] = Scroll(self.steps.master, fg_color=k.PANEL, scrollbar_button_color=k.EDGE)
        self.section(body, "Mão de obra")
        self.labor_type_segmented = k.menu(body, list(self.labor_types), self.on_labor_type_changed)
        self.labor_type_segmented.pack(fill="x", padx=10, pady=(0, 7))
        self.pair(body, ("hours", "Horas", "1"), ("electricity_hours", "Eletricidade · h", "0"))
        self.pair(body, ("package_weight", "Peso do envio · kg", "0"))
        self.test_toggle = ctk.CTkSwitch(
            body,
            text="Testes de diagnóstico",
            command=self.toggle_test_fields,
            progress_color=k.ORANGE,
            button_color=k.INK,
            font=k.font(),
        )
        self.test_toggle.pack(anchor="w", padx=11, pady=12)
        self.frame_testes = k.frame(body)
        self.pair(self.frame_testes, ("horas_teste", "Horas de teste", "1"))
        self.rate_label = k.label(body, "", 12, k.MUTED, wraplength=280, justify="left")
        self.rate_label.pack(anchor="w", padx=11, pady=10)
        k.button(body, "Preços e tarifas", self.open_cost_settings, "normal", "settings").pack(
            anchor="w", padx=11, pady=6
        )
        self.display_rates()

    def select_tab(self, name):
        if name == "Custos":
            self.ensure_costs()
        self.steps.set(name)
        for frame in self.forms.values():
            frame.pack_forget()
        self.forms[name].pack(fill="both", expand=True, padx=(6, 1), pady=(0, 10))
        self.next_step.configure(
            text={"Identificação": "Escolher componentes", "Componentes": "Rever custos", "Custos": "Rever dados"}[name]
        )
        if name == "Componentes":
            self.lookup("stock")
        else:
            self.cancel_lookup("stock")

    def advance(self):
        self.select_tab(self.tabs[(self.tabs.index(self.steps.get()) + 1) % 3])

    def cancel_lookup(self, section):
        self.lookup_ids[section] += 1
        timer = self.lookup_timers.pop(section, None)
        if timer is not None:
            self.after_cancel(timer)

    def lookup(self, section, event=None):
        stock = section == "stock"
        entry = self.search_entry if stock else self.client_search_entry
        holder = self.results if stock else self.client_results_frame
        term = entry.get().strip()
        self.cancel_lookup(section)
        submit = bool(event and event.keysym in ("Return", "KP_Enter"))
        token = self.lookup_ids[section]

        def display(data, error):
            if not self.winfo_exists() or token != self.lookup_ids[section] or self.saving:
                return
            if stock:
                # Always query SQLite. Reuse buttons only if their full rows are unchanged.
                suggestions = data[0] if not error and not submit and data[0] else None
                if suggestions and self.stock_suggestions == suggestions:
                    self.components_cache.update({row["id"]: row for row in suggestions})
                    return
                self.stock_suggestions = suggestions
            for child in holder.winfo_children():
                child.destroy()
            if not stock:
                holder.pack(after=entry, fill="x", padx=11)
            if stock:
                self.components_cache = {
                    key: self.components_cache[key]
                    for key, _ in self.selected_components
                    if key in self.components_cache
                }
            auto_select = submit
            if stock and term and not error and (not data[0] or submit):
                exact = any(
                    normalize(term) in (normalize(row["code"]), normalize(row["name"])) for row in data[0]
                )
                if not exact:
                    if not data[0]:
                        k.label(holder, "Componente não encontrado.", 13, k.MUTED).pack(anchor="w", padx=6)
                    k.button(holder, "Criar componente", lambda: self.create_component(term), "normal", "plus").pack(
                        anchor="w", padx=2, pady=4
                    )
                    if submit and self.winfo_viewable() and entry.get().strip() == term:
                        if messagebox.askyesno(
                            "Sem correspondência exata",
                            f"Não encontrei «{term}». Quer criar o componente no stock e adicionar uma unidade à reparação?",
                            parent=self.winfo_toplevel(),
                        ):
                            self.create_component(term)
                    if not data[0]:
                        return
                    # A similar reference must never be added automatically.
                    auto_select = False
            if error or not data[0]:
                k.label(holder, str(error or "Sem resultados"), 12, k.MUTED).pack(anchor="w", padx=5)
                return
            for item in data[0]:
                if stock:
                    self.components_cache[item["id"]] = item
                    title = f"{item['code']}  ·  {item['name']}  ·  {item['qty']} un.  ·  {k.money(item['price'])}"
                    fn = lambda p=item: self.adjust(p, 1)
                else:
                    title = f"{item['name']}    {item['phone']}"
                    fn = lambda client=item: self.select_client(client)
                if auto_select and term and data[1] == 1:
                    fn()
                    return
                k.button(holder, title, fn, "quiet", "plus" if stock else "client_list", anchor="w").pack(fill="x")
            self.update_total()

        def run():
            self.lookup_timers.pop(section, None)
            if token == self.lookup_ids[section]:
                run_db_operation(self.app.root, lambda: _lookup_rows(self.db, section, term, submit), display)

        if not term and not stock:
            holder.pack_forget()
            for child in holder.winfo_children():
                child.destroy()
        else:
            self.lookup_timers[section] = self.after(130 if event is not None and not submit else 0, run)

    def create_component(self, term):
        from ui.stock_editor import StockEditor

        if self.saving or not self.winfo_viewable() or self.search_entry.get().strip() != term:
            return
        if self.stock_editor and self.stock_editor.winfo_exists():
            self.stock_editor.lift()
            return
        self.cancel_lookup("stock")
        margin = self.db.get_setting("default_margin", "30")
        self.stock_editor = StockEditor(self, None, margin, search=term, on_created=self.component_created)

    def component_created(self, item):
        self.components_cache[item["id"]] = item
        self.adjust(item, 1)
        self.search_entry.delete(0, "end")
        self.lookup("stock")
        self.search_entry.focus_set()

    def select_client(self, client):
        self.cancel_lookup("client_list")
        self.current_client_id = client["id"]
        for field in ("name", "phone", "address", "nif"):
            entry = self.entries["client_" + field]
            entry.delete(0, "end")
            entry.insert(0, client.get(field) or "")
        self.client_search_entry.delete(0, "end")
        self.client_results_frame.pack_forget()
        for child in self.client_results_frame.winfo_children():
            child.destroy()
        self.select_tab("Identificação")

    def available(self, item):
        return item["qty"]

    def adjust(self, item, delta):
        parts = dict(self.selected_components)
        key = item["id"]
        n = parts.get(key, 0) + delta
        if n > self.available(item) and delta > 0:
            if messagebox.askyesno("Stock insuficiente", "Registar uma entrada deste componente?"):
                self.open_quick_stock_entry(item)
            return
        if n > 0:
            parts[key] = n
        else:
            parts.pop(key, None)
        self.selected_components = list(parts.items())
        self.refresh_selected_list()
        self.update_total()

    def refresh_selected_list(self):
        holder = self.selected_list_container
        active = dict(self.selected_components)
        for key in self.component_rows.keys() - active.keys():
            self.component_rows.pop(key)[0].destroy()
        if not active:
            if self.empty_label is None:
                self.empty_label = k.label(holder, "Sem componentes adicionados", 13, k.MUTED)
                self.empty_label.pack(anchor="w", padx=5, pady=6)
            return
        if self.empty_label is not None:
            self.empty_label.destroy()
            self.empty_label = None

        def adjust(key, delta):
            part = self.components_cache.get(key, dict(id=key, qty=0))
            self.adjust(part, delta)

        for key, n in active.items():
            part = self.components_cache.get(key, dict(name="Componente indisponível", price=0))
            fingerprint = (n, part["name"], part["price"])
            if key not in self.component_rows:
                row = k.frame(holder)
                row.pack(fill="x", pady=3)
                k.button(row, "+", lambda i=key: adjust(i, 1), width=34).pack(side="right")
                qty = k.label(row, "", 13, k.INK, True)
                qty.pack(side="right", padx=9)
                k.button(row, "−", lambda i=key: adjust(i, -1), width=34).pack(side="right")
                label = k.label(row, "", 12, k.INK)
                label.pack(side="left", padx=5)
            else:
                row, qty, label, old = self.component_rows[key]
                if old == fingerprint:
                    continue
            qty.configure(text=str(n))
            label.configure(text=f"{part['name']}  ·  {k.money(line(n, part['price']))}")
            self.component_rows[key] = (row, qty, label, fingerprint)

    def load_rates(self):
        from database.pricing import rates_for, vat_rate

        self.vat = vat_rate(self.db)
        if hasattr(self, "tax_label"):
            self.tax_label.configure(text=f"IVA · {self.vat:g}%")

        self.rates = rates_for(self.db)
        self.rules = self.db.get_transport_rules()
        self.display_rates()

    def display_rates(self):
        if hasattr(self, "rate_label"):
            self.rate_label.configure(
                text="  ·  ".join(
                    f"{name} {k.money(rate)}"
                    for name, rate in zip(
                        ("Mão de obra 1", "Mão de obra 2", "Placa", "Eletricidade", "Teste"), self.rates.values()
                    )
                )
            )

    def toggle_test_fields(self):
        if self.test_toggle.get():
            self.frame_testes.pack(fill="x", before=self.rate_label)
        else:
            self.frame_testes.pack_forget()
        self.update_total()

    def on_labor_type_changed(self, value):
        self.labor_qty_label.configure(text="Unidades" if value == "Placas" else "Horas")
        self.update_total()

    def cost_text(self, key):
        text = self.entries[key].get().strip()
        if not text and key in ("electricity_hours", "package_weight"):
            return "0"
        return text

    def cost_inputs(self):
        # A new repair can be saved without ever opening the Costs tab.
        if "Custos" not in self.forms:
            return dict(self.cost_defaults, labor=next(iter(self.labor_types)), test=0)
        return dict(
            {key: self.cost_text(key) for key in self.cost_defaults},
            labor=self.labor_type_segmented.get(),
            test=self.test_toggle.get(),
        )

    def values(self):
        inputs = self.cost_inputs()
        labor = self.labor_types[inputs["labor"]]
        hours = quantity(inputs["hours"], "Mão de obra")
        elec = quantity(inputs["electricity_hours"], "Eletricidade")
        weight = quantity(inputs["package_weight"], "Peso")
        tests = quantity(inputs["horas_teste"], "Testes") if inputs["test"] else 0
        parts = []
        for key, n in self.selected_components:
            part = self.components_cache.get(key)
            if not part or self.available(part) < n:
                raise ValueError("Verifique as quantidades no separador Componentes.")
            parts.append((n, part["price"]))
        amounts = estimate(parts, labor, hours, elec, weight, tests, self.rates, self.rules, vat=self.vat)
        return amounts, dict(
            labor_type=labor,
            hours_worked=hours,
            electricity_hours=elec,
            package_weight=weight,
            horas_teste=tests,
            preco_hora_teste=self.rates["test"] if tests else 0,
            transport_cost=amounts[3],
            total=amounts[5],
        )

    def update_total(self):
        try:
            amounts, _ = self.values()
            for item, value in zip(self.costs, amounts):
                item.configure(text=k.money(value))
            self.total_value_label.configure(text=k.money(amounts[-1]), text_color=k.INK)
        except (ValueError, ArithmeticError):
            for item in self.costs:
                item.configure(text="—")
            self.total_value_label.configure(text="Verificar valores", text_color=k.RED)

    def refresh_data(self, force=True):
        self.load_rates()
        self.components_cache = _normalize_components_by_id(
            self.db.get_components_by_ids([i for i, n in self.selected_components])
        )
        self.refresh_selected_list()
        self.update_total()
        if self.steps.get() == "Componentes":
            self.lookup("stock")

    def clear(self, confirm=True):
        if self.saving or (
            confirm and not messagebox.askyesno("Limpar rascunho", "Apagar os dados desta reparação por guardar?")
        ):
            return
        if confirm and not self.db.set_setting("draft", ""):
            messagebox.showerror("Rascunho", "Não foi possível limpar o rascunho. Tente novamente.")
            return
        self.saved_draft = ""
        self.cancel_lookup("stock")
        self.components_cache.clear()
        self.stock_suggestions = None
        for child in self.results.winfo_children():
            child.destroy()
        self.current_client_id = None
        self.selected_components = []
        self.description_text.delete("1.0", "end")
        self.client_search_entry.delete(0, "end")
        self.lookup("client_list")
        self.search_entry.delete(0, "end")
        for name, entry in self.entries.items():
            entry.delete(0, "end")
            entry.insert(0, self.cost_defaults.get(name, ""))
        if "Custos" in self.forms:
            self.labor_type_segmented.set("Mão de Obra 1")
            self.labor_qty_label.configure(text="Horas")
            self.test_toggle.deselect()
            self.toggle_test_fields()
        else:
            self.update_total()
        self.refresh_selected_list()
        self.select_tab("Identificação")
        self.check_equipment()
        self.indicator.configure(text="Rascunho local", text_color=k.MUTED)

    def submit_repair(self):
        if self.saving:
            return
        data = {key: entry.get().strip() for key, entry in self.entries.items()}
        desc = self.description_text.get("1.0", "end-1c").strip()
        for key, title in [
            ("client_name", "nome do cliente"),
            ("client_phone", "telefone"),
            ("problem_summary", "tipo de equipamento"),
            ("description", "descrição"),
        ]:
            if not data.get(key, desc):
                self.select_tab("Identificação")
                messagebox.showwarning("Dados em falta", f"Preencha o campo de {title}.")
                self.entries.get(key, self.description_text).focus_set()
                return
        try:
            amounts, params = self.values()
        except (ValueError, ArithmeticError) as exc:
            self.select_tab("Componentes" if "Componentes" in str(exc) else "Custos")
            messagebox.showwarning("Revise o orçamento", str(exc))
            return
        parts = list(self.selected_components)
        units = sum(n for _, n in parts)
        component_count = "1 componente" if units == 1 else f"{units} componentes"
        prompt = f"{data['client_name']} · {data['problem_summary']}\n{component_count} · {k.money(amounts[-1])} com IVA\n\nRegistar esta reparação?"
        if not messagebox.askyesno("Confirmar reparação", prompt):
            return
        params.update(
            client=data["client_name"],
            selected_client_id=self.current_client_id,
            phone=data["client_phone"],
            nif=data["client_nif"],
            address=data["client_address"],
            problem_summary=data["problem_summary"],
            device_imei=data["device_imei"],
            warranty_number=data["warranty_number"],
            description=desc,
            components_to_consume=parts,
            used_parts=",".join(f"{i}:{n}" for i, n in parts) or "Nenhum",
            clear_draft=True,
            expected_vat=self.vat,
        )
        self.cancel_lookup("stock")
        self.cancel_lookup("client_list")
        self.saving = True
        self.submit_button.configure(state="disabled")

        def done(rid, error):
            self.saving = False
            self.submit_button.configure(state="normal")
            if error:
                messagebox.showerror("Erro ao guardar", str(error))
                self.refresh_data()
                return
            self.clear(False)
            self.app.browse("clients", term=f"#{rid}")

        run_db_operation(self.app.root, lambda: self.db.add_repair_with_stock_update(**params), done)

    def save_draft(self):
        if self.saving:
            return False
        data = self.cost_inputs()
        data.update({field: self.entries[field].get() for field in self.draft_fields if field not in data})
        data.update(
            description=self.description_text.get("1.0", "end-1c"),
            parts=self.selected_components,
            client_id=self.current_client_id,
        )
        active = any(data[field] for field in (*self.draft_fields[:7], "description", "parts"))
        costs = (
            data["test"]
            or data["labor"] != next(iter(self.labor_types))
            or any(data[key] != default for key, default in self.cost_defaults.items())
        )
        value = json.dumps(data) if active or costs else ""
        if self.saved_draft is None:
            return not value
        if self.saved_draft != value:
            if not self.db.set_setting("draft", value):
                return False
            self.saved_draft = value
        return True

    def autosave(self):
        if not self.saving and not getattr(self.app, "restoring", False):
            ok = self.saved_draft is not None and self.save_draft()
            self.indicator.configure(text="Guardado" if ok else "Falha ao guardar", text_color=k.GREEN if ok else k.RED)
        self.after(10000, self.autosave)

    def restore_draft(self):
        value = self.saved_draft = self.db.get_setting("draft")
        if not value:
            return
        try:
            data = json.loads(value)
            if not isinstance(data, dict) or not all(
                isinstance(data[field], str) for field in (*self.draft_fields, "description")
            ):
                raise ValueError
            # Accept drafts saved by the experimental component editor.
            if data["labor"] in ("Trabalho 1", "Trabalho 2"):
                data["labor"] = "Mão de Obra " + data["labor"][-1]
            if data["labor"] not in self.labor_types or data["test"] not in (0, 1):
                raise ValueError
            if data["client_id"] is not None and (
                type(data["client_id"]) is not int or not 0 < data["client_id"] < 2**63
            ):
                raise ValueError
            parts = data["parts"]
            if (
                not isinstance(parts, list)
                or not all(
                    isinstance(pair, list) and len(pair) == 2 and all(type(v) is int and 0 < v < 2**63 for v in pair)
                    for pair in parts
                )
                or len(dict(parts)) != len(parts)
            ):
                raise ValueError
        except (ValueError, KeyError, TypeError, RecursionError):
            self.saved_draft = None
            self.indicator.configure(text="Rascunho inválido", text_color=k.RED)
            messagebox.showwarning(
                "Rascunho inválido",
                "Não foi possível recuperar o rascunho. Use Limpar para o descartar e voltar a guardar automaticamente.",
            )
            return
        self.ensure_costs()
        for field in self.draft_fields:
            widget = getattr(self, field + "_entry")
            widget.delete(0, "end")
            widget.insert(0, data[field])
        self.description_text.delete("1.0", "end")
        self.description_text.insert("1.0", data["description"])
        self.check_equipment()
        self.current_client_id = data["client_id"]
        self.selected_components = [tuple(item) for item in data["parts"]]
        self.labor_type_segmented.set(data["labor"])
        self.on_labor_type_changed(data["labor"])
        if data["test"]:
            self.test_toggle.select()
        else:
            self.test_toggle.deselect()
        self.toggle_test_fields()
        self.refresh_data()
