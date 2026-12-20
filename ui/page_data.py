"""F1b · real numbers for the Qt pages, from the downloads table only (no extra history is stored, as stats.py).
Pure functions: database rows in, the plain values each page's show_*() takes out. A finished download counts on
its completion time; speed is not stored, so speed figures say so instead of inventing one."""
import os
import re
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from stats import _site

DONE, FAILED, CANCELLED = 'Tamamlandı', 'Hata', 'İptal Edildi'
GB = 1e9
WEEKDAYS = ['Pzt', 'Sal', 'Çar', 'Per', 'Cum', 'Cmt', 'Paz']
MONTHS = ['Ocak', 'Şubat', 'Mart', 'Nisan', 'Mayıs', 'Haziran', 'Temmuz', 'Ağustos', 'Eylül', 'Ekim', 'Kasım',
          'Aralık']
AUDIO = {'.mp3', '.m4a', '.opus', '.flac', '.wav', '.ogg'}
VIDEO = {'.mp4', '.webm', '.mkv', '.mov', '.avi'}
RANGES = {'d7': (7, 1, 'gün'), 'd30': (30, 1, 'gün'), 'y1': (52, 7, 'hafta')}  # buckets, days per bucket, unit


def tr(value, digits=1):
    return f'{value:.{digits}f}'.replace('.', ',')


def _stamp(text):
    try:
        return datetime.strptime(str(text)[:19], '%Y-%m-%d %H:%M:%S')
    except ValueError:
        return None


def finished(records):
    """(completion time, row) of every finished download, newest first."""
    rows = [(_stamp(r.get('date_completed')), r) for r in records if r.get('status') == DONE]
    return sorted(((when, r) for when, r in rows if when), key=lambda x: x[0], reverse=True)


def kind_of(row):
    ext = Path(str(row.get('filename') or '')).suffix.lower()
    if row.get('category') == 'Müzik' or ext in AUDIO:
        return 'music'
    if row.get('category') == 'Video' or ext in VIDEO or row.get('download_type') == 'video':
        return 'video'
    return 'file'


def _size(row):
    return max(0, int(row.get('filesize') or 0))


def _day(when):
    return when.replace(hour=0, minute=0, second=0, microsecond=0)


# ---- queue page side panel ----
def queue_side(records, now=None):
    """today_gb, yesterday_gb, week [(day, GB)] for the last 7 days, and the 30-day breakdown."""
    now = now or datetime.now()
    today = _day(now)
    per_day = defaultdict(float)
    for when, row in finished(records):
        per_day[(today - _day(when)).days] += _size(row) / GB
    week = [('Bugün' if i == 0 else WEEKDAYS[(today - timedelta(days=i)).weekday()], per_day[i]) for i in range(6, -1, -1)]
    recent = [(w, r) for w, r in finished(records) if (today - _day(w)).days < 30]
    sites = Counter()
    for _, row in recent:
        sites[_site(row.get('url')) or 'Bilinmeyen'] += _size(row)
    total = sum(sites.values()) or 1
    top = sites.most_common(3)
    rest = total - sum(v for _, v in top) if sites else 0
    site_rows = [(name, v / GB, round(v / total * 100)) for name, v in top]
    if rest > 0:
        site_rows.append(('Diğer siteler', rest / GB, round(rest / total * 100)))
    kinds = Counter(kind_of(r) for _, r in recent)
    ended = Counter(r.get('status') for r in records if r.get('status') in (DONE, FAILED, CANCELLED))
    success = ended[DONE] / sum(ended.values()) * 100 if ended else 100.0
    biggest = max((_size(r) for _, r in recent), default=0) / 1e6
    return dict(today_gb=per_day[0], yesterday_gb=per_day[1], week=week, sites=site_rows,
                types=[('Video', kinds['video']), ('Müzik', kinds['music']), ('Dosya', kinds['file'])],
                success=round(success, 1), biggest_mib=biggest or None)


