"""Verified vendor tools; select yt-dlp once, before video modules are imported.

Only official HTTPS releases are fetched. A manual check stages the next start's
library; it never reloads classes belonging to an active download.
"""
from __future__ import annotations

import ast
from functools import lru_cache
import hashlib
import importlib
from importlib import metadata
from importlib.machinery import PathFinder
import io
import json
import logging
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit
import zipfile

import requests

logger = logging.getLogger('SDM.MediaRuntime')
BUNDLED_DENO_VERSION = '2.9.7'  # prepare_ci_tools.py's SHA-pinned bundle
DENO_ASSET = 'deno-x86_64-pc-windows-msvc.zip'
_PACKAGES = ('yt_dlp', 'yt_dlp_ejs')
_lock = threading.RLock()
_update_lock = threading.Lock()
_worker_lock = threading.Lock()
_update_thread = None
_deno_selected = False
_active_deno = None
_active_deno_record = None
_active_version = None
_active_source = 'bundled'
_active_archive = None


class ToolUpdateError(RuntimeError):
    """Safe, URL/credential-free failure code for the settings UI."""


@lru_cache(maxsize=4)
def _hash_deno(path, size, mtime_ns):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _deno_digest(path):
    stat = path.stat()
    if stat.st_size > 256 * 1024**2:
        raise OSError('Invalid Deno size')
    return _hash_deno(str(path.resolve()), stat.st_size, stat.st_mtime_ns)


def _version(tag, tool):
    pattern = r'\d{4}\.\d{2}\.\d{2}(?:\.\d+)?' if tool == 'ytdlp' else r'v\d+\.\d+\.\d+'
    if not isinstance(tag, str) or not re.fullmatch(pattern, tag):
        raise ToolUpdateError('invalid-version')
    return tuple(map(int, tag.lstrip('v').split('.')))


def _bundled_version():
    try:
        return metadata.version('yt-dlp')
    except metadata.PackageNotFoundError:
        return '0'


def _atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.' + path.name, suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def _checksum(data, asset, powershell=False):
    text = data.decode('utf-8-sig')
    # Deno's Windows checksum is PowerShell Get-FileHash output, not GNU.
    if powershell and re.search(r'^Algorithm\s*:\s*SHA256\s*$', text, re.M | re.I):
        hashes = re.findall(r'^Hash\s*:\s*([0-9a-f]{64})\s*$', text, re.M | re.I)
    else:
        hashes = [m[1] for m in re.finditer(r'^([0-9a-fA-F]{64})[ \t]+\*?([^\r\n]+)\r?$', text, re.M)
                  if m[2] == asset]
    if len(hashes) != 1:
        raise ToolUpdateError('invalid-checksum')
    return hashes[0].lower()


def _archive_version(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        if (len(entries) > 10000 or sum(e.file_size for e in entries) > 128 * 1024**2
                or any(e.filename != '__main__.py' and not e.filename.startswith(('yt_dlp/', 'yt_dlp_ejs/'))
                       for e in entries)):
            raise ToolUpdateError('invalid-package')
        if any('..' in e.filename.split('/') or '\\' in e.filename for e in entries):
            raise ToolUpdateError('invalid-package')
        for required in ('yt_dlp/__init__.py', 'yt_dlp_ejs/__init__.py', 'yt_dlp_ejs/yt/solver/core.min.js'):
            archive.getinfo(required)
        tree = ast.parse(archive.read('yt_dlp/version.py'))
        values = [ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                  and any(isinstance(t, ast.Name) and t.id == '__version__' for t in n.targets)]
        if len(values) != 1:
            raise ToolUpdateError('invalid-package')
        _version(values[0], 'ytdlp')
        return values[0]


class _ArchiveFinder:
    """Beat PyInstaller's bundled finder, only for the two verified packages."""
    def __init__(self, archive):
        self.archive = str(archive)

    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] not in _PACKAGES:
            return None
        spec = PathFinder.find_spec(fullname, [self.archive] if path is None else path)
        if spec is None:
            # Never mix missing updated modules with an older frozen package.
            raise ModuleNotFoundError(fullname)
        return spec


