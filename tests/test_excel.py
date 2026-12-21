"""Integration tests with real XLSX files and isolated SQLite databases."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook, load_workbook
from openpyxl.styles import PatternFill

from database.db_manager import DatabaseManager
from database.recovery import inspect_backup
from scripts.demo import seed


class ExcelTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "sample.xlsx"
        self.db = self.make_db("first")

    def make_db(self, name):
        DatabaseManager._instance = None
        db = DatabaseManager(str(self.root / name / "database" / "indutechpro.db"))
        self.addCleanup(setattr, DatabaseManager, "_instance", None)
        self.addCleanup(db.close_connection)
        return db

    def write(self, title, *rows):
        book = Workbook()
        book.active.title = title
        for row in rows:
            book.active.append(row)
        book.save(self.path)
        book.close()

    def records(self, table):
        with self.db.get_connection() as conn:
            return conn.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()

    def test_round_trip_no_side_effects(self):
        seed(self.db)
        names = ["clients", "components", "repairs", "movements"]
        before = [self.records(t) for t in names]
        self.db.export_master_database(self.path)
        with patch.object(self.db, "create_backup") as backup:
            for table, count in zip(names, (32, 6, 32)):
                plan = self.db.preview_excel(self.path, table)
                self.assertEqual(self.db.apply_excel(plan)["unchanged"], count)
                self.assertFalse(plan.ready)
            backup.assert_not_called()
        self.assertEqual(before, [self.records(t) for t in names])

    def test_clients_as_text_and_styles(self):
        self.db.add_client("=Teste", "001234567", "001234567")
        self.db.add_client("Outro", "912345678")
        self.db.add_component("00017", "Relé", 0, 0, supplier_ref="0012")
        self.db.export_master_database(self.path)
        with closing(load_workbook(self.path)) as book:
            self.assertEqual(book.sheetnames, ["Clientes", "Stock", "Reparacoes"])
            for sheet in book:
                self.assertEqual(sheet.freeze_panes, "C2" if sheet.title == "Stock" else "B2")
                self.assertTrue(sheet.auto_filter.ref)
            self.assertEqual(book["Clientes"]["B2"].data_type, "s")
            self.assertEqual(book["Stock"]["B2"].value, "00017")
            self.assertIn("€", book["Stock"]["J2"].number_format)
        dst = self.make_db("second")
        self.assertEqual(dst.import_clients_from_excel(self.path)["imported"], 2)
        self.assertEqual(dst.get_client_by_id(1)["phone"], "001234567")
        self.assertEqual(dst.get_client_by_id(1)["nif"], "001234567")
        dst.import_stock_from_excel(self.path)
        self.assertEqual(dst.get_component_by_code("00017")["supplier_ref"], "0012")

    def test_customer_id_conflict_and_duplicates(self):
        self.db.add_client("Original", "912345678", "123456789")
        self.write(
            "Clientes",
            ["ID", "Nome", "Telemóvel", "NIF"],
            [1, "Outro", "922222222", "987654321"],
            [2, "A", "933333333"],
            [3, "B", "933333333"],
            [4, "Ignorado", ""],
            [5, "C", "944444444", "123456789"],
        )
        plan = self.db.preview_excel(self.path, "clients")
        self.assertEqual((len(plan.errors), len(plan.duplicates)), (3, 1))
        self.assertIn("Linha 2", plan.errors[0])
        with self.assertRaises(ValueError):
            self.db.apply_excel(plan)
        self.assertEqual([r["name"] for r in self.records("clients")], ["Original"])

    def test_blank_client_fields_and_excel_number_format(self):
        self.db.add_client("Antes", "001234567", "100200300", "Norte")
        self.write("Folha1", ["name", "phone", "nif", "address"], ["Depois", 1234567, "", ""])
        with closing(load_workbook(self.path)) as book:
            book.active["B2"].number_format = "000000000"
            book.save(self.path)
        self.assertEqual(self.db.import_clients_from_excel(self.path)["updated"], 1)
        client = self.db.get_client_by_id(1)
        self.assertEqual((client["name"], client["nif"], client["address"]), ("Depois", "100200300", "Norte"))

    def test_stock_preview_backup_and_blank_preservation(self):
        with self.db.get_connection() as conn, conn:
            conn.execute("ALTER TABLE components ADD COLUMN minimum INTEGER DEFAULT 5")
        self.db.add_component("004", "Relé", 15, 7, preco_compra=10, supplier="A")
        self.db.set_setting("default_margin", "50")
        self.write(
            "Stock",
            [
                "Código",
                "Designação",
                "Preço Compra",
                "Preço Venda",
                "Quantidade",
                "Localização",
                "Stock mínimo",
                "Fornecedor",
            ],
            ["004", "Relé", "", "16,75", "", "A-7", 0, ""],
            ["005", "Novo", "10,50", None, 2],
            ["006", "Oferta", "10,50", 0, 0],
        )
        plan = self.db.preview_excel(self.path, "components")
        self.assertTrue(plan.ready)
        self.assertEqual(len(self.records("components")), 1)
        self.assertEqual(self.db.get_component_by_id(1)["price"], 15)
        self.path.unlink()
        result = self.db.apply_excel(plan)
        self.assertEqual((result["imported"], result["updated"]), (2, 1))
        self.assertEqual(inspect_backup(result["backup"])[2], 1)
        with closing(sqlite3.connect(result["backup"])) as con:
            self.assertEqual(con.execute("select price from components").fetchone()[0], 15)
        item = self.db.get_component_by_code("004")
        self.assertEqual(
            tuple(item[k] for k in ("qty", "price", "preco_compra", "location", "minimum", "supplier")),
            (7, 16.75, 10, "A-7", 5, "A"),
        )
        self.assertEqual(self.db.get_component_by_code("005")["price"], 15.75)
        self.assertEqual(self.db.get_component_by_code("006")["price"], 0)

    def test_colored_stock_rows_are_read_by_value_and_legacy_threshold_is_ignored(self):
        self.db.add_component("A", "Relé", 2, 4)
        self.db.add_component("B", "Fusível", 3, 5)
        with self.db.get_connection() as conn, conn:
            conn.execute("ALTER TABLE components ADD COLUMN minimum INTEGER DEFAULT 5")
            conn.execute("UPDATE components SET minimum=17 WHERE code='A'")
        self.db.export_master_database(self.path)
        with closing(load_workbook(self.path)) as book:
            sheet = book["Stock"]
            headers = [cell.value for cell in sheet[1]]
            self.assertNotIn("Stock mínimo", headers)
            self.assertEqual(headers[6:10], ["Quantidade", "Localização", "Preço Compra", "Preço Venda"])
            for index, color in [(2, "FF00AA00"), (3, "FFFF0000")]:
                for cell in sheet[index]:
                    cell.fill = PatternFill("solid", fgColor=color)
            sheet["G4"].fill = PatternFill("solid", fgColor="FFFF0000")
            book.save(self.path)
            preview = self.db.preview_excel(self.path, "components")
            self.assertEqual(preview.unchanged, 2)
            self.assertFalse(preview.errors or preview.ready)
            sheet["G2"] = 9
            sheet["G3"] = 0
            sheet.row_dimensions[3].hidden = True
            sheet.insert_cols(8)
            sheet["H1"] = "Stock mínimo"
            sheet["H2"] = 99
            sheet["H3"] = "N/A"
            book.save(self.path)
        before = self.path.read_bytes()
        plan = self.db.preview_excel(self.path, "components")
        self.assertEqual(plan.updates, [(1, {"qty": 9}), (2, {"qty": 0})])
        self.assertEqual(self.db.apply_excel(plan)["updated"], 2)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual([r["qty"] for r in self.records("components")], [9, 0])
        self.assertEqual(self.db.get_component_by_id(1)["minimum"], 17)
        self.assertEqual(self.db.preview_excel(self.path, "components").unchanged, 2)

    def test_edit_exported_stock_and_append_without_id(self):
        name = "W" * 85 + " · 12 V"
        self.db.add_component("0008", name, 0.1 + 0.2, 4, preco_compra=0.0056)
        self.db.export_master_database(self.path)
        with closing(load_workbook(self.path)) as book:
            sheet = book["Stock"]
            self.assertEqual([cell.value for cell in sheet[1][:3]], ["ID", "Código", "Designação"])
            self.assertGreaterEqual(sheet.column_dimensions["C"].width, len(name))
            self.assertEqual(sheet["B2"].value, "0008")
            for address in ("A2", "B2", "G2", "I2", "J2"):
                self.assertEqual(sheet[address].alignment.horizontal, "center")
            self.assertEqual(sheet["G2"].data_type, "n")
            sheet["G2"] = 11
            sheet.append([None, "0009", "Relé", "Comutação", None, None, 2, "A-7", None, "4,20"])
            book.save(self.path)
        plan = self.db.preview_excel(self.path, "components")
        self.assertEqual(plan.updates, [(1, {"qty": 11})])
        self.assertEqual(len(plan.inserts), 1)
        self.assertNotIn("id", plan.inserts[0])
        self.db.apply_excel(plan)
        first = self.db.get_component_by_id(1)
        self.assertEqual((first["qty"], first["price"], first["preco_compra"]), (11, 0.1 + 0.2, 0.0056))
        created = self.db.get_component_by_code("0009")
        self.assertGreater(created["id"], 1)
        self.assertEqual((created["qty"], created["family"], created["price"]), (2, "Comutação", 4.2))
        self.assertEqual(self.db.import_stock_from_excel(self.path)["unchanged"], 2)

    def test_stock_errors_include_each_missing_field_and_row(self):
        self.write(
            "Stock",
            ["ID", "Código", "Designação", "Preço de Venda", "Qtd", "Mínimo"],
            [None, "007", "Válido", 2, 3, 5],
            [None, None, None, None, -1, 0.5],
        )
        plan = self.db.preview_excel(self.path, "components")
        self.assertFalse(plan.ready)
        self.assertEqual(len(plan.errors), 1)
        for label in ("Linha 3", "Código", "Designação", "Preço Venda", "Quantidade"):
            self.assertIn(label, plan.errors[0])
        with self.assertRaises(ValueError):
            self.db.apply_excel(plan)
        self.assertFalse(self.records("components"))

    def test_decimal_noise_does_not_hide_real_price_changes(self):
        self.db.add_component("001", "A", 0.1 + 0.2, 1, preco_compra=0.000025)
        self.write("Stock", ["Código", "Designação", "Preço de Venda", "Preço de Compra"], ["001", "A", 0.3, 0.000026])
        plan = self.db.preview_excel(self.path, "components")
        self.assertEqual(plan.updates, [(1, {"preco_compra": 0.000026})])

    def test_invalid_stock_never_changes_database(self):
        self.db.add_component("A", "Antes", 20, 10)
        self.write(
            "Stock",
            ["Código", "Designação", "Quantidade", "Preço Compra", "Preço Venda"],
            ["A", "Depois", 8, 5, 8],
            ["A", "Outro", 5, 2, 1],
            ["B", "Erro", "erro", 12, 20],
            ["C", "Erro", 3.9, 1, 1],
            ["D", "Erro", 1, -1, 1],
            ["E", "Erro", 2, 3, "=1+2"],
            ["F", "Erro", 1, 1, -1],
            ["G", "Erro", -1, 3, 4],
            ["H", "Erro", 4, None, None],
        )
        plan = self.db.preview_excel(self.path, "components")
        self.assertEqual(len(plan.duplicates), 1)
        self.assertEqual(len(plan.errors), 7)
        with self.assertRaises(ValueError):
            self.db.apply_excel(plan)
        self.assertEqual(self.db.get_component_by_code("A")["qty"], 10)
        self.assertEqual(len(self.records("movements")), 1)

    def test_stale_preview_and_failed_backup(self):
        self.write("Stock", ["code", "name", "qty", "price"], ["A", "Relé", 3, 5])
        plan = self.db.preview_excel(self.path, "components")
        self.db.add_component("B", "Outro", 2, 1)
        with self.assertRaisesRegex(ValueError, "mudaram"):
            self.db.apply_excel(plan)
        with patch("database.recovery.backup", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(ValueError, "disk full"):
                self.db.import_stock_from_excel(self.path)
        self.assertIsNone(self.db.get_component_by_code("A"))

    def test_sql_failure_rolls_back_movements_and_new_rows(self):
        self.write("Stock", ["Código", "Designação", "Preço Venda", "Quantidade"], ["A", "A", 2, 3], ["B", "B", 2, 4])
        with self.db.get_connection() as conn:
            conn.execute("""CREATE TRIGGER test_failure BEFORE INSERT ON components WHEN NEW.code='B'
                            BEGIN SELECT RAISE(ABORT,'stop'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.import_stock_from_excel(self.path)
        self.assertFalse(self.records("components"))
        self.assertFalse(self.records("movements"))

    def test_complete_repair_transfer_with_remapped_ids(self):
        seed(self.db)
        with self.db.get_connection() as conn, conn:
            conn.execute("UPDATE repairs SET invoice_ref='FT/001' WHERE id=1")
            conn.execute("UPDATE components SET location='A1',price=50 WHERE id=1")
        self.db.export_master_database(self.path)
        dst = self.make_db("new")
        with dst.get_connection() as conn, conn:
            conn.execute("INSERT INTO sqlite_sequence(name,seq) VALUES ('clients',80), ('components',90)")
        dst.import_clients_from_excel(self.path)
        dst.import_stock_from_excel(self.path)
        self.assertEqual(dst.import_repairs_from_excel(self.path)["imported"], 32)
        row = dst.get_repair_by_id(1)
        self.assertEqual((row["client_id"], row["used_parts"], row["invoice_ref"]), (81, "91:1", "FT/001"))
        self.assertEqual(json.loads(row["pricing"])["parts"][0]["price"], 5)
        for i in range(1, 33):
            old, new = self.db.get_repair_by_id(i), dst.get_repair_by_id(i)
            for key in (
                "paid_at",
                "payment_status",
                "total",
                "technical_notes",
                "hours_worked",
                "due_date",
                "warranty_until",
                "device_imei",
                "problem_summary",
                "invoice_ref",
            ):
                self.assertEqual(old[key], new[key], key)
        part = dst.get_component_by_id(91)
        self.assertEqual((part["qty"], part["location"]), (2, "A1"))
        self.assertEqual(dst.import_repairs_from_excel(self.path)["unchanged"], 32)
        dst.add_stock_quantity(91, 1)
        with self.assertRaisesRegex(ValueError, "quantidades"):
            dst.import_repairs_from_excel(self.path)

    def test_incomplete_legacy_history_is_rejected(self):
        self.write("Reparacoes", ["ID", "Data", "Cliente", "Total s/ IVA"], [1, "2024-01-01", "Teste", 10])
        with self.assertRaisesRegex(ValueError, "histórico completo"):
            self.db.import_repairs_from_excel(self.path)
        self.assertFalse(self.records("repairs"))

    def test_one_incorrect_vat_total_blocks_all_history(self):
        seed(self.db)
        self.db.export_master_database(self.path)
        dst = self.make_db("new")
        dst.import_clients_from_excel(self.path)
        dst.import_stock_from_excel(self.path)
        with closing(load_workbook(self.path)) as book:
            sheet = book["Reparacoes"]
            column = next(c.column for c in sheet[1] if c.value == "Valor IVA")
            sheet.cell(33, column).value += 1
            book.save(self.path)
        plan = dst.preview_excel(self.path, "repairs")
        self.assertEqual(len(plan.inserts), 31)
        self.assertEqual(len(plan.errors), 1)
        self.assertIn("Linha 33", plan.errors[0])
        with self.assertRaisesRegex(ValueError, "IVA"):
            dst.apply_excel(plan)
        with dst.get_connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM repairs").fetchone()[0], 0)
        self.assertEqual(dst.get_component_by_id(1)["qty"], 2)

    def test_export_failure_preserves_previous_file(self):
        self.path.write_bytes(b"previous")
        with patch("database.excel_export.write_sheet", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.db.export_master_database(self.path)
        self.assertEqual(self.path.read_bytes(), b"previous")
