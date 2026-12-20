"""Shared persisted capture preferences; site matching includes subdomains."""
import time
from urllib.parse import urlsplit
from pathlib import PurePosixPath


BYPASS_KEYS = ('alt', 'ctrl', 'shift', 'off')


def normalize_domain(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('Geçerli bir site adı girin.')
    value = value.strip().lower()
    if '://' not in value:
        value = 'https://' + value
    parsed = urlsplit(value)
    host = (parsed.hostname or '').strip('.').removeprefix('*.')
    if (parsed.scheme not in ('http', 'https') or not host or any(ch.isspace() for ch in host)
            or any(ch in host for ch in ('*', ',', ';', '\\')) or parsed.username is not None or parsed.password is not None):
        raise ValueError('Geçerli bir site adı girin: canva.com')
    return host.encode('idna').decode('ascii')


def excluded(url, settings):
    host = (urlsplit(url or '').hostname or '').lower().strip('.').encode('idna').decode('ascii')
    return any(host == domain or host.endswith('.' + domain)
               for domain in settings.get('excluded_sites', ['canva.com']))


def capture_enabled(settings, now=None):
    now = time.time() if now is None else now
    until = settings.get('capture_paused_until', 0)
    return bool(settings.get('browser_capture', True)) and until != -1 and now >= until


def should_capture(url, source_url, settings, filename=''):
    if not capture_enabled(settings) or excluded(url, settings) or excluded(source_url, settings):
        return False
    allowed = settings.get('capture_extensions', [])
    extension = PurePosixPath(filename or urlsplit(url).path).suffix.lower().lstrip('.')
    if any(extension == value.lower().lstrip('.') for value in settings.get('excluded_extensions', [])):
        return False
    return not allowed or any(extension == value.lower().lstrip('.') for value in allowed)
