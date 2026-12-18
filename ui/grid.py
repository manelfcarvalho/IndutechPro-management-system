"""One drawing surface per table, with keyboard selection and adaptive columns."""

import tkinter as tk
from functools import lru_cache
from tkinter import font as tkfont

import customtkinter as c

from ui import kit as k
from ui.interaction import HAND, enable_touchpad

# key, title, relative width, minimum available table width
COLUMNS = {
    "inventory": [
        ("code", "Código", 15, 0),
        ("name", "Componente", 24, 0),
        ("supplier", "Fornecedor", 18, 690),
        ("supplier_ref", "Referência", 16, 880),
        ("location", "Local", 12, 770),
        ("qty", "Stock", 11, 0),
        ("minimum", "Mínimo", 11, 0),
        ("needed", "Pedir", 10, 0),
    ],
    "history": [
        ("id", "Reparação", 11, 0),
        ("date", "Entrada", 15, 0),
        ("problem_summary", "Equipamento", 22, 0),
        ("repair_status", "Progresso", 18, 0),
        ("payment_status", "Pagamento", 15, 0),
        ("paid_at", "Pago em", 15, 755),
        ("total", "Líquido", 13, 0),
    ],
    "clients": [
        ("id", "Reparação", 9, 0),
        ("client", "Cliente", 24, 0),
        ("problem_summary", "Equipamento", 20, 740),
        ("repair_status", "Progresso", 18, 0),
        ("payment_status", "Pagamento", 14, 640),
        ("total", "Líquido", 13, 0),
    ],
    "stock": [
        ("code", "Código", 14, 0),
        ("name", "Componente", 25, 0),
        ("supplier", "Fornecedor", 18, 770),
        ("location", "Local", 12, 650),
        ("qty", "Stock", 13, 0),
        ("price", "Venda", 11, 0),
    ],
    "client_list": [
        ("name", "Nome", 30, 0),
        ("phone", "Telemóvel", 19, 0),
        ("nif", "NIF", 16, 0),
        ("address", "Morada", 31, 670),
    ],
}
SWATCHES = {
    "Em Análise": (k.BLUE, "#223246"),
    "Aguardar Componentes": (k.GOLD, "#392F23"),
    "Pronto a Entregar": (k.GREEN, "#1C382F"),
    "Entregue": (k.MUTED, "#2B3038"),
    "Pago": (k.GREEN, "#1C382F"),
    "Pendente": (k.GOLD, "#392F23"),
    "Esgotado": (k.RED, "#43282B"),
    "Baixo": (k.GOLD, "#392F23"),
}


def columns(section, width, hidden=()):
    active = [col for col in COLUMNS[section] if width >= col[3] and col[0] not in hidden]
    total = sum(col[2] for col in active)
    x = 14
    result = []
    for key, title, weight, _ in active:
        w = (width - 55) * weight / total
        result.append((key, "N.º" if key == "id" and w < 94 else title, x, w))
        x += w
    return result


