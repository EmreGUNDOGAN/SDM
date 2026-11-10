"""Native swarm -> contract/SQLite -> reopen/selection -> native hashes; no seeding or real profile."""
import hashlib
import os
from pathlib import Path
import tempfile
import time
import unittest
os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-torrent-adapter-test-'))
import engine_contract as c
from database import DownloadDatabase
from engine_adapter import EngineAdapter
from torrent_adapter import TorrentAdapter
import test_torrent_engine as fixtures
from utils import DEFAULT_SETTINGS

class TorrentAdapterTests(unittest.TestCase):
    setUp=fixtures.TorrentTests.setUp
    until=fixtures.TorrentTests.until
    close_native=fixtures.TorrentTests.close_native

    def prepare(self,magnet=False):
        class Database(DownloadDatabase):_instance=None
        self.db=Database(self.root/'adapter.db')
        self.http=EngineAdapter(self.db,settings=dict(DEFAULT_SETTINGS,download_dir=str(self.root)))
        self.addCleanup(self.http.close)
        self.adapter=TorrentAdapter(self.http,native=self.engine);self.addCleanup(self.adapter.close)
        source=self.root/'fixture.torrent';source.write_bytes(self.metadata)
        from libtorrent import make_magnet_uri
        command=c.AddTorrent(make_magnet_uri(self.info) if magnet else str(source),str(self.root/'download'))
        reply=self.adapter.submit(command);self.assertTrue(reply.ok,reply)
        return reply.download_id

    def tick(self,predicate):
        until=time.monotonic()+25
        while time.monotonic()<until:
            self.adapter.drain();self.http.drain()
            if predicate():return
            time.sleep(.025)
        states=[(r.job.state,r.job.done,r.job.total,r.job.error, r.job.handle.status().num_peers if r.job.handle is not None else 0) for r in self.adapter.records.values()]
        self.fail('Native torrent adapter lifecycle timed out: '+repr(states))

    def connect(self,did):
        job=self.adapter.records[did].job
        self.tick(lambda:job.handle is not None)
        job.handle.connect_peer(('127.0.0.1',self.seed.listen_port()))
        return job

    def connect_payload(self,job,limit=None):
        import libtorrent as lt
        def ready():
            if job.state!='downloading' or job.handle is None:
                return False
            status=job.handle.status()
            return (status.total_wanted>0 and status.state==lt.torrent_status.downloading
                    and (limit is None or job.handle.download_limit()==limit))
        self.tick(ready)
        job.handle.connect_peer(('127.0.0.1',self.seed.listen_port()))

    def test_magnet_waits_for_file_selection_then_finishes_verified_without_seed(self):
        did=self.prepare(magnet=True);job=self.connect(did)
        self.tick(lambda:job.state=='selecting')
        self.assertEqual(job.done,0)
        self.assertFalse((job.folder/'fixture.bin').exists())
        self.assertEqual(job.files,((0,'fixture.bin',len(fixtures.BODY)),))
        self.assertTrue(self.adapter.submit(c.SelectTorrent(did,(0,))).ok)
        self.assertTrue(self.adapter.submit(c.Start(did)).ok)
        self.tick(lambda:job.state=='downloading')
        job.handle.connect_peer(('127.0.0.1',self.seed.listen_port()))
        self.tick(lambda:job.state in ('finished','failed'))
        self.assertEqual(job.state,'finished')
        self.tick(lambda:self.adapter.snapshot()[0].state==c.State.FINISHED)
        self.assertEqual(hashlib.sha256((job.folder/'fixture.bin').read_bytes()).digest(),hashlib.sha256(fixtures.BODY).digest())
        self.assertEqual(job.upload_rate,0);self.assertIsNone(job.handle)
        self.assertEqual(self.adapter.snapshot()[0].state,c.State.FINISHED)
        self.assertNotIn('announce',repr(self.db.get_all_downloads()))

    def test_stop_retains_partial_data_and_start_rechecks_then_finishes(self):
        did=self.prepare();job=self.adapter.records[did].job
        self.tick(lambda:job.state=='selecting')
        self.adapter.submit(c.SelectTorrent(did,(0,)))
        job.speed_limit=128*1024
        self.adapter.submit(c.Start(did))
        self.connect_payload(job,limit=job.speed_limit)
        self.tick(lambda:0<job.done<job.total)
        self.assertTrue(self.adapter.submit(c.Cancel(did,keep_parts=True)).ok)
        self.tick(lambda:job.state=='cancelled' and self.adapter.snapshot()[0].state==c.State.CANCELLED)
        self.assertTrue((job.folder/'fixture.bin').is_file())
        self.assertTrue(self.adapter.submit(c.Start(did)).ok)
        self.connect_payload(job)
        self.tick(lambda:job.state=='finished')
        self.assertEqual(hashlib.sha256((job.folder/'fixture.bin').read_bytes()).digest(),hashlib.sha256(fixtures.BODY).digest())

    def test_selected_job_reopens_from_sanitized_owned_metadata_and_rechecks_files(self):
        did=self.prepare();job=self.connect(did)
        self.tick(lambda:job.state=='selecting')
        self.adapter.submit(c.SelectTorrent(did,(0,)))
        self.adapter.submit(c.Start(did))
        self.tick(lambda:job.state=='downloading')
        job.handle.connect_peer(('127.0.0.1',self.seed.listen_port()))
        self.tick(lambda:job.state=='finished')
        self.tick(lambda:self.adapter.snapshot()[0].state==c.State.FINISHED)
        cache=self.adapter.cache/f'{did}.torrent'
        import libtorrent as lt
        self.assertEqual(set(lt.bdecode(cache.read_bytes())),{b'info'})
        self.adapter.close()
        from torrent_engine import TorrentEngine
        native=TorrentEngine(self.http.settings,persist=lambda _:None,listen_host='127.0.0.1',discovery=False)
        self.adapter=TorrentAdapter(self.http,native=native);self.addCleanup(self.adapter.close)
        self.assertEqual(self.adapter.snapshot()[0].state,c.State.FINISHED)
        self.assertEqual(self.adapter.snapshot()[0].download_id,did)
        self.assertTrue(self.adapter.submit(c.Remove(did,False)).ok)
        self.assertTrue((job.folder/'fixture.bin').exists())
        self.assertEqual(self.adapter.snapshot(),())

    def http_source(self):
        from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
        import threading
        requested=threading.Event()
        body=fixtures.BODY
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*_):pass
            def do_GET(self):
                first,last=0,len(body)-1;part=self.headers.get('Range')
                if part:
                    left,right=part.removeprefix('bytes=').split('-');first=int(left or 0);last=min(int(right) if right else last,last)
                self.send_response(206 if part else 200);self.send_header('Content-Length',str(last-first+1))
                self.send_header('Content-Type','application/octet-stream');self.send_header('Accept-Ranges','bytes')
                if part:self.send_header('Content-Range',f'bytes {first}-{last}/{len(body)}')
                self.end_headers()
                try:
                    for offset in range(first,last+1,16384):
                        self.wfile.write(body[offset:min(offset+16384,last+1)]);requested.set();time.sleep(.03)
                except (ConnectionError,OSError):pass
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        return f'http://127.0.0.1:{server.server_port}/direct.bin',requested

    def test_http_and_torrent_share_one_atomic_admission_slot(self):
        did=self.prepare();job=self.adapter.records[did].job
        self.tick(lambda:job.state=='selecting')  # .torrent metadata is local; inject the peer only at payload start.
        self.adapter.submit(c.SelectTorrent(did,(0,)))
        self.http.max_concurrent=1
        url,requested=self.http_source()
        reply=self.http.submit(c.Add(url,str(self.root),'direct.bin',connections=1))
        self.assertTrue(reply.ok);self.http.submit(c.Start(reply.download_id))
        self.assertTrue(requested.wait(5))
        self.adapter.submit(c.Start(did))
        until=time.monotonic()+.25
        while time.monotonic()<until:
            self.adapter.drain();self.http.drain()
            self.assertEqual(job.state,'queued')
            self.assertEqual(len(self.http.external_slots),0)
            time.sleep(.01)
        self.tick(lambda:job.state=='downloading')
        self.tick(lambda:job.handle.status().total_wanted>0)
        job.handle.connect_peer(('127.0.0.1',self.seed.listen_port()))
        self.tick(lambda:job.state=='finished')
        self.assertEqual(hashlib.sha256((self.root/'direct.bin').read_bytes()).digest(),hashlib.sha256(fixtures.BODY).digest())
        self.assertEqual(hashlib.sha256((job.folder/'fixture.bin').read_bytes()).digest(),hashlib.sha256(fixtures.BODY).digest())
        self.tick(lambda:not self.http.external_slots)

    def test_http_and_native_torrent_consume_same_queue_and_global_credit(self):
        did=self.prepare();job=self.adapter.records[did].job
        # Local .torrent metadata needs no peer; connect only when selected payload is wanted.
        self.tick(lambda:job.state=='selecting')
        settings=dict(self.http.settings)
        settings['speed_limit_kbs']=256
        settings['queues']=[dict(queue,speed_limit_kbs=256) for queue in settings['queues']]
        self.http.apply_settings(settings)
        self.adapter.submit(c.SelectTorrent(did,(0,)))
        url,_=self.http_source();reply=self.http.submit(c.Add(url,str(self.root),'direct-limited.bin',connections=1))
        self.assertTrue(reply.ok)
        started=time.monotonic();self.http.submit(c.Start(reply.download_id));self.adapter.submit(c.Start(did))
        self.tick(lambda:job.state=='downloading' and job.handle.status().total_wanted>0)
        job.handle.connect_peer(('127.0.0.1',self.seed.listen_port()))
        self.tick(lambda:job.state=='finished' and any(v.download_id==reply.download_id and v.state==c.State.FINISHED for v in self.http.snapshot()))
        elapsed=time.monotonic()-started
        self.assertGreaterEqual(elapsed,3.2,'two 512 KiB sources must share 256 KiB/s, not each take 256')
        self.assertLess(elapsed,12,'nested shared limits must not double the waits')
        self.assertEqual(hashlib.sha256((self.root/'direct-limited.bin').read_bytes()).digest(),hashlib.sha256(fixtures.BODY).digest())
        self.assertEqual(hashlib.sha256((job.folder/'fixture.bin').read_bytes()).digest(),hashlib.sha256(fixtures.BODY).digest())

    def test_incomplete_native_job_reopens_and_rechecks_existing_pieces(self):
        did=self.prepare();job=self.adapter.records[did].job
        # .torrent metadata is local. Connecting before payload selection can
        # disconnect the only fixture peer before the native handle is ready.
        self.tick(lambda:job.state=='selecting')
        self.adapter.submit(c.SelectTorrent(did,(0,)));job.speed_limit=32*1024
        self.adapter.submit(c.Start(did));self.connect_payload(job,limit=job.speed_limit)
        self.tick(lambda:job.done>0 and job.done<job.total)
        self.adapter.submit(c.Pause(did));self.tick(lambda:job.state=='paused');self.adapter.drain()
        self.assertTrue((job.folder/'fixture.bin').exists())
        self.adapter.close()
        from torrent_engine import TorrentEngine
        native=TorrentEngine(self.http.settings,persist=lambda _:None,listen_host='127.0.0.1',discovery=False)
        self.adapter=TorrentAdapter(self.http,native=native);self.addCleanup(self.adapter.close)
        restored=self.adapter.records[did].job
        self.assertEqual(restored.state,'paused')
        self.assertTrue(self.adapter.submit(c.Start(did)).ok)
        self.connect_payload(restored)
        self.tick(lambda:restored.state=='finished')
        self.assertEqual(hashlib.sha256((restored.folder/'fixture.bin').read_bytes()).digest(),hashlib.sha256(fixtures.BODY).digest())
        self.assertEqual(restored.upload_rate,0)


if __name__=='__main__':unittest.main()
