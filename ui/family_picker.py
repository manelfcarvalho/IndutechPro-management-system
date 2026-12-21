"""Prefix suggestions for a free-text component family."""

import tkinter as tk

from database.office import component_families, normalize
from ui import kit as k
from ui.interaction import HAND, enable_touchpad
from ui.utils import run_db_operation


class FamilyPicker:
    def __init__(self, app, parent, entry):
        self.entry = entry
        self.names = []
        self.pending = False
        self.text = tk.StringVar(entry, entry.get())
        entry.configure(textvariable=self.text)
        self.trace = self.text.trace_add("write", self.refresh)
        entry.bind("<Destroy>", self.detach)
        entry.bind("<FocusOut>", self.hide)
        entry.bind("<Down>", lambda e: self.move(1))
        entry.bind("<Up>", lambda e: self.move(-1))
        entry.bind("<Return>", self.accept)
        entry.bind("<KP_Enter>", self.accept)
        entry.bind("<Escape>", self.hide)
        # Keep the list inside the scrollable card, even when opened from a repair.
        self.frame = tk.Frame(parent, bg=k.EDGE, padx=1, pady=1)
        self.listbox = tk.Listbox(
            self.frame,
            bg=k.SOFT,
            fg=k.INK,
            font=k.canvas_font(13),
            cursor=HAND,
            selectbackground=k.HOVER,
            selectforeground=k.ORANGE,
            activestyle="none",
            bd=0,
            highlightthickness=0,
            takefocus=False,
            exportselection=False,
        )
        self.scroll = tk.Scrollbar(self.frame, command=self.listbox.yview, takefocus=False)
        self.listbox.configure(yscrollcommand=self.scroll.set)
        self.listbox.pack(side="left", fill="both", expand=True)
        self.listbox.bind("<Button-1>", self.click)
        self.listbox.bind("<Motion>", self.hover)
        enable_touchpad(self.listbox, lambda dy, e: self.listbox.yview_scroll(dy, "units"))
        run_db_operation(app.root, lambda: component_families(app.db_manager), self.loaded)

    def detach(self, event):
        self.text.trace_remove("write", self.trace)

    def loaded(self, names, error):
        if not self.entry.winfo_exists() or error:
            return
        self.names = names
        if self.pending:
            self.refresh()

    def refresh(self, *args):
        prefix = normalize(self.text.get().strip())
        self.pending = bool(prefix)
        items = [name for key, name in self.names if key.startswith(prefix)] if prefix else []
        self.listbox.delete(0, "end")
        if not items:
            self.frame.place_forget()
            return
        self.listbox.insert("end", *items)
        self.listbox.configure(height=min(6, len(items)))
        if len(items) > 6:
            self.scroll.pack(side="right", fill="y")
        else:
            self.scroll.pack_forget()
        self.frame.place(in_=self.entry, relx=1, rely=1, anchor="ne", relwidth=2, y=2)
        self.frame.lift()

    def hide(self, event=None):
        self.pending = False
        if self.frame.winfo_manager():
            self.frame.place_forget()
            return "break"

    def highlight(self, index):
        self.listbox.selection_clear(0, "end")
        self.listbox.selection_set(index)
        self.listbox.see(index)

    def move(self, delta):
        if not self.frame.winfo_manager():
            self.refresh()
        if self.listbox.size():
            current = self.listbox.curselection()
            index = current[0] + delta if current else (0 if delta > 0 else -1)
            self.highlight(index % self.listbox.size())
            return "break"

    def accept(self, event=None):
        if self.frame.winfo_manager() and self.listbox.curselection():
            self.text.set(self.listbox.get(self.listbox.curselection()[0]))
            self.entry.icursor("end")
            return self.hide()

    def hover(self, event):
        self.highlight(self.listbox.nearest(event.y))

    def click(self, event):
        self.hover(event)
        self.accept()
        return "break"
