"""Browser native messaging host: launch SDM and return local pairing token."""
import json
import os
from pathlib import Path
import secrets
import socket
import struct
import subprocess
import sys
import hashlib


def bridge_running(port):
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=0.15):
            return True
    except OSError:
        return False

def extension_status():
    folder=Path(sys.executable).parent.parent/'extension'
    if not folder.is_dir():return {'error':'SDM kurulum klasöründeki eklenti bulunamadı.'}
    files={path.relative_to(folder).as_posix():hashlib.sha256(path.read_bytes()).hexdigest() for path in folder.rglob('*') if path.is_file() and not path.is_symlink()}
    version=json.loads((folder/'manifest.json').read_text(encoding='utf-8'))['version']
    return {'version':version,'files':files}


def main():
    if len(sys.argv) < 2 or sys.argv[1] != 'chrome-extension://eipmgfnkhpeaefhjpbgkccckcacafjkj/':
        return
    header = sys.stdin.buffer.read(4)
    if len(header) != 4:
        return
    length = struct.unpack('<I', header)[0]
    if not 0 < length <= 4096:
        return
    raw = sys.stdin.buffer.read(length)
    request = json.loads(raw)
    if request == {'action': 'browser-bypass'}:
        # A bypass must not launch the download manager or create a pairing token.
        config = Path(os.environ.get('SDM_DATA_DIR', str(Path.home() / '.sdm'))) / 'config.json'
        try:
            key = json.loads(config.read_text(encoding='utf-8')).get('browser_bypass', 'alt')
        except (OSError, ValueError, AttributeError):
            key = 'alt'
        response = {'browser_bypass': key if key in ('alt', 'ctrl', 'shift', 'off') else 'alt'}
    elif request == {'action':'extension-status'}:
        response=extension_status()
    elif request != {'action': 'connect'}:
        response = {'error': 'Unsupported action'}
    else:
        data_dir = Path(os.environ.get('SDM_DATA_DIR', str(Path.home() / '.sdm')))
        data_dir.mkdir(parents=True, exist_ok=True)
        token_path = data_dir / 'browser-token.txt'
        try:
            with token_path.open('x', encoding='ascii') as stream:
                stream.write(secrets.token_hex(32))
        except FileExistsError:
            pass
        port = int(os.environ.get('SDM_BRIDGE_PORT', '49282'))
        token = token_path.read_text(encoding='ascii').strip()
        if bridge_running(port):
            response = {'token': token, 'port': port}
        else:
            app = Path(sys.executable).parent.parent / 'SDM.exe'
            if not app.is_file():
                response = {'error': 'SDM application not found'}
            else:
                process = subprocess.Popen([str(app), '--background'], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 creationflags=subprocess.CREATE_NO_WINDOW)
                response = {'token': token, 'port': port, 'pid': process.pid}
    body = json.dumps(response).encode('utf-8')
    sys.stdout.buffer.write(struct.pack('<I', len(body)) + body)
    sys.stdout.buffer.flush()


if __name__ == '__main__':
    main()
