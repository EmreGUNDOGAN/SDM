"""Budget the actual requests transport, including each redirect hop."""
import requests
import threading
import weakref
import time
from requests.adapters import HTTPAdapter
from urllib.parse import urlsplit
import origin_budget


class BudgetRaw:
    def __init__(self, raw, lease, successful, consumer=None):
        self.raw, self.lease, self.successful = raw, lease, successful
        self.consumer = consumer
        # yt-dlp can retain raw after the requests.Response is gone. Cleanup
        # follows the body owner and must not retain that owner itself.
        self._release = weakref.finalize(self, BudgetRaw._close, raw, lease, successful)

    def __getattr__(self, key):
        return getattr(self.raw, key)

    def _received(self, data):
        if data and self.successful:
            if self.consumer:
                self.consumer(len(data))
            self.lease.budget.progress(self.lease)
        if not data or getattr(self.raw, 'length_remaining', None) == 0:
            self.lease.close()
        return data

    def read(self, *args, **kwargs):
        try:
            data = self._received(self.raw.read(*args, **kwargs))
            if (args[0] if args else kwargs.get('amt')) is None:
                # 2.0.9: read() with no size reached EOF; a chunked body (no length) kept its
                # connection slot until garbage collection, and with one slot the next request waited forever
                self.lease.close()
            return data
        except Exception:
            self.close()
            raise

    def stream(self, *args, **kwargs):
        try:
            for data in self.raw.stream(*args, **kwargs):
                yield self._received(data)
        finally:
            self.close()

    def close(self):
        self._release()

    @staticmethod
    def _close(raw, lease, successful):
        abandoned = (not lease.closed and successful
                     and (getattr(raw, 'length_remaining', 0) or 0) > 0)
        try:
            raw.close()
        finally:
            if abandoned:
                # A split/cancel closes a body before EOF. Give the peer a short
                # FIN processing interval before reusing that socket's credit.
                # Complete bodies (including small HLS fragments) never wait.
                time.sleep(.05)
            lease.close()

    def release_conn(self):
        try:
            self.raw.release_conn()
        finally:
            self.lease.close()


def attach_response(response, lease, capacity, authenticated=False, consumer=None):
    lease.budget.response(lease, response.status_code)
    response._sdm_capacity_limited = (capacity and response.status_code in (403, 429, 503)
                                      and not (authenticated and response.status_code == 403)
                                      and lease.budget.reject(lease))
    response.raw = BudgetRaw(response.raw, lease, 200 <= response.status_code < 300, consumer)
    if response.status_code >= 300 or response.status_code == 204:
        # Error/redirect response bodies are never download progress. Closing
        # them also prevents rejected sockets from occupying the learned budget.
        response.close()
    return response


def budget_send(send, request, initial, stopped, reservation, capacity, observer=None, authenticated=False, consumer=None, **kwargs):
    if observer:
        observer('waiting', origin_budget.origin_key(request.url))
    lease = origin_budget.GLOBAL_BUDGET.connection(request.url, initial, stopped, reservation())
    try:
        if observer:
            observer('opened', lease.origin)
            original_close = lease.close
            close_lock = threading.Lock()
            def close():
                with close_lock:
                    if not lease.closed:
                        try:
                            original_close()
                        finally:
                            observer('closed', lease.origin)
            lease.close = close
        return attach_response(send(request, **kwargs), lease, capacity(), authenticated, consumer)
    except (requests.ConnectionError, requests.Timeout):
        if capacity():
            lease.budget.reject(lease)
        lease.close()
        raise
    except Exception:
        lease.close()
        raise


class BudgetAdapter(HTTPAdapter):
    def __init__(self, initial, stopped, reservation, capacity, observer=None, headers_ref=None, consumer=None):
        super().__init__(max_retries=0, pool_connections=32, pool_maxsize=32)
        self.initial, self.stopped = initial, stopped
        self.reservation, self.capacity = reservation, capacity
        self.observer = observer
        self.consumer = consumer
        self.headers_ref = headers_ref
        self.secret_names = {'Cookie', 'Authorization'}
        self.header_lock = threading.Lock()
        from connection_race import install_racing_pools
        install_racing_pools(self.poolmanager, stopped)

    def send(self, request, **kwargs):
        original_send = super().send
        def send(request, **options):
            if self.headers_ref is not None:
                import secret_headers
                reference = self.headers_ref() if callable(self.headers_ref) else self.headers_ref
                # Resolve only after admission: a ref may expire/be revoked
                # while waiting for the origin budget, before any socket opens.
                headers = secret_headers.STORE.get(reference, urlsplit(request.url).hostname)
                # PreparedRequest copies cookies/custom headers on redirects.
                # Strip prior secret names and ignore Session cookie values.
                with self.header_lock:
                    self.secret_names.update(headers)
                    for name in self.secret_names:
                        request.headers.pop(name, None)
                    for item in headers.items():
                        requests.utils.check_header_validity(item)
                    request.headers.update(headers)
            return original_send(request, **options)
        reference = self.headers_ref() if callable(self.headers_ref) else self.headers_ref
        return budget_send(send, request, self.initial, self.stopped,
                            self.reservation, self.capacity, self.observer, bool(reference), self.consumer, **kwargs)


def budget_session(initial, stopped, reservation=lambda: None, capacity=lambda: False, observer=None, headers_ref=None, consumer=None):
    session = requests.Session()
    adapter = BudgetAdapter(initial, stopped, reservation, capacity, observer, headers_ref, consumer)
    session.mount('http://', adapter)
    session.mount('https://', adapter)
    return session


def budget_yt_dlp(ydl, owner=None):
    """Use the installed requests backend; no new yt-dlp process/update design."""
    from yt_dlp.networking._requests import RequestsRH
    initial = owner.connections if owner else 8
    stopped = owner._cancel_flag.is_set if owner else lambda: False
    reservation = lambda: getattr(owner, '_origin_reservation', None)

    class BudgetRequestsRH(RequestsRH):
        def _create_instance(self, *args, **kwargs):
            session = super()._create_instance(*args, **kwargs)
            for adapter in set(session.adapters.values()):
                original = adapter.send
                def send(request, _send=original, **options):
                    return budget_send(_send, request, initial, stopped, reservation,
                                       lambda: bool(getattr(owner, 'downloaded_bytes', 0)),
                                       consumer=getattr(owner, '_consume_limits', None), **options)
                adapter.send = send
            return session

    ydl._request_director = ydl.build_request_director([BudgetRequestsRH])
