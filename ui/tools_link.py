"""F1b · the N3 Araçlar window on the real workers (the Tk feature_ui did the same): convert / cut through
`file_tools.process_media`, link checks through `link_tools.check_links`, sorting a folder by type with a preview
first (`organization_plan`, then `move_plan` one file at a time, the downloads table follows the moved files),
subtitles for a video SDM downloaded (its page address comes from the downloads table; `subtitle_tools`).
Work runs on a thread; results come back to the window through signals. Closing the window stops the tool."""
import os
import subprocess
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from utils import get_unique_filepath

SAFE = (ValueError, OSError)  # file_tools / link_tools raise ValueError with a user-facing Turkish sentence


def target_path(tool, source, fmt, folder):
    """A new file next to nothing existing: convert -> 'name.mp3', cut -> 'name (kesit).mp4'."""
    stem, suffix = Path(source).stem, Path(source).suffix
    name = f'{stem}.{fmt.lower()}' if tool == 'convert' else f'{stem} (kesit){suffix}'
    return get_unique_filepath(folder, name)


class ToolsLink(QObject):
    progress = Signal(object, float, str)   # tools window, fraction, words
    done = Signal(object, str, bool)        # tools window, result sentence, ok
    planned = Signal(object, object)        # tools window, sort plan
    checked = Signal(object, str)           # tools window, one "state · url" line per link

    def __init__(self, window, db, folder):
        super().__init__(window)
        self.db, self.folder = db, folder
        window.tools_handler = self.attach
        self.progress.connect(lambda tw, frac, text: tw.set_progress(frac, text))
        self.done.connect(lambda tw, text, ok: tw.set_done(text, ok))
        self.planned.connect(self._planned)
        self.checked.connect(lambda tw, text: tw.links.setPlainText(text))

    def attach(self, tw):
        tw.out_path = self.folder
        tw.folder.setText(self.folder)
        tw.plan = None
        tw.cancel = threading.Event()
        tw.closed.connect(tw.cancel.set)
        tw.run.connect(lambda tool, params: self.start(tw, tool, params))

    def start(self, tw, tool, params):
        tw.cancel.clear()
        if tool in ('convert', 'cut'):
            if not tw.source_path:
                return self.done.emit(tw, 'Önce bir dosya seç.', False)
            work = lambda: self._media(tw, tool, params)
        elif tool == 'links':
            if not params['urls']:
                return self.done.emit(tw, 'Her satıra bir adres yaz.', False)
            work = lambda: self._links(tw, params['urls'])
        elif tool == 'sort':
            if not tw.sort_path:
                return self.done.emit(tw, 'Önce bir klasör seç.', False)
            plan, tw.plan = tw.plan, None
            work = (lambda: self._move(tw, plan)) if plan else (lambda: self._plan(tw))
        else:
            if not tw.source_path:
                return self.done.emit(tw, 'Önce SDM ile indirdiğin bir videoyu seç.', False)
            url = self.source_url(tw.source_path)
            if not url:
                return self.done.emit(tw, 'Bu dosya SDM ile indirilmemiş; adresi bilinmiyor.', False)
            work = lambda: self._subtitle(tw, url, (params['langs'] or ['tr'])[0])
        threading.Thread(target=self._guard, args=(tw, work), daemon=True, name='SDM-Tool').start()

    def _guard(self, tw, work):
        try:
            work()
        except SAFE as error:
            self.done.emit(tw, str(error) or 'İşlem tamamlanamadı.', False)
        except Exception:  # e.g. yt-dlp's own errors: the window must not stay on "Çalışıyor…"
            self.done.emit(tw, 'İşlem tamamlanamadı; site yanıt vermedi ya da adres desteklenmiyor.', False)

    def _media(self, tw, tool, params):
        from file_tools import process_media
        target = target_path(tool, tw.source_path, params.get('format', ''), tw.out_path)
        words = 'Kesiliyor' if tool == 'cut' else 'Dönüştürülüyor'
        result = process_media(tw.source_path, target, tool, params.get('from', ''), params.get('to', ''), tw.cancel,
                               lambda p: self.progress.emit(tw, p / 100, words))
        self.done.emit(tw, f'{Path(result).name} hazır', True)
        subprocess.Popen(['explorer', '/select,', os.path.normpath(result)])

    def _links(self, tw, urls):
        from link_tools import check_links
        result = check_links(urls, tw.cancel)
        self.checked.emit(tw, '\n'.join(f'{state} · {url}' for url, state in result))
        self.done.emit(tw, f'{len(result)} bağlantı denendi. Sunucular daha sonra değişebilir.', True)

    def source_url(self, path):
        """The page address of a file SDM finished downloading; the subtitle comes from the same page."""
        wanted = Path(path).resolve()
        return next((r['url'] for r in self.db.get_all_downloads() if r['status'] == 'Tamamlandı' and r['filepath']
                     and Path(r['filepath']).resolve() == wanted), '')

    def _subtitle(self, tw, url, choice):
        """'tr' / 'en': the publisher's track, else the site's automatic one; 'auto': automatic Turkish."""
        from subtitle_tools import download_subtitle, subtitle_choices
        self.progress.emit(tw, 0.1, 'Altyazılar soruluyor')
        found = set(subtitle_choices(url))
        language = 'tr' if choice == 'auto' else choice
        tracks = [(language, True)] if choice == 'auto' else [(language, False), (language, True)]
        track = next((t for t in tracks if t in found), None)
        if track is None:
            raise ValueError('Bu dilde altyazı bulunamadı.')
        self.progress.emit(tw, 0.5, 'Altyazı indiriliyor')
        paths = download_subtitle(url, tw.out_path, *track, 'srt', tw.cancel)
        self.done.emit(tw, f'{paths[0].name} kaydedildi', True)
        subprocess.Popen(['explorer', '/select,', os.path.normpath(paths[0])])

    def _active(self):
        return [r['filepath'] for r in self.db.get_all_downloads() if r['status'] != 'Tamamlandı']

    def _plan(self, tw):
        from file_tools import organization_plan
        self.planned.emit(tw, organization_plan(tw.sort_path, self._active()))

    def _planned(self, tw, plan):
        if not plan:
            return tw.set_done('Taşınacak dosya yok.', True)
        tw.plan = plan
        tw.set_ready(f'{len(plan)} dosya türüne göre taşınacak. Onaylamak için Taşı.', 'Taşı')

    def _move(self, tw, plan):
        from file_tools import move_plan
        active = {Path(p).resolve() for p in self._active()}
        if any(Path(s).resolve() in active for s, _ in plan):
            raise ValueError('Sürmekte olan bir indirme bu klasörde; önizlemeyi yenile.')
        records = self.db.get_all_downloads()
        for n, (source, target) in enumerate(plan, 1):
            if tw.cancel.is_set():
                raise ValueError('Düzenleme durdu; taşınan dosyalar yeni klasöründe kaldı.')
            move_plan([(source, target)])
            for r in records:
                if r['filepath'] and Path(r['filepath']).resolve() == Path(source).resolve():
                    self.db.update_download_metadata(r['id'], target.name, str(target), r['filesize'], r['category'])
            self.progress.emit(tw, n / len(plan), 'Taşınıyor')
        self.done.emit(tw, f'{len(plan)} dosya düzenlendi.', True)
