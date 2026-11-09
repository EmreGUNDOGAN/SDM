"""Qt window/source fingerprints and unchanged real browser PNG acceptance."""
import hashlib
import json
import os
from pathlib import Path
from PIL import Image

ROOT=Path(__file__).resolve().parent.parent
REQUIRED=tuple('qt-'+name+'.png' for name in (
 'main-dark','main-light','settings-light','add-dark','detail-dark','stats-dark',
 'music-dark','scan-dark','done-dark','hud-dark','hud-bright','update-dark',
 'tray-dark','states-dark','brand-dark','history-dark','welcome-1-dark',
 'welcome-2-dark','welcome-5-dark','n1-queue-dark','n1-menu-dark','n1-hash-dark',
 'n2-schedule-dark','n3-tools-dark','sound-dark','torrent-dark'))

def sources(root=ROOT):
    paths=list((root/'ui').glob('*.py'))+list(root.glob('test_ui_qt_*.py'))
    for folder in ('assets/brand','assets/fonts'):
        paths.extend(p for p in (root/folder).rglob('*') if p.is_file())
    return {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(paths)}

def write_record(directory,expected_sources,root=ROOT):
    if sources(root)!=expected_sources:
        raise ValueError('Qt sources changed during preview capture')
    record=dict(version=1,sources=expected_sources,previews={
        name:hashlib.sha256((directory/name).read_bytes()).hexdigest() for name in REQUIRED})
    (directory/'qt-preview-record.json').write_text(json.dumps(record,indent=2),encoding='utf-8')

def validate_qt(directory,root=ROOT):
    record=json.loads((directory/'qt-preview-record.json').read_text(encoding='utf-8'))
    if record.get('version')!=1 or record.get('sources')!=sources(root):
        raise ValueError('Stale Qt preview sources')
    rows=[]
    for name in REQUIRED:
        path=directory/name;payload=path.read_bytes();digest=hashlib.sha256(payload).hexdigest()
        if record.get('previews',{}).get(name)!=digest:
            raise ValueError('Stale Qt preview PNG: '+name)
        with Image.open(path) as image:
            image.load();width,height=image.size
            if image.format!='PNG' or width<120 or height<100 or image.convert('RGB').getcolors(64) is not None:
                raise ValueError('Invalid/blank Qt preview: '+name)
        rows.append((name,width,height,digest))
    return rows

def validate_browser(directory):
    rows=[]
    for kind in ('video','audio'):
        path=directory/f'phase3-extension-{kind}.png';payload=path.read_bytes()
        with Image.open(path) as image:
            image.load();image=image.convert('RGB');width,height=image.size
            found={color for _,color in image.getcolors(width*height)}
            if width<800 or height<500 or not {(95,195,149),(106,168,255)}<=found:
                raise ValueError('Wrong browser preview: '+path.name)
        rows.append((path.name,width,height,hashlib.sha256(payload).hexdigest()))
    return rows

def main():
    rows=validate_qt(ROOT/'build')+validate_browser(ROOT/'build')
    lines=['## Qt and browser previews: source / PNG SHA-256 verified','',
           '| Preview | Size | SHA-256 |','|---|---|---|']
    lines.extend(f'| {name} | {w}x{h} | `{digest}` |' for name,w,h,digest in rows)
    report='\n'.join(lines)+'\n';print(report)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a',encoding='utf-8') as stream:stream.write(report)

if __name__=='__main__':main()
