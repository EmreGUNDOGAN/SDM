"""Source identity and representation integrity. No URLs or credentials stored."""
import base64
import binascii
from email.utils import parsedate_to_datetime
import hashlib
import hmac
import re


class IntegrityError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__({'source_changed': 'Kaynak dosya değişmiş.',
                          'checksum_mismatch': 'Dosya doğrulaması başarısız.',
                          'web_page': 'Bağlantı dosya yerine web sayfası döndürdü.',
                          'resume_state_invalid': 'Kaynak doğrulama kaydı geçersiz; dosyalar korunuyor.',
                          'protocol_error': 'Geçersiz dosya doğrulama başlığı.'}[code])


ALGORITHMS = {'sha-512': ('sha512', 64), 'sha-256': ('sha256', 32),
              'sha': ('sha1', 20), 'md5': ('md5', 16), 'crc32c': ('crc32c', 4)}


def decoded_digest(value, size):
    try:
        raw = base64.b64decode(value, validate=True)
        if len(raw) != size:
            raise ValueError()
        return raw.hex()
    except (ValueError, binascii.Error):
        raise IntegrityError('protocol_error') from None


def server_hashes(headers, full_body=False):
    """Repr-Digest/Digest/GCS describe the object; Content-MD5 describes this body.

    Do not compare a partial 206 Content-MD5 against the entire sparse file.
    Unknown algorithms are ignored; a malformed supported digest is rejected.
    """
    found = {}
    for field in ('Repr-Digest', 'Digest', 'x-goog-hash'):
        value = headers.get(field, '')
        if len(value) > 8192:
            raise IntegrityError('protocol_error')
        for member in value.split(','):
            key, sep, encoded = member.strip().partition('=')
            key = key.lower()
            if key not in ALGORITHMS:
                continue
            name, size = ALGORITHMS[key]
            encoded = encoded.strip()
            if field == 'Repr-Digest':
                match = re.fullmatch(r':([A-Za-z0-9+/]*={0,2}):(?:;[^,]*)?', encoded)
                if not match:
                    raise IntegrityError('protocol_error')
                encoded = match[1]
            digest = decoded_digest(encoded, size) if sep else None
            if digest is None or name in found and found[name] != digest:
                raise IntegrityError('protocol_error')
            found[name] = digest
    if full_body and headers.get('Content-MD5'):
        digest = decoded_digest(headers['Content-MD5'].strip(), 16)
        if 'md5' in found and found['md5'] != digest:
            raise IntegrityError('protocol_error')
        found['md5'] = digest
    return found


def source_metadata(headers, size, full_body=False):
    etag = headers.get('ETag') or ''
    if len(etag) > 1024 or not re.fullmatch(r'(?:W/)?"[^"\x00-\x20\x7f]*"', etag):
        etag = ''
    modified = headers.get('Last-Modified') or ''
    try:
        if len(modified) > 128 or '\r' in modified or '\n' in modified:
            raise ValueError()
        parsedate_to_datetime(modified)
    except (ValueError, TypeError, OverflowError):
        modified = ''
    return dict(etag=etag, last_modified=modified, size=size,
                hashes=server_hashes(headers, full_body))


def if_range(source):
    tag = source.get('etag') or ''
    return tag if tag and not tag.startswith('W/') else source.get('last_modified') or ''


def stored_source(value):
    """Corrupt local metadata must not become a request header or raw error."""
    if not isinstance(value, dict) or set(value)-{'etag', 'last_modified', 'size', 'hashes'}:
        raise IntegrityError('resume_state_invalid')
    if not value:
        return {}
    try:
        if type(value['size']) is not int or value['size'] < 0:
            raise ValueError()
        headers = {'ETag': value.get('etag', ''), 'Last-Modified': value.get('last_modified', '')}
        if any(not isinstance(v, str) for v in headers.values()):
            raise ValueError()
        normalized = source_metadata(headers, value['size'])
        if normalized['etag'] != headers['ETag'] or normalized['last_modified'] != headers['Last-Modified']:
            raise ValueError()
        hashes = value.get('hashes', {})
        sizes = {name: size for name, size in ALGORITHMS.values()}
        if not isinstance(hashes, dict) or any(name not in sizes or not isinstance(digest, str)
                or not re.fullmatch('[0-9a-f]{'+str(2*sizes[name])+'}', digest) for name, digest in hashes.items()):
            raise ValueError()
        result = {key: normalized[key] for key in value if key != 'hashes'}
        if 'hashes' in value:
            result['hashes'] = dict(hashes)
        return result
    except (ValueError, KeyError, TypeError):
        raise IntegrityError('resume_state_invalid') from None


def check_source(previous, current):
    if previous and previous.get('size') != current['size']:
        raise IntegrityError('source_changed')
    validator = if_range(previous)
    if validator and validator != if_range(current):
        raise IntegrityError('source_changed')


def check_web_page(path, content_type='', prefix=b''):
    if path.suffix.lower() in ('.html', '.htm', '.xhtml'):
        return
    prefix = prefix.removeprefix(b'\xef\xbb\xbf').lstrip().lower()
    if (content_type.split(';', 1)[0].strip().lower() in ('text/html', 'application/xhtml+xml')
            or re.match(br'<(?:!doctype\s+html\b|html(?:\s|>))', prefix)):
        raise IntegrityError('web_page')


def _crc_table():
    table = []
    for value in range(256):
        for _ in range(8):
            value = (value >> 1) ^ (0x82f63b78 if value & 1 else 0)
        table.append(value)
    return tuple(table)


CRC_TABLE = _crc_table()


def verify_file(path, expected, stopped=lambda: False):
    """Stream the ordered sparse data, including resumed/out-of-order writes."""
    if not expected:
        return False
    hashes = {name: hashlib.new(name) for name in expected if name != 'crc32c'}
    crc = 0xffffffff
    with open(path, 'rb') as handle:
        while True:
            if stopped():
                return False
            block = handle.read(1024*1024)
            if not block:
                break
            for digest in hashes.values():
                digest.update(block)
            if 'crc32c' in expected:
                for byte in block:
                    crc = CRC_TABLE[(crc ^ byte) & 255] ^ (crc >> 8)
    actual = {name: digest.hexdigest() for name, digest in hashes.items()}
    actual['crc32c'] = (crc ^ 0xffffffff).to_bytes(4, 'big').hex()
    if any(not hmac.compare_digest(actual[name], value) for name, value in expected.items()):
        raise IntegrityError('checksum_mismatch')
    return bool(expected)
