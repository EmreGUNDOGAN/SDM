"""Real disposable directories: only SDM-created empty parents can be removed."""
from pathlib import Path
import tempfile
import unittest
import os
import subprocess
from owned_folders import OwnedFolders


class OwnedFolderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.base = self.root/'Downloads'
        self.base.mkdir()
        self.ledger = self.root/'ownership.json'
        self.owned = OwnedFolders(self.ledger)

    def test_created_tree_removed_but_downloads_preserved_after_restart(self):
        folder = self.base/'Örnek arşiv'/'Disk 1'
        self.owned.create(self.base, folder)
        file = folder/'video.mp4'
        file.write_bytes(b'download')
        file.unlink()
        OwnedFolders(self.ledger).cleanup(file.parent)
        self.assertFalse((self.base/'Örnek arşiv').exists())
        self.assertTrue(self.base.is_dir())

    def test_preexisting_folder_and_direct_file_never_claimed(self):
        existing = self.base/'Existing'
        existing.mkdir()
        self.owned.create(self.base, existing)
        self.owned.cleanup(existing)
        self.assertTrue(existing.exists())
        self.owned.cleanup(self.base)
        self.assertTrue(self.base.exists())

    def test_other_files_keep_folder_until_last_download_removed(self):
        folder = self.base/'Shared album'
        self.owned.create(self.base, folder)
        a, b = folder/'one.mp3', folder/'two.mp3'
        a.write_bytes(b'one'); b.write_bytes(b'two')
        a.unlink()
        self.owned.cleanup(folder)
        self.assertEqual(b.read_bytes(), b'two')
        b.unlink()
        self.owned.cleanup(folder)
        self.assertFalse(folder.exists())

    def test_replaced_directory_and_outside_base_are_preserved(self):
        outside = self.root/'Outside'
        outside.mkdir()
        with self.assertRaises(ValueError):
            self.owned.create(self.base, outside)
        folder = self.base/'Old'
        self.owned.create(self.base, folder)
        folder.rename(self.base/'Moved')
        folder.mkdir()
        self.owned.cleanup(folder)
        self.assertTrue(folder.exists())
        self.assertTrue((self.base/'Moved').exists())

    def test_symlink_is_not_followed(self):
        outside = self.root/'Keep'
        outside.mkdir()
        link = self.base/'link'
        try:
            link.symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest('Creating symlinks requires Windows Developer Mode or privilege')
        with self.assertRaises(ValueError):
            self.owned.create(self.base, link/'nested')
        self.owned.cleanup(link)
        self.assertTrue(outside.exists())

    @unittest.skipUnless(os.name == 'nt', 'Windows junction safety')
    def test_real_junction_blocks_folder_claim_and_file_delete(self):
        from file_removal import pending_delete
        outside = self.root/'Keep'
        outside.mkdir()
        payload = outside/'keep.bin'
        payload.write_bytes(b'outside')
        link = self.base/'junction'
        result = subprocess.run(['cmd.exe', '/d', '/c', 'mklink', '/J', str(link), str(outside)], capture_output=True)
        self.assertEqual(result.returncode, 0)
        with self.assertRaises(ValueError):
            self.owned.create(self.base, link/'new')
        with self.assertRaises(OSError):
            with pending_delete([link/'keep.bin']):
                self.fail('Deletion may not enter a junction')
        self.owned.cleanup(link)
        self.assertEqual(payload.read_bytes(), b'outside')
