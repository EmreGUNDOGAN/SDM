"""Music mode: audio quality, song/album/playlist file layout and ID3 tags with cover art.

Tags are written by SDM after the MP3 exists (not by yt-dlp postprocessors) so
whole and section downloads get the same result. A failed tag or cover never
fails the download; the MP3 is already complete at that point.
"""
from io import BytesIO
from pathlib import Path

from file_tools import AUDIO_BITRATES
from utils import clean_filename

DEFAULT_BITRATE = 192
# mp3 is converted at the chosen bitrate; m4a/opus keep the site's own audio (no re-encode, user decision 8 Nov).
AUDIO_CODECS = {'mp3': '.mp3', 'm4a': '.m4a', 'opus': '.opus'}
SECTION_ENCODER = {'mp3': 'libmp3lame', 'm4a': 'aac', 'opus': 'libopus'}  # a cut part must be encoded again


def validate_audio(audio):
    """Normalise the stored audio options: codec, bitrate, music layout, track number, list folder."""
    audio = dict(audio or {})
    codec = audio.get('codec') or 'mp3'
    if codec not in AUDIO_CODECS:raise ValueError('Desteklenmeyen ses biçimi.')
    bitrate = int(audio.get('bitrate') or DEFAULT_BITRATE)
    if bitrate not in AUDIO_BITRATES:raise ValueError('Desteklenmeyen ses kalitesi.')
    track = audio.get('track')
    track = int(track) if track not in (None, '') else None
    if track is not None and not 1 <= track <= 9999:raise ValueError('Geçersiz parça numarası.')
    collection = str(audio.get('collection') or '').strip()[:200] or None
    return dict(codec=codec, bitrate=bitrate, album=bool(audio.get('album')), track=track, collection=collection)


def tags(info, track=None):
    """Song facts from yt-dlp info; YouTube Music fills artist/album/track."""
    artists = info.get('artists') or []
    artist = info.get('artist') or (artists[0] if artists else None) or info.get('creator') or info.get('uploader') or info.get('channel')
    artist = str(artist).split(',')[0].strip() if artist else ''
    number = track or info.get('track_number')
    return dict(title=info.get('track') or info.get('title') or '', artist=artist, album=info.get('album') or '',
                track=int(number) if number else None, year=str(info.get('release_year') or '')[:4])


def album_path(folder, info, track=None, collection=None, ext='.mp3'):
    """Where a music download goes under `folder` (user decision, 1.0.2):

    - a song: `Artist - Title.mp3` directly in the folder;
    - an album (numbered `track`): one `Album/NN - Title.mp3` folder;
    - a playlist (`collection`, no number): one `Playlist/Artist - Title.mp3` folder.
    """
    facts = tags(info, track);folder = Path(folder)
    title = facts['title'] or 'Ses'
    song = clean_filename(f"{facts['artist']} - {title}" if facts['artist'] else title)
    if track:
        name = clean_filename(f'{int(track):02d} - {title}')
        return folder / clean_filename(facts['album'] or collection or 'Albüm') / f'{name}{ext}'
    if collection:return folder / clean_filename(collection) / f'{song}{ext}'
    return folder / f'{song}{ext}'


def cover_jpeg(data):
    """Thumbnail bytes (webp/png/jpg) as a square JPEG, centre-cropped like album art."""
    from PIL import Image
    image = Image.open(BytesIO(data)).convert('RGB');side = min(image.size)
    left, top = (image.width - side) // 2, (image.height - side) // 2
    image = image.crop((left, top, left + side, top + side))
    if side > 1000:image = image.resize((1000, 1000), Image.Resampling.LANCZOS)
    out = BytesIO();image.save(out, 'JPEG', quality=90);return out.getvalue()


def fetch_cover(info, get=None):
    url = info.get('thumbnail')
    if not url:return None
    if get is None:
        import requests
        get = lambda address: requests.get(address, timeout=15)
    response = get(url);response.raise_for_status()
    return cover_jpeg(response.content)


def write_tags(path, info, track=None, cover=None):
    """Write title/artist/album/track/year and an optional front cover: ID3v2.3 in MP3, MP4 atoms in M4A,
    Vorbis comments in Opus."""
    suffix = Path(path).suffix.lower()
    if suffix == '.m4a':return _mp4_tags(path, tags(info, track), cover)
    if suffix == '.opus':return _opus_tags(path, tags(info, track), cover)
    from mutagen.id3 import ID3, ID3NoHeaderError, APIC, TALB, TDRC, TIT2, TPE1, TRCK
    facts = tags(info, track)
    try:tag = ID3(path)
    except ID3NoHeaderError:tag = ID3()
    for frame, value in ((TIT2, facts['title']), (TPE1, facts['artist']), (TALB, facts['album']), (TDRC, facts['year'])):
        if value:tag.setall(frame.__name__, [frame(encoding=3, text=value)])
    if facts['track']:tag.setall('TRCK', [TRCK(encoding=3, text=str(facts['track']))])
    if cover:tag.setall('APIC', [APIC(encoding=3, mime='image/jpeg', type=3, desc='Cover', data=cover)])
    tag.save(path, v2_version=3)


def _mp4_tags(path, facts, cover):
    from mutagen.mp4 import MP4, MP4Cover
    audio = MP4(path)
    for key, value in (('©nam', facts['title']), ('©ART', facts['artist']), ('©alb', facts['album']),
                       ('©day', facts['year'])):
        if value:audio[key] = [value]
    if facts['track']:audio['trkn'] = [(facts['track'], 0)]
    if cover:audio['covr'] = [MP4Cover(cover, imageformat=MP4Cover.FORMAT_JPEG)]
    audio.save()


def _opus_tags(path, facts, cover):
    import base64
    from mutagen.flac import Picture
    from mutagen.oggopus import OggOpus
    audio = OggOpus(path)
    for key, value in (('title', facts['title']), ('artist', facts['artist']), ('album', facts['album']),
                       ('date', facts['year'])):
        if value:audio[key] = [value]
    if facts['track']:audio['tracknumber'] = [str(facts['track'])]
    if cover:
        picture = Picture();picture.type, picture.mime, picture.desc, picture.data = 3, 'image/jpeg', 'Cover', cover
        audio['metadata_block_picture'] = [base64.b64encode(picture.write()).decode('ascii')]
    audio.save()