class Grid(c.CTkFrame):
    def __init__(self, parent, section, open_item, sort=None, quick=None):
        super().__init__(parent, fg_color=k.PANEL, corner_radius=0)
        self.section = section
        self.open_item = open_item
        self.sort = sort
        self.quick = quick
        self.hidden = set()
        self.cols = []
        self.marked = None
        self.order = ""
        self.desc = False
        self.rows = []
        self.index = -1
        self.scale = self._get_widget_scaling()
        self.rh = round(54 * self.scale)
        self.fonts = [
            tkfont.Font(family=family, size=-round(n * self.scale), weight=weight)
            for n in (14, 12)
            for family, weight in (k.face(), k.face(True))
        ]
        self.measure = lru_cache(maxsize=1024)(lambda index, text: self.fonts[index].measure(text))
        self.head = tk.Canvas(self, height=round(34 * self.scale), bg=k.SOFT, highlightthickness=0, width=1)
        self.head.pack(fill="x")
        self.body = tk.Canvas(self, bg=k.PANEL, highlightthickness=0, height=1, width=1, takefocus=1)
        bar = c.CTkScrollbar(self, width=11, command=self.body.yview, button_color=k.EDGE)
        bar.pack(side="right", fill="y")
        self.body.configure(yscrollcommand=bar.set, yscrollincrement=1)
        self.body.pack(fill="both", expand=True)
        self.resize_job = None
        self.body.bind("<Configure>", self.schedule_draw)
        self.body.bind("<Motion>", lambda e: self.select(self.row(e)))
        self.body.bind("<Leave>", lambda e: self.select(-1))
        self.body.bind("<Button-1>", self.click)
        self.body.bind("<Return>", lambda e: self.activate(self.index))
        self.body.bind("<Up>", lambda e: self.step(-1))
        self.body.bind("<Down>", lambda e: self.step(1))
        self.body.bind("<MouseWheel>", self.wheel)
        enable_touchpad(self, self.scroll_pixels)
        for number, sign in [(4, -1), (5, 1)]:
            self.body.bind(f"<Button-{number}>", lambda e, d=sign: self.body.yview_scroll(d * self.rh, "units"))
        if sort:
            self.head.configure(cursor=HAND)
            self.head.bind("<Button-1>", self.sort_at)
        self.message = "A carregar…"

    def show(self, rows, message="Sem resultados. Experimente outra pesquisa."):
        self.rows = rows
        self.select(-1)
        self.message = message
        self.body.yview_moveto(0)
        self.draw()

    def wheel(self, e):
        amount = e.delta if k.sys.platform == "darwin" else e.delta / 120
        self.scroll_pixels(-int(amount * 32), e)
        return "break"

    def scroll_pixels(self, pixels, event):
        if self.body.yview() != (0.0, 1.0):
            self.body.yview_scroll(pixels, "units")
        if event.widget is self.body:
            self.select(self.row(event))

    def row(self, event):
        return int(self.body.canvasy(event.y) // self.rh)

    def select(self, index):
        if not 0 <= index < len(self.rows):
            index = -1
        if index == self.index:
            return
        self.body.itemconfigure(f"r{self.index}", fill=self.background(self.index))
        self.index = index
        self.body.itemconfigure(f"r{index}", fill=self.background(index) if self.is_marked(index) else "#292E36")
        self.body.configure(cursor=HAND if index >= 0 else "")

    def is_marked(self, i):
        return 0 <= i < len(self.rows) and self.rows[i].get("id") == self.marked and self.marked is not None

    def background(self, i):
        return "#493127" if self.is_marked(i) else k.PANEL

    def mark(self, record_id):
        self.marked = record_id
        for i in range(len(self.rows)):
            self.body.itemconfigure(f"r{i}", fill=self.background(i))

    def step(self, delta):
        if not self.rows:
            return
        self.select(max(0, min(self.index + delta, len(self.rows) - 1)))
        top = self.body.canvasy(0)
        target = self.index * self.rh
        h = self.body.winfo_height()
        if target < top or target + self.rh > top + h:
            y = target if target < top else target + self.rh - h
            self.body.yview_moveto(y / (self.rh * len(self.rows)))

    def activate(self, i):
        if 0 <= i < len(self.rows):
            self.open_item(self.rows[i])

    def column(self, x):
        return next((key for key, _, a, w in self.cols if a <= x / self.scale < a + w), None)

    def sort_at(self, event):
        key = self.column(event.x)
        if key:
            self.desc = self.order == key and not self.desc
            self.order = key
            self.sort()

    def click(self, event):
        self.body.focus_set()
        i = self.row(event)
        if i >= len(self.rows) or i < 0:
            return
        if self.quick and self.quick(self.rows[i], self.column(event.x), event):
            return
        self.activate(i)

    def text(self, canvas, x, y, value, width, color=k.INK, font=0, anchor="w"):
        face = self.fonts[font]
        value = " ".join(str(value or "—").split())
        limit = width * self.scale
        if self.measure(font, value) > limit:
            lo, hi = 0, len(value)
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if self.measure(font, value[:mid] + "…") <= limit:
                    lo = mid
                else:
                    hi = mid - 1
            value = value[:lo] + "…"
        canvas.create_text(round(x * self.scale), round(y), text=value, font=face, anchor=anchor, fill=color)

    def badge(self, x, y, value, w, kind):
        fg, bg = SWATCHES.get(kind, (k.MUTED, k.SOFT))
        s = self.scale
        name = {"Pronto a Entregar": "Pronta", "Aguardar Componentes": "Aguarda componentes"}.get(value, value)
        if self.measure(3, name) > (w - 28) * s:
            name = {"Aguarda componentes": "Componentes", "Em Análise": "Análise"}.get(name, name)
            if name == "Componentes" and self.measure(3, name) > (w - 28) * s:
                name = "Aguarda"
        width = min(w - 6, 29 + self.measure(3, name) / s)
        self.body.create_line((x + 11) * s, y, (x + width - 11) * s, y, fill=bg, width=round(23 * s), capstyle="round")
        self.body.create_oval((x + 8) * s, y - 2.5 * s, (x + 13) * s, y + 2.5 * s, fill=fg, outline="")
        self.text(self.body, x + 18, y, name, width - 21, fg, 3)

    def destroy(self):
        if self.resize_job is not None:
            self.after_cancel(self.resize_job)
            self.resize_job = None
        super().destroy()

    def schedule_draw(self, event):
        if self.rows and event.width == getattr(self, "drawn_width", None):
            return
        if self.resize_job is None:
            self.resize_job = self.after(32, self.draw)

    def draw(self):
        if self.resize_job is not None:
            self.after_cancel(self.resize_job)
            self.resize_job = None
        canvas = self.body
        s = self.scale
        width = canvas.winfo_width() / s
        if width < 100:
            return
        self.drawn_width = canvas.winfo_width()
        self.cols = columns(self.section, width, self.hidden)
        self.head.delete("all")
        canvas.delete("all")
        for key, title, x, w in self.cols:
            arrow = (" ↓" if self.desc else " ↑") if self.order == key else ""
            active = self.order == key
            if (
                self.quick
                and (key == "payment_status" or (key == "repair_status" and self.section == "clients"))
                and not arrow
            ):
                arrow = " ▾"
            self.text(self.head, x, 17 * s, title, w - (16 if arrow else 2), k.ORANGE if active else k.MUTED, 3)
            if arrow:
                right = x + min(w - 6, self.measure(3, title) / s + 14)
                self.text(self.head, right, 17 * s, arrow, 16, k.ORANGE if active else k.MUTED, 3, anchor="e")
        canvas.configure(scrollregion=(0, 0, width * s, len(self.rows) * self.rh))
        if not self.rows:
            self.text(canvas, width / 2, canvas.winfo_height() / 2, self.message, width - 20, k.MUTED, anchor="center")
        for i, row in enumerate(self.rows):
            y = (i + 0.5) * self.rh
            canvas.create_rectangle(
                0, i * self.rh, width * s, (i + 1) * self.rh, fill=self.background(i), outline="", tags=f"r{i}"
            )
            canvas.create_line(12 * s, (i + 1) * self.rh - 1, width * s, (i + 1) * self.rh - 1, fill=k.EDGE)
            for key, _, x, w in self.cols:
                value = row.get(key)
                if key == "needed":
                    needed = max(0, (row["minimum"] or 0) - row["qty"])
                    self.text(canvas, x, y, str(needed), w - 4, k.GOLD if needed else k.MUTED, 1)
                elif key in ("payment_status", "repair_status"):
                    self.badge(x, y, value or "—", w, value)
                elif key == "qty" and value < (row["minimum"] or 0):
                    self.badge(x, y, str(value) + " un.", w, "Baixo" if value else "Esgotado")
                elif key in ("date", "paid_at"):
                    self.text(canvas, x, y, "/".join(value[:10].split("-")[::-1]) if value else "—", w - 4, k.MUTED)
                elif key in ("total", "price"):
                    self.text(canvas, x, y, k.money(value), w - 2, k.INK, 1)
                elif key == "id":
                    self.text(canvas, x, y, "#" + str(value), w - 4, k.MUTED, 1)
                elif key in ("client", "name", "problem_summary"):
                    sub = row.get({"client": "date", "name": "family", "problem_summary": "device_imei"}[key])
                    if key == "client":
                        sub = "/".join(str(sub)[:10].split("-")[::-1])
                    self.text(
                        canvas, x, y - 8 * s if sub else y, value, w - 10, k.INK, 0 if key == "problem_summary" else 1
                    )
                    if sub:
                        self.text(canvas, x, y + 10 * s, sub, w - 10, k.MUTED, 2)
                else:
                    self.text(canvas, x, y, str(value) if value is not None else "", w - 8, k.MUTED)
            canvas.create_line(
                (width - 18) * s, y - 4 * s, (width - 14) * s, y, (width - 18) * s, y + 4 * s, fill=k.FAINT, width=2
            )
