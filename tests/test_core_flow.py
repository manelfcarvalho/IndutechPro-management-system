import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from pypdf import PdfReader

from database.db_manager import DatabaseManager
from ui.pages.clients_page import ClientsPage
from ui.pdf_exporter import export_saved_job


class CoreFlow(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        DatabaseManager._instance = None
        self.db = DatabaseManager(str(self.root / "database" / "demo.db"))
        self.addCleanup(setattr, DatabaseManager, "_instance", None)
        self.addCleanup(self.db.close_connection)
        self.db.add_component("RL,24", "Relé", 10, 10)
        self.rid = self.db.add_repair_with_stock_update(
            "Empresa Exemplo",
            "000000000",
            "",
            "",
            "Falha na alimentação",
            "1:1",
            40,
            [(1, 1)],
            problem_summary="Placa de controlo",
        )
        self.selected = self.db.get_repair_by_id(self.rid)
        self.path = self.root / "folha.pdf"

    def sheet(self):
        export_saved_job(self.db, self.selected, self.path)
        return PdfReader(self.path).pages[0].extract_text()

    def test_invoice_reference_in_reprints_is_optional_and_independent_of_payment(self):
        from database.equipment import save_details

        self.assertNotIn("FATURA", self.sheet())
        ref = "FT 2026/00012-A & <B>"
        save_details(self.db, self.selected, "Uso interno", None, None, "  " + ref + " ")
        text = self.sheet()
        for value in ("FATURA", ref, "Pendente", "49.20"):
            self.assertIn(value, text)
        self.assertNotIn("Uso interno", text)
        self.assertTrue(self.db.update_repair_payment_status(self.rid, "Pago"))
        self.assertIn(ref, self.sheet())
        current = self.db.get_repair_by_id(self.rid)
        self.assertEqual(current["invoice_ref"], ref)
        save_details(self.db, current, "Uso interno", None, None, "000017")
        self.assertIn("000017", self.sheet())
        with self.assertRaises(ValueError):
            save_details(self.db, current, "Uso interno", None, None, "antiga")
        save_details(self.db, self.db.get_repair_by_id(self.rid), "Uso interno", None, None, " ")
        self.assertNotIn("FATURA", self.sheet())
        self.assertIn("Pago", self.sheet())

    def test_reprint(self):
        self.assertIn("Pendente", self.sheet())
        with self.db.get_connection() as conn, conn:
            conn.execute("UPDATE components SET price=500")
        self.db.set_setting("vat_rate", "15")
        self.assertTrue(self.db.update_repair_payment_status(self.rid, "Pago", expected=self.selected))
        paid = self.sheet()
        for value in ("Pago em", "000000000", "49.20", "Relé"):
            self.assertIn(value, paid)
        self.assertNotIn("Pendente", paid)
        self.assertFalse(self.db.update_repair_payment_status(self.rid, "Pago", expected=self.selected))
        self.assertTrue(self.db.update_repair_payment_status(self.rid, "Pendente"))
        pending = self.sheet()
        self.assertIn("Pendente", pending)
        self.assertNotIn("Pago em", pending)

    def test_print_action(self):
        app = SimpleNamespace(root=None, db_manager=self.db, exporting_pdf=False)
        page = SimpleNamespace(app=app, _build_default_invoice_filename=ClientsPage._build_default_invoice_filename)
        viewer = "os.startfile" if os.name == "nt" else "subprocess.Popen"

        def run(root, parent, task, done, **kwargs):
            done(task(), None)

        with (
            patch("ui.pages.clients_page.run_db_operation_with_loading", run),
            patch("tkinter.filedialog.asksaveasfilename", return_value=str(self.path)),
            patch(viewer) as launch,
        ):
            ClientsPage.generate_pdf(page, self.selected)
            launch.assert_called_once()
            self.assertIn(str(self.path), launch.call_args.args[0])
            self.assertFalse(app.exporting_pdf)
            self.assertTrue(self.path.is_file())

    def test_failed_or_deleted_job_preserves_previous_file(self):
        self.path.write_bytes(b"original")
        with patch("ui.pdf_exporter.generate_repair_pdf", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.sheet()
        self.assertEqual(self.path.read_bytes(), b"original")
        self.assertTrue(self.db.delete_repair(self.rid, expected=self.selected))
        self.assertFalse(self.db.delete_repair(self.rid))
        self.assertEqual(self.db.get_component_by_id(1)["qty"], 10)
        with self.assertRaises(ValueError):
            self.sheet()
        self.assertEqual(self.path.read_bytes(), b"original")

    def test_changed_amount_requires_confirmation(self):
        with self.db.get_connection() as conn, conn:
            conn.execute("UPDATE repairs SET total=41")
        self.assertFalse(self.db.update_repair_payment_status(self.rid, "Pago", expected=self.selected))
        with self.assertRaises(ValueError):
            self.db.delete_repair(self.rid, expected=self.selected)
        self.assertEqual(self.db.get_repair_by_id(self.rid)["payment_status"], "Pendente")

    def test_changed_invoice_blocks_stale_deletion(self):
        from database.equipment import save_details

        save_details(self.db, self.selected, "", None, None, "FT/001")
        with self.assertRaisesRegex(ValueError, "alterada"):
            self.db.delete_repair(self.rid, expected=self.selected)
        self.assertEqual(self.db.get_repair_by_id(self.rid)["invoice_ref"], "FT/001")
        self.assertEqual(self.db.get_component_by_id(1)["qty"], 9)

    def test_stock_return_cannot_overflow_the_inventory(self):
        self.db.update_component_qty(1, 999_999_999)
        with self.assertRaisesRegex(ValueError, "Quantidade final"):
            self.db.delete_repair(self.rid)
        with self.assertRaisesRegex(ValueError, "Quantidade final"):
            self.db.update_repair_data(self.rid, {"used_parts": "Nenhum"})
        self.assertEqual(self.db.get_component_by_id(1)["qty"], 999_999_999)
        self.assertEqual(self.db.get_repair_by_id(self.rid), self.selected)

    def test_inconsistent_quantity_blocks_edit_and_delete(self):
        with self.db.get_connection() as conn, conn:
            conn.execute("UPDATE repairs SET used_parts='1:8'")
        with self.assertRaises(ValueError):
            self.db.update_repair_data(self.rid, {"used_parts": "Nenhum"})
        with self.assertRaises(ValueError):
            self.db.delete_repair(self.rid)
        self.assertEqual(self.db.get_component_by_id(1)["qty"], 9)

    def test_restore_all_or_nothing(self):
        for used in ("1:1,999:1", "1:1,invalid", "1:-1", "RL,24 (1x), unknown (1)"):
            with self.db.get_connection() as conn, conn:
                conn.execute("UPDATE repairs SET used_parts=?, pricing=NULL", (used,))
            with self.assertRaises(ValueError):
                self.db.delete_repair(self.rid)
            self.assertEqual(self.db.get_component_by_id(1)["qty"], 9)
            self.assertIsNotNone(self.db.get_repair_by_id(self.rid))
        with self.db.get_connection() as conn, conn:
            conn.execute("UPDATE repairs SET used_parts='RL,24 (1x)'")
        self.assertTrue(self.db.delete_repair(self.rid))
        self.assertEqual(self.db.get_component_by_id(1)["qty"], 10)

    def test_no_stock_rolls_back_client_and_job(self):
        with self.assertRaisesRegex(ValueError, "Stock insuficiente"):
            self.db.add_repair_with_stock_update("Outro", "111", "", "", "Teste", "1:10", 130, [(1, 10)])
        with self.db.get_connection() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM clients").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT count(*) FROM repairs").fetchone()[0], 1)
        self.assertEqual(self.db.get_component_by_id(1)["qty"], 9)
