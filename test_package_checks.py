import types
import hashlib
import importlib.metadata
import json
import re
import unittest
from pathlib import Path
from unittest.mock import patch
import tempfile
from contextlib import nullcontext
from tools.check_package import compare_code,normalized
from tools import check_package
import prepare_ci_tools


class ReleasePreparationTests(unittest.TestCase):
    root = Path(__file__).resolve().parent

    def test_release_metadata_versions_agree(self):
        from app_version import VERSION
        manifest = json.loads((self.root / 'extension/manifest.json').read_text(encoding='utf-8'))
        package = json.loads((self.root / 'package.json').read_text(encoding='utf-8'))
        lock = json.loads((self.root / 'package-lock.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['version'], VERSION)
        self.assertEqual(package['version'], VERSION)
        self.assertEqual(lock['version'], VERSION)
        self.assertEqual(lock['packages']['']['version'], VERSION)

    def test_build_requires_manual_dispatch_and_publication_defaults_off(self):
        workflow = (self.root / '.github/workflows/release.yml').read_text(encoding='utf-8')
        events = workflow.split('\non:\n', 1)[1].split('\npermissions:', 1)[0]
        self.assertEqual(re.findall(r'^  ([a-z_]+):', events, re.MULTILINE), ['workflow_dispatch'])
        publish = events.split('      publish:\n', 1)[1]
        self.assertRegex(publish, r'(?m)^        type: boolean$')
        self.assertRegex(publish, r'(?m)^        default: false$')
        publication = workflow.split('      - name: Publish private source repository release\n', 1)[1]
        guard = re.search(r'^        if: (.+)$', publication, re.MULTILINE)
        self.assertIsNotNone(guard)
        self.assertEqual(guard.group(1), "github.event_name == 'workflow_dispatch' && inputs.publish == true && github.ref == 'refs/heads/main'")
        self.assertEqual(workflow.count('gh release create '), 1)
        self.assertIn('gh release create ', publication)

    def test_release_notes_disclose_missing_extra_review(self):
        from app_version import VERSION
        notes = (self.root / f'RELEASE-NOTES-{VERSION}.md').read_text(encoding='utf-8')
        self.assertTrue(notes.splitlines()[0].startswith(f'# SDM {VERSION} — '))
        notes_200 = (self.root / 'RELEASE-NOTES-2.0.0.md').read_text(encoding='utf-8')
        self.assertIn('ek Claude incelemesi yapılmadı', notes_200)


class VendorCacheTests(unittest.TestCase):
    def test_actions_restored_zip_is_rehashed_and_needs_no_network(self):
        payload=b'verified restored archive';digest=hashlib.sha256(payload).hexdigest()
        with tempfile.TemporaryDirectory() as folder:
            cache=Path(folder);(cache/'ffmpeg.zip').write_bytes(payload)
            with patch.object(prepare_ci_tools,'CACHE',cache),patch.object(prepare_ci_tools.requests,'get') as get:
                self.assertEqual(prepare_ci_tools.fetch('https://example.invalid/vendor','ffmpeg.zip',digest).read_bytes(),payload)
                get.assert_not_called()

    def test_corrupt_actions_restored_zip_is_not_used_when_source_is_unavailable(self):
        import requests
        with tempfile.TemporaryDirectory() as folder:
            cache=Path(folder);(cache/'ffmpeg.zip').write_bytes(b'corrupt archive')
            digest=hashlib.sha256(b'expected').hexdigest()
            with patch.object(prepare_ci_tools,'CACHE',cache),patch.dict('os.environ',RUNNER_TOOL_CACHE=''),patch.object(prepare_ci_tools.requests,'get',side_effect=requests.HTTPError('503 source unavailable')) as get:
                with self.assertRaises(requests.HTTPError):
                    prepare_ci_tools.fetch('https://example.invalid/vendor','ffmpeg.zip',digest)
                get.assert_called_once()

    def test_verified_runner_cache_survives_a_fresh_checkout_without_network(self):
        payload=b'verified vendor fixture';digest=hashlib.sha256(payload).hexdigest()
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);cache=root/'checkout';cache.mkdir();shared=root/'tool-cache'/'sdm-vendor'/digest/'vendor.zip'
            shared.parent.mkdir(parents=True);shared.write_bytes(payload)
            with patch.object(prepare_ci_tools,'CACHE',cache),patch.dict('os.environ',RUNNER_TOOL_CACHE=str(root/'tool-cache')),patch.object(prepare_ci_tools.requests,'get') as get:
                self.assertEqual(prepare_ci_tools.fetch('https://example.invalid/vendor','vendor.zip',digest).read_bytes(),payload)
                get.assert_not_called()

    def test_bad_runner_cache_is_replaced_only_after_download_hash_passes(self):
        from unittest.mock import Mock
        payload=b'verified vendor fixture';digest=hashlib.sha256(payload).hexdigest()
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);cache=root/'checkout';cache.mkdir();shared=root/'tool-cache'/'sdm-vendor'/digest/'vendor.zip'
            shared.parent.mkdir(parents=True);shared.write_bytes(b'corrupt cache')
            response=Mock();response.iter_content.return_value=[payload]
            with patch.object(prepare_ci_tools,'CACHE',cache),patch.dict('os.environ',RUNNER_TOOL_CACHE=str(root/'tool-cache')),patch.object(prepare_ci_tools.requests,'get',return_value=nullcontext(response)) as get:
                self.assertEqual(prepare_ci_tools.fetch('https://example.invalid/vendor','vendor.zip',digest).read_bytes(),payload)
                get.assert_called_once();response.raise_for_status.assert_called_once()
                self.assertEqual(shared.read_bytes(),payload)

    def test_bad_download_is_not_promoted_to_runner_cache(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);cache=root/'checkout';cache.mkdir();digest=hashlib.sha256(b'expected').hexdigest()
            response=Mock();response.iter_content.return_value=[b'wrong download']
            with patch.object(prepare_ci_tools,'CACHE',cache),patch.dict('os.environ',RUNNER_TOOL_CACHE=str(root/'tool-cache')),patch.object(prepare_ci_tools.requests,'get',return_value=nullcontext(response)):
                with self.assertRaisesRegex(RuntimeError,'SHA-256 mismatch'):prepare_ci_tools.fetch('https://example.invalid/vendor','vendor.zip',digest)
            self.assertFalse((root/'tool-cache'/'sdm-vendor'/digest/'vendor.zip').exists())


