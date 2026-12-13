"""Operational landing page. Charts use the same local dataset as the lists."""

import tkinter as tk
from datetime import date

import customtkinter as c

from database.office import STAGES, overview
from ui import kit as k
from ui.grid import SWATCHES, Grid
from ui.utils import run_db_operation


class Overview(c.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color=k.BG, corner_radius=0)
        self.app = app
        self.days = 7
        self.dashboard_data = None
        self.generation = 0
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)
        title = k.frame(self)
        title.grid(row=0, column=0, sticky="ew", pady=(0, 16))
        k.label(title, "Visão geral", 27, k.INK, True).pack(side="left")
        k.button(title, "Nova reparação", lambda: app.show_page("service"), "main", "plus", 154).pack(side="right")
        self.overdue = k.button(title, "Em atraso", lambda: app.browse("clients", "Em atraso"), "quiet", "clock", 136)
        self.overdue.pack(side="right", padx=8)
        metrics = k.frame(self)
        metrics.grid(row=1, column=0, sticky="ew", pady=(0, 14))
        self.stats = []
        for i, (name, mark, color, options) in enumerate(
            [
                ("Em curso", "clock", k.BLUE, ("clients", "Em curso", "")),
                ("Para entrega", "check", k.GREEN, ("clients", STAGES[2], "")),
                ("A receber", "money", k.ORANGE, ("clients", "", "Pendente")),
                ("A encomendar", "stock", k.GOLD, ("stock", "A encomendar", "")),
            ]
        ):
            metrics.grid_columnconfigure(i, weight=1, uniform="stats")
            box = k.card(metrics)
            box.grid(row=0, column=i, sticky="ew", padx=(0 if not i else 6, 0 if i == 3 else 6))
            top = k.label(box, "  " + name, 12, k.MUTED, True, image=k.icon(mark, color, 16), compound="left")
            top.pack(fill="x", padx=10, pady=(13, 5))
            value = k.label(box, "—", 24, k.INK, True)
            value.pack(fill="x", padx=14, pady=(0, 12))
            self.stats.append(value)
            for item in (box, top, value):
                item.configure(cursor="hand2")
                item.bind("<Button-1>", lambda e, o=options: app.browse(*o))

        self.middle = k.frame(self)
        self.middle.grid(row=2, column=0, sticky="ew", pady=(0, 14))
        self.middle.grid_columnconfigure(0, weight=1)
        revenue = k.card(self.middle, height=221)
        revenue.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        revenue.grid_propagate(False)
        revenue.grid_columnconfigure(0, weight=1)
        revenue.grid_rowconfigure(2, weight=1)
        k.label(revenue, "Recebimentos", 15, k.INK, True).grid(row=0, column=0, sticky="w", padx=17, pady=(14, 3))
        period = k.menu(revenue, ["7 dias", "30 dias"], self.period, 96)
        period.grid(row=0, column=1, rowspan=2, padx=15, pady=(12, 0), sticky="ne")
        self.amount = k.label(revenue, "—", 13, k.MUTED)
        self.amount.grid(row=1, column=0, columnspan=2, padx=17, sticky="w")
        self.chart = tk.Canvas(revenue, bg=k.PANEL, highlightthickness=0, width=1, height=1)
        self.chart.grid(row=2, column=0, columnspan=2, sticky="nsew", padx=15, pady=(9, 12))
        self.chart.bind("<Configure>", lambda e: self.draw())
        self.chart.bind("<Motion>", self.hover)
        self.chart.bind("<Leave>", lambda e: self.chart.delete("hover"))
        distribution = k.card(self.middle, width=277, height=221)
        distribution.grid(row=0, column=1, sticky="nsew")
        distribution.pack_propagate(False)
        k.label(distribution, "Estado das obras", 15, k.INK, True).pack(anchor="w", padx=16, pady=(15, 10))
        self.strip = tk.Canvas(distribution, bg=k.PANEL, height=8, highlightthickness=0)
        self.strip.pack(fill="x", padx=17, pady=(0, 10))
        self.strip.bind("<Configure>", lambda e: self.draw_strip())
        self.legend = []
        for stage in STAGES:
            row = k.frame(distribution)
            row.pack(fill="x", padx=16, pady=5)
            dot = k.label(row, "●", 13, SWATCHES[stage][0])
            dot.pack(side="left")
            desc = k.label(row, stage, 13, k.MUTED)
            desc.pack(side="left", padx=8)
            number = k.label(row, "—", 13, k.INK, True)
            number.pack(side="right")
            self.legend.append(number)
            for widget in (row, desc, dot, number):
                widget.configure(cursor="hand2")
                widget.bind("<Button-1>", lambda e, s=stage: app.browse("clients", s))

        bottom = k.card(self)
        bottom.grid(row=3, column=0, sticky="nsew")
        bottom.pack_propagate(False)
        head = k.frame(bottom)
        head.pack(fill="x", padx=16, pady=7)
        k.label(head, "Reparações recentes", 16, k.INK, True).pack(side="left")
        k.button(head, "Ver todas", lambda: app.browse("clients"), "quiet", "arrow").pack(side="right")
        self.table = Grid(bottom, "clients", lambda r: app.open_result("clients", r))
        self.table.pack(fill="both", expand=True, padx=2, pady=(0, 9))
        self.bind("<Configure>", self.resize)
        self.refresh_data()

    def resize(self, e):
        if e.height / self._get_widget_scaling() < 552:
            self.middle.grid_remove()
        elif not self.middle.winfo_ismapped():
            self.middle.grid()

    def period(self, value):
        self.days = int(value.split()[0])
        self.refresh_data()

    def refresh_data(self):
        self.generation += 1
        request = self.generation
        days = self.days

        def display(data, error):
            if request != self.generation:
                return
            if error:
                self.table.show([], f"Erro ao carregar os dados da empresa · {error}")
                return
            self.dashboard_data = data
            self.overdue.configure(
                text=f"{data['overdue']} em atraso", text_color=k.GOLD if data["overdue"] else k.MUTED
            )
            values = [data["active"], data["stages"].get(STAGES[2], 0), k.money(data["unpaid"]), data["low"]]
            for label, value in zip(self.stats, values):
                label.configure(
                    text=str(value), font=k.font(16 if len(str(value)) > 9 else 21 if "€" in str(value) else 24, True)
                )
            for stage, label in zip(STAGES, self.legend):
                label.configure(text=str(data["stages"].get(stage, 0)))
            self.amount.configure(text=k.money(sum(n for _, n in data["series"])) + "   ·   sem IVA")
            self.table.show(data["recent"], "Ainda não há reparações. Registe a primeira obra.")
            self.draw_strip()
            self.draw()

        run_db_operation(self.app.root, lambda: overview(self.app.db_manager, days), display)

    def draw_strip(self):
        if not self.dashboard_data:
            return
        canvas = self.strip
        canvas.delete("all")
        counts = self.dashboard_data["stages"]
        total = sum(counts.values()) or 1
        x = 0
        for stage in STAGES:
            w = canvas.winfo_width() * counts.get(stage, 0) / total
            if w > 0:
                canvas.create_rectangle(x, 0, x + max(1, w - 2), 8, fill=SWATCHES[stage][0], outline="")
            x += w

    def draw(self):
        canvas = self.chart
        canvas.delete("all")
        s = self._get_widget_scaling()
        if not self.dashboard_data or canvas.winfo_width() < 100:
            return
        series = self.dashboard_data["series"]
        w = canvas.winfo_width()
        base = canvas.winfo_height() - 24 * s
        peak = max(1, max(v for _, v in series))
        unit = w / len(series)
        for pct in (0.0, 0.33, 0.66, 1):
            y = base - (base - 10) * pct
            canvas.create_line(0, y, w, y, fill=k.EDGE, dash=(3, 4))
        for i, (day, value) in enumerate(series):
            x = unit * (i + 0.5)
            y = base - (base - 12) * value / peak
            if value:
                width = min(27 * s, unit * 0.62)
                canvas.create_rectangle(
                    x - width / 2,
                    y,
                    x + width / 2,
                    base,
                    fill=k.ORANGE if day == date.today() or value == peak else "#BD5836",
                    outline="",
                )
            if len(series) == 7 or i % 5 == 2:
                canvas.create_text(
                    x, base + 15 * s, text=day.strftime("%d/%m"), font=k.canvas_font(-int(12 * s)), fill=k.MUTED
                )
        if not any(n for _, n in series):
            canvas.create_text(w / 2, base / 2, text="Sem pagamentos neste período", fill=k.MUTED)

    def hover(self, e):
        if not self.dashboard_data:
            return
        canvas = self.chart
        canvas.delete("hover")
        series = self.dashboard_data["series"]
        w = canvas.winfo_width()
        i = max(0, min(len(series) - 1, int(e.x / w * len(series))))
        day, value = series[i]
        text = canvas.create_text(
            max(80, min(w - 80, e.x)),
            16,
            text=f"{day:%d/%m}    {k.money(value)}",
            fill=k.INK,
            tags="hover",
            font=k.canvas_font(-int(12 * self._get_widget_scaling()), True),
        )
        a, b, x, y = canvas.bbox(text)
        box = canvas.create_rectangle(a - 6, b - 4, x + 6, y + 4, fill=k.SOFT, outline=k.EDGE, tags="hover")
        canvas.tag_lower(box, text)
