"""Executar a interface com armazenamento temporário."""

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
            for name in ("home", "clients", "client_list", "stock", "service")
        )
        completed = []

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
                app.root.destroy()
                return
            size, name = case
            app.root.geometry(size)
            app.show_page(name)
            completed.append(name)
            app.root.after(450, advance)

        app.root.after(900, advance)
        app.root.after(45000, app.root.destroy)
        try:
            app.run()
        finally:
            db.close_connection()
        if failures:
            raise failures[0]
        if len(completed) != 10:
            raise RuntimeError("Navegação incompleta")


if __name__ == "__main__":
    main()
