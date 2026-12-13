"""Paginação com uma linha extra para saber se existe página seguinte."""

import customtkinter as ctk


class Pager:
    def __init__(self, parent, refresh, size=20):
        self.refresh = refresh
        self.size = size
        self.offset = 0
        self.key = None
        self.request = 0
        self.bar = ctk.CTkFrame(parent, fg_color="transparent")
        self.bar.pack(side="bottom", fill="x", padx=16, pady=5)
        self.next = ctk.CTkButton(self.bar, width=86, text="Seguinte", command=lambda: self.move(1))
        self.next.pack(side="right")
        self.label = ctk.CTkLabel(self.bar, text="", width=112)
        self.label.pack(side="right")
        self.previous = ctk.CTkButton(self.bar, width=86, text="Anterior", command=lambda: self.move(-1))
        self.previous.pack(side="right")

    def move(self, step):
        self.offset = max(0, self.offset + step * self.size)
        self.refresh()

    def begin(self, key):
        if self.key != key:
            self.offset = 0
            self.key = key
        self.request += 1
        self.previous.configure(state="disabled")
        self.next.configure(state="disabled")
        return self.request, self.offset, self.size + 1

    def finish(self, items):
        if not items and self.offset:
            self.move(-1)
            return []
        rows = (items or [])[: self.size]
        self.previous.configure(state="normal" if self.offset else "disabled")
        self.next.configure(state="normal" if items and len(items) > self.size else "disabled")
        self.label.configure(text=f"{self.offset + 1} – {self.offset + len(rows)}" if rows else "Sem registos")
        return rows
