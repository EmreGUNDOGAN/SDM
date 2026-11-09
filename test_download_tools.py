"""Real HTTP/files/SQLite for D2/D4/D5/D6; disposable profiles only."""
from contextlib import ExitStack
from email.utils import parsedate_to_datetime
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from io import BytesIO
import tempfile
import threading
import time
import unittest
import zipfile
from unittest.mock import patch

import curl_import
from database import DownloadDatabase
from download_dates import apply_server_date
from download_destination import find_duplicates, publish_replacement, resolve_conflict
import engine_adapter as a
import engine_contract as c
from origin_budget import OriginBudget, BudgetCancelled
from preferences import validate_settings
import secret_headers
import site_scan


BODY = b'D group real HTTP fixture\0' * 8192
MODIFIED = 'Mon, 02 Nov 2026 10:00:00 GMT'
PRIVATE = 'synthetic-private-header'


class DownloadToolTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.seen = []
        self.archive_body = None
        fixture = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                fixture.seen.append((self.path, dict(self.headers), time.monotonic()))
                pages = {'/robots.txt': 'User-agent: *\nDisallow: /private\n',
                         '/': '<a href="/one">one</a><a href="/private/file.bin">denied</a>'
                              '<a href="http://127.0.0.2/outside.bin">outside</a>',
                         '/one': '<a href="/file.bin">file</a><a href="/two">two</a>',
                         '/two': '<a href="/third.bin">too deep</a>',
                         '/redirect': '<a href="/jump">jump</a>'}
                if self.path == '/jump':
                    self.send_response(302)
                    self.send_header('Location', '/private/file.bin')
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                if self.path in pages:
                    body = pages[self.path].encode()
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/plain' if self.path == '/robots.txt' else 'text/html')
                    self.send_header('Content-Length', str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if self.path.startswith('/auth') and (self.headers.get('Cookie') != PRIVATE
                        or self.headers.get('X-Fixture') != PRIVATE):
                    self.send_response(403)
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                payload = fixture.archive_body if self.path == '/archive.zip' else BODY
                start, end = 0, len(payload) - 1
                part = self.headers.get('Range')
                if part:
                    left, right = part.removeprefix('bytes=').split('-')
                    start, end = int(left), min(int(right) if right else end, end)
                self.send_response(206 if part else 200)
                self.send_header('Content-Type', 'application/octet-stream')
                self.send_header('Content-Length', str(end - start + 1))
                self.send_header('ETag', '"d-fixture"')
                self.send_header('Last-Modified', MODIFIED)
                self.send_header('Accept-Ranges', 'bytes')
                if part:
                    self.send_header('Content-Range', f'bytes {start}-{end}/{len(payload)}')
                self.end_headers()
                try:
                    self.wfile.write(payload[start:end + 1])
                except (BrokenPipeError, ConnectionError):
                    pass

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.daemon_threads = True
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.stack.callback(thread.join, 2)
        self.stack.callback(self.server.server_close)
        self.stack.callback(self.server.shutdown)
        self.url = f'http://127.0.0.1:{self.server.server_port}'
        self.stack.enter_context(patch.dict(os.environ, {'SDM_DATA_DIR': str(self.root),
            'SDM_TEST_MODE': '1', 'SDM_TEST_STREAM_ORIGIN': self.url, 'NO_PROXY': '*'}))
        self.stack.enter_context(patch('origin_budget.GLOBAL_BUDGET', OriginBudget(self.root / 'budget.db')))
        self.store = secret_headers.SecretHeaders()
        self.stack.enter_context(patch.object(secret_headers, 'STORE', self.store))

        class Database(DownloadDatabase):
            _instance = None
        self.db = Database(self.root / 'tools.db')
        self.adapter = a.EngineAdapter(self.db)
        self.stack.callback(self.adapter.close)

    def download(self, command, expected=BODY):
        reply = self.adapter.submit(command)
        self.assertTrue(reply.ok)
        self.assertTrue(self.adapter.submit(c.Start(reply.download_id)).ok)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            for event in self.adapter.drain():
                if isinstance(event, (c.Finished, c.Failed)) and event.env.download_id == reply.download_id:
                    self.assertIsInstance(event, c.Finished)
                    self.assertEqual(hashlib.sha256(Path(event.path).read_bytes()).digest(), hashlib.sha256(expected).digest())
                    return event
            time.sleep(.01)
        self.fail('Expected download did not finish')

    def test_curl_browser_headers_are_sent_but_never_persisted(self):
        command = f"curl '{self.url}/auth?temporary={PRIVATE}' -H 'X-Fixture: {PRIVATE}' -b '{PRIVATE}' --compressed -L"
        parsed = curl_import.parse_curl(command)
        reference = parsed.headers_ref
        self.assertNotIn(PRIVATE, repr(parsed))
        event = self.download(parsed.to_add(self.root, file_name='curl.bin'))
        self.assertTrue(all(headers.get('Cookie') == PRIVATE and headers.get('X-Fixture') == PRIVATE
                            for path, headers, _ in self.seen if path.startswith('/auth')))
        self.assertNotIn(PRIVATE, json.dumps(self.db.get_all_downloads()))
        self.assertNotIn(PRIVATE, repr(event))
        self.assertEqual(self.store.get(reference, '127.0.0.1'), {})

    def test_curl_post_is_parsed_privately_and_not_silently_changed_to_get(self):
        parsed = curl_import.parse_curl(f"curl '{self.url}/auth' -X POST --data-raw 'value={PRIVATE}'")
        self.assertEqual(parsed.method, 'POST')
        self.assertEqual(parsed.body, ('value=' + PRIVATE).encode())
        self.assertNotIn(PRIVATE, repr(parsed))
        with self.assertRaises(ValueError):
            curl_import.CurlRequest(parsed.url, 'PUT', None, parsed.body).to_add(self.root)
        command = parsed.to_add(self.root)
        self.assertEqual(command.method, 'POST')
        self.assertEqual(command.body, parsed.body)
        self.assertNotIn(PRIVATE, repr(command))
        self.assertFalse(self.seen)
        parsed.close()
        self.assertIsNone(parsed.body)

    def test_curl_files_shell_commands_and_multiple_urls_are_rejected(self):
        for command in (f"curl '{self.url}/file' --data-binary '@private.txt'",
                        f"curl '{self.url}/file' -H '@private.txt'",
                        f"curl '{self.url}/file' --config private.txt",
                        f"curl '{self.url}/file' ; echo private",
                        f"curl '{self.url}/first' '{self.url}/second'"):
            with self.subTest(command=command), self.assertRaises(ValueError):
                curl_import.parse_curl(command)
        self.assertFalse(self.seen)

    def test_curl_invalid_header_errors_never_contain_values(self):
        with self.assertRaises(ValueError) as error:
            curl_import.parse_curl(f"curl '{self.url}/file' -H 'X-Fixture: {PRIVATE}\ninvalid'")
        self.assertNotIn(PRIVATE, str(error.exception))

    def test_scan_depth_robots_origin_filters_and_rate_use_real_http(self):
        files = site_scan.scan(self.url + '/', extensions=['bin'], mime_types=['application/*'],
                               min_bytes=len(BODY), max_bytes=len(BODY))
        self.assertEqual([file.url for file in files], [self.url + '/file.bin'])
        paths = [path for path, _, _ in self.seen]
        self.assertIn('/two', paths)
        self.assertNotIn('/third.bin', paths)
        self.assertNotIn('/private/file.bin', paths)
        self.assertTrue(all(headers.get('User-Agent') == 'SDM' for _, headers, _ in self.seen))
        times = [when for _, _, when in self.seen]
        self.assertTrue(all(right - left >= .45 for left, right in zip(times, times[1:])))

    def test_scan_redirect_cannot_bypass_robots(self):
        with self.assertRaises(ValueError):
            site_scan.scan(self.url + '/redirect')
        self.assertFalse(any(path.startswith('/private') for path, _, _ in self.seen))

    def test_scan_cancellation_and_private_addresses_are_blocked(self):
        with self.assertRaises(BudgetCancelled):
            site_scan.scan(self.url, stopped=lambda: True)
        with self.assertRaises(ValueError):
            site_scan.scan('http://127.0.0.2/private')
        self.assertFalse(self.seen)

    def test_scan_filters_exclude_wrong_extension_and_size(self):
        self.assertEqual(site_scan.scan(self.url + '/file.bin', extensions=['mp4']), ())
        self.assertEqual(site_scan.scan(self.url + '/file.bin', min_bytes=len(BODY) + 1), ())

    def test_server_date_default_off_and_enabled_before_publication(self):
        self.adapter.apply_settings({'preserve_server_date': True})
        enabled = self.download(c.Add(self.url + '/file.bin', str(self.root), 'date-on.bin'))
        expected = parsedate_to_datetime(MODIFIED).timestamp()
        self.assertAlmostEqual(Path(enabled.path).stat().st_mtime, expected, delta=1)
        self.adapter.apply_settings({'preserve_server_date': False})
        disabled = self.download(c.Add(self.url + '/file.bin', str(self.root), 'date-off.bin'))
        self.assertGreater(Path(disabled.path).stat().st_mtime, expected + 60)
        self.assertFalse(apply_server_date(disabled.path, 'invalid'))

    def test_destination_choices_and_database_duplicates_preserve_original(self):
        target = self.root / 'existing.bin'
        target.write_bytes(b'original')
        did = self.db.add_download(self.url + '/file.bin', target.name, str(target))
        self.assertEqual(find_duplicates(self.db, target), (did,))
        self.assertIsNone(resolve_conflict(target, 'cancel'))
        self.assertNotEqual(resolve_conflict(target, 'rename'), target)
        self.assertEqual(resolve_conflict(target, 'overwrite'), target)
        self.assertEqual(target.read_bytes(), b'original')
        staged = self.root / 'new.bin'
        staged.write_bytes(BODY)
        with patch('download_destination.os.fsync', side_effect=OSError('synthetic write failure')):
            with self.assertRaises(OSError):
                publish_replacement(staged, target)
        self.assertEqual(target.read_bytes(), b'original')
        publish_replacement(staged, target)
        self.assertEqual(target.read_bytes(), BODY)
        self.assertFalse(staged.exists())

    def test_new_settings_validate_and_preserve_existing_keys(self):
        self.assertEqual(validate_settings({'torrent_port': 54321, 'preserve_server_date': True})['torrent_port'], 54321)
        for settings in ({'torrent_port': 80}, {'torrent_port': True}, {'preserve_server_date': 'yes'},
                         {'auto_extract': 'yes'}, {'extract_dir': '\0bad'}):
            with self.assertRaises(ValueError):
                validate_settings(settings)

    def test_http_completion_automatically_extracts_zip_and_preserves_archive(self):
        buffer = BytesIO()
        with zipfile.ZipFile(buffer, 'w') as archive:
            archive.writestr('folder/payload.bin', BODY)
        self.archive_body = buffer.getvalue()
        self.adapter.apply_settings({'auto_extract': True})
        event = self.download(c.Add(self.url + '/archive.zip', str(self.root), 'archive.zip'), self.archive_body)
        self.assertTrue(Path(event.path).is_file())
        extracted = self.root / 'archive · çıkarıldı' / 'folder' / 'payload.bin'
        self.assertEqual(extracted.read_bytes(), BODY)
        self.assertEqual(list(self.root.glob('.sdm-extract-*')), [])

    def test_failed_auto_extraction_does_not_turn_successful_download_into_failure(self):
        buffer = BytesIO()
        with zipfile.ZipFile(buffer, 'w') as archive:
            archive.writestr('../outside.bin', BODY)
        self.archive_body = buffer.getvalue()
        self.adapter.apply_settings({'auto_extract': True})
        with self.assertLogs('SDM.EngineAdapter', level='WARNING'):
            event = self.download(c.Add(self.url + '/archive.zip', str(self.root), 'archive.zip'), self.archive_body)
        self.assertTrue(Path(event.path).is_file())
        self.assertFalse((self.root / 'outside.bin').exists())
        self.assertFalse((self.root / 'archive · çıkarıldı').exists())


if __name__ == '__main__':
    unittest.main()
