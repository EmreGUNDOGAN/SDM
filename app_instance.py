"""One instance per profile/test port, using native Qt process locking and IPC."""
import hashlib
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


LINE_LIMIT = 17 * 1024  # 'open ' + a magnet link (file_association.MAX_LINK) + newline


class SingleInstance(QObject):
    activated = Signal()
    opened = Signal(str)

    def __init__(self, folder, port='49281'):
        super().__init__()
        folder = Path(folder).resolve()
        folder.mkdir(parents=True, exist_ok=True)
        identity = str(folder) + ':' + str(int(port))
        self.name = 'SDM-' + hashlib.sha256(identity.encode()).hexdigest()[:24]
        self.lock = QLockFile(str(folder / ('instance-' + str(int(port)) + '.lock')))
        self.lock.setStaleLockTime(0)  # Live PID ownership, never steal a long-running app's lock.
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.server.newConnection.connect(self._accept)
        self.peers = set()
        self.owned = False

    def acquire(self, link=None, activate=True):
        """`link`: a .torrent path or magnet link this start was opened with; a running SDM receives it.
        `activate`: False for `--background` starts so connecting from the extension never steals focus."""
        if link is not None:
            message = b'open ' + link.encode('utf-8') + b'\n'
        else:
            message = b'show\n' if activate else b'ping\n'
        import time
        deadline = time.monotonic() + 3
        while not self.lock.tryLock(0):
            peer = QLocalSocket()
            peer.connectToServer(self.name)
            acknowledged = False
            if peer.waitForConnected(100):
                peer.write(message)
                peer.waitForBytesWritten(300)
                if peer.bytesAvailable() or peer.waitForReadyRead(300):
                    acknowledged = bytes(peer.readAll()).startswith(b'ok\n')
            peer.abort()
            if acknowledged:
                return False
            if time.monotonic() >= deadline:
                raise RuntimeError('SDM kapanıyor; birkaç saniye sonra tekrar deneyin.')
            time.sleep(.05)
        self.owned = True
        if not self.server.listen(self.name):
            self.close()
            raise RuntimeError('SDM tek örnek kanalı açılamadı.')
        return True

    def _accept(self):
        while self.server.hasPendingConnections():
            peer = self.server.nextPendingConnection()
            self.peers.add(peer)
            peer.readyRead.connect(lambda p=peer: self._read(p))
            peer.disconnected.connect(lambda p=peer: self._discard(p))
            self._read(peer)

    def _read(self, peer):
        if peer.bytesAvailable() > LINE_LIMIT:
            peer.abort()
        elif peer.canReadLine():
            line = bytes(peer.readLine(LINE_LIMIT + 1))
            link = None
            if line.startswith(b'open ') and line.endswith(b'\n'):
                from file_association import launch_target
                try:
                    link = launch_target([line[5:-1].decode('utf-8')])  # same rule as the command line
                except UnicodeDecodeError:
                    link = None
            if line == b'ping\n':
                peer.write(b'ok\n')
            elif line == b'show\n' or link is not None:
                peer.write(b'ok\n')
                self.activated.emit()
                if link is not None:
                    self.opened.emit(link)
            peer.disconnectFromServer()

    def _discard(self, peer):
        self.peers.discard(peer)
        peer.deleteLater()

    def close(self):
        for peer in tuple(self.peers):
            peer.abort()
        self.peers.clear()
        self.server.close()
        if self.owned:
            self.lock.unlock()
            self.owned = False
