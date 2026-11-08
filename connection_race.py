"""A7 staggered nonblocking TCP attempts; TLS/hostname validation stays urllib3's."""
import errno
import selectors
import socket
import threading
import time

from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.exceptions import ConnectTimeoutError, NameResolutionError, NewConnectionError

_cache = {}
_lock = threading.Lock()


def race_addresses(addresses, timeout, stopped=lambda: False, source_address=None, socket_options=None):
    """Return the first connected socket; always close every losing candidate."""
    started = time.monotonic()
    deadline = started + (timeout if isinstance(timeout, (int, float)) else socket.getdefaulttimeout() or 20)
    pending, winner = {}, None
    candidates = iter(addresses)
    exhausted = False
    next_at = started
    last = None
    with selectors.DefaultSelector() as selector:
        try:
            while not exhausted or pending:
                if stopped():
                    raise OSError('Bağlantı iptal edildi')
                now = time.monotonic()
                if now >= deadline:
                    raise socket.timeout('Bağlantı süresi doldu')
                if not exhausted and now >= next_at:
                    candidate = next(candidates, None)
                    if candidate is None:
                        exhausted = True
                    else:
                        family, socktype, proto, _, address = candidate
                        sock = socket.socket(family, socktype, proto)
                        try:
                            for option in socket_options or ():
                                sock.setsockopt(*option)
                            if source_address:
                                sock.bind(source_address)
                            sock.setblocking(False)
                            error = sock.connect_ex(address)
                            if error == 0:
                                winner = sock
                                break
                            if error not in (errno.EINPROGRESS, errno.EWOULDBLOCK, errno.EALREADY, 10035, 10036, 10037):
                                raise OSError(error, 'Bağlantı kurulamadı')
                            selector.register(sock, selectors.EVENT_WRITE)
                            pending[sock] = candidate
                        except OSError as error:
                            last = error
                            sock.close()
                        next_at = now + (.25 if pending else 0)
                wait = min(.05, deadline-time.monotonic())
                if not exhausted:
                    wait = min(wait, max(0, next_at-time.monotonic()))
                for key, _ in selector.select(max(0, wait)):
                    sock = key.fileobj
                    selector.unregister(sock)
                    pending.pop(sock)
                    error = sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
                    if not error:
                        winner = sock
                        break
                    last = OSError(error, 'Bağlantı kurulamadı')
                    sock.close()
                    if not pending:
                        next_at = time.monotonic()
                if winner is not None:
                    break
            if winner is None:
                raise last or OSError('Kullanılabilir adres yok')
            winner.setblocking(True)
            winner.settimeout(timeout if isinstance(timeout, (int, float)) else None)
            return winner
        finally:
            for sock in pending:
                if sock is not winner:
                    sock.close()


def install_racing_pools(manager, stopped):
    class RacingConnection:
        def _new_conn(self):
            try:
                addresses = socket.getaddrinfo(self._dns_host, self.port, 0, socket.SOCK_STREAM)
                # Interleave address families instead of trying every IPv6 first.
                families = {}
                for item in addresses:
                    if item not in families.setdefault(item[0], []):
                        families[item[0]].append(item)
                addresses = []
                while any(families.values()):
                    for values in families.values():
                        if values:
                            addresses.append(values.pop(0))
                key = (self._dns_host, self.port)
                with _lock:
                    preferred = _cache.get(key)
                if preferred and preferred[0] > time.monotonic():
                    addresses.sort(key=lambda item: item[4] != preferred[1])
                sock = race_addresses(addresses, self.timeout, stopped, self.source_address, self.socket_options)
                with _lock:
                    if len(_cache) >= 256:
                        _cache.pop(next(iter(_cache)))
                    _cache[key] = (time.monotonic()+60, sock.getpeername())
                return sock
            except socket.gaierror as error:
                raise NameResolutionError(self.host, self, error) from None
            except socket.timeout:
                raise ConnectTimeoutError(self, 'Bağlantı süresi doldu') from None
            except OSError:
                raise NewConnectionError(self, 'Bağlantı kurulamadı') from None

    class HTTP(RacingConnection, HTTPConnection):
        pass
    class HTTPS(RacingConnection, HTTPSConnection):
        pass
    class HTTPPool(HTTPConnectionPool):
        ConnectionCls = HTTP
    class HTTPSPool(HTTPSConnectionPool):
        ConnectionCls = HTTPS
    # Manager-local copy: no urllib3 global monkey patch or TLS/auth change.
    manager.pool_classes_by_scheme = dict(manager.pool_classes_by_scheme, http=HTTPPool, https=HTTPSPool)
