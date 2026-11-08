"""Never run a real shutdown/sleep/lock; fake executor proves the 60 s gate."""
from types import SimpleNamespace
import subprocess
import threading
import time
import unittest
from unittest.mock import patch

import queue_actions as q
import user_activity
from transfer_control import TransferLimiter


class QueueActionTests(unittest.TestCase):
    def test_sixty_seconds_cancel_and_single_shot_all_actions(self):
        now, calls = [10.], []
        countdown=q.Countdown(lambda action:calls.append(action) or (True,'accepted'),lambda:now[0])
        for action in ('shutdown','sleep','lock'):
            countdown.arm(action)
            self.assertEqual(countdown.remaining(),60)
            now[0]+=59.9
            self.assertIsNone(countdown.tick())
            now[0]+=.1
            self.assertEqual(countdown.tick(),(True,'accepted'))
            self.assertIsNone(countdown.tick())
        self.assertEqual(calls,['shutdown','sleep','lock'])
        countdown.arm('shutdown');countdown.cancel();now[0]+=100
        self.assertIsNone(countdown.tick())
        countdown.arm('none');now[0]+=100
        self.assertIsNone(countdown.remaining())
        self.assertIsNone(countdown.tick())
        with self.assertRaises(ValueError):countdown.arm('reboot')

    def test_native_calls_are_only_requested_action_without_shell(self):
        lock = SimpleNamespace(LockWorkStation=lambda:1)
        with patch.object(q,'IS_WINDOWS',True),patch.object(q.ctypes,'WinDLL',return_value=lock,create=True),\
                patch.object(q,'_sleep') as sleep,patch.object(q.subprocess,'run') as run:
            run.return_value=SimpleNamespace(returncode=0)
            self.assertTrue(q.execute_action('shutdown')[0])
            self.assertEqual(run.call_args.args[0][-3:],['/s','/t','0'])
            self.assertNotIn('shell',run.call_args.kwargs)
            self.assertFalse(run.call_args.kwargs['creationflags'] & getattr(subprocess,'CREATE_NEW_CONSOLE',0))
            self.assertTrue(q.execute_action('sleep')[0]);sleep.assert_called_once()
            # Function object accepts the ctypes restype declaration.
            self.assertTrue(q.execute_action('lock')[0])
            self.assertFalse(q.execute_action('reboot')[0])

    def test_native_errors_are_safe_static_results(self):
        with patch.object(q,'IS_WINDOWS',True),patch.object(q,'_sleep',side_effect=OSError('synthetic-private-data')):
            result=q.execute_action('sleep')
        self.assertFalse(result[0]);self.assertNotIn('synthetic-private-data',result[1])

    def test_last_input_tick_wrap_and_unknown_input(self):
        def get_last(pointer):
            pointer._obj.dwTime=0xfffffff0
            return 1
        user=SimpleNamespace(GetLastInputInfo=get_last)
        kernel=SimpleNamespace(GetTickCount=lambda:100)
        with patch.object(user_activity,'IS_WINDOWS',True),patch.object(user_activity.ctypes,'WinDLL',
                side_effect=[user,kernel,user,kernel],create=True):
            self.assertAlmostEqual(user_activity.idle_seconds(),.116)
            user.GetLastInputInfo=lambda pointer:0
            self.assertIsNone(user_activity.idle_seconds())

    def test_idle_releases_waiter_and_return_to_active_throttles_again(self):
        active=[True]
        limiter=TransferLimiter(lambda:active[0]);limiter.configure_bps(512*1024)
        done=threading.Event()
        thread=threading.Thread(target=lambda:(limiter.consume(512*1024),done.set()),daemon=True)
        thread.start();time.sleep(.03)
        self.assertFalse(done.is_set())
        active[0]=False
        self.assertTrue(done.wait(.3))
        thread.join(1)
        self.assertEqual(limiter.rate,512*1024)
        active[0]=True
        start=time.monotonic();limiter.consume(128*1024)
        self.assertGreaterEqual(time.monotonic()-start,.1)
