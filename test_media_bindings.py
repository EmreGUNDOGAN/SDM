"""Real HTTP integration of media category folders and shared queue rate limits."""
import hashlib
from pathlib import Path
import time
import unittest
import engine_contract as c
from engine_adapter import EngineAdapter
from media_adapter import MediaAdapter,shared_ids
from queue_rules import default_queue
import test_media_adapter as fixtures
BODY=fixtures.BODY
from transfer_control import GLOBAL_LIMITER
from utils import DEFAULT_SETTINGS

class MediaBindingTests(unittest.TestCase):
    setUp=fixtures.MediaAdapterTests.setUp
    tearDown=fixtures.MediaAdapterTests.tearDown
    until=fixtures.MediaAdapterTests.until

    def test_unknown_media_queue_is_rejected_without_creating_a_row(self):
        engine=EngineAdapter(self.db,settings=dict(DEFAULT_SETTINGS,download_dir=str(self.root)))
        try:
            self.media.engine=engine
            reply=self.media.submit(c.AddMedia(self.url,str(self.root),queue='missing queue'))
            self.assertFalse(reply.ok)
            self.assertEqual(reply.error_code,c.ErrorCode.INVALID_ARGUMENT)
            self.assertEqual(self.db.get_all_downloads(),[])
        finally:engine.close()

    def test_media_uses_category_folder_and_preserves_explicit_override(self):
        target=self.root/'videos';target.mkdir()
        settings=dict(DEFAULT_SETTINGS,download_dir=str(self.root),category_folders={'Video':str(target)})
        self.media.close()
        engine=EngineAdapter(self.db,settings=settings)
        try:
            self.media=MediaAdapter(self.db,shared_ids(engine),engine=engine)
            reply=self.media.submit(c.AddMedia(self.url,''))
            self.assertTrue(reply.ok,reply)
            self.assertEqual(self.media.records[reply.download_id].path.parent,target)
            explicit=self.media.submit(c.AddMedia(self.url,str(self.root)))
            self.assertTrue(explicit.ok,explicit)
            self.assertEqual(self.media.records[explicit.download_id].path.parent,self.root)
            self.assertTrue(self.media.submit(c.Start(reply.download_id)).ok)
            done=self.until(c.Finished)
            self.assertEqual(Path(done.path).parent,target)
            self.assertEqual(hashlib.sha256(Path(done.path).read_bytes()).digest(),hashlib.sha256(BODY).digest())
        finally:
            self.media.close();engine.close()

    def test_bad_category_directory_is_reported_without_a_record(self):
        target=self.root/'not-a-directory';target.write_bytes(b'keep')
        engine=EngineAdapter(self.db,settings=dict(DEFAULT_SETTINGS,download_dir=str(self.root),
                                                  category_folders={'Video':str(target)}))
        try:
            self.media.engine=engine
            reply=self.media.submit(c.AddMedia(self.url,''))
            self.assertFalse(reply.ok)
            self.assertEqual(reply.error_code,c.ErrorCode.DISK_ERROR)
            self.assertEqual(self.db.get_all_downloads(),[])
            self.assertEqual(target.read_bytes(),b'keep')
        finally:engine.close()

    def test_media_finishes_if_queue_limiter_disappears_during_transfer(self):
        queue=default_queue('Media queue')
        engine=EngineAdapter(self.db,settings=dict(DEFAULT_SETTINGS,download_dir=str(self.root),
                                                  queues=[default_queue(),queue]))
        self.server.delay=.03
        self.media.engine=engine
        removed=None
        try:
            reply=self.media.submit(c.AddMedia(self.url,str(self.root),queue=queue['name'],connections=1))
            self.assertTrue(reply.ok,reply)
            self.assertTrue(self.media.submit(c.Start(reply.download_id)).ok)
            self.until(c.Progress)
            with engine.condition:removed=engine.queue_limiters.pop(queue['name'])
            deadline=time.monotonic()+8
            while time.monotonic()<deadline:
                view=self.media.snapshot()[0]
                if view.state in (c.State.FINISHED,c.State.FAILED):break
                time.sleep(.02)
            self.assertEqual(view.state,c.State.FINISHED)
            self.assertEqual(hashlib.sha256((Path(view.folder)/view.file_name).read_bytes()).digest(),
                             hashlib.sha256(BODY).digest())
        finally:
            if removed is not None:engine.queue_limiters[queue['name']]=removed
            self.media.close();engine.close()

    def test_two_media_tasks_share_queue_rate_and_keep_exact_bytes(self):
        self.media.close()
        queue=default_queue();queue['speed_limit_kbs']=1024
        settings=dict(DEFAULT_SETTINGS,download_dir=str(self.root),queues=[queue])
        engine=EngineAdapter(self.db,settings=settings)
        try:
            self.media=MediaAdapter(self.db,shared_ids(engine),engine=engine)
            ids=[self.media.submit(c.AddMedia(self.url,str(self.root),connections=1)).download_id for _ in range(2)]
            started=time.monotonic()
            for did in ids:self.assertTrue(self.media.submit(c.Start(did)).ok)
            deadline=started+20
            while time.monotonic()<deadline:
                if all(v.state==c.State.FINISHED for v in self.media.snapshot()):break
                time.sleep(.025)
            elapsed=time.monotonic()-started
            views=self.media.snapshot()
            self.assertEqual([v.state for v in views],[c.State.FINISHED]*2)
            self.assertGreaterEqual(elapsed,5.0,'two 3 MiB files must share one 1 MiB/s queue')
            self.assertLess(elapsed,15.0,'nested rate limits must not add arbitrary stalls')
            for row in views:
                path=Path(row.folder)/row.file_name
                self.assertEqual(hashlib.sha256(path.read_bytes()).digest(),hashlib.sha256(BODY).digest())
        finally:
            self.media.close();engine.close();GLOBAL_LIMITER.configure(0)

if __name__=='__main__':unittest.main()
