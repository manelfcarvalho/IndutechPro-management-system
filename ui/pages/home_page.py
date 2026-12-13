"""Dashboard principal da aplicacao."""

import calendar
import os
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from tkinter import filedialog, messagebox

import customtkinter as ctk

from ui import kit as k
from ui.theme import (
    BRAND,
    PRIMARY,
    SUCCESS,
    TEXT,
    TEXT_MUTED,
    TEXT_SUBTLE,
    WARNING,
    button_style,
    font,
    keep_custom_style,
)
from ui.utils import run_db_operation


class HomePage(ctk.CTkFrame):
    """Pagina inicial com resumo operacional, metricas e graficos."""

    PERIODS = (
        ("today", "Hoje"),
        ("week", "Semana"),
        ("month", "Mês"),
        ("year", "Ano"),
        ("all", "Todas"),
    )

    WEEKDAYS = ("Seg", "Ter", "Qua", "Qui", "Sex", "Sab", "Dom")
    MONTHS = ("Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez")

    def __init__(self, parent, app):
        super().__init__(parent, fg_color=k.BG)
        self.app = app
        self.selected_period = "month"
        self.period_buttons = {}
        self.metric_cards = []
        self.dashboard_data = None
        self.content_frame = None
        self.metrics_frame = None
        self.generation = 0

        self.setup_ui()
        self.refresh_data()

    def setup_ui(self):
        """Configura uma dashboard visual e leve."""
        scrollable = ctk.CTkScrollableFrame(self, fg_color="transparent", corner_radius=0)
        scrollable.pack(fill="both", expand=True, padx=0, pady=0)

        main_container = ctk.CTkFrame(scrollable, fg_color="transparent")
        main_container.pack(fill="both", expand=True)

        self._create_header(main_container)

        self.content_frame = ctk.CTkFrame(main_container, fg_color="transparent")
        self.content_frame.pack(fill="both", expand=True)

    def _create_header(self, parent):
        header = k.frame(parent)
        header.pack(fill="x", pady=(0, 16))
        k.label(header, "Relatórios", 27, k.INK, True).pack(side="left")
        period_frame = k.frame(header, k.PANEL)
        period_frame.pack(side="right")

        for key, label in self.PERIODS:
            button = ctk.CTkButton(
                period_frame,
                text=label,
                width=61,
                command=lambda period=key: self.set_period(period),
                **button_style("secondary", compact=True),
            )
            keep_custom_style(button)
            button.pack(side="left", padx=3, pady=3)
            self.period_buttons[key] = button

        self._sync_period_buttons()

    def set_period(self, period):
        if period == self.selected_period:
            return
        self.selected_period = period
        self._sync_period_buttons()
        self.refresh_data(force=True)

    def _sync_period_buttons(self):
        for key, button in self.period_buttons.items():
            if key == self.selected_period:
                button.configure(
                    fg_color=PRIMARY,
                    hover_color="#FF946B",
                    text_color="#23170F",
                )
            else:
                button.configure(
                    fg_color="#171b20",
                    hover_color="#202833",
                    text_color=TEXT_MUTED,
                )

    def refresh_data(self, force=False):
        """Atualiza as metricas e graficos do dashboard."""

        self.generation += 1
        token = self.generation
        period = self.selected_period
        bounds = self._period_bounds(period)

        def db_operation():
            start = bounds["previous_start"]
            end = bounds["end"]
            dates = (start.date().isoformat() if start else "", end.date().isoformat() if end else "9999")
            with self.app.db_manager.get_connection() as conn:
                repairs = [
                    dict(row)
                    for row in conn.execute(
                        "SELECT date, paid_at, total, payment_status, used_parts, labor_type, hours_worked, horas_teste, "
                        "preco_hora_teste, pricing FROM repairs WHERE (date>=? AND date<?) OR (paid_at>=? AND paid_at<?)",
                        dates * 2,
                    )
                ]
            return self._build_dashboard_data(repairs, period)

        def callback(data, error):
            if token != self.generation:
                return
            if error:
                print(f"Erro ao carregar dashboard: {str(error)}")
                return

            self.dashboard_data = data
            self._render_dashboard(data)

        run_db_operation(self.app.root, db_operation, callback)

    def _build_dashboard_data(self, repairs, period):
        bounds = self._period_bounds(period)
        current_repairs = self._filter_repairs(repairs, bounds["start"], bounds["end"])
        previous_repairs = self._filter_repairs(repairs, bounds["previous_start"], bounds["previous_end"])

        payments = [dict(r, date=r.get("paid_at") or r["date"]) for r in repairs if self._is_paid(r)]
        received = self._filter_repairs(payments, bounds["start"], bounds["end"])
        previous_received = self._filter_repairs(payments, bounds["previous_start"], bounds["previous_end"])
        current_parts = self._collect_parts(current_repairs)
        previous_parts = self._collect_parts(previous_repairs)
        component_ids = sorted(
            {
                ref
                for ref, _qty in [*current_parts, *previous_parts, *self._collect_parts(received)]
                if isinstance(ref, int)
            }
        )
        components = {}
        for i in range(0, len(component_ids), 500):
            components.update(self.app.db_manager.get_components_by_ids(component_ids[i : i + 500]))
        labor_rates = self._load_labor_rates()

        parts_by_label = defaultdict(int)
        for ref, qty in current_parts:
            if isinstance(ref, int):
                component = components.get(ref, {})
                code = str(component.get("code") or f"#{ref}")
                name = str(component.get("name") or "Componente")
                label = f"{code} - {name}"
            else:
                label = str(ref)
            parts_by_label[label] += int(qty or 0)

        repairs_count = len(current_repairs)
        previous_count = len(previous_repairs)
        revenue = self._paid_revenue(received)
        previous_revenue = self._paid_revenue(previous_received)
        used_parts_qty = sum(parts_by_label.values())
        previous_parts_qty = sum(qty for _ref, qty in previous_parts)
        unpaid_repairs = self._unpaid_repairs_count(current_repairs)
        previous_unpaid_repairs = self._unpaid_repairs_count(previous_repairs)

        money_series = self._money_series(received, bounds, period)
        profit_series = self._profit_series(received, bounds, period, components, labor_rates)

        return {
            "period": period,
            "period_label": bounds["label"],
            "metrics": [
                {
                    "title": "Reparações",
                    "value": str(repairs_count),
                    "detail": "obras criadas",
                    "delta": self._delta_text(repairs_count, previous_count, bounds["has_previous"]),
                    "color": PRIMARY,
                },
                {
                    "title": "Pago sem IVA",
                    "value": self._format_currency(revenue),
                    "detail": "recebimentos",
                    "delta": self._delta_text(revenue, previous_revenue, bounds["has_previous"]),
                    "color": SUCCESS,
                },
                {
                    "title": "Peças utilizadas",
                    "value": str(used_parts_qty),
                    "detail": "unidades",
                    "delta": self._delta_text(used_parts_qty, previous_parts_qty, bounds["has_previous"]),
                    "color": WARNING,
                },
                {
                    "title": "Por pagar",
                    "value": str(unpaid_repairs),
                    "detail": "obras",
                    "delta": self._delta_text(unpaid_repairs, previous_unpaid_repairs, bounds["has_previous"]),
                    "color": BRAND,
                },
            ],
            "money_series": money_series,
            "profit_series": profit_series,
        }

    def _render_dashboard(self, data):
        if not self.content_frame:
            return

        for widget in self.content_frame.winfo_children():
            widget.destroy()

        summary_bar = ctk.CTkFrame(self.content_frame, fg_color="transparent")
        summary_bar.pack(fill="x", padx=6, pady=(0, 10))

        period_label = ctk.CTkLabel(
            summary_bar,
            text=data["period_label"],
            font=font(13, "bold"),
            text_color=TEXT,
            anchor="w",
        )
        period_label.pack(side="left")

        hint_label = ctk.CTkLabel(
            summary_bar,
            text="Face ao período anterior" if data["period"] != "all" else "Histórico completo",
            font=font(11),
            text_color=TEXT_SUBTLE,
            anchor="e",
        )
        hint_label.pack(side="right")

        self.metrics_frame = ctk.CTkFrame(self.content_frame, fg_color="transparent")
        self.metrics_frame.pack(fill="x", pady=(0, 14))
        self.metric_cards = [self._create_metric_card(self.metrics_frame, metric) for metric in data["metrics"]]
        self._arrange_metric_cards()
        self.metrics_frame.bind("<Configure>", lambda _event: self._arrange_metric_cards())

        from ui.finance import Finance

        chart = Finance(self.content_frame, data)
        chart.pack(fill="x", padx=5)

    def _create_metric_card(self, parent, metric):
        card = k.card(parent)
        k.label(card, metric["title"], 12, k.MUTED, True).pack(anchor="w", padx=12, pady=(11, 4))
        k.label(card, metric["value"], 19 if len(metric["value"]) < 12 else 15, k.INK, True).pack(anchor="w", padx=12)
        foot = k.frame(card)
        foot.pack(fill="x", padx=12, pady=(4, 10))
        if metric["delta"]:
            text, role = metric["delta"]
            k.label(foot, text, 11, {"up": k.GREEN, "down": k.RED}.get(role, k.MUTED), True).pack(side="right")
        k.label(foot, metric["detail"], 11, k.MUTED).pack(side="left")
        return card

    def _arrange_metric_cards(self):
        columns = 4 if self.metrics_frame.winfo_width() / self._get_widget_scaling() >= 810 else 2
        for col in range(4):
            self.metrics_frame.grid_columnconfigure(
                col, weight=int(col < columns), uniform="stats" if col < columns else ""
            )
        for i, card in enumerate(self.metric_cards):
            card.grid(row=i // columns, column=i % columns, padx=5, pady=4, sticky="nsew")

    def _period_bounds(self, period):
        now = datetime.now()
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)

        if period == "today":
            start = today
            end = start + timedelta(days=1)
            previous_start = start - timedelta(days=1)
            label = f"Hoje, {start.strftime('%d/%m/%Y')}"
        elif period == "week":
            start = today - timedelta(days=today.weekday())
            end = start + timedelta(days=7)
            previous_start = start - timedelta(days=7)
            label = f"Semana de {start.strftime('%d/%m')} a {(end - timedelta(days=1)).strftime('%d/%m/%Y')}"
        elif period == "month":
            start = today.replace(day=1)
            end = self._add_month(start)
            previous_start = self._add_month(start, -1)
            label = f"{self.MONTHS[start.month - 1]} {start.year}"
        elif period == "year":
            start = today.replace(month=1, day=1)
            end = start.replace(year=start.year + 1)
            previous_start = start.replace(year=start.year - 1)
            label = f"Ano {start.year}"
        else:
            return {
                "start": None,
                "end": None,
                "previous_start": None,
                "previous_end": None,
                "label": "Todas as datas",
                "has_previous": False,
            }

        return {
            "start": start,
            "end": end,
            "previous_start": previous_start,
            "previous_end": start,
            "label": label,
            "has_previous": True,
        }

    def _filter_repairs(self, repairs, start, end):
        if start is None or end is None:
            return list(repairs or [])

        filtered = []
        for repair in repairs or []:
            repair_date = self._parse_date(repair.get("date"))
            if repair_date and start <= repair_date < end:
                filtered.append(repair)
        return filtered

    def _money_series(self, repairs, bounds, period):
        return self._value_series(
            repairs,
            bounds,
            period,
            lambda repair: self._safe_float(repair.get("total")) if self._is_paid(repair) else 0.0,
        )

    def _profit_series(self, repairs, bounds, period, components, labor_rates):
        return self._value_series(
            repairs,
            bounds,
            period,
            lambda repair: self._repair_profit(repair, components, labor_rates) if self._is_paid(repair) else 0.0,
        )

    def _value_series(self, repairs, bounds, period, value_getter):
        if period == "today":
            bucket_labels = [(index, f"{hour:02d}h") for index, hour in enumerate(range(0, 24, 4))]

            def bucket_key(repair_date):
                return min(repair_date.hour // 4, 5)

        elif period == "week":
            start = bounds["start"]
            bucket_labels = [(offset, self.WEEKDAYS[(start + timedelta(days=offset)).weekday()]) for offset in range(7)]

            def bucket_key(repair_date):
                return (repair_date.date() - start.date()).days

        elif period == "month":
            start = bounds["start"]
            days = calendar.monthrange(start.year, start.month)[1]
            bucket_labels = [(offset, str(offset + 1)) for offset in range(days)]

            def bucket_key(repair_date):
                return repair_date.day - 1

        elif period == "year":
            bucket_labels = [(month, self.MONTHS[month - 1]) for month in range(1, 13)]

            def bucket_key(repair_date):
                return repair_date.month

        else:
            years = sorted({date.year for repair in repairs if (date := self._parse_date(repair.get("date")))})
            bucket_labels = [(year, str(year)) for year in years]

            def bucket_key(repair_date):
                return repair_date.year

        buckets = defaultdict(float)
        valid_keys = {key for key, _label in bucket_labels}
        for repair in repairs:
            repair_date = self._parse_date(repair.get("date"))
            if not repair_date:
                continue
            key = bucket_key(repair_date)
            if key in valid_keys:
                buckets[key] += value_getter(repair)

        total = 0.0
        series = []
        for key, label in bucket_labels:
            total += buckets[key]
            series.append((label, total))
        return series

    def _collect_parts(self, repairs):
        parts = []
        for repair in repairs or []:
            used_parts = repair.get("used_parts") or ""
            try:
                parsed = self.app.db_manager._parse_used_parts(used_parts)
            except Exception:
                parsed = []
            for ref, qty in parsed:
                try:
                    qty = int(qty)
                except (TypeError, ValueError):
                    qty = 0
                if qty > 0:
                    parts.append((ref, qty))
        return parts

    def _unpaid_repairs_count(self, repairs):
        return sum(1 for repair in repairs if not self._is_paid(repair))

    def _paid_revenue(self, repairs):
        return sum(self._safe_float(repair.get("total")) for repair in repairs if self._is_paid(repair))

    def _load_labor_rates(self):
        return {
            "labor1": self._safe_float(self.app.db_manager.get_setting("labor_rate_1", "30.0")),
            "labor2": self._safe_float(self.app.db_manager.get_setting("labor_rate_2", "45.0")),
            "placas": self._safe_float(self.app.db_manager.get_setting("placas_price", "50.0")),
        }

    def _repair_profit(self, repair, components, labor_rates):
        if repair.get("pricing"):
            import json

            items = json.loads(repair["pricing"])["parts"]
            return self._safe_float(repair["total"]) - sum(i["cost"] * i["qty"] for i in items)
        cost = 0.0
        for ref, qty in self._collect_parts([repair]):
            if not isinstance(ref, int):
                continue
            component = components.get(ref, {})
            cost += self._safe_float(component.get("preco_compra")) * qty
        return self._safe_float(repair["total"]) - cost

    def _is_paid(self, repair):
        return str(repair.get("payment_status") or "").strip().lower() == "pago"

    def _parse_date(self, value):
        if not value:
            return None
        text = str(value).strip()
        if len(text) in (10, 19) and text[4] == "-":
            try:
                return datetime.fromisoformat(text)
            except ValueError:
                pass
        formats = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d/%m/%Y", "%d/%m/%Y %H:%M:%S")
        for date_format in formats:
            try:
                return datetime.strptime(text, date_format)
            except ValueError:
                continue
        return None

    def _delta_text(self, current, previous, has_previous):
        if not has_previous:
            return None
        if previous == 0:
            if current == 0:
                return ("0%", "flat")
            return ("+ Novo", "up")
        delta = ((current - previous) / abs(previous)) * 100
        role = "up" if delta > 0 else "down" if delta < 0 else "flat"
        if role == "up":
            return (f"+ {abs(delta):.0f}%", role)
        if role == "down":
            return (f"- {abs(delta):.0f}%", role)
        return ("0%", role)

    def _safe_float(self, value):
        try:
            return float(value or 0)
        except (TypeError, ValueError):
            return 0.0

    def _format_currency(self, value):
        return f"{value:,.2f} €".replace(",", " ").replace(".", ",")

    def _add_month(self, value, offset=1):
        month = value.month - 1 + offset
        year = value.year + month // 12
        month = month % 12 + 1
        day = min(value.day, calendar.monthrange(year, month)[1])
        return value.replace(year=year, month=month, day=day)

    def restore_backup(self):
        """Restaura a base de dados a partir de um ficheiro de backup."""
        if self.app.backing_up:
            messagebox.showinfo("Cópia em curso", "Aguarde a conclusão da cópia antes de restaurar.")
            return
        if getattr(self.app, "testing", False):
            messagebox.showinfo("Demonstração", "Restauro desativado na demonstração.")
            return
        try:
            current_dir = os.path.dirname(os.path.dirname(self.app.db_manager.db_path))
            backups_dir = os.path.join(current_dir, "backups")

            if not os.path.exists(backups_dir):
                backups_dir = os.getcwd()

            backup_file = filedialog.askopenfilename(
                initialdir=backups_dir,
                title="Selecionar Ficheiro de Backup",
                filetypes=[("Database files", "*.db"), ("All files", "*.*")],
            )

            if not backup_file:
                return

            if not backup_file.endswith(".db"):
                messagebox.showerror("Erro", "Por favor, selecione um ficheiro .db valido.")
                return

            confirm_message = (
                "Atencao! Isto vai substituir todos os dados atuais pelos do backup selecionado.\n\n"
                f"Ficheiro: {os.path.basename(backup_file)}\n\n"
                "Será criada uma cópia antes da troca. Deseja continuar?"
            )

            from database.recovery import inspect_backup

            counts = inspect_backup(backup_file)
            confirm_message += (
                f"\n{counts[0]} clientes · {counts[1]} obras · {counts[2]} peças\nSó serão repostos os dados SQLite."
            )
            if not messagebox.askyesno("Confirmar Restauro", confirm_message):
                return

            def db_operation():
                return self.app.db_manager.restore_backup(backup_file, counts)

            def callback(success, error):
                self.app.restoring = False
                if error:
                    messagebox.showerror("Erro", f"Erro ao restaurar backup:\n\n{str(error)}")
                    return

                if success:
                    messagebox.showinfo(
                        "Sucesso",
                        "Restauro concluido com sucesso.\n\n"
                        "A aplicacao vai reiniciar para carregar os dados restaurados.",
                    )

                    self.app.db_manager.close_connection()
                    self.app.root.destroy()

                    import subprocess

                    python = sys.executable
                    script = os.path.join(
                        os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                        "main.py",
                    )
                    subprocess.Popen(
                        [python] if getattr(sys, "frozen", False) else [python, script],
                        env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"),
                    )
                    sys.exit(0)
                else:
                    messagebox.showerror("Erro", self.app.db_manager.backup_error)

            from ui.utils import run_db_operation_with_loading

            self.app.restoring = True
            run_db_operation_with_loading(
                self.app.root, self.app.root, db_operation, callback, "A restaurar a base…", show_after_ms=0
            )

        except Exception as e:
            messagebox.showerror("Erro", f"Erro inesperado ao restaurar backup:\n\n{str(e)}")

    def export_master_excel(self):
        """Exporta a base de dados completa para um ficheiro Excel Master."""
        try:
            filename = filedialog.asksaveasfilename(
                defaultextension=".xlsx",
                filetypes=[("Excel files", "*.xlsx"), ("All files", "*.*")],
                initialfile="Indutechpro.xlsx",
                title="Exportar Excel (.xlsx)",
            )

            if not filename:
                return

            if os.path.exists(filename):
                try:
                    test_file = open(filename, "a")
                    test_file.close()
                except (IOError, PermissionError, OSError):
                    messagebox.showerror(
                        "Erro",
                        "O ficheiro esta aberto ou sem permissoes de escrita.\n\n"
                        "Feche o ficheiro Excel se estiver aberto e tente novamente.",
                    )
                    return

            def db_operation():
                return self.app.db_manager.export_master_database(filename)

            def callback(success, error):
                if error:
                    messagebox.showerror("Erro", f"Erro ao exportar backup:\n\n{str(error)}")
                    return

                if success:
                    messagebox.showinfo(
                        "Operacao Concluida",
                        f"Excel exportado com sucesso.\n\n"
                        f"Ficheiro: {os.path.basename(filename)}\n"
                        f"Localizacao: {os.path.dirname(filename)}\n\n"
                        "O ficheiro contem 3 folhas:\n"
                        "- Clientes\n"
                        "- Stock\n"
                        "- Reparações",
                    )

                    try:
                        if os.name == "nt":
                            os.startfile(filename)
                        elif os.name == "posix":
                            import subprocess

                            subprocess.call(["open", filename])
                    except Exception:
                        pass
                else:
                    messagebox.showerror("Erro", "Falha ao exportar Excel.")

            run_db_operation(self.app.root, db_operation, callback)

        except Exception as e:
            messagebox.showerror("Erro", f"Erro ao exportar backup: {str(e)}")
