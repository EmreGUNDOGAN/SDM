"""Presentation-only sorting and explicit ID-based selection for both download lists."""
from PySide6.QtCore import QCollator, QLocale, QObject, QSignalBlocker, Qt
from PySide6.QtWidgets import QCheckBox, QFrame, QHBoxLayout, QLabel, QPushButton, QWidget
from ui import theme


class ListControls(QObject):
    def __init__(self, page, layout):
        super().__init__(page)
        self.page = page
        self.selecting = False
        self.selected = set()
        self.checks, self.cells = {}, {}
        self.sort_key, self.descending = None, False
        self.collator = QCollator(QLocale('tr_TR'))
        self.collator.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.collator.setNumericMode(True)
        self.buttons, self.titles = {}, {}
        keys = ('name', 'date', 'progress', 'size', 'speed', 'up', 'peers', 'eta', 'state') if page.torrent_mode else (
            'name', 'date', 'progress', 'size', 'speed', 'eta', 'state')
        for i, key in enumerate(keys, 1):
            old = page.header.cells[i]
            button = QPushButton(old.text())
            button.setMinimumWidth(old.minimumWidth())
            button.setMaximumWidth(old.maximumWidth())
            button.setSizePolicy(old.sizePolicy())
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, k=key: self.sort(k))
            stretch = page.header.layout().stretch(i)
            page.header.layout().removeWidget(old)
            page.header.layout().insertWidget(i, button, stretch)
            page.header.cells[i] = button
            self.buttons[key], self.titles[key] = button, old.text()
            old.deleteLater()
        old = page.header.cells[0]
        page.header.layout().removeWidget(old)
        old.deleteLater()
        self.header_cell = QWidget()
        self.header_cell.setFixedWidth(28)
        hl = QHBoxLayout(self.header_cell)
        hl.setContentsMargins(0, 0, 0, 0)
        self.all_check = QCheckBox()
        self.all_check.setTristate(True)
        self.all_check.setAccessibleName('Görünen öğelerin tümünü seç')
        self.all_check.clicked.connect(self.select_visible)
        hl.addWidget(self.all_check)
        hl.addStretch(1)
        page.header.layout().insertWidget(0, self.header_cell)
        page.header.cells[0] = self.header_cell
        self.select_button = QPushButton('Seç')
        self.select_button.setCheckable(True)
        self.select_button.clicked.connect(self.set_selecting)
        page.filter_bar.addWidget(self.select_button)
        self.bar = QFrame()
        self.bar.setObjectName('previewCard')
        self.bar.setMinimumHeight(52)
        bl = QHBoxLayout(self.bar)
        bl.setContentsMargins(14, 8, 14, 8)
        bl.setSpacing(12)
        self.count = QLabel()
        self.count.setStyleSheet('font-weight: 700;')
        bl.addWidget(self.count)
        bl.addStretch(1)
        all_button = QPushButton('Görünenlerin tümünü seç')
        all_button.clicked.connect(lambda: self.select_visible(True))
        self.clear_button = QPushButton('Seçimi temizle')
        self.clear_button.clicked.connect(self.clear)
        self.remove_button = QPushButton()
        self.remove_button.setObjectName('dangerBtn')
        self.remove_button.clicked.connect(lambda: page.remove_selected.emit(tuple(
            did for did in page.rows if did in self.selected)))
        for button in (all_button, self.clear_button, self.remove_button):
            bl.addWidget(button)
        layout.insertWidget(layout.indexOf(page.scroll), self.bar)
        self.set_selecting(False)

    def add_row(self, row):
        cell = QWidget()
        cell.setFixedWidth(56 if self.selecting else 28)
        lay = QHBoxLayout(cell)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        row.layout().removeWidget(row.kind)
        checkbox = QCheckBox()
        checkbox.setFixedWidth(20)
        checkbox.setAccessibleName(row.item['name']+' öğesini seç')
        checkbox.setVisible(self.selecting)
        checkbox.toggled.connect(lambda on, did=row.id: self.pick(did, on))
        lay.addWidget(checkbox)
        lay.addWidget(row.kind)
        row.layout().insertWidget(0, cell)
        row.cells[0] = cell
        self.cells[row.id], self.checks[row.id] = cell, checkbox

    def drop(self, did):
        was_selected = did in self.selected
        self.selected.discard(did)
        self.checks.pop(did, None)
        self.cells.pop(did, None)
        if was_selected and not self.selected:
            self.set_selecting(False)

    def open_row(self, did):
        if self.selecting:
            self.checks[did].toggle()
        else:
            self.page.opened.emit(did)

    def pick(self, did, on):
        (self.selected.add if on else self.selected.discard)(did)
        self.refresh()

    def set_selecting(self, on):
        self.selecting = bool(on)
        self.select_button.setChecked(on)
        self.select_button.setText('Seçimi bitir' if on else 'Seç')
        self.bar.setVisible(on)
        self.all_check.setVisible(on)
        self.header_cell.setFixedWidth(56 if on else 28)
        for did, checkbox in self.checks.items():
            checkbox.setVisible(on)
            self.cells[did].setFixedWidth(56 if on else 28)
        if not on:
            self.clear()
            for row in self.page.rows.values():
                row.set_selected(False)
        self.refresh()

    def clear(self):
        self.selected.clear()
        for checkbox in self.checks.values():
            with QSignalBlocker(checkbox):
                checkbox.setChecked(False)
        self.refresh()

    def select_visible(self, on):
        for did, row in self.page.rows.items():
            if not row.isHidden():
                with QSignalBlocker(self.checks[did]):
                    self.checks[did].setChecked(bool(on))
                (self.selected.add if on else self.selected.discard)(did)
        self.refresh()

    def sort(self, key):
        # 2.0.4: the first click on Tarih shows the newest first.
        self.descending = not self.descending if key == self.sort_key else key == 'date'
        self.sort_key = key
        self.refresh()

    def _value(self, it):
        key = self.sort_key
        if key in ('name', 'state'):
            from ui.queue_page import CHIP
            return self.collator.sortKey(it['name'] if key == 'name' else it.get('chip') or CHIP[it['state']])
        if key == 'date':
            return it.get('added') or None   # 'YYYY-MM-DD HH:MM:SS' sorts as text
        if key == 'size':
            return it['size'] if it['size'] > 0 else None
        if key == 'progress':
            return it['done']/it['size'] if it['size'] > 0 else None
        if key in ('up', 'peers'):
            return it.get(key, 0)
        speed = it.get('speed', 0)
        if it['state'] != 'down' or speed <= 0:
            return None
        if key == 'speed':
            return speed
        return max(0, it['size']-it['done'])/speed if it['size'] > 0 else None

    def refresh(self):
        for did, checkbox in self.checks.items():
            checkbox.setAccessibleName(self.page.rows[did].item['name']+' öğesini seç')
        if self.sort_key:
            known, unknown = [], []
            for row in self.page.rows.values():
                value = self._value(row.item)
                (unknown if value is None else known).append((row, value))
            known.sort(key=lambda pair: pair[1], reverse=self.descending)
            for i, (row, _) in enumerate(known+unknown, 1):
                self.page.rows_layout.insertWidget(i, row)
        for key, button in self.buttons.items():
            active = key == self.sort_key
            button.setText(self.titles[key]+((' ↓' if self.descending else ' ↑') if active else ''))
            button.setAccessibleName(self.titles[key]+(': azalan sıra' if self.descending else ': artan sıra') if active
                                     else self.titles[key]+': sırala')
            button.setStyleSheet(f"QPushButton {{background: transparent; border: 0; border-bottom: 1px solid transparent;"
                f"color: {theme.C['tx'] if active else theme.C['tx3']}; border-radius: 0; padding: 0; text-align: left;"
                "font-size: 9.5px; font-weight: 800; letter-spacing: 1.5px;}"
                f"QPushButton:hover {{color: {theme.C['tx']};}} QPushButton:focus {{border-bottom-color: {theme.C['acc']};}}")
        visible = {did for did, row in self.page.rows.items() if not row.isHidden()}
        picked = len(visible & self.selected)
        with QSignalBlocker(self.all_check):
            self.all_check.setCheckState(Qt.CheckState.Checked if visible and picked == len(visible) else
                                        Qt.CheckState.PartiallyChecked if picked else Qt.CheckState.Unchecked)
        n = len(self.selected)
        self.count.setText(f'{n} öğe seçildi')
        self.remove_button.setText(f'Seçilenleri kaldır ({n})' if n else 'Seçilenleri kaldır')
        self.remove_button.setEnabled(bool(n))
        self.clear_button.setEnabled(bool(n))
        if self.selecting:
            for did, row in self.page.rows.items():
                row.set_selected(did in self.selected)
