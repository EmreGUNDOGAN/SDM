"""Native torrent jobs behind the existing contract; private sources stay in memory."""
from collections import deque
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import threading
import time
import libtorrent as lt
import engine_contract as c
from archive_tools import safe_member
from engine_adapter import MESSAGES
from media_adapter import shared_ids
from torrent_engine import TorrentEngine
from utils import ensure_config_dir

STATES={'queued':c.State.QUEUED,'probing':c.State.PROBING,'selecting':c.State.PAUSED,
        'downloading':c.State.DOWNLOADING,'pausing':c.State.DOWNLOADING,'paused':c.State.PAUSED,
        'finishing':c.State.VERIFYING,'finished':c.State.FINISHED,'cancelled':c.State.CANCELLED,'failed':c.State.FAILED}
LEGACY={c.State.QUEUED:'Kuyrukta',c.State.PROBING:'İndiriliyor',c.State.DOWNLOADING:'İndiriliyor',
        c.State.VERIFYING:'İndiriliyor',c.State.PAUSED:'Duraklatıldı',c.State.FINISHED:'Tamamlandı',
        c.State.CANCELLED:'İptal Edildi',c.State.FAILED:'Hata'}

@dataclass
class _Record:
    job: object
    name: str
    run: int=0
    seq: int=0
    state: c.State=c.State.QUEUED
    selected: tuple | None=None
    pending: object=None
    files_sent: bool=False
    started: float=0
    saved: float=0
    progress_at: float=0
    priority_at: float=0
    removing: bool=False


