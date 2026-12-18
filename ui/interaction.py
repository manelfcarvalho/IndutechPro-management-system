"""Pointer feedback and precise scrolling on Tk 9, with Tk 8 wheel bindings preserved."""

import sys
import tkinter as tk

HAND = "pointinghand" if sys.platform == "darwin" else "hand2"


def pointer(widget, enabled=True):
    """Cover both the frame and the separate canvas, caption and icon drawn by CTk."""
    cursor = HAND if enabled else "arrow"
    tk.Widget.configure(widget, cursor=cursor)
    for child in widget.winfo_children():
        if isinstance(child, (tk.Canvas, tk.Label)):
            child.configure(cursor=cursor)


def touchpad(event):
    # Tk packs both signed axes into %D. Its own decoder also handles negative deltas.
    widget = event.widget
    _, dy = widget.tk.call("::tk::PreciseScrollDeltas", event.delta)
    if not dy:
        return
    while widget is not None:
        if isinstance(widget, tk.Text) and widget.yview() != (0.0, 1.0):
            return  # The Text class already scrolls its content.
        scroll = getattr(widget, "_scroll_pixels", None)
        if scroll is not None:
            scroll(-int(dy), event)
            return "break"
        widget = widget.master


def enable_touchpad(widget, scroll):
    """Route one event per window to the nearest scrollable ancestor under the pointer."""
    top = widget.winfo_toplevel()
    if not hasattr(top, "_touchpad_enabled"):
        top._touchpad_enabled = bool(top.tk.call("info", "commands", "::tk::PreciseScrollDeltas"))
        if top._touchpad_enabled:
            tk.Misc.bind(top, "<TouchpadScroll>", touchpad, add="+")
    if top._touchpad_enabled:
        widget._scroll_pixels = scroll
    return top._touchpad_enabled
