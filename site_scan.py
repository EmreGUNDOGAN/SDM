"""Bounded same-origin page discovery using the existing DNS-pinned transport."""
from collections import deque
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from html.parser import HTMLParser
import time
from urllib.parse import urldefrag, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from origin_budget import origin_key, BudgetCancelled
from stream_media import StreamSession, StreamValidationError, http_url, page_headers
from utils import extract_filename_from_url


PAGE_LIMIT = 1024 * 1024
REQUEST_LIMIT = 128


@dataclass(frozen=True)
class ScanFile:
    url: str = field(repr=False)
    name: str
    size: int | None
    mime: str


class _Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        key = 'href' if tag in ('a', 'link') else 'src' if tag in ('video', 'audio', 'source', 'img') else None
        if key and values.get(key) and len(self.links) < REQUEST_LIMIT:
            self.links.append(values[key])


def scan(url, extensions=(), mime_types=(), min_bytes=0, max_bytes=None, stopped=lambda: False):
    http_url(url)
    if (type(min_bytes) is not int or min_bytes < 0 or max_bytes is not None
            and (type(max_bytes) is not int or max_bytes < min_bytes)):
        raise ValueError('Tarama boyut süzgeci geçersiz.')
    extensions = {'.' + value.lower().lstrip('.') for value in extensions}
    allowed_origin = origin_key(url)
    session = StreamSession(page_headers(url), initial=1, stopped=stopped)
    session.media_headers['User-Agent'] = 'SDM'
    next_request, count = 0., 0
    interval, robots_ready = .5, False

    def get(target):
        nonlocal next_request, count
        for _ in range(6):
            if origin_key(target) != allowed_origin or count >= REQUEST_LIMIT:
                raise StreamValidationError('Tarama adres veya istek sınırına ulaştı.')
            if robots_ready and not robots.can_fetch('SDM', target):
                raise StreamValidationError('Site bu adresin taranmasına izin vermiyor.')
            while time.monotonic() < next_request:
                if stopped():
                    raise BudgetCancelled()
                time.sleep(min(.05, max(0, next_request - time.monotonic())))
            if stopped():
                raise BudgetCancelled()
            next_request = time.monotonic() + interval
            count += 1
            response = session.get(target, stream=True, timeout=10, allow_redirects=False)
            if response.status_code not in (301, 302, 303, 307, 308):
                return response
            location = response.headers.get('Location')
            response.close()
            if not location:
                raise StreamValidationError('Tarama yönlendirmesi geçersiz.')
            target = urldefrag(urljoin(target, location))[0]
        raise StreamValidationError('Tarama yönlendirme sınırına ulaştı.')

    def read_page(response):
        data = bytearray()
        for chunk in response.iter_content(8192):
            if stopped():
                raise BudgetCancelled()
            data.extend(chunk)
            if len(data) > PAGE_LIMIT:
                raise StreamValidationError('Tarama sayfası çok büyük.')
        return data.decode('utf-8', errors='replace')

    try:
        parsed = urlsplit(url)
        robots_url = f'{parsed.scheme}://{parsed.netloc}/robots.txt'
        robots = RobotFileParser()
        with get(robots_url) as response:
            if response.status_code == 404:
                robots.parse([])
            elif response.status_code == 200:
                robots.parse(read_page(response).splitlines())
            else:
                raise StreamValidationError('Site tarama izni doğrulanamadı.')
        robots_ready = True
        delay = robots.crawl_delay('SDM')
        rate = robots.request_rate('SDM')
        interval = max(.5, delay or 0, rate.seconds / rate.requests if rate and rate.requests else 0)
        next_request = max(next_request, time.monotonic() + interval)
        pending = deque([(urldefrag(url)[0], 0)])
        visited, found = set(), []
        while pending and count < REQUEST_LIMIT:
            target, depth = pending.popleft()
            if target in visited or not robots.can_fetch('SDM', target):
                continue
            visited.add(target)
            with get(target) as response:
                if response.status_code != 200:
                    continue
                mime = response.headers.get('Content-Type', '').partition(';')[0].strip().lower()
                disposition = response.headers.get('Content-Disposition', '')
                if mime in ('text/html', 'application/xhtml+xml') and not disposition.lower().startswith('attachment'):
                    if depth >= 2:
                        continue
                    parser = _Links()
                    parser.feed(read_page(response))
                    for link in parser.links:
                        link = urldefrag(urljoin(response.url, link))[0]
                        try:
                            http_url(link)
                            if origin_key(link) == allowed_origin:
                                pending.append((link, depth + 1))
                        except (ValueError, StreamValidationError):
                            continue
                else:
                    name = extract_filename_from_url(response.url, disposition)
                    raw_size = response.headers.get('Content-Length', '')
                    size = int(raw_size) if raw_size.isdecimal() else None
                    if extensions and not any(name.lower().endswith(ext) for ext in extensions):
                        continue
                    if mime_types and not any(fnmatchcase(mime, value) for value in mime_types):
                        continue
                    if (size is None and (min_bytes or max_bytes is not None)
                            or size is not None and (size < min_bytes or max_bytes is not None and size > max_bytes)):
                        continue
                    found.append(ScanFile(response.url, name, size, mime))
        return tuple(found)
    finally:
        session.close()