class FrozenSourceTests(unittest.TestCase):
    def test_nested_code_matches_across_checkout_paths(self):
        source=b'def outer():\n def inner():\n  return 5\n return inner()\n'
        compare_code('module',compile(source,'different/build/path.py','exec'),source)
    def test_changed_nested_behavior_is_rejected(self):
        source=b'def outer():\n def inner():\n  return 5\n return inner()\n'
        with self.assertRaisesRegex(ValueError,'mismatch'):compare_code('module',compile(source.replace(b'return 5',b'return 6'),'module','exec'),source)
    def test_missing_or_noncode_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'compiled'):normalized(b'not code')

    def test_compiler_preparation_uses_pinned_portable_mode(self):
        with tempfile.TemporaryDirectory() as folder:
            cache=Path(folder);compiler=cache/'inno/ISCC.exe'
            compiler.parent.mkdir();compiler.write_bytes(b'fixture')
            installer=cache/'vendor.exe'
            with patch.object(prepare_ci_tools,'CACHE',cache),patch.object(prepare_ci_tools,'fetch',return_value=installer) as fetch,patch.object(prepare_ci_tools.subprocess,'run') as run:
                self.assertEqual(prepare_ci_tools.prepare_inno(),compiler)
            self.assertEqual(fetch.call_args.args[2],prepare_ci_tools.INNO_SHA256)
            command=run.call_args.args[0]
            for flag in ('/PORTABLE=1','/CURRENTUSER','/NOICONS','/TASKS=','/DIR='+str(compiler.parent)):
                self.assertIn(flag,command)
            self.assertTrue(run.call_args.kwargs['check'])
            compiler.unlink()
            with patch.object(prepare_ci_tools,'CACHE',cache),patch.object(prepare_ci_tools,'fetch',return_value=installer),patch.object(prepare_ci_tools.subprocess,'run'):
                with self.assertRaisesRegex(RuntimeError,'compiler is missing'):prepare_ci_tools.prepare_inno()


