"""E1/E3/E4 and priority: real engine/HTTP/SQLite, isolated profile only."""
import copy
import hashlib
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import time
import threading
import unittest
from unittest.mock import patch

import engine_contract as c
from engine_adapter import EngineAdapter
from queue_rules import default_queue
import test_engine_adapter as fixture
from transfer_control import GLOBAL_LIMITER
from utils import DEFAULT_SETTINGS
import utils
from preferences import validate_settings


BODY = fixture.BODY


class QueueFeatureTests(unittest.TestCase):
    setUp = fixture.AdapterTests.setUp
    add = fixture.AdapterTests.add
    until = fixture.AdapterTests.until
    terminal = fixture.AdapterTests.terminal

    def tearDown(self):
        try:
            fixture.AdapterTests.tearDown(self)
        finally:
            GLOBAL_LIMITER.configure(0)
            GLOBAL_LIMITER.enabled = lambda: True
    def test_database_priority_and_stable_insertion_order(self):
        self.adapter.close()
        self.adapter = EngineAdapter(self.db, max_concurrent=1)
        first = self.add('/slow-probe', name='blocker.bin')
        self.assertTrue(self.adapter.submit(c.Start(first)).ok)
        self.assertTrue(self.server.probe_entered.wait(3))
        ids = [self.add(name=f'queued-{i}.bin') for i in range(3)]
        self.until(lambda: all(self.db.get_download(did) for did in ids))
        self.db.set_priority(ids[2], 100)
        for did in ids:
            self.assertTrue(self.adapter.submit(c.Start(did)).ok)
        self.server.probe_release.set()
        self.until(lambda: all(self.terminal(did) for did in ids), timeout=15)
        probed = [e.env.download_id for e in self.events if isinstance(e, c.Probed)]
        self.assertEqual(probed, [first, ids[2], ids[0], ids[1]])
        for i in range(3):
            self.assertEqual(hashlib.sha256((self.root/f'queued-{i}.bin').read_bytes()).digest(), hashlib.sha256(BODY).digest())

    def test_category_folder_rule_applies_only_to_default_folder(self):
        self.adapter.close()
        target = self.root/'archives'
        settings = copy.deepcopy(DEFAULT_SETTINGS)
        settings.update(download_dir=str(self.root), category_folders={'Arşivler':str(target)})
        self.adapter = EngineAdapter(self.db, settings=settings)
        did = self.add(name='archive.zip')
        self.assertEqual(self.adapter.records[did].path, target/'archive.zip')
        self.assertTrue(self.adapter.submit(c.Start(did)).ok)
        self.until(lambda:self.terminal(did))
        self.assertEqual(hashlib.sha256((target/'archive.zip').read_bytes()).digest(), hashlib.sha256(BODY).digest())
        override = self.root/'chosen'
        reply = self.adapter.submit(c.Add(self.url+'/file',str(override),'manual.zip'))
        self.assertTrue(reply.ok)
        self.assertEqual(self.adapter.records[reply.download_id].path, override/'manual.zip')

    def test_set_queue_moves_a_task_so_its_old_queue_can_go(self):
        self.adapter.close()
        main, night = default_queue(), default_queue('Gece')
        self.adapter = EngineAdapter(self.db, queues=[main, night])
        did = self.add(queue='Gece')
        with self.assertRaises(ValueError):
            self.adapter.apply_settings(dict(DEFAULT_SETTINGS, queues=[main]))  # a task still lives in Gece
        self.assertEqual(self.adapter.submit(c.SetQueue(did, 'Yok')).error_code, c.ErrorCode.INVALID_ARGUMENT)
        self.assertTrue(self.adapter.submit(c.SetQueue(did, 'Ana kuyruk')).ok)
        self.assertEqual(next(v for v in self.adapter.snapshot() if v.download_id == did).queue, 'Ana kuyruk')
        self.until(lambda: (self.db.get_download(did) or {}).get('queue_name') == 'Ana kuyruk')  # after the insert
        self.adapter.apply_settings(dict(DEFAULT_SETTINGS, queues=[main]))
        self.assertTrue(self.adapter.submit(c.Start(did)).ok)
        self.until(lambda: self.terminal(did))
        self.assertTrue(any(isinstance(e, c.Finished) and e.env.download_id == did for e in self.events))

    def test_two_queues_have_distinct_shared_rate_limits_and_sha(self):
        self.adapter.close()
        qa, qb = default_queue('slow'), default_queue('fast')
        qa.update(speed_limit_kbs=1024)
        qb.update(speed_limit_kbs=2048)
        self.adapter = EngineAdapter(self.db, max_concurrent=3, queues=[qa,qb])
        # Separate real origin so the learned one-connection site budget does
        # not serialize the two independent queue rate measurements.
        fast = ThreadingHTTPServer(('127.0.0.1',0),fixture.Server)
        fast.requests, fast.probe_entered, fast.probe_release = [],threading.Event(),threading.Event()
        fast.failed_once = threading.Event()
        fast.probe_release.set()
        fast.daemon_threads = True
        thread=threading.Thread(target=fast.serve_forever,daemon=True)
        thread.start()
        ids = [self.add(name='slow-a.bin',queue='slow',connections=1),
               self.add(name='slow-b.bin',queue='slow',connections=1)]
        ids.append(self.adapter.submit(c.Add(f'http://127.0.0.1:{fast.server_port}/file',str(self.root),
                                            'fast.bin',queue='fast',connections=1)).download_id)
        started = time.monotonic()
        try:
            for did in ids:
                self.assertTrue(self.adapter.submit(c.Start(did)).ok)
            self.until(lambda:all(self.terminal(did) for did in ids),timeout=15)
        finally:
            fast.shutdown();fast.server_close();thread.join(2)
        durations = {e.env.download_id:e.seconds for e in self.events if isinstance(e,c.Finished)}
        # Two files share slow's 1 MiB/s; fast's file uses its separate 2 MiB/s.
        self.assertGreaterEqual(max(durations[ids[0]],durations[ids[1]]), 3.8)
        self.assertLess(durations[ids[2]], min(durations[ids[0]],durations[ids[1]]))
        self.assertLess(time.monotonic()-started,10)
        for name in ('slow-a.bin','slow-b.bin','fast.bin'):
            self.assertEqual(hashlib.sha256((self.root/name).read_bytes()).digest(),hashlib.sha256(BODY).digest())

    def test_idle_policy_unlimits_then_restores_without_losing_rates(self):
        self.adapter.close()
        idle = [130.]
        settings = copy.deepcopy(DEFAULT_SETTINGS)
        settings.update(limit_only_when_active=True,idle_threshold_seconds=120,speed_limit_kbs=1)
        self.adapter = EngineAdapter(self.db,settings=settings,idle_reader=lambda:idle[0])
        did = self.add(name='idle.bin',speed_limit_bps=1024)
        started=time.monotonic()
        self.assertTrue(self.adapter.submit(c.Start(did)).ok)
        self.until(lambda:self.terminal(did))
        self.assertLess(time.monotonic()-started,4)
        task=self.adapter.records[did].task
        self.assertEqual(task.limiter.rate,1024)
        self.assertFalse(task.limiter.enabled())
        idle[0]=0
        self.assertTrue(task.limiter.enabled())
        self.assertTrue(GLOBAL_LIMITER.enabled())
        self.assertEqual(GLOBAL_LIMITER.rate,1024)
        GLOBAL_LIMITER.configure(0)

    def test_nested_task_queue_global_limits_do_not_add_their_waits(self):
        self.adapter.close()
        settings=copy.deepcopy(DEFAULT_SETTINGS)
        settings.update(speed_limit_kbs=2048)
        settings['queues'][0]['speed_limit_kbs']=1024
        self.adapter=EngineAdapter(self.db,settings=settings)
        did=self.add(name='nested.bin',connections=1,speed_limit_bps=512*1024)
        self.assertTrue(self.adapter.submit(c.Start(did)).ok)
        self.until(lambda:self.terminal(did),timeout=10)
        result=self.terminal(did)[0]
        self.assertIsInstance(result,c.Finished)
        # Slowest bucket is 512 KiB/s: about 4 s, not 4+2+1 s.
        self.assertGreaterEqual(result.seconds,3.7)
        self.assertLess(result.seconds,5.7)
        self.assertEqual(hashlib.sha256((self.root/'nested.bin').read_bytes()).digest(),hashlib.sha256(BODY).digest())


