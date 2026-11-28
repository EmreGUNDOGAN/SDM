"""Bounded access refresh; cancellation must never restart a download."""
import tempfile
import unittest
from unittest.mock import patch
from video_downloader import VideoDownloadTask

class AccessTests(unittest.TestCase):
    def run_failure(self,error,cancel=False):
        with tempfile.TemporaryDirectory() as folder:
            task=VideoDownloadTask(1,'https://example.com/video',folder)
            if cancel:task._cancel_flag.set()
            with patch('video_downloader.yt_dlp.YoutubeDL') as factory:
                factory.return_value.__enter__.return_value.extract_info.side_effect=RuntimeError(error)
                task._run()
                return task,factory.call_count
    def test_forbidden_refreshes_only_once(self):
        task,count=self.run_failure('HTTP Error 403: Forbidden')
        self.assertEqual(count,2)
        self.assertEqual(task.status,'Hata')
    def test_other_error_does_not_refresh(self):
        task,count=self.run_failure('HTTP Error 401: Unauthorized')
        self.assertEqual(count,1)
        self.assertEqual(task.status,'Hata')
    def test_cancellation_does_not_refresh(self):
        task,count=self.run_failure('HTTP Error 403: Forbidden',cancel=True)
        self.assertEqual(count,1)
        self.assertEqual(task.status,'İptal Edildi')

class ReconnectTests(unittest.TestCase):
    """2.0.10: a dropped connection is waited out, parts survive a failure, the log shows why."""
    def setUp(self):
        from pathlib import Path
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        patcher=patch('utils.CONFIG_DIR',Path(self.folder.name)/'profile');patcher.start();self.addCleanup(patcher.stop)
    def failing_run(self,error,waits=(0,0,0),before=None):
        task=VideoDownloadTask(60,'https://example.com/video',self.folder.name)
        with patch('video_downloader.AUTO_RETRY_WAITS',waits), \
             patch('video_downloader.yt_dlp.YoutubeDL') as factory:
            factory.return_value.__enter__.return_value.extract_info.side_effect=RuntimeError(error)
            if before:before(task)
            task._run()
        return task,factory.call_count
    def test_transient_error_is_retried_three_times_then_fails_as_dropped_connection(self):
        task,count=self.failing_run('HTTP Error 429: Too Many Requests')
        self.assertEqual(count,4)
        self.assertEqual(task.status,'Hata')
        self.assertTrue(task.transient_failure)
        self.assertIsNone(task.wait_note)
    def test_permanent_error_fails_at_once(self):
        task,count=self.failing_run('HTTP Error 401: Unauthorized')
        self.assertEqual(count,1)
        self.assertFalse(task.transient_failure)
    def test_pause_during_the_wait_stops_without_another_attempt(self):
        import threading,time
        started=time.monotonic()
        task,count=self.failing_run('Read timed out',waits=(30,),
            before=lambda task:threading.Timer(.2,task.pause).start())
        self.assertLess(time.monotonic()-started,10)
        self.assertEqual(count,1)
        self.assertEqual(task.status,'Duraklatıldı')
    def test_failure_keeps_downloaded_parts_and_cancel_removes_them(self):
        from download_cleanup import video_staging
        def part(task):
            stage=video_staging(task.dest_folder,60);stage.mkdir(parents=True,exist_ok=True)
            (stage/'video.mp4.part-Frag1.part').write_bytes(b'x')
        self.failing_run('HTTP Error 401: Unauthorized',before=part)
        stage=video_staging(self.folder.name,60)
        self.assertTrue((stage/'video.mp4.part-Frag1.part').exists())
        def cancel(task):
            part(task);task._cancel_flag.set()
        self.failing_run('HTTP Error 401: Unauthorized',before=cancel)
        self.assertFalse(stage.exists())
    def test_log_reason_keeps_only_the_host(self):
        from video_downloader import error_reason
        text=error_reason('HTTP Error 429 for https://cdn.example.net/hls/SECRETTOKEN/seg-9.ts?sig=abc and more')
        self.assertEqual(text,'HTTP Error 429 for <cdn.example.net> and more')
    def test_subtitle_progress_does_not_rename_the_row(self):
        names=[]
        task=VideoDownloadTask(61,'https://example.com/video',self.folder.name,
            metadata_callback=lambda did,name,*rest:names.append(name))
        task.target_filepath=str(task.dest_folder/'Bölüm 8.mkv')
        task._progress_hook({'status':'downloading','filename':'nm [nm].sub1.vtt','downloaded_bytes':10})
        self.assertEqual(names,[])


