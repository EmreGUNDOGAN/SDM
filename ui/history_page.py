"""E15 · Geçmiş (approved board Gecmis.dc.html): header with search + type segment, day timeline (accent day dots
with glow, a row dot per file that lights up on hover, struck-through name for moved/deleted files, actions that
slide in on hover), side column (this month + 14 day bars, keep period, CSV / clear). Removing a row shows a toast
with "Geri al". Data in as dicts; `board_demo()` = the board's own rows."""
import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QCheckBox, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QScrollArea, QToolTip, QVBoxLayout, QWidget)

from ui import motion, theme
from ui.settings_page import segmented
from ui.widgets import ElideLabel, icon_pixmap, tile

TYPES = [('all', 'Tümü'), ('video', 'Video'), ('music', 'Müzik'), ('file', 'Dosya')]
KEEPS = [(30, '30 gün'), (90, '90 gün'), (365, '1 yıl'), (0, 'Süresiz')]
ICON = {'video': 'video', 'music': 'note', 'file': 'file'}


def board_demo():
    rows = [(0, 'video', 'Interstellar — Docking Scene (4K)', 'youtube.com', 1800, '14:06', 'MP4 2160p', False),
            (0, 'music', 'Lo-fi Beats — Albüm (24 parça)', 'music.youtube.com', 230, '13:41', 'MP3 320', False),
            (0, 'file', 'ubuntu-24.04-desktop-amd64.iso', 'releases.ubuntu.com', 5800, '11:20', 'ISO · SHA eşleşti',
             False),
            (1, 'video', 'Tarif — Ev yapımı makarna', 'youtube.com', 210, '21:12', 'MP4 1080p', False),
            (1, 'file', 'rapor-ekim.pdf', 'drive.example.com', 3, '16:05', 'PDF', True),
            (1, 'music', 'Podcast #111 — Söyleşi', 'soundcloud.com', 84, '09:30', 'M4A', False),
            (2, 'video', 'Kısa film — Final kurgu', 'vimeo.com', 420, 'Pzt 22:40', 'WEBM 1080p', False),
            (2, 'file', 'blender-4.2-windows-x64.msi', 'download.blender.org', 298, 'Pzt 18:02', 'MSI', True),
            (2, 'video', 'Konferans 2024 — Panel 1', 'ornek-arsiv.org', 1420, 'Paz 15:10', 'MP4 1080p', False)]
    days = ['Bugün · 7 Kasım', 'Dün · 6 Kasım', 'Bu hafta']
    items = [dict(id=i, day=d, kind=k, name=n, site=s, mb=mb, time=t, note=note, gone=g)
             for i, (d, k, n, s, mb, t, note, g) in enumerate(rows)]
    month = dict(gb='182,4', files=214, moved=2,
                 bars=[20 + (abs(math.sin((i + 1) * 12.9898) * 43758.5453) % 1) * 80 for i in range(14)])
    return days, items, month


def fmt_mb(mb):
    return f'{mb / 1000:.2f} GB' if mb >= 1000 else f'{round(mb)} MB'


