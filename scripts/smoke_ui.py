"""Executar a interface com armazenamento temporário."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def main():
    from ui.app import IndutechproApp
    from database.db_manager import DatabaseManager
    with TemporaryDirectory() as folder, patch("database.db_manager.get_base_path", return_value=str(Path(folder)/"test")):
        DatabaseManager._instance = None
        db = DatabaseManager()
        db.add_component("A1", "Peça", 10, 4)
        db.add_repair_with_stock_update("Teste", "000", "", "", "Teste", "1:1", 10, [(1, 1)], hours_worked=0)
        app = IndutechproApp()
        app.testing = True
        failures = []
        app.root.report_callback_exception = lambda typ, value, tb: failures.append(value)
        cases = iter((size, name) for size in ("860x560", "1150x760")
                     for name in ("home", "clients", "client_list", "stock", "service"))
        completed = []

        def advance():
            case = next(cases, None)
            if case is None:
                app.root.destroy()
                return
            size, name = case
            app.root.geometry(size)
            app.show_page(name)
            completed.append(name)
            app.root.after(450, advance)

        app.root.after(900, advance)
        app.root.after(20000, app.root.destroy)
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
