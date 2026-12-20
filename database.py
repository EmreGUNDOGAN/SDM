"""
database.py - SQLite persistence for download history and state in SDM.
"""
from __future__ import annotations

from datetime import datetime
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

from utils import ensure_config_dir

DB_PATH = ensure_config_dir() / "downloads.db"
ARCHIVED = ('Tamamlandı', 'Hata', 'İptal Edildi')  # ended rows İstatistik counts (stats.DONE, FAILED, CANCELLED)


class DownloadDatabase:
    """Thread-safe SQLite database manager for downloads."""

    _instance = None
    _lock = threading.Lock()

    def __new__(cls, db_path: Optional[Path] = None):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super(DownloadDatabase, cls).__new__(cls)
                cls._instance._initialized = False
            return cls._instance

    def __init__(self, db_path: Optional[Path] = None):
        if getattr(self, "_initialized", False):
            return
        self.db_path = Path(db_path) if db_path else DB_PATH
        self._db_lock = threading.Lock()
        self._init_db()
        self._initialized = True

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        """Create tables if they don't exist."""
        with self._db_lock:
            conn = self._get_connection()
            try:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS downloads (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        url TEXT NOT NULL,
                        filename TEXT NOT NULL,
                        filepath TEXT NOT NULL,
                        filesize INTEGER DEFAULT 0,
                        downloaded_bytes INTEGER DEFAULT 0,
                        status TEXT NOT NULL DEFAULT 'Bekliyor',
                        date_added TEXT NOT NULL,
                        date_completed TEXT,
                        category TEXT NOT NULL DEFAULT 'Diğer',
                        num_connections INTEGER DEFAULT 8,
                        headers TEXT DEFAULT '{}',
                        error_message TEXT DEFAULT '',
                        download_type TEXT DEFAULT 'direct'
                    )
                    """
                )
                conn.commit()
                columns = {row[1] for row in cursor.execute('PRAGMA table_info(downloads)')}
                for name,definition in [('priority','INTEGER NOT NULL DEFAULT 0'),('queue_name',"TEXT NOT NULL DEFAULT 'Ana kuyruk'")]:
                    if name not in columns:cursor.execute(f'ALTER TABLE downloads ADD COLUMN {name} {definition}')
                conn.commit()
                if 'options_json' not in columns:
                    cursor.execute("ALTER TABLE downloads ADD COLUMN options_json TEXT NOT NULL DEFAULT '{}'")
                    conn.commit()
                if 'source_json' not in columns:
                    cursor.execute("ALTER TABLE downloads ADD COLUMN source_json TEXT NOT NULL DEFAULT '{}'")
                    conn.commit()
                for name, definition in [('avg_speed_bps', 'REAL NOT NULL DEFAULT 0'),
                                         ('peak_speed_bps', 'REAL NOT NULL DEFAULT 0')]:
                    if name not in columns:
                        cursor.execute(f'ALTER TABLE downloads ADD COLUMN {name} {definition}')
                conn.commit()
                # 2.0.6: what İstatistik needs of a removed download, so removing never lowers the statistics.
                # Only the site (scheme + host) of the link is kept, no folder.
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS stats_archive (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        url TEXT NOT NULL DEFAULT '',
                        filename TEXT NOT NULL DEFAULT '',
                        filesize INTEGER DEFAULT 0,
                        category TEXT NOT NULL DEFAULT 'Diğer',
                        download_type TEXT DEFAULT 'direct',
                        status TEXT NOT NULL,
                        date_added TEXT NOT NULL,
                        date_completed TEXT,
                        avg_speed_bps REAL NOT NULL DEFAULT 0,
                        peak_speed_bps REAL NOT NULL DEFAULT 0
                    )
                    """
                )
                conn.commit()
                arch_cols = {row[1] for row in cursor.execute('PRAGMA table_info(stats_archive)')}
                for name, definition in [('avg_speed_bps', 'REAL NOT NULL DEFAULT 0'),
                                         ('peak_speed_bps', 'REAL NOT NULL DEFAULT 0')]:
                    if name not in arch_cols:
                        cursor.execute(f'ALTER TABLE stats_archive ADD COLUMN {name} {definition}')
                conn.commit()
            finally:
                conn.close()

    def add_download(
        self,
        url: str,
        filename: str,
        filepath: str,
        filesize: int = 0,
        category: str = "Diğer",
        num_connections: int = 8,
        headers: Optional[Dict[str, str]] = None,
        download_type: str = "direct",
        status: str = "Bekliyor",
        download_id: Optional[int] = None,
    ) -> int:
        """Insert a new download record and return its ID."""
        date_added = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        headers_json = json.dumps(headers or {}, ensure_ascii=False)

        with self._db_lock:
            conn = self._get_connection()
            try:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    INSERT INTO downloads (
                        id, url, filename, filepath, filesize, downloaded_bytes,
                        status, date_added, category, num_connections,
                        headers, download_type
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        download_id,
                        url,
                        filename,
                        str(filepath),
                        filesize,
                        0,
                        status,
                        date_added,
                        category,
                        num_connections,
                        headers_json,
                        download_type,
                    ),
                )
                conn.commit()
                return cursor.lastrowid
            finally:
                conn.close()

    def last_download_id(self):
        """Reserve adapter IDs in memory without reusing deleted SQLite IDs."""
        with self._db_lock:
            conn = self._get_connection()
            try:
                row = conn.execute("SELECT seq FROM sqlite_sequence WHERE name='downloads'").fetchone()
                return row[0] if row else 0
            finally:
                conn.close()

    def get_download(self, download_id: int) -> Optional[Dict[str, Any]]:
        """Fetch a single download record by ID."""
        with self._db_lock:
            conn = self._get_connection()
            try:
                cursor = conn.cursor()
                cursor.execute("SELECT * FROM downloads WHERE id = ?", (download_id,))
                row = cursor.fetchone()
                return dict(row) if row else None
            finally:
                conn.close()

    def set_options(self, download_id, options):
        with self._db_lock:
            with closing(self._get_connection()) as conn, conn:
                conn.execute('UPDATE downloads SET options_json = ? WHERE id = ?',
                             (json.dumps(options,ensure_ascii=False),download_id))

    def set_source_metadata(self, download_id, source):
        """Representation identity only: no URL, headers, cookies or errors."""
        with self._db_lock:
            with closing(self._get_connection()) as conn, conn:
                conn.execute('UPDATE downloads SET source_json=? WHERE id=?',
                             (json.dumps(source), download_id))

    def set_queue(self,download_id,name):
        if not isinstance(name,str) or not name or len(name)>60:raise ValueError('Geçersiz kuyruk.')
        with self._db_lock:
            with closing(self._get_connection()) as conn, conn:conn.execute('UPDATE downloads SET queue_name=? WHERE id=?',(name,download_id))

    def update_adapter_source(self, download_id, url, connections, options=None):
        """Persist public source fields, optionally with settings in one transaction."""
        with self._db_lock:
            with closing(self._get_connection()) as conn, conn:
                if options is None:
                    conn.execute('UPDATE downloads SET url=?,headers=?,num_connections=? WHERE id=?',
                                 (url, '{}', connections, download_id))
                else:
                    conn.execute('UPDATE downloads SET url=?,headers=?,num_connections=?,options_json=? WHERE id=?',
                                 (url, '{}', connections, json.dumps(options, ensure_ascii=False), download_id))

    def set_priority(self,download_id,value):
        if type(value) is not int or not -(2**31)<=value<2**31:raise ValueError('Geçersiz öncelik.')
        with self._db_lock:
            with closing(self._get_connection()) as conn, conn:conn.execute('UPDATE downloads SET priority=? WHERE id=?',(value,download_id))

    def get_priorities(self):
        with self._db_lock:
            with closing(self._get_connection()) as conn:
                return dict(conn.execute('SELECT id,priority FROM downloads'))

    def get_stats_archive(self) -> List[Dict[str, Any]]:
        """Removed downloads, as İstatistik rows (2.0.6); never shown in the queue or Geçmiş."""
        with self._db_lock:
            conn = self._get_connection()
            try:
                return [dict(r) for r in conn.execute('SELECT * FROM stats_archive ORDER BY id')]
            finally:
                conn.close()

    def get_all_downloads(self, category: Optional[str] = None, search_term: Optional[str] = None) -> List[Dict[str, Any]]:
        """Fetch all downloads with optional filtering by category and search keyword."""
        with self._db_lock:
            conn = self._get_connection()
            try:
                cursor = conn.cursor()
                query = "SELECT * FROM downloads WHERE 1=1"
                params: List[Any] = []

                if category and category != "Tümü":
                    query += " AND category = ?"
                    params.append(category)

                if search_term:
                    query += " AND (filename LIKE ? OR url LIKE ?)"
                    wildcard = f"%{search_term}%"
                    params.extend([wildcard, wildcard])

                query += " ORDER BY id DESC"
                cursor.execute(query, tuple(params))
                rows = cursor.fetchall()
                return [dict(r) for r in rows]
            finally:
                conn.close()

    def update_download_progress(self, download_id: int, downloaded_bytes: int, filesize: Optional[int] = None) -> None:
        """Update downloaded bytes and optionally total filesize."""
        with self._db_lock:
            conn = self._get_connection()
            try:
                cursor = conn.cursor()
                if filesize is not None and filesize > 0:
                    cursor.execute(
                        "UPDATE downloads SET downloaded_bytes = ?, filesize = ? WHERE id = ?",
                        (downloaded_bytes, filesize, download_id),
                    )
                else:
                    cursor.execute(
                        "UPDATE downloads SET downloaded_bytes = ? WHERE id = ?",
                        (downloaded_bytes, download_id),
                    )
                conn.commit()
            finally:
                conn.close()

    def update_download_status(
        self, download_id: int, status: str, error_message: str = "", completed: bool = False
    ) -> None:
        """Update status and completion date."""
        with self._db_lock:
            conn = self._get_connection()
            try:
                cursor = conn.cursor()
                if completed:
                    date_completed = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    cursor.execute(
                        """
                        UPDATE downloads
                        SET status = ?, error_message = ?, date_completed = ?
                        WHERE id = ?
                        """,
                        (status, error_message, date_completed, download_id),
                    )
                else:
                    cursor.execute(
                        """
                        UPDATE downloads
                        SET status = ?, error_message = ?
                        WHERE id = ?
                        """,
                        (status, error_message, download_id),
                    )
                conn.commit()
            finally:
                conn.close()

    def update_download_metadata(
        self, download_id: int, filename: str, filepath: str, filesize: int, category: str
    ) -> None:
        """Update file details once determined from HTTP headers."""
        with self._db_lock:
            conn = self._get_connection()
            try:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    UPDATE downloads
                    SET filename = ?, filepath = ?, filesize = ?, category = ?
                    WHERE id = ?
                    """,
                    (filename, str(filepath), filesize, category, download_id),
                )
                conn.commit()
            finally:
                conn.close()

    def update_download_speeds(self, download_id: int, avg_speed_bps: float, peak_speed_bps: float) -> None:
        """2.0.10 E: record completed transfer average and peak speed (bytes/s) for Statistics."""
        avg_v = max(0.0, float(avg_speed_bps or 0.0))
        peak_v = max(avg_v, float(peak_speed_bps or 0.0))
        with self._db_lock:
            conn = self._get_connection()
            try:
                conn.execute(
                    "UPDATE downloads SET avg_speed_bps = ?, peak_speed_bps = ? WHERE id = ?",
                    (avg_v, peak_v, download_id),
                )
                conn.commit()
            finally:
                conn.close()

    def delete_download(self, download_id: int) -> bool:
        """Delete a download record by ID; an ended one is first copied to `stats_archive` (same transaction)."""
        with self._db_lock:
            conn = self._get_connection()
            try:
                cursor = conn.cursor()
                row = cursor.execute("SELECT url, filename, filesize, category, download_type, status, date_added, "
                                     "date_completed, avg_speed_bps, peak_speed_bps FROM downloads WHERE id = ?",
                                     (download_id,)).fetchone()
                if row is not None and row['status'] in ARCHIVED:
                    parts = urlsplit(str(row['url'] or ''))
                    site = f'{parts.scheme}://{parts.hostname}/' if parts.scheme and parts.hostname else ''
                    cursor.execute("INSERT INTO stats_archive (url, filename, filesize, category, download_type, status, "
                                   "date_added, date_completed, avg_speed_bps, peak_speed_bps) "
                                   "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                   (site, row['filename'], row['filesize'], row['category'], row['download_type'],
                                    row['status'], row['date_added'], row['date_completed'],
                                    row['avg_speed_bps'] or 0.0, row['peak_speed_bps'] or 0.0))
                cursor.execute("DELETE FROM downloads WHERE id = ?", (download_id,))
                conn.commit()
                return cursor.rowcount > 0
            finally:
                conn.close()

    def recover_interrupted_downloads(self) -> None:
        """On startup, transition any active 'İndiriliyor' states to 'Duraklatıldı'."""
        with self._db_lock:
            conn = self._get_connection()
            try:
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE downloads SET status = 'Duraklatıldı' WHERE status IN ('İndiriliyor','Birleştiriliyor','Dönüştürülüyor','Bekliyor')"
                )
                conn.commit()
            finally:
                conn.close()
