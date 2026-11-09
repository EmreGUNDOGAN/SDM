"""Real ZIP and optional installed 7-Zip multipart RAR extraction."""
import binascii
from concurrent.futures import ThreadPoolExecutor
import hashlib
from pathlib import Path
import tempfile
import unittest
import zipfile

from archive_tools import extract_archive, extract_completed
from file_tools import tool_path


class ArchiveCompletionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_zip_atomic_publication_cancellation_and_concurrent_idempotence(self):
        source = self.root / 'fixture.zip'
        with zipfile.ZipFile(source, 'w') as archive:
            archive.writestr('nested/file.bin', b'fixture bytes')
        self.assertIsNone(extract_completed(source, {'auto_extract': False}))
        with self.assertRaises(InterruptedError):
            extract_archive(source, stopped=lambda: True)
        self.assertEqual(sorted(path.name for path in self.root.iterdir()), ['fixture.zip'])
        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(extract_completed, source, {'auto_extract': True}) for _ in range(2)]
            destinations = [future.result() for future in futures]
        self.assertEqual(destinations[0], destinations[1])
        self.assertEqual((destinations[0] / 'nested/file.bin').read_bytes(), b'fixture bytes')
        other = extract_completed(source, {'auto_extract': True, 'extract_dir': str(self.root / 'other')})
        self.assertNotEqual(other, destinations[0])
        self.assertTrue(source.is_file())

    def test_zip_slip_and_symlink_are_rejected_without_partial_output(self):
        for member in ('../escaped.bin', '/absolute.bin', 'C:/absolute.bin', 'CON', 'dir/../../escape'):
            source = self.root / 'bad.zip'
            with zipfile.ZipFile(source, 'w') as archive:
                archive.writestr(member, b'fixture')
            with self.assertRaises(ValueError):
                extract_archive(source)
            self.assertEqual(sorted(path.name for path in self.root.iterdir()), ['bad.zip'])
        with zipfile.ZipFile(source, 'w') as archive:
            member = zipfile.ZipInfo('link')
            member.external_attr = 0o120777 << 16
            archive.writestr(member, '../escape')
        with self.assertRaises(ValueError):
            extract_archive(source)
        self.assertEqual(sorted(path.name for path in self.root.iterdir()), ['bad.zip'])

    def test_real_multipart_rar_waits_for_last_volume_and_matches_fixed_sha(self):
        try:
            tool_path('7z')
        except ValueError:
            self.skipTest('Installed 7-Zip is required for the RAR acceptance case')
        fixtures = Path(__file__).parent / 'tests/fixtures/rar'
        parts = []
        for source in sorted(fixtures.glob('*.uu')):
            lines = source.read_bytes().splitlines()
            start = next(i for i, line in enumerate(lines) if line.startswith(b'begin '))
            data = []
            for line in lines[start + 1:]:
                if line == b'end':
                    break
                if line:
                    data.append(binascii.a2b_uu(line))
            parts.append((self.root / source.name.removesuffix('.uu'), b''.join(data)))
        self.assertEqual(len(parts), 3)
        for path, data in parts[:-1]:
            path.write_bytes(data)
        settings = {'auto_extract': True}
        self.assertIsNone(extract_completed(parts[0][0], settings))
        self.assertEqual(len(list(self.root.iterdir())), 2)
        parts[-1][0].write_bytes(parts[-1][1])
        destination = extract_completed(parts[-1][0], settings)
        payload = destination / 'LibarchiveAddingTest.html'
        self.assertEqual(payload.stat().st_size, 20111)
        self.assertEqual(hashlib.sha256(payload.read_bytes()).hexdigest(),
                         'ee16390e87152d7dec632ae2b37566da6135966e46b5166e6f40a1c827fa61ad')
        self.assertEqual(extract_completed(parts[0][0], settings), destination)
        self.assertTrue(all(path.is_file() for path, _ in parts))


if __name__ == '__main__':
    unittest.main()
