import sqlite3
import tempfile
import unittest
from pathlib import Path
from datetime import date
from database.db_manager import DatabaseManager
from database.equipment import matches, save_details
from database import recovery
from scripts.demo import seed
from ui.grid import columns


class EquipmentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        DatabaseManager._instance = None
        self.path = Path(tmp.name) / "database" / "demo.db"
        self.db = DatabaseManager(str(self.path))
        seed(self.db)

    def tearDown(self):
        self.db.close_connection()
        DatabaseManager._instance = None

    def test_exact_lookup_and_paging(self):
        rows, n = matches(self.db, "  exemplo-000 ", limit=2)
        self.assertEqual(n, 3)
        self.assertEqual([r["id"] for r in rows], [1, 9])
        self.assertEqual(matches(self.db, "EXEMPLO-000", offset=2)[0][0]["id"], 21)
        self.assertTrue(rows[0]["covered"])
        self.assertIn("Condensador", rows[0]["components"])
        self.assertIn("fusível", rows[1]["technical_notes"])
        self.assertNotEqual(rows[0]["client"], rows[1]["client"])
        for serial in ("EXEMPLO-00", "", "0", None, "—", "N/A", "%"):
            self.assertEqual(matches(self.db, serial), ([], 0))

    def test_notes_do_not_overwrite_newer_changes(self):
        original = self.db.get_repair_by_id(1)
        save_details(self.db, original, "Teste interno", None, date.today().isoformat())
        with self.assertRaises(ValueError):
            save_details(self.db, original, "Obsoleto", None, None)
        current = matches(self.db, "EXEMPLO-000")[0][0]
        self.assertEqual(current["technical_notes"], "Teste interno")
        self.assertTrue(current["covered"])
        self.assertEqual(original["total"], current["total"])

    def test_backup_before_adding_invoice_reference(self):
        with self.db.get_connection() as conn, conn:
            conn.execute("ALTER TABLE repairs DROP COLUMN invoice_ref")
        original = self.db.get_repair_by_id(9)
        for _ in range(2):
            self.db.close_connection()
            DatabaseManager._instance = None
            self.db = DatabaseManager(str(self.path))
            self.assertEqual(self.db.get_repair_by_id(9), dict(original, invoice_ref=None))
        records = recovery.history(self.db)[0]
        self.assertEqual(len(records), 1)
        backup = sqlite3.connect(records[0][3])
        self.addCleanup(backup.close)
        self.assertNotIn("invoice_ref", {row[1] for row in backup.execute("PRAGMA table_info(repairs)")})
        self.assertEqual(backup.execute("SELECT COUNT(*) FROM repairs").fetchone()[0], 32)

    def test_old_schema_backup_and_serial_index(self):
        with self.db.get_connection() as conn, conn:
            conn.execute("DROP INDEX idx_equipment_history")
            conn.execute("ALTER TABLE repairs DROP COLUMN technical_notes")
        self.db.close_connection()
        DatabaseManager._instance = None
        self.db = DatabaseManager(str(self.path))
        self.assertEqual(len(recovery.history(self.db)[0]), 1)
        self.assertEqual(matches(self.db, "EXEMPLO-000")[1], 3)
        with self.db.get_connection() as conn:
            plan = conn.execute(
                "EXPLAIN QUERY PLAN SELECT id FROM repairs WHERE upper(trim(device_imei))=upper(?) ORDER BY date DESC,id DESC",
                ("x",),
            ).fetchall()
            self.assertIn("idx_equipment_history", str([row[3] for row in plan]))
        backup = recovery.history(self.db)[0][0][3]
        with sqlite3.connect(backup) as old:
            self.assertNotIn("technical_notes", {row[1] for row in old.execute("PRAGMA table_info(repairs)")})
        old.close()

    def test_hide_columns(self):
        self.assertEqual([key for key, *_ in columns("client_list", 940, {"phone", "address"})], ["name", "nif"])
