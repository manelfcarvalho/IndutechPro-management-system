"""Shared list behaviour for repairs, customers and parts."""

import json
from datetime import date, timedelta
from tkinter import messagebox

import customtkinter as c

from database.office import STAGES, Query, read
from ui import kit as k
from ui import workshop
from ui.grid import Grid, COLUMNS
from ui.panel import Panel, Scroll, short_date
from ui.utils import run_db_operation


class Listing(c.CTkFrame):
    size = 20

    def __init__(self, parent, app):
        super().__init__(parent, fg_color=k.BG, corner_radius=0)
        self.app = app
        self.offset = 0
        self.generation = 0
        self.start = self.end = ""
        self.pending = None
        self.mode = self.payment = None
        self.low = c.IntVar()
        section = self.section
        title, subtitle = {
            "clients": ("Reparações", "Histórico, prazos e pagamentos"),
            "client_list": ("Clientes", "Contactos e histórico de reparações"),
            "stock": ("Stock", "Componentes, fornecedores e movimentos"),
        }[section]
        top = k.heading(self, title, subtitle)

        def action(text, fn, role="normal", icon=None):
            k.button(top, text, fn, role, icon).pack(side="right", padx=(7, 0))

        if section == "clients":
            action("Nova reparação", lambda: app.show_page("service"), "main", "plus")
        elif section == "stock":
            action("Novo componente", self.open_component_dialog, "main", "plus")
            action("Entrada", self.open_fast_restock_dialog)
        else:
            action("Novo cliente", self.open_client_dialog, "main", "plus")
            action("Importar Excel", self.import_from_excel)

        panel = k.card(self)
        panel.pack(fill="both", expand=True)
        filters = k.frame(panel)
        filters.pack(fill="x", padx=14, pady=14)
        hint = {
            "clients": "Cliente, equipamento, série ou #reparação",
            "stock": "Código, componente ou fornecedor",
            "client_list": "Nome, telefone ou NIF",
        }[section]
        self.search_entry = k.field(filters, hint, width=180)
        self.search_entry.pack(side="left", fill="x", expand=True)
        self.search_entry.bind("<KeyRelease>", self.typed)
        self.search_entry.bind("<Escape>", lambda e: self.reset())
        k.button(filters, "", self.reset, "quiet", "close", 32).pack(side="right", padx=(4, 0))
        if section == "clients":
            filters = k.frame(panel)
            filters.pack(fill="x", padx=14, pady=(0, 12))
            self.mode = k.menu(filters, ["Todos os estados", *STAGES, "Em curso", "Em atraso"], self.filtered, 210)
            self.mode.pack(side="left")
            self.payment = k.menu(filters, ["Pagamentos", "Pago", "Pendente"], self.filtered, 130)
            self.payment.pack(side="left", padx=8)
            self.period = k.menu(
                filters,
                ["Todas as datas", "Hoje", "Últimos 7 dias", "Últimos 30 dias", "Este mês", "Intervalo…"],
                self.set_period,
                166,
            )
            self.period.pack(side="left")
        elif section == "stock":
            self.mode = k.menu(filters, ["Todo o stock", "A encomendar", "Esgotado"], self.filtered, 155)
            self.mode.pack(side="left", padx=(8, 0))
            tools = k.frame(panel)
            tools.pack(fill="x", padx=14, pady=(0, 10))
            for title, fn in [
                ("Inventário", lambda: workshop.inventory(self)),
                ("Margem", self.open_margin_settings),
                ("Importar Excel", self.import_from_excel),
            ]:
                k.button(tools, title, fn).pack(side="left", padx=(0, 6))
        footer = k.frame(panel)
        footer.pack(side="bottom", fill="x", padx=14, pady=10)
        k.button(footer, "Colunas", self.column_menu, "quiet", "settings").pack(side="left", padx=(0, 8))
        self.counter = k.label(footer, "", 12, k.MUTED)
        self.counter.pack(side="left")
        self.next = k.button(footer, "Seguinte", lambda: self.move(1))
        self.next.pack(side="right")
        self.previous = k.button(footer, "Anterior", lambda: self.move(-1), "quiet")
        self.previous.pack(side="right", padx=6)
        self.displayed_query = None
        self.grid_view = Grid(panel, section, self.open_record, self.filtered, self.quick)
        self.grid_view.pack(fill="both", expand=True, padx=2, pady=(0, 2))

        self.pref_key = "table_" + section
        self.saved_view = ""
        self.restore_view()

    def column_menu(self):
        import tkinter as tk

        if getattr(self, "_columns_menu", None):
            self._columns_menu.destroy()
        menu = self._columns_menu = tk.Menu(self, tearoff=0)
        grid = self.grid_view

        def toggle(key):
            grid.hidden.symmetric_difference_update({key})
            if grid.order in grid.hidden:
                grid.order = ""
                grid.desc = False
                self.filtered()
            else:
                grid.draw()
                self.save_view()

        for key, title, *_ in COLUMNS[self.section]:
            menu.add_command(
                label=("✓  " if key not in grid.hidden else "     ") + title,
                state="disabled" if key in self.required else "normal",
                command=lambda key=key: toggle(key),
            )
        menu.add_separator()
        menu.add_command(label="Repor colunas", command=self.reset_columns)
        menu.tk_popup(*self.winfo_pointerxy())

    def reset_columns(self):
        self.grid_view.hidden.clear()
        self.grid_view.draw()
        self.save_view()

    def save_view(self):
        grid = self.grid_view
        data = dict(hidden=sorted(grid.hidden), order=grid.order, desc=grid.desc)
        if self.mode:
            data["mode"] = self.mode.get()
        if self.payment:
            data.update(payment=self.payment.get(), period=self.period.get(), start=self.start, end=self.end)
        value = json.dumps(data)
        if value != self.saved_view and self.app.db_manager.set_setting(self.pref_key, value):
            self.saved_view = value

    def restore_view(self):
        self.required = {"clients": {"id", "client"}, "stock": {"code", "name"}, "client_list": {"name"}}[self.section]
        grid = self.grid_view
        try:
            self.saved_view = self.app.db_manager.get_setting(self.pref_key, "{}")
            data = json.loads(self.saved_view)
            keys = {col[0] for col in COLUMNS[self.section]}
            grid.hidden = (set(data.get("hidden", [])) & keys) - self.required
            if data.get("order") in keys - grid.hidden:
                grid.order = data["order"]
                grid.desc = bool(data.get("desc"))
            for key, widget in (("mode", self.mode), ("payment", self.payment)):
                if widget and data.get(key) in widget.cget("values"):
                    widget.set(data[key])
            if self.payment:
                period = data.get("period", "Todas as datas")
                if period in self.period.cget("values")[:-1]:
                    self.period.set(period)
                    self.apply_period(period)
                elif data.get("start") and data.get("end"):
                    a, b = date.fromisoformat(data["start"]), date.fromisoformat(data["end"])
                    self.start, self.end = str(a), str(b)
                    self.last_period = f"{a:%d/%m/%y} – {b:%d/%m/%y}"
                    self.period.set(self.last_period)
        except (ValueError, TypeError, AttributeError):
            self.saved_view = ""

    def move(self, delta):
        self.offset = max(0, self.offset + self.size * delta)
        self.refresh_data()

    def typed(self, event):
        if event.keysym == "Escape":
            return
        if self.pending:
            self.after_cancel(self.pending)
        self.generation += 1
        self.pending = self.after(30 if event.keysym == "Return" else 170, self.filtered)

    def filtered(self, *args):
        self.offset = 0
        self.refresh_data()

    def reset(self, mode="", payment="", term=""):
        self.search_entry.delete(0, "end")
        if term:
            self.search_entry.insert(0, term)
        if self.mode:
            self.mode.set(mode or self.mode.cget("values")[0])
        if self.payment:
            self.payment.set(payment or "Pagamentos")
            self.period.set("Todas as datas")
        self.start = self.end = ""
        self.last_period = "Todas as datas"
        self.grid_view.order = ""
        self.grid_view.desc = False
        self.filtered()

    def set_period(self, period):
        if period == "Intervalo…":
            from tkcalendar import DateEntry

            win = workshop.window(self, "Intervalo de datas", "380x240")
            self.period.set(getattr(self, "last_period", "Todas as datas"))
            fields = []
            for title in ("De", "Até"):
                k.label(win, title).pack(pady=(12, 3))
                item = DateEntry(win, date_pattern="dd/mm/yyyy", locale="pt_PT", width=22)
                item.pack()
                fields.append(item)

            def apply():
                a, b = (f.get_date() for f in fields)
                if a > b:
                    messagebox.showwarning(
                        "Intervalo inválido", "A data final deve ser igual ou posterior à inicial.", parent=win
                    )
                    return
                self.start, self.end = str(a), str(b)
                self.last_period = f"{a:%d/%m/%y} – {b:%d/%m/%y}"
                self.period.set(self.last_period)
                win.destroy()
                self.filtered()

            k.button(win, "Aplicar", apply, "main").pack(pady=18)
            return
        self.apply_period(period)
        self.filtered()

    def apply_period(self, period):
        today = date.today()
        self.last_period = period
        self.start = str(
            {
                "Hoje": today,
                "Últimos 7 dias": today - timedelta(days=6),
                "Últimos 30 dias": today - timedelta(days=29),
                "Este mês": today.replace(day=1),
            }.get(period, "")
        )
        self.end = str(today) if self.start else ""

    def refresh_data(self, force=False):
        if self.app.panel and getattr(self.app.panel, "owner_grid", None) is self.grid_view:
            self.app.close_panel()
        if self.pending:
            self.after_cancel(self.pending)
            self.pending = None
        self.generation += 1
        request = self.generation
        if self.payment and self.period.get() in self.period.cget("values")[:-1]:
            self.apply_period(self.period.get())
        mode = self.mode.get() if self.mode else ""
        self.low.set(int(mode in ("A encomendar", "Esgotado")))
        q = Query(
            self.section,
            self.search_entry.get().strip(),
            "" if mode.startswith("Todo") else mode,
            self.payment.get() if self.payment and self.payment.get() != "Pagamentos" else "",
            self.start,
            self.end,
            self.grid_view.order,
            self.grid_view.desc,
            self.offset,
            self.size,
        )
        self.save_view()
        self.previous.configure(state="disabled")
        self.next.configure(state="disabled")

        def done(data, error):
            if request != self.generation:
                return
            if error:
                self.grid_view.show([], "Erro ao abrir a lista")
                messagebox.showerror("Consulta", str(error))
                return
            rows, n, self.offset = data
            # Reuse the canvas and its scroll position only for an identical view.
            if force or not rows or q != self.displayed_query or rows != self.grid_view.rows:
                self.grid_view.show(rows)
                self.displayed_query = q
            self.counter.configure(
                text=f"{self.offset + 1} – {self.offset + len(rows)} de {n}" if n else "0 resultados"
            )
            self.previous.configure(state="normal" if self.offset else "disabled")
            self.next.configure(state="normal" if self.offset + len(rows) < n else "disabled")

        run_db_operation(self.app.root, lambda: read(self.app.db_manager, q), done)

    def quick(self, row, key, event):
        if self.app.panel and not self.app.close_panel():
            return True
        if key == "payment_status":
            self.pay(row)
            return True
        if key == "repair_status":
            import tkinter as tk

            if getattr(self, "_status_popup", None):
                self._status_popup.destroy()
            self._status_popup = menu = tk.Menu(self, tearoff=0)
            for stage in STAGES:
                menu.add_command(label=stage, command=lambda s=stage: self.status(row, s))
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()
            return True
        return False

    def status(self, row, stage):
        if stage != row["repair_status"]:
            self.write(lambda: self.app.db_manager.update_repair_status(row["id"], stage))

    def pay(self, row):
        paid = row["payment_status"] == "Pago"
        prompt = "Voltar a marcar como pendente" if paid else "Confirmar pagamento"
        if messagebox.askyesno(prompt, f"{prompt} da reparação #{row['id']} de {row['client']}?"):
            self.write(
                lambda: self.app.db_manager.update_repair_payment_status(row["id"], "Pendente" if paid else "Pago", expected=row)
            )

    def write(self, task):
        def done(ok, error):
            if not ok or error:
                messagebox.showerror("Não foi possível guardar", str(error or "O registo mudou ou já não existe. Confirme os dados."))
            self.refresh_data()

        run_db_operation(self.app.root, task, done)

    def open_record(self, row):
        if self.section == "client_list":
            return workshop.client_history(self, row)
        if not self.app.close_panel():
            return
        win = Panel(self.app, "Ficha de reparação" if self.section == "clients" else "Componente")
        self.grid_view.mark(row["id"])
        win.owner_grid = self.grid_view
        content = k.frame(win)
        content.pack(fill="both", expand=True, padx=15, pady=(4, 14))
        name = row.get("client") or row.get("name")
        k.label(
            content,
            f"#{row['id']:04d}    /    "
            + {"clients": "REPARAÇÃO", "stock": "STOCK", "client_list": "CLIENTE"}[self.section],
            11,
            k.ORANGE,
            True,
        ).pack(anchor="w")
        k.label(content, name, 21, k.INK, True, wraplength=430).pack(anchor="w", pady=(5, 14))
        actions = k.frame(content)
        actions.pack(side="bottom", fill="x", pady=(12, 0))
        actions.grid_columnconfigure((0, 1), weight=1, uniform="buttons")
        detail = Scroll(content, fg_color=k.BG, corner_radius=11)
        detail.pack(fill="both", expand=True)

        def info(title, value):
            k.label(detail, title, 11, k.MUTED, True).pack(anchor="w", padx=12, pady=(12, 2))
            k.label(detail, str(value or "—"), 14, wraplength=370, justify="left").pack(
                anchor="w", padx=12, pady=(0, 6)
            )

        def action(index, text, fn, role="normal"):
            def invoke():
                win.destroy()
                fn()

            k.button(actions, text, invoke, role).grid(row=index // 2, column=index % 2, sticky="ew", padx=3, pady=3)

        if self.section == "clients":
            info("Equipamento", f"{row['problem_summary']}   ·   {row.get('device_imei') or 'Sem número de série'}")
            info("Descrição", row["description"])
            info("Valor líquido", f"{k.money(row['total'])}   ·   {row['payment_status']}")
            if row.get("invoice_ref"):
                info("Fatura", row["invoice_ref"])
            info("Contacto", row.get("phone"))
            info("Entrega prevista", short_date(row.get("due_date")))
            info("Garantia até", short_date(row.get("warranty_until")))
            if row.get("technical_notes"):
                info("Notas técnicas internas", row["technical_notes"])
            selector = k.menu(actions, list(STAGES), lambda stage: (win.destroy(), self.status(row, stage)), 212)
            selector.set(row["repair_status"])
            selector.grid(row=0, column=0, sticky="ew", padx=3, pady=3)
            action(
                1, "Marcar pendente" if row["payment_status"] == "Pago" else "Registar pagamento", lambda: self.pay(row)
            )
            action(2, "Editar reparação", lambda: self.open_edit_repair_window(row["id"]))
            action(3, "Guardar PDF", lambda: self.generate_pdf(row), "main")
            action(4, "Prazos e notas", lambda: workshop.job(self, row))
            action(5, "Ficha completa", lambda: self.show_repair_details(row))
            from database.equipment import serial_key
            from ui.equipment import show_equipment

            if serial_key(row.get("device_imei")):
                action(7, "Histórico do equipamento", lambda: show_equipment(self.app, row["device_imei"]))
            action(6, "Eliminar reparação", lambda: self.safe_delete(row), "danger")
        else:
            info("Referência", row["code"])
            info("Existências", f"{row['qty']} unidades   ·   Mínimo {row['minimum']}")
            info("Compra / venda", k.money(row.get("preco_compra")) + "   /   " + k.money(row["price"]))
            info("Fornecedor", row.get("supplier"))
            info("Local", row.get("location"))
            action(0, "Editar componente e PDF", lambda: self.edit_component(row["id"]))
            action(1, "Entrada de stock", lambda: self.open_fast_restock_dialog(row), "main")
            action(2, "Movimentos", lambda: workshop.inventory(self, row))
            action(3, "Eliminar componente", lambda: self.delete_component(row["id"]), "danger")