class MediaTools:
    def __init__(self, folder=None):
        if folder is None:
            from utils import CONFIG_DIR
            folder = CONFIG_DIR / 'tools' / 'media'
        self.folder = Path(folder)
        self.state = self._read_state()

    def _read_state(self):
        try:
            state = json.loads((self.folder / 'state.json').read_text('utf-8'))
            return state if isinstance(state, dict) else {}
        except (OSError, ValueError):
            return {}

    def _path(self, tool, tag):
        _version(tag, tool)
        return self.folder / tool / tag / ('yt-dlp' if tool == 'ytdlp' else 'deno.exe')

    def verified(self, tool):
        try:
            record = self.state[tool]
            path = self._path(tool, record['tag'])
            digest = record['sha256']
            if not isinstance(digest, str) or not re.fullmatch('[0-9a-f]{64}', digest):
                return None
            limit = 64 if tool == 'ytdlp' else 256
            if path.stat().st_size > limit * 1024**2:
                return None
            if tool == 'deno':
                actual = _deno_digest(path)
            else:
                with path.open('rb') as stream:
                    actual = hashlib.file_digest(stream, 'sha256').hexdigest()
            if actual != digest:
                return None
            if tool == 'ytdlp' and _archive_version(path.read_bytes()) != record['tag']:
                return None
            return path
        except (OSError, KeyError, TypeError, ValueError, SyntaxError, zipfile.BadZipFile, RuntimeError, EOFError):
            return None

    def _get(self, session, url, limit):
        parsed = urlsplit(url)
        if (parsed.scheme != 'https' or parsed.username or parsed.password or parsed.port not in (None, 443)
                or parsed.hostname not in {'api.github.com', 'github.com', 'release-assets.githubusercontent.com',
                                           'objects.githubusercontent.com'}):
            raise ToolUpdateError('invalid-source')
        start = time.monotonic()
        for _ in range(5):
            session.cookies.clear()
            accept = 'application/vnd.github+json' if urlsplit(url).hostname == 'api.github.com' else 'application/octet-stream'
            with session.get(url, stream=True, timeout=(3, 8), allow_redirects=False,
                             headers={'User-Agent': 'SDM-media-tools', 'Accept': accept}) as response:
                if response.status_code in (301, 302, 303, 307, 308):
                    url = response.headers.get('Location', '')
                    dest = urlsplit(url)
                    if (dest.scheme != 'https' or dest.username or dest.password
                            or dest.port not in (None, 443) or dest.hostname not in {
                                'release-assets.githubusercontent.com', 'objects.githubusercontent.com'}):
                        raise ToolUpdateError('invalid-source')
                    continue
                response.raise_for_status()
                data = bytearray()
                for chunk in response.iter_content(256 * 1024):
                    data.extend(chunk)
                    if len(data) > limit or time.monotonic() - start > 60:
                        raise ToolUpdateError('download-limit')
                return bytes(data)
        raise ToolUpdateError('invalid-source')

    def _update(self, session, tool):
        repo = 'yt-dlp/yt-dlp' if tool == 'ytdlp' else 'denoland/deno'
        release = json.loads(self._get(session, f'https://api.github.com/repos/{repo}/releases/latest', 1024**2))
        tag = release['tag_name']
        version = _version(tag, tool)
        if release.get('draft') or release.get('prerelease'):
            raise ToolUpdateError('invalid-release')
        current = self.verified(tool)
        bundled = _bundled_version() if tool == 'ytdlp' else 'v' + BUNDLED_DENO_VERSION
        minimum = tuple(map(int, bundled.lstrip('v').split('.')))
        if current:
            minimum = max(minimum, _version(self.state[tool]['tag'], tool))
        # A bundled Deno can remain in place; if absent install the same version.
        if version < minimum or (version == minimum and (current or tool == 'ytdlp' or bundled_deno())):
            return 'current'
        asset = 'yt-dlp' if tool == 'ytdlp' else DENO_ASSET
        checksum = 'SHA2-256SUMS' if tool == 'ytdlp' else asset + '.sha256sum'
        names = [a.get('name') for a in release.get('assets', [])]
        if names.count(asset) != 1 or names.count(checksum) != 1:
            raise ToolUpdateError('missing-asset')
        base = f'https://github.com/{repo}/releases/download/{tag}/'
        expected = _checksum(self._get(session, base + checksum, 1024**2), asset, tool == 'deno')
        data = self._get(session, base + asset, (64 if tool == 'ytdlp' else 128) * 1024**2)
        if hashlib.sha256(data).hexdigest() != expected:
            raise ToolUpdateError('sha256-mismatch')
        if tool == 'ytdlp':
            if _archive_version(data) != tag:
                raise ToolUpdateError('version-mismatch')
        else:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                entries = [e for e in archive.infolist() if e.filename == 'deno.exe']
                if len(entries) != 1 or entries[0].file_size > 256 * 1024**2:
                    raise ToolUpdateError('invalid-package')
                data = archive.read(entries[0])  # no extractall / archive paths
            if not data.startswith(b'MZ'):
                raise ToolUpdateError('invalid-package')
        path = self._path(tool, tag)
        digest = hashlib.sha256(data).hexdigest()
        if current == path:
            # Release tags are immutable from SDM's point of view.
            raise ToolUpdateError('release-changed')
        _atomic(path, data)
        self.state[tool] = {'tag': tag, 'sha256': digest}
        if current:
            self.state[tool]['previous_tag'] = current.parent.name
        return 'updated'

    def _prune(self, tool):
        """Keep selected + previous; in-use/locked files are never removed."""
        if self.verified(tool) is None:
            return
        parent = self.folder / tool
        selected = self.state[tool]['tag']
        previous = self.state[tool].get('previous_tag')
        if previous is not None:
            try:
                _version(previous, tool)
            except ToolUpdateError:
                previous = None
        try:
            root = parent.resolve()
            candidates = []
            for directory in parent.iterdir():
                try:
                    version = _version(directory.name, tool)
                except ToolUpdateError:
                    continue
                if (directory.is_dir() and not directory.is_symlink() and not directory.is_junction()
                        and directory.resolve().parent == root):
                    candidates.append((version, directory))
            if previous is None:
                older = [d for v, d in sorted(candidates) if v < _version(selected, tool)]
                previous = older[-1].name if older else None
            keep = {selected, previous}
            in_use = {str(Path(p).resolve()) for p in (_active_archive, _active_deno) if p}
            for _, directory in candidates:
                if directory.name in keep:
                    continue
                target = directory / ('yt-dlp' if tool == 'ytdlp' else 'deno.exe')
                if str(target.resolve()) in in_use or target.is_symlink():
                    continue
                try:
                    # Only our known file, then its empty folder. No recursive
                    # deletion and no traversal of links or unrelated contents.
                    target.unlink(missing_ok=True)
                    directory.rmdir()
                except OSError:
                    pass  # Windows may still hold the old executable/archive.
        except OSError:
            pass

    def check(self, force=False):
        """Blocking worker API: stage tools for next restart, never hot reload."""
        with _update_lock:
            # Another settings worker may have committed after construction.
            self.state = self._read_state()
            checked = self.state.get('checked_at', 0)
            if not force and isinstance(checked, (int, float)) and 0 <= time.time() - checked < 86400:
                return {}
            result = {}
            with requests.Session() as session:
                session.trust_env = False  # no .netrc, proxy credentials or browser cookies
                for tool in ('ytdlp', 'deno'):
                    try:
                        result[tool] = self._update(session, tool)
                    except ToolUpdateError as error:
                        result[tool] = str(error)
                    except requests.RequestException:
                        result[tool] = 'network-unavailable'
                    except (ValueError, KeyError, TypeError, SyntaxError, zipfile.BadZipFile, RuntimeError, EOFError):
                        result[tool] = 'invalid-package'
                    except OSError:
                        result[tool] = 'storage-error'
            self.state['checked_at'] = time.time()
            try:
                _atomic(self.folder / 'state.json', json.dumps(self.state, sort_keys=True).encode())
            except OSError:
                result['state'] = 'storage-error'
            else:
                for tool in ('ytdlp', 'deno'):
                    if result[tool] in ('updated', 'current'):
                        self._prune(tool)
            for tool, outcome in result.items():
                logger.info('Media tool check: %s %s', tool, outcome)
            return result

    def activate(self):
        global _active_version, _active_source, _active_archive
        with _lock:
            if any(name in sys.modules for name in _PACKAGES):
                return  # Already bound classes must never be hot-swapped.
            path = self.verified('ytdlp')
            if path and _version(self.state['ytdlp']['tag'], 'ytdlp') > tuple(map(int, _bundled_version().split('.'))):
                finder = _ArchiveFinder(path)
                sys.meta_path.insert(0, finder)
                sys.path.insert(0, str(path))
                try:
                    importlib.invalidate_caches()
                    importlib.import_module('yt_dlp')
                    _active_archive = str(path)
                    _active_source = 'updated'
                except Exception:
                    sys.meta_path.remove(finder)
                    sys.path.remove(str(path))
                    for name in list(sys.modules):
                        if name.split('.')[0] in _PACKAGES:
                            del sys.modules[name]
                    logger.warning('Updated yt-dlp could not load; using bundled library')
            module = importlib.import_module('yt_dlp.version')
            _active_version = module.__version__


