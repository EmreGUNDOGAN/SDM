"""Copied cURL stays in memory; only opaque header refs reach the existing Add path."""
import threading
from urllib.parse import urlsplit,urlunsplit
from PySide6.QtCore import QObject,Signal


class CurlLink(QObject):
    found=Signal(int,str,object)

    def __init__(self,dialog):
        super().__init__(dialog)
        self.dialog=dialog
        self.request=None
        self.generation=0
        self.display=''
        self.found.connect(self._found)
        dialog.closed.connect(self.close)
        dialog.destroyed.connect(self.close)

    def close(self,*_):
        self.generation+=1
        if self.request is not None:self.request.close()
        self.request=None

    def probe(self,text):
        if not text.lstrip().lower().startswith(('curl ','curl.exe ')):
            if self.request is not None and text!=self.display:self.close()
            return False
        self.close()
        from curl_import import parse_curl
        try:
            request=parse_curl(text)
            if request.method not in ('GET','POST') or request.method=='GET' and request.body is not None:
                request.close()
                raise ValueError()
        except ValueError:
            self.dialog.url.blockSignals(True)
            self.dialog.url.clear()
            self.dialog.url.blockSignals(False)
            self.dialog.set_failed('', 'Bu cURL isteği desteklenmiyor; dosya GET ve POST istekleri kullanılabilir.')
            return True
        self.request=request
        parts=urlsplit(request.url)
        self.display=urlunsplit((parts.scheme,parts.netloc,parts.path,'',''))
        self.dialog.url.blockSignals(True)
        self.dialog.url.setText(self.display)
        self.dialog.url.blockSignals(False)
        self.dialog.typing.stop()
        if request.method == 'POST':
            from utils import extract_filename_from_url
            self.dialog.set_file(self.display,dict(filename=request.filename or extract_filename_from_url(request.url),
                                                  filesize=0,supports_ranges=False))
            return True  # only Hemen indir sends the POST; preview never repeats its body.
        self.dialog.set_loading()
        generation=self.generation
        def run():
            from download_engine import DownloadTask
            from pathlib import Path
            try:
                task=DownloadTask(0,request.url,Path(self.dialog.folder)/'curl-preview',headers_ref=request.headers_ref)
                ok=task.inspect_remote_file()
                metadata=dict(filename=request.filename or task.dest_path.name,filesize=task.filesize,
                              supports_ranges=task.supports_ranges) if ok else None
            except Exception:metadata=None
            try:self.found.emit(generation,self.display,metadata)
            except RuntimeError:pass
        threading.Thread(target=run,name='SDM-CurlPreview',daemon=True).start()
        return True

    def _found(self,generation,url,metadata):
        if generation!=self.generation or self.request is None:return
        if metadata is None:
            self.dialog.set_failed(url,'İstek doğrulanamadı; erişimi veya bağlantıyı kontrol et.')
        else:self.dialog.set_file(url,metadata)

    def transferred(self):
        # Accepted Add now owns this same ref; closing the dialog must not revoke it.
        if self.request is not None:self.request.headers_ref=None
        self.close()

    def command(self,choice,folder,connections):
        if self.request is None:return None
        return self.request.to_add(folder,file_name=choice.get('name') or self.request.filename,
                                   connections=connections,queue=choice.get('queue') or 'Ana kuyruk')
