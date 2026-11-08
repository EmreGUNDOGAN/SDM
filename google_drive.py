"""Drive share links and bounded confirmation forms. Resolved URLs stay in RAM."""
from html.parser import HTMLParser
import re
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

from origin_budget import BudgetCancelled


DOWNLOAD = 'https://drive.usercontent.google.com/download'
EXPORTS = {'document': 'docx', 'spreadsheets': 'xlsx', 'presentation': 'pptx'}
FORM_LIMIT = 256 * 1024


class DriveError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__({'auth_required': 'Dosyaya erişim izni gerekli.',
                          'blocked_address': 'İndirme adresine erişim engellendi.',
                          'protocol_error': 'Geçersiz Drive indirme yanıtı.'}[code])


def download_url(url):
    """Return a canonical download/export URL, or None for unrelated links."""
    parsed = urlsplit(url)
    if (parsed.scheme != 'https' or parsed.hostname not in
            ('drive.google.com', 'drive.usercontent.google.com', 'docs.google.com')):
        return None
    if parsed.username or parsed.password or parsed.port not in (None, 443):
        raise DriveError('blocked_address')
    query = parse_qs(parsed.query, max_num_fields=32)
    if parsed.hostname == 'docs.google.com':
        match = re.fullmatch(r'/(document|spreadsheets|presentation)/d/([A-Za-z0-9_-]{1,256})(?:/[^?]*)?', parsed.path)
        if not match:
            return None
        return f'https://docs.google.com/{match[1]}/d/{match[2]}/export?format={EXPORTS[match[1]]}'
    match = re.fullmatch(r'/file/d/([A-Za-z0-9_-]{1,256})(?:/[^?]*)?', parsed.path)
    ids = []
    if match:
        ids = [match[1]]
    elif parsed.path in ('/open', '/uc', '/download'):
        ids = query.get('id', [])
    if len(ids) != 1 or not re.fullmatch(r'[A-Za-z0-9_-]{1,256}', ids[0]):
        return None
    fields = {'id': ids[0], 'export': 'download'}
    keys = query.get('resourcekey', [])
    if len(keys) == 1 and re.fullmatch(r'[A-Za-z0-9_-]{1,256}', keys[0]):
        fields['resourcekey'] = keys[0]
    return DOWNLOAD + '?' + urlencode(fields)


def share_url(url):
    """Query-free stable identity for SQLite. Never persist confirmation tokens."""
    direct = download_url(url)
    if direct is None:
        return None
    parsed = urlsplit(direct)
    if parsed.hostname == 'docs.google.com':
        return 'https://docs.google.com' + parsed.path.removesuffix('/export') + '/edit'
    return 'https://drive.google.com/file/d/' + parse_qs(parsed.query)['id'][0] + '/view'


def export_filename(url):
    parsed = urlsplit(url)
    if parsed.hostname != 'docs.google.com':
        return None
    return parsed.path.split('/')[3] + '.' + parse_qs(parsed.query)['format'][0]


def _allowed(url):
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError:
        raise DriveError('blocked_address') from None
    host = parsed.hostname or ''
    if host == 'accounts.google.com':
        raise DriveError('auth_required')
    if (parsed.scheme != 'https' or parsed.username or parsed.password
            or port not in (None, 443) or any(ord(c) <= 32 for c in url)
            or not (host in ('drive.google.com', 'drive.usercontent.google.com', 'docs.google.com')
                    or host.endswith('.googleusercontent.com'))):
        raise DriveError('blocked_address')


def request(session, url, headers, stopped, timeout=20):
    """Use the task's existing budget/header-aware transport for every hop."""
    for _ in range(6):
        if stopped():
            raise BudgetCancelled()
        _allowed(url)
        response = session.get(url, headers=headers, stream=True, timeout=timeout, allow_redirects=False)
        if response.status_code not in (301, 302, 303, 307, 308):
            return response
        try:
            location = response.headers.get('Location')
            if not location:
                raise DriveError('protocol_error')
            url = urljoin(url, location)
        finally:
            response.close()
    raise DriveError('protocol_error')


class _Forms(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.forms = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == 'form':
            self.current = (values, {})
        elif tag == 'input' and self.current is not None and values.get('type', '').lower() == 'hidden':
            name = values.get('name')
            if name in ('id', 'confirm', 'uuid', 'export', 'resourcekey'):
                self.current[1].setdefault(name, []).append(values.get('value', ''))

    def handle_endtag(self, tag):
        if tag == 'form' and self.current is not None:
            self.forms.append(self.current)
            self.current = None


def _confirmation(html, current_url, file_id):
    parser = _Forms()
    parser.feed(html)
    for attrs, fields in parser.forms:
        if 'confirm' not in fields:
            continue
        action = urljoin(current_url, attrs.get('action', ''))
        _allowed(action)
        parsed = urlsplit(action)
        if (parsed.hostname != 'drive.usercontent.google.com' or parsed.path != '/download'
                or attrs.get('method', 'get').lower() != 'get'):
            raise DriveError('protocol_error')
        query = parse_qs(parsed.query, keep_blank_values=True, max_num_fields=32)
        for name, items in query.items():
            fields.setdefault(name, []).extend(items)
        if (set(fields) - {'id', 'confirm', 'uuid', 'export', 'resourcekey'}
                or any(len(v) != 1 or not v[0] or len(v[0]) > 1024 for v in fields.values())
                or fields.get('id') != [file_id] or fields.get('export', ['download']) != ['download']):
            raise DriveError('protocol_error')
        return DOWNLOAD + '?' + urlencode({k: v[0] for k, v in fields.items()})
    raise DriveError('auth_required')


def probe(session, url, headers, stopped):
    response = request(session, url, headers, stopped, timeout=15)
    if (response.status_code not in (200, 206)
            or 'html' not in response.headers.get('Content-Type', '').lower()
            or response.headers.get('Content-Disposition', '').lower().startswith('attachment')):
        return response
    try:
        data = bytearray()
        for chunk in response.iter_content(8192):
            if stopped():
                raise BudgetCancelled()
            data.extend(chunk)
            if len(data) > FORM_LIMIT:
                raise DriveError('protocol_error')
        file_id = parse_qs(urlsplit(url).query).get('id', [''])[0]
        confirmed = _confirmation(data.decode('utf-8', errors='replace'), response.url, file_id)
        fields = parse_qs(urlsplit(confirmed).query)
        key = parse_qs(urlsplit(url).query).get('resourcekey')
        if key and 'resourcekey' not in fields:
            fields['resourcekey'] = key
            confirmed = DOWNLOAD + '?' + urlencode(fields, doseq=True)
    finally:
        response.close()
    result = request(session, confirmed, headers, stopped, timeout=15)
    if (result.status_code in (200, 206) and 'html' in result.headers.get('Content-Type', '').lower()
            and not result.headers.get('Content-Disposition', '').lower().startswith('attachment')):
        result.close()
        raise DriveError('auth_required')
    return result
