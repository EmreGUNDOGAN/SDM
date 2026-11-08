"""One global rate limiter shared by direct and video transfers."""
import threading
import time


class TransferLimiter:
    def __init__(self, enabled=lambda: True):
        self.lock = threading.Lock()
        self.enabled = enabled
        self.rate = 0
        self.next_time = time.monotonic()

    def configure(self, kbs):
        self.configure_bps(max(0, int(kbs)) * 1024)

    def configure_bps(self, bytes_per_sec):
        with self.lock:
            self.rate = max(0, int(bytes_per_sec))
            self.next_time = time.monotonic()

    def consume(self, size, stopped=lambda: False):
        if not self.enabled():
            with self.lock:
                self.next_time = time.monotonic()
            return
        with self.lock:
            if not self.rate:
                return
            now = time.monotonic()
            # Accrue up to one 64 KiB block of idle credit. Parent buckets
            # refill while a child waits; nested limits must not add delays.
            self.next_time = max(now-65536/self.rate, self.next_time) + size / self.rate
            deadline = self.next_time
        while not stopped():
            # A return to idle (or disabling a configured limit) releases an
            # already waiting transfer without erasing its configured rate.
            if not self.enabled():
                with self.lock:
                    self.next_time = time.monotonic()
                return
            with self.lock:
                if not self.rate:
                    return
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            time.sleep(min(.1, remaining))


GLOBAL_LIMITER = TransferLimiter()
