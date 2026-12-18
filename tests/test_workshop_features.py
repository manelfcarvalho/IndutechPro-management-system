import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from pypdf import PdfReader

from database import preferences as prefs, recovery
from database.db_manager import DatabaseManager
from database.pricing import estimate, rates_for
from ui.pdf_exporter import generate_repair_pdf
from ui.customer import history
from ui.finance import points


class Features(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        DatabaseManager._instance = None
        self.db = DatabaseManager(str(self.root / "database" / "demo.db"))
        self.db.add_component("A1", "Relé <24V> & fixação", 10, 8)
        self.fields = {
            **prefs.COMPANY,
            **prefs.RATES,
            **prefs.BACKUPS,
            "company_name": "Empresa & Filhos",
            "vat_rate": "10,5",
        }

    def tearDown(self):
        self.db.close_connection()
        DatabaseManager._instance = None

    def job(self, **kwargs):
        return self.db.add_repair_with_stock_update(
            "João & Irmãos", "000", "", "", "Teste <A>", "1:1", 40, [(1, 1)], **kwargs
        )

    def test_unopened_preferences_are_not_reset(self):
        prefs.save(self.db, self.fields, [("2", "7")])
        prefs.save(self.db, {**prefs.COMPANY, "company_name": "Nova empresa"}, None)
        self.assertEqual(self.db.get_setting("vat_rate"), "10.5")
        self.assertEqual(self.db.get_transport_rules(), [{"max": 2, "price": 7}])
        prefs.save(self.db, {}, [])
        self.assertEqual(self.db.get_transport_rules(), [])
        self.assertEqual(self.db.get_setting("company_name"), "Nova empresa")

    def test_settings_are_atomic(self):
        for key, bad in [("vat_rate", "101"), ("backup_hours", "0"), ("labor_rate_1", "nan"), ("company_name", "")]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                prefs.save(self.db, {**self.fields, key: bad}, [])
        with self.assertRaises(ValueError):
            prefs.save(self.db, self.fields, [("4", "10"), ("2", "2")])
        self.assertIsNone(self.db.get_setting("company_name", None))
        prefs.save(self.db, self.fields, [("2,5", "5"), ("10", "7,50")])
        quote = estimate([(1, 10)], "labor1", 1, 0, 3, 0, rates_for(self.db), self.db.get_transport_rules(), vat=10.5)
        self.assertEqual(quote[-3:], (47.5, 4.99, 52.49))

    def test_reprint_and_stale_vat_rollback(self):
        prefs.save(self.db, self.fields, [])
        rid = self.job(expected_vat=10.5)
        self.db.set_setting("vat_rate", "23")
        with self.assertRaisesRegex(ValueError, "IVA"):
            self.job(expected_vat=10.5)
        self.assertEqual(self.db.get_component_by_id(1)["qty"], 7)
        row = self.db.get_repair_by_id(rid)
        self.assertEqual(json.loads(row["pricing"])["vat"], 10.5)
        pdf = self.root / "job.pdf"
        generate_repair_pdf(row, pdf, self.db)
        text = PdfReader(pdf).pages[0].extract_text()
        for value in ("44.20", "10.5%", "Empresa & Filhos", "João & Irmãos", "Teste <A>"):
            self.assertIn(value, text)

    def test_multipage(self):
        row = self.db.get_repair_by_id(self.job())
        snap = json.loads(row["pricing"])
        snap["parts"] *= 55
        row.update(pricing=json.dumps(snap), total=580)
        pdf = self.root / "long.pdf"
        generate_repair_pdf(row, pdf, self.db)
        pages = PdfReader(pdf).pages
        self.assertGreater(len(pages), 1)
        self.assertIn("713.40", pages[-1].extract_text())
        for i, page in enumerate(pages, 1):
            self.assertIn(f"Pág. {i}", page.extract_text())

    def test_customer_balance_and_filter(self):
        rid = self.job()
        client_id = self.db.get_repair_by_id(rid)["client_id"]
        self.job(payment_status="Pago")
        totals, rows, n, offset = history(self.db, client_id, "Pendente", 40)
        self.assertEqual((totals, n, offset), ((2, 40, 40), 1, 0))
        self.assertEqual(rows[0]["id"], rid)
        self.db.update_repair_payment_status(rid, "Pago")
        self.assertEqual(history(self.db, client_id, "Pendente", 0)[:3], ((2, 80, 0), [], 0))

    def test_chart_supports_losses(self):
        data = {"money_series": [("A", 10), ("B", 16)], "profit_series": [("A", 2), ("B", -1)]}
        self.assertEqual(points(data, False)[1], ("B", 6, -3))
        self.assertEqual(points(data, True)[1], ("B", 16, -1))

    def test_rotation_and_failed_verification(self):
        rid = self.job()
        manual = recovery.backup(self.db, True)
        old = recovery.backup(self.db)
        self.db.set_setting("backup_count", "2")
        first, second, third = [recovery.automatic(self.db) for _ in range(3)]
        self.assertFalse(first.exists())
        self.assertEqual(recovery.managed_files(self.db), [third, second])
        self.db.set_setting("backup_count", "1")
        with patch("database.recovery.validate", side_effect=ValueError("invalida")), self.assertRaises(ValueError):
            recovery.automatic(self.db)
        self.assertEqual(recovery.managed_files(self.db), [third, second])
        self.db.set_setting("backup_mib", "1")
        self.db.set_setting("backup_count", "30")
        self.db.set_setting("fixture", "x" * 1100000)
        newest = recovery.automatic(self.db)
        self.assertEqual(recovery.managed_files(self.db), [newest])
        self.assertTrue(old.exists() and manual.exists())
        self.assertTrue(self.db.restore_backup(newest))
        self.assertEqual(self.db.get_repair_by_id(rid)["total"], 40)

    def test_partial_periods_and_february(self):
        from datetime import datetime
        from ui.pages.home_page import HomePage

        page = object.__new__(HomePage)
        now = datetime(2026, 3, 13, 9, 30)
        for period, length in (("today", 3), ("week", 5), ("month", 13), ("year", 3)):
            bounds = page._period_bounds(period, now)
            series = page._value_series([], bounds, period, lambda r: 0)
            self.assertEqual(len(series), length)
        bounds = page._period_bounds("month", datetime(2026, 3, 31))
        self.assertEqual(bounds["previous_end"], datetime(2026, 3, 1))
