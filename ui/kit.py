"""Shared controls and line icons for the desktop shell."""

import sys
from functools import lru_cache

import customtkinter as c
from PIL import Image, ImageDraw

from database.pricing import unit_amount
from ui.interaction import pointer

BG = "#14161A"
NAV = "#101215"
PANEL = "#1D2025"
FIELD = "#171A1F"
EDGE = "#30343B"
SOFT = "#272B32"
HOVER = "#31363F"
INK = "#F1F2F4"
MUTED = "#A1A8B4"
FAINT = "#8993A2"
ORANGE = "#FF7546"
GREEN = "#68D4AC"
GOLD = "#F3BE6C"
BLUE = "#85B6FF"
RED = "#FF8981"
# Tk on macOS accepts PostScript names, including the intermediate weights.
# Use native Segoe weights on Windows and CustomTkinter’s Roboto on Linux.
FAMILY = {"darwin": "AvenirNext-Medium", "win32": "Segoe UI"}.get(sys.platform, "Roboto")
EMPHASIS = {"darwin": "AvenirNext-DemiBold", "win32": "Segoe UI Semibold"}.get(sys.platform, FAMILY)
MOD = "Command" if sys.platform == "darwin" else "Control"


def money(value):
    return f"{float(value or 0):,.2f} €".replace(",", " ").replace(".", ",")


def unit_price(value):
    whole, digits = unit_amount(value).split(".")
    return f"{int(whole):,}".replace(",", " ") + "," + digits + " €"


def font(size=13, bold=False):
    family, weight = face(bold)
    return c.CTkFont(family=family, size=size, weight=weight)


def face(bold=False):
    if bold:
        return EMPHASIS, "bold" if EMPHASIS == FAMILY else "normal"
    return FAMILY, "normal"


def canvas_font(size, bold=False):
    family, weight = face(bold)
    return family, size, weight


def frame(parent, color="transparent", **kw):
    return c.CTkFrame(parent, fg_color=color, corner_radius=0, **kw)


def card(parent, **kw):
    return c.CTkFrame(parent, fg_color=PANEL, corner_radius=13, border_width=1, border_color=EDGE, **kw)


def label(parent, text, size=13, color=INK, bold=False, **kw):
    return c.CTkLabel(parent, text=text, font=font(size, bold), text_color=color, anchor="w", height=size + 6, **kw)


def field(parent, hint="", **kw):
    return c.CTkEntry(
        parent,
        placeholder_text=hint,
        fg_color=FIELD,
        border_color=EDGE,
        border_width=1,
        text_color=INK,
        placeholder_text_color=FAINT,
        height=37,
        font=font(13),
        corner_radius=8,
        **kw,
    )


@lru_cache(maxsize=96)
def icon(kind, color=MUTED, size=18):
    image = Image.new("RGBA", (96, 96))
    d = ImageDraw.Draw(image)

    def path(*pts):
        d.line([(x * 4, y * 4) for x, y in pts], fill=color, width=7, joint="curve")
        for x, y in (pts[0], pts[-1]):
            d.ellipse((4 * x - 3, 4 * y - 3, 4 * x + 3, 4 * y + 3), fill=color)

    def box(a, b, x, y):
        d.rounded_rectangle((a * 4, b * 4, x * 4, y * 4), radius=6, outline=color, width=7)

    def ring(x, y, r):
        d.ellipse(((x - r) * 4, (y - r) * 4, (x + r) * 4, (y + r) * 4), outline=color, width=7)

    if kind == "home":
        for x in (3, 13):
            for y in (3, 13):
                box(x, y, x + 8, y + 8)
    elif kind == "company":
        box(4, 3, 16, 21)
        path((16, 9), (21, 9), (21, 21), (16, 21))
        for y in (7, 11, 15):
            path((8, y), (12, y))
    elif kind == "truck":
        box(2, 5, 15, 17)
        path((15, 9), (19, 9), (22, 13), (22, 17), (15, 17))
        ring(7, 18, 2.5)
        ring(18, 18, 2.5)
    elif kind == "stock":
        path((2, 7), (12, 2), (22, 7), (22, 17), (12, 22), (2, 17), (2, 7), (12, 12), (22, 7))
        path((12, 12), (12, 22))
        path((7, 5), (17, 10))
    elif kind == "client_list":
        ring(9, 8, 4)
        path((2, 20), (3, 16), (6, 14), (12, 14), (15, 16), (16, 20))
        path((16, 4), (19, 6), (19, 10), (17, 12))
        path((18, 15), (21, 17), (22, 20))
    elif kind == "clients":
        box(4, 4, 20, 22)
        box(8, 2, 16, 7)
        path((8, 12), (16, 12))
        path((8, 16), (14, 16))
    elif kind == "reports":
        path((3, 3), (3, 21), (22, 21))
        path((7, 16), (7, 12))
        path((13, 16), (13, 6))
        path((19, 16), (19, 9))
    elif kind == "search":
        ring(10, 10, 7)
        path((15, 15), (21, 21))
    elif kind == "plus":
        path((4, 12), (20, 12))
        path((12, 4), (12, 20))
    elif kind == "check":
        ring(12, 12, 10)
        path((7, 12), (11, 16), (17, 9))
    elif kind == "clock":
        ring(12, 12, 10)
        path((12, 6), (12, 12), (16, 14))
    elif kind == "money":
        box(2, 5, 22, 19)
        ring(12, 12, 3)
        path((6, 12), (6, 12))
        path((18, 12), (18, 12))
    elif kind == "update":
        path((19, 4), (20, 10), (14, 10))
        path((20, 10), (17, 5), (11, 4), (6, 6), (4, 10))
        path((5, 20), (4, 14), (10, 14))
        path((4, 14), (7, 19), (13, 20), (18, 18), (20, 14))
    elif kind == "archive":
        box(2, 4, 22, 9)
        box(4, 9, 20, 21)
        path((10, 13), (14, 13))
    elif kind == "more":
        for x in (5, 12, 19):
            d.ellipse((x * 4 - 6, 42, x * 4 + 6, 54), fill=color)
    elif kind == "arrow":
        path((4, 12), (20, 12))
        path((14, 6), (20, 12), (14, 18))
    elif kind == "close":
        path((6, 6), (18, 18))
        path((18, 6), (6, 18))
    elif kind == "settings":
        path((3, 7), (8, 7))
        ring(11, 7, 3)
        path((14, 7), (21, 7))
        path((3, 17), (12, 17))
        ring(15, 17, 3)
        path((18, 17), (21, 17))
    image = image.resize((size * 2, size * 2), Image.Resampling.LANCZOS)
    return c.CTkImage(image, image, size=(size, size))


