"""D2: the existing bounded, robots-aware scanner on the approved results page."""
import threading
from pathlib import PurePosixPath
from urllib.parse import urlsplit
from PySide6.QtCore import QObject,Signal
from ui.app_shell import scan_item


class ScanLink(QObject):
    completed=Signal(int,object)

    def __init__(self,window):
        super().__init__(window)
        self.page=window.scan
        self.stop=threading.Event()
        self.generation=0
        self.running=False
        self.page.set_items([])  # sample cards never appear as real search results.
        self.page.rescan.connect(self.start)
        self.completed.connect(self._completed)
        window.destroyed.connect(lambda *_:self.stop.set())

    def start(self):
        if self.running:return
        from stream_media import http_url
        url=self.page.source.text().strip()
        try:http_url(url)
        except ValueError:
            self.page.status.setText('Geçerli bir HTTP/HTTPS sayfa adresi gir.')
            return
        self.running=True
        self.stop.clear()
        self.generation+=1
        generation=self.generation
        self.page.again.setEnabled(False)
        self.page.set_items([])
        self.page.radar.set_scanning(True)
        self.page.status.setText('Site taranıyor… Aynı site, en çok iki seviye.')
        def run():
            from site_scan import scan
            try:found=scan(url,stopped=self.stop.is_set)
            except Exception:found=None  # never expose an exception with a signed URL or headers.
            if not self.stop.is_set():
                try:self.completed.emit(generation,found)
                except RuntimeError:pass  # application closed while a response was winding down.
        threading.Thread(target=run,name='SDM-SiteScan',daemon=True).start()

    def _completed(self,generation,found):
        if generation!=self.generation:return
        self.running=False
        self.page.again.setEnabled(True)
        self.page.radar.set_scanning(False)
        if found is None:
            self.page.status.setText('Site taranamadı; erişimi ve tarama iznini kontrol et.')
            return
        rows=[]
        for file in found:
            kind,_,ext,_,meta=scan_item(file.url)
            if file.mime.startswith('video/'):kind='video'
            elif file.mime.startswith('audio/'):kind='audio'
            elif file.mime.startswith('image/'):kind='img'
            suffix=PurePosixPath(file.name).suffix.lstrip('.').upper()
            rows.append((kind,file.name,suffix or ext,(file.size or 0)/1e6,
                         f'{file.mime or "dosya"} · {urlsplit(file.url).hostname}'))
        self.page.set_items(rows,[file.url for file in found])

    def close(self):
        self.stop.set()
