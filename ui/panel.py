"""Embedded record panels. Preserve list position and reuse the root window."""

import sys
import tkinter as tk
from datetime import date
import customtkinter as c
from ui import kit as k
from ui.interaction import enable_touchpad


def short_date(value):
    try:
        return date.fromisoformat(str(value)[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return value or "—"


class Dialog(c.CTkToplevel):
    saving_record = False

    def guard_save(self, *controls):
        self.save_controls = controls
        self.protocol("WM_DELETE_WINDOW", self.cancel_record)

    def cancel_record(self):
        if not self.saving_record:
            self.destroy()

    def set_saving(self, saving):
        self.saving_record = saving
        for control in self.save_controls:
            control.configure(state="disabled" if saving else "normal")

    def destroy(self):
        # Tk deletes Python commands on destruction but leaves their timers queued.
        # A later binding can reuse the command name and receive a call without an event.
        commands = set()
        pending = [self]
        while pending:
            widget = pending.pop()
            commands.update(widget._tclCommands or ())
            pending.extend(widget.children.values())
        for timer in self.tk.splitlist(self.tk.call("after", "info")):
            script, _ = self.tk.splitlist(self.tk.call("after", "info", timer))
            if script in commands:
                # The owning widget will delete the command in super().destroy().
                self.tk.call("after", "cancel", timer)
        super().destroy()
        # CustomTkinter 5.2.2 removes the window callbacks but keeps its DPI key.
        c.ScalingTracker.window_dpi_scaling_dict.pop(self, None)


class Scroll(c.CTkScrollableFrame):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.precise = enable_touchpad(self._parent_frame, self.scroll_pixels)
        if self.precise:
            self._parent_canvas.configure(yscrollincrement=1)

    def scroll_pixels(self, pixels, event):
        if self._parent_canvas.yview() != (0.0, 1.0):
            self._parent_canvas.yview_scroll(pixels, "units")

    def _mouse_wheel_all(self, event):
        if self.precise and sys.platform == "darwin" and not self._shift_pressed:
            if self.check_if_master_is_canvas(event.widget):
                self.scroll_pixels(-8 * event.delta, event)
        else:
            super()._mouse_wheel_all(event)

    # CTk's global wheel bindings otherwise retain destroyed panels.
    def bind_all(self, sequence=None, func=None, add=None):
        top = self.winfo_toplevel()
        token = tk.Misc.bind(top, sequence, func, add)
        self._local_bindings = getattr(self, "_local_bindings", []) + [(top, sequence, token)]
        return token

    def destroy(self):
        for top, sequence, token in getattr(self, "_local_bindings", []):
            tk.Misc.unbind(top, sequence, token)
        self._local_bindings = []
        super().destroy()


class Panel(c.CTkFrame):
    def __init__(self, app, title, width=465):
        if app.panel:
            raise RuntimeError("Feche o painel anterior.")
        super().__init__(app.container, fg_color=k.PANEL, corner_radius=12, border_width=1, border_color=k.EDGE)
        self.app = app
        app.panel = self
        self.preferred = width
        self.split = None
        self.before_close = None
        self.owner = app.pages[app.current_page_name]
        self.header(title)
        self.arrange()
        self.lift()
        self.focus_set()

    def header(self, title):
        bar = k.frame(self)
        bar.pack(fill="x", padx=15, pady=(10, 4))
        k.label(bar, title, 16, k.INK, True).pack(side="left")
        k.button(bar, "Fechar", self.dismiss, "quiet", "close").pack(side="right")

    def arrange(self):
        available = self.app.container.winfo_width() / self._get_widget_scaling()
        minimum = 570 if self.app.current_page_name in ("clients", "stock", "client_list") else 630
        split = available >= self.preferred + minimum
        if split == self.split:
            return
        self.split = split
        if split:
            self.place_forget()
            self.configure(width=self.preferred)
            self.pack_propagate(False)
            # Scrollable pages pack their outer frame, not the inner scrolling widget.
            owner = self.owner._parent_frame if isinstance(self.owner, Scroll) else self.owner
            self.pack(side="right", fill="y", before=owner, padx=(12, 0))
        else:
            self.pack_forget()
            self.place(x=0, y=0, relwidth=1, relheight=1)
        self.lift()

    def dismiss(self):
        if self.before_close and not self.before_close():
            return False
        self.destroy()
        return True

    def destroy(self):
        if self.app.panel is self:
            self.app.panel = None
            grid = getattr(self, "owner_grid", None)
            if grid and grid.winfo_exists():
                grid.mark(None)
        super().destroy()
