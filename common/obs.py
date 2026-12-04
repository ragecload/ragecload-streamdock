"""Pilotage d'OBS Studio par OBS WebSocket 5 (intégré à OBS 28 et plus).

OBS : Outils > Paramètres du serveur WebSocket > « Activer le serveur WebSocket » (port 4455 par défaut).
Client minimal sans dépendance : une connexion par commande, fermée aussitôt.
"""
import base64, hashlib, json, os, socket, struct, uuid

MEDIA_KINDS = ("ffmpeg_source", "vlc_source")


class OBSError(Exception):
    pass


class Client:
    def __init__(self, host="127.0.0.1", port=4455, password="", timeout=3):
        self.host, self.port, self.password, self.timeout = host or "127.0.0.1", int(port or 4455), password or "", timeout
        self.sock, self.buf = None, b""

    # ------------------------------------------------------------ WebSocket (RFC 6455), texte seulement
    def _read(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk: raise OBSError("OBS a fermé la connexion")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _send_frame(self, payload, opcode=1):
        head = bytes([0x80 | opcode])
        n = len(payload)
        if n < 126: head += bytes([0x80 | n])
        elif n < 65536: head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else: head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def _recv_msg(self):
        data = b""
        while True:
            b0, b1 = self._read(2)
            op, n = b0 & 0x0F, b1 & 0x7F
            if n == 126: n = struct.unpack(">H", self._read(2))[0]
            elif n == 127: n = struct.unpack(">Q", self._read(8))[0]
            mask = self._read(4) if b1 & 0x80 else None
            payload = self._read(n)
            if mask: payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if op == 8:   # fermeture : code éventuel
                code = struct.unpack(">H", payload[:2])[0] if len(payload) >= 2 else 0
                if code == 4009: raise OBSError("Mot de passe OBS incorrect")
                raise OBSError(f"OBS a refusé la connexion ({code} {payload[2:].decode('utf-8', 'replace')})".strip())
            if op == 9: self._send_frame(payload, 10); continue   # ping -> pong
            if op == 10: continue
            data += payload
            if b0 & 0x80: return json.loads(data.decode("utf-8"))

    def _send(self, op, d): self._send_frame(json.dumps({"op": op, "d": d}).encode("utf-8"))

    # ------------------------------------------------------------ protocole OBS
    def __enter__(self):
        try:
            self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        except OSError:
            raise OBSError(f"OBS injoignable sur {self.host}:{self.port} (OBS ouvert ? serveur WebSocket activé ?)")
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET / HTTP/1.1\r\nHost: {self.host}:{self.port}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
                           f"Sec-WebSocket-Protocol: obswebsocket.json\r\n\r\n").encode())
        while b"\r\n\r\n" not in self.buf:
            chunk = self.sock.recv(4096)
            if not chunk: raise OBSError("Réponse invalide : est-ce bien le serveur WebSocket d'OBS ?")
            self.buf += chunk
        head, self.buf = self.buf.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise OBSError("Réponse invalide : est-ce bien le serveur WebSocket d'OBS ?")
        hello = self._recv_msg()
        ident = {"rpcVersion": 1, "eventSubscriptions": 0}
        auth = (hello.get("d") or {}).get("authentication")
        if auth:
            if not self.password: raise OBSError("OBS demande un mot de passe")
            secret = base64.b64encode(hashlib.sha256((self.password + auth["salt"]).encode()).digest()).decode()
            ident["authentication"] = base64.b64encode(
                hashlib.sha256((secret + auth["challenge"]).encode()).digest()).decode()
        self._send(1, ident)
        msg = self._recv_msg()
        if msg.get("op") != 2: raise OBSError("Identification OBS refusée")
        return self

    def __exit__(self, *a):
        try:
            self._send_frame(struct.pack(">H", 1000), 8)
        except Exception:
            pass
        try: self.sock.close()
        except Exception: pass

    def call(self, request_type, data=None):
        rid = uuid.uuid4().hex
        self._send(6, {"requestType": request_type, "requestId": rid, "requestData": data or {}})
        while True:
            msg = self._recv_msg()
            d = msg.get("d") or {}
            if msg.get("op") == 7 and d.get("requestId") == rid:
                st = d.get("requestStatus") or {}
                if not st.get("result"):
                    raise OBSError(st.get("comment") or f"OBS : échec de {request_type} (code {st.get('code')})")
                return d.get("responseData") or {}


# ---------------------------------------------------------------- actions des touches
def _scene_item(c, scene, source):
    """Identifiant de la source dans la scène, ou None si elle n'y est pas."""
    try:
        return c.call("GetSceneItemId", {"sceneName": scene, "sourceName": source})["sceneItemId"]
    except OBSError:
        return None

def play_media(settings, name):
    """Rend la source média visible dans la scène en cours (si elle y est) puis la relance depuis le début."""
    with Client(**settings) as c:
        scene = c.call("GetCurrentProgramScene").get("currentProgramSceneName")
        item = _scene_item(c, scene, name) if scene else None
        if item is not None:
            c.call("SetSceneItemEnabled", {"sceneName": scene, "sceneItemId": item, "sceneItemEnabled": True})
        c.call("TriggerMediaInputAction", {"inputName": name,
                                           "mediaAction": "OBS_WEBSOCKET_MEDIA_INPUT_ACTION_RESTART"})

def set_scene(settings, name):
    with Client(**settings) as c:
        c.call("SetCurrentProgramScene", {"sceneName": name})

def toggle_source(settings, name):
    """Affiche / masque une source dans la scène en cours. Renvoie True si elle est maintenant visible."""
    with Client(**settings) as c:
        scene = c.call("GetCurrentProgramScene").get("currentProgramSceneName")
        item = _scene_item(c, scene, name)
        if item is None: raise OBSError(f"« {name} » n'est pas dans la scène « {scene} »")
        on = not c.call("GetSceneItemEnabled", {"sceneName": scene, "sceneItemId": item})["sceneItemEnabled"]
        c.call("SetSceneItemEnabled", {"sceneName": scene, "sceneItemId": item, "sceneItemEnabled": on})
        return on

def lists(settings):
    """Scènes, sources média et toutes les sources : pour proposer les noms dans l'éditeur."""
    with Client(**settings) as c:
        scenes = [s["sceneName"] for s in reversed(c.call("GetSceneList").get("scenes", []))]
        inputs = c.call("GetInputList").get("inputs", [])
        version = c.call("GetVersion").get("obsVersion", "")
    return {"scenes": scenes, "media": [i["inputName"] for i in inputs if i.get("inputKind") in MEDIA_KINDS],
            "sources": sorted({i["inputName"] for i in inputs} | set(scenes), key=str.lower), "version": version}
