"""F1b · N7: the end-of-queue card appears only when a busy queue really ends with the action set, counts down on a
fake clock, runs the (fake) action once, cancel and a new download stop it, a refused action is told."""
import os
import tempfile
import unittest
from unittest.mock import MagicMock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-ui-queue-end-'))
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from queue_actions import Countdown  # noqa: E402
from ui import theme  # noqa: E402
from ui.queue_end import QueueEndLink  # noqa: E402


class QueueEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        theme.use('dark')

    def setUp(self):
        self.now = 0.0
        self.ran = []
        self.countdown = Countdown(lambda action: self.ran.append(action) or (True, 'ok'), lambda: self.now)
        self.link = MagicMock(items=[])
        self.shell = MagicMock()
        self.settings = {'queue_end_action': 'shutdown'}
        self.window = QWidget()
        self.end = QueueEndLink(self.window, self.link, self.settings, self.shell, self.countdown)
        self.end.timer.stop()  # the test drives the ticks

    def states(self, *states):
        self.link.items = [dict(id=i, state=s) for i,s in enumerate(states)]
        self.end._tick()

    def test_counts_down_and_runs_once(self):
        self.states('done')
        self.assertIsNone(self.end.card)  # nothing was running: no queue ended now
        self.states('down', 'wait')
        self.states('done', 'done')
        card = self.end.card
        self.assertIsNotNone(card)
        self.assertEqual(card.now_btn.text(), 'Şimdi kapat')
        self.now = 50
        self.end._tick()
        self.assertEqual(int(card.ring.left), 10)
        self.now = 61
        self.end._tick()
        self.assertEqual(self.ran, ['shutdown'])
        self.assertIsNone(self.end.card)
        self.end._tick()
        self.assertEqual(self.ran, ['shutdown'])

    def test_cancel_new_download_and_none(self):
        self.states('down')
        self.states('done')
        self.end.card.cancel_btn.click()
        self.now = 99
        self.end._tick()
        self.assertEqual(self.ran, [])
        self.states('down')
        self.states('done')
        self.states('wait')  # a new download arrived: the action no longer applies
        self.assertIsNone(self.end.card)
        self.settings['queue_end_action'] = 'none'
        self.states('done')
        self.assertIsNone(self.end.card)

    def test_old_finished_file_does_not_arm_action_after_cancel_or_error(self):
        for ending in ('paused','err','cancelled'):
            with self.subTest(ending=ending):
                self.states('done','down')
                self.states('done',ending)
                self.assertIsNone(self.end.card)
                self.assertIsNone(self.countdown.remaining())
                self.assertEqual(self.ran,[])

    def test_completion_earlier_in_same_busy_cycle_counts_once(self):
        self.states('down','down','done')
        self.states('done','down','done')
        self.assertIsNone(self.end.card)
        self.states('done','done','done')
        self.assertIsNotNone(self.end.card)
        self.now=61;self.end._tick()
        self.assertEqual(self.ran,['shutdown'])

    def test_now_and_refused(self):
        self.settings['queue_end_action'] = 'lock'
        self.countdown.execute = lambda action: (False, 'Kuyruk bitiş eylemi uygulanamadı; Windows izinlerini kontrol edin.')
        self.states('down')
        self.states('done')
        self.end.card.now_btn.click()
        self.assertIsNone(self.end.card)
        self.shell._say.assert_called_once()
        self.assertIn('uygulanamadı', self.shell._say.call_args[0][1])


if __name__ == '__main__':
    unittest.main()