class HistRow(QFrame):
    """Board .rowh: 50 px grid 28 / name / 110 / 70 / actions; actions fade + slide in on hover or focus."""
    hot_changed = Signal()

    def __init__(self, it, page):
        super().__init__()
        self.it, self.hot = it, False
        self.setObjectName('histRow')
        self.setProperty('gone', it['gone'])
        self.setMinimumHeight(50)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 12, 0)
        lay.setSpacing(10)
        self.chk = QCheckBox()
        self.chk.setAccessibleName(f"{it['name']} seç")
        self.chk.setChecked(it['id'] in page.selected)
        self.chk.toggled.connect(lambda on, did=it['id']: page.toggle_select(did, on))
        kind = QLabel()
        kind.setObjectName('kind')
        kind.setFixedSize(28, 28)
        kind.setAlignment(Qt.AlignmentFlag.AlignCenter)
        kind.setPixmap(icon_pixmap(ICON[it['kind']], theme.C['tx2'], 15))
        names = QVBoxLayout()
        names.setSpacing(0)
        self.name = ElideLabel(it['name'])
        self.name.setObjectName('histName')
        sub = ElideLabel(f"{it['site']} · {'dosya taşınmış ya da silinmiş' if it['gone'] else it['note']}")
        sub.setObjectName('site')
        names.addStretch(1)
        names.addWidget(self.name)
        names.addWidget(sub)
        names.addStretch(1)
        size = QLabel(fmt_mb(it['mb']))
        size.setFont(theme.mono(12))
        size.setStyleSheet(f"color: {theme.C['tx2']};")
        size.setFixedWidth(110)
        when = QLabel(it['time'])
        when.setFont(theme.mono(12))
        when.setStyleSheet(f"color: {theme.C['tx3']};")
        when.setFixedWidth(70)
        self.acts = QWidget()
        self.acts.setFixedWidth(166)  # widest set ("Dosyayı bul" + 2 icons): sizes and times stay in one column
        al = QHBoxLayout(self.acts)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(2)
        al.addStretch(1)
        from ui.main_window import icon_button
        if it['gone']:
            find = QPushButton('Dosyayı bul')
            find.setObjectName('smallBtn')
            find.clicked.connect(lambda: page.find_file.emit(it['id']))
            al.addWidget(find)
        else:
            reveal = icon_button('folder', 'Klasörde göster', 30, 14)
            reveal.clicked.connect(lambda: page.reveal.emit(it['id']))
            al.addWidget(reveal)
        again = icon_button('retry', 'Yeniden indir', 30, 14)
        again.clicked.connect(lambda: page.redownload.emit(it['id']))
        delete = icon_button('remove', 'Geçmişten sil (dosya kalır)', 30, 14, danger=True)
        delete.clicked.connect(lambda: page.remove(it['id']))
        al.addWidget(again)
        al.addWidget(delete)
        self.fade = QGraphicsOpacityEffect(self.acts)
        self.fade.setOpacity(0.0)
        self.acts.setGraphicsEffect(self.fade)
        lay.addWidget(self.chk)
        lay.addWidget(kind)
        lay.addLayout(names, 1)
        lay.addWidget(size)
        lay.addWidget(when)
        lay.addWidget(self.acts)
        self._v = 0.0

    def _show_acts(self, v):
        self._v = v
        self.fade.setOpacity(v)
        self.acts.setContentsMargins(round(6 * (1 - v)), 0, 0, 0)

    def _set_hot(self, on):
        if on == self.hot:
            return
        self.hot = on
        motion.retarget(self, 'acts', self._v, 1.0 if on else 0.0, 180, self._show_acts)
        self.hot_changed.emit()

    def enterEvent(self, e):
        self._set_hot(True)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._set_hot(self.acts.hasFocus() or self.acts.isAncestorOf(self.focusWidget() or self))
        super().leaveEvent(e)

    def focusInEvent(self, e):
        self._set_hot(True)
        super().focusInEvent(e)


class DayBlock(QWidget):
    """Board .day: 26 px left gutter with a 2 px rail line, accent day dot with a 4 px glow ring, and one small
    dot per row (tx3; accent and 1.4× on hover; amber for gone files)."""

    def __init__(self, label, rows, page):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 0, 0, 0)
        lay.setSpacing(8)
        head = QHBoxLayout()
        head.setSpacing(10)
        t = QLabel(label)
        t.setStyleSheet('font-size: 14px; font-weight: 700;')
        meta = QLabel(f"{len(rows)} dosya · {fmt_mb(sum(r['mb'] for r in rows))}")
        meta.setFont(theme.mono(12))
        meta.setStyleSheet(f"color: {theme.C['tx3']};")
        head.addWidget(t)
        head.addWidget(meta, 0, Qt.AlignmentFlag.AlignBottom)
        head.addStretch(1)
        lay.addLayout(head)
        self.card = QFrame()
        self.card.setProperty('role', 'tile')
        cl = QVBoxLayout(self.card)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        self.rows = []
        for i, it in enumerate(rows):
            r = HistRow(it, page)
            r.setProperty('first', i == 0)
            r.hot_changed.connect(self.update)
            cl.addWidget(r)
            self.rows.append(r)
        lay.addWidget(self.card)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.C['line']))
        p.drawRoundedRect(QRectF(8, 28, 2, self.height() - 34), 1, 1)
        glow = QColor(theme.C['acc'])
        glow.setAlphaF(0.16 if theme.C['bg'] != theme.LIGHT['bg'] else 0.10)
        p.setBrush(glow)
        p.drawEllipse(QPointF(8, 9), 9, 9)
        p.setBrush(QColor(theme.C['acc']))
        p.drawEllipse(QPointF(8, 9), 5, 5)
        for r in self.rows:
            y = self.card.y() + r.y() + r.height() / 2
            c = theme.C['acc'] if r.hot else theme.C['amber'] if r.it['gone'] else theme.C['tx3']
            p.setBrush(QColor(c))
            rad = 3 * (1.4 if r.hot else 1)
            p.drawEllipse(QPointF(10, y), rad, rad)