class QueueSettingsTests(unittest.TestCase):
    def test_legacy_shutdown_migration_keeps_original_key_and_explicit_choice(self):
        for choice in (None,'none','lock'):
            with self.subTest(choice=choice),tempfile.TemporaryDirectory() as folder:
                root=Path(folder);config=root/'config.json'
                data={'shutdown_after_queue':True}
                if choice is not None:data['queue_end_action']=choice
                config.write_text(json.dumps(data))
                with patch.object(utils,'CONFIG_DIR',root),patch.object(utils,'CONFIG_FILE',config):
                    result=utils.load_settings()
                self.assertIs(result['shutdown_after_queue'],True)
                self.assertEqual(result['queue_end_action'],choice or 'shutdown')
                self.assertTrue(json.loads(config.read_text())['shutdown_after_queue'])

    def test_owned_settings_validation_and_old_queue_default(self):
        queue=default_queue();queue.pop('speed_limit_kbs')
        restored=validate_settings({'queues':[queue],'category_folders':{},'queue_end_action':'none'})
        self.assertEqual(restored['queues'][0]['speed_limit_kbs'],0)
        for bad in ({'queue_end_action':'reboot'},{'limit_only_when_active':1},
                    {'idle_threshold_seconds':0},{'idle_threshold_seconds':True},
                    {'category_folders':{'Video':'../outside'}},
                    {'category_folders':{'unknown':'/target'}},
                    {'queues':[dict(default_queue(),speed_limit_kbs=-1)]}):
            with self.subTest(keys=list(bad)),self.assertRaises(ValueError):
                validate_settings(bad)

    def test_bad_settings_do_not_truncate_existing_config(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);config=root/'config.json';config.write_bytes(b'{"existing":true}')
            with patch.object(utils,'CONFIG_DIR',root),patch.object(utils,'CONFIG_FILE',config):
                self.assertFalse(utils.save_settings({'queue_end_action':'reboot'}))
            self.assertEqual(config.read_bytes(),b'{"existing":true}')