class Button(c.CTkButton):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.sync_cursor()

    def sync_cursor(self):
        pointer(self, self.cget("state") != "disabled" and self.cget("command") is not None)

    def configure(self, *args, **kwargs):
        super().configure(*args, **kwargs)
        if kwargs.keys() & {"state", "command", "image", "text"}:
            self.sync_cursor()

    def destroy(self):
        # Cached CTkImage objects otherwise retain every button that used them.
        image = self.cget("image")
        if isinstance(image, c.CTkImage):
            image.remove_configure_callback(self._update_image)
        super().destroy()


def button(parent, text, command, role="normal", symbol=None, width=0, **kw):
    bg, hover, fg = {
        "main": (ORANGE, "#FF946B", "#22150F"),
        "quiet": ("transparent", SOFT, MUTED),
        "danger": ("#39252A", "#512A31", RED),
        "normal": (SOFT, HOVER, INK),
    }[role]
    return Button(
        parent,
        text=text,
        command=command,
        image=icon(symbol, fg, 17) if symbol else None,
        fg_color=bg,
        hover_color=hover,
        text_color=fg,
        height=36,
        width=width,
        font=font(13, role == "main"),
        corner_radius=8,
        border_spacing=9,
        compound="left",
        **kw,
    )


def tab_cursors(tabs):
    for button in tabs.winfo_children():
        if isinstance(button, c.CTkButton):
            pointer(button, button.cget("state") != "disabled")


def menu(parent, items, command, width=140):
    control = c.CTkOptionMenu(
        parent,
        values=items,
        command=command,
        width=width,
        height=35,
        fg_color=SOFT,
        button_color=SOFT,
        hover=False,
        button_hover_color="#563526",
        dropdown_fg_color=PANEL,
        dropdown_hover_color=HOVER,
        font=font(),
        dropdown_font=font(),
        dynamic_resizing=False,
        corner_radius=8,
    )

    # The stock hover paints just the arrow. Keep both surfaces in sync.
    def highlight(event):
        if control.cget("state") == "normal" and control.cget("values"):
            color = control.cget("button_hover_color")
            control.configure(fg_color=color, button_color=color)

    def reset(event):
        control.configure(fg_color=SOFT, button_color=SOFT)

    pointer(control)
    control.bind("<Enter>", highlight, add="+")
    control.bind("<Leave>", reset, add="+")
    return control


def heading(parent, title, subtitle):
    row = frame(parent)
    row.pack(fill="x", pady=(0, 19))
    left = frame(row)
    left.pack(side="left", fill="x", expand=True)
    label(left, title, 26, INK, True).pack(anchor="w")
    label(left, subtitle, 13, MUTED).pack(anchor="w", pady=(4, 0))
    return row
