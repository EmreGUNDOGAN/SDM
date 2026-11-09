"""Real three-choice Qt dialog -> actual HTTP: cancel, rename, atomic overwrite and existing row."""
import hashlib
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
os.environ.setdefault('SDM_DATA_DIR',tempfile.mkdtemp(prefix='sdm-qt-destination-'))
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QCoreApplication,QEvent,QTimer
from PySide6.QtWidgets import QApplication
from database import DownloadDatabase
from engine_adapter import EngineAdapter
import engine_contract as c
from ui import theme
from ui.main_window import MainWindow
from ui.engine_link import EngineLink
from ui.destination_dialog import DestinationDialog
from utils import DEFAULT_SETTINGS
BODY=b'destination GUI bytes'*10000


def main():
    app=QApplication(sys.argv)
    theme.use('dark');theme.load_fonts();app.setFont(theme.base_font());app.setStyleSheet(theme.qss())
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def do_GET(self):
            first,last=0,len(BODY)-1;part=self.headers.get('Range')
            if part:
                left,right=part.removeprefix('bytes=').split('-');first=int(left or 0);last=min(int(right) if right else last,last)
            self.send_response(206 if part else 200);self.send_header('Content-Length',str(last-first+1))
            self.send_header('Content-Type','application/octet-stream');self.send_header('Accept-Ranges','bytes')
            if part:self.send_header('Content-Range',f'bytes {first}-{last}/{len(BODY)}')
            self.end_headers();self.wfile.write(BODY[first:last+1])
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
    threading.Thread(target=server.serve_forever,daemon=True).start()
    url=f'http://127.0.0.1:{server.server_port}/file.bin'
    def wait(predicate):
        until=time.monotonic()+10
        while time.monotonic()<until:
            app.processEvents()
            if predicate():return
            time.sleep(.01)
        raise AssertionError('Destination download timed out')
    def choose(key):
        dialog=next(w for w in app.topLevelWidgets() if isinstance(w,DestinationDialog) and w.isVisible())
        dialog.buttons[key].click()
    with tempfile.TemporaryDirectory() as folder:
        root=Path(folder)
        class Database(DownloadDatabase):_instance=None
        database=Database(root/'fixture.db');engine=EngineAdapter(database,settings=dict(DEFAULT_SETTINGS,download_dir=folder))
        window=MainWindow();window.show();link=EngineLink(window,engine,folder)
        try:
            for key in ('cancel','rename','overwrite'):
                path=root/(key+'.bin');path.write_bytes(b'original')
                QTimer.singleShot(50,lambda k=key:choose(k))
                reply=link.add(dict(url=url,mode='file',name=path.name,folder=folder),True)
                if key=='cancel':
                    assert not reply.ok and path.read_bytes()==b'original';continue
                assert reply.ok
                wait(lambda:any(v.download_id==reply.download_id and v.state==c.State.FINISHED for v in engine.snapshot()))
                row=next(v for v in engine.snapshot() if v.download_id==reply.download_id)
                output=Path(row.folder)/row.file_name
                assert hashlib.sha256(output.read_bytes()).digest()==hashlib.sha256(BODY).digest()
                assert output==path if key=='overwrite' else output!=path
                if key=='rename':assert path.read_bytes()==b'original'
            count=len(engine.snapshot())
            reply=link.add(dict(url=url,mode='file',name='overwrite.bin',folder=folder),False)
            assert not reply.ok and len(engine.snapshot())==count
            print('Actual conflict dialog: cancel preserves, rename keeps original, overwrite validates and replaces; existing record revealed.')
        finally:
            link.timer.stop();link.curl.close();engine.close();window.close();window.deleteLater()
            QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete);app.processEvents()
    server.shutdown();server.server_close()
if __name__=='__main__':main()