class PackagedCredentialTests(unittest.TestCase):
    marker=b'-----BEGIN '+b'PRIVATE KEY-----'

    def qt_vendor_files(self):
        distribution=importlib.metadata.distribution('PySide6_Essentials')
        for name in ('Qt6Network.dll','plugins/tls/qopensslbackend.dll','plugins/tls/qschannelbackend.dll'):
            path=Path(distribution.locate_file('PySide6/'+name))
            yield path,path.read_bytes()

    def test_locked_real_qt_binaries_contain_format_literals_not_private_keys(self):
        for path,content in self.qt_vendor_files():
            with self.subTest(binary=path.name):
                check_package.scan_packaged_credentials(path,content)

    def test_modified_real_qt_binaries_are_rejected_before_literal_exception(self):
        for path,content in self.qt_vendor_files():
            with self.subTest(binary=path.name):
                with self.assertRaisesRegex(ValueError,'vendor binary mismatch'):
                    check_package.scan_packaged_credentials(path,content+b'changed')

    def test_only_exact_vendor_hash_accepts_a_null_terminated_format_literal(self):
        content=b'MZ\0'+self.marker+b'\0format constant'
        expected=hashlib.sha256(content).hexdigest()
        with patch.dict(check_package.PEM_LITERAL_BINARIES,{'ffmpeg.exe':expected}):
            check_package.scan_packaged_credentials(Path('ffmpeg.exe'),content)
            with self.assertRaisesRegex(ValueError,'private key'):
                check_package.scan_packaged_credentials(Path('other.dll'),content)
            with self.assertRaisesRegex(ValueError,'vendor binary mismatch'):
                check_package.scan_packaged_credentials(Path('ffmpeg.exe'),content+b'changed')
        with self.assertRaisesRegex(ValueError,'vendor binary mismatch'):
            check_package.scan_packaged_credentials(Path('ffmpeg.exe'),content)

    def test_key_payload_is_rejected_even_in_an_otherwise_trusted_blob(self):
        for newline in (b'\n',b'\r\n'):
            content=b'MZ\0'+self.marker+newline+b'c3ludGhldGlj'+newline+b'-----END '+b'PRIVATE KEY-----'
            with self.subTest(newline=newline),patch.dict(check_package.PEM_LITERAL_BINARIES,{'ffmpeg.exe':hashlib.sha256(content).hexdigest()}):
                with self.assertRaisesRegex(ValueError,'private key'):
                    check_package.scan_packaged_credentials(Path('ffmpeg.exe'),content)

    def test_other_secret_signatures_are_not_exempted_by_a_vendor_hash(self):
        content=b'MZ\0'+self.marker+b'\0'+b'ghp_'+b'a'*40+b'\0'
        with patch.dict(check_package.PEM_LITERAL_BINARIES,{'ffmpeg.exe':hashlib.sha256(content).hexdigest()}):
            with self.assertRaisesRegex(ValueError,'GitHub token'):
                check_package.scan_packaged_credentials(Path('ffmpeg.exe'),content)

    def test_null_terminated_marker_in_unknown_binary_still_fails(self):
        with self.assertRaisesRegex(ValueError,'private key'):
            check_package.scan_packaged_credentials(Path('application.exe'),b'MZ\0'+self.marker+b'\0')

    def test_public_vendor_identifier_requires_exact_path_and_content(self):
        content=b'client = "'+b'AKIA'+b'A'*16+b'"\n';path=Path('yt_dlp/extractor/shahid.py')
        with patch.dict(check_package.PUBLIC_VENDOR_FILES,{path.as_posix():hashlib.sha256(content).hexdigest()}):
            check_package.scan_packaged_credentials(path,content)
            with self.assertRaisesRegex(ValueError,'AWS access key'):
                check_package.scan_packaged_credentials(Path('shahid.py'),content)
            with self.assertRaisesRegex(ValueError,'vendor source mismatch'):
                check_package.scan_packaged_credentials(path,content+b'changed')

    def test_public_vendor_identifier_does_not_exempt_an_added_token(self):
        content=b'AKIA'+b'A'*16+b'\0'+b'ghp_'+b'b'*40;path=Path('yt_dlp/extractor/shahid.py')
        with patch.dict(check_package.PUBLIC_VENDOR_FILES,{path.as_posix():hashlib.sha256(content).hexdigest()}):
            with self.assertRaisesRegex(ValueError,'GitHub token'):
                check_package.scan_packaged_credentials(path,content)

    def test_public_vendor_file_does_not_exempt_a_private_key_marker(self):
        content=self.marker+b'\0';path=Path('yt_dlp/extractor/shahid.py')
        with patch.dict(check_package.PUBLIC_VENDOR_FILES,{path.as_posix():hashlib.sha256(content).hexdigest()}):
            with self.assertRaisesRegex(ValueError,'private key'):
                check_package.scan_packaged_credentials(path,content)


if __name__=='__main__':unittest.main()
