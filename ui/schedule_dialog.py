"""N2 · Kuyruk zamanlama (approved 8 Nov, board YeniZamanla.dc.html): on/off switch, start / optional stop time,
weekday pills or one date ("Yalnız bir kez", user decision 9 Nov), quick picks, after-queue action, and a live
Turkish summary. `saved` carries the plan as a dict."""
from datetime import date, timedelta

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
                               QWidget)

from ui import motion, theme
from ui.add_dialog import option_row
from ui.settings_page import Switch, segmented
from ui.widgets import icon_pixmap

DAYS = ['Pzt', 'Sal', 'Çar', 'Per', 'Cum', 'Cmt', 'Paz']
LONG = ['Pazartesi', 'Salı', 'Çarşamba', 'Perşembe', 'Cuma', 'Cumartesi', 'Pazar']
AFTER = [('none', 'Hiçbir şey'), ('sleep', 'Uyut'), ('off', 'Kapat'), ('lock', 'Kilitle')]
QUICK = [('Bu gece 01:00', dict(start='01:00', stop='07:00')), ('Yarın 09:00', dict(start='09:00', stop='')),
         ('Her gece', dict(start='01:00', stop='07:00', days=[1] * 7))]
REPEAT = [('week', 'Her hafta'), ('once', 'Yalnız bir kez')]
MONTHS = ['Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki', 'Kas', 'Ara']


def date_choices(today, count=7):
    """(ISO date, pill text) for today and the next days: 'Bugün', 'Yarın', then '12 Kas Per'."""
    out = []
    for n in range(count):
        d = today + timedelta(days=n)
        out.append((d.isoformat(), 'Bugün' if n == 0 else 'Yarın' if n == 1 else
                    f'{d.day} {MONTHS[d.month - 1]} {DAYS[d.weekday()]}'))
    return out


def summary(plan) -> str:
    if plan['on'] and plan.get('rep') == 'once':
        label = dict(date_choices(date.today())).get(plan['date'], plan['date'])
        return f"Yalnız bir kez · {label} {plan['start']}" + ('–' + plan['stop'] if plan['stop'] else '')
    if not plan['on']:
        return 'Zamanlama kapalı'
    days = plan['days']
    picked = [d for d, on in zip(DAYS, days) if on]
    when = ('Her gün' if len(picked) == 7 else 'Hafta içi' if days == [1, 1, 1, 1, 1, 0, 0]
            else ', '.join(picked) or 'Gün seçilmedi')
    first = next((LONG[i] for i, on in enumerate(days) if on), '—')
    span = plan['start'] + ('–' + plan['stop'] if plan['stop'] else '')
    return f"{when} {span} · ilk başlama: {first} {plan['start']}"


