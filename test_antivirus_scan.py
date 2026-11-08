"""Scanner commands use fake completed processes/reports; never scan this PC."""
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import antivirus as av

OK='; Processed objects: 1\n; Total OK: 1\n; Total detected: 0\n; Suspicions: 0\n; Total skipped: 0\n; Password protected: 0\n; Corrupted: 0\n; Errors: 0'


class AntivirusScanTests(unittest.TestCase):
    def test_kaspersky_clean_requires_all_counters_not_exit_zero(self):
        self.assertEqual(av.report_result('',0)[0],'unsure')
        self.assertEqual(av.report_result(OK,0)[0],'clean')
        self.assertEqual(av.report_result(OK,1)[0],'unsure')
        self.assertEqual(av.report_result(OK.replace('Total detected: 0','Total detected: 1'),0)[0],'threat')
        self.assertEqual(av.report_result(OK.replace('Total skipped: 0','Total skipped: 1'),0)[0],'unsure')

    def test_defender_target_and_explicit_counts_are_required(self):
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'fixture.bin'
            clean=f'Scanning {target} found 0 threats.\nScan finished.\n'
            self.assertEqual(av.parse_defender_report('Scan finished.\n',0,target)[0],'unsure')
            self.assertEqual(av.parse_defender_report(clean,0,target)[0],'clean')
            self.assertEqual(av.parse_defender_report(clean,1,target)[0],'unsure')
            self.assertEqual(av.parse_defender_report(clean+'error\n',0,target)[0],'unsure')
            self.assertEqual(av.parse_defender_report(clean,0,Path(folder)/'another.bin')[0],'unsure')
            self.assertEqual(av.parse_defender_report(clean.replace('0 threats','1 threats'),2,target)[0],'threat')

    def test_defender_command_and_failures_never_report_clean(self):
        with tempfile.TemporaryDirectory() as folder:
            child=Path(folder)/'child';child.mkdir()
            target=child/'..'/'file with spaces.bin';target.write_bytes(b'fixture')
            with patch.object(av,'find_kaspersky',side_effect=ValueError()),\
                    patch.object(av,'find_defender',return_value=Path(folder)/'MpCmdRun.exe'),\
                    patch.object(av.subprocess,'run') as run:
                run.return_value=SimpleNamespace(stdout=f'Scanning {target} found 0 threats.\nScan finished.\n'.encode(),stderr=b'',returncode=0)
                self.assertEqual(av.scan(target)[0],'clean')
                # scan() canonicalizes aliases/8.3 paths before invoking the AV.
                self.assertEqual(run.call_args.args[0][1:],['-Scan','-ScanType','3','-File',str(target.resolve()),'-DisableRemediation'])
                self.assertTrue(Path(run.call_args.args[0][5]).samefile(target))
                self.assertNotIn('shell',run.call_args.kwargs)
                run.return_value=SimpleNamespace(stdout=b'',stderr=b'',returncode=0)
                self.assertEqual(av.scan(target)[0],'unsure')
                run.side_effect=subprocess.TimeoutExpired('synthetic-private-data',1)
                result=av.scan(target)
                self.assertEqual(result[0],'unsure');self.assertNotIn('synthetic-private-data',result[1])
            with patch.object(av,'find_kaspersky',side_effect=ValueError()),\
                    patch.object(av,'find_defender',side_effect=ValueError()):
                self.assertEqual(av.scan(target)[0],'unsure')
            self.assertEqual(av.scan(Path(folder)/'missing.bin')[0],'unsure')

    def test_kaspersky_report_path_is_private_and_legacy_interface_remains(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);target=root/'fixture.bin';target.write_bytes(b'fixture')
            def run(args,**kwargs):
                Path(args[-1].removeprefix('/RA:')).write_text(OK,encoding='utf-8')
                return SimpleNamespace(returncode=0)
            with patch.object(av,'ensure_config_dir',return_value=root),\
                    patch.object(av,'find_kaspersky',return_value=root/'avp.com'),\
                    patch.object(av.subprocess,'run',side_effect=run):
                self.assertEqual(av.scan(target)[0],'clean')
                message,report=av.scan_file(target)
                self.assertIn('tehdit bulunmadı',message)
                self.assertTrue(report.is_relative_to(root))
