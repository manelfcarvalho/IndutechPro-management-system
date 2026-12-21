import tempfile
import unittest
from pathlib import Path

from database import stock_form
from database.db_manager import DatabaseManager


class EditorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        DatabaseManager._instance = None
        self.db = DatabaseManager(str(self.root / "database" / "test.db"))
        self.fields = dict(
            code="0001",
            name="Relé",
            qty="6",
            preco_compra="7,50",
            price="12,50",
            supplier="Fornecedor",
            location="A",
            family="Eletricidade",
            supplier_ref="007",
        )
        self.key = stock_form.save(self.db, self.fields)
        self.job = self.db.add_repair_with_stock_update(
            "Teste", "000", "", "", "Inspeção", f"{self.key}:2", 0, [(self.key, 2)], hours_worked=1
        )
        self.original = self.db.get_repair_by_id(self.job)
        self.part = self.db.get_component_by_id(self.key)
        self.fields["qty"] = "4"

    def tearDown(self):
        self.db.close_connection()
        DatabaseManager._instance = None

    def test_description_does_not_change_frozen_price(self):
        self.db.set_setting("labor_rate_1", "150")
        self.db.update_repair_with_stock_validation(self.job, {"description": "Corrigida"}, original=self.original)
        result = self.db.get_repair_by_id(self.job)
        self.assertEqual(result, dict(self.original, description="Corrigida"))
        self.assertEqual(self.db.get_component_by_id(self.key), self.part)
        with self.assertRaisesRegex(ValueError, "alterada"):
            self.db.update_repair_with_stock_validation(self.job, {"description": "Outra"}, original=self.original)

    def test_delta_and_rollback_on_new_price(self):
        changes = {"used_parts": f"{self.key}:3"}
        with self.assertRaisesRegex(ValueError, "preço"):
            self.db.update_repair_with_stock_validation(self.job, changes, original=self.original, confirmed_net=55)
        self.assertEqual(self.db.get_component_by_id(self.key), self.part)
        self.assertEqual(self.db.get_repair_by_id(self.job), self.original)
        self.db.update_repair_with_stock_validation(self.job, changes, original=self.original, confirmed_net=67.5)
        self.assertEqual(self.db.get_component_by_id(self.key)["qty"], 3)
        self.assertEqual(self.db.get_repair_by_id(self.job)["total"], 67.5)

    def test_competing_restock(self):
        self.db.add_stock_quantity(self.key, 7)
        with self.assertRaisesRegex(ValueError, "mudou"):
            stock_form.save(self.db, self.fields, self.part)
        self.assertEqual(self.db.get_component_by_id(self.key)["qty"], 11)

    def test_prices_codes_and_attachments(self):
        self.assertEqual(stock_form.sale_price("4,50", "25"), 5.63)
        path = self.root / "manual.pdf"
        path.write_bytes(b"%PDF-1.4 test")
        self.fields["location"] = "Estante B"
        stock_form.save(self.db, self.fields, self.part, path)
        row = self.db.get_component_by_id(self.key)
        self.assertEqual(row["price"], 12.50)
        self.assertEqual(row["code"], "0001")
        self.assertEqual(row["location"], "Estante B")
        self.assertEqual(row["minimum"], self.part["minimum"])
        self.assertEqual((self.root / row["datasheet_path"]).read_bytes(), path.read_bytes())
        with self.assertRaisesRegex(ValueError, "código"):
            stock_form.save(self.db, self.fields, pdf=path)
        self.assertEqual(len(list((self.root / "assets" / "datasheets").iterdir())), 1)

    def test_invalid_values_cannot_replace_stock(self):
        for name, invalid in (("qty", "-1"), ("price", "NaN"), ("preco_compra", "x")):
            with self.subTest(name=name), self.assertRaises(ValueError):
                stock_form.save(self.db, dict(self.fields, **{name: invalid}), self.part)
        self.assertEqual(self.db.get_component_by_id(self.key), self.part)

    def test_bulk_margin_requires_opt_in_and_skips_zero_costs(self):
        self.db.add_component("B", "Sem custo", 19, 5)
        self.assertEqual(stock_form.set_margin(self.db, "25"), 0)
        self.assertEqual(self.db.get_component_by_id(self.key)["price"], 12.5)
        self.assertEqual(stock_form.set_margin(self.db, "25", reprice=True), 1)
        self.assertEqual(self.db.get_component_by_id(self.key)["price"], 9.38)
        self.assertEqual(self.db.get_component_by_code("B")["price"], 19)
        with self.assertRaises(ValueError):
            stock_form.set_margin(self.db, "nan", reprice=True)
        self.assertEqual(self.db.get_setting("default_margin"), "25.0")