class MonthBars(QWidget):
    """Board .mbar: 14 bars, 4 px gap, 70 px; 45 % accent, today and the hovered bar full accent."""

    def __init__(self, heights):
        super().__init__()
        self.heights, self.hover = heights, -1
        self.setFixedHeight(70)
        self.setMouseTracking(True)

    def _bar(self, i):
        w = (self.width() - 4 * 13) / 14
        h = self.height() * self.heights[i] / 100
        return QRectF(i * (w + 4), self.height() - h, w, h)

    def mouseMoveEvent(self, e):
        hit = next((i for i in range(14) if self._bar(i).adjusted(-2, -70, 2, 0).contains(e.position())), -1)
        if hit != self.hover:
            self.hover = hit
            self.update()
            if hit >= 0:
                QToolTip.showText(e.globalPosition().toPoint(), 'Bugün' if hit == 13 else f'{13 - hit} gün önce', self)

    def leaveEvent(self, _):
        self.hover = -1
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        soft = QColor(theme.C['acc'])
        soft.setAlphaF(0.45)
        for i in range(14):
            p.setBrush(QColor(theme.C['acc']) if i in (13, self.hover) else soft)
            r = self._bar(i)
            p.drawRoundedRect(r, 3, 3)
            p.drawRect(r.adjusted(0, 3, 0, 0))


class Toast(QFrame):
    """Board .toast: bottom-right card, mint check, optional "Geri al"; hides itself after 3.6 s."""
    undo = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName('toast')
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 10, 14, 10)
        lay.setSpacing(10)
        ok = QLabel()
        ok.setObjectName('okc')
        ok.setFixedSize(24, 24)
        ok.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ok.setPixmap(icon_pixmap('check', theme.C['mint_tx'], 14))
        self.text = QLabel()
        self.text.setStyleSheet('font-size: 12.5px;')
        self.text.setAccessibleName('Bildirim')
        self.undo_btn = QPushButton('Geri al')
        self.undo_btn.setObjectName('smallBtn')
        self.undo_btn.clicked.connect(self._undo)
        lay.addWidget(ok)
        lay.addWidget(self.text)
        lay.addWidget(self.undo_btn)
        self.timer = QTimer(self, singleShot=True, interval=3600, timeout=self.hide)
        self.hide()

    def say(self, text, can_undo=False):
        self.text.setText(text)
        self.undo_btn.setVisible(can_undo)
        self.adjustSize()
        par = self.parentWidget()
        self.move(par.width() - self.width() - 20, par.height() - self.height() - 20)
        self.show()
        self.raise_()
        motion.rise_in([self])
        self.timer.start()

    def _undo(self):
        self.hide()
        self.undo.emit()


