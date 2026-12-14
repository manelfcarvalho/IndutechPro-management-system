import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from database import preferences, recovery
from database.db_manager import DatabaseManager


class Destinations(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.disk = self.root / "disk"
        self.disk.mkdir()
        DatabaseManager._instance = None
        self.db = DatabaseManager(str(self.root / "database" / "demo.db"))
        self.db.add_component("A1", "Relé", 10, 8)

    def tearDown(self):
        self.db.close_connection()
        DatabaseManager._instance = None

    def test_isolated_rotation_and_disable(self):
        preferences.save_backups(self.db, {**preferences.BACKUPS, "backup_count": "1"})
        folder = recovery.configure_destination(self.db, self.disk)
        other = self.disk / "backup_loja_2001-01-01_01-01-01-000000.db"
        other.touch()
        first = recovery.scheduled(self.db)
        last = recovery.scheduled(self.db)
        self.assertFalse(first.exists())
        self.assertEqual(recovery.snapshots(folder), [folder / last.name])
        self.assertEqual(last.read_bytes(), (folder / last.name).read_bytes())
        self.assertTrue(other.exists())
        recovery.configure_destination(self.db, None)
        recovery.scheduled(self.db)
        self.assertTrue((folder / last.name).exists())
        self.assertIsNone(recovery.destination(self.db))

    def test_disconnected_and_reconnected(self):
        folder = recovery.configure_destination(self.db, self.disk)
        offline = self.disk.rename(self.root / "offline")
        with self.assertRaises(recovery.SecondaryError):
            recovery.scheduled(self.db)
        self.assertFalse(folder.exists())
        records, _, error = recovery.history(self.db)
        self.assertTrue(error)
        self.assertEqual(records[0][1], "Automática")
        offline.rename(self.disk)
        recovery.scheduled(self.db)
        self.assertEqual(len(recovery.snapshots(folder)), 1)

    def test_bad_copy_does_not_prune(self):
        self.db.set_setting("backup_count", "1")
        folder = recovery.configure_destination(self.db, self.disk)
        local = recovery.scheduled(self.db)
        with patch.object(recovery, "inspect_backup", side_effect=ValueError("invalid")):
            with self.assertRaises(recovery.SecondaryError):
                recovery.scheduled(self.db)
        self.assertEqual(list(folder.iterdir()), [folder / local.name])
        self.assertTrue(recovery.inspect_backup(recovery.managed_files(self.db)[0]))

    def test_restoring_preserves_current_folder(self):
        first = recovery.configure_destination(self.db, self.disk)
        old = first / recovery.scheduled(self.db).name
        second = recovery.configure_destination(self.db, self.disk)
        self.db.set_setting("backup_count", "19")
        recovery.restore(self.db, old, recovery.inspect_backup(old))
        self.assertEqual(recovery.destination(self.db), second)
        self.assertNotEqual(self.db.get_setting("backup_count"), "19")
        self.assertTrue(old.exists())

    def test_incomplete_manual_not_listed(self):
        (self.root / "assets" / "repairs").mkdir(parents=True)
        with patch.object(recovery.shutil, "copytree", side_effect=OSError("full")):
            with self.assertRaises(OSError):
                recovery.backup(self.db, True)
        self.assertFalse(recovery.history(self.db)[0])
        recovery.backup(self.db, True)
        self.assertEqual(recovery.history(self.db)[0][0][1], "Completa")

    def test_invalid_settings_preserve_destination(self):
        folder = recovery.configure_destination(self.db, self.disk)
        with self.assertRaises(ValueError):
            recovery.configure_destination(self.db, recovery.backup_folder(self.db))
        with self.assertRaises(ValueError):
            preferences.save_backups(self.db, {**preferences.BACKUPS, "backup_mib": "-1"})
        self.assertEqual(recovery.destination(self.db), folder)
