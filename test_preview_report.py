"""Qt preview gates reject missing, stale, blank and corrupted captures."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from PIL import Image
from tools.report_dialog_previews import REQUIRED, sources, write_record, validate_qt, validate_browser


class PreviewReportTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        (self.root/'ui').mkdir()
        (self.root/'ui'/'fixture.py').write_text('VALUE=1')
        self.output=self.root/'captures';self.output.mkdir()
        image=Image.new('RGB',(160,120))
        image.putdata([(x%256,(x//160)%256,(x*3)%256) for x in range(160*120)])
        for name in REQUIRED:image.save(self.output/name)
        write_record(self.output,sources(self.root),self.root)

    def test_all_required_qt_captures_match_sources_and_png_hashes(self):
        rows=validate_qt(self.output,self.root)
        self.assertEqual({r[0] for r in rows},set(REQUIRED))
        self.assertEqual(len(rows),26)

    def test_missing_capture_is_rejected(self):
        (self.output/REQUIRED[0]).unlink()
        with self.assertRaises(OSError):validate_qt(self.output,self.root)

    def test_replaced_png_is_rejected_even_when_it_still_opens(self):
        image=Image.open(self.output/REQUIRED[0]);image.load()
        image.putpixel((0,0),(255,255,255));image.save(self.output/REQUIRED[0])
        with self.assertRaises(ValueError):validate_qt(self.output,self.root)

    def test_changed_source_is_rejected(self):
        (self.root/'ui'/'fixture.py').write_text('VALUE=2')
        with self.assertRaises(ValueError):validate_qt(self.output,self.root)

    def test_blank_and_corrupt_images_fail_after_rehashing(self):
        Image.new('RGB',(160,120),'black').save(self.output/REQUIRED[0])
        write_record(self.output,sources(self.root),self.root)
        with self.assertRaises(ValueError):validate_qt(self.output,self.root)
        (self.output/REQUIRED[0]).write_bytes(b'not a PNG')
        write_record(self.output,sources(self.root),self.root)
        with self.assertRaises(OSError):validate_qt(self.output,self.root)

    def test_browser_palette_and_minimum_size_gate_remains(self):
        image=Image.new('RGB',(800,500),(95,195,149));image.putpixel((2,2),(106,168,255))
        for kind in ('video','audio'):image.save(self.output/f'phase3-extension-{kind}.png')
        self.assertEqual(len(validate_browser(self.output)),2)
        Image.new('RGB',(800,500),'black').save(self.output/'phase3-extension-video.png')
        with self.assertRaises(ValueError):validate_browser(self.output)

    def test_qt_callback_exception_produces_nonzero_process_exit(self):
        script=self.root/'test_callback.py'
        script.write_text('from PySide6.QtCore import QCoreApplication,QTimer\n'
                          'app=QCoreApplication([])\n'
                          'QTimer.singleShot(0,lambda:1/0)\n'
                          'app.exec()\n')
        runner=Path(__file__).parent/'tools'/'qt_test_entry.py'
        child=subprocess.run([sys.executable,str(runner),str(script)],capture_output=True,timeout=10)
        self.assertNotEqual(child.returncode,0)
        self.assertIn(b'Qt test failed inside an event callback',child.stderr)


if __name__=='__main__':unittest.main()
