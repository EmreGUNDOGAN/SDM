"""Budget the actual requests transport, including each redirect hop."""
import requests
import threading
from requests.adapters import HTTPAdapter
import origin_budget


class BudgetRaw:
    def __init__(self, raw, lease, successful):
        self.raw, self.lease, self.successful = raw, lease, successful

    def __getattr__(self, key):
        return getattr(self.raw, key)

    def _received(self, data):
        if data and self.successful:
            self.lease.budget.progress(self.lease)
        if not data or getattr(self.raw, 'length_remaining', None) == 0:
            self.lease.close()
        return data

    def read(self, *args, **kwargs):
        try:
            return self._received(self.raw.read(*args, **kwargs))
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
        try:
            self.raw.close()
        finally:
            self.lease.close()

    def release_conn(self):
        try:
            self.raw.release_conn()
        finally:
            self.lease.close()


def attach_response(response, lease, capacity):
    lease.budget.response(lease, response.status_code)
    response._sdm_capacity_limited = (capacity and response.status_code in (403, 429, 503)
                                      and lease.budget.reject(lease))
    response.raw = BudgetRaw(response.raw, lease, 200 <= response.status_code < 300)
    if response.status_code >= 300 or response.status_code == 204:
        # Error/redirect response bodies are never download progress. Closing
        # them also prevents rejected sockets from occupying the learned budget.
        response.close()
    return response


def budget_send(send, request, initial, stopped, reservation, capacity, observer=None, **kwargs):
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
        return attach_response(send(request, **kwargs), lease, capacity())
    except (requests.ConnectionError, requests.Timeout):
        if capacity():
            lease.budget.reject(lease)
        lease.close()
        raise
    except Exception:
        lease.close()
        raise


class BudgetAdapter(HTTPAdapter):
    def __init__(self, initial, stopped, reservation, capacity, observer=None):
        super().__init__(max_retries=0, pool_connections=32, pool_maxsize=32)
        self.initial, self.stopped = initial, stopped
        self.reservation, self.capacity = reservation, capacity
        self.observer = observer

    def send(self, request, **kwargs):
        return budget_send(super().send, request, self.initial, self.stopped,
                            self.reservation, self.capacity, self.observer, **kwargs)


def budget_session(initial, stopped, reservation=lambda: None, capacity=lambda: False, observer=None):
    session = requests.Session()
    adapter = BudgetAdapter(initial, stopped, reservation, capacity, observer)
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
                                       lambda: bool(getattr(owner, 'downloaded_bytes', 0)), **options)
                adapter.send = send
            return session

    ydl._request_director = ydl.build_request_director([BudgetRequestsRH])