def bundled_deno():
    path = Path(getattr(sys, '_MEIPASS', Path(__file__).parent)) / 'tools' / 'deno.exe'
    return path if path.is_file() else None


def deno_path():
    if _deno_selected:
        if _active_deno:
            try:
                if _deno_digest(Path(_active_deno)) == _active_deno_record['sha256']:
                    return Path(_active_deno)
            except OSError:
                pass
        return bundled_deno()
    tools = MediaTools()
    path = tools.verified('deno')
    if path and _version(tools.state['deno']['tag'], 'deno') >= _version('v' + BUNDLED_DENO_VERSION, 'deno'):
        return path
    return bundled_deno()


def activate():
    """Startup only: select cached/bundled tools, without network access."""
    global _deno_selected, _active_deno, _active_deno_record
    with _lock:
        tools = MediaTools()
        if not _deno_selected:
            path = deno_path()
            if path and path != bundled_deno():
                _active_deno = str(path)
                _active_deno_record = dict(tools.state['deno'])
            _deno_selected = True
        tools.activate()


def start_update_check():
    """Schedule after window creation. Duplicate calls share a running worker."""
    global _update_thread
    with _worker_lock:
        if _update_thread is None or not _update_thread.is_alive():
            _update_thread = threading.Thread(target=lambda: MediaTools().check(),
                                              name='SDM-MediaUpdate', daemon=True)
            _update_thread.start()
        return _update_thread


