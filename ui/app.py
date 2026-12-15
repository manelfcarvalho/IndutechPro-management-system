"""Desktop shell. Pages own their local state and are only created on demand."""

import sys
from datetime import date, datetime, timedelta
from tkinter import messagebox

import customtkinter as c
from PIL import Image

from database.db_manager import DatabaseManager
from database.office import Query, read
from ui import kit as k
from ui.pages.client_list_page import ClientListPage
from ui.pages.clients_page import ClientsPage
from ui.pages.home_page import HomePage
from ui.pages.overview import Overview
from ui.pages.service_page import ServicePage
from ui.pages.stock_page import StockPage
from ui.utils import resource_path, run_db_operation
from ui.pages.backups import Backups
from ui.settings import show_settings
from ui.panel import Panel, Scroll
from database import recovery
from version import VERSION

NAV = {
    "home": ("Visão geral", Overview),
    "clients": ("Reparações", ClientsPage),
    "client_list": ("Clientes", ClientListPage),
    "stock": ("Stock", StockPage),
    "reports": ("Relatórios", HomePage),
    "service": ("Nova reparação", ServicePage),
    "archive": ("Cópias de segurança", Backups),
}


class IndutechproApp:
    def __init__(self):
        c.set_appearance_mode("dark")
        c.set_default_color_theme("dark-blue")
        c.ThemeManager.theme["CTkFont"]["family"] = k.FAMILY
        self.root = c.CTk()
        self.root.configure(fg_color=k.BG)
        self.root.title("IndutechPro · Empresa")
        self.root.geometry(
            f"{min(1300, self.root.winfo_screenwidth() - 60)}x{min(844, self.root.winfo_screenheight() - 90)}"
        )
        self.root.minsize(860, 560)
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.pages = {}
        self.nav = {}
        self.current_page_name = None
        self.testing = False
        self.backup_timer = None
        self.backing_up = False
        self.exporting_pdf = False
        self.backup_error = None
        self.restoring = False
        self.root.grid_rowconfigure(1, weight=1)
        self.root.grid_columnconfigure(1, weight=1)
        self.sidebar()
        self.header()
        self.container = k.frame(self.root, k.BG)
        self.container.grid(row=1, column=1, sticky="nsew", padx=22, pady=(19, 20))
        self.panel = None
        self.container.bind("<Configure>", lambda e: self.panel and self.panel.arrange(), add="+")
        self.root.bind("<Escape>", lambda e: self.close_panel(), add="+")
        self.root.after_idle(self.start)

    def close_panel(self):
        return self.panel is None or self.panel.dismiss()

    def start(self):
        try:
            self.db_manager = DatabaseManager()
            self.show_page("home")
            self.schedule_backup()
            if self.testing:
                self.environment.configure(text="●   Demonstração", text_color=k.GOLD)
            elif getattr(sys, "frozen", False):
                from updater import check, ready

                ready()
                self.root.after(3200, lambda: check(self, quiet=True))
            for key, fn in [("k", self.search), ("n", lambda: self.show_page("service")), ("f", self.focus_filter)]:
                self.root.bind(f"<{k.MOD}-{key}>", lambda e, fn=fn: fn())
        except Exception as exc:
            self.root.destroy()
            if self.testing:
                raise
            messagebox.showerror("Erro ao carregar os dados da empresa", str(exc))
            raise SystemExit(1) from exc

    def sidebar(self):
        side = k.frame(self.root, k.NAV, width=197)
        side.grid(row=0, column=0, rowspan=2, sticky="ns")
        side.pack_propagate(False)
        brand = k.frame(side)
        brand.pack(fill="x", padx=14, pady=(21, 32))
        with Image.open(resource_path("assets/logo.png")) as source:
            mark = source.crop((0, 0, source.height, source.height)).resize((64, 64), Image.Resampling.LANCZOS)
        k.label(
            brand, "  IndutechPro", 16, k.INK, True, image=c.CTkImage(mark, mark, size=(31, 31)), compound="left"
        ).pack(anchor="w")
        k.label(side, "EMPRESA", 10, k.FAINT, True).pack(anchor="w", padx=21, pady=(0, 7))
        for key, (title, _) in NAV.items():
            if key == "archive":
                continue
            name = "plus" if key == "service" else key
            item = k.button(side, " " + title, lambda key=key: self.show_page(key), "quiet", name, anchor="w")
            item.configure(height=41)
            item.pack(fill="x", padx=11, pady=2)
            self.nav[key] = item
        k.label(side, f"IndutechPro    v{VERSION}", 11, k.FAINT).pack(side="bottom", anchor="w", padx=20, pady=(13, 17))
        for title, mark, fn in [
            ("Atualizações", "update", self.update),
            (NAV["archive"][0], "archive", lambda: self.show_page("archive")),
            ("Definições", "settings", lambda: show_settings(self)),
        ]:
            item = k.button(side, " " + title, fn, "quiet", mark, anchor="w")
            item.pack(side="bottom", fill="x", padx=11, pady=1)
            if mark == "archive":
                self.nav[mark] = item

    def header(self):
        bar = k.frame(self.root, k.BG, height=60)
        bar.grid(row=0, column=1, sticky="ew")
        bar.pack_propagate(False)
        k.frame(bar, k.EDGE, height=1).pack(side="bottom", fill="x")
        cmd = "⌘ K" if sys.platform == "darwin" else "Ctrl K"
        search = k.button(
            bar, "  Pesquisar na empresa                 " + cmd, self.search, "normal", "search", 279, anchor="w"
        )
        search.configure(text_color=k.MUTED, fg_color=k.PANEL)
        search.pack(side="left", padx=22)
        self.environment = k.label(bar, "●   Base local", 12, k.GREEN, True)
        self.environment.pack(side="right", padx=22)
        k.label(bar, date.today().strftime("%d / %m / %Y"), 12, k.MUTED).pack(side="right")

    def page(self, key):
        if key not in self.pages:
            self.pages[key] = NAV[key][1](self.container, self)
        return self.pages[key]

    def show_page(self, key, *, refresh=True):
        if self.restoring or not hasattr(self, "db_manager"):
            return
        if not self.close_panel():
            return
        existing = key in self.pages
        target = self.page(key)
        previous = self.current_page_name
        if previous and previous != key:
            self.pages[previous].pack_forget()
        self.current_page_name = key
        target.pack(fill="both", expand=True)
        for name, widget in self.nav.items():
            if previous and name not in (previous, key):
                continue
            active = key == name
            color = k.ORANGE if active else k.MUTED
            widget.configure(
                fg_color="#35251F" if active else "transparent",
                text_color=color,
                image=k.icon("plus" if name == "service" else name, color, 17),
            )
        if refresh and (existing or key in ("clients", "client_list", "stock", "archive")):
            target.refresh_data()
        return target

    def browse(self, key, mode="", payment="", term=""):
        page = self.show_page(key, refresh=False)
        if page:
            page.reset(mode, payment, term)

    def open_result(self, key, row):
        page = self.show_page(key)
        if page:
            page.open_record(row)

    def new_for(self, client):
        page = self.page("service")
        if page.client_name_entry.get() and not messagebox.askyesno(
            "Alterar cliente", "Substituir o cliente do rascunho e conservar os restantes dados?"
        ):
            return
        if not self.show_page("service"):
            return
        page.select_client(client)
        page.problem_summary_entry.focus_set()

    def focus_filter(self):
        if not self.close_panel():
            return
        entry = getattr(self.pages[self.current_page_name], "search_entry", None)
        if entry:
            entry.focus_set()
        else:
            self.search()

    def search(self):
        if not hasattr(self, "db_manager") or self.restoring:
            return
        if not self.close_panel():
            return
        popup = Panel(self, "Pesquisa global", 550)
        field = k.field(popup, "Nome, telefone, referência, equipamento ou #obra")
        field.pack(fill="x", padx=17, pady=15)
        result = Scroll(popup, fg_color=k.PANEL)
        result.pack(fill="both", expand=True, padx=16)
        popup.after_idle(field.focus_set)
        first = []
        generation = 0

        def choose(key, row):
            popup.destroy()
            self.open_result(key, row)

        def search(event=None):
            nonlocal generation
            if event and event.keysym in ("Return", "Escape"):
                return
            generation += 1
            request = generation
            term = field.get().strip()
            first.clear()

            def load():
                return [
                    (key, row)
                    for key in ("clients", "client_list", "stock")
                    for row in read(self.db_manager, Query(key, term, size=3), suggestions=True)[0]
                ]

            def display(items, error):
                if request != generation or not popup.winfo_exists():
                    return
                for item in result.winfo_children():
                    item.destroy()
                if not items:
                    k.label(result, str(error or "Sem resultados"), color=k.MUTED).pack(pady=25)
                for key, row in items or []:
                    text = {
                        "clients": f"#{row['id']}    {row.get('client')}   ·   {row.get('problem_summary')}",
                        "client_list": f"{row.get('name')}   ·   {row.get('phone')}",
                        "stock": f"{row.get('code')}   ·   {row.get('name')}",
                    }[key]
                    fn = lambda key=key, row=row: choose(key, row)
                    first.append(fn)
                    k.button(result, "  " + text[:62], fn, "quiet", key, anchor="w").pack(fill="x", pady=2)

            def run():
                if request == generation:
                    run_db_operation(self.root, load, display)

            popup.after(130, run)

        field.bind("<KeyRelease>", search)
        field.bind("<Return>", lambda e: first[0]() if first else None)
        search()

    def update(self):
        from updater import check

        if self.testing:
            messagebox.showinfo("Demonstração", "Atualizações desativadas neste modo.")
        else:
            check(self)

    def schedule_backup(self):
        if self.backup_timer:
            self.root.after_cancel(self.backup_timer)
        try:
            hours = min(168, max(1, int(self.db_manager.get_setting("backup_hours", "4"))))
        except ValueError:
            hours = 4
        self.next_backup = datetime.now() + timedelta(hours=hours)
        self.backup_timer = self.root.after(hours * 3600000, self.periodic_backup)

    def periodic_backup(self):
        if self.backup_timer:
            self.root.after_cancel(self.backup_timer)
        self.backup_timer = None
        if self.restoring or self.backing_up:
            self.schedule_backup()
            return
        self.backing_up = True

        def done(path, error):
            self.backing_up = False
            self.backup_error = str(error) if error else None
            self.schedule_backup()
            if self.current_page_name == "archive":
                self.pages["archive"].refresh_data()
            if error:
                messagebox.showwarning("Falha na cópia automática", str(error), parent=self.root)

        run_db_operation(self.root, lambda: recovery.scheduled(self.db_manager), done)

    def on_closing(self):
        if self.restoring or getattr(self.pages.get("service"), "saving", False):
            return
        if not self.close_panel():
            return
        if self.backing_up or self.exporting_pdf:
            self.root.after(500, self.on_closing)
            return
        if hasattr(self, "db_manager"):
            if "service" in self.pages and not self.pages["service"].save_draft():
                if not messagebox.askyesno("Rascunho", "Não foi possível guardar o rascunho. Fechar?"):
                    return
            self.backing_up = True
            self.root.withdraw()

            def finish(path, error):
                self.backing_up = False
                if error:
                    self.root.deiconify()
                    self.backup_error = str(error)
                    if not messagebox.askyesno("Falha na cópia", f"{error}\nFechar mesmo assim?", parent=self.root):
                        if self.current_page_name == "archive":
                            self.pages["archive"].refresh_data()
                        return
                self.db_manager.close_connection()
                self.root.destroy()

            run_db_operation(self.root, lambda: recovery.scheduled(self.db_manager), finish)
            return
        self.root.destroy()

    def run(self):
        self.root.mainloop()
