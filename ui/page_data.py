"""F1b · real numbers for the Qt pages, from the downloads table only (no extra history is stored, as stats.py).
Pure functions: database rows in, the plain values each page's show_*() takes out. A finished download counts on
its completion time; speed is not stored, so speed figures say so instead of inventing one."""
import os
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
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
LIMITS = (0, 10, 5, 2)  # the settings page's MB/s choices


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
    kpis = [('Toplam veri', tr(total, 1 if total < 10 else 0), 'GB', *change(total, total_prev)),
            ('Dosya', f'{len(cur):,}'.replace(',', '.'), '', *change(len(cur), len(prev))),
            ('Ortalama hız', '—', 'MB/sn', 'kaydedilmiyor', True),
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
    lists = [(int(m.group(1)), r) for r in cur for m in [re.search(r' · (\d+) parça$', str(r.get('filename')))] if m]
    longest = max(lists, key=lambda x: x[0], default=(0, None))[1]  # music lists are named "Title · N parça"
    records_row = [('file', 'En büyük dosya', biggest['filename'] if biggest else '—',
                    f'{tr(_size(biggest) / GB, 2)} GB' if biggest else ''),
                   ('bolt', 'En yüksek hız', '—', 'hız kaydedilmiyor'),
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
    mbs = (s.get('speed_limit_kbs') or 0) / 1000
    limit = min(LIMITS, key=lambda v: abs(v - mbs)) if mbs else 0
    return dict(par=max(1, min(8, int(s.get('max_simultaneous_downloads', 3)))),
                conn=max(1, min(32, int(s.get('default_connections', 8)))), limit=limit,
                clip=bool(s.get('clipboard_monitoring', True)), done_toast=bool(s.get('notifications_enabled', True)),
                verify=bool(s.get('verify_after_download', True)), sleep_after=bool(s.get('sleep_after_queue', False)),
                look=s.get('qt_look', 'dark'), anim=bool(s.get('animations', True)))


def settings_saved(values, s):
    """The page's values written back into the app settings (old Tk keys such as design/color_mode untouched)."""
    out = dict(s)
    out.update(max_simultaneous_downloads=values['par'], default_connections=values['conn'],
               speed_limit_kbs=values['limit'] * 1000, clipboard_monitoring=values['clip'],
               notifications_enabled=values['done_toast'], verify_after_download=values['verify'],
               sleep_after_queue=values['sleep_after'], qt_look=values['look'], animations=values['anim'])
    return out
