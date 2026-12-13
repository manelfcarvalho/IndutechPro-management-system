"""Executar a interface com armazenamento temporário."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def main():
    from database.db_manager import DatabaseManager
    from ui.app import IndutechproApp

    with (
        TemporaryDirectory() as folder,
        patch("database.db_manager.get_base_path", return_value=str(Path(folder) / "test")),
    ):
        DatabaseManager._instance = None
        db = DatabaseManager()
        from scripts.demo import seed

        seed(db)
        assert len(db.get_all_repairs()) == 32
        app = IndutechproApp()
        app.testing = True
        failures = []

        def fail(typ, value, tb):
            failures.append(value)
            app.root.after_idle(app.root.destroy)

        app.root.report_callback_exception = fail
        cases = iter(
            (size, name)
            for size in ("860x560", "1150x760")
            for name in ("home", "clients", "client_list", "stock", "service", "reports")
        )
        completed = []

        def capture(size, name):
            if os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("INDUTECH_VIRTUAL_SCREEN") == "1":
                from PIL import ImageGrab

                out = Path("test_outputs")
                out.mkdir(exist_ok=True)
                root = app.root
                x, y = root.winfo_rootx(), root.winfo_rooty()
                ImageGrab.grab(
                    bbox=(x, y, x + root.winfo_width(), y + root.winfo_height()), xdisplay=os.environ["DISPLAY"]
                ).save(out / f"{name}-{size}.png")

        def confirm_saved():
            if app.pages["service"].saving:
                app.root.after(70, confirm_saved)
                return
            assert len(db.get_all_repairs()) == 33
            assert db.get_component_by_id(1)["qty"] == 1
            assert db.get_repair_by_id(33)["total"] == 35
            assert app.current_page_name == "clients"
            assert app.pages["clients"].search_entry.get() == "#33"
            app.root.destroy()

        def advance():
            case = next(cases, None)
            if case is None:
                assert app.pages["home"].dashboard_data
                service = app.pages["service"]
                service.client_name_entry.insert(0, "Rascunho")
                assert service.save_draft()
                service.client_name_entry.delete(0, "end")
                service.restore_draft()
                assert service.client_name_entry.get() == "Rascunho"
                from ui.workshop import client_history, inventory, job

                inventory(app.pages["stock"])
                client_history(app.pages["client_list"], db.get_client_by_id(1))
                job(app.pages["clients"], db.get_repair_by_id(1))
                app.root.update_idletasks()
                app.show_page("service")
                service.select_client(db.get_client_by_id(1))
                service.problem_summary_entry.insert(0, "Equipamento")
                service.description_text.insert("1.0", "Demonstração")
                service.select_tab("Peças")
                part = db.get_component_by_id(1)
                service.components_cache[1] = part
                service.adjust(part, 1)
                service.select_tab("Custos")
                assert service.values()[0][-1] == 43.05
                with patch("tkinter.messagebox.askyesno", return_value=True):
                    service.submit_repair()
                app.root.after(150, confirm_saved)
                return
            size, name = case
            app.root.geometry(size)
            app.show_page(name)
            completed.append(name)
            app.root.after(420, lambda: capture(size, name))
            app.root.after(530, advance)

        app.root.after(900, advance)
        app.root.after(45000, app.root.destroy)
        try:
            with patch(
                "tkinter.messagebox.showerror", side_effect=lambda *a, **kw: fail(None, RuntimeError(str(a)), None)
            ):
                app.run()
        finally:
            db.close_connection()
        if failures:
            raise failures[0]
        if len(completed) != 12 or app.current_page_name != "clients":
            raise RuntimeError("Navegação incompleta")


if __name__ == "__main__":
    main()
