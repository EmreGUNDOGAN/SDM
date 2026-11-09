"""Run native UI checks sequentially in separate disposable, synthetic profiles."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parent.parent
DEFAULT=tuple(p.name for p in sorted(ROOT.glob('test_ui_qt_*.py'))) + (
    'test_source_desktop.py','test_media_startup_live.py','test_section_live.py','test_update_handoff_live.py')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scripts',nargs='*',default=list(DEFAULT))
    args=parser.parse_args();(ROOT/'build').mkdir(exist_ok=True)
    full = args.scripts == list(DEFAULT)
    sys.path.insert(0,str(ROOT))
    from tools.report_dialog_previews import sources,write_record,validate_qt
    fingerprint=sources()
    if full:
        for name in __import__('tools.report_dialog_previews',fromlist=['REQUIRED']).REQUIRED:
            path=ROOT/'build'/name
            if path.is_file():path.unlink()  # generated previews only; reject stale prior-run images.
    for name in args.scripts:
        script=ROOT/name
        if script.parent!=ROOT or not script.name.startswith('test_') or script.suffix!='.py':
            raise ValueError('Only root-level Python test scripts are allowed')
        with tempfile.TemporaryDirectory(prefix='sdm-ui-',dir=ROOT/'build') as folder:
            data=Path(folder);downloads=data/'downloads';downloads.mkdir()
            (data/'config.json').write_text(json.dumps(dict(
                download_dir=str(downloads),clipboard_monitoring=False,
                notifications_enabled=False,update_check_on_start=False,mini_hud=False,
                duplicate_warning=False,welcome_done=True)),encoding='utf-8')
            env=dict(os.environ,SDM_DATA_DIR=str(data),PYTHONIOENCODING='utf-8')
            print(f'Running {name} in a disposable profile',flush=True)
            subprocess.run([sys.executable,str(ROOT/'tools/qt_test_entry.py'),str(script)],cwd=ROOT,env=env,check=True,timeout=150)
            if name=='test_ui_qt_main.py':
                subprocess.run([sys.executable,str(ROOT/'tools/qt_test_entry.py'),str(script),'light'],cwd=ROOT,env=env,check=True,timeout=150)
    if full:
        write_record(ROOT/'build',fingerprint)
        validate_qt(ROOT/'build')
    return 0


if __name__=='__main__':raise SystemExit(main())
