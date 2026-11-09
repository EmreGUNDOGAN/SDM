"""Existing settings controls for B3/D6 persist exact values; no media or user profile touched."""
import os
import sys
import tempfile
from pathlib import Path
os.environ.setdefault('SDM_DATA_DIR',tempfile.mkdtemp(prefix='sdm-qt-media-settings-'))
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QCoreApplication,QEvent
from PySide6.QtWidgets import QApplication
from ui import theme,page_data
from ui.settings_page import SettingsPage
from utils import DEFAULT_SETTINGS,normalize_download_settings
from preferences import export_settings,import_settings


def main():
    app=QApplication(sys.argv)
    theme.use('dark');theme.load_fonts();app.setFont(theme.base_font());app.setStyleSheet(theme.qss())
    settings=dict(DEFAULT_SETTINGS)
    page=SettingsPage(page_data.settings_values(settings));page.show();page.show_section('dl');app.processEvents()
    saved=[];page.saved.connect(saved.append)
    for mode in ('mark','cut','off'):
        page.segs['sponsorblock'][mode].click()
        assert page.cur['sponsorblock']==mode
        page.save();settings=page_data.settings_saved(saved[-1],settings)
        assert normalize_download_settings(settings)['sponsorblock_mode']==mode
    page.switches['server_date'].click();page.switches['chapters'].click()
    assert page.cur['server_date'] is True and page.cur['chapters'] is False
    page.revert()
    assert page.cur['server_date'] is False and page.cur['chapters'] is True
    page.switches['server_date'].click();page.segs['sponsorblock']['mark'].click();page.save()
    settings=page_data.settings_saved(saved[-1],settings)
    with tempfile.TemporaryDirectory() as folder:
        path=Path(folder)/'settings.json';export_settings(path,settings);loaded=import_settings(path)
        assert loaded['preserve_server_date'] is True
        assert loaded['sponsorblock_mode']=='mark' and loaded['embed_chapters'] is True
    page.resize(1000,640);page.set('cats',True);app.processEvents()
    scroll=page.pane_by_key['dl'];target=page.switches['server_date']
    scroll.ensureWidgetVisible(target);app.processEvents()
    assert scroll.verticalScrollBar().maximum()>0
    point=target.mapTo(scroll.viewport(),target.rect().center())
    assert scroll.viewport().rect().contains(point),'last download setting must be reachable on a short window'
    page.close();page.deleteLater();QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete);app.processEvents()
    print('SponsorBlock off/mark/cut, chapter/date switches, save/revert and real backup round-trip OK.')

if __name__=='__main__':main()