# ---- E3 İstatistik ----
def stats_board(records, rng='d30', now=None):
    """The StatsPage.show_data() dict for `rng` (d7 / d30 / y1), with the previous period for the changes."""
    now = now or datetime.now()
    buckets, width, unit = RANGES[rng]
    end = _day(now) + timedelta(days=1)
    start = end - timedelta(days=buckets * width)
    before = start - timedelta(days=buckets * width)
    series = [0.0] * buckets
    heat = [[0] * 24 for _ in range(7)]
    cur, prev = [], []
    for when, row in finished(records):
        if start <= when < end:
            cur.append(row)
            series[min(buckets - 1, (when - start).days // width)] += _size(row) / GB
            heat[when.weekday()][when.hour] += 1
        elif before <= when < start:
            prev.append(row)
    top = max((v for row in heat for v in row), default=0) or 1
    heat = [[v / top for v in row] for row in heat]

    def change(a, b):
        if not b:
            return '—', True
        d = (a - b) / b * 100
        return f"{'+' if d >= 0 else '−'}{abs(d):.0f}%", d >= 0
    total, total_prev = sum(_size(r) for r in cur) / GB, sum(_size(r) for r in prev) / GB
    ended = Counter(r.get('status') for r in records if r.get('status') in (DONE, FAILED, CANCELLED)
                    and start <= (_stamp(r.get('date_completed') or r.get('date_added')) or before) < end)
    success = ended[DONE] / sum(ended.values()) * 100 if ended else None
    avgs = [float(r.get('avg_speed_bps') or 0) for r in cur if float(r.get('avg_speed_bps') or 0) > 0]
    prev_avgs = [float(r.get('avg_speed_bps') or 0) for r in prev if float(r.get('avg_speed_bps') or 0) > 0]
    avg_mb = (sum(avgs) / len(avgs) / 1e6) if avgs else 0.0
    prev_avg_mb = (sum(prev_avgs) / len(prev_avgs) / 1e6) if prev_avgs else 0.0
    avg_kpi = (tr(avg_mb), 'MB/sn', *change(avg_mb, prev_avg_mb)) if avgs else ('—', 'MB/sn', 'henüz kayıt yok', True)
    kpis = [('Toplam veri', tr(total, 1 if total < 10 else 0), 'GB', *change(total, total_prev)),
            ('Dosya', f'{len(cur):,}'.replace(',', '.'), '', *change(len(cur), len(prev))),
            ('Ortalama hız', *avg_kpi),
            ('Başarı oranı', f'%{tr(success)}' if success is not None else '—', '', '—', True)]
    kinds = Counter(kind_of(r) for r in cur)
    sites = Counter()
    for row in cur:
        sites[_site(row.get('url')) or 'Bilinmeyen'] += _size(row)
    top_sites = [(name, round(v / GB)) for name, v in sites.most_common(4)]
    others = len(sites) - len(top_sites)
    if others > 0:
        top_sites.append((f'Diğer {others} site', round(sum(v for n, v in sites.items()
                                                             if n not in dict(top_sites)) / GB)))
    biggest = max(cur, key=_size, default=None)
    fastest = max((r for r in cur if float(r.get('peak_speed_bps') or 0) > 0),
                  key=lambda r: float(r.get('peak_speed_bps') or 0), default=None)
    lists = [(int(m.group(1)), r) for r in cur for m in [re.search(r' · (\d+) parça$', str(r.get('filename')))] if m]
    longest = max(lists, key=lambda x: x[0], default=(0, None))[1]  # music lists are named "Title · N parça"
    records_row = [('file', 'En büyük dosya', biggest['filename'] if biggest else '—',
                    f'{tr(_size(biggest) / GB, 2)} GB' if biggest else ''),
                   ('bolt', 'En yüksek hız', fastest['filename'] if fastest else '—',
                    f"{tr(float(fastest['peak_speed_bps']) / 1e6)} MB/sn" if fastest else 'henüz kayıt yok'),
                   ('note', 'En uzun albüm', longest['filename'].rsplit(' · ', 1)[0] if longest else '—',
                    longest['filename'].rsplit(' · ', 1)[-1] if longest else '')]
    return dict(series=series, unit=unit, heat=heat, kpis=kpis,
                types=[('Müzik', kinds['music'], 'mint'), ('Video', kinds['video'], 'acc'),
                       ('Dosya', kinds['file'], 'amber')],
                sites=top_sites, records=records_row)


# ---- E15 Geçmiş ----
def history_board(records, now=None):
    """(day labels, items, month) for HistoryPage.show_data(): finished downloads grouped by day."""
    now = now or datetime.now()
    today = _day(now)
    labels, items = [], []
    for when, row in finished(records):
        age = (today - _day(when)).days
        if age == 0:
            label = f'Bugün · {when.day} {MONTHS[when.month - 1]}'
        elif age == 1:
            label = f'Dün · {when.day} {MONTHS[when.month - 1]}'
        elif age < 7:
            label = 'Bu hafta'
        else:
            label = f'{MONTHS[when.month - 1]} {when.year}'
        if label not in labels:
            labels.append(label)
        path = Path(str(row.get('filepath') or ''))
        ext = path.suffix.lstrip('.').upper()
        items.append(dict(id=row['id'], day=labels.index(label), kind=kind_of(row),
                          name=row.get('filename') or path.name, site=_site(row.get('url')) or '—',
                          mb=_size(row) / 1e6, time=when.strftime('%H:%M') if age < 2 else
                          f"{WEEKDAYS[when.weekday()]} {when.strftime('%H:%M')}" if age < 7 else when.strftime('%d.%m'),
                          note=ext or '—', gone=not os.path.exists(path)))
    month_rows = [(w, r) for w, r in finished(records) if w.year == now.year and w.month == now.month]
    per_day = defaultdict(float)
    for when, row in finished(records):
        per_day[(today - _day(when)).days] += _size(row)
    days14 = [per_day[i] for i in range(13, -1, -1)]
    top = max(days14) or 1
    month = dict(gb=tr(sum(_size(r) for _, r in month_rows) / GB), files=len(month_rows),
                 moved=sum(1 for i in items if i['gone']), bars=[v / top * 100 for v in days14])
    return labels, items, month


# ---- E1 Ayarlar ----
def settings_values(s):
    """The app settings as the settings page's keys."""
    limit = round((s.get('speed_limit_kbs') or 0) / 1000, 1)  # 2.0.6: Özel keeps its exact value (MB/s)
    return dict(par=max(1, min(8, int(s.get('max_simultaneous_downloads', 3)))),
                conn=max(1, min(32, int(s.get('default_connections', 8)))), limit=limit,
                clip=bool(s.get('clipboard_monitoring', False)), done_toast=bool(s.get('notifications_enabled', True)),
                verify=bool(s.get('verify_after_download', True)),
                look=s.get('qt_look', 'dark'), anim=bool(s.get('animations', True)),
                # N6
                minimized=bool(s.get('start_minimized')), autostart=bool(s.get('auto_start_downloads', True)),
                details=bool(s.get('auto_open_details', True)), donewin=bool(s.get('completion_popup', True)),
                done_close=bool(s.get('done_auto_close', True)), auto_scan=bool(s.get('auto_scan', True)),
                dup=bool(s.get('duplicate_warning', True)), disk=bool(s.get('disk_check', True)),
                lang=s.get('language', 'tr'), dir=s.get('download_dir', ''), cats=bool(s.get('category_folders')),
                cat_dirs={k: (s.get('category_folders') or {}).get(k) or os.path.join(s.get('download_dir', ''), k)
                          for k in CATEGORIES},
                idle_limit=bool(s.get('limit_only_when_active')), idle_min=max(1, int(s.get('idle_threshold_seconds',
                                                                                           120)) // 60),
                end=s.get('queue_end_action', 'none'), cap=bool(s.get('browser_capture', True)),
                pause=pause_kind(s.get('capture_paused_until', 0)), pause_saved=pause_kind(s.get('capture_paused_until', 0)), exts=list(s.get('capture_extensions') or []),
                skip_exts=list(s.get('excluded_extensions') or []), bypass=s.get('browser_bypass', 'alt'),
                sites=list(s.get('excluded_sites') or []), hud=bool(s.get('mini_hud')),
                hud_corner=s.get('hud_corner', 'br') if s.get('hud_corner', 'br') in HUD_CORNERS + ('',) else 'br',
                hud_size=s.get('hud_text_size', 'normal'), sound=bool(s.get('completion_sound')),
                sound_name=s.get('completion_sound_name', 'droplet'),
                sponsorblock=s.get('sponsorblock_mode', 'off'), chapters=bool(s.get('embed_chapters', True)),
                server_date=bool(s.get('preserve_server_date', False)),
                extract=bool(s.get('auto_extract', False)), extract_dir=s.get('extract_dir', ''),
                auto_update=bool(s.get('update_check_on_start')),
                prevent_sleep=bool(s.get('prevent_sleep', True)),
                quick_video=bool(s.get('quick_browser_video', False)),
                default_quality=s.get('default_video_quality', 'best'),
                separate_srt=bool(s.get('separate_subtitles', False)),
                torrent_up=int(s.get('torrent_upload_kbs') or 0))


CATEGORIES = ('Video', 'Müzik', 'Belgeler', 'Resimler', 'Arşivler', 'Programlar', 'Diğer')  # E4 keys
PAUSES = {'15': 900, '60': 3600}
HUD_CORNERS = ('tl', 'tr', 'bl', 'br')  # 2.0.6; '' = the spot the user dragged it to


def pause_kind(until, now=None):
    if until == -1:
        return 'restart'
    left = until - (now or time.time())
    return 'none' if left <= 0 else '15' if left <= 900 else '60'


def settings_saved(values, s):
    """The page's values written back into the app settings (old Tk keys such as design/color_mode untouched)."""
    out = dict(s)
    out.update(max_simultaneous_downloads=values['par'], default_connections=values['conn'],
               speed_limit_kbs=round(values['limit'] * 1000), clipboard_monitoring=values['clip'],
               notifications_enabled=values['done_toast'], verify_after_download=values['verify'],
               qt_look=values['look'], animations=values['anim'],
               start_minimized=values['minimized'], auto_start_downloads=values['autostart'],
               auto_open_details=values['details'], completion_popup=values['donewin'],
               done_auto_close=values.get('done_close', True), auto_scan=values.get('auto_scan', True),
               duplicate_warning=values['dup'], disk_check=values['disk'], language=values['lang'],
               download_dir=values['dir'] or s.get('download_dir', ''),
               category_folders=dict(values['cat_dirs']) if values['cats'] else {},
               limit_only_when_active=values['idle_limit'], idle_threshold_seconds=values['idle_min'] * 60,
               queue_end_action=values['end'], browser_capture=values['cap'],
               browser_bypass=values['bypass'], excluded_extensions=list(values['skip_exts']),
               capture_extensions=list(values['exts']), excluded_sites=list(values['sites']),
               mini_hud=values['hud'], hud_text_size=values['hud_size'], completion_sound=values['sound'],
               hud_corner=values.get('hud_corner', s.get('hud_corner', 'br')),
               completion_sound_name=values.get('sound_name', 'droplet'),
               sponsorblock_mode=values.get('sponsorblock', 'off'), embed_chapters=values.get('chapters', True),
               preserve_server_date=values.get('server_date', False),
               auto_extract=bool(values.get('extract', s.get('auto_extract', False))),
               extract_dir=values.get('extract_dir', s.get('extract_dir', '')),
               update_check_on_start=values['auto_update'],
               prevent_sleep=bool(values.get('prevent_sleep', s.get('prevent_sleep', True))),
               quick_browser_video=bool(values.get('quick_video', s.get('quick_browser_video', False))),
               default_video_quality=values.get('default_quality', s.get('default_video_quality', 'best')),
               separate_subtitles=bool(values.get('separate_srt', s.get('separate_subtitles', False))),
               torrent_upload_kbs=int(values.get('torrent_up', s.get('torrent_upload_kbs', 0))))
    if out['hud_corner'] and out['hud_corner'] != s.get('hud_corner', 'br'):
        out['hud_position'] = []  # 2.0.6: picking a corner puts a dragged HUD back into it
    if values['pause'] != values.get('pause_saved', pause_kind(s.get('capture_paused_until', 0))):  # unchanged keeps the running pause
        out['capture_paused_until'] = -1 if values['pause'] == 'restart' else (
            time.time() + PAUSES[values['pause']] if values['pause'] in PAUSES else 0)
    return out


# N2 schedule <-> the first (main) queue in settings['queues'] + queue_end_action (queue_rules owns the meaning)
AFTER_KEYS = {'off': 'shutdown'}  # the dialog says "Kapat", the settings say shutdown


def _queue(s, name):
    for i, q in enumerate(s['queues']):
        if q['name'] == name:
            return i
    raise ValueError('Kuyruk bulunamadı.')


def schedule_plan(s, name='Ana kuyruk'):
    q = s['queues'][_queue(s, name)]
    after = {v: k for k, v in AFTER_KEYS.items()}.get(s.get('queue_end_action', 'none'), s.get('queue_end_action'))
    once = q.get('once', '')
    plan = dict(on=q['enabled'], start=q['start'], stop='' if q.get('open_end') else q['stop'],
                days=[1 if d in q['days'] else 0 for d in range(7)], after=after or 'none',
                rep='once' if once else 'week', date=once[:10] if once else (date.today() + timedelta(days=1)).isoformat())
    if once:
        plan['days'] = q.get('week_days', plan['days'])  # the weekly pick waits under the one-off date
    return plan


def schedule_saved(plan, s, name='Ana kuyruk'):
    """No stop time = run until the queue is done: the window then spans the whole day from the start.
    'Yalnız bir kez' = the window on that date's weekday + `once`; `once_due` clears it after that day."""
    start = plan['start']
    stop = plan['stop'] or (datetime.strptime(start, '%H:%M') - timedelta(minutes=1)).strftime('%H:%M')
    week = [d for d, on in enumerate(plan['days']) if on]
    i = _queue(s, name)
    q = dict(s['queues'][i], enabled=plan['on'], start=start, stop=stop, open_end=not plan['stop'], days=week, once='')
    q.pop('week_days', None)
    if plan.get('rep') == 'once':
        day = datetime.strptime(plan['date'], '%Y-%m-%d')
        q.update(days=[day.weekday()], once=f"{plan['date']} {start}", week_days=list(plan['days']))
    queues = list(s['queues'])
    queues[i] = q
    return dict(s, queues=queues, queue_end_action=AFTER_KEYS.get(plan['after'], plan['after']))


def once_due(s, now):
    """Settings with every one-off schedule whose day is over switched off (None when nothing changes)."""
    done = [i for i, q in enumerate(s['queues']) if q.get('once') and now.date() > datetime.strptime(
        q['once'], '%Y-%m-%d %H:%M').date()]
    if not done:
        return None
    queues = list(s['queues'])
    for i in done:
        q = dict(queues[i], enabled=False, once='', days=[d for d, on in enumerate(queues[i].get('week_days', [1] * 7)) if on])
        q.pop('week_days', None)
        queues[i] = q
    return dict(s, queues=queues)
