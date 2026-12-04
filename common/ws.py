"""Client WebSocket minimal (RFC 6455), messages texte, ws:// et wss://, sans dépendance."""
import base64, os, socket, ssl, struct
from urllib.parse import urlsplit


def ssl_context():
    """Certificats de certifi s'il est présent (apps compilées), sinon ceux du système."""
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


class WSClosed(Exception):
    def __init__(self, code=0, reason=""):
        super().__init__(f"connexion fermée ({code} {reason})".strip())
        self.code, self.reason = code, reason


class WebSocket:
    def __init__(self, url, timeout=10, headers=None):
        u = urlsplit(url)
        secure = u.scheme == "wss"
        host, port = u.hostname, u.port or (443 if secure else 80)
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")
        self.buf = b""
        sock = socket.create_connection((host, port), timeout=timeout)
        if secure:
            sock = ssl_context().wrap_socket(sock, server_hostname=host)
        self.sock = sock
        key = base64.b64encode(os.urandom(16)).decode()
        extra = "".join(f"{k}: {v}\r\n" for k, v in (headers or {}).items())
        sock.sendall((f"GET {path} HTTP/1.1\r\nHost: {u.netloc}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                      f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n{extra}\r\n").encode())
        while b"\r\n\r\n" not in self.buf:
            chunk = sock.recv(4096)
            if not chunk: raise WSClosed(0, "pas de réponse")
            self.buf += chunk
        head, self.buf = self.buf.split(b"\r\n\r\n", 1)
        status = head.split(b"\r\n")[0]
        if b" 101 " not in status:
            raise WSClosed(0, status.decode("latin-1"))

    def settimeout(self, t): self.sock.settimeout(t)

    def _read(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk: raise WSClosed(1006, "coupée")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _frame(self, payload, opcode=1):
        n = len(payload)
        head = bytes([0x80 | opcode])
        if n < 126: head += bytes([0x80 | n])
        elif n < 65536: head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else: head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def send(self, text): self._frame(text.encode("utf-8"))

    def recv(self):
        """Prochain message texte. Lève socket.timeout si rien n'arrive, WSClosed si fermé."""
        data = b""
        while True:
            b0, b1 = self._read(2)
            op, n = b0 & 0x0F, b1 & 0x7F
            if n == 126: n = struct.unpack(">H", self._read(2))[0]
            elif n == 127: n = struct.unpack(">Q", self._read(8))[0]
            mask = self._read(4) if b1 & 0x80 else None
            payload = self._read(n)
            if mask: payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if op == 8:
                code = struct.unpack(">H", payload[:2])[0] if len(payload) >= 2 else 1005
                raise WSClosed(code, payload[2:].decode("utf-8", "replace"))
            if op == 9: self._frame(payload, 10); continue
            if op == 10: continue
            data += payload
            if b0 & 0x80: return data.decode("utf-8")

    def close(self):
        try: self._frame(struct.pack(">H", 1000), 8)
        except Exception: pass
        try: self.sock.close()
        except Exception: pass
