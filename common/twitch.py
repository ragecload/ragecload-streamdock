"""Points de chaîne Twitch : quand un spectateur échange une récompense, l'app lance l'action choisie.

- Connexion par « code d'appareil » (twitch.tv/activate) : aucun mot de passe ne passe par l'app.
- Réception en direct par EventSub WebSocket : rien à héberger, l'app doit simplement tourner pendant le stream.
- Les récompenses créées depuis l'app sont « gérables » : l'échange est marqué traité si l'action réussit,
  et les points sont rendus au spectateur si elle échoue. Elles peuvent aussi être mises en pause.

Il faut un Client ID Twitch (application de type « Public » créée sur https://dev.twitch.tv/console/apps).
"""
import json, os, socket, threading, time, urllib.error, urllib.parse, urllib.request

import ws

# Client ID intégré à l'app publique (vide : chacun saisit le sien dans l'app).
DEFAULT_CLIENT_ID = ""

ID_URL = os.environ.get("TWITCH_ID_URL", "https://id.twitch.tv")
API_URL = os.environ.get("TWITCH_API_URL", "https://api.twitch.tv")
WS_URL = os.environ.get("TWITCH_WS_URL", "wss://eventsub.wss.twitch.tv/ws")
SCOPES = "channel:read:redemptions channel:manage:redemptions"
EVENT = "channel.channel_points_custom_reward_redemption.add"


class TwitchError(Exception):
    pass


def _http(method, url, data=None, headers=None, form=False):
    """Renvoie (statut, json)."""
    body = None
    headers = dict(headers or {})
    if data is not None:
        if form:
            body = urllib.parse.urlencode(data).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            body = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, body, headers, method=method)
    ctx = ws.ssl_context() if url.startswith("https") else None
    try:
        with urllib.request.urlopen(req, timeout=10, context=ctx) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read()
        try: return e.code, json.loads(raw) if raw else {}
        except ValueError: return e.code, {"message": raw.decode("utf-8", "replace")[:200]}
    except (urllib.error.URLError, OSError) as e:
        raise TwitchError(f"Twitch injoignable ({getattr(e, 'reason', e)})")


def _msg(j, default):
    m = (j or {}).get("message") or default
    if "partner or affiliate" in m: return "Les points de chaîne sont réservés aux chaînes Affiliées ou Partenaires"
    return m


