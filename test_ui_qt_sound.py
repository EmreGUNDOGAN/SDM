"""Existing settings components: three completion cues, save/revert and backup; no sound playback."""
import json
import os
from pathlib import Path
import sys
import tempfile
os.environ.setdefault('SDM_DATA_DIR',tempfile.mkdtemp(prefix='sdm-qt-sound-'))
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QCoreApplication,QEvent
from PySide6.QtWidgets import QApplication
from ui import theme,page_data
from ui.settings_page import SettingsPage
from utils import DEFAULT_SETTINGS
from preferences import export_settings,import_settings


def main():
    app=QApplication(sys.argv)
    theme.use('dark');theme.load_fonts();app.setFont(theme.base_font());app.setStyleSheet(theme.qss())
    settings=dict(DEFAULT_SETTINGS)
    page=SettingsPage(page_data.settings_values(settings))
    page.show();page.show_section('look');app.processEvents()
    saved=[];page.saved.connect(saved.append)
    page.switches['sound'].click()
    assert page.cur['sound'] is True
    for name in ('complete','droplet','pop'):
        page.segs['sound_name'][name].click()
        assert page.cur['sound_name']==name
        assert [k for k,b in page.segs['sound_name'].items() if b.isChecked()]==[name]
    page.revert()
    assert page.cur['sound'] is False and page.cur['sound_name']=='droplet'
    page.switches['sound'].click();page.segs['sound_name']['pop'].click();page.save()
    settings=page_data.settings_saved(saved[-1],settings)
    assert settings['completion_sound'] is True and settings['completion_sound_name']=='pop'
    with tempfile.TemporaryDirectory() as folder:
        path=Path(folder)/'settings.json';export_settings(path,settings);loaded=import_settings(path)
        assert loaded['completion_sound_name']=='pop' and loaded['completion_sound'] is True
    page.switches['sound'].click();page.save()
    assert page_data.settings_saved(saved[-1],settings)['completion_sound'] is False
    app.processEvents()
    out=Path('build');out.mkdir(exist_ok=True)
    assert page.grab().save(str(out/'qt-sound-dark.png'))
    page.close();page.deleteLater();QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete);app.processEvents()
    print('Completion sound: three real selectors, save/revert, off and backup round-trip OK; no device playback.')

if __name__=='__main__':main()
