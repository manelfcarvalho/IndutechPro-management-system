import json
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

    def test_delete_protects_linked_parts_and_stale_confirmations(self):
        with self.assertRaisesRegex(ValueError, "reparação #"):
            self.db.delete_component(self.key, expected=self.part)
        self.assertTrue(self.db.delete_repair(self.job))
        with self.assertRaisesRegex(ValueError, "alterado"):
            self.db.delete_component(self.key, expected=self.part)
        restored = self.db.get_component_by_id(self.key)
        self.assertEqual(restored["qty"], 6)
        self.assertTrue(self.db.delete_component(self.key, expected=restored))

    def test_legacy_repair_locks_its_code_until_stock_is_restored(self):
        with self.db.get_connection() as conn, conn:
            conn.execute("UPDATE repairs SET used_parts='0001 (2x)', pricing=NULL")
        with self.assertRaisesRegex(ValueError, "reparação #"):
            stock_form.save(self.db, dict(self.fields, code="NOVO"), self.part)
        with self.assertRaisesRegex(ValueError, "reparação #"):
            self.db.update_component(self.key, "NOVO", "Relé", 10, 4)
        with self.assertRaisesRegex(ValueError, "reparação #"):
            self.db.delete_component(self.key)
        self.assertTrue(self.db.delete_repair(self.job))
        self.assertEqual(self.db.get_component_by_id(self.key)["qty"], 6)

    def test_code_change_retains_movements_snapshot_and_excel_match(self):
        stock_form.save(self.db, dict(self.fields, code="NOVO", price="0,0056"), self.part)
        self.assertEqual(self.db.get_component_by_id(self.key)["price"], 0.0056)
        with self.db.get_connection() as conn:
            history = conn.execute("SELECT code,delta FROM movements ORDER BY id").fetchall()
        self.assertEqual([tuple(r) for r in history], [("NOVO", 6), ("NOVO", -2)])
        repair = self.db.get_repair_by_id(self.job)
        self.assertEqual(json.loads(repair["pricing"])["parts"][0]["code"], "0001")
        path = self.root / "example.xlsx"
        self.db.export_master_database(path)
        plan = self.db.preview_excel(path, "repairs")
        self.assertEqual(plan.errors, [])
        self.assertEqual(plan.unchanged, 1)
        self.db.delete_repair(self.job)
        self.assertEqual(self.db.get_component_by_id(self.key)["qty"], 6)

    def test_partial_or_fractional_consumption_rolls_back_all_changes(self):
        for text, amount in (("1:1,broken", 1), ("1:1", 1.5), ("1:1", 2), ("1:1", 0)):
            with self.subTest(text=text, amount=amount), self.assertRaises(ValueError):
                self.db.add_repair_with_stock_update("Novo", "123", "", "", "Teste", text, 0, [(1, amount)])
        self.assertEqual(self.db.get_component_by_id(self.key), self.part)
        with self.db.get_connection() as conn:
            for table, count in (("clients", 1), ("repairs", 1), ("movements", 2)):
                self.assertEqual(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0], count)

    def test_invalid_stock_limits_do_not_create_movements(self):
        for value in (1.5, 999_999_998, 10**30):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.db.add_stock_quantity(self.key, value)
        self.assertFalse(self.db.update_component_qty(self.key, 1.5))
        self.assertFalse(self.db.add_component("B", "Relé", 1, 1.5))
        self.assertFalse(self.db.update_component(self.key, "B", "Relé", 1, 1.5))
        self.assertEqual(self.db.get_component_by_id(self.key), self.part)
        with self.db.get_connection() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM movements").fetchone()[0], 2)

    def test_old_stock_column_remains_inert_after_reopening_and_editing(self):
        self.assertNotIn("minimum", self.part)
        with self.db.get_connection() as conn, conn:
            conn.execute("ALTER TABLE components ADD COLUMN minimum INTEGER DEFAULT 5")
            conn.execute("UPDATE components SET minimum=17")
        self.db.close_connection()
        self.db.init_database()
        row = self.db.get_component_by_id(self.key)
        stock_form.save(self.db, dict(self.fields, qty="2"), row)
        self.assertEqual(self.db.get_component_by_id(self.key)["minimum"], 17)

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
        self.assertNotIn("minimum", row)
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
