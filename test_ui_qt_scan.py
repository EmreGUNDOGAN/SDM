"""D2 real site -> Qt cards -> selected native download -> exact SHA, isolated profile."""
import hashlib
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace,MethodType
os.environ.setdefault('SDM_DATA_DIR',tempfile.mkdtemp(prefix='sdm-qt-scan-'))
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QCoreApplication,QEvent
from PySide6.QtWidgets import QApplication,QPushButton
from database import DownloadDatabase
from engine_adapter import EngineAdapter
import engine_contract as c
from ui import theme
from ui.main_window import MainWindow
from ui.engine_link import EngineLink
from ui.app_shell import Shell
from ui.scan_link import ScanLink
from utils import DEFAULT_SETTINGS

BODY=b'SDM public scan fixture'+bytes(range(256))*256


def main():
    app=QApplication(sys.argv)
    theme.use('dark');theme.load_fonts();app.setFont(theme.base_font());app.setStyleSheet(theme.qss())
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def do_GET(self):
            pages={'/':b'<a href="/one/">level one</a><a href="https://outside.invalid/file.pdf">outside</a>',
                   '/one/':b'<a href="/report.pdf">report</a><a href="/two/">level two</a>',
                   '/two/':b'<a href="/hidden.pdf">must stay hidden at level three</a>'}
            if self.path=='/robots.txt':body=b'';code=404;mime='text/plain'
            elif self.path=='/report.pdf':body=BODY;code=200;mime='application/pdf'
            else:body=pages.get(self.path,b'');code=200;mime='text/html'
            start,end=0,len(body)-1
            ranged=self.headers.get('Range')
            if ranged and body:
                first,last=ranged.removeprefix('bytes=').split('-')
                start=int(first or 0);end=min(int(last) if last else end,end);code=206
            payload=body[start:end+1]
            self.send_response(code);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(payload)))
            self.send_header('Accept-Ranges','bytes')
            if ranged and body:self.send_header('Content-Range',f'bytes {start}-{end}/{len(body)}')
            self.end_headers();self.wfile.write(payload)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
    threading.Thread(target=server.serve_forever,daemon=True).start()
    origin=f'http://127.0.0.1:{server.server_port}'
    os.environ.update(SDM_TEST_MODE='1',SDM_TEST_STREAM_ORIGIN=origin)
    def wait(predicate,seconds=15):
        until=time.monotonic()+seconds
        while time.monotonic()<until:
            app.processEvents()
            if predicate():return
            time.sleep(.01)
        raise AssertionError('Site scan/download timed out')
    with tempfile.TemporaryDirectory() as folder:
        root=Path(folder)
        class Database(DownloadDatabase):_instance=None
        database=Database(root/'fixture.db')
        engine=EngineAdapter(database,settings=dict(DEFAULT_SETTINGS,download_dir=folder))
        window=MainWindow();window.show()
        link=EngineLink(window,engine,folder)
        scanner=ScanLink(window)
        owner=SimpleNamespace(window=window,link=link)
        owner.auto_start=MethodType(Shell.auto_start,owner)  # use the real current shell policy.
        window.scan.add_selected.connect(lambda ids:Shell._scan_selected(owner,ids))
        try:
            window.rail.select('scan')
            assert window.scan.items==[]
            window.scan.source.setText(origin+'/');window.scan.again.click()
            assert scanner.running and not window.scan.again.isEnabled()
            wait(lambda:not scanner.running)
            assert window.scan.urls==[origin+'/report.pdf'],window.scan.urls
            assert window.scan.items[0][1]=='report.pdf'
            assert abs(window.scan.items[0][3]-len(BODY)/1e6)<.000001
            window.scan.select_visible()
            next(b for b in window.scan.findChildren(QPushButton) if b.text()=='Kuyruğa ekle').click()
            wait(lambda:len(engine.snapshot())==1 and engine.snapshot()[0].state==c.State.FINISHED)
            row=engine.snapshot()[0];path=Path(row.folder)/row.file_name
            assert hashlib.sha256(path.read_bytes()).digest()==hashlib.sha256(BODY).digest()
            assert window.rail.buttons['queue'].isChecked(), 'selected downloads must reveal the queue'
            print('Site scan -> actual Qt cards and selection -> native HTTP download/SHA OK; outside/deeper links absent.')
        finally:
            scanner.close();link.timer.stop();engine.close();window.close();window.deleteLater()
            QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete);app.processEvents()
    server.shutdown();server.server_close()

if __name__=='__main__':main()
