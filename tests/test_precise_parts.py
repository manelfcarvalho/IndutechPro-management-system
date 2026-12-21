"""Cross-check catalogue units, saved amounts, legacy reports and printed estimates."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from pypdf import PdfReader

from database.db_manager import DatabaseManager
from ui import kit
from ui.pages.home_page import HomePage
from ui.pdf_exporter import export_saved_job


class PrecisePartTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        DatabaseManager._instance = None
        self.db = DatabaseManager(str(self.root / "database" / "test.db"))
        self.addCleanup(setattr, DatabaseManager, "_instance", None)
        self.addCleanup(self.db.close_connection)
        self.db.add_component("A,7", "Resistência", 0.0056, 110, preco_compra=0.003)
        self.job = self.db.add_repair_with_stock_update(
            "Teste", "000", "", "", "Diagnóstico", "1:100", 0, [(1, 100)], payment_status="Pago", hours_worked=0
        )

    def test_subcent_prices_survive_reprints(self):
        self.db.update_component(1, "A,7", "Resistência", 3, 10)
        row = self.db.get_repair_by_id(self.job)
        pdf = export_saved_job(self.db, row, self.root / "example.pdf")
        pages = PdfReader(pdf).pages
        self.assertEqual(len(pages), 1)
        text = " ".join(pages[0].extract_text().split())
        self.assertIn("100 0.0056 € 0.56 €", text)
        self.assertIn("0.69 €", text)
        self.assertEqual(kit.unit_price(0.0056), "0,0056 €")
        self.assertEqual(kit.unit_price(15), "15,00 €")

    def test_legacy_code_with_comma_counts_once_and_includes_cost(self):
        with self.db.get_connection() as conn, conn:
            conn.execute("UPDATE repairs SET used_parts='A,7 (100x)', pricing=NULL")
        row = self.db.get_repair_by_id(self.job)
        page = object.__new__(HomePage)
        page.app = SimpleNamespace(db_manager=self.db)
        data = page._build_dashboard_data([row], "all")
        self.assertEqual(data["metrics"][2]["value"], "100")
        self.assertAlmostEqual(data["profit_series"][-1][1], 0.26)
        with self.assertRaisesRegex(ValueError, "reparação #"):
            self.db.delete_component(1)
        self.db.delete_repair(self.job)
        self.assertEqual(self.db.get_component_by_id(1)["qty"], 110)
