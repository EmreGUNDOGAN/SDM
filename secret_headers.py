"""A13: secret request headers (the browser's Cookie for one download), in memory only.

Callers keep an opaque ref; the values never reach disk, the database, logs or events.
Headers are given back only for the host the browser sent them to.
"""
import secrets
import threading
import time

TTL = 24 * 3600  # forgotten after a day even if the task never ends
LIMIT = 256


class SecretHeaders:
    def __init__(self):
        self._lock = threading.Lock()
        self._items = {}

    def put(self, host, headers):
        ref = secrets.token_hex(16)
        with self._lock:
            now = time.monotonic()
            self._items = {k: v for k, v in self._items.items() if now - v[0] < TTL}
            if len(self._items) >= LIMIT:
                del self._items[min(self._items, key=lambda k: self._items[k][0])]
            self._items[ref] = (now, host.lower(), dict(headers))
        return ref

    def get(self, ref, host):
        """Headers for this host, or {} for another host (redirect), an unknown or expired ref."""
        with self._lock:
            item = self._items.get(ref)
        if not item or time.monotonic() - item[0] >= TTL or (host or '').lower() != item[1]:
            return {}
        return dict(item[2])

    def drop(self, ref):
        with self._lock:
            self._items.pop(ref, None)

    def __repr__(self):
        with self._lock:
            return f'<SecretHeaders {len(self._items)} refs>'


STORE = SecretHeaders()
