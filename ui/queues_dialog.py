"""N10 (approved 9 Nov, board YeniKuyruklar.dc.html): named queues. Left: the list (a clock marks a scheduled one) and
"+ Yeni kuyruk"; right: name, how many at once, the queue's own speed limit (E1), its schedule line with Zamanla…
(the N2 window for that queue), delete (its downloads move to Ana kuyruk; Ana kuyruk cannot go). Works on a copy:
`saved` carries (queues, renames {old: new}) only on Kaydet."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
                               QWidget)

from queue_rules import default_queue
from ui import motion, theme
from ui.add_dialog import option_row
from ui.schedule_dialog import summary
from ui.settings_page import segmented
from ui.widgets import icon_pixmap

MAIN = 'Ana kuyruk'
SPEEDS = [(0, 'Sınırsız'), (5, '5'), (2, '2'), (1, '1 MB/sn')]  # MB/s; stored as speed_limit_kbs = MB * 1000


def plan_line(q):
    if not q.get('enabled'):
        return 'Zamanlama yok · elle başlar'
    from ui.page_data import schedule_plan
    return summary(schedule_plan({'queues': [q], 'queue_end_action': 'none'}, q['name']))


class QueuesDialog(QFrame):
    saved = Signal(list, dict)
    schedule = Signal(str)  # open N2 for this (saved) queue

    def __init__(self, queues, counts):
        super().__init__()
        self.setObjectName('doneWin')
        self.setWindowTitle('Kuyruklar')
        self.setFixedSize(760, 540)
        self.queues = [dict(q) for q in queues]
        self.origin = [q['name'] for q in queues]  # index -> name when opened (renames)
        self.counts = counts
        self.sel = 0
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        left = QFrame()
        left.setObjectName('welcomeLeft')
        left.setFixedWidth(240)
        self.list_box = QVBoxLayout(left)
        self.list_box.setContentsMargins(10, 16, 10, 14)
        self.list_box.setSpacing(4)
        cap = QLabel('KUYRUKLAR')
        cap.setProperty('role', 'lbl')
        self.list_box.addWidget(cap)
        self.items = QVBoxLayout()
        self.items.setSpacing(4)
        self.list_box.addLayout(self.items)
        add = QPushButton('+ Yeni kuyruk')
        add.clicked.connect(self.add_queue)
        self.list_box.addWidget(add)
        self.list_box.addStretch(1)
        lay.addWidget(left)
        self.right = QWidget()
        r = QVBoxLayout(self.right)
        r.setContentsMargins(20, 18, 20, 16)
        r.setSpacing(10)
        self.name = QLineEdit()
        self.name.setObjectName('queueName')
        self.name.setAccessibleName('Kuyruk adı')
        self.name.setStyleSheet('font-size: 18px; font-weight: 700;')
        self.name.textEdited.connect(self._rename)
        r.addWidget(self.name)
        step = QHBoxLayout()
        minus, plus = QPushButton('−'), QPushButton('+')
        for b, d in ((minus, -1), (plus, 1)):
            b.setObjectName('smallBtn')
            b.setFixedWidth(34)
            b.clicked.connect(lambda _=False, k=d: self._limit(k))
        self.limit = QLabel()
        self.limit.setFont(theme.mono(13, True))
        self.limit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.limit.setMinimumWidth(40)
        step.addWidget(minus)
        step.addWidget(self.limit)
        step.addWidget(plus)
        box = QWidget()
        box.setLayout(step)
        row = option_row('Aynı anda indirme', 'Bu kuyruktan en çok kaç dosya birlikte iner.', box)
        row.setObjectName('plainRow')
        r.addWidget(row)
        seg, self.speed_buttons = segmented(SPEEDS, self._speed)
        seg.setAccessibleName('Kuyruk hız sınırı')
        row = option_row('Kuyruk hız sınırı', 'Bu kuyruğun toplamı; genel sınır ayrıca geçerli.', seg)
        row.setObjectName('plainRow')
        r.addWidget(row)
        plan = QFrame()
        plan.setObjectName('whyLine')
        pl = QHBoxLayout(plan)
        pl.setContentsMargins(12, 8, 12, 8)
        clock = QLabel()
        clock.setPixmap(icon_pixmap('clock', theme.C['acc_tx'], 16))
        self.plan = QLabel()
        self.plan.setWordWrap(True)
        when = QPushButton('Zamanla…')
        when.setObjectName('smallBtn')
        when.clicked.connect(self._schedule)
        pl.addWidget(clock)
        pl.addWidget(self.plan, 1)
        pl.addWidget(when)
        r.addWidget(plan)
        r.addStretch(1)
        foot = QHBoxLayout()
        self.delete = QPushButton()
        self.delete.setObjectName('ghostBtn')
        self.delete.clicked.connect(self.remove_queue)
        close = QPushButton('Kapat')
        close.setObjectName('ghostBtn')
        close.clicked.connect(self.close)
        save = QPushButton('Kaydet')
        save.setProperty('primary', True)
        save.clicked.connect(self._save)
        foot.addWidget(self.delete)
        foot.addStretch(1)
        foot.addWidget(close)
        foot.addWidget(save)
        r.addLayout(foot)
        lay.addWidget(self.right, 1)
        self.group = QButtonGroup(self)
        self._rebuild()

    # ---- list ----
    def _rebuild(self):
        while self.items.count():
            w = self.items.takeAt(0).widget()
            w.deleteLater()
        for b in self.group.buttons():
            self.group.removeButton(b)
        for i, q in enumerate(self.queues):
            n = self._count(i)
            b = QPushButton(f"{q['name']}{'  ⏱' if q.get('enabled') else ''}    {n}")
            b.setObjectName('secBtn')
            b.setCheckable(True)
            b.setChecked(i == self.sel)
            b.setAccessibleName(f"{q['name']}, {n} indirme" + (', zamanlı' if q.get('enabled') else ''))
            b.clicked.connect(lambda _=False, k=i: self.pick(k))
            self.group.addButton(b)
            self.items.addWidget(b)
        self._show()

    def _count(self, i):
        old = self.origin[i] if i < len(self.origin) else None
        return self.counts.get(old, 0)

    def pick(self, i):
        self.sel = i
        self._rebuild()
        motion.slide_in(self.right)

    def _show(self):
        q = self.queues[self.sel]
        self.name.setText(q['name'])
        self.name.setReadOnly(self.sel == 0)  # Ana kuyruk keeps its name: new downloads land there
        self.limit.setText(str(q['limit']))
        mb = q.get('speed_limit_kbs', 0) // 1000
        for v, b in self.speed_buttons.items():
            b.setChecked(v == mb)
        self.plan.setText(plan_line(q))
        n = self._count(self.sel)
        self.delete.setEnabled(self.sel != 0)
        self.delete.setText('Ana kuyruk silinemez' if self.sel == 0 else
                            f'Sil ({n} indirme Ana kuyruğa geçer)' if n else 'Kuyruğu sil')

    # ---- edits ----
    def _rename(self, text):
        self.queues[self.sel]['name'] = text

    def _limit(self, d):
        q = self.queues[self.sel]
        q['limit'] = max(1, min(10, q['limit'] + d))
        self.limit.setText(str(q['limit']))

    def _speed(self, mb):
        self.queues[self.sel]['speed_limit_kbs'] = mb * 1000

    def add_queue(self):
        names = {q['name'] for q in self.queues}
        n = 1
        while f'Yeni kuyruk {n}' in names:
            n += 1
        self.queues.append(default_queue(f'Yeni kuyruk {n}'))
        self.pick(len(self.queues) - 1)
        self.name.setFocus()
        self.name.selectAll()

    def remove_queue(self):
        if self.sel == 0:
            return
        del self.queues[self.sel]
        if self.sel < len(self.origin):
            moved = self.counts.pop(self.origin[self.sel], 0)
            self.counts[MAIN] = self.counts.get(MAIN, 0) + moved
            del self.origin[self.sel]
        self.pick(0)

    def renames(self):
        return {old: self.queues[i]['name'] for i, old in enumerate(self.origin) if old != self.queues[i]['name']}

    def _save(self):
        self.saved.emit([dict(q) for q in self.queues], self.renames())

    def committed(self):
        """The app took the list: today's names are the new starting point for renames."""
        self.origin = [q['name'] for q in self.queues]
        self._rebuild()

    def _schedule(self):
        self._save()  # the schedule works on the saved queue
        self.schedule.emit(self.queues[self.sel]['name'])

    def open_over(self, parent):
        self.setParent(parent, Qt.WindowType.Dialog)
        g = parent.geometry()
        self.move(g.center().x() - self.width() // 2, g.center().y() - self.height() // 2)
        self.show()
        self.setWindowOpacity(0.0)
        motion.animate(self, 0.0, 1.0, 200, self.setWindowOpacity)
