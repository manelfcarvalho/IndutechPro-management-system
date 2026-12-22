"""Executar a interface com armazenamento temporário."""

import os
import gc
import sqlite3
import sys
import threading
import time
import weakref
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch


def main():
    entered = time.time_ns() // 1_000_000
    from database.db_manager import DatabaseManager
    from ui.app import IndutechproApp
    from ui import kit as k

    with (
        TemporaryDirectory() as folder,
        patch("database.db_manager.get_base_path", return_value=str(Path(folder) / "test")),
    ):
        DatabaseManager._instance = None
        db = DatabaseManager()
        from scripts.demo import seed

        seed(db)
        db.set_setting("table_clients", '{"mode":"Entregue","order":"repair_status","hidden":["repair_status"]}')
        db.set_setting("table_stock", '{"mode":"A encomendar"}')
        assert len(db.get_all_repairs()) == 32
        def open_database():
            assert threading.current_thread() is not threading.main_thread()
            return DatabaseManager()

        with patch("ui.app.DatabaseManager", open_database):
            app = IndutechproApp()
        assert app.root.title() == "IndutechPro · Empresa"
        app.testing = True
        failures = []

        def fail(typ, value, tb):
            failures.append(value)
            app.root.after_idle(app.root.destroy)

        app.root.report_callback_exception = fail

        if os.environ.get("INDUTECH_START_MS") and getattr(sys, "frozen", False):
            started = int(os.environ["INDUTECH_START_MS"])

            def record_startup():
                if not getattr(app.pages.get("home"), "dashboard_data", None):
                    app.root.after(10, record_startup)
                    return
                ready = time.time_ns() // 1_000_000
                (Path(os.environ["RUNNER_TEMP"]) / "indutech-startup.txt").write_text(
                    f"Startup (ms) - self-test entry: {entered - started}, demo overview: {ready - started}",
                    encoding="utf-8",
                )

            app.root.after_idle(record_startup)
        cases = iter(
            (size, name)
            for size in ("860x560", "1150x760")
            for name in ("home", "clients", "client_list", "stock", "service", "reports", "archive")
        )
        completed = []
        editors = []
        wheel_after_pages = None

        def capture(size, name, target=None):
            if os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("INDUTECH_VIRTUAL_SCREEN") == "1":
                from PIL import ImageGrab

                out = Path("test_outputs")
                out.mkdir(exist_ok=True)
                root = target or app.root
                x, y = root.winfo_rootx(), root.winfo_rooty()
                ImageGrab.grab(
                    bbox=(x, y, x + root.winfo_width(), y + root.winfo_height()), xdisplay=os.environ["DISPLAY"]
                ).save(out / f"{name}-{size}.png")

        def check_new_component(service, code):
            service.select_tab("Componentes")
            app.root.update_idletasks()
            before = list(service.selected_components)
            description = service.description_text.get("1.0", "end-1c")
            service.search_entry.insert(0, code)
            with (
                patch.object(service, "after", side_effect=lambda delay, fn: fn()),
                patch("ui.pages.service_page.run_db_operation", side_effect=lambda root, task, done: done(task(), None)),
                patch("tkinter.messagebox.askyesno", return_value=True) as ask,
            ):
                service.lookup("stock")
                ask.assert_not_called()
                service.lookup("stock", SimpleNamespace(keysym="Return"))
                ask.assert_called_once()
            form = service.stock_editor
            assert form.entries["code"].get() == code
            # Closing the dialog must also cancel delayed work owned by children.
            unrelated = app.root.after(60000, lambda: None)
            dialog_timer = form.after(60000, lambda: None)
            child_timer = form.entries["qty"].after(60000, lambda: None)
            form.cancel()
            timers = app.root.tk.splitlist(app.root.tk.call("after", "info"))
            assert dialog_timer not in timers and child_timer not in timers
            assert unrelated in timers
            app.root.after_cancel(unrelated)
            assert service.selected_components == before and not db.get_component_by_code(code)
            assert service.search_entry.get() == code
            service.create_component(code)
            form = service.stock_editor
            form.entries["name"].insert(0, "Componente de teste")
            form.entries["margin"].delete(0, "end")
            form.entries["margin"].insert(0, "30")
            form.entries["preco_compra"].delete(0, "end")
            form.entries["preco_compra"].insert(0, "1")
            form._on_cost_release(SimpleNamespace(keysym="1"))
            assert form.entries["price"].get() == "1,30"
            for key, value in (("qty", "3"), ("price", "2")):
                form.entries[key].delete(0, "end")
                form.entries[key].insert(0, value)
            form._on_cost_release()
            form._on_cost_release(SimpleNamespace(keysym="Tab"))
            form.preview(SimpleNamespace(keysym="2"))
            assert form.entries["price"].get() == "2"
            with patch("ui.stock_editor.run_db_operation") as run:
                form.submit()
                form.submit()
                run.assert_called_once()
                _, task, done = run.call_args.args
                done(task(), None)
            item = db.get_component_by_code(code)
            assert item["qty"] == 3 and service.selected_components == before + [(item["id"], 1)]
            assert service.steps.get() == "Componentes" and not service.search_entry.get()
            assert service.description_text.get("1.0", "end-1c") == description

        def confirm_saved():
            if app.pages["service"].saving:
                app.root.after(70, confirm_saved)
                return
            assert len(db.get_all_repairs()) == 33
            assert db.get_component_by_id(1)["qty"] == 1
            assert db.get_repair_by_id(33)["total"] == 37
            assert db.get_component_by_code("NEW-REPAIR")["qty"] == 2
            assert app.current_page_name == "clients"
            assert app.pages["clients"].search_entry.get() == "#33"
            from ui.repair_editor import RepairEditor
            from ui.stock_editor import StockEditor

            def check_editors():
                editor = next(
                    (
                        child
                        for win in app.root.winfo_children()
                        for child in win.winfo_children()
                        if isinstance(child, RepairEditor)
                    ),
                    None,
                )
                if editor is None:
                    app.root.after(70, check_editors)
                    return
                editors.append(weakref.ref(editor.win))
                capture("normal", "editar-reparacao", editor.win)
                assert editor.reserved == {1: 1, db.get_component_by_code("NEW-REPAIR")["id"]: 1}
                assert editor.total_value_label.cget("text") == "45,51 €"
                for field in (editor.electricity_hours_entry, editor.package_weight_entry):
                    field.delete(0, "end")
                assert editor.signature() == editor.initial
                original_hours = editor.hours_entry.get()
                editor.hours_entry.delete(0, "end")
                editor.hours_entry.insert(0, "6,0")
                editor.update_total()
                amounts, costs = editor.values()
                assert costs["hours_worked"] == 6 and costs["electricity_hours"] == costs["package_weight"] == 0
                assert editor.total_value_label.cget("text") == k.money(amounts[-1])
                editor.hours_entry.delete(0, "end")
                editor.hours_entry.insert(0, original_hours)
                editor.description_text.insert("end", " revista")
                check_new_component(editor, "EDIT-REPAIR")
                with patch("tkinter.messagebox.askyesno", return_value=True):
                    editor.submit_repair()
                app.root.after(150, check_job)

            def check_job():
                if not db.get_repair_by_id(33)["description"].endswith("revista"):
                    app.root.after(70, check_job)
                    return
                assert db.get_component_by_id(1)["qty"] == 1
                assert db.get_repair_by_id(33)["total"] == 39
                assert db.get_component_by_code("NEW-REPAIR")["qty"] == 2
                assert db.get_component_by_code("EDIT-REPAIR")["qty"] == 2
                app.picker_deadline = time.monotonic() + 10
                app.pages["stock"].open_component_details(1)
                app.root.after(450, check_stock)

            def check_stock():
                editor = next((win for win in app.root.winfo_children() if isinstance(win, StockEditor)), None)
                if editor is None:
                    app.root.after(70, check_stock)
                    return
                assert "minimum" not in editor.entries
                picker = editor.family_picker
                if not picker.names:
                    assert time.monotonic() < app.picker_deadline, "Family suggestions did not load"
                    app.root.after(70, check_stock)
                    return
                editors.append(weakref.ref(editor))
                capture("normal", "editar-componente", editor)
                family = editor.entries["family"]
                family.delete(0, "end")
                family.insert(0, "p")
                assert picker.listbox.get(0, "end") == ("Passivos", "Proteção")
                assert picker.frame.winfo_manager() == "place"
                picker.move(1)
                picker.move(1)
                picker.accept()
                assert family.get() == "Proteção" and not picker.frame.winfo_manager()
                family.delete(0, "end")
                family.insert(0, "Nova família")
                assert not picker.frame.winfo_manager()
                assert editor.apply_margin.cget("state") == "normal"
                original_cost = editor.entries["preco_compra"].get()
                editor.entries["preco_compra"].delete(0, "end")
                editor.entries["preco_compra"].insert(0, "0")
                editor._on_cost_release(SimpleNamespace(keysym="0"))
                assert editor.apply_margin.cget("state") == "disabled"
                editor.entries["preco_compra"].delete(0, "end")
                editor.entries["preco_compra"].insert(0, original_cost)
                assert editor.entries["price"].get() == "5,00"
                editor.entries["location"].insert(0, "A-12")
                editor.submit()
                app.root.after(150, finish)

            def finish():
                part = db.get_component_by_id(1)
                if part["location"] != "A-12":
                    app.root.after(70, finish)
                    return
                assert (part["price"], part["qty"]) == (5, 1)
                assert part["family"] == "Nova família"
                from ui.settings import show_settings
                from ui.customer import client_history

                app.show_page("client_list")
                client = client_history(app.pages["client_list"], db.get_client_by_id(1))

                def check_menu():
                    import customtkinter as c

                    def descendants(widget):
                        for child in widget.winfo_children():
                            yield child
                            yield from descendants(child)

                    menu = next(w for w in descendants(client) if isinstance(w, c.CTkOptionMenu))
                    normal = menu.cget("fg_color")
                    for surface in (menu._canvas, menu._text_label):
                        surface.event_generate("<Enter>")
                        assert menu.cget("fg_color") == menu.cget("button_color") != normal
                        surface.event_generate("<Leave>")
                        assert menu.cget("fg_color") == menu.cget("button_color") == normal
                    menu._text_label.event_generate("<Enter>")
                    from ui.grid import Grid

                    table = next(w for w in descendants(client) if isinstance(w, Grid))
                    app.root.after(100, lambda: show_tabs(table))

                def show_tabs(table):
                    capture("normal", "cliente", client)
                    row = next(r for r in table.rows if r["id"] == 33)
                    assert row["payment_status"] == "Pendente"
                    with patch("tkinter.messagebox.askyesno", return_value=True):
                        table.quick(row, "payment_status", None)
                    app.root.after(150, lambda: confirm_payment(table))

                def confirm_payment(table):
                    assert app.panel is client and client.winfo_exists()
                    if not any(r["id"] == 33 and r["payment_status"] == "Pago" and r["paid_at"] for r in table.rows):
                        app.root.after(80, lambda: confirm_payment(table))
                        return
                    client.destroy()
                    scroll_before = app.root.bind_all("<MouseWheel>")

                    app.show_page("archive")
                    show_settings(app)
                    win = app.settings_window
                    assert app.panel is win
                    assert app.nav["settings"].cget("text_color") == k.ORANGE
                    assert app.nav["archive"].cget("text_color") == k.MUTED

                    def company():
                        assert set(win.pages) == {"Empresa"}
                        assert win.entries["company_name"].winfo_ismapped()
                        capture("normal", "empresa")
                        win.buttons["Transporte"][0].invoke()

                    def transport():
                        assert win.active == "Transporte"
                        win.add_rule("10", "14,5")
                        win.buttons["Tarifas"][0].invoke()

                    app.root.after(220, company)
                    app.root.after(430, transport)

                    def save_settings():
                        assert win.entries["vat_rate"].winfo_ismapped()
                        capture("normal", "definicoes", win)
                        win.entries["vat_rate"].delete(0, "end")
                        win.entries["vat_rate"].insert(0, "15")
                        win.save()
                        assert app.nav["archive"].cget("text_color") == k.ORANGE
                        assert app.root.bind_all("<MouseWheel>") == scroll_before
                        assert app.pages["service"].vat == 15
                        assert db.get_transport_rules()[-1] == {"max": 10, "price": 14.5}
                        completed.append("editors")
                        check_panels()

                    app.root.after(750, save_settings)

                app.root.after(350, check_menu)

            app.pages["clients"].open_edit_repair_window(33)
            app.root.after(450, check_editors)

        def check_panels():
            page = app.show_page("clients")
            assert page.mode is None and page.payment is not None
            assert page.grid_view.order != "repair_status" and "repair_status" not in page.grid_view.hidden
            page.reset()
            app.root.geometry("1280x800+0+0")

            def record():
                row = next(row for row in page.grid_view.rows if row["id"] == 1)
                page.open_record(row)
                assert page.grid_view.marked == 1
                app.root.after(350, history)

            def history():
                capture("normal", "painel")
                app.close_panel()
                assert page.grid_view.marked is None
                app.root.geometry("1150x760+0+0")
                service = app.show_page("service")
                service.device_imei_entry.insert(0, "exemplo-000")
                service.check_equipment()
                app.root.after(670, equipment)

            def equipment():
                service = app.pages["service"]
                assert "3 reparações" in service.device_button.cget("text")
                service.open_equipment()
                app.root.after(600, finish)

            def finish():
                capture("normal", "equipamento")
                app.close_panel()
                assert app.pages["service"].device_imei_entry.get() == "exemplo-000"
                from ui.workshop import inventory

                stock = app.show_page("stock")
                win = inventory(stock, db.get_component_by_id(1))

                def inventory_check():
                    assert win.table.marked == 1
                    assert "Saldo" in win.movements.get("1.0", "end")
                    capture("normal", "inventario")
                    assert len(win.fields) == 3
                    original = db.get_component_by_id(1)
                    win.fields[0].delete(0, "end")
                    win.fields[0].insert(0, "Gaveta 8")
                    win.save_button.invoke()
                    changed = db.get_component_by_id(1)
                    assert changed["location"] == "Gaveta 8"
                    assert changed["qty"] == original["qty"]
                    app.show_page("clients")
                    gc.collect()
                    assert len(editors) == 2 and not any(ref() is not None for ref in editors)
                    assert app.root.bind_all("<MouseWheel>") == wheel_after_pages
                    check_excel()

                app.root.after(650, inventory_check)

            app.root.after(500, record)

        def check_excel():
            from ui.utils import run_db_operation

            file = Path(folder) / "preview.xlsx"
            previous = db.get_component_by_id(1)["qty"]
            info = patch("tkinter.messagebox.showinfo")

            def exported(ok, error):
                assert ok and not error, error
                stock = app.show_page("stock")
                assert stock.mode.get() == "Todo o stock"
                stock.reset(mode="Esgotado", term="DEMO-01")
                assert stock.all_stock.winfo_manager() == "pack"
                stock.all_stock.invoke()
                assert stock.mode.get() == "Todo o stock" and stock.search_entry.get() == "DEMO-01"
                db.add_stock_quantity(1, 1)
                with patch("tkinter.filedialog.askopenfilename", return_value=str(file)):
                    stock.import_from_excel()
                app.root.after(70, check_preview)

            def check_preview():
                panel = app.panel
                if not hasattr(panel, "submit"):
                    app.root.after(70, check_preview)
                    return
                assert panel.submit.cget("state") == "normal"
                assert db.get_component_by_id(1)["qty"] == previous + 1
                capture("normal", "excel", app.root)
                info.start()
                panel.submit.invoke()
                assert not app.close_panel()
                app.root.after(70, check_import)

            def check_import():
                if app.panel is not None:
                    app.root.after(70, check_import)
                    return
                info.stop()
                assert db.get_component_by_id(1)["qty"] == previous
                app.show_page("clients")
                check_shutdown()

            run_db_operation(app.root, lambda: db.export_master_database(file), exported)

        def check_shutdown():
            from ui.utils import run_db_operation

            gate = threading.Event()

            def save():
                assert gate.wait(5)
                return db.set_setting("shutdown_test", "complete")

            def done(ok, error):
                assert threading.current_thread() is threading.main_thread()
                assert ok and not error
                completed.append("saved")

            run_db_operation(app.root, save, done)
            app.on_closing()
            retry = app.close_timer
            app.on_closing()
            assert retry and retry == app.close_timer and not app.closing
            app.root.after(100, gate.set)

        def check_draft(service):
            assert "Custos" not in service.forms
            before = service.values()
            assert service.save_draft() and not db.get_setting("draft")
            service.client_name_entry.insert(0, "Rascunho sem custos")
            assert service.save_draft()
            service.clear(confirm=False)
            service.restore_draft()
            assert service.client_name_entry.get() == "Rascunho sem custos"
            service.client_name_entry.delete(0, "end")
            service.select_tab("Custos")
            assert service.values() == before
            service.hours_entry.delete(0, "end")
            service.hours_entry.insert(0, "2")
            with patch.object(db, "set_setting", return_value=False):
                assert not service.save_draft()
            assert service.save_draft()
            with patch.object(db, "get_setting") as fetch, patch.object(db, "set_setting") as write:
                assert service.save_draft()
                fetch.assert_not_called()
                write.assert_not_called()
            service.hours_entry.delete(0, "end")
            service.restore_draft()
            assert service.hours_entry.get() == "2"
            db.set_setting("draft", "{")
            with patch("tkinter.messagebox.showwarning") as warn:
                service.restore_draft()
                warn.assert_called_once()
            assert not service.save_draft() and db.get_setting("draft") == "{"
            with patch("tkinter.messagebox.askyesno", return_value=True):
                service.clear()
            assert service.hours_entry.get() == "1" and not db.get_setting("draft")

        def check_suggestion_refresh(service):
            with (
                patch.object(service, "after", side_effect=lambda delay, fn: fn()) as schedule,
                patch("ui.pages.service_page.run_db_operation", side_effect=lambda root, task, done: done(task(), None)),
            ):
                service.lookup("stock")
                assert schedule.call_args.args[0] == 0
                first = service.results.winfo_children()
                assert first
                service.lookup("stock")
                assert service.results.winfo_children() == first
                part = service.stock_suggestions[0]
                db.add_stock_quantity(part["id"], 1)
                service.lookup("stock")
                assert service.results.winfo_children() != first
                assert service.components_cache[part["id"]]["qty"] == part["qty"] + 1
                db.update_component_qty(part["id"], part["qty"])

        def check_late_lookup(service):
            service.search_entry.insert(0, "DEMO-01")
            with (
                patch.object(service, "after", side_effect=lambda delay, fn: fn()),
                patch("ui.pages.service_page.run_db_operation") as run,
            ):
                service.lookup("stock", SimpleNamespace(keysym="Return"))
                _, task, display = run.call_args.args
                result = task()
            with patch("tkinter.messagebox.askyesno", return_value=True):
                service.clear()
            display(result, None)
            assert not service.selected_components and not service.components_cache

        def check_stock_entry(service):
            from ui.theme import create_action_button

            part = db.get_component_by_id(6)
            with (
                patch("ui.service_dialogs.create_action_button", wraps=create_action_button) as buttons,
                patch("ui.service_dialogs.run_db_operation") as run,
            ):
                service.open_quick_stock_entry(part)
                save = buttons.call_args_list[0].args[2]
                save()
                save()
                run.assert_called_once()
                _, task, done = run.call_args.args
                done(task(), None)
            assert db.get_component_by_id(6)["qty"] == part["qty"] + 1

        def check_duplicate_submissions():
            import customtkinter as ctk
            from ui.theme import create_action_button

            stock = app.pages["stock"]
            part = db.get_component_by_id(5)
            with (
                patch("ui.pages.stock_page.create_action_button", wraps=create_action_button) as buttons,
                patch("ui.pages.stock_page.run_db_operation") as run,
                patch("tkinter.messagebox.showinfo"),
            ):
                stock.open_fast_restock_dialog(part)
                _, query, display = run.call_args.args
                display(query(), None)
                run.reset_mock()
                save = buttons.call_args_list[0].kwargs["command"]

                def fields(widget):
                    for child in widget.winfo_children():
                        if isinstance(child, ctk.CTkEntry):
                            yield child
                        else:
                            yield from fields(child)

                search, qty = fields(buttons.call_args_list[0].args[0].winfo_toplevel())
                qty.insert(0, "2")
                original_term = search.get()
                search.insert("end", "X")
                with patch("tkinter.messagebox.showwarning") as warn:
                    save()
                    warn.assert_called_once()
                run.assert_not_called()
                search.delete(0, "end")
                search.insert(0, original_term)
                save()
                run.assert_called_once()
                with patch("tkinter.messagebox.showerror") as error:
                    run.call_args.args[2](None, OSError("Teste"))
                    error.assert_called_once()
                run.reset_mock()
                save()
                save()
                run.assert_called_once()
                _, task, done = run.call_args.args
                done(task(), None)
                assert db.get_component_by_id(5)["qty"] == part["qty"] + 2
            with (
                patch("ui.pages.client_list_page.create_action_button", wraps=create_action_button) as buttons,
                patch("ui.pages.client_list_page.run_db_operation") as run,
                patch("tkinter.messagebox.showinfo"),
            ):
                app.pages["client_list"].open_client_dialog(db.get_client_by_id(1))
                save = buttons.call_args_list[0].kwargs["command"]
                save()
                save()
                run.assert_called_once()
                _, task, done = run.call_args.args
                done(task(), None)

        def check_interaction(page, name):
            from ui.interaction import HAND

            if name == "client_list":
                grid = page.grid_view
                assert str(page.previous._text_label.cget("cursor")) == "arrow"
                assert str(page.next._text_label.cget("cursor")) == HAND
                assert str(grid.head.cget("cursor")) == HAND
                grid.body.event_generate("<Motion>", x=10, y=8)
                assert str(grid.body.cget("cursor")) == HAND
                grid.body.event_generate("<MouseWheel>", delta=-1 if sys.platform == "darwin" else -120, x=10, y=8)
                assert grid.body.canvasy(0) > 0
                grid.body.yview_moveto(0)
                if app.root._touchpad_enabled:
                    grid.body.event_generate("<TouchpadScroll>", delta=0xFFFF, x=10, y=8)
                    assert grid.body.canvasy(0) == 1
                    grid.body.event_generate("<TouchpadScroll>", delta=2 << 16, x=10, y=8)
                    assert grid.body.canvasy(0) == 1
                    grid.body.event_generate("<TouchpadScroll>", delta=1, x=10, y=8)
                    assert grid.body.canvasy(0) == 0
            elif name == "service" and app.root._touchpad_enabled:
                assert str(page.steps._buttons_dict["Componentes"]._text_label.cget("cursor")) == HAND
                canvas = page.forms["Identificação"]._parent_canvas
                field = page.client_search_entry._entry
                assert str(field.cget("cursor")) != HAND
                field.event_generate("<TouchpadScroll>", delta=0xFFF0)
                assert canvas.canvasy(0) == 16
                field.event_generate("<TouchpadScroll>", delta=16)
                assert canvas.canvasy(0) == 0

        def wait_for_backups(page, attempts=60):
            # The history refresh runs asynchronously while the archive is visible.
            kinds = {row[1] for row in page.records}
            if app.backing_up or kinds != {"Automática", "Secundária"}:
                assert attempts, (kinds, app.backup_error, page.status.cget("text"))
                app.root.after(100, lambda: wait_for_backups(page, attempts - 1))
                return
            advance()

        def advance():
            nonlocal wheel_after_pages
            case = next(cases, None)
            if case is None:
                assert app.pages["home"].dashboard_data
                service = app.pages["service"]
                wheel_after_pages = app.root.bind_all("<MouseWheel>")
                check_draft(service)
                check_suggestion_refresh(service)
                check_late_lookup(service)
                check_stock_entry(service)
                check_duplicate_submissions()
                service.client_name_entry.insert(0, "Rascunho")
                assert service.save_draft()
                service.client_name_entry.delete(0, "end")
                service.restore_draft()
                assert service.client_name_entry.get() == "Rascunho"
                from ui.workshop import client_history, inventory, job

                inventory(app.pages["stock"])
                client_history(app.pages["client_list"], db.get_client_by_id(1))
                details = job(app.pages["clients"], db.get_repair_by_id(1))
                details.invoice.insert(0, "FT 2026/0001-A")
                app.root.update_idletasks()
                capture("normal", "associar-fatura", details)
                details.save_button.invoke()
                details = job(app.pages["clients"], db.get_repair_by_id(1))
                assert details.invoice.get() == "FT 2026/0001-A"
                app.root.update_idletasks()
                app.show_page("service")
                service.select_client(db.get_client_by_id(1))
                service.problem_summary_entry.insert(0, "Equipamento")
                service.description_text.insert("1.0", "Demonstração")
                service.select_tab("Componentes")
                part = db.get_component_by_id(1)
                service.components_cache[1] = part
                service.adjust(part, 1)
                widget = service.component_rows[1][0]
                service.adjust(part, 1)
                service.adjust(part, -1)
                assert service.component_rows[1][0] is widget
                check_new_component(service, "NEW-REPAIR")
                service.select_tab("Custos")
                assert service.values()[0][-1] == 45.51
                with patch("tkinter.messagebox.askyesno", return_value=True):
                    service.submit_repair()
                app.root.after(150, confirm_saved)
                return
            size, name = case
            app.root.geometry(size)
            page = app.show_page(name)
            if name == "service":
                page.select_tab("Componentes")
                app.root.after(340, lambda: capture(size, "componentes"))
                app.root.after(385, lambda: page.select_tab("Identificação"))
            if name == "archive":
                if size == "860x560":
                    page.pick()
                else:
                    assert {row[1] for row in page.records} == {"Automática", "Secundária"}
                    assert page.fields["backup_hours"].get() == "4"
            if size == "860x560" and name in ("client_list", "service"):
                app.root.after(490, lambda: check_interaction(page, name))
            completed.append(name)
            app.root.after(420, lambda: capture(size, name))
            if name == "archive" and size == "860x560":
                app.root.after(530, lambda: wait_for_backups(page))
            else:
                app.root.after(530, advance)

        app.root.after(900, advance)
        app.root.after(45000, app.root.destroy)
        try:
            with (
                patch(
                    "tkinter.messagebox.showwarning",
                    side_effect=lambda *a, **kw: fail(None, RuntimeError(str(a)), None),
                ),
                patch(
                    "tkinter.messagebox.showerror", side_effect=lambda *a, **kw: fail(None, RuntimeError(str(a)), None)
                ),
            ):
                app.run()
        finally:
            db.close_connection()
        if failures:
            raise failures[0]
        assert app.root.tasks.closed and completed[-1] == "saved"
        from contextlib import closing

        with closing(sqlite3.connect(Path(db.last_backup).as_uri() + "?mode=ro", uri=True)) as backup:
            assert backup.execute("SELECT value FROM settings WHERE key='shutdown_test'").fetchone() == ("complete",)
        if len(completed) != 16 or app.current_page_name != "clients":
            raise RuntimeError("Navegação incompleta")


if __name__ == "__main__":
    main()
