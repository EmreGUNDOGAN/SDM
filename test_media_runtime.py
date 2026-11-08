"""B1 release integrity, isolated startup selection, offline and Deno regressions."""
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

import requests
import media_runtime as runtime

ROOT = Path(__file__).resolve().parent
OLD = '2026.08.19'
NEW = '2026.11.01'


def archive(version=NEW, broken=False):
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w') as bundle:
        bundle.writestr('yt_dlp/__init__.py', "raise RuntimeError('fixture import failure')" if broken else 'from .version import __version__\nclass YoutubeDL: pass\n')
        bundle.writestr('yt_dlp/version.py', f'__version__ = {version!r}\n')
        bundle.writestr('yt_dlp_ejs/__init__.py', 'MARKER = "updated-ejs"\n')
        bundle.writestr('yt_dlp_ejs/yt/solver/core.min.js', '// fixture')
    return output.getvalue()


class Releases:
    def __init__(self, ytdlp=None, deno=None):
        self.routes = {}
        self.requests = []
        self.add('yt-dlp/yt-dlp', NEW, 'yt-dlp', ytdlp or archive(), 'SHA2-256SUMS')
        output = io.BytesIO()
        with zipfile.ZipFile(output, 'w') as bundle:
            bundle.writestr('deno.exe', deno or b'MZ-synthetic-deno')
            bundle.writestr('../outside.txt', 'must never be extracted')
        self.add('denoland/deno', 'v2.9.8', runtime.DENO_ASSET, output.getvalue(), runtime.DENO_ASSET + '.sha256sum', True)

    def add(self, repo, tag, name, data, sum_name, ps=False):
        api = f'https://api.github.com/repos/{repo}/releases/latest'
        base = f'https://github.com/{repo}/releases/download/{tag}/'
        self.routes[api] = json.dumps(dict(tag_name=tag, draft=False, prerelease=False,
                                          assets=[dict(name=name), dict(name=sum_name)])).encode()
        self.routes[base + name] = data
        digest = hashlib.sha256(data).hexdigest()
        self.routes[base + sum_name] = (f'\r\nAlgorithm : SHA256\r\nHash : {digest.upper()}\r\nPath : C:\\build\\{name}\r\n'
                                       if ps else f'{digest}  {name}\n').encode()

    def serve(self):
        fixture = self
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                from urllib.parse import unquote
                url = unquote(self.path[1:])
                fixture.requests.append((url, dict(self.headers)))
                if url.startswith('https://api.github.com/') and self.headers.get('Accept') != 'application/vnd.github+json':
                    self.send_response(415)
                    self.end_headers()
                    return
                data = fixture.routes.get(url)
                self.send_response(200 if data is not None else 404)
                self.send_header('Content-Length', str(len(data or b'')))
                self.end_headers()
                self.wfile.write(data or b'')
            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        return server, worker


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.profile = Path(self.temporary.name)
        self.tools = runtime.MediaTools(self.profile / 'tools' / 'media')
        runtime._hash_deno.cache_clear()
        state = patch.multiple(runtime, _deno_selected=False,
                               _active_deno=None, _active_deno_record=None)
        state.start()
        self.addCleanup(state.stop)
        self.bundle_version = patch.object(runtime, '_bundled_version', return_value=OLD)
        self.bundle_version.start()
        self.addCleanup(self.bundle_version.stop)
        self.fixture = Releases()
        self.server, self.worker = self.fixture.serve()
        self.addCleanup(self.stop_server)
        original = requests.Session.get
        server_url = f'http://127.0.0.1:{self.server.server_port}/'
        def mapped_get(session, url, **kwargs):
            from urllib.parse import quote
            return original(session, server_url + quote(url, safe=''), **kwargs)
        self.transport = patch.object(requests.Session, 'get', mapped_get)
        self.transport.start()
        self.addCleanup(self.transport.stop)

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.worker.join(2)

    def child(self, code):
        env = dict(os.environ, SDM_DATA_DIR=str(self.profile), PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8')
        prefix = "import media_runtime as r\nr._bundled_version=lambda:'2026.08.19'\n"
        process = subprocess.run([sys.executable, '-c', prefix + code], cwd=ROOT, env=env,
                                 capture_output=True, text=True, timeout=30)
        self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
        return json.loads(process.stdout)

    def test_old_library_updated_verified_and_selected_before_imports(self):
        result = self.tools.check()
        self.assertEqual(result, {'ytdlp': 'updated', 'deno': 'updated'})
        cached = self.tools.verified('ytdlp')
        self.assertEqual(hashlib.sha256(cached.read_bytes()).hexdigest(), self.tools.state['ytdlp']['sha256'])
        data = self.child("""
import json,sys
assert 'yt_dlp' not in sys.modules
r.activate()
import yt_dlp,yt_dlp_ejs
from yt_dlp.version import __version__
print(json.dumps(dict(version=__version__,code=yt_dlp.__file__,ejs=yt_dlp_ejs.__file__,status=r.runtime_status())))
""")
        self.assertEqual(data['version'], NEW)
        self.assertIn(str(cached), data['code'])
        self.assertIn(str(cached), data['ejs'])
        self.assertEqual(data['status']['source'], 'updated')
        self.assertEqual(data['status']['bundled_version'], OLD)
        self.assertFalse(data['status']['restart_required'])
        self.assertEqual([x.name for x in self.profile.rglob('outside.txt')], [])
        self.assertFalse(any('Cookie' in h or 'Authorization' in h for _, h in self.fixture.requests))
        # Both files are fetched from one resolved tag; no /latest/download race.
        assets = [u for u, _ in self.fixture.requests if '/releases/download/' in u]
        self.assertTrue(all(f'/{NEW}/' in u for u in assets if '/yt-dlp/yt-dlp/' in u))

    def test_wrong_sha_rejected_and_previous_copy_unchanged(self):
        self.tools.check()
        original = self.tools.verified('ytdlp')
        before = original.read_bytes()
        previous = dict(self.tools.state['ytdlp'])
        newer = '2026.11.02'
        self.fixture.add('yt-dlp/yt-dlp', newer, 'yt-dlp', archive(newer), 'SHA2-256SUMS')
        self.fixture.routes[f'https://github.com/yt-dlp/yt-dlp/releases/download/{newer}/yt-dlp'] += b'tampered'
        result = self.tools.check(force=True)
        self.assertEqual(result['ytdlp'], 'sha256-mismatch')
        self.assertEqual(self.tools.state['ytdlp'], previous)
        self.assertEqual(original.read_bytes(), before)
        self.assertFalse(self.tools._path('ytdlp', newer).exists())

    def test_background_check_stages_library_for_next_start_only(self):
        code = f"""
import requests,json
from urllib.parse import quote
original_get=requests.Session.get
def get(session,url,**kwargs):
    return original_get(session,'http://127.0.0.1:{self.server.server_port}/'+quote(url,safe=''),**kwargs)
requests.Session.get=get
r.activate()
import yt_dlp
original=yt_dlp.YoutubeDL
old=r.runtime_status()['active_version']
worker=r.start_update_check()
worker.join(10)
assert not worker.is_alive()
assert yt_dlp.YoutubeDL is original
assert r.runtime_status()['active_version']==old
assert r.runtime_status()['available_version']=={NEW!r},r.MediaTools().state
print(json.dumps(r.runtime_status()))
"""
        data = self.child(code)
        self.assertEqual(data['source'], 'bundled')
        self.assertEqual(data['available_version'], NEW)
        self.assertTrue(data['restart_required'])
        restarted = self.child("import json\nr.activate()\nprint(json.dumps(r.runtime_status()))")
        self.assertEqual(restarted['active_version'], NEW)
        self.assertEqual(restarted['source'], 'updated')

    def test_offline_uses_existing_verified_version(self):
        self.tools.check()
        with patch.object(requests.Session, 'get', side_effect=requests.ConnectionError('fixture offline')):
            result = self.tools.check(force=True)
        self.assertEqual(result, {'ytdlp': 'network-unavailable', 'deno': 'network-unavailable'})
        self.assertIsNotNone(runtime.MediaTools(self.tools.folder).verified('ytdlp'))
        data = self.child("import json\nr.activate()\nprint(json.dumps(r.runtime_status()))")
        self.assertEqual(data['active_version'], NEW)

    def test_offline_without_cache_uses_bundled_version(self):
        with patch.object(requests.Session, 'get', side_effect=requests.Timeout('fixture')):
            self.assertEqual(self.tools.check()['ytdlp'], 'network-unavailable')
        data = self.child("import json\nr.activate()\nprint(json.dumps(r.runtime_status()))")
        self.assertEqual(data['source'], 'bundled')
        self.assertIsNone(data['available_version'])

    def test_tampered_local_cache_is_never_loaded(self):
        self.tools.check()
        cached = self.tools.verified('ytdlp')
        cached.write_bytes(b'not verified Python')
        data = self.child("import json\nr.activate()\nprint(json.dumps(r.runtime_status()))")
        self.assertEqual(data['source'], 'bundled')
        self.assertIsNone(data['available_version'])

    def test_verified_but_incompatible_import_falls_back_cleanly(self):
        self.fixture.add('yt-dlp/yt-dlp', NEW, 'yt-dlp', archive(broken=True), 'SHA2-256SUMS')
        self.tools.check()
        data = self.child("""
import json,sys
r.activate()
import yt_dlp
assert all(not isinstance(f,r._ArchiveFinder) for f in sys.meta_path)
print(json.dumps(dict(status=r.runtime_status(),path=yt_dlp.__file__)))
""")
        self.assertEqual(data['status']['source'], 'bundled')
        self.assertNotIn(str(self.tools.folder), data['path'])

    def test_manual_update_does_not_replace_loaded_classes(self):
        self.tools.check()
        data = self.child("""
import json,yt_dlp
original=yt_dlp.YoutubeDL
r.activate()
assert yt_dlp.YoutubeDL is original
print(json.dumps(r.runtime_status()))
""")
        self.assertEqual(data['source'], 'bundled')
        self.assertTrue(data['restart_required'])

    def test_daily_check_and_force(self):
        stale_worker = runtime.MediaTools(self.tools.folder)
        self.tools.check()
        count = len(self.fixture.requests)
        self.assertEqual(stale_worker.check(), {})
        self.assertEqual(self.tools.check(), {})
        self.assertEqual(len(self.fixture.requests), count)
        self.tools.check(force=True)
        self.assertGreater(len(self.fixture.requests), count)

    def test_atomic_failure_preserves_committed_state(self):
        self.tools.check()
        previous = (self.tools.folder / 'state.json').read_bytes()
        before = self.tools.verified('ytdlp').read_bytes()
        self.fixture.add('yt-dlp/yt-dlp', '2026.11.02', 'yt-dlp', archive('2026.11.02'), 'SHA2-256SUMS')
        real_replace = os.replace
        def fail_archive(source, target):
            if Path(target).name == 'yt-dlp':
                raise OSError('fixture disk failure')
            return real_replace(source, target)
        with patch.object(runtime.os, 'replace', side_effect=fail_archive):
            self.assertEqual(self.tools.check(force=True)['ytdlp'], 'storage-error')
        committed = runtime.MediaTools(self.tools.folder)
        self.assertEqual(committed.verified('ytdlp').read_bytes(), before)
        self.assertEqual(json.loads(previous)['ytdlp'], committed.state['ytdlp'])
        self.assertEqual(list(self.tools.folder.rglob('*.tmp')), [])

    def test_invalid_tag_and_wrong_embedded_version(self):
        api = 'https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest'
        self.fixture.routes[api] = b'{"tag_name":"../../escape"}'
        self.assertEqual(self.tools.check()['ytdlp'], 'invalid-version')
        self.fixture.add('yt-dlp/yt-dlp', NEW, 'yt-dlp', archive('2026.10.30'), 'SHA2-256SUMS')
        self.assertEqual(self.tools.check(force=True)['ytdlp'], 'version-mismatch')
        self.assertIsNone(self.tools.verified('ytdlp'))

    def test_deno_hash_failure_keeps_previous_executable(self):
        self.tools.check()
        previous = self.tools.verified('deno').read_bytes()
        self.fixture.add('denoland/deno', 'v2.9.9', runtime.DENO_ASSET, b'wrong zip', runtime.DENO_ASSET + '.sha256sum', True)
        self.fixture.routes['https://github.com/denoland/deno/releases/download/v2.9.9/' + runtime.DENO_ASSET] += b'changed'
        self.assertEqual(self.tools.check(force=True)['deno'], 'sha256-mismatch')
        self.assertEqual(self.tools.verified('deno').read_bytes(), previous)

    def test_malformed_local_state_fails_closed(self):
        for value in ('[]', '{broken', '{"ytdlp":{"tag":"../x","sha256":"bad"}}', '{"ytdlp":null}'):
            with self.subTest(value=value):
                self.tools.folder.mkdir(parents=True, exist_ok=True)
                (self.tools.folder / 'state.json').write_text(value)
                self.assertIsNone(runtime.MediaTools(self.tools.folder).verified('ytdlp'))

    def test_zip_paths_and_duplicate_checksum_are_rejected(self):
        data = io.BytesIO(archive())
        with zipfile.ZipFile(data, 'a') as bundle:
            bundle.writestr('yt_dlp/../../escape.py', 'raise RuntimeError()')
        self.fixture.add('yt-dlp/yt-dlp', NEW, 'yt-dlp', data.getvalue(), 'SHA2-256SUMS')
        self.assertEqual(self.tools.check()['ytdlp'], 'invalid-package')
        sums = (('a' * 64) + '  yt-dlp\n') * 2
        with self.assertRaises(runtime.ToolUpdateError):
            runtime._checksum(sums.encode(), 'yt-dlp')

    def test_redirect_to_untrusted_host_is_not_requested(self):
        response = requests.Response()
        response.status_code = 302
        response.headers['Location'] = 'https://attacker.invalid/code'
        response._content = b''
        response._content_consumed = True
        with requests.Session() as session, patch.object(session, 'get', return_value=response) as get:
            with self.assertRaisesRegex(runtime.ToolUpdateError, 'invalid-source'):
                self.tools._get(session, 'https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest', 100)
            self.assertEqual(get.call_count, 1)

    def test_size_limit_and_initial_source_validation(self):
        with requests.Session() as session:
            with self.assertRaisesRegex(runtime.ToolUpdateError, 'download-limit'):
                self.tools._get(session, 'https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest', 1)
            for url in ('http://github.com/code', 'https://user:pass@github.com/code', 'https://evil.invalid/code'):
                with self.subTest(url=url), self.assertRaises(runtime.ToolUpdateError):
                    self.tools._get(session, url, 100)

    def test_updated_packages_precede_frozen_finder_and_do_not_mix(self):
        self.tools.check()
        data = self.child("""
import json,sys
class BundledFinder:
    def find_spec(self,fullname,path=None,target=None):
        if fullname.split('.')[0] in r._PACKAGES:
            raise RuntimeError('old frozen package must not be used')
sys.meta_path.insert(0,BundledFinder())
r.activate()
import yt_dlp_ejs
try:
    import yt_dlp.only_in_old_bundle
except ModuleNotFoundError:
    pass
else:
    raise AssertionError('must not mix old and new packages')
print(json.dumps(r.runtime_status()))
""")
        self.assertEqual(data['active_version'], NEW)

    def test_invalid_deno_zip_does_not_extract_or_publish(self):
        self.fixture.add('denoland/deno', 'v2.9.8', runtime.DENO_ASSET, b'not a zip', runtime.DENO_ASSET + '.sha256sum', True)
        self.assertEqual(self.tools.check()['deno'], 'invalid-package')
        self.assertIsNone(self.tools.verified('deno'))

    def test_tool_options_use_managed_deno_and_no_remote_components(self):
        self.tools.check()
        from video_downloader import tool_options
        with patch.object(runtime, 'MediaTools', return_value=self.tools):
            options = tool_options()
        self.assertEqual(options['js_runtimes'], {'deno': {'path': str(self.tools.verified('deno'))}})
        self.assertEqual(options['remote_components'], [])

    def test_newer_bundled_library_wins_over_stale_cache(self):
        self.tools.check()
        data = self.child("import json\nr._bundled_version=lambda:'2026.12.01'\nr.activate()\nprint(json.dumps(r.runtime_status()))")
        self.assertEqual(data['source'], 'bundled')

    def test_main_import_does_not_bind_video_before_initialization(self):
        data = self.child("""
import json,main,sys
assert 'yt_dlp' not in sys.modules
assert 'browser_bridge' not in sys.modules
class Initialized(Exception):pass
def activation():
    assert 'yt_dlp' not in sys.modules
    raise Initialized()
r.activate=activation
main.check_single_instance=lambda:True
try:main.main()
except Initialized:pass
else:raise AssertionError('startup must initialize tools')
print(json.dumps({'initialized_before_video':True}))
""")
        self.assertTrue(data['initialized_before_video'])

    def test_isolated_main_modes_disable_network_updates(self):
        for flag in ('--package-self-test', '--smoke-test', '--integration-test'):
            with self.subTest(flag=flag):
                data = self.child(f"""
import json,main,sys
sys.argv.append({flag!r})
class Initialized(Exception):pass
def activation():
    raise Initialized()
r.activate=activation
main.check_single_instance=lambda:True
try:main.main()
except Initialized:pass
else:raise AssertionError('startup did not initialize')
print(json.dumps({{'network_disabled':True}}))
""")
                self.assertTrue(data['network_disabled'])

    def test_deno_verification_cache_uses_path_size_mtime_and_expected_hash(self):
        self.tools.check()
        from video_downloader import tool_options
        runtime._hash_deno.cache_clear()
        digest = hashlib.file_digest
        with patch.object(runtime, 'MediaTools', return_value=self.tools), patch.object(runtime.hashlib, 'file_digest', wraps=digest) as hashed:
            for _ in range(10):
                self.assertIn('deno', tool_options()['js_runtimes'])
            self.assertEqual(hashed.call_count, 1)
            path = self.tools._path('deno', 'v2.9.8')
            stat = path.stat()
            os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
            self.assertIsNotNone(runtime.deno_path())
            self.assertEqual(hashed.call_count, 2)
            next_path = self.tools._path('deno', 'v2.9.9')
            next_path.parent.mkdir()
            next_path.write_bytes(path.read_bytes())
            self.tools.state['deno']['tag'] = 'v2.9.9'
            self.assertEqual(runtime.deno_path(), next_path)
            self.assertEqual(hashed.call_count, 3)
            for _ in range(3):
                self.tools.state['deno']['tag'] = 'v2.9.8'
                self.assertEqual(runtime.deno_path(), path)
                self.tools.state['deno']['tag'] = 'v2.9.9'
                self.assertEqual(runtime.deno_path(), next_path)
            self.assertEqual(hashed.call_count, 3)
            next_path.write_bytes(b'tampered and longer')
            self.assertIsNone(self.tools.verified('deno'))
            self.assertEqual(hashed.call_count, 4)
            self.tools.state['deno']['sha256'] = '0' * 64
            self.assertIsNone(self.tools.verified('deno'))
            self.assertEqual(hashed.call_count, 4)

    def install_ytdlp(self, tag):
        self.fixture.add('yt-dlp/yt-dlp', tag, 'yt-dlp', archive(tag), 'SHA2-256SUMS')
        self.assertEqual(self.tools.check(force=True)['ytdlp'], 'updated')
        return self.tools._path('ytdlp', tag)

    def test_cached_deno_lookup_does_not_wait_for_another_files_hash(self):
        self.tools.check()
        active = self.tools.verified('deno')
        pending = active.with_name('pending-deno.exe')
        pending.write_bytes(b'MZ-another-file')
        entered, release = threading.Event(), threading.Event()
        original = hashlib.file_digest
        def gated(stream, algorithm):
            if Path(stream.name) == pending.resolve():
                entered.set()
                self.assertTrue(release.wait(5))
            return original(stream, algorithm)
        with patch.object(runtime.hashlib, 'file_digest', gated):
            worker = threading.Thread(target=lambda: runtime._deno_digest(pending))
            worker.start()
            try:
                self.assertTrue(entered.wait(2))
                import time
                started = time.monotonic()
                self.assertEqual(runtime._deno_digest(active), self.tools.state['deno']['sha256'])
                self.assertLess(time.monotonic() - started, .2)
            finally:
                release.set()
                worker.join(5)
            self.assertFalse(worker.is_alive())

    def test_pruning_retains_selected_and_previous_after_commit(self):
        first = self.install_ytdlp(NEW)
        second = self.install_ytdlp('2026.11.02')
        third = self.install_ytdlp('2026.11.03')
        self.assertFalse(first.parent.exists())
        self.assertTrue(second.is_file() and third.is_file())
        self.assertEqual(self.tools.state['ytdlp']['previous_tag'], '2026.11.02')
        self.assertEqual(len(list(third.parent.parent.iterdir())), 2)

    def test_pruning_deno_retains_two_versions(self):
        for tag in ('v2.9.8', 'v2.9.9', 'v2.9.10'):
            data = io.BytesIO()
            with zipfile.ZipFile(data, 'w') as bundle:
                bundle.writestr('deno.exe', b'MZ-' + tag.encode())
            self.fixture.add('denoland/deno', tag, runtime.DENO_ASSET, data.getvalue(), runtime.DENO_ASSET + '.sha256sum', True)
            self.assertEqual(self.tools.check(force=True)['deno'], 'updated')
        parent = self.tools.folder / 'deno'
        self.assertEqual({p.name for p in parent.iterdir()}, {'v2.9.9', 'v2.9.10'})

    def test_pruning_handles_invalid_previous_tag_and_unrelated_folder(self):
        first = self.install_ytdlp(NEW)
        second = self.install_ytdlp('2026.11.02')
        self.tools.state['ytdlp']['previous_tag'] = ['invalid local metadata']
        runtime._atomic(self.tools.folder / 'state.json', json.dumps(self.tools.state).encode())
        unrelated = second.parent.parent / 'personal-notes'
        unrelated.mkdir()
        (unrelated / 'keep.txt').write_text('not an updater file')
        self.assertEqual(self.tools.check(force=True)['ytdlp'], 'current')
        self.assertTrue(first.exists() and second.exists())
        self.assertEqual((unrelated / 'keep.txt').read_text(), 'not an updater file')

    def test_pruning_preserves_in_use_or_locked_archive(self):
        first = self.install_ytdlp(NEW)
        self.install_ytdlp('2026.11.02')
        with patch.object(runtime, '_active_archive', str(first)):
            third = self.install_ytdlp('2026.11.03')
        self.assertTrue(first.exists())
        original = Path.unlink
        def locked(path, *args, **kwargs):
            if path == first:
                raise PermissionError('fixture locked file')
            return original(path, *args, **kwargs)
        with patch.object(Path, 'unlink', locked):
            self.assertEqual(self.tools.check(force=True)['ytdlp'], 'current')
        self.assertTrue(first.exists() and third.exists())
        self.tools.check(force=True)
        self.assertFalse(first.parent.exists())

    def test_failed_commit_never_prunes_previous_versions(self):
        first = self.install_ytdlp(NEW)
        second = self.install_ytdlp('2026.11.02')
        original = os.replace
        def fail_state(source, target):
            if Path(target).name == 'state.json':
                raise OSError('fixture commit failed')
            return original(source, target)
        self.fixture.add('yt-dlp/yt-dlp', '2026.11.03', 'yt-dlp', archive('2026.11.03'), 'SHA2-256SUMS')
        with patch.object(runtime.os, 'replace', side_effect=fail_state):
            self.assertEqual(self.tools.check(force=True)['state'], 'storage-error')
        self.assertTrue(first.exists() and second.exists())
        self.assertEqual(runtime.MediaTools(self.tools.folder).state['ytdlp']['tag'], '2026.11.02')

    def test_deno_stays_selected_until_restart(self):
        self.tools.check()
        bundle = io.BytesIO()
        with zipfile.ZipFile(bundle, 'w') as output:
            output.writestr('deno.exe', b'MZ-new-deno')
        self.fixture.add('denoland/deno', 'v2.9.9', runtime.DENO_ASSET, bundle.getvalue(), runtime.DENO_ASSET + '.sha256sum', True)
        data = self.child(f"""
import requests,json,io,zipfile
from urllib.parse import quote
original=requests.Session.get
def get(session,url,**kwargs):
    return original(session,'http://127.0.0.1:{self.server.server_port}/'+quote(url,safe=''),**kwargs)
requests.Session.get=get
r.activate()
before=str(r.deno_path())
result=r.check_updates()
assert result['result']['deno']=='updated',result
assert result['restart_required'],result
assert result['deno_active_version']=='2.9.8',result
assert result['deno_available_version']=='2.9.9',result
assert str(r.deno_path())==before
print(json.dumps({{'path':before}}))
""")
        self.assertIn('v2.9.8', data['path'])
        restarted = self.child("import json\nr.activate()\nprint(json.dumps({'path':str(r.deno_path())}))")
        self.assertIn('v2.9.9', restarted['path'])

    def test_slow_update_does_not_hold_activation_or_deno_lookup(self):
        entered = threading.Event()
        release = threading.Event()
        def slow(*args):
            entered.set()
            self.assertTrue(release.wait(5))
            raise requests.Timeout('fixture slow network')
        with patch.object(runtime.MediaTools, '_get', slow), patch.object(runtime, 'MediaTools', return_value=self.tools):
            worker = runtime.start_update_check()
            try:
                self.assertTrue(entered.wait(2))
                self.assertIs(runtime.start_update_check(), worker)
                import time
                before = time.monotonic()
                self.tools.activate()
                runtime.deno_path()
                self.assertLess(time.monotonic() - before, .5)
                self.assertTrue(worker.is_alive())
            finally:
                release.set()
                worker.join(5)
            self.assertFalse(worker.is_alive())


if __name__ == '__main__':
    unittest.main()