class TorrentAdapter:
    def __init__(self,engine,*,native=None):
        self.engine=engine;self.database=engine.database;self.reserve_id=shared_ids(engine)
        self.native=native or TorrentEngine(engine.settings)
        self.native.admit=lambda job:engine.reserve_external(('torrent',job.download_id),job.queue)
        self.native.release=lambda job:engine.release_external(('torrent',job.download_id))
        self.native.limits_enabled=engine._limits_enabled
        from transfer_control import GLOBAL_LIMITER
        self.native.limited=lambda job:engine._limits_enabled() and bool(GLOBAL_LIMITER.rate or engine.queue_limiters[job.queue].rate or job.speed_limit)
        def consume(job,size):
            stopped=lambda:self.native.stopped.is_set() or job.state in ('cancelled','failed','paused','pausing','selecting')
            engine.queue_limiters[job.queue].consume(size,stopped)
            GLOBAL_LIMITER.consume(size,stopped)
        self.native.consume=consume
        self.lock=threading.RLock();self.records={};self.events=deque();self.event_lock=threading.Lock();self.closed=False
        self.cache=ensure_config_dir()/'torrents';self.cache.mkdir(exist_ok=True)
        self._restore()
        self.views=self._snapshot()
        self.stop=threading.Event()
        self.thread=threading.Thread(target=self._loop,name='SDM-TorrentAdapter',daemon=True)
        self.thread.start()

    def _env(self,record):
        record.seq+=1
        return c.Envelope(record.job.download_id,record.run,record.seq)

    def _save(self,record):
        job=record.job;path=self.cache/f'{job.download_id}.torrent'
        if not path.exists():return
        options=dict(selected=record.selected,files=job.files,metadata_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        self.database.set_options(job.download_id,{'torrent':options})

    def _restore(self):
        for row in self.database.get_all_downloads():
            if row.get('download_type')!='torrent':continue
            did=row['id'];path=self.cache/f'{did}.torrent'
            try:
                options=json.loads(row.get('options_json') or '{}')['torrent']
                if hashlib.sha256(path.read_bytes()).hexdigest()!=options['metadata_sha256']:raise ValueError()
                job=self.native.add(did,str(path),Path(row['filepath']).parent,queue=row.get('queue_name','Ana kuyruk'))
                job.selected=tuple(options['selected']) if options.get('selected') is not None else None
                job.files=tuple(tuple(item) for item in options.get('files',()))
                job.allow_existing=True;job.state='finished' if row['status']=='Tamamlandı' else 'paused'
                job.done=row['downloaded_bytes'];job.total=row['filesize']
                self.records[did]=_Record(job,row['filename'],state=STATES[job.state],selected=job.selected,files_sent=job.selected is not None)
            except (OSError,ValueError,KeyError,TypeError):
                # Corrupt/missing metadata stays visible and removable, never silently disappears.
                job=self.native.add(did,str(path),Path(row['filepath']).parent,queue=row.get('queue_name','Ana kuyruk'))
                job.state='failed'
                self.records[did]=_Record(job,row['filename'],state=c.State.FAILED,files_sent=True)

    def submit(self,command):
        with self.lock:
            try:
                reply=self._command(command)
                self.views=self._snapshot()
                return reply
            except (ValueError,TypeError,RuntimeError,OSError):
                return c.Reply(False,error_code=c.ErrorCode.INVALID_ARGUMENT)

    def _command(self,command):
        if self.closed:return c.Reply(False,error_code=c.ErrorCode.BUSY)
        if isinstance(command,c.SetUploadLimit) and command.download_id is None:
            # 2.0.2 tray "Gönderme hızı": every torrent; kept in settings by the caller.
            if type(command.bytes_per_sec) is not int or command.bytes_per_sec<0:raise ValueError()
            self.native.set_upload_rate(command.bytes_per_sec);return c.Reply(True)
        if isinstance(command,c.AddTorrent):
            if not isinstance(command.source,str) or not command.folder or command.queue not in self.native.queues:raise ValueError()
            did=self.reserve_id();job=self.native.add(did,command.source,command.folder,command.queue)
            job.metadata_only=True
            name='Torrent · bilgiler alınıyor'
            self.database.add_download('magnet:',name,str(job.folder/name),download_type='torrent',
                                       category='Diğer',headers={},status='Kuyrukta',download_id=did)
            self.database.set_queue(did,command.queue)
            record=self.records[did]=_Record(job,name)
            record.run=1;record.started=time.monotonic()
            self._emit(c.StateChanged(self._env(record),c.State.QUEUED))
            job.start()
            return c.Reply(True,did,1)
        did=getattr(command,'download_id',None);record=self.records.get(did)
        if record is None:return c.Reply(False,error_code=c.ErrorCode.UNKNOWN_DOWNLOAD)
        job=record.job
        if record.removing:return c.Reply(False,did,error_code=c.ErrorCode.BUSY)
        if isinstance(command,c.SelectTorrent):
            choices=tuple(command.selected)
            allowed={i for i,_,_ in job.files}
            if not choices or any(type(i) is not int for i in choices) or not set(choices)<=allowed:raise ValueError()
            if job.configured:return c.Reply(False,did,error_code=c.ErrorCode.UNSUPPORTED)
            record.selected=choices;job.selected=choices;job.metadata_only=False;self._save(record)
        elif isinstance(command,c.Start):
            if record.selected is None or job.state in ('finished','failed'):return c.Reply(False,did,error_code=c.ErrorCode.UNSUPPORTED)
            if job.state=='cancelled':
                cached=self.cache/f'{did}.torrent'
                options=json.loads((self.database.get_download(did) or {}).get('options_json') or '{}').get('torrent',{})
                if hashlib.sha256(cached.read_bytes()).hexdigest()!=options.get('metadata_sha256'):
                    return c.Reply(False,did,error_code=c.ErrorCode.CHECKSUM_MISMATCH)
                job.source=str(cached)
            if job.wanted:return c.Reply(True,did,record.run)
            record.run+=1;record.seq=0;record.started=time.monotonic();record.state=c.State.QUEUED
            self._emit(c.StateChanged(self._env(record),c.State.QUEUED))
            job.start(record.selected)
        elif isinstance(command,c.Pause):
            if job.state in ('paused','selecting','finished','failed','cancelled'):return c.Reply(False,did,error_code=c.ErrorCode.UNSUPPORTED)
            job.pause()
        elif isinstance(command,(c.Cancel,c.Remove)):
            if isinstance(command,c.Cancel) and job.state in ('paused','selecting','finished','failed','cancelled'):
                return c.Reply(False,did,error_code=c.ErrorCode.UNSUPPORTED)
            # Native pause acknowledgement closes disk writers before any deletion.
            record.pending=command
            if job.handle is not None and job.state not in ('paused','selecting','finished','failed','cancelled'):
                job.pause()
            else:self._pending(record)
        elif isinstance(command,(c.SetSpeedLimit,c.SetUploadLimit)):
            # 2.0.2 row menu: this torrent only; the native loop applies it on its next pass.
            if type(command.bytes_per_sec) is not int or command.bytes_per_sec<0:raise ValueError()
            if isinstance(command,c.SetSpeedLimit):job.speed_limit=command.bytes_per_sec
            else:job.upload_limit=command.bytes_per_sec
            self.native.changed.set()
        elif isinstance(command,c.SetQueue):
            if command.queue not in self.native.queues:raise ValueError()
            job.queue=command.queue;self.database.set_queue(did,command.queue)
        else:return c.Reply(False,did,error_code=c.ErrorCode.UNSUPPORTED)
        return c.Reply(True,did,record.run)

    def removal_paths(self,did):
        with self.lock:
            record=self.records.get(did)
            if record is None:return []
            folder,files,selected=record.job.folder,record.job.files,record.selected
        return [safe_member(folder,name) for index,name,_ in files if selected is not None and index in selected]

    def _pending(self,record):
        job=record.job;command=record.pending;record.pending=None
        if command is None:return
        previous=job.state
        job.cancel()
        if isinstance(command,c.Remove):
            if command.delete_files:
                record.removing=True
                threading.Thread(target=self._delete_payload, args=(record,previous),daemon=True,
                                 name='SDM-TorrentRemove').start()
            else:
                self.database.delete_download(job.download_id)
                self._removed(record,False)

    def _delete_payload(self,record,previous):
        job=record.job
        try:
            from file_removal import pending_delete
            from owned_folders import cleanup_files
            paths=self.removal_paths(job.download_id)
            with pending_delete(paths):self.database.delete_download(job.download_id)
            cleanup_files(paths)
        except (OSError,RuntimeError):
            with self.lock:
                job.state=previous
                record.removing=False
                self._emit(c.RemoveFailed(job.download_id,c.ErrorCode.DISK_ERROR,MESSAGES[c.ErrorCode.DISK_ERROR]))
            return
        with self.lock:self._removed(record,True)

    def _removed(self,record,deleted):
        self.records.pop(record.job.download_id,None)
        self.views=self._snapshot()
        try:(self.cache/f'{record.job.download_id}.torrent').unlink(missing_ok=True)
        except OSError:pass
        self._emit(c.Removed(record.job.download_id,deleted))

    def _metadata(self,record):
        job=record.job;info=job.handle.torrent_file() if job.handle is not None else lt.torrent_info((self.cache/f'{job.download_id}.torrent').read_bytes())
        metadata=lt.create_torrent(info).generate()
        clean={key:value for key,value in metadata.items() if key in (b'info',b'piece layers')}
        path=self.cache/f'{job.download_id}.torrent';temporary=path.with_suffix('.tmp')
        with temporary.open('wb') as output:
            output.write(lt.bencode(clean));output.flush();os.fsync(output.fileno())
        os.replace(temporary,path)
        # No tracker URLs/passkeys/webseeds are persisted. Native public DHT can rediscover peers on reopen.
        record.name=Path(info.name()).name
        self.database.update_download_metadata(job.download_id,record.name,str(job.folder/record.name),
                                               sum(size for _,_,size in job.files),'Diğer')
        self._save(record);record.files_sent=True
        self._emit(c.TorrentFiles(self._env(record),job.files))
        self._emit(c.Probed(self._env(record),record.name,sum(size for _,_,size in job.files),True))

    def _poll(self):
        with self.lock:
            self.native.settings.update(self.engine.settings)
            self.native.queues=dict(self.engine.queues)
            from transfer_control import GLOBAL_LIMITER
            self.native.session.apply_settings({'download_rate_limit':GLOBAL_LIMITER.rate if self.engine._limits_enabled() else 0})
            for record in list(self.records.values()):
                if record.removing:continue
                job=record.job;now=time.monotonic()
                if job.wanted and job.state=='queued' and now-record.priority_at>=.25:
                    row=self.database.get_download(job.download_id) or {}
                    job.priority=row.get('priority',0);record.priority_at=now
                if job.files and not record.files_sent:
                    try:self._metadata(record)
                    except (OSError,RuntimeError,ValueError):
                        with self.native.lock:self.native._remove(job)
                        job.state='failed';job.wanted=False
                if record.pending is not None and job.state in ('paused','selecting','finished','failed','cancelled'):
                    self._pending(record)
                    if job.download_id not in self.records or record.removing:continue
                state=STATES[job.state]
                changed=state!=record.state
                if changed:
                    record.state=state
                    self.database.update_download_status(job.download_id,LEGACY[state],completed=state==c.State.FINISHED)
                    if state==c.State.FINISHED:
                        self._emit(c.Finished(self._env(record),str(job.folder/record.name),job.total,
                                                      now-record.started,True))
                    elif state==c.State.FAILED:
                        self._emit(c.Failed(self._env(record),c.ErrorCode.PROTOCOL_ERROR,
                                                   MESSAGES[c.ErrorCode.PROTOCOL_ERROR],c.NextAction.NONE))
                    else:self._emit(c.StateChanged(self._env(record),state,job.done,job.total or None))
                if now-record.progress_at>=.25 and state in (c.State.DOWNLOADING,c.State.VERIFYING):
                    record.progress_at=now
                    peers=job.handle.status().num_peers if job.handle is not None else 0
                    self._emit(c.Progress(self._env(record),job.done,job.total or None,job.download_rate,
                        (job.total-job.done)/job.download_rate if job.download_rate else None,peers,peers))
                if changed or now-record.saved>=2 and state in (c.State.DOWNLOADING,c.State.VERIFYING):
                    self.database.update_download_progress(job.download_id,job.done,job.total);record.saved=now
            self.views=self._snapshot()

    def _snapshot(self):
        with self.lock:
            return tuple(c.DownloadView(r.job.download_id,r.run,r.seq,r.state,r.name,str(r.job.folder),'Torrent',
                                        r.job.total or None,r.job.done,r.job.queue,
                                        c.ErrorCode.PROTOCOL_ERROR if r.state==c.State.FAILED else None,
                                        torrent=True,upload_bps=r.job.upload_rate,peers=r.job.peers,
                                        peers_known=r.job.peers_known) for r in self.records.values())

    def _emit(self,event):
        with self.event_lock:self.events.append(event)

    def _loop(self):
        while not self.stop.wait(.05):
            try:self._poll()
            except Exception:
                # Native/cache/SQLite failures never turn into a callback traceback with private sources.
                self.native.close()
                with self.lock:
                    for record in self.records.values():
                        if record.state in (c.State.FINISHED,c.State.CANCELLED):continue
                        record.state=c.State.FAILED
                        self._emit(c.Failed(self._env(record),c.ErrorCode.INTERNAL_ERROR,
                                           MESSAGES[c.ErrorCode.INTERNAL_ERROR],c.NextAction.NONE))
                    self.views=self._snapshot()
                    self.closed=True
                return

    def snapshot(self):return self.views

    def drain(self):
        with self.event_lock:
            output=tuple(self.events);self.events.clear();return output

    def close(self):
        self.stop.set()
        if threading.current_thread() is not self.thread:self.thread.join(5)
        if self.thread.is_alive():raise TimeoutError('Torrent kayıt işçisi henüz durmadı.')
        self.closed=True;self.native.close()
