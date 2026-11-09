"""D5 actual HTTP/SHA replacement: existing output survives failure/cancel until verified publication."""
import base64
import hashlib
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
import time
import unittest
import engine_contract as c
from engine_adapter import EngineAdapter
from database import DownloadDatabase
from utils import DEFAULT_SETTINGS

BODY=bytes(range(256))*8192

class DestinationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.target=self.root/'report.bin';self.target.write_bytes(b'original')
        self.bad=False
        owner=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*_):pass
            def do_GET(self):
                first,last=0,len(BODY)-1
                part=self.headers.get('Range')
                if part:
                    left,right=part.removeprefix('bytes=').split('-');first=int(left or 0);last=min(int(right) if right else last,last)
                self.send_response(206 if part else 200)
                self.send_header('Content-Length',str(last-first+1));self.send_header('Accept-Ranges','bytes')
                self.send_header('Content-Type','application/octet-stream')
                digest=hashlib.sha256(b'wrong' if owner.bad else BODY).digest()
                self.send_header('Digest','sha-256='+base64.b64encode(digest).decode())
                if part:self.send_header('Content-Range',f'bytes {first}-{last}/{len(BODY)}')
                self.end_headers()
                try:
                    for pos in range(first,last+1,65536):
                        self.wfile.write(BODY[pos:min(pos+65536,last+1)]);time.sleep(.02)
                except (ConnectionError,OSError):pass
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler);self.server.daemon_threads=True
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
        self.url=f'http://127.0.0.1:{self.server.server_port}/report.bin'
        class Database(DownloadDatabase):_instance=None
        self.db=Database(self.root/'fixture.db')
        self.engine=EngineAdapter(self.db,settings=dict(DEFAULT_SETTINGS,download_dir=str(self.root)))
        self.events=[]

    def tearDown(self):
        self.engine.close();self.server.shutdown();self.server.server_close();self.tmp.cleanup()

    def wait(self,predicate):
        until=time.monotonic()+15
        while time.monotonic()<until:
            self.events+=list(self.engine.drain())
            if predicate():return
            time.sleep(.01)
        self.fail('Expected replacement lifecycle did not arrive')

    def start(self,overwrite):
        reply=self.engine.submit(c.Add(self.url,str(self.root),'report.bin',connections=1,overwrite=overwrite))
        self.assertTrue(reply.ok,reply)
        self.engine.submit(c.Start(reply.download_id))
        return reply.download_id

    def test_default_does_not_replace_existing_file(self):
        did=self.start(False)
        self.wait(lambda:any(isinstance(e,c.Failed) for e in self.events))
        self.assertEqual(self.target.read_bytes(),b'original')

    def test_explicit_overwrite_publishes_only_verified_complete_file(self):
        did=self.start(True)
        self.wait(lambda:any(isinstance(e,c.Progress) and e.done_bytes>65536 for e in self.events))
        self.assertEqual(self.target.read_bytes(),b'original')
        self.wait(lambda:any(isinstance(e,c.Finished) for e in self.events))
        self.assertEqual(hashlib.sha256(self.target.read_bytes()).digest(),hashlib.sha256(BODY).digest())
        self.assertTrue(next(e for e in self.events if isinstance(e,c.Finished)).verified)

    def test_wrong_server_digest_preserves_original(self):
        self.bad=True;self.start(True)
        self.wait(lambda:any(isinstance(e,c.Failed) for e in self.events))
        self.assertEqual(self.target.read_bytes(),b'original')
        self.assertFalse(any(isinstance(e,c.Finished) for e in self.events))

    def test_cancel_preserves_original(self):
        did=self.start(True)
        self.wait(lambda:any(isinstance(e,c.Progress) and e.done_bytes>65536 for e in self.events))
        self.engine.submit(c.Cancel(did))
        self.wait(lambda:any(isinstance(e,c.StateChanged) and e.state==c.State.CANCELLED for e in self.events))
        self.assertEqual(self.target.read_bytes(),b'original')
        self.assertFalse(any(isinstance(e,c.Finished) for e in self.events))

class PublicationTests(unittest.TestCase):
    def test_cross_device_style_copy_is_private_until_fsync_and_failure_cleans_it(self):
        import download_destination as destination
        from unittest.mock import patch
        import shutil,tempfile,os
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);source=root/'source.bin';source.write_bytes(b'full source bytes'*5000)
            output=root/'output';output.mkdir();target=output/'video.bin'
            def interrupted(src,dst,*args,**kwargs):
                dst.write(src.read(1024))
                self.assertFalse(target.exists())
                raise OSError('synthetic write failure')
            with patch.object(shutil,'copyfileobj',side_effect=interrupted):
                with self.assertRaises(OSError):destination.publish_video(source,target)
            self.assertEqual(list(output.iterdir()),[])
            self.assertTrue(source.exists())
            sync=os.fsync
            def checked_sync(fd):
                self.assertFalse(target.exists())
                return sync(fd)
            with patch.object(os,'fsync',side_effect=checked_sync):
                result=destination.publish_video(source,target)
            self.assertEqual(result,target)
            self.assertEqual(target.read_bytes(),source.read_bytes())
            self.assertEqual(list(output.iterdir()),[target])

    def test_new_publication_never_replaces_a_file_created_while_downloading(self):
        import download_destination as destination
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);stage=root/'candidate';stage.write_bytes(b'new')
            target=root/'existing';target.write_bytes(b'original')
            with self.assertRaises(FileExistsError):destination.publish_new(stage,target)
            self.assertEqual(target.read_bytes(),b'original')
            self.assertEqual(stage.read_bytes(),b'new')

if __name__=='__main__':unittest.main()