class Twitch:
    """conf : dictionnaire cfg["twitch"] (modifié sur place) ; save() l'enregistre ; lock protège cfg.
    on_redeem(event) est appelé dans un fil à part pour chaque échange reçu."""

    def __init__(self, conf, save, lock, on_redeem):
        self.conf, self.save, self.lock, self.on_redeem = conf, save, lock, on_redeem
        self.device = None          # connexion en cours : {user_code, uri, expires}
        self.login_error = ""
        self.connected = False      # EventSub actif
        self.error = ""
        self.events = []            # derniers échanges (pour l'interface)
        self._seen = []             # identifiants de messages déjà traités
        self._stop = threading.Event()
        self._thread = None
        self._sock = None
        self._rewards = None        # cache de la liste des récompenses

    # ------------------------------------------------------------ état
    @property
    def client_id(self): return (self.conf.get("client_id") or DEFAULT_CLIENT_ID).strip()

    @property
    def logged_in(self): return bool(self.conf.get("access_token") and self.conf.get("user_id"))

    def status(self):
        return {"client_id": self.client_id, "builtin_client": bool(DEFAULT_CLIENT_ID) and not self.conf.get("client_id"),
                "login": self.conf.get("login", "") if self.logged_in else "",
                "connected": self.connected, "error": self.error,
                "device": self.device, "login_error": self.login_error,
                "paused": bool(self.conf.get("paused")),
                "rules": self.conf.get("rules", []), "events": self.events[-15:][::-1]}

    # ------------------------------------------------------------ connexion au compte (code d'appareil)
    def start_login(self):
        if not self.client_id: raise TwitchError("Renseigne d'abord le Client ID Twitch")
        st, j = _http("POST", f"{ID_URL}/oauth2/device", {"client_id": self.client_id, "scopes": SCOPES}, form=True)
        if st != 200:
            raise TwitchError(_msg(j, f"Twitch a refusé la connexion ({st})") +
                              (" — vérifie le Client ID et que l'application est de type « Public »" if st in (400, 401) else ""))
        self.device = {"user_code": j["user_code"], "uri": j["verification_uri"],
                       "expires": time.time() + int(j.get("expires_in", 1800))}
        self.login_error = ""
        threading.Thread(target=self._poll_login, args=(j["device_code"], int(j.get("interval", 5)), self.device),
                         daemon=True).start()
        return self.device

    def cancel_login(self): self.device = None

    def _poll_login(self, device_code, interval, dev):
        while self.device is dev and time.time() < dev["expires"]:
            time.sleep(interval)
            if self.device is not dev: return
            try:
                st, j = _http("POST", f"{ID_URL}/oauth2/token", {
                    "client_id": self.client_id, "scopes": SCOPES, "device_code": device_code,
                    "grant_type": "urn:ietf:params:oauth:grant-type:device_code"}, form=True)
            except TwitchError:
                continue
            if st == 200:
                try: self._set_tokens(j); self._whoami()
                except TwitchError as e:
                    self.login_error, self.device = str(e), None; return
                self.device = None
                self.restart()
                return
            m = (j or {}).get("message", "")
            if m == "slow_down": interval += 5
            elif m != "authorization_pending":
                self.login_error = "Connexion refusée ou expirée" if m in ("access_denied", "expired_token", "invalid device code") else _msg(j, "Connexion refusée")
                self.device = None
                return
        if self.device is dev:
            self.device, self.login_error = None, "Code expiré : recommence"

    def _set_tokens(self, j):
        with self.lock:
            self.conf["access_token"] = j["access_token"]
            if j.get("refresh_token"): self.conf["refresh_token"] = j["refresh_token"]
            self.save()

    def _whoami(self):
        st, j = _http("GET", f"{ID_URL}/oauth2/validate", headers={"Authorization": f"OAuth {self.conf['access_token']}"})
        if st != 200: raise TwitchError("Jeton Twitch refusé")
        with self.lock:
            self.conf["user_id"], self.conf["login"] = j["user_id"], j.get("login", "")
            self.save()

    def logout(self):
        tok = self.conf.get("access_token")
        self.stop()
        with self.lock:
            for k in ("access_token", "refresh_token", "user_id", "login"): self.conf.pop(k, None)
            self.save()
        self._rewards, self.error = None, ""
        if tok and self.client_id:
            try: _http("POST", f"{ID_URL}/oauth2/revoke", {"client_id": self.client_id, "token": tok}, form=True)
            except TwitchError: pass

    def _refresh(self):
        rt = self.conf.get("refresh_token")
        if not rt: raise TwitchError("Session Twitch expirée : reconnecte-toi")
        st, j = _http("POST", f"{ID_URL}/oauth2/token", {"client_id": self.client_id, "grant_type": "refresh_token",
                                                        "refresh_token": rt}, form=True)
        if st != 200:
            with self.lock:
                self.conf.pop("access_token", None); self.save()
            raise TwitchError("Session Twitch expirée : reconnecte-toi")
        self._set_tokens(j)

    # ------------------------------------------------------------ API Helix
    def api(self, method, path, params=None, data=None):
        if not self.logged_in: raise TwitchError("Pas connecté à Twitch")
        url = f"{API_URL}/helix/{path}" + ("?" + urllib.parse.urlencode(params) if params else "")
        for attempt in (0, 1):
            st, j = _http(method, url, data, {"Client-Id": self.client_id,
                                              "Authorization": f"Bearer {self.conf.get('access_token', '')}"})
            if st == 401 and attempt == 0:
                self._refresh(); continue
            if st >= 400: raise TwitchError(_msg(j, f"Twitch : erreur {st}"))
            return j

    def rewards(self, force=False):
        """Récompenses de la chaîne : [{id, title, cost, manageable, paused}]."""
        if self._rewards is not None and not force: return self._rewards
        uid = self.conf["user_id"] if self.logged_in else None
        everything = self.api("GET", "channel_points/custom_rewards", {"broadcaster_id": uid}).get("data", [])
        mine = {r["id"] for r in self.api("GET", "channel_points/custom_rewards",
                                          {"broadcaster_id": uid, "only_manageable_rewards": "true"}).get("data", [])}
        self._rewards = sorted(({"id": r["id"], "title": r["title"], "cost": r.get("cost", 0), "manageable": r["id"] in mine,
                                 "paused": bool(r.get("is_paused")), "enabled": r.get("is_enabled", True)}
                                for r in everything), key=lambda r: (r["cost"], r["title"].lower()))
        return self._rewards

    def create_reward(self, title, cost):
        j = self.api("POST", "channel_points/custom_rewards", {"broadcaster_id": self.conf["user_id"]},
                     {"title": title, "cost": cost, "is_paused": bool(self.conf.get("paused"))})
        self._rewards = None
        return j["data"][0]["id"]

    def delete_reward(self, rid):
        self.api("DELETE", "channel_points/custom_rewards", {"broadcaster_id": self.conf["user_id"], "id": rid})
        self._rewards = None

    def set_paused(self, paused):
        """Pause : les récompenses créées par l'app sont mises en pause sur Twitch (les autres sont ignorées)."""
        with self.lock:
            self.conf["paused"] = bool(paused); self.save()
        errors = []
        if self.logged_in:
            ids = {r.get("reward_id") for r in self.conf.get("rules", [])}
            try:
                for r in self.rewards(force=True):
                    if r["manageable"] and r["id"] in ids and r["paused"] != bool(paused):
                        try: self.api("PATCH", "channel_points/custom_rewards", {"broadcaster_id": self.conf["user_id"],
                                                                                  "id": r["id"]}, {"is_paused": bool(paused)})
                        except TwitchError as e: errors.append(str(e))
            except TwitchError as e:
                errors.append(str(e))
            self._rewards = None
        return errors

    def finish(self, event, ok):
        """Échange d'une récompense gérable : traité si l'action a réussi, sinon points rendus."""
        try:
            self.api("PATCH", "channel_points/custom_rewards/redemptions",
                     {"broadcaster_id": self.conf["user_id"], "reward_id": event["reward"]["id"], "id": event["id"]},
                     {"status": "FULFILLED" if ok else "CANCELED"})
            return True
        except (TwitchError, KeyError):
            return False

    # ------------------------------------------------------------ réception en direct (EventSub WebSocket)
    def restart(self):
        self.stop()
        if not (self.client_id and self.logged_in): return
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(self._stop,), daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        s, self._sock = self._sock, None
        if s: s.close()
        self.connected = False

    def _run(self, stop):
        delay, url = 2, None
        while not stop.is_set():
            try:
                url = self._session(stop, url)
                delay = 2
            except TwitchError as e:
                self.error, self.connected, url = str(e), False, None
                if not self.logged_in: return            # session expirée : il faut se reconnecter
            except (OSError, ws.WSClosed, ValueError, KeyError) as e:
                self.connected, url = False, None
                if not stop.is_set(): self.error = f"Connexion à Twitch perdue, nouvel essai… ({e})"
            if stop.is_set(): return
            if url: continue                               # reconnexion demandée par Twitch : immédiate
            stop.wait(delay)
            delay = min(delay * 2, 60)

    def _session(self, stop, reconnect_url):
        """Une connexion EventSub. Renvoie l'adresse de reconnexion si Twitch en demande une."""
        sock = ws.WebSocket(reconnect_url or f"{WS_URL}?keepalive_timeout_seconds=30", timeout=10)
        self._sock = sock
        try:
            welcome = json.loads(sock.recv())
            if welcome["metadata"]["message_type"] != "session_welcome": raise TwitchError("Réponse inattendue de Twitch")
            sess = welcome["payload"]["session"]
            keep = int(sess.get("keepalive_timeout_seconds") or 30)
            if not reconnect_url:   # nouvelle session : s'abonner (une reconnexion garde les abonnements)
                self.api("POST", "eventsub/subscriptions", data={
                    "type": EVENT, "version": "1", "condition": {"broadcaster_user_id": self.conf["user_id"]},
                    "transport": {"method": "websocket", "session_id": sess["id"]}})
            self.connected, self.error = True, ""
            sock.settimeout(keep + 10)
            while not stop.is_set():
                try: msg = json.loads(sock.recv())
                except socket.timeout: raise ws.WSClosed(0, "plus de nouvelles de Twitch")
                meta, payload = msg.get("metadata", {}), msg.get("payload", {})
                kind = meta.get("message_type")
                if kind == "session_reconnect":
                    return payload["session"]["reconnect_url"]
                if kind == "revocation":
                    raise TwitchError("Twitch a retiré l'autorisation : reconnecte-toi")
                if kind == "notification" and payload.get("subscription", {}).get("type") == EVENT:
                    mid = meta.get("message_id")
                    if mid in self._seen: continue
                    self._seen = (self._seen + [mid])[-200:]
                    threading.Thread(target=self.on_redeem, args=(payload["event"],), daemon=True).start()
            return None
        finally:
            sock.close()
            if self._sock is sock: self._sock = None
            self.connected = False

    def log(self, event, result):
        with self.lock:
            self.events = (self.events + [{"t": time.time(), "user": event.get("user_name") or event.get("user_login", "?"),
                                           "reward": (event.get("reward") or {}).get("title", "?"), "result": result}])[-50:]
