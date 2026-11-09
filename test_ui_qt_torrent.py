"""Actual torrent file-selector UI -> native local swarm -> native piece verification/SHA, no seed."""
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import time
os.environ.setdefault('SDM_DATA_DIR',tempfile.mkdtemp(prefix='sdm-qt-torrent-'))
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QCoreApplication,QEvent,Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from database import DownloadDatabase
from engine_adapter import EngineAdapter
from torrent_adapter import TorrentAdapter
from ui import theme
from ui.main_window import MainWindow
from ui.engine_link import EngineLink
from utils import DEFAULT_SETTINGS
import test_torrent_engine as fixtures


def main():
    app=QApplication(sys.argv);theme.use('dark');theme.load_fonts();app.setFont(theme.base_font());app.setStyleSheet(theme.qss())
    fixture=fixtures.TorrentTests();fixture.setUp()
    class Database(DownloadDatabase):_instance=None
    database=Database(fixture.root/'ui.db')
    http=EngineAdapter(database,settings=dict(DEFAULT_SETTINGS,download_dir=str(fixture.root/'download')))
    (fixture.root/'download').mkdir()
    adapter=TorrentAdapter(http,native=fixture.engine)
    window=MainWindow();window.show();link=EngineLink(window,http,str(fixture.root/'download'))
    link.torrents.adapter=adapter
    def wait(predicate):
        end=time.monotonic()+20
        while time.monotonic()<end:
            app.processEvents()
            if predicate():return
            time.sleep(.01)
        raise AssertionError('Torrent UI/native transfer did not finish')
    try:
        source=fixture.root/'fixture.torrent';source.write_bytes(fixture.metadata)
        window.add_dialog.open_with(window,str(source))
        wait(lambda:bool(link.torrents.dialogs))
        dialog=next(iter(link.torrents.dialogs.values()))
        did=next(iter(adapter.records));job=adapter.records[did].job
        assert dialog.isVisible() and job.done==0
        assert not (job.folder/'fixture.bin').exists()
        dialog.list.setCurrentIndex(dialog.model.index(0,0))
        QTest.keyClick(dialog.list,Qt.Key.Key_Space);assert not dialog.now.isEnabled() and not dialog.queue.isEnabled()
        QTest.keyClick(dialog.list,Qt.Key.Key_Space);assert dialog.now.isEnabled()
        out=Path('build');out.mkdir(exist_ok=True);assert dialog.grab().save(str(out/'qt-torrent-dark.png'))
        dialog.now.click()
        wait(lambda:job.state=='downloading')
        job.handle.connect_peer(('127.0.0.1',fixture.seed.listen_port()))
        wait(lambda:job.state=='finished')
        wait(lambda:adapter.snapshot()[0].state.value=='finished')
        assert hashlib.sha256((job.folder/'fixture.bin').read_bytes()).digest()==hashlib.sha256(fixtures.BODY).digest()
        assert job.handle is None and job.upload_rate==0 and not fixture.engine.session.get_torrents()
        assert link.owner(did) is adapter
        from ui.torrent_dialog import TorrentDialog
        from PySide6.QtWidgets import QWidget
        started=time.monotonic()
        large=TorrentDialog(tuple((i,f'file-{i}.bin',100) for i in range(100000)),window)
        large.show();app.processEvents()
        assert large.model.rowCount()==100000
        assert len(large.findChildren(QWidget))<40,'file list must use native visible-row rendering'
        assert time.monotonic()-started<3,'100k file choices must not allocate 100k widgets'
        last=large.model.index(99999,0);large.list.setCurrentIndex(last)
        QTest.keyClick(large.list,Qt.Key.Key_Space)
        assert len(large.model.off)==1 and large.model.selected_size==9999900
        large.close();large.deleteLater()
        print('Real torrent UI selection -> local native swarm -> SHA/no seed and shared row owner OK.')
    finally:
        link.timer.stop();link.torrents.close();link.curl.close();http.close();window.close();window.deleteLater()
        QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete);app.processEvents();fixture.doCleanups()
if __name__=='__main__':main()
