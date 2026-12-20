"""Extract into a new directory, rejecting traversal, links and device names."""
from pathlib import Path,PureWindowsPath
import shutil
import stat
import subprocess
import os
import re
import tempfile
import threading
import time
import zipfile
from file_tools import tool_path,NO_WINDOW,ensure_space
from utils import get_unique_filepath

def safe_member(root,name):
    name=name.replace('\\','/')
    path=PureWindowsPath(name)
    if path.is_absolute() or path.drive or any(part in ('..','.') or ':' in part for part in name.split('/')):raise ValueError('Arşivde güvenli olmayan dosya yolu var.')
    for part in path.parts:
        if part.rstrip(' .')!=part or part.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*[f'COM{i}' for i in range(1,10)],*[f'LPT{i}' for i in range(1,10)]}:raise ValueError('Arşivde geçersiz dosya adı var.')
    target=(root/Path(name)).resolve()
    if not target.is_relative_to(root.resolve()) or target==root.resolve():raise ValueError('Arşiv yolu hedef dışına çıkıyor.')
    return target

def extract_archive(source,folder=None,stopped=lambda:False):
    source=Path(source).resolve()
    parent=Path(folder).resolve() if folder else source.parent
    destination=get_unique_filepath(parent,source.stem+' · çıkarıldı')
    root=Path(tempfile.mkdtemp(prefix='.sdm-extract-',dir=parent))
    try:
        if source.suffix.lower()=='.zip':
            with zipfile.ZipFile(source) as archive:
                members=archive.infolist()
                if len(members)>100000:raise ValueError('Arşiv çok fazla dosya içeriyor.')
                targets=[safe_member(root,item.filename.rstrip('/')) for item in members]
                if len({str(target).casefold() for target in targets})!=len(targets):raise ValueError('Arşivde çakışan dosya adları var.')
                total=sum(item.file_size for item in members);ensure_space(root/'output',total,1)
                for item,target in zip(members,targets):
                    if stopped():raise InterruptedError('Arşiv çıkarma iptal edildi.')
                    if stat.S_ISLNK(item.external_attr>>16):raise ValueError('Arşiv bağlantıları desteklenmiyor.')
                    if item.flag_bits&1:raise ValueError('Parolalı arşiv; önce parolayla elle açmalısın.')
                    if item.is_dir():target.mkdir(parents=True,exist_ok=True);continue
                    target.parent.mkdir(parents=True,exist_ok=True)
                    with archive.open(item) as inp,target.open('xb') as out:
                        while True:
                            if stopped():raise InterruptedError('Arşiv çıkarma iptal edildi.')
                            data=inp.read(1024*1024)
                            if not data:break
                            out.write(data)
        elif source.suffix.lower() in ('.rar','.7z') or source.name.lower().endswith('.7z.001'):
            executable=tool_path('7z')
            listing=_run_archiver([executable,'l','-slt','-ba','-sccUTF-8','--',str(source)],stopped,90,
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8')
            if listing.returncode:raise ValueError('RAR okunamadı; bozuk veya parolalı olabilir.')
            entries=[]
            for block in listing.stdout.split('\n\n'):
                data=dict(line.split(' = ',1) for line in block.splitlines() if ' = ' in line)
                if 'Path' not in data:continue
                if data.get('Encrypted')=='+' or any('link' in k.lower() for k in data):raise ValueError('Parolalı veya bağlantı içeren RAR desteklenmiyor.')
                entries.append((data,safe_member(root,data['Path'])))
            if not entries or len(entries)>100000:raise ValueError('RAR dosya listesi doğrulanamadı.')
            if len({str(target).casefold() for _,target in entries})!=len(entries):raise ValueError('Arşivde çakışan yollar var.')
            ensure_space(root/'output',sum(int(d.get('Size','0')) for d,_ in entries),1)
            for data,target in entries:
                if data.get('Folder')=='+':target.mkdir(parents=True,exist_ok=True);continue
                target.parent.mkdir(parents=True,exist_ok=True)
                with target.open('xb') as out:
                    result=_run_archiver([executable,'x','-so','-y','-spd','--',str(source),data['Path']],stopped,600,
                        stdout=out,stderr=subprocess.DEVNULL)
                if result.returncode or target.stat().st_size!=int(data.get('Size','0')):raise ValueError('RAR çıkarma tamamlanamadı.')
        else:raise ValueError('Otomatik çıkarma ZIP, RAR ve 7z içindir.')
        if stopped():raise InterruptedError('Arşiv çıkarma iptal edildi.')
        os.rename(root,destination)
        return destination
    except Exception:
        # Only the freshly created, verified destination is removed.
        if root.resolve().parent==parent and root!=parent:shutil.rmtree(root)
        raise


_extract_lock = threading.Lock()
_extracted = {}
_outcomes = {}


def _record_outcome(source, status, path=None, message=''):
    key = str(Path(source).resolve())
    if len(_outcomes) >= 128:
        _outcomes.pop(next(iter(_outcomes)))
    _outcomes[key] = {'status': status, 'path': str(path) if path else '', 'message': message}


def extraction_outcome(source):
    """2.0.10 P: pop latest auto-extract result for `source` (ok + folder, or encrypted notice)."""
    try:
        key = str(Path(source).resolve())
    except OSError:
        return None
    with _extract_lock:
        return _outcomes.pop(key, None)


def _run_archiver(args, stopped, timeout, **options):
    deadline = time.monotonic() + timeout
    with subprocess.Popen(args, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW, **options) as process:
        try:
            while True:
                if stopped():
                    raise InterruptedError('Arşiv çıkarma iptal edildi.')
                try:
                    output, error = process.communicate(timeout=.1)
                    return subprocess.CompletedProcess(args, process.returncode, output, error)
                except subprocess.TimeoutExpired:
                    if time.monotonic() >= deadline:
                        raise TimeoutError('Arşiv işleminin süresi doldu.') from None
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()


def extract_completed(source, settings, stopped=lambda:False):
    """Worker hook. An incomplete volume set waits for another completion."""
    if not settings.get('auto_extract', False):
        return None
    source = Path(source).resolve()
    multipart = re.fullmatch(r'(.+)\.part(\d+)\.rar', source.name, re.IGNORECASE)
    split_7z = re.fullmatch(r'(.+\.7z)\.(\d{3})', source.name, re.IGNORECASE)
    parts = [source]
    if multipart or split_7z:
        match = multipart or split_7z
        pattern = (re.escape(match[1]) + r'\.part(\d+)\.rar' if multipart
                   else re.escape(match[1]) + r'\.(\d{3})')
        numbered = []
        for candidate in source.parent.iterdir():
            item = re.fullmatch(pattern, candidate.name, re.IGNORECASE)
            if item and candidate.is_file():
                numbered.append((int(item[1]), candidate))
        numbered.sort()
        if not numbered or numbered[0][0] != 1:
            return None
        source = numbered[0][1]
        parts = [path for _, path in numbered]
    elif source.suffix.lower()=='.rar' or re.fullmatch(r'.+\.[r-z]\d{2}', source.name, re.IGNORECASE):
        if source.suffix.lower()!='.rar':source = source.with_suffix('.rar')
        if not source.is_file():
            return None
        pattern = re.escape(source.stem) + r'\.[r-z]\d{2}'
        parts = [source] + sorted(path for path in source.parent.iterdir()
                                 if re.fullmatch(pattern, path.name, re.IGNORECASE) and path.is_file())
    elif source.suffix.lower() not in ('.zip', '.rar', '.7z'):
        return None
    with _extract_lock:
        folder = Path(settings.get('extract_dir') or source.parent).resolve()
        identity = (str(folder), tuple((str(path), path.stat().st_size, path.stat().st_mtime_ns) for path in parts))
        previous = _extracted.get(identity)
        if previous is not None and previous.is_dir():
            return previous
        if source.suffix.lower() in ('.rar', '.7z') or split_7z:
            result = _run_archiver([tool_path('7z'),'t','-p-','--',str(source)],stopped,600,
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            if result.returncode:
                try:
                    lst = _run_archiver([tool_path('7z'),'l','-slt','-ba','-p-','--',str(source)],stopped,30,
                        stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8')
                    if 'Encrypted = +' in (lst.stdout or '') or 'Wrong password' in (lst.stderr or ''):
                        _record_outcome(source, 'encrypted', message='Arşiv şifreli, otomatik açılmadı.')
                except Exception:
                    pass
                return None
        try:
            destination = extract_archive(source, settings.get('extract_dir') or None, stopped)
        except ValueError as err:
            if 'Parolalı' in str(err):
                _record_outcome(source, 'encrypted', message='Arşiv şifreli, otomatik açılmadı.')
            raise
        if len(_extracted) >= 128:
            _extracted.pop(next(iter(_extracted)))
        _extracted[identity] = destination
        _record_outcome(source, 'ok', path=destination)
        return destination
