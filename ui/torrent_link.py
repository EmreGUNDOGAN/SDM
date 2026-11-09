"""Lazy native torrent lifecycle beside the existing HTTP/media contract owners."""
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname
import threading
from PySide6.QtCore import QObject,Signal
import engine_contract as c


class TorrentLink(QObject):
    opened=Signal(object)
    def __init__(self,link):
        super().__init__(link.window)
        self.link=link;self.adapter=None;self.dialogs={}
        self.pending=[];self.closed=False;self.starting=False;self.created=None
        self.lock=threading.RLock()
        self.opened.connect(self._opened)
        if any(row.get('download_type')=='torrent' for row in link.adapter.database.get_all_downloads()):
            self.activate()
        link.window.destroyed.connect(self.close)

    def activate(self):
        with self.lock:
            if self.closed or self.adapter is not None or self.starting:return
            self.starting=True
        def initialize():
            try:
                from torrent_adapter import TorrentAdapter
                adapter=TorrentAdapter(self.link.adapter)
            except (ImportError,OSError,ValueError,RuntimeError):adapter=None
            with self.lock:
                if self.closed:
                    if adapter is not None:adapter.close()
                    return
                self.created=adapter
            try:self.opened.emit(adapter)
            except RuntimeError:
                if adapter is not None:adapter.close()
        threading.Thread(target=initialize,name='SDM-TorrentInit',daemon=True).start()

    def _opened(self,adapter):
        with self.lock:
            if self.closed:return
            self.created=None;self.adapter=adapter;self.starting=False
        if adapter is not None:
            self.link.adapter.settings['torrent_port']=adapter.native.port
            for name in ('pages','shell'):
                owner=getattr(self.link.window,name,None)
                if owner is not None:owner.settings['torrent_port']=adapter.native.port
        pending,self.pending=self.pending,[]
        for command in pending:self._submit(command)

    def _submit(self,command):
        try:reply=self.adapter.submit(command) if self.adapter is not None else None
        except (OSError,ValueError,RuntimeError):reply=None
        if reply is None or not reply.ok:
            shell=getattr(self.link.window,'shell',None)
            if shell:shell._say('Torrent açılamadı','Dosyayı ve torrent desteğinin kurulu olduğunu kontrol et.')

    def probe(self,text):
        source=text.strip()
        if source.startswith('file:'):
            parsed=urlsplit(source)
            if parsed.netloc not in ('','localhost'):return False
            source=url2pathname(parsed.path)
        magnet=source.startswith('magnet:?')
        if not magnet and not source.lower().endswith('.torrent'):return False
        command=c.AddTorrent(source,self.link.folder)
        self.link.window.add_dialog.close_dialog()
        if self.adapter is None:
            if not self.closed:
                self.pending.append(command);self.activate()
        else:self._submit(command)
        return True

    def files(self,event):
        from ui.torrent_dialog import TorrentDialog
        did=event.env.download_id
        if did in self.dialogs:return
        dialog=TorrentDialog(event.files,self.link.window);self.dialogs[did]=dialog
        dialog.chosen.connect(lambda selected,start:self.choose(did,selected,start))
        dialog.finished.connect(lambda _:self._closed(did,dialog.accepted_choice))
        dialog.destroyed.connect(lambda *_:self._closed(did,dialog.accepted_choice,True))
        dialog.open()

    def choose(self,did,selected,start):
        reply=self.adapter.submit(c.SelectTorrent(did,selected))
        if reply.ok and start:self.adapter.submit(c.Start(did))

    def _closed(self,did,accepted,destroyed=False):
        dialog=self.dialogs.pop(did,None)
        if dialog is None:return
        if not accepted and self.adapter is not None and not self.closed:self.adapter.submit(c.Remove(did,False))
        if not destroyed:dialog.deleteLater()

    def close(self,*_):
        with self.lock:
            if self.closed:return
            self.closed=True;self.pending=[]
            adapter=self.adapter or self.created
            self.adapter=None;self.created=None
        if adapter is not None:adapter.close()
