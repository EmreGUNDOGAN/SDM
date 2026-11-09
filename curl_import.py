"""Parse copied cURL text without executing a shell or reading local files."""
from dataclasses import dataclass, field
import shlex

import requests

import engine_contract as c
import secret_headers
from stream_media import http_url


@dataclass(repr=False)
class CurlRequest:
    url: str = field(repr=False)
    method: str
    headers_ref: str | None = field(repr=False)
    body: bytes | None = field(default=None, repr=False)
    filename: str | None = None

    def __repr__(self):
        return '<CurlRequest: private request>'

    def to_add(self, folder, **options):
        # Add has no method/body fields. Never silently turn a POST into GET.
        if self.method not in ('GET', 'POST') or self.method == 'GET' and self.body is not None:
            raise ValueError('Bu istek yöntemi mevcut indirme sözleşmesinde desteklenmiyor.')
        options.setdefault('file_name', self.filename)
        return c.Add(self.url, str(folder), headers_ref=self.headers_ref, method=self.method,
                     body=(self.body or b'') if self.method == 'POST' else None, **options)

    def close(self):
        if self.headers_ref:
            secret_headers.STORE.drop(self.headers_ref)
            self.headers_ref = None
        self.body = None


def parse_curl(text):
    if not isinstance(text, str) or len(text) > 1024 * 1024 or '\0' in text:
        raise ValueError('cURL komutu geçersiz veya çok büyük.')
    text = text.replace('\\\r\n', '').replace('\\\n', '').replace('^\r\n', '').replace('^\n', '')
    try:
        words = shlex.split(text, posix=True)
    except ValueError:
        raise ValueError('cURL alıntıları çözülemedi.') from None
    if not words or words[0].lower() not in ('curl', 'curl.exe'):
        raise ValueError('Metin curl komutuyla başlamalı.')
    words = iter(words[1:])
    url, method, filename = None, None, None
    headers = requests.structures.CaseInsensitiveDict()
    data = []
    for word in words:
        option, sep, value = word.partition('=')
        if option in ('-H', '--header', '-b', '--cookie', '-X', '--request',
                      '-d', '--data', '--data-raw', '--data-binary', '-o', '--output', '--url'):
            if not sep:
                try:
                    value = next(words)
                except StopIteration:
                    raise ValueError('cURL seçenek değeri eksik.') from None
            if value.startswith('@'):
                raise ValueError('cURL ile yerel dosya veya çerez dosyası okunmaz.')
            if option in ('-H', '--header'):
                name, colon, content = value.partition(':')
                name, content = name.strip(), content.lstrip()
                if not colon or not name or name.lower() in ('host', 'content-length', 'transfer-encoding'):
                    raise ValueError('cURL başlığı desteklenmiyor.')
                _check_header(name, content)
                # The Range engine owns transport framing and representation.
                if name.lower() not in ('range', 'if-range', 'accept-encoding', 'connection'):
                    headers[name] = content
            elif option in ('-b', '--cookie'):
                _check_header('Cookie', value)
                headers['Cookie'] = value
            elif option in ('-X', '--request'):
                method = value.upper()
            elif option in ('-o', '--output'):
                from utils import clean_filename
                if clean_filename(value) != value:
                    raise ValueError('Çıktı adı klasör yolu içermemeli.')
                filename = value
            elif option == '--url':
                if url is not None:
                    raise ValueError('Tek indirme bağlantısı destekleniyor.')
                url = value
            else:
                data.append(value)
        elif word in ('-L', '--location', '--compressed', '--globoff'):
            continue
        elif word.startswith('-'):
            raise ValueError('Bu cURL seçeneği desteklenmiyor.')
        elif url is None:
            url = word
        else:
            raise ValueError('Tek indirme bağlantısı destekleniyor.')
    parsed = http_url(url)
    method = method or ('POST' if data else 'GET')
    if method not in ('GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD'):
        raise ValueError('İstek yöntemi desteklenmiyor.')
    body = '&'.join(data).encode() if data else None
    reference = secret_headers.STORE.put(parsed.hostname, dict(headers)) if headers else None
    return CurlRequest(url, method, reference, body, filename)


def _check_header(name, value):
    try:
        requests.utils.check_header_validity((name, value))
    except requests.exceptions.InvalidHeader:
        raise ValueError('cURL başlığı geçersiz.') from None
