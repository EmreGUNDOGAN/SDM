"""#39 budget follow-up: real unconsumed HTTP, reuse latency and unlocked SQLite."""
from contextlib import ExitStack, closing
import gc
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import unittest
import weakref
from unittest.mock import patch

import origin_budget
from budget_http import budget_session


class BudgetLifecycleTests(unittest.TestCase):
    def test_abandoned_response_returns_credit_without_waiting_for_eof(self):
        with tempfile.TemporaryDirectory() as folder:
            budget = origin_budget.OriginBudget(Path(folder)/'limits.db')
            class Handler(BaseHTTPRequestHandler):
                def log_message(self, *_):
                    pass
                def do_GET(self):
                    self.send_response(200)
                    self.send_header('Content-Length', '1000000')
                    self.end_headers()
            server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with patch.object(origin_budget, 'GLOBAL_BUDGET', budget), budget_session(1, lambda:False) as session:
                    response = session.get(f'http://127.0.0.1:{server.server_port}/', stream=True, timeout=2)
                    ref = weakref.ref(response)
                    self.assertEqual(next(iter(budget.states.values()))['inflight'], 1)
                    del response
                    gc.collect()
                    self.assertIsNone(ref())
                    self.assertTrue(all(s['inflight'] == s['charged'] == 0 for s in budget.states.values()))
            finally:
                server.shutdown();server.server_close();thread.join(2)

    def test_learned_connection_close_does_not_delay_next_small_fragment(self):
        with tempfile.TemporaryDirectory() as folder:
            budget = origin_budget.OriginBudget(Path(folder)/'limits.db')
            state = budget._state(origin_budget.origin_key('http://host'), 1)
            state['learned'] = True
            with budget.connection('http://host', 1):
                pass
            started = time.monotonic()
            with budget.connection('http://host', 1):
                self.assertLess(time.monotonic()-started, .2)

    def test_sqlite_load_and_save_do_not_hold_condition_or_overwrite_newer_limit(self):
        with tempfile.TemporaryDirectory() as folder:
            budget = origin_budget.OriginBudget(Path(folder)/'limits.db')
            original = budget._connect
            def connect():
                self.assertFalse(budget.condition._is_owned())
                return original()
            with patch.object(budget, '_connect', side_effect=connect):
                with ExitStack() as leases:
                    first = leases.enter_context(budget.connection('http://host', 4))
                    budget.response(first, 206);budget.progress(first)
                    denied = leases.enter_context(budget.connection('http://host', 4))
                    self.assertTrue(budget.reject(denied))
                state = budget.states[first.origin]
                with budget.save_lock:
                    writer = threading.Thread(target=budget._save, args=(first.origin, state))
                    writer.start()
                    with budget.condition:
                        state['limit'] = 2
                writer.join(2)
                self.assertFalse(writer.is_alive())
                with closing(sqlite3.connect(budget.path)) as db:
                    self.assertEqual(db.execute('SELECT capacity FROM origin_limits').fetchone()[0], 2)
