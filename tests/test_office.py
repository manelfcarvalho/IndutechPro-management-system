import tempfile
import unittest
from datetime import date
from pathlib import Path

from database.db_manager import DatabaseManager
from database.office import Query, overview, read
from database.pricing import estimate, quantity
from scripts.demo import seed


class OfficeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        DatabaseManager._instance = None
        self.db = DatabaseManager(str(Path(temp.name) / "database" / "demo.db"))
        seed(self.db)

    def tearDown(self):
        self.db.close_connection()
        DatabaseManager._instance = None

    def test_repair_editor_loads_available_stock_for_both_reference_formats(self):
        item = self.db.get_component_by_id(1)
        for text in ("1:1", f"{item['code']} (1)"):
            with self.subTest(text=text):
                _, used, part = self.db.repair_parts(text)[0]
                self.assertEqual(used, 1)
                self.assertEqual(part["qty"], item["qty"])

    def test_query_by_number_and_accent_insensitive_words(self):
        self.assertEqual(read(self.db, Query("clients", "#12"))[0][0]["id"], 12)
        self.assertEqual(read(self.db, Query("clients", "alimentacao ficticio"))[1], 16)
        self.assertEqual(read(self.db, Query("stock", "rele"))[1], 1)
        self.assertEqual(read(self.db, Query("client_list", "ficticio 32"))[1], 1)

    def test_duplicate_phone_does_not_replace_client(self):
        self.db.add_client("Original", "912345678")
        with self.assertRaisesRegex(ValueError, "telefone"):
            self.db.add_client("Outro", "912345678")
        self.assertEqual(read(self.db, Query("client_list", "912345678"))[0][0]["name"], "Original")

    def test_counters_match_lists(self):
        summary = overview(self.db, 7)
        self.assertEqual(summary["repairs"], read(self.db, Query("clients"))[1])
        self.assertEqual(summary["customers"], read(self.db, Query("client_list"))[1])
        self.assertEqual(summary["components"], read(self.db, Query("stock"))[1])
        self.assertEqual(read(self.db, Query("stock", mode="A encomendar"))[1], summary["components"])
        self.assertEqual(len(summary["series"]), 7)
        self.assertEqual(summary["series"][-1][0], date.today())
        self.assertEqual(read(self.db, Query("clients", payment="Pendente"))[1], 21)

    def test_pagination_dates_and_sorting(self):
        rows, n, start = read(self.db, Query("clients", order="id", desc=True, offset=100))
        self.assertEqual((len(rows), n, start), (12, 32, 20))
        self.assertEqual(rows[-1]["id"], 1)
        today = str(date.today())
        self.assertEqual(read(self.db, Query("clients", start=today, end=today))[1], 1)

    def test_search_pages_and_suggestions(self):
        rows, total, start = read(self.db, Query("clients", "ficticio", order="id", offset=20))
        self.assertEqual((len(rows), total, start), (12, 32, 20))
        self.assertEqual([r["id"] for r in rows], list(range(21, 33)))
        query = Query("clients", "fictício", size=3)
        self.assertEqual(read(self.db, query, suggestions=True)[0], read(self.db, query)[0])
        self.assertEqual(read(self.db, Query("clients", "impossivel", offset=50)), ([], 0, 0))

    def test_stock_matches_and_order_are_consistent(self):
        for i in range(8):
            self.db.add_component(f"ABC-{i}", f"Adaptador Relé 12 V {i}", 1, 2)
        self.db.add_component("ABC", "Relé 12 V", 1, 8, family="Potência")
        for text in ("rele 12 v", "RELÉ  12V", "potencia", "abc"):
            with self.subTest(text=text):
                self.assertEqual(self.db.search_stock_smart(text, limit=1)[0]["code"], "ABC")
                self.assertEqual(self.db.search_components(text)[0]["code"], "ABC")
                self.assertEqual(read(self.db, Query("stock", text, size=1), suggestions=True)[0][0]["code"], "ABC")
        self.assertEqual(self.db.search_stock_smart("abc0")[0]["code"], "ABC-0")
        self.assertEqual(self.db.search_stock_smart("ABC", offset=1, limit=2), self.db.search_components("ABC")[1:3])
        self.assertEqual(self.db.search_stock_smart("%"), [])
        self.db.add_component("C-2", "Fusível 1,5 A", 1, 0)
        self.assertEqual(self.db.search_stock_smart("1.5A")[0]["code"], "C-2")
        self.assertEqual([r["code"] for r in read(self.db, Query("stock", mode="Esgotado"))[0]], ["C-2"])
        self.assertFalse(self.db.search_stock_smart("15A"))
        self.db.add_component("#1", "Referência", 1, 0)
        self.assertEqual([r["code"] for r in self.db.search_stock_smart("#1")], ["#1", "DEMO-01"])

    def test_exact_spelling_wins_and_embedded_hash_is_literal(self):
        self.db.add_component("R1", "Rele 24 V", 1, 1)
        self.db.add_component("R2", "Relé 24 V", 1, 1)
        self.db.add_component("R3", "Suporte #123", 1, 1)
        for text, expected in (("Rele 24 V", "R1"), ("Relé 24 V", "R2"), ("Suporte #123", "R3")):
            with self.subTest(text=text):
                self.assertEqual(self.db.search_stock_smart(text, limit=1)[0]["code"], expected)
                self.assertEqual(read(self.db, Query("stock", text, size=1))[0][0]["code"], expected)

    def test_stock_families_are_nonempty_and_unique(self):
        from database.office import component_families

        self.db.add_component("F1", "Um", 1, 1, family="  Ótica ")
        self.db.add_component("F2", "Dois", 1, 1, family="ótica")
        self.db.add_component("F3", "Três", 1, 1, family="   ")
        matches = component_families(self.db)
        self.assertEqual([name for key, name in matches if key.startswith("ot")], ["Ótica"])
        self.assertNotIn(("", ""), matches)

    def test_exact_component_outside_suggestions(self):
        from ui.pages.service_page import _lookup_rows

        for i in range(7):
            self.db.add_component(f"ABC-{i}", f"Adaptador {i}", 1, 2)
        self.db.add_component("ABC", "Zener", 1, 2)
        suggestions = _lookup_rows(self.db, "stock", "ABC", False)[0]
        self.assertEqual(suggestions[0]["code"], "ABC")
        self.assertEqual(_lookup_rows(self.db, "stock", "ABC", True)[0][0]["name"], "Zener")
        self.assertEqual(_lookup_rows(self.db, "stock", "adaptador", True)[1], 5)

    def test_search_after_change_and_legacy_parts(self):
        self.assertEqual(read(self.db, Query("stock", "rele"))[1], 1)
        with self.db.get_connection() as conn:
            conn.execute("UPDATE components SET name='Pilhas' WHERE id=2")
            conn.commit()
        self.assertEqual(read(self.db, Query("stock", "rele"))[1], 0)
        self.assertEqual(self.db.repair_parts("DEMO-02 (3)")[0][2]["name"], "Pilhas")
        parts = self.db.repair_parts("2:3,1:2,99999:1")
        self.assertEqual([(ref, qty) for ref, qty, _ in parts], [(2, 3), (1, 2), (99999, 1)])
        self.assertIsNone(parts[-1][2])
        self.assertEqual(parts[0][2]["name"], "Pilhas")

    def test_quote_includes_highest_shipping_bracket(self):
        rates = {"labor1": 30, "electricity": 0.50, "test": 20}
        result = estimate(
            [(2, 10)],
            "labor1",
            quantity("1,5", "Horas"),
            2,
            9,
            1,
            rates,
            [{"max_weight": 2, "price": 5}, {"max": 5, "price": 10}],
        )
        self.assertEqual(result, (20, 45, 1, 10, 20, 96, 22.08, 118.08))

    def test_invalid_inputs_not_silently_discarded(self):
        for raw in ("nan", "inf", "-0,1", "x", ""):
            with self.assertRaises(ValueError):
                quantity(raw, "Horas")
