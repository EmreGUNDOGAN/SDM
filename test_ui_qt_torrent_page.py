"""2.0.2 · Torrent page, row menu speed submenus, tray upload menu and the engine's upload limit (no libtorrent needed)."""
import os
import tempfile
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-torrent-page-'))
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication, QMenu

import engine_contract as c
from ui.engine_link import item
from ui.main_window import MainWindow
from ui.row_menu import row_menu
from ui.torrent_page import TorrentPage
from ui.tray import UPLOADS, Tray

app = QApplication.instance() or QApplication([])


def view(did, name, state, torrent, **kw):
    return c.DownloadView(did, 1, 1, state, name, 'C:/t', 'Torrent' if torrent else 'host', 1048576 * 100, 1048576 * 40,
                          'Ana kuyruk', torrent=torrent, **kw)


class TorrentPageTests(unittest.TestCase):
    def setUp(self):
        # Destroy this test's Qt objects while QApplication is still alive, as ui.app does.
        self.addCleanup(QCoreApplication.sendPostedEvents, None, QEvent.Type.DeferredDelete)

    def test_item_carries_torrent_fields_and_http_defaults(self):
        t = item(view(1, 'a.iso', c.State.DOWNLOADING, True, upload_bps=2000, peers=7, peers_known=30))
        self.assertEqual((t['torrent'], t['up'], t['peers'], t['peers_known']), (True, 2000, 7, 30))
        h = item(view(2, 'b.zip', c.State.DOWNLOADING, False))
        self.assertEqual((h['torrent'], h['up'], h['peers']), (False, 0, 0))

    def test_rail_has_torrent_right_after_kuyruk(self):
        w = MainWindow()
        self.addCleanup(w.deleteLater)
        self.assertEqual(list(w.rail.buttons)[:2], ['queue', 'torrent'])
        w.go('torrent')
        self.assertIs(w.stack.currentWidget(), w.torrent)

    def test_page_lists_only_what_it_is_given_with_peer_and_rate_columns(self):
        page = TorrentPage()
        self.addCleanup(page.deleteLater)
        items = [item(view(1, 'a.iso', c.State.DOWNLOADING, True, upload_bps=1_100_000, peers=38, peers_known=153)),
                 item(view(2, 'Torrent · bilgiler alınıyor', c.State.QUEUED, True))]
        items[0]['speed'] = 12.4
        page.show_items(items)
        self.assertEqual(len(page.rows), 2)
        self.assertEqual(page.rows[1].peers.text(), '38 / 153')
        self.assertEqual(page.rows[1].upload.text(), '1.1 MB/sn')
        self.assertEqual(page.rows[2].chip.text(), 'Bilgi alınıyor')
        page.set_filter('Bitenler')
        self.assertTrue(all(row.isHidden() for row in page.rows.values()))

    def test_row_menu_for_torrent_has_both_speed_menus_and_remove_dialog_key(self):
        it = item(view(1, 'a.iso', c.State.DOWNLOADING, True))
        limits, picked = {}, []
        menu = row_menu(None, picked.append, item=it, limits=limits)
        self.addCleanup(menu.deleteLater)
        names = [a.text().split('\t')[0] for a in menu.actions() if not a.isSeparator()]
        self.assertEqual(names[:3], ['Duraklat', 'Durdur', 'Klasörü aç'])
        self.assertIn('İndirme hızı', names)
        self.assertIn('Gönderme hızı', names)
        self.assertNotIn('Yeniden başlat', names)
        self.assertEqual(names[-1], 'Kaldır…')
        upload = next(a for a in menu.actions() if a.text().startswith('Gönderme hızı')).menu()
        self.assertEqual([a.text() for a in upload.actions()], [label for _, label in UPLOADS])
        next(a for a in upload.actions() if a.text() == '1 MB/sn').trigger()
        self.assertEqual(picked, [f'ul:{1000 * 1024}'])
        self.assertEqual(limits[1]['ul'], 1000 * 1024)
        # re-opening remembers the choice
        again = row_menu(None, picked.append, item=it, limits=limits)
        self.addCleanup(again.deleteLater)
        sub = next(a for a in again.actions() if a.text().startswith('Gönderme hızı')).menu()
        self.assertEqual([a.text() for a in sub.actions() if a.isChecked()], ['1 MB/sn'])

    def test_plain_download_menu_has_no_upload_menu_and_start_when_paused(self):
        it = item(view(2, 'b.zip', c.State.PAUSED, False))
        menu = row_menu(None, lambda k: None, item=it, limits={})
        self.addCleanup(menu.deleteLater)
        names = [a.text().split('\t')[0] for a in menu.actions() if not a.isSeparator()]
        self.assertIn('Devam et', names)
        self.assertFalse(next(a for a in menu.actions() if a.text() == 'Durdur').isEnabled())
        self.assertNotIn('Gönderme hızı', names)
        self.assertIn('Yeniden başlat', names)

    def test_tray_has_download_and_upload_menus_and_remembers_upload(self):
        tray = Tray()
        self.addCleanup(tray.menu.deleteLater)
        self.addCleanup(tray.deleteLater)
        got = []
        tray.upload_changed.connect(got.append)
        titles = [a.text() for a in tray.menu.actions() if a.menu()]
        self.assertTrue(titles[0].startswith('İndirme hızı') and titles[1].startswith('Gönderme hızı'))
        tray.upload_acts[512].trigger()
        self.assertEqual(got, [512])
        self.assertIn('512 KB/sn', tray.upload_menu.title())
        tray.set_upload(999)  # an unknown saved value shows as Sınırsız
        self.assertIn('Sınırsız', tray.upload_menu.title())


class EngineUploadTests(unittest.TestCase):
    def test_no_hidden_16kb_cap(self):
        import inspect
        try:
            import torrent_engine
        except ImportError:
            self.skipTest('libtorrent is not installed here')
        source = inspect.getsource(torrent_engine.TorrentEngine.__init__)
        self.assertNotIn('16 * 1024', source)
        self.assertIn("settings['torrent_upload_kbs']", source)

    def test_setting_default_is_unlimited_and_validated(self):
        from preferences import validate_settings
        from utils import DEFAULT_SETTINGS
        self.assertEqual(DEFAULT_SETTINGS['torrent_upload_kbs'], 0)
        with self.assertRaises(ValueError):
            validate_settings(dict(DEFAULT_SETTINGS, torrent_upload_kbs=-1))


if __name__ == '__main__':
    unittest.main()
