import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pypdf import PdfReader

import updater
from database.db_manager import DatabaseManager
from database.pricing import totals
from ui.pdf_exporter import generate_repair_pdf


class Workshop(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        DatabaseManager._instance = None
        self.db = DatabaseManager(str(self.root / "database" / "indutechpro.db"))
        self.db.add_component("0007", "Componente", 10, 10)

    def tearDown(self):
        self.db.close_connection()
        DatabaseManager._instance = None

    def create(self, hours=1, name="Cliente"):
        return self.db.add_repair_with_stock_update(
            name, "000", "", "", "Teste", "1:1", 40, [(1, 1)], hours_worked=hours
        )

    def pdf(self, rid):
        path = self.root / "job.pdf"
        self.assertTrue(generate_repair_pdf(self.db.get_repair_by_id(rid), str(path), self.db))
        return PdfReader(path).pages[-1].extract_text()

    def test_legacy_components(self):
        from database.db_manager import REPAIRS_MAP
        from database.office import Query, overview, read
        from ui.customer import history

        for state in ("Aguardar Peças", "Entregue", "Em Análise"):
            rid = self.create()
            with self.db.get_connection() as conn, conn:
                conn.execute("UPDATE repairs SET repair_status=? WHERE id=?", (state, rid))
        rows, total, _ = read(self.db, Query("clients", mode="Entregue", order="repair_status"))
        self.assertEqual(total, 3)
        self.assertNotIn("stages", overview(self.db, 7))
        self.assertTrue(all("repair_status" not in row for row in rows))
        records = history(self.db, rows[0]["client_id"], "", 0)[1]
        self.assertEqual(len(records), 3)
        self.assertTrue(all("repair_status" not in row for row in records))
        self.assertTrue(self.db.update_repair_payment_status(rid, "Pago"))
        self.assertEqual(read(self.db, Query("clients", payment="Pago"))[1], 1)
        self.assertEqual(self.db.get_repair_by_id(rid)["repair_status"], state)
        self.assertNotIn(state, self.pdf(rid))
        for header in ("Peças Utilizadas", "Componentes Utilizados"):
            self.assertEqual(self.db._map_row_to_db({header: "1:1"}, REPAIRS_MAP), {"used_parts": "1:1"})
        self.assertIn("COMPONENTES E SERVIÇOS", self.pdf(rid))

    def test_historical_rates(self):
        rid = self.create()
        self.assertIn("49.20", self.pdf(rid))
        self.db.set_setting("labor_rate_1", "50")
        with self.db.get_connection() as conn:
            conn.execute("UPDATE components SET price=500")
            conn.commit()
        self.assertIn("49.20", self.pdf(rid))
        self.assertEqual(self.db.get_repair_by_id(rid)["total"], 40)
        self.assertIn("Líquido sem mão de obra 10.00", " ".join(self.pdf(rid).split()))

    def test_pdf_non_labor_subtotal(self):
        rid = self.db.add_repair_with_stock_update(
            "Teste", "000", "", "", "Teste", "1:1", 0, [(1, 1)],
            hours_worked=1.5, electricity_hours=2, transport_cost=4, horas_teste=1, preco_hora_teste=20,
        )
        text = " ".join(self.pdf(rid).split())
        self.assertIn("Líquido sem mão de obra 35.00 € Subtotal líquido 80.00 € IVA (23%) 18.40 € TOTAL 98.40", text)

    def test_pdf_omits_redundant_subtotal(self):
        for hours, parts, stock in [(0, "1:1", [(1, 1)]), (1, "Nenhum", [])]:
            rid = self.db.add_repair_with_stock_update(
                "Teste", "000", "", "", "Teste", parts, 0, stock, hours_worked=hours
            )
            self.assertNotIn("Líquido sem mão de obra", self.pdf(rid))

    def test_free(self):
        rid = self.db.add_repair_with_stock_update("Teste", "000", "", "", "Tudo", "Nenhum", 0, [], hours_worked=0)
        self.assertIn("TOTAL 0.00", self.pdf(rid))
        self.assertEqual(totals(1.005), (1.01, 0.23, 1.24))

    def test_legacy_pdf(self):
        rid = self.db.add_repair("Teste", "Teste", "Nenhum", 100)
        self.assertIn("123.00", self.pdf(rid))

    def test_restore(self):
        rid = self.create()
        for content in [b"", b"invalid"]:
            src = self.root / "invalid.db"
            src.write_bytes(content)
            self.assertFalse(self.db.restore_backup(str(src)))
            self.assertTrue(self.db.get_repair_by_id(rid))
        self.assertFalse(self.db.restore_backup(self.db.db_path))
        self.assertTrue(self.db.create_backup())
        path = self.db.last_backup
        self.create()
        self.assertTrue(self.db.restore_backup(path), getattr(self.db, "backup_error", ""))
        self.assertEqual(len(self.db.get_all_repairs()), 1)
        self.assertNotEqual(path, self.db.last_backup)
        self.assertTrue(self.db.restore_backup(self.db.last_backup))
        self.assertEqual(len(self.db.get_all_repairs()), 2)

    def test_assets_and_unique_paths(self):
        sample = self.root / "assets" / "repairs" / "4" / "test.jpg"
        sample.parent.mkdir(parents=True)
        sample.write_bytes(b"sample")
        self.assertTrue(self.db.create_backup(full=True))
        first = Path(self.db.last_backup)
        self.assertEqual((first.parent / sample.relative_to(self.root)).read_bytes(), b"sample")
        self.assertTrue(self.db.create_backup())
        self.assertNotEqual(str(first), self.db.last_backup)

    def test_client_conflict(self):
        self.create()
        with self.assertRaises(ValueError):
            self.create(name="Outro")
        self.assertEqual(self.db.get_client_by_id(1)["name"], "Cliente")
        self.assertEqual(self.db.get_component_by_id(1)["qty"], 9)

    def test_excel(self):
        self.create()
        path = str(self.root / "export.xlsx")
        self.assertTrue(self.db.export_master_database(path))
        self.assertEqual(self.db.import_repairs_from_excel(path)["errors"], 0)
        self.assertEqual(self.db.get_repair_by_id(1)["used_parts"], "1:1")

    def test_pagination_payment(self):
        self.create()
        self.create()
        self.assertEqual(self.db.search_repairs("Cliente", limit=1, offset=1)[0]["id"], 1)
        self.db.update_repair_payment_status(1, "Pago")
        self.assertTrue(self.db.get_repair_by_id(1)["paid_at"])
        self.assertEqual(self.db.search_stock_smart("", low=True), [])
        with self.db.get_connection() as conn:
            self.assertEqual(conn.execute("SELECT sum(delta) FROM movements").fetchone()[0], 8)

    def test_update_authentication(self):
        key = Ed25519PrivateKey.generate()
        file = self.root / "test.exe"
        file.write_bytes(os.urandom(16))
        version = "1.10.0"
        self.assertTrue(updater.newer(version, "1.9.9"))
        self.assertFalse(updater.newer("snapshot-7a6743c"))
        with patch.object(updater, "PUBLIC_KEY", key.public_key().public_bytes_raw().hex()):
            sig = key.sign(updater.payload(version, file))
            updater.verify(version, file, sig)
            with self.assertRaises(InvalidSignature):
                updater.verify("1.10.1", file, sig)
            with self.assertRaises(InvalidSignature):
                updater.verify(version, file, Ed25519PrivateKey.generate().sign(updater.payload(version, file)))
            file.write_bytes(b"different")
            with self.assertRaises(InvalidSignature):
                updater.verify(version, file, sig)

    def test_inconsistent_stock_is_rejected(self):
        with self.assertRaises(ValueError):
            self.db.add_repair_with_stock_update("Teste", "000", "", "", "Reparação", "1:2", 10, [(1, 1)])
        self.assertEqual(self.db.get_component_by_id(1)["qty"], 10)
        self.assertFalse(self.db.get_all_repairs())

    def test_migration_creates_safe_copy(self):
        rid = self.create()
        with self.db.get_connection() as conn:
            conn.execute("PRAGMA user_version=0")
            conn.execute("ALTER TABLE repairs DROP COLUMN pricing")
            conn.commit()
        self.db.close_connection()
        DatabaseManager._instance = None
        self.db = DatabaseManager(self.db.db_path)
        self.assertTrue(Path(self.db.last_backup).exists())
        self.assertIsNone(self.db.get_repair_by_id(rid)["pricing"])
        self.assertEqual(self.db.get_component_by_id(1)["qty"], 9)

    def test_rollback_on_failed_restart(self):
        from types import SimpleNamespace

        folder = self.root / ".update"
        folder.mkdir()
        original = self.root / updater.EXE
        original.write_bytes(b"old")
        staged = folder / updater.EXE
        staged.write_bytes(b"new")
        key = Ed25519PrivateKey.generate()
        (folder / (updater.EXE + ".sig")).write_bytes(key.sign(updater.payload(updater.VERSION, staged)))
        with (
            patch.object(updater, "PUBLIC_KEY", key.public_key().public_bytes_raw().hex()),
            patch.object(updater, "ROOT", folder),
            patch.object(updater.sys, "frozen", True, create=True),
            patch.object(updater, "launch", return_value=SimpleNamespace(poll=lambda: 1)) as launch,
        ):
            with self.assertRaises(RuntimeError):
                updater.install()
            self.assertEqual(launch.call_count, 2)
        self.assertEqual(original.read_bytes(), b"old")