def check_updates():
    """Settings worker: force check, then tell UI whether restart is required."""
    result = MediaTools().check(force=True)
    return {'result': result, **runtime_status()}


def runtime_status():
    """Plain values for Claude's settings UI; no Tkinter/PySide dependency."""
    tools = MediaTools()
    cached = tools.verified('ytdlp')
    loaded = sys.modules.get('yt_dlp.version')
    active = _active_version or getattr(loaded, '__version__', _bundled_version())
    deno = deno_path()
    available_deno = tools.verified('deno')
    active_deno_version = (_active_deno_record['tag'].lstrip('v') if deno and str(deno) == _active_deno
                           else BUNDLED_DENO_VERSION if deno else None)
    deno_restart = bool(_deno_selected and available_deno and available_deno != deno
                        and _version(tools.state['deno']['tag'], 'deno') >
                        tuple(map(int, (active_deno_version or '0').split('.'))))
    return {'bundled_version': _bundled_version(), 'active_version': active,
            'source': _active_source,
            'available_version': tools.state['ytdlp']['tag'] if cached else None,
            'restart_required': deno_restart or bool(cached and str(cached) != _active_archive
                                     and _version(tools.state['ytdlp']['tag'], 'ytdlp') > tuple(map(int, active.split('.')))),
            'deno_available': deno is not None,
            'deno_active_version': active_deno_version,
            'deno_available_version': tools.state['deno']['tag'].lstrip('v') if available_deno else None}
