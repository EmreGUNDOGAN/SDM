"""D2: the existing bounded, robots-aware scanner on the approved results page."""
import threading
from pathlib import PurePosixPath
from urllib.parse import urlsplit
from PySide6.QtCore import QObject,Signal
from ui.app_shell import scan_item


class ScanLink(QObject):
    completed=Signal(int,object)
    size_ready=Signal(int,int,float)

    def __init__(self,window):
        super().__init__(window)
        self.page=window.scan
        self.stop=threading.Event()
        self.generation=0
        self.size_gen=0
        self.running=False
        self.page.set_items([])  # sample cards never appear as real search results.
        self.page.rescan.connect(self.start)
        self.completed.connect(self._completed)
        self.size_ready.connect(self._size_ready)
        window.destroyed.connect(lambda *_:self.stop.set())

    def probe_sizes(self,urls):
        """2.0.10 O: bounded, SSRF-safe, cookie-less HEAD size probe for browser batch links (max 4 workers)."""
        self.size_gen+=1
        gen=self.size_gen
        targets=[(i,u) for i,u in enumerate(urls[:48]) if isinstance(u,str) and u.startswith(('http://','https://'))]
        if not targets:
            return
        def worker():
            from concurrent.futures import ThreadPoolExecutor
            from stream_media import StreamSession, http_url
            def one(pair):
                idx,url=pair
                if self.stop.is_set() or gen!=self.size_gen:
                    return
                try:
                    http_url(url)
                    sess=StreamSession({'User-Agent':'SDM'},initial=1,stopped=self.stop.is_set)
                    resp=sess.request('HEAD',url,timeout=5,allow_redirects=False)
                    try:
                        cl=int(resp.headers.get('Content-Length') or 0)
                    finally:
                        resp.close()
                    if cl>0 and not self.stop.is_set() and gen==self.size_gen:
                        try:self.size_ready.emit(gen,idx,cl/1e6)
                        except RuntimeError:pass
                except Exception:
                    pass
            with ThreadPoolExecutor(max_workers=4,thread_name_prefix='SDM-Head') as pool:
                list(pool.map(one,targets))
        threading.Thread(target=worker,name='SDM-ScanSizes',daemon=True).start()

    def _size_ready(self,gen,idx,mb):
        if gen==self.size_gen:
            self.page.update_size(idx,mb)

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
