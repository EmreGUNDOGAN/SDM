"""A5b: FFmpeg input credits share the actual Range/yt-dlp origin budget."""
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
import tempfile
import threading
import unittest
from unittest.mock import patch

import origin_budget
from budget_http import budget_session
import video_section


class SectionBudgetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.budget = origin_budget.OriginBudget(self.root / 'limits.db')
        self.stack = self.enterContext(ExitStack())
        self.stack.enter_context(patch.object(origin_budget, 'GLOBAL_BUDGET', self.budget))
        tools = self.root / 'tools'
        tools.mkdir()
        for name in ('ffmpeg.exe', 'ffprobe.exe'):
            (tools / name).touch()
        self.stack.enter_context(patch('video_downloader.tool_options', return_value={'ffmpeg_location': str(tools)}))
        self.requests = []
        self.probed = threading.Event()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                owner.requests.append((self.path, self.headers.get('Range')))
                self.send_response(206)
                body = b'x' if self.headers.get('Range') == 'bytes=0-0' else b'range body'
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Content-Range', f'bytes 0-{len(body)-1}/{len(body)}')
                self.end_headers()
                try:
                    self.wfile.write(body)
                except OSError:
                    pass
                if sum(path != '/range' for path, _ in owner.requests) >= 2:
                    owner.probed.set()

        self.servers = []
        for _ in range(2):
            server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self.servers.append(server)
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
        self.urls = [f'http://127.0.0.1:{server.server_port}' for server in self.servers]
        for url in self.urls:
            with self.budget.condition:
                state = self.budget._state(origin_budget.origin_key(url), 2)
                state['learned'] = True
        self.started = threading.Event()
        self.run_state = []
        self.errors = []
        self.results = []
        self.task = SimpleNamespace(section={'start': 1, 'end': 4, 'exact': False},
            is_audio_only=False, connections=2, _cancel_flag=threading.Event(), _paused=False)
        self.staging = self.root / 'staging'
        self.staging.mkdir()
        self.stack.enter_context(patch.object(video_section, '_run_part', side_effect=self.run_part))
        self.stack.enter_context(patch.object(video_section, '_finish_part',
            side_effect=lambda *args: {'file': args[2].name, 'head': 1, 'duration': 3, 'next': 4}))
        self.stack.enter_context(patch.object(video_section, '_join_parts', side_effect=self.join_parts))

    def states(self):
        with self.budget.condition:
            return {key: state['charged'] for key, state in self.budget.states.items()}

    def run_part(self, task, args, staging, part, *rest, **kwargs):
        self.run_state.append(self.states())
        self.started.set()
        part.write_bytes(b'copied media')
        return False

    def join_parts(self, ffmpeg, staging, parts, target):
        self.assertTrue(all(count == 0 for count in self.states().values()),
                        'local muxing must not retain network credits')
        target.write_bytes(b'joined media')

    def info(self, split=True, cross=False):
        video = dict(url=self.urls[0] + '/video', protocol='http', vcodec='h264', acodec='none', format_id='v')
        if not split:
            return dict(video, title='Fixture', duration=8, acodec='aac')
        audio = dict(url=self.urls[int(cross)] + '/audio', protocol='http', vcodec='none', acodec='aac', format_id='a')
        return dict(title='Fixture', duration=8, requested_formats=[video, audio])

    def work(self, info):
        try:
            self.results.append(video_section.download_section(self.task, info, self.staging))
        except Exception as error:
            self.errors.append(error)

    def start_worker(self, info):
        thread = threading.Thread(target=self.work, args=(info,), daemon=True)
        def stop():
            self.task._cancel_flag.set()
            thread.join(4)
        self.addCleanup(stop)
        thread.start()
        return thread

    def assert_released(self):
        with self.budget.condition:
            self.assertTrue(all(state['charged'] == state['inflight'] == 0
                                for state in self.budget.states.values()))

    def test_split_waits_for_both_slots_while_real_range_holds_one(self):
        with budget_session(2, lambda: False) as session:
            response = self.enterContext(session.get(self.urls[0] + '/range', stream=True))
            thread = self.start_worker(self.info())
            self.assertTrue(self.probed.wait(3), 'preflight must finish with the remaining slot')
            self.assertFalse(self.started.wait(.7), 'FFmpeg must wait for two credits, not accept one')
            response.close()
            thread.join(4)
        self.assertFalse(thread.is_alive())
        self.assertEqual(self.errors, [])
        self.assertEqual(self.run_state[0][origin_budget.origin_key(self.urls[0])], 2)
        self.assert_released()

    def test_input_count_is_charged_per_actual_origin_and_released(self):
        for split, cross, expected in ((False, False, [1, 0]), (True, False, [2, 0]), (True, True, [1, 1])):
            with self.subTest(split=split, cross=cross):
                self.work(self.info(split, cross))
                self.assertEqual(self.errors, [])
                self.assertEqual([self.run_state[-1][origin_budget.origin_key(url)] for url in self.urls], expected)
                self.assert_released()

    def test_zero_budget_wait_is_cancellable_without_opening_http_or_ffmpeg(self):
        with self.budget.reserve(self.urls[0], 2, 2):
            thread = self.start_worker(self.info())
            self.assertFalse(self.started.wait(.2))
            self.assertEqual(self.requests, [])
            self.task._cancel_flag.set()
            thread.join(2)
            self.assertFalse(thread.is_alive())
        self.assertEqual(len(self.errors), 1)
        self.assertIsInstance(self.errors[0], RuntimeError)
        self.assertIsInstance(self.errors[0].__cause__, origin_budget.BudgetCancelled)
        self.assert_released()

    def test_ffmpeg_error_and_launch_failure_release_all_credits(self):
        for failure in (RuntimeError('fixture ffmpeg failed'), OSError('fixture launch failed')):
            with self.subTest(failure=type(failure).__name__):
                self.errors.clear()
                def fail(*args, **kwargs):
                    self.assertEqual(self.states()[origin_budget.origin_key(self.urls[0])], 2)
                    raise failure
                with patch.object(video_section, '_run_part', side_effect=fail):
                    self.work(self.info())
                self.assertEqual(self.errors, [failure])
                self.assert_released()

    def test_pause_and_cancel_release_after_the_process_stops(self):
        for paused in (True, False):
            with self.subTest(paused=paused):
                video_section._clear_parts(self.staging)
                self.task._paused = False
                self.task._cancel_flag.clear()
                self.errors.clear()
                def stopped(*args, **kwargs):
                    self.run_part(*args, **kwargs)
                    self.task._paused = paused
                    self.task._cancel_flag.set()
                    return True
                with patch.object(video_section, '_run_part', side_effect=stopped):
                    self.work(self.info())
                self.assertEqual(len(self.errors), 1)
                self.assertIsInstance(self.errors[0], RuntimeError)
                self.assertEqual(self.run_state[-1][origin_budget.origin_key(self.urls[0])], 2)
                self.assert_released()

    def test_multi_origin_wait_holds_no_partial_credits_and_cancels(self):
        with self.budget.reserve(self.urls[1], 2, 2):
            waiting = threading.Event()
            original_wait = self.budget.condition.wait
            def wait(*args):
                waiting.set()
                return original_wait(*args)
            def work():
                try:
                    with self.budget.reserve_streams(self.urls, 2, self.task._cancel_flag.is_set):
                        self.started.set()
                except Exception as error:
                    self.errors.append(error)
            with patch.object(self.budget.condition, 'wait', side_effect=wait):
                thread = threading.Thread(target=work, daemon=True)
                thread.start()
                try:
                    self.assertTrue(waiting.wait(2))
                    self.assertEqual(self.states()[origin_budget.origin_key(self.urls[0])], 0)
                    self.assertFalse(self.started.is_set())
                finally:
                    self.task._cancel_flag.set()
                    thread.join(2)
            self.assertFalse(thread.is_alive())
        self.assertEqual(len(self.errors), 1)
        self.assertIsInstance(self.errors[0], origin_budget.BudgetCancelled)
        self.assert_released()

    def test_learned_single_slot_does_not_grant_a_two_input_job(self):
        with self.budget.condition:
            self.budget.states[origin_budget.origin_key(self.urls[0])]['limit'] = 1
        thread = self.start_worker(self.info())
        self.assertTrue(self.probed.wait(3))
        self.assertFalse(self.started.wait(.7))
        self.task._cancel_flag.set()
        thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(self.errors), 1)
        self.assertIsInstance(self.errors[0], RuntimeError)
        self.assertIsInstance(self.errors[0].__cause__, origin_budget.BudgetCancelled)
        self.assert_released()


if __name__ == '__main__':
    unittest.main()
