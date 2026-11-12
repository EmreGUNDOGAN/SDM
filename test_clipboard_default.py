"""2.0.5: clipboard capture is off by default and an older profile is switched off exactly once."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import utils


class ClipboardDefaultTests(unittest.TestCase):
    def load(self, folder, saved=None):
        path = Path(folder) / 'config.json'
        if saved is not None:
            path.write_text(json.dumps(saved), encoding='utf-8')
        with patch.object(utils, 'CONFIG_DIR', Path(folder)), patch.object(utils, 'CONFIG_FILE', path):
            return utils.load_settings(), json.loads(path.read_text(encoding='utf-8'))

    def test_new_profile_starts_with_capture_off(self):
        with tempfile.TemporaryDirectory() as folder:
            settings, disk = self.load(folder)
        self.assertFalse(settings['clipboard_monitoring'])
        self.assertTrue(disk['clipboard_reset_205'])

    def test_older_profile_is_switched_off_once_and_a_later_choice_stays(self):
        with tempfile.TemporaryDirectory() as folder:
            settings, disk = self.load(folder, {'clipboard_monitoring': True, 'download_dir': folder})
            self.assertFalse(settings['clipboard_monitoring'])
            self.assertEqual((disk['clipboard_monitoring'], disk['clipboard_reset_205']), (False, True))
            disk['clipboard_monitoring'] = True   # the user turns it back on in Ayarlar
            settings, _ = self.load(folder, disk)
        self.assertTrue(settings['clipboard_monitoring'])

    def test_invalid_marker_is_rejected(self):
        with self.assertRaises(ValueError):
            utils.normalize_download_settings({'clipboard_reset_205': 'yes'})


if __name__ == '__main__':
    unittest.main()
