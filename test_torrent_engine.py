"""Two native libtorrent clients on loopback; never join a public swarm."""
from contextlib import ExitStack
import hashlib
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import libtorrent as lt

from torrent_engine import TorrentEngine
from queue_rules import default_queue


BODY = bytes(range(256)) * 2048
LOOPBACK_PEER = dict(enable_outgoing_utp=False, enable_incoming_utp=False,
                     min_reconnect_time=1, peer_connect_timeout=3)


def loopback_engine(settings, persist):
    engine = TorrentEngine(settings, persist=persist, listen_host='127.0.0.1', discovery=False)
    # Keep the fixture on TCP and let a dropped local peer reconnect within the
    # existing test deadline; the application retains libtorrent's defaults.
    engine.session.apply_settings(LOOPBACK_PEER)
    return engine


class TorrentTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.seed_folder = self.root / 'seed'
        self.seed_folder.mkdir()
        (self.seed_folder / 'fixture.bin').write_bytes(BODY)
        files = lt.file_storage()
        files.add_file('fixture.bin', len(BODY))
        creator = lt.create_torrent(files, 16384, lt.create_torrent.v1_only)
        lt.set_piece_hashes(creator, str(self.seed_folder))
        self.metadata = lt.bencode(creator.generate())
        self.info = lt.torrent_info(self.metadata)
        self.seed = lt.session({'listen_interfaces': '127.0.0.1:0', 'enable_dht': False,
            'enable_lsd': False, 'enable_upnp': False, 'enable_natpmp': False,
            'unchoke_interval': 1, **LOOPBACK_PEER})
        self.seed_handle = self.seed.add_torrent({'ti': self.info, 'save_path': str(self.seed_folder),
            'flags': lt.torrent_flags.default_flags & ~(lt.torrent_flags.auto_managed | lt.torrent_flags.paused)})
        self.until(lambda: self.seed.listen_port() > 0 and self.seed_handle.status().is_seeding)
        self.saved = []
        self.engine = loopback_engine({'download_dir': str(self.root), 'future_preference': 'preserved'},
                                      persist=self.saved.append)
        self.stack.callback(self.close_native)

    def close_native(self):
        self.engine.close()
        self.seed.pause()
        self.seed.remove_torrent(self.seed_handle)
        self.seed_handle = None
        self.seed = None

    def until(self, predicate, timeout=25):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(.02)
        self.fail('Native torrent fixture did not reach expected state')

    def connect(self, job):
        self.until(lambda: job.handle is not None or job.state == 'failed')
        self.assertNotEqual(job.state, 'failed')
        job.handle.connect_peer(('127.0.0.1', self.seed.listen_port()))

    def test_magnet_local_swarm_sha_and_no_seed_handle_after_finish(self):
        job = self.engine.add(10, lt.make_magnet_uri(self.info), self.root / 'download')
        self.assertEqual(job.state, 'queued')
        self.assertIsNone(job.handle)
        job.start()
        self.connect(job)
        self.until(lambda: job.state in ('finished', 'failed'))
        self.assertEqual(job.state, 'finished', job.snapshot())
        downloaded = self.root / 'download' / 'fixture.bin'
        self.assertEqual(hashlib.sha256(downloaded.read_bytes()).digest(), hashlib.sha256(BODY).digest())
        self.assertEqual(job.snapshot()['done_bytes'], len(BODY))
        self.assertEqual(job.upload_rate, 0)
        self.assertIsNone(job.handle)
        self.until(lambda: not self.engine.session.get_torrents())
        time.sleep(.2)
        self.assertEqual(job.snapshot()['upload_rate'], 0)
        self.assertEqual(self.engine.session.get_torrents(), [])

    def test_torrent_file_and_selection_use_native_piece_verification(self):
        source = self.root / 'fixture.torrent'
        source.write_bytes(self.metadata)
        job = self.engine.add(11, source, self.root / 'download')
        job.start(selected=[0])
        self.connect(job)
        self.until(lambda: job.state in ('finished', 'failed'))
        self.assertEqual(job.state, 'finished', job.snapshot())
        self.assertEqual((job.folder / 'fixture.bin').read_bytes(), BODY)
        self.assertEqual(job.files, ((0, 'fixture.bin', len(BODY)),))

    def test_completion_waits_for_real_native_disk_ack(self):
        # Only delivery of a genuine native acknowledgement is delayed.
        # Network transfer, piece verification, writes and SHA remain real.
        delivered = threading.Event()
        release = threading.Event()
        pending = []
        native_pop = self.engine.session.pop_alerts

        def pop_alerts():
            outgoing = []
            for alert in native_pop():
                if isinstance(alert, lt.torrent_paused_alert):
                    pending.append(alert)
                    delivered.set()
                else:
                    outgoing.append(alert)
            if release.is_set():
                outgoing.extend(pending)
                pending.clear()
            return outgoing

        job = self.engine.add(14, lt.make_magnet_uri(self.info), self.root / 'ack')
        with patch.object(self.engine.session, 'pop_alerts', side_effect=pop_alerts):
            try:
                job.start()
                self.connect(job)
                self.until(lambda: delivered.is_set() or job.state in ('finished', 'failed'))
                self.assertNotIn(job.state, ('finished', 'failed'))
                self.assertTrue(delivered.is_set())
                self.assertIsNotNone(job.handle)
                self.assertTrue(job.handle.flags() & lt.torrent_flags.paused)
                self.assertEqual(job.upload_rate, 0)
            finally:
                release.set()
                self.engine.changed.set()
            self.until(lambda: job.state in ('finished', 'failed'))
        self.assertEqual(job.state, 'finished', job.snapshot())
        self.assertIsNone(job.handle)
        self.assertEqual(hashlib.sha256((job.folder / 'fixture.bin').read_bytes()).digest(),
                         hashlib.sha256(BODY).digest())

    def test_settings_port_is_persisted_once_and_discovery_nat_are_off_in_fixture(self):
        self.assertEqual(len(self.saved), 1)
        self.assertEqual(self.saved[0]['future_preference'], 'preserved')
        port = self.saved[0]['torrent_port']
        self.assertTrue(49152 <= port <= 65535)
        settings = self.engine.session.get_settings()
        self.assertFalse(settings['enable_upnp'])
        self.assertFalse(settings['enable_natpmp'])
        self.assertFalse(settings['enable_lsd'])
        self.assertFalse(settings['enable_dht'])
        self.engine.close()
        self.engine = loopback_engine(self.saved[0], persist=self.saved.append)
        self.assertEqual(self.engine.port, port)
        self.assertEqual(len(self.saved), 1)

    def test_pause_resume_cancel_and_destination_conflict_preserve_files(self):
        # This test exercises payload pause/resume. Metadata exchange has its own magnet test.
        # Supply known metadata so a slow single-peer handshake cannot consume the pause timeout.
        source = self.root / 'pause.torrent'
        source.write_bytes(self.metadata)
        job = self.engine.add(12, source, self.root / 'download', speed_limit=8192)
        job.start()
        self.until(lambda: job.configured or job.state == 'failed')
        self.assertTrue(job.configured, job.snapshot())
        self.connect(job)
        job.pause()
        self.until(lambda: job.state == 'paused')
        before = job.done
        time.sleep(.1)
        self.assertEqual(job.done, before)
        job.start()
        self.until(lambda: job.state == 'downloading')
        job.cancel()
        self.assertEqual(job.state, 'cancelled')
        self.assertIsNone(job.handle)
        target = self.root / 'occupied'
        target.mkdir()
        (target / 'fixture.bin').write_bytes(b'original')
        # A destination conflict needs file metadata, not a second handshake.
        # Separate tests above still retrieve metadata over a real magnet peer.
        other = self.engine.add(13, source, target)
        other.start()
        self.until(lambda: other.state == 'failed')
        self.assertEqual((target / 'fixture.bin').read_bytes(), b'original')

    def test_queue_priority_native_rate_and_limits(self):
        self.engine.close()
        queue = default_queue()
        queue['limit'], queue['speed_limit_kbs'] = 1, 32
        self.engine = loopback_engine({'queues': [queue], 'max_simultaneous_downloads': 1},
                                      persist=self.saved.append)
        source = self.root / 'fixture.torrent'
        source.write_bytes(self.metadata)
        low = self.engine.add(20, source, self.root / 'low')
        high = self.engine.add(21, source, self.root / 'high', priority=5, speed_limit=65536)
        with self.engine.lock:
            low.start()
            high.start()
        self.until(lambda: high.handle is not None)
        self.assertIsNone(low.handle)
        self.until(lambda: high.handle.download_limit() == 32768)
        high.cancel()
        self.until(lambda: low.handle is not None)
        low.cancel()


if __name__ == '__main__':
    unittest.main()