class RetryAfterTests(unittest.TestCase):
    """2.0.10: a 429 with Retry-After is waited out and the same request is sent again."""
    def ydl(self,statuses,retry_after):
        import io,threading
        from stream_media import StreamYoutubeDL
        class Reply:
            def __init__(self,status):
                self.status_code,self.reason,self.url=status,'',"https://cdn.example.net/seg.ts"
                self.headers={'Retry-After':retry_after} if status==429 else {}
                self.raw=io.BytesIO(b'data')
            def close(self):pass
        class Session:
            calls=0
            def request(self,*args,**kwargs):
                Session.calls+=1
                return Reply(statuses[min(Session.calls,len(statuses))-1])
        owner=type('Owner',(),{'_cancel_flag':threading.Event(),'wait_note':None})()
        ydl=StreamYoutubeDL.__new__(StreamYoutubeDL)
        ydl.params={'sdm_task':owner};ydl.stream_session=Session()
        return ydl,Session
    def test_waits_the_asked_seconds_then_retries(self):
        import time
        ydl,session=self.ydl([429,200],'1')
        started=time.monotonic()
        result=ydl.urlopen('https://cdn.example.net/seg.ts')
        self.assertGreaterEqual(time.monotonic()-started,.9)
        self.assertEqual(result.status,200)
        self.assertEqual(session.calls,2)
    def test_too_long_or_missing_wait_is_not_waited(self):
        from yt_dlp.networking.exceptions import HTTPError
        for value in ('1000',''):
            ydl,session=self.ydl([429,200],value)
            with self.assertRaises(HTTPError):ydl.urlopen('https://cdn.example.net/seg.ts')
            self.assertEqual(session.calls,1)
    def test_http_date_is_understood(self):
        from stream_media import retry_after
        self.assertEqual(retry_after('Wed, 21 Oct 2015 07:28:00 GMT',now=1445412450),30.0)
        self.assertIsNone(retry_after('soon'))


class PreparationTests(unittest.TestCase):
    def test_real_mkdir_failure_reports_terminal_error_on_worker(self):
        from pathlib import Path
        import threading
        with tempfile.TemporaryDirectory() as folder:
            blocked=Path(folder)/'blocked';blocked.write_bytes(b'keep')
            states=[];crashes=[]
            task=VideoDownloadTask(50,'https://example.invalid/video',blocked,
                status_callback=lambda did,state,error:states.append(state))
            with patch('threading.excepthook',side_effect=lambda args:crashes.append(args.exc_type)):
                task.start();task._thread.join(5)
            self.assertFalse(task._thread.is_alive())
            self.assertEqual(crashes,[])
            self.assertIn('Hata',states)
            self.assertEqual(blocked.read_bytes(),b'keep')

    def test_postprocessor_preparation_failure_reports_error_and_cleans_stage(self):
        from pathlib import Path
        from download_cleanup import video_staging
        with tempfile.TemporaryDirectory() as folder:
            states=[];crashes=[]
            task=VideoDownloadTask(51,'https://example.invalid/video',folder,
                status_callback=lambda did,state,error:states.append(state))
            with patch('media_postprocess.postprocessors',side_effect=ValueError('synthetic')), \
                 patch('threading.excepthook',side_effect=lambda args:crashes.append(args.exc_type)):
                task.start();task._thread.join(5)
            self.assertEqual(crashes,[])
            self.assertIn('Hata',states)
            self.assertFalse(video_staging(Path(folder),51).exists())
