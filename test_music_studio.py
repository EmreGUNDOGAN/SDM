"""2.0.10 Q: Real Music Download Studio — DRM rejection, album loading, track selection, AddMedia submission."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-music-studio-'))

from PySide6.QtCore import QObject  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import engine_contract as c  # noqa: E402
from ui import theme  # noqa: E402
from ui.music_link import MusicLink, is_drm_music_host  # noqa: E402
from ui.music_page import MusicPage  # noqa: E402


class MusicStudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        theme.use('dark')

    def _make(self):
        win = QObject()
        win.music = MusicPage()
        link = MagicMock()
        link.folder = tempfile.gettempdir()
        link.items = []
        link.adapter = MagicMock()
        link.adapter.settings = {}
        link.media = MagicMock()
        link.add_command.return_value = c.Reply(True, 42)
        link.notice = MagicMock()
        ml = MusicLink(win, link, {})
        return win, link, ml

    def test_starts_empty_without_fake_demo_tracks(self):
        win, _link, ml = self._make()
        try:
            self.assertEqual(win.music.tracks, [])
            self.assertFalse(win.music.download_btn.isEnabled())
            self.assertTrue(is_drm_music_host('https://open.spotify.com/album/abc'))
            self.assertFalse(is_drm_music_host('https://music.youtube.com/playlist?list=OLAK5uy_123'))
        finally:
            ml.timer.stop()
            win.music.close()

    def test_drm_host_rejected_immediately(self):
        win, _link, ml = self._make()
        try:
            ml.fetch('https://open.spotify.com/album/123')
            self.assertIn('DRM', win.music.status_lbl.text())
            self.assertEqual(win.music.tracks, [])
        finally:
            ml.timer.stop()
            win.music.close()

    def test_loaded_album_selection_submits_add_media(self):
        win, link, ml = self._make()
        try:
            ml._loaded(
                'https://music.youtube.com/playlist?list=OLAK5uy_xyz',
                {'kind': 'playlist', 'title': 'Gece Albümü', 'uploader': 'Sanatçı',
                 'entries': [('https://music.youtube.com/watch?v=a', 'Parça 1'),
                             ('https://music.youtube.com/watch?v=b', 'Parça 2')]},
                None,
            )
            self.assertEqual(len(win.music.tracks), 2)
            self.assertTrue(win.music.download_btn.isEnabled())
            self.assertEqual(win.music.tag_labels['album'].text(), 'Gece Albümü')
            win.music.rows[1].chk.setChecked(False)
            win.music.download_btn.click()
            link.add_command.assert_called_once()
            cmd = link.add_command.call_args[0][0]
            self.assertIsInstance(cmd, c.AddMedia)
            self.assertEqual(cmd.url, 'https://music.youtube.com/watch?v=a')
            self.assertEqual(cmd.audio_codec, 'mp3')
            self.assertEqual(cmd.audio_bitrate, 320)
        finally:
            ml.timer.stop()
            win.music.close()


if __name__ == '__main__':
    unittest.main()