class HistoryPage(QWidget):
    toggle_theme = Signal()
    reveal = Signal(int)
    redownload = Signal(int)
    find_file = Signal(int)
    deleted = Signal(int)
    restored = Signal(int)
    keep_changed = Signal(int)
    export_csv = Signal()
    clear_all = Signal()
    clean_missing = Signal()
    bulk_redownload = Signal(list)

    def __init__(self):
        super().__init__()
        self.query, self.kind, self.removed, self.last = '', 'all', set(), []
        self.selected = set()
        self.days, self.items = [], []
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._header())
        content = QWidget()
        body = QHBoxLayout(content)
        body.setContentsMargins(16, 12, 16, 16)
        body.setSpacing(12)
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(10)
        self.tl = QWidget()
        self.tl_lay = QVBoxLayout(self.tl)
        self.tl_lay.setContentsMargins(0, 0, 4, 0)
        self.tl_lay.setSpacing(14)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.tl)
        left.addWidget(scroll, 1)
        self.bulk_bar = self._bulk_bar()
        self.bulk_bar.hide()
        left.addWidget(self.bulk_bar)
        body.addLayout(left, 999)
        body.addWidget(self._side(), 1, Qt.AlignmentFlag.AlignTop)
        outer.addWidget(content, 1)
        self.toast = Toast(self)
        self.toast.undo.connect(self._undo)

    def _bulk_bar(self):
        bar = QFrame()
        bar.setObjectName('bulkBar')
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(14, 8, 10, 8)
        lay.setSpacing(8)
        self.bulk_lbl = QLabel()
        self.bulk_lbl.setStyleSheet('font-weight: 700; font-size: 12.5px;')
        lay.addWidget(self.bulk_lbl, 1)
        again = QPushButton('Yeniden indir')
        again.setObjectName('smallBtn')
        again.clicked.connect(self._bulk_redownload)
        rem = QPushButton('Geçmişten sil')
        rem.setObjectName('dangerBtn')
        rem.clicked.connect(self._bulk_remove)
        clr = QPushButton('Seçimi temizle')
        clr.setObjectName('ghostBtn')
        clr.clicked.connect(self.clear_selection)
        lay.addWidget(again)
        lay.addWidget(rem)
        lay.addWidget(clr)
        return bar

    def _header(self):
        from ui.main_window import icon_button
        top = QFrame()
        top.setObjectName('top')
        top.setFixedHeight(62)
        lay = QHBoxLayout(top)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(10)
        title = QLabel('Geçmiş')
        title.setObjectName('h1')
        lay.addWidget(title)
        lay.addStretch(1)
        box = QFrame()
        box.setObjectName('searchWrap')
        box.setFixedSize(240, 38)
        bl = QHBoxLayout(box)
        bl.setContentsMargins(12, 0, 12, 0)
        bl.setSpacing(8)
        icon = QLabel()
        icon.setPixmap(icon_pixmap('search', theme.C['tx3'], 15))
        self.search = QLineEdit()
        self.search.setObjectName('search')
        self.search.setPlaceholderText('Ad veya site')
        self.search.setAccessibleName('Geçmişte ara')
        self.search.textChanged.connect(self._typed)
        bl.addWidget(icon)
        bl.addWidget(self.search, 1)
        lay.addWidget(box)
        seg, self.type_buttons = segmented(TYPES, self._pick_type)
        seg.setAccessibleName('Tür')
        self.type_buttons['all'].setChecked(True)
        lay.addWidget(seg)
        self.theme_btn = icon_button('moon', 'Açık / koyu tema')
        self.theme_btn.clicked.connect(self.toggle_theme.emit)
        lay.addWidget(self.theme_btn)
        return top

    def _side(self):
        side = QWidget()
        side.setMinimumWidth(280)
        side.setMaximumWidth(340)
        s = QVBoxLayout(side)
        s.setContentsMargins(0, 0, 0, 0)
        s.setSpacing(12)
        f, l = tile('Bu ay')
        self.month_gb = QLabel()
        self.month_gb.setTextFormat(Qt.TextFormat.RichText)
        self.month_sub = QLabel()
        self.month_sub.setTextFormat(Qt.TextFormat.RichText)
        self.month_sub.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 12px;")
        l.addWidget(self.month_gb)
        l.addWidget(self.month_sub)
        l.addSpacing(6)
        self.bars = MonthBars([0] * 14)
        l.addWidget(self.bars)
        s.addWidget(f)
        f, l = tile('Saklama')
        l.addSpacing(6)
        t = QLabel('Geçmişi tut')
        t.setStyleSheet('font-size: 13px; font-weight: 600;')
        d = QLabel('Bu süreden eski kayıtlar silinir; dosyalar kalır.')
        d.setWordWrap(True)
        d.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 11.5px;")
        l.addWidget(t)
        l.addWidget(d)
        l.addSpacing(6)
        seg, self.keep_buttons = segmented(KEEPS, self.keep_changed.emit)
        seg.setAccessibleName('Saklama süresi')
        self.keep_buttons[90].setChecked(True)
        l.addWidget(seg, 0, Qt.AlignmentFlag.AlignLeft)
        l.addSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(8)
        csv = QPushButton('CSV dışa aktar')
        csv.clicked.connect(self.export_csv.emit)
        clear = QPushButton('Geçmişi temizle')
        clear.setObjectName('dangerBtn')
        clear.clicked.connect(self.clear_all.emit)
        row.addWidget(csv)
        row.addWidget(clear)
        row.addStretch(1)
        l.addLayout(row)
        l.addSpacing(6)
        self.clean_missing_btn = QPushButton('Kayıp dosyaları temizle')
        self.clean_missing_btn.setObjectName('smallBtn')
        self.clean_missing_btn.clicked.connect(self.clean_missing.emit)
        self.clean_missing_btn.setEnabled(False)
        l.addWidget(self.clean_missing_btn)
        s.addWidget(f)
        s.addStretch(1)
        return side

    def show_data(self, days, items, month):
        self.days, self.items = days, items
        self.month_gb.setText(f"<span style=\"font-family:'{theme.MONO}'; font-size:26px; font-weight:700\">"
                              f"{month['gb']}</span> <span style=\"color:{theme.C['tx3']}; font-size:13px\">GB</span>")
        mono = f"font-family:'{theme.MONO}'"
        self.month_sub.setText(f"<span style=\"{mono}\">{month['files']}</span> dosya · "
                               f"<span style=\"{mono}\">{month['moved']}</span> taşınmış")
        self.bars.heights = month['bars']
        self.bars.update()
        valid = {it['id'] for it in items}
        self.selected &= valid
        self._update_missing_btn()
        self.rebuild()

    def _update_missing_btn(self):
        if hasattr(self, 'clean_missing_btn'):
            gone = sum(1 for it in self.items if it['gone'] and it['id'] not in self.removed)
            self.clean_missing_btn.setEnabled(gone > 0)
            self.clean_missing_btn.setText(f'Kayıp dosyaları temizle ({gone})' if gone else 'Kayıp dosyaları temizle')

    def toggle_select(self, item_id, on):
        if on:
            self.selected.add(item_id)
        else:
            self.selected.discard(item_id)
        self._update_bulk_bar()

    def clear_selection(self):
        self.selected.clear()
        self.rebuild(False)

    def _update_bulk_bar(self):
        n = len(self.selected)
        self.bulk_bar.setVisible(n > 0)
        if n:
            self.bulk_lbl.setText(f'{n} kayıt seçildi')

    def _bulk_redownload(self):
        ids = sorted(self.selected)
        if ids:
            self.bulk_redownload.emit(ids)
            self.clear_selection()

    def _bulk_remove(self):
        ids = sorted(self.selected)
        if ids:
            self.selected.clear()
            self.remove_many(ids)

    def visible_items(self):
        q = self.query.lower()
        return [it for it in self.items if it['id'] not in self.removed
                and self.kind in ('all', it['kind']) and (q in it['name'].lower() or q in it['site'])]

    def rebuild(self, animate=True):
        while self.tl_lay.count():
            w = self.tl_lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        shown = self.visible_items()
        blocks = []
        for di, label in enumerate(self.days):
            rows = [it for it in shown if it['day'] == di]
            if rows:
                blocks.append(DayBlock(label, rows, self))
                self.tl_lay.addWidget(blocks[-1])
        if not blocks:
            none = QLabel('Bu aramayla eşleşen kayıt yok.')
            none.setProperty('role', 'tile')
            none.setObjectName('noneTile')
            none.setAlignment(Qt.AlignmentFlag.AlignCenter)
            none.setMinimumHeight(90)
            self.tl_lay.addWidget(none)
        self.tl_lay.addStretch(1)
        if animate:
            motion.rise_in(blocks)

    def _typed(self, text):
        self.query = text
        self.rebuild(False)

    def _pick_type(self, kind):
        self.kind = kind
        self.rebuild()

    def remove(self, item_id):
        self.remove_many([item_id])

    def remove_many(self, ids):
        ids = [i for i in ids if i not in self.removed]
        if not ids:
            return
        self.removed.update(ids)
        self.selected -= set(ids)
        self.last = list(ids)
        for i in ids:
            self.deleted.emit(i)
        self._update_missing_btn()
        self._update_bulk_bar()
        self.rebuild(False)
        msg = 'Geçmişten silindi · dosya duruyor' if len(ids) == 1 else f'{len(ids)} kayıt geçmişten silindi · dosyalar duruyor'
        self.toast.say(msg, True)

    def _undo(self):
        if self.last:
            restoring = list(self.last)
            self.last = []
            for i in restoring:
                self.removed.discard(i)
                self.restored.emit(i)
            self._update_missing_btn()
            self.rebuild(False)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.toast.isVisible():
            self.toast.move(self.width() - self.toast.width() - 20, self.height() - self.toast.height() - 20)
