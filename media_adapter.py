"""F1b · video and MP3 (yt-dlp) downloads behind engine_contract, beside engine_adapter (direct files only).

Each Start is a new run of today's VideoDownloadTask. Its callbacks arrive on worker threads and become contract
events in one queue; drain() hands them to the UI thread. Rows are download_type 'video' in the shared database.
Ids come from the engine adapter's counter, so a video row never takes an id a direct download already holds.
A terminal PAUSED/CANCELLED is published only after joining the worker."""
from __future__ import annotations

import json
import os
import threading
import time
from collections import deque
from pathlib import Path
from urllib.parse import urlsplit

import engine_contract as c
from database import DownloadDatabase
from engine_adapter import MESSAGES
from file_tools import AUDIO_BITRATES
from music import AUDIO_CODECS
from music_album import video_task

STATUS = {'Bekliyor': c.State.QUEUED, 'Kuyrukta': c.State.QUEUED, 'İndiriliyor': c.State.DOWNLOADING,
          'Dönüştürülüyor': c.State.VERIFYING, 'Duraklatıldı': c.State.PAUSED, 'İptal Edildi': c.State.CANCELLED,
          'Tamamlandı': c.State.FINISHED, 'Hata': c.State.FAILED}
LEGACY = {c.State.QUEUED: 'Kuyrukta', c.State.PAUSED: 'Duraklatıldı', c.State.CANCELLED: 'İptal Edildi',
          c.State.FINISHED: 'Tamamlandı', c.State.FAILED: 'Hata'}
TERMINAL = (c.State.PAUSED, c.State.CANCELLED, c.State.FINISHED, c.State.FAILED)
PROGRESS_GAP = 0.25  # contract: at most one Progress per download every 250 ms


def shared_ids(engine):
    """engine_adapter keeps its next id in memory and inserts rows later; take ids from the same counter."""
    def reserve():
        with engine.condition:
            did = engine.next_id
            engine.next_id += 1
            return did
    return reserve


class _Media:
    def __init__(self, did, url, path, size, done, state, queue, options, connections):
        self.did, self.url, self.path, self.size, self.done = did, url, Path(path), size, done
        self.state, self.queue, self.options, self.connections = state, queue, options, connections
        self.run_id = self.seq = 0
        self.task = None
        self.removing = None
        self.stopping_run = None
        self.started = 0.0


