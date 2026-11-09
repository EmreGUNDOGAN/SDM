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
