"""Review Excel changes in the current page before committing the batch."""

from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from ui import kit as k
from ui.panel import Panel
from ui.utils import run_db_operation

SECTIONS = {
    "client_list": ("clients", "clientes"),
    "stock": ("components", "componentes"),
    "clients": ("repairs", "reparações"),
}


def choose(page):
    app = page.app
    if not app.close_panel():
        return
    table, title = SECTIONS[page.section]
    filename = filedialog.askopenfilename(parent=app.root, title=f"Importar {title}", filetypes=[("Excel", "*.xlsx")])
    if not filename:
        return
    panel = Panel(app, f"Importar {title}", width=510)
    panel.status = k.label(panel, "A analisar o ficheiro…", 13, k.MUTED)
    panel.status.pack(anchor="w", padx=16, pady=(0, 10))

    def ready(plan, error):
        if not panel.winfo_exists():
            return
        if error:
            panel.destroy()
            messagebox.showerror("Importar Excel", f"Não foi possível analisar o ficheiro.\n\n{error}", parent=app.root)
            return
        panel.status.configure(text=Path(filename).name[:62])
        review(panel, page, plan)

    run_db_operation(app.root, lambda: app.db_manager.preview_excel(filename, table), ready)


def review(panel, page, plan):
    app = page.app
    bar = k.frame(panel)
    bar.pack(side="bottom", fill="x", padx=16, pady=14)
    summary = ctk.CTkFrame(panel, fg_color=k.FIELD, corner_radius=8)
    summary.pack(fill="x", padx=16)
    counts = (
        ("Novos registos", len(plan.inserts), k.GREEN),
        ("A atualizar", len(plan.updates), k.BLUE),
        ("Sem alterações", plan.unchanged, k.MUTED),
        ("Duplicados", len(plan.duplicates), k.GOLD),
        ("Erros", len(plan.errors), k.RED),
    )
    for i, (label, count, color) in enumerate(counts):
        summary.grid_columnconfigure(0, weight=1)
        k.label(summary, label, 13, k.INK).grid(row=i, column=0, sticky="w", padx=12, pady=1)
        k.label(summary, str(count), 14, color if count else k.MUTED, True).grid(row=i, column=1, padx=12)
    blocked = bool(plan.errors or plan.duplicates)
    if blocked:
        note = "Corrija as linhas indicadas e volte a importar. Nenhum dado foi alterado."
        if plan.table == "components":
            note += " Para um novo componente, deixe o ID vazio e indique código, designação e preço de compra ou venda."
    elif plan.ready:
        note = "Será criada uma cópia antes da gravação. Os campos em branco mantêm os valores existentes."
        if plan.table == "repairs":
            note = "O stock da folha já reflete estas reparações. As quantidades não voltam a ser descontadas. Será criada uma cópia antes de gravar."
        elif plan.table == "components":
            note = (
                "Será criada uma cópia antes de gravar. O código identifica o componente. "
                "A quantidade substitui o stock atual. Campos opcionais vazios mantêm os valores existentes."
            )
            if plan.inserts:
                note += " Os novos componentes recebem um ID automático."
    else:
        note = "Não há alterações a importar."
    ctk.CTkLabel(
        panel, text=note, font=k.font(13), text_color=k.GOLD if blocked else k.MUTED, wraplength=440, justify="left"
    ).pack(anchor="w", padx=16, pady=12)
    details = ctk.CTkTextbox(panel, height=70, fg_color=k.FIELD, text_color=k.INK, font=k.font(13), wrap="word")
    groups = [items for items in (plan.errors, plan.duplicates, plan.changes) if items]
    size = 40
    total = sum(map(len, groups))
    offset = 0

    def show(delta):
        nonlocal offset
        offset += delta
        start = offset
        lines = []
        for items in groups:
            if start < len(items):
                lines.extend(items[start : start + size - len(lines)])
            start = max(start - len(items), 0)
        details.configure(state="normal")
        details.delete("1.0", "end")
        details.insert("1.0", "\n\n".join(lines))
        details.configure(state="disabled")
        if total > size:
            counter.configure(text=f"{offset + 1} – {offset + len(lines)} de {total}")
            prev.configure(state="normal" if offset else "disabled")
            nxt.configure(state="normal" if offset + size < total else "disabled")

    if total > size:
        pager = k.frame(panel)
        pager.pack(fill="x", padx=16, pady=(4, 0))
        counter = k.label(pager, "")
        counter.pack(side="left")
        nxt = k.button(pager, "Seguinte", lambda: show(size), "quiet")
        nxt.pack(side="right")
        prev = k.button(pager, "Anterior", lambda: show(-size), "quiet")
        prev.pack(side="right")
    details.pack(fill="both", expand=True, padx=16)
    show(0)

    def done(result, error):
        panel.destroy()
        if error:
            messagebox.showerror("Importação cancelada", f"Nenhuma alteração foi guardada.\n\n{error}", parent=app.root)
            return
        page.refresh_data(force=True)
        messagebox.showinfo(
            "Importação concluída",
            f"Novos registos: {result['imported']}\nAtualizados: {result['updated']}\n"
            f"Sem alterações: {result['unchanged']}\n\nCópia de segurança: {result['backup']}",
            parent=app.root,
        )

    def save():
        panel.before_close = lambda: False
        panel.submit.configure(state="disabled", text="A guardar…")
        cancel.configure(state="disabled")
        run_db_operation(app.root, lambda: app.db_manager.apply_excel(plan), done)

    panel.submit = k.button(bar, "Confirmar importação", save, "main")
    panel.submit.pack(side="right")
    if not plan.ready:
        panel.submit.configure(state="disabled")
    cancel = k.button(bar, "Cancelar", panel.dismiss, "quiet")
    cancel.pack(side="right", padx=6)
