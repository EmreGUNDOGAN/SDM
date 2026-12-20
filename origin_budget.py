"""Shared, persistent connection budgets keyed by actual HTTP origin.

Reservations let the existing yt-dlp call choose a fragment worker count without
double charging its HTTP/Range workers. All network connections still take a slot.
"""
from collections import Counter
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
import sqlite3
import threading
import time
from urllib.parse import urlsplit


class BudgetCancelled(Exception):
    pass


def origin_key(url):
    parsed = urlsplit(url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        raise ValueError('HTTP(S) kökeni gerekli')
    return (parsed.scheme, parsed.hostname.encode('idna').decode().lower(),
            parsed.port or (443 if parsed.scheme == 'https' else 80))


class OriginBudget:
    def __init__(self, path=None, clock=time.time):
        self.path = Path(path) if path is not None else None
        self.clock = clock
        self.condition = threading.Condition()
        self.states = {}
        self.load_lock = threading.RLock()
        self.save_lock = threading.Lock()

    def _connect(self):
        if self.path is None:
            from utils import ensure_config_dir
            self.path = ensure_config_dir() / 'origin-limits.db'
        conn = sqlite3.connect(self.path)
        conn.execute('CREATE TABLE IF NOT EXISTS origin_limits '
                     '(scheme TEXT, host TEXT, port INTEGER, capacity INTEGER, checked REAL, '
                     'PRIMARY KEY(scheme,host,port))')
        return conn

    def _state(self, origin, initial):
        with self.condition:
            state = self.states.get(origin)
            if state is not None:
                if not state['learned']:
                    state['limit'] = max(state['limit'], max(1, min(32, initial)))
                return state
        with self.load_lock:
            with self.condition:
                state = self.states.get(origin)
            if state is None:
                conn = self._connect()
                try:
                    row = conn.execute('SELECT capacity,checked FROM origin_limits '
                                       'WHERE scheme=? AND host=? AND port=?', origin).fetchone()
                finally:
                    conn.close()
                loaded = dict(limit=max(1, min(32, row[0] if row else initial)),
                    checked=row[1] if row else self.clock(), learned=bool(row), charged=0,
                    inflight=0, responding=set(), progressed=False, probing=False, ready_at=0.)
                with self.condition:
                    state = self.states.setdefault(origin, loaded)
        with self.condition:
            if not state['learned']:
                state['limit'] = max(state['limit'], max(1, min(32, initial)))
        return state

    def _save(self, origin, state):
        # Serialized persistence snapshots the latest state only after acquiring
        # its own lock: an older delayed writer cannot overwrite a newer limit.
        with self.save_lock:
            with self.condition:
                values = (*origin, state['limit'], state['checked'])
            conn = self._connect()
            try:
                conn.execute('INSERT OR REPLACE INTO origin_limits VALUES (?,?,?,?,?)', values)
                conn.commit()
            finally:
                conn.close()

    def reserve(self, url, requested=1, initial=8, stopped=lambda: False):
        origin = origin_key(url)
        state = self._state(origin, initial)
        with self.condition:
            while True:
                if stopped():
                    raise BudgetCancelled('Bağlantı izni bekleme iptal edildi')
                trial = (state['learned'] and state['limit'] < 32 and not state['probing']
                         and self.clock() - state['checked'] >= 86400)
                available = state['limit'] + int(trial) - state['charged']
                if available > 0 and time.monotonic() >= state['ready_at']:
                    count = min(max(1, requested), available)
                    probe = state['charged'] + count > state['limit']
                    state['charged'] += count
                    if probe:
                        state['probing'] = True
                        state['checked'] = self.clock()
                    reservation = Reservation(self, origin, count, probe)
                    break
                self.condition.wait(.1)
        if probe:
            try:
                self._save(origin, state)
            except BaseException:
                reservation.close()
                raise
        return reservation

    @contextmanager
    def reserve_streams(self, urls, initial=8, stopped=lambda: False):
        """Reserve every external input at once, without partial grants or probes.

        FFmpeg cannot lower its input count after launch. Charging all origins
        atomically also prevents opposite multi-origin jobs holding each other's
        remaining credits. These are reserved inputs, not observed HTTP sockets.
        """
        counts = Counter(origin_key(url) for url in urls)
        reservations = []
        states = {origin: self._state(origin, max(initial, count))
                  for origin, count in counts.items()}
        with self.condition:
            while True:
                if stopped():
                    raise BudgetCancelled('Bağlantı izni bekleme iptal edildi')
                now = time.monotonic()
                if all(state['limit'] - state['charged'] >= counts[origin]
                       and now >= state['ready_at'] for origin, state in states.items()):
                    for origin, count in counts.items():
                        states[origin]['charged'] += count
                        reservations.append(Reservation(self, origin, count, False))
                    break
                self.condition.wait(.1)
        try:
            yield
        finally:
            for reservation in reservations:
                reservation.close()

    def connection(self, url, initial=8, stopped=lambda: False, reservation=None):
        origin = origin_key(url)
        if reservation is not None and reservation.origin != origin:
            # Do not hold idle credits for A while waiting for B: two redirected
            # downloads must not deadlock with each other's reservations.
            reservation.close()
        if reservation is None or reservation.closed or reservation.origin != origin:
            reservation = self.reserve(url, initial=initial, stopped=stopped)
            automatic = True
        else:
            automatic = False
        try:
            with self.condition:
                state = self.states[origin]
                while True:
                    if stopped():
                        raise BudgetCancelled('Bağlantı izni bekleme iptal edildi')
                    if reservation.closed:
                        break
                    limit = state['limit'] + int(state['probing'])
                    if (reservation.used < reservation.count and state['inflight'] < limit
                            and time.monotonic() >= state['ready_at']):
                        probe = reservation.probe and state['inflight'] >= state['limit']
                        reservation.used += 1
                        state['inflight'] += 1
                        return Connection(reservation, probe)
                    self.condition.wait(.1)
            return self.connection(url, initial, stopped)
        finally:
            if automatic:
                reservation.close()

    def response(self, lease, status):
        with self.condition:
            if 200 <= status < 300:
                self.states[lease.origin]['responding'].add(lease)

    def progress(self, lease):
        save = False
        with self.condition:
            state = self.states[lease.origin]
            state['progressed'] = True
            if lease.probe:
                state['limit'] = min(32, state['limit'] + 1)
                state['probing'] = False
                lease.reservation.probe = False
                lease.probe = False
                save = True
                self.condition.notify_all()
        if save:
            self._save(lease.origin, state)

    def reject(self, lease):
        with self.condition:
            state = self.states[lease.origin]
            responding = state['responding'] - {lease}
            if not state['progressed']:
                return False
            # 2.0.9: short HLS fragments finish before the next one is refused, so often nothing is
            # mid-body at a 429; halve then (8, 4, 2, 1) instead of never learning the origin's limit
            state['limit'] = min(state['limit'], len(responding)) if responding else max(1, state['limit'] // 2)
            state['learned'] = True
            state['checked'] = self.clock()
            state['probing'] = False
            lease.reservation.probe = False
            state["ready_at"] = time.monotonic() + .5
            self.condition.notify_all()
        self._save(lease.origin, state)
        return True


class Reservation(AbstractContextManager):
    def __init__(self, budget, origin, count, probe):
        self.budget, self.origin, self.count = budget, origin, count
        self.probe, self.used, self.closed = probe, 0, False

    def close(self):
        with self.budget.condition:
            if self.closed:
                return
            self.closed = True
            state = self.budget.states[self.origin]
            state['charged'] -= self.count - self.used
            if self.probe:
                state['probing'] = False
            self.budget.condition.notify_all()

    def __exit__(self, *args):
        self.close()


class Connection(AbstractContextManager):
    def __init__(self, reservation, probe):
        self.reservation = reservation
        self.budget, self.origin = reservation.budget, reservation.origin
        self.probe, self.closed = probe, False

    def close(self):
        with self.budget.condition:
            if self.closed:
                return
            self.closed = True
            state = self.budget.states[self.origin]
            state['responding'].discard(self)
            state['inflight'] -= 1
            self.reservation.used -= 1
            if self.reservation.closed:
                state['charged'] -= 1
            self.budget.condition.notify_all()

    def __exit__(self, *args):
        self.close()


GLOBAL_BUDGET = OriginBudget()