class ScheduleDialog(QFrame):
    saved = Signal(dict)

    def __init__(self, queue_name='Ana kuyruk', files=0, plan=None):
        super().__init__()
        self.setObjectName('doneWin')
        self.setWindowTitle('Kuyruğu zamanla')
        self.setFixedWidth(560)
        self.plan = dict(on=True, start='01:00', stop='07:00', days=[1, 1, 1, 1, 1, 0, 0], after='none', rep='week',
                         date=(date.today() + timedelta(days=1)).isoformat())
        self.plan.update(plan or {})
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 14)
        lay.setSpacing(14)
        head = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(icon_pixmap('clock', theme.C['acc'], 20))
        title = QLabel('Kuyruğu zamanla')
        title.setStyleSheet('font-size: 16px; font-weight: 700;')
        chip = QLabel(f'{queue_name} · {files} dosya')
        chip.setStyleSheet(f"color: {theme.C['tx3']}; border: 1px solid {theme.C['tx3']}; border-radius: 10px;"
                           ' padding: 1px 8px; font-size: 10.5px; font-weight: 700;')
        head.addWidget(icon)
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(chip)
        lay.addLayout(head)
        self.on_sw = Switch()
        self.on_sw.setChecked(self.plan['on'])
        self.on_sw.setAccessibleName('Zamanlama açık')
        self.on_sw.toggled.connect(lambda v: self._set(on=v))
        row = option_row('Zamanlama açık', 'Kapalıyken kuyruk elle başlar.', self.on_sw)
        row.setObjectName('plainRow')
        lay.addWidget(row)
        times = QHBoxLayout()
        times.setSpacing(12)
        self.start = self._time('Başlat', 'start', times)
        self.stop = self._time('Durdur (isteğe bağlı)', 'stop', times)
        lay.addLayout(times)
        lay.addWidget(self._lbl('Tekrar'))
        seg, self.rep_buttons = segmented(REPEAT, self._rep)
        seg.setAccessibleName('Tekrar')
        self.rep_buttons[self.plan['rep']].setChecked(True)
        lay.addWidget(seg, 0, Qt.AlignmentFlag.AlignLeft)
        self.week_box = QWidget()
        wb = QVBoxLayout(self.week_box)
        wb.setContentsMargins(0, 0, 0, 0)
        wb.addWidget(self._lbl('Günler'))
        days = QHBoxLayout()
        days.setSpacing(6)
        self.day_buttons = []
        for i, d in enumerate(DAYS):
            b = QPushButton(d)
            b.setObjectName('dayPill')
            b.setCheckable(True)
            b.setChecked(bool(self.plan['days'][i]))
            b.toggled.connect(lambda on, k=i: self._day(k, on))
            days.addWidget(b)
            self.day_buttons.append(b)
        days.addStretch(1)
        wb.addLayout(days)
        lay.addWidget(self.week_box)
        self.once_box = QWidget()
        ob = QVBoxLayout(self.once_box)
        ob.setContentsMargins(0, 0, 0, 0)
        ob.addWidget(self._lbl('Tarih'))
        dates = QHBoxLayout()
        dates.setSpacing(6)
        self.date_buttons = {}
        group = QButtonGroup(self)
        for iso, label in date_choices(date.today()):
            b = QPushButton(label)
            b.setObjectName('dayPill')
            b.setCheckable(True)
            b.setChecked(iso == self.plan['date'])
            b.clicked.connect(lambda _=False, d=iso: self._set(date=d))
            group.addButton(b)
            dates.addWidget(b)
            self.date_buttons[iso] = b
        dates.addStretch(1)
        ob.addLayout(dates)
        hint = QLabel('Bir kez başlar; sonra zamanlama kendiliğinden kapanır.')
        hint.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 12px;")
        ob.addWidget(hint)
        lay.addWidget(self.once_box)
        self._rep(self.plan['rep'])
        lay.addWidget(self._lbl('Hızlı seçim'))
        quick = QHBoxLayout()
        quick.setSpacing(6)
        for label, values in QUICK:
            b = QPushButton(label)
            b.setObjectName('smallBtn')
            b.clicked.connect(lambda _=False, v=values: self._quick(v))
            quick.addWidget(b)
        quick.addStretch(1)
        lay.addLayout(quick)
        seg, self.after_buttons = segmented(AFTER, lambda v: self._set(after=v))
        seg.setAccessibleName('Kuyruk bitince')
        self.after_buttons[self.plan['after']].setChecked(True)
        row = option_row('Kuyruk bitince', 'Son dosya inince yapılacak iş.', seg)
        row.setObjectName('plainRow')
        lay.addWidget(row)
        self.sum = QLabel()
        self.sum.setObjectName('whyLine')
        self.sum.setAccessibleName('Zamanlama özeti')
        lay.addWidget(self.sum)
        foot = QHBoxLayout()
        note = QLabel('Bilgisayar uykudaysa SDM uyandırmaz; açılınca kaçan başlangıcı hemen yapar.')
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 11.5px;")
        cancel = QPushButton('Vazgeç')
        cancel.setObjectName('ghostBtn')
        cancel.clicked.connect(self.close)
        save = QPushButton('Kaydet')
        save.setProperty('primary', True)
        save.clicked.connect(self._save)
        foot.addWidget(note, 1)
        foot.addWidget(cancel)
        foot.addWidget(save)
        lay.addLayout(foot)
        self._refresh()

    def _lbl(self, text):
        w = QLabel(text.upper())
        w.setProperty('role', 'lbl')
        return w

    def _time(self, caption, key, row):
        box = QVBoxLayout()
        box.setSpacing(6)
        box.addWidget(self._lbl(caption))
        e = QLineEdit(self.plan[key])
        e.setObjectName('timeInp')
        e.setFont(theme.mono(20, True))
        e.setInputMask('99:99;_' if key == 'start' else '')
        e.setPlaceholderText('—')
        e.setAccessibleName(caption)
        e.textChanged.connect(lambda t, k=key: self._set(**{k: t}))
        box.addWidget(e)
        row.addLayout(box, 1)
        return e

    def _rep(self, rep):
        self.plan['rep'] = rep
        self.week_box.setVisible(rep == 'week')
        self.once_box.setVisible(rep == 'once')
        if hasattr(self, 'sum'):
            self.adjustSize()
            self._refresh()

    def _set(self, **kw):
        self.plan.update(kw)
        self._refresh()

    def _day(self, i, on):
        self.plan['days'][i] = 1 if on else 0
        self._refresh()

    def _quick(self, values):
        for key, edit in (('start', self.start), ('stop', self.stop)):
            if key in values:
                edit.setText(values[key])
        for i, b in enumerate(self.day_buttons):
            if 'days' in values:
                b.setChecked(bool(values['days'][i]))
        self._refresh()

    def _refresh(self):
        self.sum.setText('✓  ' + summary(self.plan))

    def _save(self):
        self.saved.emit(dict(self.plan, days=list(self.plan['days'])))
        self.close()

    def open_over(self, parent):
        self.setParent(parent, Qt.WindowType.Dialog)
        self.adjustSize()
        g = parent.geometry()
        self.move(g.center().x() - self.width() // 2, g.center().y() - self.height() // 2)
        self.show()
        # top-level window: fade only, never moved per frame
        self.setWindowOpacity(0.0)
        motion.animate(self, 0.0, 1.0, 200, self.setWindowOpacity)
