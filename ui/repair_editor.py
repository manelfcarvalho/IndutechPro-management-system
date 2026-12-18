"""Edit an existing job without touching the new-job draft."""

from tkinter import messagebox

from database.pricing import line, quantity, saved_pricing, totals
from ui import kit as k
from ui.pages.service_page import ServicePage
from ui.panel import Dialog
from ui.utils import run_db_operation


def open_editor(page, repair_id):
    db = page.app.db_manager

    def load():
        row = db.get_repair_by_id(repair_id)
        if not row:
            raise ValueError("A reparação já não existe.")
        return row, db.repair_parts(row.get("used_parts"))

    def ready(data, error):
        if error:
            messagebox.showerror("Editar reparação", str(error))
            return
        win = Dialog(page.app.root, fg_color=k.BG)
        win.title(f"Editar reparação #{repair_id}")
        win.geometry(f"{min(940, win.winfo_screenwidth() - 40)}x{min(685, win.winfo_screenheight() - 80)}")
        win.minsize(720, 520)
        win.transient(page.app.root)
        editor = RepairEditor(win, page, *data)
        editor.pack(fill="both", expand=True, padx=20, pady=16)
        win.protocol("WM_DELETE_WINDOW", editor.cancel)
        win.bind("<Escape>", lambda e: editor.cancel())

    run_db_operation(page.app.root, load, ready)


class RepairEditor(ServicePage):
    def __init__(self, win, page, original, parts):
        self.win, self.page, self.original = win, page, original
        self.parts = parts
        self.reserved = {}
        self.initial = None
        super().__init__(win, page.app)

    def build_header(self):
        head = k.heading(
            self, f"Editar reparação #{self.original['id']}", "Líquido registado   " + k.money(self.original["total"])
        )
        k.button(head, "Cancelar", self.cancel, "quiet").pack(side="right")

    def build_summary(self):
        super().build_summary()
        self.submit_button.configure(text="Guardar alterações")

    def build_identity(self, body):
        self.section(body, "Cliente")
        k.label(body, self.original["client"], 14, k.INK, wraplength=335, justify="left").pack(anchor="w", padx=11)
        self.build_equipment(body)

    def initialize_form(self):
        self.ensure_costs()
        row = self.original
        for key, entry in self.entries.items():
            value = row.get("hours_worked" if key == "hours" else key)
            entry.delete(0, "end")
            entry.insert(
                0,
                str(value or 0)
                if key in ("hours", "electricity_hours", "package_weight", "horas_teste")
                else value or "",
            )
        self.description_text.insert("1.0", row["description"] or "")
        labor = next((name for name, code in self.labor_types.items() if code == row["labor_type"]), "Mão de Obra 1")
        self.labor_type_segmented.set(labor)
        self.on_labor_type_changed(labor)
        if row.get("horas_teste"):
            self.test_toggle.select()
            self.toggle_test_fields()
        for ref, count, part in self.parts:
            if part:
                key = part["id"]
                self.components_cache[key] = part
                self.reserved[key] = self.reserved.get(key, 0) + count
        self.selected_components = list(self.reserved.items())
        self.refresh_selected_list()
        self.initial = self.signature()
        self.stored_vat = 23
        self.original_lines = [None] * 5
        if row.get("pricing") or row.get("parts_snapshot"):
            try:
                price = saved_pricing(row)
                self.stored_vat = float(price.get("vat", 23))
                self.original_lines = [
                    totals(*(part["total"] for part in price["parts"]))[0],
                    line(row["hours_worked"], price["rate"]),
                    line(row["electricity_hours"], price["electricity"]) if "electricity" in price else None,
                    row["transport_cost"],
                    line(row["horas_teste"], row["preco_hora_teste"]),
                ]
            except (KeyError, ValueError, TypeError, ArithmeticError):
                pass

    def available(self, item):
        return item["qty"] + self.reserved.get(item["id"], 0)

    def signature(self):
        def number(key):
            text = self.entries[key].get()
            try:
                return quantity(text, key)
            except ValueError:
                return text

        return (
            sorted(self.selected_components),
            self.labor_type_segmented.get(),
            tuple(number(key) for key in ("hours", "electricity_hours", "package_weight")),
            number("horas_teste") if self.test_toggle.get() else 0,
        )

    def update_total(self):
        if self.initial is None:
            return
        if self.signature() != self.initial:
            self.summary_title.configure(text="Preços atuais", text_color=k.GOLD)
            self.tax_label.configure(text=f"IVA · {self.vat:g}%")
            super().update_total()
            return
        self.summary_title.configure(text="Preço registado", text_color=k.INK)
        # The stored net is authoritative even for old jobs with no itemized snapshot.
        self.tax_label.configure(text=f"IVA · {self.stored_vat:g}%")
        net, tax, gross = totals(self.original["total"], vat=self.stored_vat)
        for item, amount in zip(self.costs, self.original_lines + [net, tax]):
            item.configure(text="—" if amount is None else k.money(amount))
        self.total_value_label.configure(text=k.money(gross), text_color=k.INK)

    def cancel(self):
        if not self.saving:
            self.win.destroy()

    def submit_repair(self):
        if self.saving:
            return
        data = {
            field: self.entries[field].get().strip() for field in ("problem_summary", "device_imei", "warranty_number")
        }
        data["description"] = self.description_text.get("1.0", "end-1c").strip()
        if not data["description"]:
            self.select_tab(self.tabs[0])
            self.description_text.focus_set()
            return messagebox.showwarning("Descrição em falta", "Descreva a avaria.", parent=self.win)
        confirmed = None
        if self.signature() != self.initial:
            if any(not part for _, _, part in self.parts) or (
                not self.parts and (self.original["used_parts"] or "").strip() not in ("", "Nenhum")
            ):
                return messagebox.showwarning(
                    "Componentes em falta",
                    "Existem referências antigas por identificar. Pode corrigir a descrição sem alterar os custos.",
                    parent=self.win,
                )
            try:
                amounts, costs = self.values()
            except (ValueError, ArithmeticError) as exc:
                return messagebox.showwarning("Rever orçamento", str(exc), parent=self.win)
            confirmed = amounts[5]
            prompt = (
                f"Aplicar os preços e tarifas atuais à reparação?\n\nLíquido anterior   {k.money(self.original['total'])}"
                f"\nNovo líquido   {k.money(confirmed)}\nTotal com IVA   {k.money(amounts[-1])}"
            )
            if not messagebox.askyesno("Confirmar orçamento", prompt, parent=self.win):
                return
            data.update(costs)
            data["used_parts"] = ",".join(f"{key}:{n}" for key, n in self.selected_components) or "Nenhum"
        self.saving = True
        self.submit_button.configure(state="disabled")

        def save():
            return self.db.update_repair_with_stock_validation(
                self.original["id"], data, original=self.original, confirmed_net=confirmed, expected_vat=self.vat
            )

        def finish(ok, error):
            self.saving = False
            if error or not ok:
                self.submit_button.configure(state="normal")
                messagebox.showerror("Erro ao guardar", str(error or "Reparação não encontrada."), parent=self.win)
                return
            self.win.destroy()
            self.page.refresh_data(force=True)

        run_db_operation(self.app.root, save, finish)
