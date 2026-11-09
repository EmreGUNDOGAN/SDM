"""Real copied GET cURL -> Qt preview/decision -> HTTP bytes, headers and SHA; no secrets persisted."""
import hashlib
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
os.environ.setdefault('SDM_DATA_DIR',tempfile.mkdtemp(prefix='sdm-qt-curl-'))
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QCoreApplication,QEvent
from PySide6.QtWidgets import QApplication
from database import DownloadDatabase
from engine_adapter import EngineAdapter
import engine_contract as c
from ui import theme
from ui.main_window import MainWindow
from ui.engine_link import EngineLink
from secret_headers import STORE
from utils import DEFAULT_SETTINGS

BODY=b'curl GUI fixture'*65536
PRIVATE='synthetic-session-fixture'


def main():
    app=QApplication(sys.argv)
    theme.use('dark');theme.load_fonts();app.setFont(theme.base_font());app.setStyleSheet(theme.qss())
    seen=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def do_GET(self):
            seen.append((self.headers.get('Cookie'),self.headers.get('X-Fixture')))
            if seen[-1]!=(PRIVATE,PRIVATE):
                self.send_response(403);self.send_header('Content-Length','0');self.end_headers();return
            start,end=0,len(BODY)-1
            ranged=self.headers.get('Range')
            if ranged:
                first,last=ranged.removeprefix('bytes=').split('-');start=int(first or 0);end=min(int(last) if last else end,end)
            payload=BODY[start:end+1]
            self.send_response(206 if ranged else 200)
            self.send_header('Content-Type','application/octet-stream');self.send_header('Content-Length',str(len(payload)))
            self.send_header('Content-Disposition','attachment; filename="curl.bin"');self.send_header('Accept-Ranges','bytes')
            if ranged:self.send_header('Content-Range',f'bytes {start}-{end}/{len(BODY)}')
            self.end_headers();self.wfile.write(payload)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
    threading.Thread(target=server.serve_forever,daemon=True).start()
    origin=f'http://127.0.0.1:{server.server_port}'
    def wait(predicate):
        until=time.monotonic()+15
        while time.monotonic()<until:
            app.processEvents()
            if predicate():return
            time.sleep(.01)
        raise AssertionError('cURL GUI request did not finish')
    with tempfile.TemporaryDirectory() as folder:
        class Database(DownloadDatabase):_instance=None
        database=Database(Path(folder)/'fixture.db')
        engine=EngineAdapter(database,settings=dict(DEFAULT_SETTINGS,download_dir=folder))
        window=MainWindow();window.show();link=EngineLink(window,engine,folder)
        try:
            dialog=window.add_dialog
            raw=f"curl '{origin}/file?temporary={PRIVATE}' -H 'X-Fixture: {PRIVATE}' -b '{PRIVATE}' --compressed"
            dialog.open_with(window,raw)
            wait(lambda:dialog.mode=='file' and not dialog.loading)
            assert PRIVATE not in dialog.url.text() and not dialog.url.text().startswith('curl')
            ref=link.curl.request.headers_ref
            dialog.now.click()
            wait(lambda:len(engine.snapshot())==1 and engine.snapshot()[0].state==c.State.FINISHED)
            row=engine.snapshot()[0];path=Path(row.folder)/row.file_name
            assert hashlib.sha256(path.read_bytes()).digest()==hashlib.sha256(BODY).digest()
            assert PRIVATE not in json.dumps(database.get_all_downloads())
            assert STORE.get(ref,'127.0.0.1')=={} and link.curl.request is None
            count=len(seen)
            dialog.open_with(window,f"curl '{origin}/file' -X PUT --data-raw 'private={PRIVATE}'")
            assert len(seen)==count and link.curl.request is None
            assert PRIVATE not in dialog.url.text()
            print('GET cURL: actual Qt preview/start, host-bound headers, exact SHA and no secret persistence OK; POST explicitly refused.')
        finally:
            link.curl.close();link.timer.stop();engine.close();window.close();window.deleteLater()
            QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete);app.processEvents()
    server.shutdown();server.server_close()

if __name__=='__main__':main()