class MediaAdapter:
    def __init__(self, database=None, reserve_id=None, clock=time.monotonic, *, engine=None):
        self.database = database or DownloadDatabase()
        self.clock = clock
        self.engine = engine
        if reserve_id is None:
            counter = [self.database.last_download_id()]

            def reserve_id():
                counter[0] += 1
                return counter[0]
        self.reserve_id = reserve_id
        self.lock = threading.RLock()  # task.start() reports synchronously while submit() holds it
        self.records = {}
        self.events = deque()
        self.pending = {}  # download id -> newest Progress not yet handed out
        self.last_progress = {}
        for row in self.database.get_all_downloads():
            if row.get('download_type') != 'video':
                continue
            state = STATUS.get(row['status'], c.State.PAUSED)
            if state not in (c.State.FINISHED, c.State.CANCELLED, c.State.FAILED):
                state = c.State.PAUSED
            self.records[row['id']] = _Media(row['id'], row['url'], row['filepath'], row['filesize'] or None,
                                             row['downloaded_bytes'], state, row.get('queue_name', 'Ana kuyruk'),
                                             json.loads(row.get('options_json') or '{}'), row['num_connections'])

    # ---- commands ----
    def submit(self, command):
        with self.lock:
            try:
                return self._command(command)
            except ValueError:
                return c.Reply(False, error_code=c.ErrorCode.INVALID_ARGUMENT)
            except OSError:
                return c.Reply(False, error_code=c.ErrorCode.DISK_ERROR)

    def _command(self, command):
        if isinstance(command, c.AddMedia):
            return self._add(command)
        record = self.records.get(getattr(command, 'download_id', None))
        if record is None:
            return c.Reply(False, error_code=c.ErrorCode.UNKNOWN_DOWNLOAD)
        if record.removing is not None:
            return c.Reply(False, record.did, error_code=c.ErrorCode.UNSUPPORTED)
        active = record.task is not None and record.state not in TERMINAL
        if isinstance(command, c.Start):
            if record.state == c.State.FINISHED or active:
                return c.Reply(False, record.did, error_code=c.ErrorCode.UNSUPPORTED)
            record.run_id += 1
            record.seq, record.started, record.state = 0, self.clock(), c.State.QUEUED
            record.task = self._task(record)
            record.task.start()
            return c.Reply(True, record.did, run_id=record.run_id)
        if isinstance(command, (c.Pause, c.Cancel)):
            if not active:
                return c.Reply(False, record.did, error_code=c.ErrorCode.UNSUPPORTED)
            record.task.pause() if isinstance(command, c.Pause) else record.task.cancel()
            return c.Reply(True, record.did)
        if isinstance(command, c.Remove):
            return self._remove(record, command.delete_files, active)
        if isinstance(command, c.SetQueue):
            if (not isinstance(command.queue, str) or not command.queue
                    or self.engine is not None and command.queue not in self.engine.queues):
                raise ValueError('queue')
            record.queue = command.queue
            self.database.set_queue(record.did, command.queue)
            return c.Reply(True, record.did)
        if isinstance(command, c.ChangeUrl):
            if active or record.state == c.State.FINISHED:
                return c.Reply(False, record.did, error_code=c.ErrorCode.UNSUPPORTED)
            from stream_media import http_url, stream_spec
            new_url = http_url(command.url)
            if record.options.get('stream'):
                spec, _ = stream_spec(new_url, record.options['stream'].get('page_url'), record.options['stream'].get('kind'))
                record.options['stream'] = spec
            record.url = new_url
            self.database.update_adapter_source(record.did, new_url, record.connections, record.options)
            return c.Reply(True, record.did)
        return c.Reply(False, record.did, error_code=c.ErrorCode.UNSUPPORTED)

    def _add(self, command):
        if self.engine is not None and command.queue not in self.engine.queues:
            raise ValueError('queue')
        if (urlsplit(command.url).scheme not in ('http', 'https')
                or self.engine is None and not os.path.isdir(command.folder)):
            raise ValueError('url/folder')
        if command.audio_codec not in (None, *AUDIO_CODECS) or (command.audio_codec == 'mp3') != (
                command.audio_bitrate in AUDIO_BITRATES):
            raise ValueError('audio')
        if (command.start_s is None) != (command.end_s is None):
            raise ValueError('section')
        from video_downloader import SUBTITLE_LANG
        if not isinstance(command.subtitles, tuple) or command.subtitles and (
                command.audio_codec is not None or len(command.subtitles) > 8
                or not all(isinstance(lang, str) and SUBTITLE_LANG.fullmatch(lang) for lang in command.subtitles)):
            raise ValueError('subtitles')
        if command.entries:
            from music_album import validate_entries
            validate_entries(list(command.entries))
            if command.audio_codec is None or command.stream_kind:
                raise ValueError('list')
        if command.file_name is not None:
            from utils import clean_filename
            if (not isinstance(command.file_name, str) or not command.file_name.strip()
                    or command.file_name != clean_filename(command.file_name)
                    or command.file_name in ('.', '..')):
                raise ValueError('file_name')
        audio = command.audio_codec is not None
        options = {'quality': 'Yalnızca Ses (MP3)' if audio else 'En İyi', 'height': command.height,
                   'output_base': str(Path(command.folder).absolute()), 'output_files': [],
                   'audio': {'codec': command.audio_codec, 'bitrate': command.audio_bitrate} if audio else None,
                   'section': None if command.start_s is None else
                   {'start': float(command.start_s), 'end': float(command.end_s), 'exact': False}}
        if command.title and not audio:
            from utils import clean_filename
            options['preview_title'] = clean_filename(str(command.title))[:140] + '.mp4'
        if command.file_name:
            options['output_name'] = command.file_name
        if command.subtitles:
            options['subtitles'] = list(command.subtitles)
        if getattr(command, 'separate_subtitles', False):
            options['separate_subtitles'] = True
        if command.subtitle_tracks:
            from stream_media import subtitle_tracks
            tracks = [{'url': url, 'label': label} for url, label in command.subtitle_tracks]
            if not command.stream_kind:
                raise ValueError('subtitle_tracks')
            subtitle_tracks(tracks)  # 2.0.8: public http(s) addresses only, at most 10
            options['subtitle_tracks'] = tracks
        from video_section import validate_section
        validate_section(options['section'])
        if command.entries:
            options['audio'].update(album=True, entries=list(command.entries), numbered=command.numbered,
                                    folder=command.folder, title=command.title)
        if command.stream_kind:
            from stream_media import stream_spec
            if options['section']:
                raise ValueError('Genel akışta bölüm indirme desteklenmiyor.')
            options['stream'], _ = stream_spec(command.url, command.page_url, command.stream_kind)
        did = self.reserve_id()
        from utils import clean_filename
        name = (f'{clean_filename(command.title or "Liste")} · {len(command.entries)} parça' if command.entries
                else 'Ses' + AUDIO_CODECS[command.audio_codec] if audio else 'Video.mp4')  # until yt-dlp names it
        from utils import DEFAULT_SETTINGS, download_folder_for
        settings = self.engine.settings if self.engine is not None else DEFAULT_SETTINGS
        folder = download_folder_for(name, settings, command.folder or None)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / (command.file_name or name)
        if command.entries:
            options['audio']['folder'] = str(folder)
        self.database.add_download(command.url, path.name, str(path), category='Müzik' if audio else 'Video',
                                   num_connections=command.connections, headers={}, download_type='video',
                                   status='Kuyrukta', download_id=did)
        self.database.set_options(did, options)
        self.database.set_queue(did, command.queue)
        self.records[did] = _Media(did, command.url, path, None, 0, c.State.QUEUED, command.queue, options,
                                   command.connections)
        return c.Reply(True, did)

    def _task(self, record):
        o, run = record.options, record.run_id
        stream = {}
        if o.get('stream'):  # Referer/Origin are derived again from the page, never stored
            from stream_media import stream_spec
            spec, headers = stream_spec(record.url, o['stream']['page_url'], o['stream']['kind'])
            stream = dict(stream=spec, http_headers=headers)
        def consume_queue(size, stopped):
            if self.engine is not None:
                limiter = self.engine.queue_limiters.get(record.queue)
                if limiter is not None:
                    limiter.consume(size, stopped)
        # Callbacks carry their run: a stopped run's late reports never land on the next one.
        task = video_task(record.did, record.url, record.path.parent, quality=o.get('quality', 'En İyi'),
                          selected_height=o.get('height'), section=o.get('section'), audio=o.get('audio'),
                          connections=record.connections, output_name=o.get('output_name'),
                          subtitles=tuple(o.get('subtitles') or ()), subtitle_tracks=o.get('subtitle_tracks') or [],
                          separate_subtitles=bool(o.get('separate_subtitles', False)),
                          **stream,
                          queue_consumer=consume_queue, settings=self.engine.settings if self.engine is not None else None,
                          progress_callback=lambda *a: self._progress(run, *a),
                          status_callback=lambda *a: self._status(run, *a),
                          metadata_callback=lambda *a: self._metadata(run, *a))
        task.output_callback = lambda path: self._remember_output(run, record.did, path)
        raw_run = task._run
        def finish_stopped_run():
            try:
                raw_run()
            finally:
                if task._cancel_flag.is_set():
                    self._status(run, record.did, 'Duraklatıldı' if task._paused else 'İptal Edildi', '')
        task._run = finish_stopped_run
        if self.engine is not None:
            run_task=task._run
            def run_with_slot():
                key=('media',record.did,run)
                try:
                    task.status='Kuyrukta';task._notify_status('Kuyrukta')
                    while not self.engine.reserve_external(key,record.queue):
                        if task._cancel_flag.wait(.05):
                            task._notify_status('Duraklatıldı' if task._paused else 'İptal Edildi')
                            return
                    run_task()
                finally:self.engine.release_external(key)
            task._run=run_with_slot
        return task

    def _remove(self, record, delete_files, active):
        record.removing = delete_files
        if active:
            record.task.cancel()
        worker = getattr(record.task, '_thread', None)
        if delete_files or worker and worker.is_alive():
            threading.Thread(target=self._remove_after_worker, args=(record, worker), daemon=True,
                             name='SDM-MediaRemove').start()
        else:
            self._finish_remove(record)
        return c.Reply(True, record.did)

    def _remove_after_worker(self, record, worker):
        if worker:
            worker.join()
        self._finish_remove(record)

    def removal_paths(self, did):
        from download_cleanup import video_staging
        with self.lock:
            record = self.records.get(did)
            if record is None:
                return []
            folder = getattr(record.task, 'dest_folder', record.path.parent)
            output = record.path
            options = dict(record.options)
        stage = video_staging(folder, did)
        base = Path(options.get('output_base') or output.parent).absolute()
        paths = [Path(path) for path in options.get('output_files', [])]
        if not output.is_dir():
            paths.append(output)
        elif not paths:
            raise OSError('No verified album output inventory')
        if any(not path.absolute().is_relative_to(base) or path.absolute() == base for path in paths):
            raise OSError('Invalid output inventory')
        if stage.exists():
            for root, dirs, files in os.walk(stage, followlinks=False):
                for candidate in [Path(root), *(Path(root)/d for d in dirs), *(Path(root)/f for f in files)]:
                    if candidate.is_symlink() or getattr(candidate, 'is_junction', lambda: False)():
                        raise OSError('Unsafe media staging path')
                paths.extend(Path(root)/name for name in files)
        from utils import ensure_config_dir
        paths.append(ensure_config_dir()/'staging'/f'album-{int(did)}.json')
        return paths

    def _finish_remove(self, record):
        from file_removal import pending_delete
        from download_cleanup import remove_staging, video_staging
        from owned_folders import cleanup_files
        delete_files = record.removing
        try:
            paths = self.removal_paths(record.did) if delete_files else []
            if delete_files:
                with pending_delete(paths):
                    self.database.delete_download(record.did)
            else:
                self.database.delete_download(record.did)
        except Exception:
            with self.lock:
                record.removing = None
                self.events.append(c.RemoveFailed(record.did, c.ErrorCode.DISK_ERROR, MESSAGES[c.ErrorCode.DISK_ERROR]))
            return
        with self.lock:
            self.records.pop(record.did)
            self.pending.pop(record.did, None)
            record.state = c.State.CANCELLED
        if delete_files:
            folder = getattr(record.task, 'dest_folder', record.path.parent)
            try:
                remove_staging(video_staging(folder, record.did), folder, record.did)
            except (OSError, RuntimeError):
                pass
            cleanup_files(paths)
        with self.lock:
            self.events.append(c.Removed(record.did, delete_files))

    # ---- task callbacks (worker threads) ----
    def _live(self, run, did):
        record = self.records.get(did)
        return record if record and record.run_id == run and record.state not in TERMINAL else None

    def _env(self, record):
        record.seq += 1
        return c.Envelope(record.did, record.run_id, record.seq)

    def _progress(self, run, did, done, total, speed, eta, _status):
        with self.lock:
            record = self._live(run, did)
            if record:
                record.done, record.size = done, total or record.size
                self.pending[did] = (record, done, total or None, speed, eta or None)

    def _remember_output(self, run, did, path):
        with self.lock:
            record = self._live(run, did)
            if record is None:
                return
            candidate = Path(path).absolute()
            base = Path(record.options.get('output_base') or record.path.parent).absolute()
            if candidate == base or not candidate.is_relative_to(base) or not candidate.is_file():
                return
            from file_removal import validate_file_parents
            validate_file_parents([candidate])
            files = record.options.setdefault('output_files', [])
            if str(candidate) not in files:
                files.append(str(candidate))
                self.database.set_options(did, record.options)

    def _metadata(self, run, did, name, path, size, _category):
        with self.lock:
            record = self._live(run, did)
            if record:
                self._remember_output(run, did, path)
                record.path, record.size = Path(path), size or record.size
                self.database.update_download_metadata(did, name, path, size, _category)
                self.events.append(c.Probed(self._env(record), name, record.size, True))

    def _status_after_stop(self, worker, run, did, status):
        worker.join()
        self._status(run, did, status, '', worker_stopped=True)

    def _status(self, run, did, status, _error, *, worker_stopped=False):
        state = STATUS.get(status)
        with self.lock:
            record = self._live(run, did)
            if not record or state is None or state == record.state:
                return
            worker = getattr(record.task, '_thread', None)
            if state in (c.State.PAUSED, c.State.CANCELLED) and not worker_stopped:
                if threading.current_thread() is worker and record.stopping_run != run:
                    record.stopping_run = run
                    threading.Thread(target=self._status_after_stop, args=(worker, run, did, status),
                                     name=f'MediaStop-{did}', daemon=True).start()
                return  # caller callbacks are premature; publish after the actual writer exits
            self.pending.pop(did, None)
            record.state = state
            if state == c.State.FINISHED:
                size = record.path.stat().st_size if record.path.is_file() else record.done
                record.done = record.size = size
                event = c.Finished(self._env(record), str(record.path), size, self.clock() - record.started, False)
            elif state == c.State.FAILED:
                code = self._failure(record)  # yt-dlp text may carry signed URLs; show the table text only
                event = c.Failed(self._env(record), code, MESSAGES[code], c.NextAction.RETRY)
            else:
                event = c.StateChanged(self._env(record), state, *((record.done, record.size) if state in TERMINAL else ()))
            self.events.append(event)
            if state in LEGACY:
                self.database.update_download_status(did, LEGACY[state], completed=state == c.State.FINISHED)
                self.database.update_download_progress(did, record.done, record.size)

    @staticmethod
    def _failure(record):
        """2.0.10: a dropped connection reads "Bağlantı koptu", not "Sunucu hatası"."""
        if getattr(record.task, 'transient_failure', False):
            return c.ErrorCode.TRANSIENT_NETWORK
        return c.ErrorCode.PROTOCOL_ERROR

    # ---- UI side ----
    def waiting(self):
        """2.0.10: download id -> why a running download is waiting ("Site bekletiyor · 227 sn")."""
        with self.lock:
            return {r.did: r.task.wait_note for r in self.records.values()
                    if r.task is not None and r.state not in TERMINAL and getattr(r.task, 'wait_note', None)}

    def fragments(self):
        """2.1.0 L: download id -> (completed_fragments, total_fragments) for segmented streams."""
        with self.lock:
            return {r.did: (getattr(r.task, 'fragment_index', 0), getattr(r.task, 'fragment_count', 0))
                    for r in self.records.values()
                    if r.task is not None and getattr(r.task, 'fragment_count', 0) > 0}

    def drain(self):
        now = self.clock()
        with self.lock:
            out = list(self.events)
            self.events.clear()
            for did, (record, done, total, speed, eta) in list(self.pending.items()):
                if now - self.last_progress.get(did, -PROGRESS_GAP) < PROGRESS_GAP:
                    continue
                del self.pending[did]
                self.last_progress[did] = now
                out.append(c.Progress(self._env(record), done, total, speed, eta, 1, record.connections))
        return out

    def snapshot(self):
        with self.lock:
            return [c.DownloadView(r.did, r.run_id, r.seq, r.state,
                                   r.options.get('preview_title', r.path.name) if r.path.name == 'Video.mp4' else r.path.name,
                                   str(r.path.parent),
                                   urlsplit(r.url).hostname or '', r.size, r.done, r.queue,
                                   self._failure(r) if r.state == c.State.FAILED else None,
                                   c.NextAction.RETRY if r.state == c.State.FAILED else c.NextAction.NONE)
                    for r in self.records.values()]

    def close(self):
        with self.lock:
            tasks = [r.task for r in self.records.values() if r.task and r.state not in TERMINAL]
        for task in tasks:
            task.pause()
