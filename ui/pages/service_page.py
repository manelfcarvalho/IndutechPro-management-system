"""
Página de Nova Reparação
Permite registar reparações e utilizar componentes do stock
"""

import json
from tkinter import messagebox

import customtkinter as ctk

from database.office import Query, read
from database.pricing import estimate, line, quantity
from ui import kit as k
from ui.service_dialogs import ServiceDialogs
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


class LaborTypeSelector(ctk.CTkFrame):
    """Button selector with the same get/set surface as CTkSegmentedButton."""

    def __init__(self, parent, values, command):
        super().__init__(parent, fg_color="transparent")
        self.values = values
        self.command = command
        self.current_value = values[0] if values else ""
        self.buttons = {}

        for index, value in enumerate(values):
            self.grid_columnconfigure(index, weight=1, uniform="labor_types")
            button = ctk.CTkButton(
                self,
                text=value,
                command=lambda selected=value: self.set(selected, trigger=True),
                width=100,
                font=ctk.CTkFont(size=12, weight="bold"),
                height=34,
                corner_radius=8,
                border_width=1,
                border_color="#35363a",
            )
            button._indutech_keep_style = True
            button.grid(row=0, column=index, sticky="ew", padx=2)
            self.buttons[value] = button

        self._refresh()

    def get(self):
        return self.current_value

    def set(self, value, trigger=False):
        if value not in self.buttons:
            return

        self.current_value = value
        self._refresh()
        if trigger and self.command:
            self.command(value)

    def _refresh(self):
        for value, button in self.buttons.items():
            is_active = value == self.current_value
            button.configure(
                fg_color="#FF5722" if is_active else "#1a2027",
                hover_color="#E64A19" if is_active else "#232a33",
                text_color="#ffffff" if is_active else "#c9ced6",
                border_color="#FF5722" if is_active else "#35363a",
            )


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
    labor_types = {"Mão de Obra 1": "labor1", "Mão de Obra 2": "labor2", "Placas": "placas"}
    tabs = ("Identificação", "Peças", "Custos")

    def __init__(self, parent, app):
        super().__init__(parent, fg_color=k.BG, corner_radius=0)
        self.app = app
        self.db = app.db_manager
        self.saving = False
        self.selected_components = []
        self.current_client_id = None
        self.components_cache = {}
        self.lookup_ids = {"client_list": 0, "stock": 0}
        self.entries = {}
        self.load_rates()
        head = k.heading(self, "Nova reparação", "A obra é criada em análise e com pagamento pendente.")
        k.button(head, "Limpar", self.clear, "quiet").pack(side="right")
        self.indicator = k.label(head, "Rascunho local", 11, k.MUTED)
        self.indicator.pack(side="right", padx=5)
        self.summary = k.card(self, width=238)
        self.summary.pack(side="right", fill="y", padx=(14, 0))
        self.summary.pack_propagate(False)
        self.build_summary()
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
        self.steps.pack(fill="x", padx=15, pady=(15, 10))
        self.forms = {
            name: ctk.CTkScrollableFrame(left, fg_color=k.PANEL, scrollbar_button_color=k.EDGE) for name in self.tabs
        }
        self.build_identity(self.forms[self.tabs[0]])
        self.build_parts(self.forms[self.tabs[1]])
        self.build_costs(self.forms[self.tabs[2]])
        self.select_tab(self.tabs[0])
        self.restore_draft()
        self.update_total()
        self.after(10000, self.autosave)

    def build_summary(self):
        title = k.label(self.summary, "Orçamento", 17, k.INK, True)
        title.pack(anchor="w", padx=15, pady=(16, 8))
        self.submit_button = k.button(self.summary, "Registar reparação", self.submit_repair, "main")
        self.submit_button.pack(side="bottom", fill="x", padx=14, pady=(6, 15))
        self.next_step = k.button(self.summary, "Seguinte", self.advance, "normal", "arrow")
        self.next_step.pack(side="bottom", fill="x", padx=14, pady=(0, 2))
        self.total_value_label = k.label(self.summary, "", 22, k.INK, True)
        self.total_value_label.pack(side="bottom", anchor="w", padx=15, pady=(0, 5))
        k.label(self.summary, "Total com IVA", 12, k.MUTED).pack(side="bottom", anchor="w", padx=15)
        self.costs = []
        for i, name in enumerate(
            ("Peças", "Mão de obra", "Eletricidade", "Transporte", "Testes", "Líquido", "IVA · 23%")
        ):
            if i == 5:
                k.frame(self.summary, k.EDGE, height=1).pack(fill="x", padx=15, pady=4)
            row = k.frame(self.summary)
            row.pack(fill="x", padx=15, pady=3)
            k.label(row, name, 12, k.MUTED).pack(side="left")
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
        self.section(body, "Equipamento")
        self.pair(body, ("problem_summary", "Tipo de equipamento *", ""), ("device_imei", "Série ou IMEI", ""))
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

    def build_parts(self, body):
        self.section(body, "Adicionar peças")
        self.search_entry = k.field(body, "Procurar código ou nome da peça")
        self.search_entry.pack(fill="x", padx=11, pady=5)
        self.search_entry.bind("<KeyRelease>", lambda e: self.lookup("stock", e))
        self.results = k.frame(body, height=1)
        self.results.pack(fill="x", padx=9)
        self.section(body, "Peças desta obra")
        self.selected_list_container = k.frame(body)
        self.selected_list_container.pack(fill="x", padx=8)
        self.refresh_selected_list()

    def build_costs(self, body):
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
        self.load_rates()

    def select_tab(self, name):
        self.steps.set(name)
        for frame in self.forms.values():
            frame.pack_forget()
        self.forms[name].pack(fill="both", expand=True, padx=(6, 1), pady=(0, 10))
        self.next_step.configure(
            text={"Identificação": "Escolher peças", "Peças": "Rever custos", "Custos": "Rever dados"}[name]
        )
        if name == "Peças":
            self.lookup("stock")

    def advance(self):
        self.select_tab(self.tabs[(self.tabs.index(self.steps.get()) + 1) % 3])

    def lookup(self, section, event=None):
        stock = section == "stock"
        entry = self.search_entry if stock else self.client_search_entry
        holder = self.results if stock else self.client_results_frame
        term = entry.get().strip()
        self.lookup_ids[section] += 1
        token = self.lookup_ids[section]

        def display(data, error):
            if token != self.lookup_ids[section]:
                return
            for child in holder.winfo_children():
                child.destroy()
            if not stock:
                holder.pack(after=entry, fill="x", padx=11)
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
                if event and event.keysym == "Return" and (data[1] == 1 or (stock and item["code"] == term)):
                    fn()
                    return
                k.button(holder, title, fn, "quiet", "plus" if stock else "client_list", anchor="w").pack(fill="x")
            self.update_total()

        def run():
            if token == self.lookup_ids[section]:
                run_db_operation(
                    self.app.root, lambda: read(self.db, Query(section, term, size=5), suggestions=True), display
                )

        if not term and not stock:
            holder.pack_forget()
            for child in holder.winfo_children():
                child.destroy()
        else:
            self.after(130, run)

    def select_client(self, client):
        self.lookup_ids["client_list"] += 1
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

    def adjust(self, item, delta):
        parts = dict(self.selected_components)
        key = item["id"]
        n = parts.get(key, 0) + delta
        if n > item["qty"] and delta > 0:
            if messagebox.askyesno("Stock insuficiente", "Registar uma entrada desta peça?"):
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
        for child in holder.winfo_children():
            child.destroy()
        if not self.selected_components:
            k.label(holder, "Sem peças adicionadas", 13, k.MUTED).pack(anchor="w", padx=5, pady=6)
        for key, n in self.selected_components:
            part = self.components_cache.get(key, dict(id=key, qty=0, name="Peça indisponível", price=0))
            row = k.frame(holder)
            row.pack(fill="x", pady=3)
            k.button(row, "+", lambda p=part: self.adjust(p, 1), width=34).pack(side="right")
            k.label(row, str(n), 13, k.INK, True).pack(side="right", padx=9)
            k.button(row, "−", lambda p=part: self.adjust(p, -1), width=34).pack(side="right")
            k.label(row, f"{part['name']}  ·  {k.money(line(n, part['price']))}", 12, k.INK).pack(side="left", padx=5)

    def load_rates(self):
        from database.pricing import rates_for

        self.rates = rates_for(self.db)
        self.rules = self.db.get_transport_rules()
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

    def values(self):
        labor = self.labor_types[self.labor_type_segmented.get()]
        hours = quantity(self.hours_entry.get(), "Mão de obra")
        elec = quantity(self.electricity_hours_entry.get(), "Eletricidade")
        weight = quantity(self.package_weight_entry.get(), "Peso")
        tests = quantity(self.horas_teste_entry.get(), "Testes") if self.test_toggle.get() else 0
        parts = []
        for key, n in self.selected_components:
            part = self.components_cache.get(key)
            if not part or part["qty"] < n:
                raise ValueError("Verifique as quantidades no separador Peças.")
            parts.append((n, part["price"]))
        amounts = estimate(parts, labor, hours, elec, weight, tests, self.rates, self.rules)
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
        if self.steps.get() == "Peças":
            self.lookup("stock")

    def clear(self, confirm=True):
        if self.saving or (
            confirm and not messagebox.askyesno("Limpar rascunho", "Apagar os dados desta obra por guardar?")
        ):
            return
        self.current_client_id = None
        self.selected_components = []
        self.description_text.delete("1.0", "end")
        self.client_search_entry.delete(0, "end")
        self.lookup("client_list")
        self.search_entry.delete(0, "end")
        for name, entry in self.entries.items():
            entry.delete(0, "end")
            entry.insert(
                0, {"hours": "1", "horas_teste": "1", "electricity_hours": "0", "package_weight": "0"}.get(name, "")
            )
        self.labor_type_segmented.set("Mão de Obra 1")
        self.on_labor_type_changed("Mão de Obra 1")
        self.test_toggle.deselect()
        self.toggle_test_fields()
        self.refresh_selected_list()
        self.select_tab("Identificação")
        self.db.set_setting("draft", "")
        self.indicator.configure(text="Rascunho local")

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
            self.select_tab("Peças" if "Peças" in str(exc) else "Custos")
            messagebox.showwarning("Revise o orçamento", str(exc))
            return
        parts = list(self.selected_components)
        prompt = f"{data['client_name']} · {data['problem_summary']}\n{sum(n for _, n in parts)} peças · {k.money(amounts[-1])} com IVA\n\nRegistar esta reparação?"
        if not messagebox.askyesno("Confirmar obra", prompt):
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
        )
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
        data = {field: getattr(self, field + "_entry").get() for field in self.draft_fields}
        data.update(
            description=self.description_text.get("1.0", "end-1c"),
            parts=self.selected_components,
            client_id=self.current_client_id,
            labor=self.labor_type_segmented.get(),
            test=self.test_toggle.get(),
        )
        active = any(data[field] for field in (*self.draft_fields[:7], "description", "parts"))
        value = json.dumps(data) if active else ""
        if self.app.db_manager.get_setting("draft") != value:
            return self.app.db_manager.set_setting("draft", value)
        return True

    def autosave(self):
        if not self.saving and not getattr(self.app, "restoring", False):
            ok = self.save_draft()
            self.indicator.configure(text="Guardado" if ok else "Falha ao guardar", text_color=k.GREEN if ok else k.RED)
        self.after(10000, self.autosave)

    def restore_draft(self):
        value = self.app.db_manager.get_setting("draft")
        if not value:
            return
        data = json.loads(value)
        for field in self.draft_fields:
            widget = getattr(self, field + "_entry")
            widget.delete(0, "end")
            widget.insert(0, data[field])
        self.description_text.delete("1.0", "end")
        self.description_text.insert("1.0", data["description"])
        self.current_client_id = data["client_id"]
        self.selected_components = [tuple(item) for item in data["parts"]]
        self.labor_type_segmented.set(data["labor"])
        self.on_labor_type_changed(data["labor"])
        if data["test"]:
            self.test_toggle.select()
            self.toggle_test_fields()
        self.refresh_data()
        self.update_total()
