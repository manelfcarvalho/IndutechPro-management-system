import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from pypdf import PdfReader

from database.pricing import saved_pricing
from database.stock_form import datasheet_path
from ui.pages.home_page import HomePage
from ui.pdf_exporter import generate_repair_pdf


class LegacyInstall(unittest.TestCase):
    def setUp(self):
        self.row = dict(
            id=3,
            client="Exemplo",
            used_parts="7:2",
            hours_worked=1,
            total=49,
            parts_snapshot=json.dumps(
                dict(
                    version=1,
                    labor={"rate": 25},
                    components=[dict(id=7, code="R7", name="Relé antigo", qty=2, sale_price=12, purchase_price=3)],
                )
            ),
        )

    def sheet(self):
        with tempfile.TemporaryDirectory() as folder:
            filename = Path(folder) / "sheet.pdf"
            generate_repair_pdf(self.row, str(filename))
            return " ".join(PdfReader(filename).pages[0].extract_text().split())

    def test_historical_prices_and_costs(self):
        self.assertEqual(HomePage._repair_profit(object.__new__(HomePage), self.row, {}), 43)
        text = self.sheet()
        self.assertIn("Relé antigo", text)
        self.assertIn("12.00", text)
        self.assertIn("Líquido sem mão de obra 24.00", text)
        self.assertIn("Subtotal líquido 49.00", text)
        self.assertNotIn("3.00 €", text)

    def test_priority_and_invalid_legacy(self):
        self.row["used_parts"] = "8:2"
        self.assertEqual(saved_pricing(self.row), {})
        self.row["parts_snapshot"] = "{"
        self.assertEqual(saved_pricing(self.row), {})
        self.row["pricing"] = '{"parts":[],"rate":31}'
        self.assertEqual(saved_pricing(self.row)["rate"], 31)

    def test_unreliable_lines_preserve_net(self):
        self.row.update(parts_snapshot=None, total=80, used_parts="Nenhum")
        text = self.sheet()
        self.assertNotIn("Líquido sem mão de obra", text)
        self.assertIn("Subtotal líquido 80.00", text)
        self.assertIn("Preços por linha indisponíveis", text)
        self.assertNotIn("30.00 €", text)

    def test_old_rounding(self):
        self.row.update(
            parts_snapshot=None, total=30.012, used_parts="Nenhum", electricity_hours=0.012, transport_cost=0.006
        )
        self.assertIn("arredondamento no subtotal: -0.01", self.sheet())

    def test_windows_path(self):
        db = SimpleNamespace(db_path=str(Path("install/database/test.db")))
        for stored in (r"assets\datasheets\file.pdf", "assets/datasheets/file.pdf"):
            self.assertEqual(datasheet_path(db, stored), Path("install/assets/datasheets/file.pdf"))
