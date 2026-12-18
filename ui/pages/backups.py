"""Manage local snapshots and a user-selected second folder."""

import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox

from database import preferences, recovery
from ui import kit as k
from ui.panel import Scroll
from ui.utils import run_db_operation, run_db_operation_with_loading


def stamp(ts):
    return datetime.fromtimestamp(ts).strftime("%d/%m/%Y · %H:%M")


def size(n):
    return f"{n / 1048576:.2f} MiB".replace(".", ",")


class Backups(Scroll):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color=k.BG, corner_radius=0, scrollbar_button_color=k.EDGE)
        self.app, self.db = app, app.db_manager
        self.records = []
        self.generation = self.index = 0
        self.folder = None
        header = k.frame(self)
        header.pack(fill="x", pady=(0, 12))
        k.label(header, "Cópias de segurança", 25, k.INK, True).pack(side="left")
        k.button(header, "Cópia com anexos", self.full, "main", "plus").pack(side="right")
        k.button(header, "Exportar Excel", self.export_master_excel, "quiet").pack(side="right", padx=6)
        self.status = k.label(self, "A consultar as pastas…", 13, k.MUTED, True, wraplength=550, justify="left")
        self.status.pack(anchor="w", pady=(0, 12))
        cards = k.frame(self)
        cards.pack(fill="x")
        self.metrics = []
        for i, title in enumerate(("Última local", "Próxima automática", "Bases locais · sem anexos")):
            cards.grid_columnconfigure(i, weight=1, uniform="stats")
            card = k.card(cards)
            card.grid(row=0, column=i, sticky="ew", padx=(0, 8 if i < 2 else 0))
            k.label(card, title, 12, k.MUTED).pack(anchor="w", padx=13, pady=(11, 3))
            field = k.label(card, "—", 15, k.INK, True)
            field.pack(anchor="w", padx=13, pady=(0, 12))
            self.metrics.append(field)
        box = k.card(self)
        box.pack(fill="x", pady=12)
        top = k.frame(box)
        top.pack(fill="x", padx=14, pady=(10, 0))
        k.label(top, "Segunda localização", 16, k.INK, True).pack(side="left")
        self.choose = k.button(top, "Escolher pasta", self.pick)
        self.choose.pack(side="right")
        self.remove = k.button(top, "Desativar", self.disable, "quiet")
        self.location = k.label(box, "", 13, k.MUTED, wraplength=530, justify="left")
        self.location.pack(anchor="w", padx=14, pady=(3, 12))
        tools = k.frame(self)
        tools.pack(fill="x")
        k.label(tools, "Histórico", 18, k.INK, True).pack(side="left")
        k.button(tools, "Atualizar", self.refresh_data, "quiet").pack(side="right")
        k.button(tools, "Abrir pasta local", self.open_folder).pack(side="right", padx=5)
        k.button(tools, "Restaurar ficheiro…", self.restore_backup).pack(side="right")
        self.table = k.card(self)
        self.table.pack(fill="x", pady=(6, 4))
        self.pager = k.frame(self)
        self.pager.pack(fill="x")
        self.range = k.label(self.pager, "", 12, k.MUTED)
        self.range.pack(side="left")
        self.next = k.button(self.pager, "Seguinte", lambda: self.draw(self.index + 6), "quiet")
        self.prev = k.button(self.pager, "Anterior", lambda: self.draw(self.index - 6), "quiet")
        k.label(
            self,
            "O restauro substitui a base de dados. Reponha os anexos separadamente com a aplicação fechada.",
            12,
            k.MUTED,
            wraplength=550,
            justify="left",
        ).pack(anchor="w", pady=(4, 13))
        config = k.card(self)
        config.pack(fill="x", pady=(0, 12))
        k.label(config, "Cópias automáticas", 17, k.INK, True).pack(anchor="w", padx=15, pady=(14, 4))
        k.label(
            config,
            "Só a base de dados, também ao fechar. Os limites aplicam-se a cada pasta. A cópia mais recente fica sempre guardada.",
            13,
            k.MUTED,
            wraplength=530,
            justify="left",
        ).pack(anchor="w", padx=15)
        form = k.frame(config)
        form.pack(fill="x", padx=12, pady=10)
        values = preferences.read(self.db, preferences.BACKUPS)
        self.fields = {}
        for i, (key, title) in enumerate(
            zip(preferences.BACKUPS, ("Intervalo · horas", "Máximo de cópias", "Limite · MiB"))
        ):
            form.grid_columnconfigure(i, weight=1, uniform="options")
            k.label(form, title, 12, k.MUTED).grid(row=0, column=i, sticky="w", padx=4)
            self.fields[key] = entry = k.field(form, width=90)
            entry.grid(row=1, column=i, sticky="ew", padx=4, pady=4)
            entry.insert(0, values[key])
        actions = k.frame(config)
        actions.pack(fill="x", padx=15, pady=(0, 14))
        k.button(actions, "Guardar limites", self.save, "main", "check").pack(side="right")
        k.button(actions, "Criar automática agora", self.now).pack(side="left")

    def refresh_data(self):
        self.generation += 1
        token = self.generation

        def display(data, error):
            if token != self.generation:
                return
            if error:
                self.status.configure(text=str(error), text_color=k.RED)
                return
            previous = self.records
            self.records, self.folder, problem = data
            local = [r for r in self.records if r[1] != "Secundária"]
            external = [r for r in self.records if r[1] == "Secundária"]
            last = next((r for r in local if r[1] == "Automática"), None)
            warning = self.app.backup_error or problem
            if not warning and self.folder and (not last or not external or last[3].name != external[0][3].name):
                warning = "Segunda localização sem a última cópia automática."
            if not warning and not local:
                warning = "Ainda sem cópias locais. Crie a primeira cópia com anexos."
            if not warning and not self.folder:
                warning = "Só existem cópias locais. Escolha um segundo destino para proteger a base."
            self.status.configure(
                text="●   " + (warning or "Última cópia automática disponível nas duas pastas"),
                text_color=k.GOLD if warning else k.GREEN,
            )
            self.metrics[0].configure(text=stamp(local[0][0]) if local else "Sem cópias")
            self.metrics[1].configure(text=self.app.next_backup.strftime("%d/%m/%Y · %H:%M"))
            self.metrics[2].configure(text=f"{len(local)}  ·  {size(sum(r[2] for r in local))}")
            self.remove.pack_forget()
            if self.folder or problem:
                self.remove.pack(side="right", padx=5)
            if self.folder:
                dest = "Pasta temporária de demonstração" if self.app.testing else str(self.folder)
                count = "1 cópia" if len(external) == 1 else f"{len(external)} cópias"
                summary = f"{count}  ·  {size(sum(r[2] for r in external))}"
                text = f"{dest}\n{summary}"
            elif self.app.testing:
                text = "Experimente com uma segunda pasta temporária. Ambas são apagadas ao fechar."
            else:
                text = (
                    "Escolha uma pasta privada num disco externo ou no OneDrive. Confirme a sincronização no OneDrive."
                )
            self.location.configure(text=text)
            self.choose.configure(
                text=("Simular pasta" if self.app.testing else "Escolher pasta")
                if not self.folder
                else ("Nova simulação" if self.app.testing else "Alterar pasta")
            )
            if self.records != previous or not self.table.winfo_children():
                self.draw(0)

        run_db_operation(self.app.root, lambda: recovery.history(self.db), display)

    def draw(self, index):
        self.index = index
        for child in self.table.winfo_children():
            child.destroy()
        if not self.records:
            k.label(self.table, "As cópias vão aparecer aqui.", 13, k.MUTED).pack(pady=18)
        for ts, kind, n, path in self.records[index : index + 6]:
            row = k.frame(self.table)
            row.pack(fill="x", padx=12, pady=4)
            k.label(row, datetime.fromtimestamp(ts).strftime("%d/%m/%Y · %H:%M:%S"), 13, width=180).pack(side="left")
            k.label(row, kind, 13, k.GREEN if kind == "Secundária" else k.INK, True, width=100).pack(side="left")
            k.label(row, size(n), 12, k.MUTED).pack(side="left")
            k.button(row, "Restaurar", lambda p=path: self.restore_backup(p), "quiet").pack(side="right")
            k.button(row, "Pasta", lambda p=path: self.open_folder(p.parent), "quiet").pack(side="right")
        self.range.configure(
            text=f"{index + 1}–{min(index + 6, len(self.records))} de {len(self.records)}" if self.records else ""
        )
        self.prev.pack_forget()
        self.next.pack_forget()
        if index + 6 < len(self.records):
            self.next.pack(side="right")
        if index:
            self.prev.pack(side="right")

    def open_folder(self, folder=None):
        def launch():
            path = folder or recovery.backup_folder(self.db)
            if not folder:
                path.mkdir(exist_ok=True)
            if not path.is_dir():
                raise OSError("Pasta indisponível.")
            if os.name == "nt":
                os.startfile(path)
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])

        run_db_operation(self.app.root, launch, lambda _, err: messagebox.showerror("Pasta", str(err)) if err else None)

    def busy(self):
        if self.app.backing_up or self.app.restoring:
            messagebox.showinfo("Operação em curso", "Aguarde a conclusão da operação.")
            return True
        return False

    def now(self):
        if not self.busy():
            self.status.configure(text="A criar cópia…", text_color=k.MUTED)
            self.generation += 1
            self.app.periodic_backup()

    def save(self):
        if self.busy():
            return
        try:
            preferences.save_backups(self.db, {key: field.get() for key, field in self.fields.items()})
        except Exception as error:
            return messagebox.showwarning("Verificar limites", str(error))
        self.app.schedule_backup()
        self.refresh_data()
        messagebox.showinfo("Limites guardados", "Os novos limites aplicam-se a partir da próxima cópia automática.")

    def task(self, operation, done):
        if self.busy():
            return
        self.generation += 1
        self.app.backing_up = True
        self.status.configure(text="A guardar…", text_color=k.MUTED)

        def finish(result, error):
            self.app.backing_up = False
            if error:
                messagebox.showerror("Não foi possível guardar", str(error))
            else:
                done(result)
            if not self.app.backing_up:
                self.refresh_data()

        run_db_operation(self.app.root, operation, finish)

    def full(self):
        self.task(
            lambda: recovery.backup(self.db, full=True),
            lambda path: messagebox.showinfo(
                "Cópia local com anexos", f"Guarde a pasta completa noutro disco.\n\n{path.parent}"
            ),
        )

    def pick(self):
        if self.busy():
            return
        if self.app.testing:
            parent = recovery.backup_folder(self.db).parent / "simulacao"
            parent.mkdir(exist_ok=True)
        else:
            parent = filedialog.askdirectory(title="Escolher segunda localização", mustexist=True)
            if not parent or not messagebox.askyesno(
                "Confirmar segunda localização",
                f"Guardar agora e nas próximas cópias automáticas uma cópia da base sem anexos numa nova subpasta de\n\n{parent}\n\nA base contém dados de clientes sem encriptação. Use uma pasta privada. A sincronização depende do fornecedor. Continuar?",
                default="no",
            ):
                return
        self.task(lambda: recovery.configure_destination(self.db, parent), lambda _: self.now())

    def disable(self):
        if messagebox.askyesno(
            "Desativar segunda localização", "Parar os envios para esta pasta? As cópias existentes serão preservadas."
        ):
            self.task(
                lambda: recovery.configure_destination(self.db, None), lambda _: setattr(self.app, "backup_error", None)
            )

    def restore_backup(self, path=None):
        if self.busy():
            return
        if self.app.testing:
            return messagebox.showinfo("Demonstração", "Restauro desativado na demonstração.")
        if path is None:
            path = filedialog.askopenfilename(
                initialdir=recovery.backup_folder(self.db),
                title="Restaurar base de dados",
                filetypes=[("SQLite", "*.db")],
            )
        if not path or self.busy():
            return
        self.app.restoring = True

        def checked(counts, error):
            if error:
                self.app.restoring = False
                return messagebox.showerror("Cópia inválida", str(error))
            components = "1 componente" if counts[2] == 1 else f"{counts[2]} componentes"
            prompt = f"{path}\n\n{counts[0]} clientes · {counts[1]} reparações · {components}\n\nA base atual será substituída após uma cópia de segurança. Alterações posteriores deixam de aparecer. Os anexos são repostos separadamente. Restaurar e reiniciar?"
            if not messagebox.askyesno("Confirmar restauro", prompt, default="no"):
                self.app.restoring = False
                return
            run_db_operation_with_loading(
                self.app.root,
                self.app.root,
                lambda: recovery.restore(self.db, path, counts),
                finish,
                "A restaurar a base…",
                show_after_ms=0,
            )

        def finish(_, error):
            if error:
                self.app.restoring = False
                return messagebox.showerror("Falha no restauro", str(error))
            messagebox.showinfo("Restauro concluído", "A aplicação vai reiniciar.")
            self.db.close_connection()
            self.app.root.destroy()
            cmd = [sys.executable]
            if not getattr(sys, "frozen", False):
                cmd.append(str(Path(__file__).resolve().parents[2] / "main.py"))
            subprocess.Popen(cmd, env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"))

        run_db_operation_with_loading(
            self.app.root,
            self.app.root,
            lambda: recovery.inspect_backup(path),
            checked,
            "A verificar a cópia…",
            show_after_ms=0,
        )

    def export_master_excel(self):
        """Exporta a base de dados completa para um ficheiro Excel Master."""
        try:
            filename = filedialog.asksaveasfilename(
                defaultextension=".xlsx",
                filetypes=[("Excel files", "*.xlsx"), ("All files", "*.*")],
                initialfile="Indutechpro.xlsx",
                title="Exportar Excel (.xlsx)",
            )

            if not filename:
                return

            if os.path.exists(filename):
                try:
                    test_file = open(filename, "a")
                    test_file.close()
                except (IOError, PermissionError, OSError):
                    messagebox.showerror(
                        "Erro",
                        "O ficheiro está aberto ou sem permissões de escrita.\n\n"
                        "Feche o ficheiro Excel se estiver aberto e tente novamente.",
                    )
                    return

            def db_operation():
                return self.app.db_manager.export_master_database(filename)

            def callback(success, error):
                if error:
                    messagebox.showerror("Erro", f"Erro ao exportar Excel:\n\n{str(error)}")
                    return

                if success:
                    messagebox.showinfo(
                        "Operação concluída",
                        f"Excel exportado com sucesso.\n\n"
                        f"Ficheiro: {os.path.basename(filename)}\n"
                        f"Localização: {os.path.dirname(filename)}\n\n"
                        "O ficheiro contém 3 folhas:\n"
                        "- Clientes\n"
                        "- Stock\n"
                        "- Reparações",
                    )

                    try:
                        if os.name == "nt":
                            os.startfile(filename)
                        elif os.name == "posix":
                            import subprocess

                            subprocess.call(["open", filename])
                    except Exception:
                        pass
                else:
                    messagebox.showerror("Erro", "Falha ao exportar Excel.")

            run_db_operation(self.app.root, db_operation, callback)

        except Exception as e:
            messagebox.showerror("Erro", f"Erro ao exportar Excel: {str(e)}")
