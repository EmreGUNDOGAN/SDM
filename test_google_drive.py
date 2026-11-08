"""A12 through the real adapter, HTTP server, Range engine and SQLite.

Only DNS/TLS routing is replaced: Google hostnames reach a disposable loopback
server. No Google account, real profile or live download is used.
"""
from contextlib import ExitStack
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

import engine_adapter as a
import engine_contract as c
import google_drive
from budget_http import BudgetAdapter
from database import DownloadDatabase
from origin_budget import OriginBudget
import secret_headers


BLOCK = bytes(range(256)) * 4096
LARGE_SIZE = 101 * len(BLOCK)
PRIVATE = 'synthetic-confirm-value'


class GoogleDriveTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.seen = []
        self.form_action = 'https://drive.usercontent.google.com/download'
        self.form_id = 'large'
        self.form_method = 'get'
        self.form_extra = ''
        self.oversized_form = False
        self.redirect = None
        self.redirect_after_probe = None
        self.confirm_again = False
        self.omit_disposition = False
        doc = BytesIO()
        with ZipFile(doc, 'w') as archive:
            archive.writestr('word/document.xml', '<document>A12 fixture</document>')
        self.document = doc.getvalue()
        fixture = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                parsed = urlsplit(self.path)
                fields = parse_qs(parsed.query)
                host = self.headers.get('Host')
                fixture.seen.append((host, parsed.path, fields, dict(self.headers)))
                file_id = fields.get('id', [''])[0]
                redirect = fixture.redirect
                if fixture.redirect_after_probe and self.headers.get('Range') != 'bytes=0-0':
                    redirect = fixture.redirect_after_probe
                if redirect:
                    self.send_response(302)
                    self.send_header('Location', redirect)
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                if parsed.path == '/download' and file_id == 'missing':
                    self.send_error(404)
                    return
                if (parsed.path == '/download' and file_id in ('large', 'denied')
                        and ('confirm' not in fields or fixture.confirm_again)):
                    form = ('<form method="' + fixture.form_method + '" action="' + fixture.form_action + '">'
                            '<input value="' + fixture.form_id + '" name="id" type="hidden">'
                            '<input name="confirm" type="hidden" value="' + PRIVATE + '">'
                            '<input type="hidden" name="uuid" value="fixture-uuid">'
                            '<input type="hidden" name="export" value="download">'
                            + fixture.form_extra + '</form>')
                    if file_id == 'denied':
                        form = '<html><form action="https://accounts.google.com/login">Sign in</form></html>'
                    body = form.encode()
                    if fixture.oversized_form:
                        body += b' ' * 400000
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/html; charset=utf-8')
                    self.send_header('Content-Length', str(len(body)))
                    self.end_headers()
                    try:
                        self.wfile.write(body)
                    except (BrokenPipeError, ConnectionError):
                        pass
                    return
                if parsed.path == '/download' and file_id in ('small', 'large'):
                    size = LARGE_SIZE if file_id == 'large' else 131072
                    name = file_id + '.bin'
                    content = None
                elif parsed.path.endswith('/export') and host == 'docs.google.com':
                    size = len(fixture.document)
                    name = 'fixture.' + fields.get('format', [''])[0]
                    content = fixture.document
                else:
                    self.send_error(400)
                    return
                start, end = 0, size - 1
                part = self.headers.get('Range')
                if part:
                    left, right = part.removeprefix('bytes=').split('-')
                    start, end = int(left), min(int(right) if right else end, end)
                self.send_response(206 if part else 200)
                self.send_header('Content-Length', str(end - start + 1))
                self.send_header('Content-Type', 'application/octet-stream')
                if not fixture.omit_disposition:
                    self.send_header('Content-Disposition', 'attachment; filename="' + name + '"')
                self.send_header('Accept-Ranges', 'bytes')
                self.send_header('ETag', '"drive-fixture"')
                if part:
                    self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
                self.end_headers()
                try:
                    while start <= end:
                        offset = start % len(BLOCK)
                        chunk = (content[start:end + 1] if content is not None
                                 else BLOCK[offset:offset + min(end - start + 1, len(BLOCK) - offset)])
                        self.wfile.write(chunk)
                        start += len(chunk)
                except (BrokenPipeError, ConnectionError):
                    pass

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.daemon_threads = True
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.stack.callback(thread.join, 2)
        self.stack.callback(self.server.server_close)
        self.stack.callback(self.server.shutdown)

        def route(adapter, request, verify, proxies=None, cert=None):
            parsed = urlsplit(request.url)
            if parsed.hostname not in ('drive.google.com', 'drive.usercontent.google.com', 'docs.google.com'):
                raise AssertionError('Request escaped the allowed fixture hosts')
            request.headers['Host'] = parsed.netloc
            return adapter.poolmanager.connection_from_host('127.0.0.1', self.server.server_port, scheme='http')

        self.stack.enter_context(patch.object(BudgetAdapter, 'get_connection_with_tls_context', route))
        self.stack.enter_context(patch.dict(os.environ, {'NO_PROXY': '*', 'no_proxy': '*'}))
        self.budget = OriginBudget(self.root / 'budget.db')
        self.stack.enter_context(patch('origin_budget.GLOBAL_BUDGET', self.budget))
        self.store = secret_headers.SecretHeaders()
        self.stack.enter_context(patch.object(secret_headers, 'STORE', self.store))

        class Database(DownloadDatabase):
            _instance = None
        self.db = Database(self.root / 'drive.db')
        self.adapter = a.EngineAdapter(self.db)
        self.stack.callback(self.adapter.close)
        self.events = []

    def until(self, predicate, timeout=40):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.events.extend(self.adapter.drain())
            if predicate():
                return
            time.sleep(.01)
        self.fail('Drive lifecycle did not finish')

    def download(self, url, headers_ref=None):
        reply = self.adapter.submit(c.Add(url, str(self.root), file_name=f'transfer-{self.adapter.next_id}',
                                         headers_ref=headers_ref, connections=4))
        self.assertTrue(reply.ok)
        self.until(lambda: self.db.get_download(reply.download_id) is not None)
        self.assertTrue(self.adapter.submit(c.Start(reply.download_id)).ok)
        def terminals():
            return [e for e in self.events if isinstance(e, (c.Finished, c.Failed))
                    and e.env.download_id == reply.download_id]
        self.until(terminals)
        self.assertEqual(len(terminals()), 1)
        return reply.download_id, terminals()[0]

    def assert_binary(self, did, event, size):
        self.assertIsInstance(event, c.Finished)
        row = self.db.get_download(did)
        path = Path(row['filepath'])
        self.assertEqual(path.stat().st_size, size)
        expected = hashlib.sha256()
        for start in range(0, size, len(BLOCK)):
            expected.update(BLOCK[:min(len(BLOCK), size - start)])
        with path.open('rb') as stream:
            self.assertEqual(hashlib.file_digest(stream, 'sha256').digest(), expected.digest())
        self.assertTrue(any('Range' in headers for _, _, _, headers in self.seen))

    def assert_private(self):
        state = json.dumps(self.db.get_all_downloads(), ensure_ascii=False) + repr(self.events)
        state += repr(list(self.root.glob('*')))
        self.assertNotIn(PRIVATE, state)
        self.assertNotIn('fixture-uuid', state)
        self.assertNotIn('confirm=', state)

    def test_small_file_and_open_link_use_download_endpoint(self):
        for url in ('https://drive.google.com/file/d/small/view', 'https://drive.google.com/open?id=small'):
            with self.subTest(url=url):
                did, event = self.download(url)
                self.assert_binary(did, event, 131072)
                self.assertEqual(self.seen[-1][0:2], ('drive.usercontent.google.com', '/download'))
                self.assertNotIn('?', self.db.get_download(did)['url'])
                self.assertIn('/file/d/small/', self.db.get_download(did)['url'])

    def test_large_file_form_is_structural_and_real_101_mib_matches_sha(self):
        reference = self.store.put('drive.google.com', {'Cookie': PRIVATE})
        did, event = self.download('https://drive.google.com/file/d/large/view', reference)
        self.assert_binary(did, event, LARGE_SIZE)
        self.assertEqual(Path(self.db.get_download(did)['filepath']).name, 'large.bin')
        self.assertTrue(any(query.get('confirm') == [PRIVATE] for _, _, query, _ in self.seen))
        self.assertTrue(all('Cookie' not in headers for _, _, _, headers in self.seen))
        self.assertEqual(self.store.get(reference, 'drive.google.com'), {})
        self.assert_private()

    def test_docs_sheets_and_slides_export_correct_office_formats(self):
        for kind, extension in (('document', 'docx'), ('spreadsheets', 'xlsx'), ('presentation', 'pptx')):
            with self.subTest(kind=kind):
                did, event = self.download(f'https://docs.google.com/{kind}/d/fixture/edit')
                self.assertIsInstance(event, c.Finished)
                path = Path(self.db.get_download(did)['filepath'])
                self.assertEqual(path.suffix, '.' + extension)
                self.assertEqual(hashlib.sha256(path.read_bytes()).digest(), hashlib.sha256(self.document).digest())
                self.assertEqual(self.seen[-1][2]['format'], [extension])

    def test_denied_and_missing_files_return_static_actions(self):
        for file_id, code in (('denied', c.ErrorCode.AUTH_REQUIRED), ('missing', c.ErrorCode.NOT_FOUND)):
            with self.subTest(file_id=file_id), self.assertLogs('SDM.Engine', level='ERROR') as logs:
                did, event = self.download(f'https://drive.google.com/file/d/{file_id}/view')
                self.assertIsInstance(event, c.Failed)
                self.assertEqual(event.code, code)
                self.assertEqual(event.message, a.MESSAGES[code])
                if code == c.ErrorCode.AUTH_REQUIRED:
                    self.assertEqual(event.next_action, c.NextAction.CHANGE_URL)
                self.assertFalse(Path(self.db.get_download(did)['filepath']).exists())
                self.assertNotIn(PRIVATE, '\n'.join(logs.output))

    def test_confirmation_cannot_change_host_scheme_or_file_identity(self):
        for action, file_id in (('http://127.0.0.1/download', 'large'),
                                ('https://drive.usercontent.google.com.evil.test/download', 'large'),
                                ('https://drive.usercontent.google.com/download', 'different')):
            with self.subTest(action=action, file_id=file_id):
                self.form_action, self.form_id = action, file_id
                before = len(self.seen)
                _, event = self.download('https://drive.google.com/file/d/large/view')
                self.assertIsInstance(event, c.Failed)
                self.assertEqual(len(self.seen), before + 1)
                self.assert_private()

    def test_post_and_duplicate_identity_fields_are_rejected(self):
        for method, extra in (('post', ''), ('get', '<input type="hidden" name="id" value="different">')):
            with self.subTest(method=method):
                self.form_method, self.form_extra = method, extra
                before = len(self.seen)
                _, event = self.download('https://drive.google.com/file/d/large/view')
                self.assertIsInstance(event, c.Failed)
                self.assertEqual(len(self.seen), before + 1)

    def test_oversized_and_repeated_confirmation_are_bounded_and_release_budget(self):
        for oversized in (True, False):
            with self.subTest(oversized=oversized):
                self.oversized_form, self.confirm_again = oversized, not oversized
                before = len(self.seen)
                _, event = self.download('https://drive.google.com/file/d/large/view')
                self.assertIsInstance(event, c.Failed)
                self.assertEqual(event.code, c.ErrorCode.PROTOCOL_ERROR if oversized else c.ErrorCode.AUTH_REQUIRED)
                self.assertEqual(len(self.seen), before + (1 if oversized else 2))
                self.assertTrue(all(state['inflight'] == state['charged'] == 0 for state in self.budget.states.values()))
                self.assert_private()

    def test_redirect_to_login_or_private_host_is_rejected_before_connection(self):
        for target, code in (('https://accounts.google.com/login', c.ErrorCode.AUTH_REQUIRED),
                             ('http://127.0.0.1/private', c.ErrorCode.BLOCKED_ADDRESS)):
            with self.subTest(target=target):
                self.redirect = target
                before = len(self.seen)
                _, event = self.download('https://drive.google.com/file/d/small/view')
                self.assertEqual(event.code, code)
                self.assertEqual(len(self.seen), before + 1)

    def test_worker_redirect_is_also_checked(self):
        self.redirect_after_probe = 'http://127.0.0.1/private'
        _, event = self.download('https://drive.google.com/file/d/small/view')
        self.assertIsInstance(event, c.Failed)
        self.assertEqual(event.code, c.ErrorCode.BLOCKED_ADDRESS)
        self.assertTrue(all(path == '/download' for _, path, _, _ in self.seen))

    def test_redirect_loop_is_bounded(self):
        self.redirect = 'https://drive.usercontent.google.com/download?id=small&export=download'
        _, event = self.download('https://drive.google.com/file/d/small/view')
        self.assertEqual(event.code, c.ErrorCode.PROTOCOL_ERROR)
        self.assertEqual(len(self.seen), 6)
        self.assertTrue(all(state['inflight'] == state['charged'] == 0 for state in self.budget.states.values()))

    def test_resource_key_reaches_confirmation_but_not_database_or_events(self):
        did, event = self.download('https://drive.google.com/open?id=large&resourcekey=' + PRIVATE)
        self.assertIsInstance(event, c.Finished)
        self.assert_binary(did, event, LARGE_SIZE)
        self.assertTrue(all(fields.get('resourcekey') == [PRIVATE] for _, _, fields, _ in self.seen))
        self.assert_private()

    def test_export_without_disposition_still_has_office_extension(self):
        self.omit_disposition = True
        did, event = self.download('https://docs.google.com/document/d/fixture/edit')
        self.assertIsInstance(event, c.Finished)
        self.assertEqual(Path(self.db.get_download(did)['filepath']).name, 'fixture.docx')

    def test_unrelated_hosts_and_ambiguous_ids_do_not_get_rewritten(self):
        for url in ('https://example.test/file/d/fixture/view',
                    'https://drive.google.com.evil.test/file/d/fixture/view',
                    'https://drive.google.com/open?id=first&id=second',
                    'https://drive.google.com/drive/folders/fixture'):
            self.assertIsNone(google_drive.download_url(url))

    def test_uc_and_usercontent_links_preserve_only_needed_fields(self):
        for url in ('https://drive.google.com/uc?id=small&export=download',
                    'https://drive.usercontent.google.com/download?id=small&confirm=' + PRIVATE):
            self.assertEqual(google_drive.download_url(url),
                             'https://drive.usercontent.google.com/download?id=small&export=download')
            self.assertEqual(google_drive.share_url(url), 'https://drive.google.com/file/d/small/view')


if __name__ == '__main__':
    unittest.main()
