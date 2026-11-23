"""2.0.6: removing a download never lowers İstatistik (stats_archive keeps what the statistics need)."""
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from database import DownloadDatabase
from ui import page_data


class StatsArchiveTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.db = self.open(Path(self.folder.name) / 'downloads.db')

    @staticmethod
    def open(path):
        with patch.object(DownloadDatabase, '_instance', None):  # the class is a singleton
            return DownloadDatabase(path)

    def tearDown(self):
        self.folder.cleanup()

    def add(self, name, status, size=2_000_000_000):
        did = self.db.add_download('https://www.example.com/files/' + name, name,
                                   str(Path(self.folder.name) / 'private-folder' / name), filesize=size)
        with closing(sqlite3.connect(self.db.db_path)) as conn, conn:
            conn.execute("UPDATE downloads SET status=?, date_completed=datetime('now', 'localtime') WHERE id=?",
                         (status, did))
        return did

    def test_removed_downloads_still_count(self):
        done, failed, waiting = self.add('a.zip', 'Tamamlandı'), self.add('b.zip', 'Hata'), self.add('c.zip', 'Bekliyor')
        rows = lambda: self.db.get_all_downloads() + self.db.get_stats_archive()  # noqa: E731
        before = page_data.stats_board(rows()), page_data.queue_side(rows())
        for did in (done, failed, waiting):
            self.assertTrue(self.db.delete_download(did))
        self.assertEqual(self.db.get_all_downloads(), [])
        self.assertEqual((page_data.stats_board(rows()), page_data.queue_side(rows())), before)
        self.assertEqual(before[0]['kpis'][1][1], '1')  # the finished file is the one counted
        archived = self.db.get_stats_archive()
        self.assertEqual(sorted(r['status'] for r in archived), ['Hata', 'Tamamlandı'])  # a waiting one is not a result
        self.assertEqual({r['url'] for r in archived}, {'https://www.example.com/'})  # only the site is kept
        self.assertNotIn('private-folder', repr(archived))  # no folder or file path

    def test_old_database_gets_the_table(self):
        path = Path(self.folder.name) / 'old.db'
        with closing(sqlite3.connect(path)) as conn, conn:
            conn.execute("CREATE TABLE downloads (id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT NOT NULL, filename TEXT "
                         "NOT NULL, filepath TEXT NOT NULL, filesize INTEGER DEFAULT 0, downloaded_bytes INTEGER DEFAULT 0,"
                         " status TEXT NOT NULL DEFAULT 'Bekliyor', date_added TEXT NOT NULL, date_completed TEXT, "
                         "category TEXT NOT NULL DEFAULT 'Diğer', num_connections INTEGER DEFAULT 8, headers TEXT "
                         "DEFAULT '{}', error_message TEXT DEFAULT '', download_type TEXT DEFAULT 'direct')")
        self.assertEqual(self.open(path).get_stats_archive(), [])


if __name__ == '__main__':
    unittest.main()
