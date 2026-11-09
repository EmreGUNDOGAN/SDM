"""One deliberate cURL POST from Qt; no preview/retry/redirect replay, body/headers never persisted."""
import base64
import hashlib
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
os.environ.setdefault('SDM_DATA_DIR',tempfile.mkdtemp(prefix='sdm-qt-post-'))
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QCoreApplication,QEvent
from PySide6.QtWidgets import QApplication
from database import DownloadDatabase
from engine_adapter import EngineAdapter
import engine_contract as c
from ui import theme
from ui.main_window import MainWindow
from ui.engine_link import EngineLink
from utils import DEFAULT_SETTINGS
BODY=b'POST response fixture'*100000
PRIVATE='synthetic-private-form'


def main():
    app=QApplication(sys.argv);theme.use('dark');theme.load_fonts();app.setFont(theme.base_font());app.setStyleSheet(theme.qss())
    seen=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def do_GET(self):
            seen.append(('GET',False));self.send_response(405);self.send_header('Content-Length','0');self.end_headers()
        def do_POST(self):
            payload=self.rfile.read(int(self.headers.get('Content-Length','0')))
            seen.append(('POST',payload==('private='+PRIVATE).encode() and self.headers.get('Cookie')==PRIVATE))
            if self.path.startswith('/redirect'):
                self.send_response(307);self.send_header('Location','http://127.0.0.2/never-forward-body')
                self.send_header('Content-Length','0');self.end_headers();return
            self.send_response(200);self.send_header('Content-Length',str(len(BODY)))
            self.send_header('Content-Type','application/octet-stream');self.send_header('Accept-Ranges','bytes')
            self.send_header('Digest','sha-256='+base64.b64encode(hashlib.sha256(BODY).digest()).decode());self.end_headers()
            try:
                for pos in range(0,len(BODY),65536):
                    self.wfile.write(BODY[pos:pos+65536]);time.sleep(.005)
            except (ConnectionError,OSError):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
    threading.Thread(target=server.serve_forever,daemon=True).start();origin=f'http://127.0.0.1:{server.server_port}'
    def wait(predicate):
        until=time.monotonic()+15
        while time.monotonic()<until:
            app.processEvents()
            if predicate():return
            time.sleep(.01)
        raise AssertionError('POST lifecycle did not finish')
    with tempfile.TemporaryDirectory() as folder:
        class Database(DownloadDatabase):_instance=None
        database=Database(Path(folder)/'fixture.db');engine=EngineAdapter(database,settings=dict(DEFAULT_SETTINGS,download_dir=folder))
        window=MainWindow();window.show();link=EngineLink(window,engine,folder)
        try:
            dialog=window.add_dialog
            raw=f"curl '{origin}/result.bin' -b '{PRIVATE}' --data-raw 'private={PRIVATE}'"
            dialog.open_with(window,raw)
            assert dialog.mode=='file' and not dialog.loading and not seen
            assert PRIVATE not in dialog.url.text()
            dialog.now.click()
            wait(lambda:bool(engine.snapshot()) and engine.snapshot()[0].state==c.State.FINISHED)
            row=engine.snapshot()[0];path=Path(row.folder)/row.file_name
            assert seen==[('POST',True)]
            assert hashlib.sha256(path.read_bytes()).digest()==hashlib.sha256(BODY).digest()
            assert PRIVATE not in json.dumps(database.get_all_downloads())
            assert PRIVATE not in repr(engine.drain())
            assert engine.records[row.download_id].body is None
            assert engine.submit(c.Start(row.download_id)).error_code==c.ErrorCode.UNSUPPORTED
            # A queued form body disappears across process restart; no silent empty POST or GET.
            dialog.open_with(window,raw.replace('/result.bin','/queued.bin'))
            dialog.queue.click()
            wait(lambda:len(database.get_all_downloads())==2)
            assert PRIVATE not in json.dumps(database.get_all_downloads())
            queued=max(v.download_id for v in engine.snapshot())
            link.timer.stop();engine.close()
            engine=EngineAdapter(database,settings=dict(DEFAULT_SETTINGS,download_dir=folder));link.adapter=engine;link.timer.start()
            assert engine.submit(c.Start(queued)).error_code==c.ErrorCode.LINK_EXPIRED
            assert seen==[('POST',True)]
            # Redirect responses are explicit failures, never a POST replay to another host.
            dialog.open_with(window,f"curl '{origin}/redirect.bin' -b '{PRIVATE}' --data-raw 'private={PRIVATE}'")
            dialog.now.click()
            wait(lambda:any(v.state==c.State.FAILED and v.file_name=='redirect.bin' for v in engine.snapshot()))
            assert seen==[('POST',True),('POST',True)]
            print('POST Qt: exactly one request, no preview, verified bytes, no persisted body, fresh-request required after restart; no redirect replay.')
        finally:
            link.curl.close();link.timer.stop();engine.close();window.close();window.deleteLater()
            QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete);app.processEvents()
    server.shutdown();server.server_close()
if __name__=='__main__':main()
