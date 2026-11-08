"""Explicit local antivirus scans; unknown/error outcomes are never clean."""
import os
from pathlib import Path
import re
import subprocess
import uuid
from file_tools import NO_WINDOW
from utils import ensure_config_dir

def find_kaspersky():
    for base in (os.environ.get('ProgramFiles(x86)','C:/Program Files (x86)'),os.environ.get('ProgramFiles','C:/Program Files')):
        root=Path(base)/'Kaspersky Lab'
        if root.is_dir():
            for folder in sorted(root.iterdir(),reverse=True):
                if 'vpn' in folder.name.lower() or 'password' in folder.name.lower():continue
                candidate=folder/'avp.com'
                if candidate.is_file():return candidate
    raise ValueError('Kaspersky bulunamadı. Desteklenen Kaspersky Windows uygulamasını kurmalısın.')

def report_result(text,code):
    fields={name:int(value) for name,value in re.findall(r';\s*(Processed objects|Total OK|Total detected|Suspicions|Total skipped|Password protected|Corrupted|Errors):\s*(\d+)',text)}
    if fields.get('Total detected',0) or fields.get('Suspicions',0):return 'threat','Tehdit veya şüpheli nesne bulundu. Kaspersky uygulamasındaki raporu incele.'
    required={'Processed objects','Total OK','Total detected','Suspicions','Total skipped','Password protected','Corrupted','Errors'}
    if code!=0 or not required.issubset(fields) or not fields.get('Processed objects') or fields.get('Total OK',0)!=fields['Processed objects'] or any(fields.get(k,0) for k in ('Total skipped','Password protected','Corrupted','Errors')):
        return 'unsure','Tarama sonucu tam doğrulanamadı. Kaspersky raporunu incele; dosya temiz olarak işaretlenmedi.'
    return 'clean','Taranan nesnelerde tehdit bulunmadı. Arşiv içeriğinin taranması Kaspersky ayarlarına bağlıdır.'


def parse_report(text,code):
    return report_result(text,code)[1]

def _kaspersky_scan(path, scanner):
    path=Path(path).resolve()
    if not path.is_file():raise ValueError('Dosya bulunamadı; taşınmış veya silinmiş olabilir.')
    folder=ensure_config_dir()/'scan-reports';folder.mkdir(exist_ok=True)
    report=folder/f'{uuid.uuid4().hex}.txt'
    result=subprocess.run([str(scanner),'SCAN',str(path),'/i0','/fa','/iChecker=off','/iSwift=off',f'/RA:{report}'],capture_output=True,timeout=3600,creationflags=NO_WINDOW)
    if not report.is_file():raise ValueError('Kaspersky taraması başlatılamadı. Kaspersky izinlerini ve uygulama durumunu kontrol et.')
    raw=report.read_bytes()
    text=raw.decode('utf-16') if raw.startswith((b'\xff\xfe',b'\xfe\xff')) else raw.decode('utf-8-sig',errors='replace')
    return report_result(text,result.returncode),report


def scan_file(path):
    """Legacy result/report-path interface retained for the existing UI."""
    result, report = _kaspersky_scan(path, find_kaspersky())
    return result[1], report


def find_defender():
    platform = Path(os.environ.get('ProgramData','C:/ProgramData'))/'Microsoft'/'Windows Defender'/'Platform'
    if platform.is_dir():
        versions = sorted(platform.iterdir(), key=lambda p:tuple(int(v) for v in re.findall(r'\d+',p.name)),reverse=True)
        for folder in versions:
            candidate = folder/'MpCmdRun.exe'
            if candidate.is_file():
                return candidate
    candidate = Path(os.environ.get('ProgramFiles','C:/Program Files'))/'Windows Defender'/'MpCmdRun.exe'
    if candidate.is_file():
        return candidate
    raise ValueError('Windows Defender tarayıcısı bulunamadı.')


def parse_defender_report(text, code, path):
    """Require completion AND an explicit, target-bound threat count.

    Different/unrecognized localized output is unsure. Return code zero alone
    can also mean remediation succeeded, so it is not positive clean evidence.
    """
    expected = os.path.normcase(str(Path(path).resolve()))
    counts = []
    for target, count in re.findall(r'^Scanning (.+) found (\d+) threats?\.\s*$',text,re.M|re.I):
        if os.path.normcase(str(Path(target.strip('"')).resolve())) == expected:
            counts.append(int(count))
    if any(counts):
        return 'threat','Windows Defender tehdit bildirdi; Windows Güvenliği raporunu inceleyin.'
    finished = re.search(r'^Scan finished\.\s*$',text,re.M|re.I)
    incomplete = re.search(r'\b(error|failed|cancelled|canceled|skipped)\b',text,re.I)
    if code == 0 and finished and counts and not incomplete:
        return 'clean','Windows Defender bu dosyanın taramasında tehdit bildirmedi.'
    return 'unsure','Windows Defender sonucu tam doğrulanamadı; dosya temiz olarak işaretlenmedi.'


def scan(path):
    """Blocking worker function for Qt: (clean|threat|unsure, short safe text)."""
    try:
        path = Path(path).resolve()
        if not path.is_file():
            return 'unsure','Dosya bulunamadı; tarama yapılamadı.'
        try:
            scanner = find_kaspersky()
        except ValueError:
            scanner = find_defender()
            result = subprocess.run([str(scanner),'-Scan','-ScanType','3','-File',str(path),'-DisableRemediation'],
                                    capture_output=True,timeout=3600,creationflags=NO_WINDOW)
            raw = result.stdout
            text = raw.decode('utf-16') if raw.startswith((b'\xff\xfe',b'\xfe\xff')) else raw.decode('utf-8-sig',errors='replace')
            # A successful-looking stdout must not hide an error on stderr.
            if result.stderr:
                text += '\nerror'
            return parse_defender_report(text,result.returncode,path)
        return _kaspersky_scan(path,scanner)[0]
    except (OSError,ValueError,subprocess.SubprocessError):
        return 'unsure','Tarama tamamlanamadı veya tarayıcı bulunamadı; dosya temiz olarak işaretlenmedi.'
