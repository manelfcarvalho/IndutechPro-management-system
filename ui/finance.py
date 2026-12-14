"""One interactive financial chart with aligned buckets and a signed scale."""

import tkinter as tk

import customtkinter as c

from ui import kit as k


def points(data, cumulative):
    result = []
    old_income = old_margin = 0
    for (label, income), (_, margin) in zip(data["money_series"], data["profit_series"]):
        result.append(
            (label, income if cumulative else income - old_income, margin if cumulative else margin - old_margin)
        )
        old_income, old_margin = income, margin
    return result


class Finance(c.CTkFrame):
    def __init__(self, parent, data):
        super().__init__(parent, fg_color=k.PANEL, corner_radius=13, border_width=1, border_color=k.EDGE)
        self.data = data
        row = k.frame(self)
        row.pack(fill="x", padx=17, pady=(15, 5))
        k.label(row, "Recebimentos e margem", 17, k.INK, True).pack(side="left")
        self.mode = k.menu(row, ["Por intervalo", "Acumulado"], lambda _: self.draw(), 155)
        self.mode.pack(side="right")
        legend = k.frame(self)
        legend.pack(fill="x", padx=17, pady=(4, 0))
        for title, series, color in (
            ("Recebido", data["money_series"], k.ORANGE),
            ("Margem estimada", data["profit_series"], k.GREEN),
        ):
            value = series[-1][1] if series else 0
            k.label(legend, f"●  {title}    {k.money(value)}", 13, color, True).pack(side="left", padx=(0, 22))
        self.canvas = tk.Canvas(
            self, height=round(218 * self._get_widget_scaling()), width=2, bg=k.PANEL, highlightthickness=0
        )
        self.canvas.pack(fill="x", padx=12, pady=6)
        k.label(self, "Sem IVA   ·   Margem estimada = recebimentos menos custo dos componentes.", 12, k.MUTED).pack(
            anchor="w", padx=17, pady=(0, 14)
        )
        self.canvas.bind("<Configure>", self.draw)
        self.canvas.bind("<Motion>", self.hover)
        self.canvas.bind("<Leave>", lambda e: self.canvas.delete("hover"))
        self.bars = []

    def draw(self, event=None):
        cv = self.canvas
        s = self._get_widget_scaling()
        w, h = cv.winfo_width(), cv.winfo_height()
        if w < 140:
            return
        cv.delete("all")
        self.bars = []
        series = points(self.data, self.mode.get() == "Acumulado")
        vals = [round(v, 2) for _, a, b in series for v in (a, b)]
        if not any(vals):
            cv.create_text(
                w / 2, h / 2, text="Sem recebimentos neste período", font=k.canvas_font(-round(14 * s)), fill=k.MUTED
            )
            return
        high = max(0, *vals)
        low = min(0, *vals)
        left, right, top, bottom = 70 * s, w - 13 * s, 18 * s, h - 30 * s

        def y(v):
            return bottom - (v - low) / (high - low) * (bottom - top)

        for i in range(5):
            n = low + (high - low) * i / 4
            text = (f"{n / 1000:.1f} mil" if abs(n) >= 1000 else f"{n:.2f}" if abs(n) < 10 else f"{n:.0f}").replace(
                ".", ","
            )
            cv.create_text(
                left - 9 * s, y(n), text=text + " €", fill=k.MUTED, anchor="e", font=k.canvas_font(-round(11 * s))
            )
            cv.create_line(left, y(n), right, y(n), fill=k.EDGE, dash=(3, 4))
        cv.create_line(left, y(0), right, y(0), fill=k.FAINT)
        slot = (right - left) / len(series)
        width = min(slot * 0.58, 35 * s)
        previous = None
        step = max(1, round(46 * s / slot))
        for i, (label, income, margin) in enumerate(series):
            x = left + (i + 0.5) * slot
            if abs(income) >= 0.005:
                cv.create_rectangle(x - width / 2, y(0), x + width / 2, y(income), fill="#C46039", outline="")
            if i % step == 0:
                cv.create_text(x, bottom + 15 * s, text=label, fill=k.MUTED, font=k.canvas_font(-round(11 * s)))
            self.bars.append((x, label, income, margin, y(margin)))
        for x, label, income, margin, py in self.bars:
            if previous:
                cv.create_line(*previous, x, py, fill=k.GREEN, width=2 * s)
            cv.create_oval(x - 3 * s, py - 3 * s, x + 3 * s, py + 3 * s, fill=k.GREEN, outline=k.PANEL)
            previous = x, py

    def hover(self, event):
        if not self.bars:
            return
        cv = self.canvas
        cv.delete("hover")
        x, label, income, margin, _ = min(self.bars, key=lambda p: abs(p[0] - event.x))
        s = self._get_widget_scaling()
        cv.create_line(x, 10 * s, x, cv.winfo_height() - 28 * s, fill=k.MUTED, dash=(2, 3), tags="hover")
        tx = x + 10 * s if x < cv.winfo_width() / 2 else x - 216 * s
        cv.create_rectangle(tx, 7 * s, tx + 206 * s, 79 * s, fill=k.NAV, outline=k.EDGE, tags="hover")
        if self.data["period"] == "month":
            label = "Dia " + label
        for i, (text, color) in enumerate(
            ((label, k.INK), ("Recebido    " + k.money(income), k.ORANGE), ("Margem    " + k.money(margin), k.GREEN))
        ):
            cv.create_text(
                tx + 10 * s,
                (21 + i * 21) * s,
                text=text,
                fill=color,
                anchor="w",
                font=k.canvas_font(-round(12 * s), True),
                tags="hover",
            )
