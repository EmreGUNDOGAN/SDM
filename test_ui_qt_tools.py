"""F1b · N3 Araçlar on the real workers: a real ffmpeg convert and cut, link check results in the box, a folder sorted
only after the preview is confirmed (the downloads table follows the moved file), and missing input refused."""
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-ui-tools-'))
from PySide6.QtCore import QCoreApplication, QEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from database import DownloadDatabase  # noqa: E402
from file_tools import media_duration, tool_path  # noqa: E402
from ui import theme  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
from ui.tools_link import ToolsLink, target_path  # noqa: E402


class ToolsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        theme.use('dark')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

        class IsolatedDatabase(DownloadDatabase):
            _instance = None
        self.db = IsolatedDatabase(self.root / 'test.db')
        self.window = MainWindow()
        self.link = ToolsLink(self.window, self.db, str(self.root))
        self.reveal = patch('ui.tools_link.subprocess')  # the module name only: real ffmpeg still runs
        self.revealed = self.reveal.start().Popen
        self.window.open_tools()
        self.tw = self.window.tools

    def tearDown(self):
        self.tw.close()
        self.reveal.stop()
        self.window.close()
        # Destroy widgets while QApplication is alive, before native Qt teardown.
        self.window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()
        self.temp.cleanup()

    def spin(self, until, limit=20):
        end = time.monotonic() + limit
        while time.monotonic() < end:
            self.app.processEvents()
            if until():
                return
            time.sleep(0.02)
        self.fail('condition never met: ' + self.tw.status.text())

    def finished(self):
        self.spin(lambda: self.tw.action.isEnabled())
        return self.tw.status.text()

    def test_target_names_never_overwrite(self):
        (self.root / 'a.mp3').write_bytes(b'x')
        self.assertEqual(target_path('convert', 'C:/x/a.wav', 'MP3', self.root).name, 'a (1).mp3')
        self.assertEqual(target_path('cut', 'C:/x/a.mp4', '', self.root).name, 'a (kesit).mp4')

    def test_missing_input_is_refused_in_words(self):
        self.tw.action.click()
        self.assertIn('Önce bir dosya seç', self.finished())
        self.tw.pick('sort')
        self.tw.action.click()
        self.assertIn('Önce bir klasör seç', self.finished())

    def test_real_convert_and_cut(self):
        source = self.root / 'ton.wav'
        subprocess.run([tool_path('ffmpeg'), '-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=440', '-t', '4',
                        str(source)], check=True)
        out = self.root / 'çıktı'
        out.mkdir()
        self.tw.out_path = str(out)
        self.tw.set_source(str(source))
        self.assertEqual(self.tw.source_rows[0].name.text(), 'ton.wav')
        self.tw.fmt_buttons['MP3'].click()
        self.tw.action.click()
        self.assertTrue(self.finished().startswith('✓'))
        self.assertGreater(media_duration(out / 'ton.mp3'), 3.5)
        self.assertEqual(Path(self.revealed.call_args[0][0][-1]), out / 'ton.mp3')
        self.tw.pick('cut')
        self.tw.cut_from.setText('00:01')
        self.tw.cut_to.setText('00:03')
        self.tw.action.click()
        self.assertTrue(self.finished().startswith('✓'))
        self.assertAlmostEqual(media_duration(out / 'ton (kesit).wav'), 2.0, delta=0.2)
        self.tw.cut_to.setText('00:09')  # past the end: the worker's sentence reaches the user
        self.tw.action.click()
        self.assertIn('süresi içinde', self.finished())

    def test_links_write_their_state_into_the_box(self):
        self.tw.pick('links')
        self.tw.links.setPlainText('https://a.example/x.zip\nhttps://b.example/y.iso')
        with patch('link_tools.check_links', return_value=[('https://a.example/x.zip', 'Erişilebilir'),
                                                          ('https://b.example/y.iso', 'Bağlantı bulunamadı')]):
            self.tw.action.click()
            text = self.finished()
        self.assertIn('2 bağlantı', text)
        self.assertEqual(self.tw.links.toPlainText(),
                         'Erişilebilir · https://a.example/x.zip\nBağlantı bulunamadı · https://b.example/y.iso')

    def test_sort_moves_only_after_the_preview_is_confirmed(self):
        folder = self.root / 'karışık'
        folder.mkdir()
        (folder / 'film.mp4').write_bytes(b'v')
        (folder / 'yarım.zip').write_bytes(b'z')
        did = self.db.add_download('https://h.example/film.mp4', 'film.mp4', str(folder / 'film.mp4'), 1,
                                   status='Tamamlandı')
        self.db.add_download('https://h.example/yarım.zip', 'yarım.zip', str(folder / 'yarım.zip'), 1)
        self.tw.pick('sort')
        self.tw.sort_path = str(folder)
        self.tw.action.click()
        self.spin(lambda: self.tw.action.text() == 'Taşı')
        self.assertIn('1 dosya', self.tw.status.text())  # the unfinished download is left alone
        self.assertTrue((folder / 'film.mp4').is_file())  # nothing moved yet
        self.tw.action.click()
        self.assertTrue(self.finished().startswith('✓'))
        moved = next(folder.glob('*/film.mp4'))
        self.assertEqual(Path(self.db.get_download(did)['filepath']), moved)
        self.assertTrue((folder / 'yarım.zip').is_file())


    def test_subtitle_uses_the_address_of_a_video_sdm_downloaded(self):
        video = self.root / 'ders.mp4'
        video.write_bytes(b'v')
        stranger = self.root / 'başka.mp4'
        stranger.write_bytes(b'v')
        self.db.add_download('https://video.example/watch?v=1', 'ders.mp4', str(video), 1, status='Tamamlandı')
        self.tw.pick('subs')
        self.tw.set_source(str(stranger))
        self.tw.action.click()
        self.assertIn('SDM ile indirilmemiş', self.finished())

        saved = []

        def fake_download(url, folder, language, automatic, extension, cancel):
            saved.append((url, language, automatic, extension))
            path = Path(folder) / 'ders.tr.srt'
            path.write_text('1')
            return [path]
        self.tw.set_source(str(video))
        with patch('subtitle_tools.subtitle_choices', return_value=[('en', False), ('tr', True)]), \
                patch('subtitle_tools.download_subtitle', fake_download):
            self.tw.action.click()  # Türkçe: no publisher track, so the automatic one
            self.assertTrue(self.finished().startswith('✓'))
            self.tw.lang_buttons['en'].click()
            self.tw.action.click()
            self.finished()
        self.assertEqual(saved, [('https://video.example/watch?v=1', 'tr', True, 'srt'),
                                 ('https://video.example/watch?v=1', 'en', False, 'srt')])
        self.assertEqual(Path(self.revealed.call_args[0][0][-1]), self.root / 'ders.tr.srt')
        with patch('subtitle_tools.subtitle_choices', return_value=[('en', False)]):
            self.tw.lang_buttons['auto'].click()
            self.tw.action.click()
            self.assertIn('Bu dilde altyazı bulunamadı', self.finished())
        with patch('subtitle_tools.subtitle_choices', side_effect=RuntimeError('site')):
            self.tw.action.click()
            self.assertIn('İşlem tamamlanamadı', self.finished())


if __name__ == '__main__':
    unittest.main()
