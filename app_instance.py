"""One instance per profile/test port, using native Qt process locking and IPC."""
import hashlib
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


class SingleInstance(QObject):
    activated = Signal()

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

    def acquire(self):
        import time
        deadline = time.monotonic() + 3
        while not self.lock.tryLock(0):
            peer = QLocalSocket()
            peer.connectToServer(self.name)
            acknowledged = False
            if peer.waitForConnected(100):
                peer.write(b'show\n')
                peer.waitForBytesWritten(100)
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
        if peer.bytesAvailable() > 64:
            peer.abort()
        elif peer.canReadLine():
            if bytes(peer.readLine(64)) == b'show\n':
                peer.write(b'ok\n')
                self.activated.emit()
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
