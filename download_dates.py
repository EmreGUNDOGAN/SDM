"""Apply a validated Last-Modified before publishing the final file."""
from email.utils import parsedate_to_datetime
from datetime import timezone
import os
from pathlib import Path


def apply_server_date(path, modified):
    if not modified:
        return False
    try:
        date = parsedate_to_datetime(modified)
        timestamp = date.replace(tzinfo=date.tzinfo or timezone.utc).timestamp()
    except (ValueError, TypeError, OverflowError):
        return False
    path = Path(path)
    os.utime(path, (path.stat().st_atime, timestamp))
    return True
