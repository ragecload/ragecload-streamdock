#!/usr/bin/env python3
"""Pilote local + interface web pour Mirabox Stream Dock 293S (USB 5548:6670).

Aucun logiciel tiers : parle directement au périphérique en HID.
Lancer :  .venv/bin/python streamdock.py   puis ouvrir http://127.0.0.1:8765
"""
import base64, hashlib, hmac, io, json, os, queue, secrets, shlex, subprocess, sys, threading, time, uuid
from urllib.parse import urlsplit, parse_qs
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import socket

if sys.platform.startswith("linux"):
    try: import hidraw as hid          # Linux : accès direct /dev/hidraw (règle udev fournie)
    except ImportError: import hid
else:
    import hid
from PIL import Image, ImageDraw, ImageFont

import widgets
import obs
import sound
import twitch
import autostart
import plat
from plat import accessibility_ok, find_app, file_icon, display_name, system_idle

VID, PID = 0x5548, 0x6670
HERE = os.environ.get("RESOURCEPATH") or getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("STREAMDOCK_DATA") or plat.DATA
CONFIG = os.path.join(DATA, "config.json")
ICONS = os.path.join(DATA, "icons")
SOUNDS = os.path.join(DATA, "sounds")

# Disposition physique : 3 lignes x 5 colonnes de touches + 3 petits écrans à droite.
# Numéro matériel de la touche en (ligne, colonne) : relevé sur l'appareil.
ROWS, COLS = 3, 5
def hw_key(row, col): return 13 - 3 * col + row
GRID = [hw_key(r, c) for r in range(ROWS) for c in range(COLS)]  # ordre visuel
SIDE = [16, 17, 18]                                              # haut -> bas
BACK = GRID[0]                                                   # touche « Retour » dans un dossier
KEY_PX, SIDE_PX = 85, 80

FONT_PATHS = plat.FONT_PATHS
EMOJI_FONT = plat.EMOJI_FONT


def font(size):
    for p in FONT_PATHS:
        try: return ImageFont.truetype(p, size)
        except OSError: pass
    try: return ImageFont.load_default(size)   # aucune police trouvée (Linux minimal)
    except TypeError: return ImageFont.load_default()


# ---------------------------------------------------------------- configuration
def default_config():
    return {"brightness": 70, "page": "main",
            "pages": {"main": {"keys": {}}}}

lock = threading.RLock()

def load_config():
    try:
        with open(CONFIG, encoding="utf-8") as f: return json.load(f)
    except (OSError, ValueError): return default_config()

def save_config():
    tmp = CONFIG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f: json.dump(cfg, f, indent=2, ensure_ascii=False)
    os.replace(tmp, CONFIG)

os.makedirs(ICONS, exist_ok=True)
os.makedirs(SOUNDS, exist_ok=True)
os.environ["PATH"] = os.environ.get("PATH", "/usr/bin:/bin") + ":/opt/homebrew/bin:/usr/local/bin"
cfg = load_config()
tw = twitch.Twitch(cfg.setdefault("twitch", {}), save_config, lock, lambda e: on_redeem(e))
cfg["side"] = widgets.normalize(cfg.get("side"))

if not cfg.get("bg_black"):
    # Le fond par défaut est passé de gris très foncé à noir : les touches restées sur l'ancien défaut suivent.
    for pg in cfg["pages"].values():
        for k in pg["keys"].values():
            for st in (k, k.get("alt") or {}):
                if (st.get("bg") or "").lower() == "#1e1e1e": st["bg"] = "#000000"
    cfg["bg_black"] = True
    save_config()


# ---------------------------------------------------------------- rendu image
def hex_rgb(h, default=(30, 30, 30)):
    try:
        h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except Exception: return default

_cache = {}

def render(key, size):
    ck = (json.dumps(key, sort_keys=True), size)
    if ck not in _cache:
        if len(_cache) > 300: _cache.clear()
        _cache[ck] = _render(key, size)
    return _cache[ck]

_icons = {}

def load_icon(name):
    """Image d'une touche. Si elle a un fond uni opaque tout autour (ex. symbole blanc sur fond noir),
    ce fond devient transparent pour laisser voir la couleur de fond choisie pour la touche."""
    if name not in _icons:
        try: im = Image.open(os.path.join(ICONS, name)).convert("RGBA")
        except OSError: return None
        _icons[name] = _key_out_border(im)
    return _icons[name].copy()

def _key_out_border(im):
    from PIL import ImageChops
    if im.getchannel("A").getextrema()[0] < 250: return im          # déjà transparente
    rgb = im.convert("RGB"); w, h = rgb.size
    border = [rgb.getpixel((x, y)) for x in range(0, w, max(1, w // 16)) for y in (0, h - 1)] + \
             [rgb.getpixel((x, y)) for y in range(0, h, max(1, h // 16)) for x in (0, w - 1)]
    key = border[0]
    if any(max(abs(a - b) for a, b in zip(px, key)) > 12 for px in border): return im   # bord non uni
    diff = ImageChops.difference(rgb, Image.new("RGB", rgb.size, key))
    r, g, b = diff.split()
    d = ImageChops.lighter(ImageChops.lighter(r, g), b)
    alpha = d.point(lambda v: 0 if v < 16 else 255 if v > 64 else (v - 16) * 255 // 48)
    # Les pixels à moitié transparents (bords adoucis) gardent la couleur du symbole, pas celle du fond.
    out = rgb.copy(); out.putalpha(alpha)
    return out

def _render_folder(k, size):
    """Touche dossier : aperçu des touches qu'il contient (3 x 3) + son nom."""
    bg = hex_rgb(k.get("bg", "#000000"))
    im = Image.new("RGB", (size, size), bg)
    d = ImageDraw.Draw(im)
    panel = tuple(min(255, c + 34) for c in bg)
    d.rounded_rectangle((9, 5, size - 9, 66), radius=11, fill=panel)
    cell, gap = 18, 4
    x0 = (size - 3 * cell - 2 * gap) // 2
    for i in range(9):
        x, y = x0 + (i % 3) * (cell + gap), 9 + (i // 3) * (cell + gap)
        sub = k["_thumbs"][i] if i < len(k["_thumbs"]) else None
        if sub:
            mini = render(sub, KEY_PX).resize((cell, cell), Image.LANCZOS)
            m = Image.new("L", (cell, cell), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, cell - 1, cell - 1), 4, fill=255)
            im.paste(mini, (x, y), m)
        else:
            d.rounded_rectangle((x, y, x + cell - 1, y + cell - 1), 4, fill=tuple(min(255, c + 14) for c in panel))
    name = "" if k.get("hide_label") else (k.get("label") or "Dossier").split("\n")[0]
    if name: d.text((size / 2, size - 4), name, font=font(13 if len(name) <= 10 else 11),
           fill=hex_rgb(k.get("fg", "#ffffff"), (255, 255, 255)), anchor="md")
    return im

def _render_back(size):
    im = Image.new("RGB", (size, size), (44, 44, 46))
    d = ImageDraw.Draw(im)
    cx, cy = size / 2 - 2, size / 2 - 8
    d.line([(cx + 9, cy - 16), (cx - 7, cy), (cx + 9, cy + 16)], fill=(255, 255, 255), width=6, joint="curve")
    d.text((size / 2, size - 6), "Retour", font=font(13), fill=(200, 200, 205), anchor="md")
    return im

def _render(key, size):
    """Image PIL RGB size x size pour la config d'une touche."""
    k = key or {}
    if k.get("back"): return _render_back(size)
    if "_thumbs" in k: return _render_folder(k, size)
    im = Image.new("RGB", (size, size), hex_rgb(k.get("bg", "#000000")))
    label = "" if k.get("hide_label") else (k.get("label") or "").strip()   # texte décoché : gardé mais pas affiché
    icon_box = size if not label else int(size * 0.68)
    pic = None
    if k.get("icon"):
        pic = load_icon(k["icon"])
    elif k.get("emoji"):
        try:
            ef = ImageFont.truetype(EMOJI_FONT, plat.EMOJI_SIZE)
            pic = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
            ImageDraw.Draw(pic).text((100, 100), k["emoji"], font=ef, anchor="mm", embedded_color=True)
            pic = pic.crop(pic.getbbox() or (0, 0, 200, 200))
        except OSError: pic = None
    if pic:
        m = icon_box - (6 if label else 0)
        if k.get("icon") and not label and k.get("fill", True):
            m = size
        pic.thumbnail((m, m), Image.LANCZOS)
        im.paste(pic, ((size - pic.width) // 2, (icon_box - pic.height) // 2 + (0 if label else 0)), pic)
    if label:
        d = ImageDraw.Draw(im)
        fg = hex_rgb(k.get("fg", "#ffffff"), (255, 255, 255))
        lines = label.split("\n")[:3]
        if not pic:  # texte seul : grand et centré
            fs = 26 if max(len(l) for l in lines) <= 5 else 18 if max(len(l) for l in lines) <= 8 else 13
            f = font(fs)
            d.multiline_text((size / 2, size / 2), "\n".join(lines), font=f, fill=fg, anchor="mm", align="center", spacing=2)
        else:
            f = font(13 if len(lines[0]) <= 10 else 11)
            d.text((size / 2, size - 4), lines[0], font=f, fill=fg, anchor="md")
    return im

def to_device_jpeg(im):
    im = im.rotate(90)  # l'écran est monté tourné d'un quart de tour
    buf = io.BytesIO(); im.save(buf, "JPEG", quality=90); return buf.getvalue()

_png = {}
def to_png_b64(im):
    if id(im) not in _png or _png[id(im)][0] is not im:
        if len(_png) > 300: _png.clear()
        buf = io.BytesIO(); im.save(buf, "PNG")
        _png[id(im)] = (im, base64.b64encode(buf.getvalue()).decode())
    return _png[id(im)][1]


def side_images():
    """Les 3 images de la colonne de droite (widgets ou images fixes)."""
    # Les zones « image fixe » sont rendues AVANT de prendre le verrou des widgets :
    # sinon interblocage avec state() qui tient `lock` en attendant ce verrou.
    with lock:
        segs = list(cfg["side"])
        empty = {"bg": "#%02x%02x%02x" % widgets.BG}  # zone vide : même fond que les widgets
        statics = [render(key_cfg(hw) or empty, SIDE_PX) for hw in SIDE]
    return widgets.render_column(segs, lambda slot: statics[slot])

def face(k):
    """Ce qui est affiché / exécuté : l'état 2 d'une touche à bascule quand elle est « activée »."""
    if k and k.get("alt") and k.get("on"): return k["alt"]
    return k

def key_action(k):
    """Action de l'état affiché ; l'état 2 sans action propre reprend celle de l'état 1."""
    f = face(k)
    if f is not k and not f.get("action"):
        return {"action": k.get("action"), "value": k.get("value")}
    return f

def is_folder(k):
    return bool(k) and k.get("action") == "folder" and k.get("value") in cfg["pages"]

def key_view(k, depth=0):
    """Ce qu'il faut dessiner : état affiché, et pour un dossier sans image l'aperçu de son contenu."""
    f = face(k)
    if is_folder(f) and not f.get("icon") and not f.get("emoji") and depth < 3:
        sub = cfg["pages"][f["value"]]["keys"]
        f = {**f, "_thumbs": [key_view(sub[str(hw)], depth + 1) for hw in GRID[1:] if str(hw) in sub][:9]}
    return f

def page_key(name, hw):
    """Touche `hw` de la page `name` ; dans un dossier, la 1re touche est toujours « Retour »."""
    pg = cfg["pages"].get(name) or {"keys": {}}
    if pg.get("parent") and hw == BACK:
        custom = pg.get("back_face") or cfg.get("back_face")   # apparence choisie : ce dossier, sinon tous
        return {**custom, "action": "back"} if custom else {"back": True, "action": "back"}
    return pg["keys"].get(str(hw))

def new_folder(parent, title):
    name = "dossier-" + uuid.uuid4().hex[:8]
    cfg["pages"][name] = {"keys": {}, "parent": parent, "title": title}
    return name

def delete_folder(name):
    """Supprime un dossier et les dossiers qu'il contient."""
    pg = cfg["pages"].pop(name, None)
    if not pg: return
    for k in pg["keys"].values():
        for st in (k, k.get("alt") or {}):
            if st.get("action") == "folder" and cfg["pages"].get(st.get("value"), {}).get("parent") == name:
                delete_folder(st["value"])

def rename_page(old, new):
    """Renomme une page (garde sa place dans la liste) et met à jour tout ce qui la désigne."""
    cfg["pages"] = {(new if n == old else n): pg for n, pg in cfg["pages"].items()}
    for pg in cfg["pages"].values():
        if pg.get("parent") == old: pg["parent"] = new
        for k in pg["keys"].values():
            for st in (k, k.get("alt") or {}):
                if st.get("action") == "page" and st.get("value") == old: st["value"] = new
    for r in (cfg.get("twitch") or {}).get("rules", []):   # récompenses qui appuient sur une touche de cette page
        if r.get("action") == "key_press" and str(r.get("value", "")).rpartition(":")[0] == old:
            r["value"] = f"{new}:{r['value'].rpartition(':')[2]}"
    if cfg["page"] == old: cfg["page"] = new

def free_slots(name):
    pg = cfg["pages"][name]
    return [hw for hw in GRID if str(hw) not in pg["keys"] and not (pg.get("parent") and hw == BACK)]

def folder_path(name):
    """Chemin page > dossier > sous-dossier, pour l'interface."""
    out = []
    while name in cfg["pages"]:
        out.insert(0, [name, cfg["pages"][name].get("title", name)])
        name = cfg["pages"][name].get("parent")
    return out

def has_live_widgets():
    return any(s["type"] != "static" for s in cfg["side"])


# ---------------------------------------------------------------- périphérique
TRANSITIONS = {"fade": "Fondu", "wave": "Vague (colonnes)", "rows": "Rideau (lignes)",
               "diagonal": "Diagonale", "center": "Depuis le centre", "random": "Dissolution (au hasard)",
               "none": "Aucune"}

class Dock(threading.Thread):
    PRE = b"CRT\x00\x00"

    def __init__(self):
        super().__init__(daemon=True)
        self.dev = None
        self.cmds = queue.Queue()
        self.connected = False
        self.pressed_at = {}  # hw key -> timestamp (pour l'UI)
        self.side_sent = [None] * 3
        self.key_sent = {}         # dernière image envoyée par touche (on ne renvoie que ce qui change)
        self.dark_manual = False   # écran éteint depuis le menu (ex. pendant un film)
        self.dark_idle = False     # écran éteint par inactivité
        self.last_press = time.time()
        self.sync_pause = 0        # après un appui, on laisse la musique le temps de changer d'état
        self.asleep = False        # ordinateur en veille / qui s'éteint : écran du Stream Dock noir

    @property
    def dark(self): return self.dark_manual or self.dark_idle or self.asleep

    def power_off(self, timeout=2.0):
        """Ordinateur qui s'éteint, se met en veille, ou app quittée : écran noir. Attend que ce soit fait."""
        if self.asleep: return
        if not self.dev: self.asleep = True; return
        ev = threading.Event(); self.cmds.put(("off", ev)); ev.wait(timeout)

    def power_on(self):
        """Réveil de l'ordinateur : l'écran revient."""
        self.cmds.put(("on",))

    def _off(self):
        self.asleep = True
        try:
            self._cmd(b"LIG", b"\x00\x00\x00"); self._cmd(b"CLE", b"\x00\x00\x00\xff"); self._cmd(b"STP")
        except Exception:
            pass

    def _on(self):
        self.asleep = False; self.dark_idle = False; self.last_press = time.time()
        self.key_sent = {}
        self._light(); self._push_all(clear=True)

    # -- bas niveau
    def _send(self, payload):
        if self.dev.write(b"\x00" + (payload + bytes(512))[:512]) < 0:
            raise OSError("écriture impossible")

    def _cmd(self, name, extra=b""): self._send(self.PRE + name + extra)

    def _image(self, hw, jpeg):
        self.key_sent[hw] = jpeg
        self._cmd(b"BAT", b"\x00\x00" + bytes([len(jpeg) >> 8, len(jpeg) & 255, hw]))
        for i in range(0, len(jpeg), 512): self._send(jpeg[i:i + 512])

    # -- API thread-safe
    def refresh_all(self): self.cmds.put(("all",))
    def change_page(self, old, fwd=None):
        """Affiche la page courante avec une transition (sens selon l'ordre des pages)."""
        names = list(cfg["pages"])
        if fwd is None: fwd = old not in names or names.index(cfg["page"]) >= names.index(old)
        self.cmds.put(("page", fwd))
    def refresh(self, hw): self.cmds.put(("key", hw))
    def brightness(self, v): self.cmds.put(("lig",))
    def set_dark(self, v):
        """Éteint / rallume l'écran à la main."""
        self.dark_manual = bool(v)
        if not v: self.dark_idle = False; self.last_press = time.time()
        self.cmds.put(("lig",))

    def _light(self):
        v = 0 if self.dark else max(0, min(100, cfg.get("brightness", 70)))
        self._cmd(b"LIG", b"\x00\x00" + bytes([v]))

    def _check_idle(self):
        mins = cfg.get("idle_minutes", 5)
        idle = min(system_idle(), time.time() - self.last_press)
        want = bool(mins) and idle >= mins * 60
        if want != self.dark_idle:
            self.dark_idle = want; self._light()

    def _sync_music(self):
        """Touches à bascule qui suivent l'état réel : état 2 quand la musique joue / quand le son est coupé."""
        with lock:
            page = cfg["pages"].get(cfg["page"]) or {"keys": {}}
            keys = [(hw, k) for hw, k in page["keys"].items() if k.get("alt") and k.get("sync") in SYNCS]
        widgets.stats.want_music_keys = any(k["sync"] == "music" for _, k in keys)
        widgets.stats.want_mute = any(k["sync"] == "mute" for _, k in keys)
        if not keys or time.time() < self.sync_pause: return
        for hw, k in keys:
            want = real_state(k, fresh=False)
            if want is not None and bool(k.get("on")) != want:
                k["on"] = want; self._push(int(hw))

    def _push_all(self, clear=False):
        if clear: self._cmd(b"CLE", b"\x00\x00\x00\xff")
        for hw in GRID: self._push(hw, stp=False)
        self.side_sent = [None] * 3
        self._push_side(stp=False)
        self._cmd(b"STP")

    def _push(self, hw, stp=True):
        if hw in SIDE: return self._push_side(stp)
        self._image(hw, to_device_jpeg(render(key_view(key_cfg(hw)), KEY_PX)))
        if stp: self._cmd(b"STP")

    def _set_light(self, v):
        self._cmd(b"LIG", b"\x00\x00" + bytes([max(0, min(100, int(round(v))))]))

    def _transition(self, forward=True, target=None):
        """Changement de page en douceur. Effet et durée réglables dans l'app."""
        mode = cfg.get("transition", "fade")
        dur = max(0.05, min(3.0, cfg.get("transition_ms", 500) / 1000))
        new = target or {hw: to_device_jpeg(render(key_view(key_cfg(hw)), KEY_PX)) for hw in GRID}
        todo = [hw for hw in GRID if new[hw] != self.key_sent.get(hw)]
        if self.dark or not todo or mode not in TRANSITIONS or mode == "none":
            for hw in todo: self._image(hw, new[hw])
            if target is None: self._push_side(stp=False)
            return self._cmd(b"STP")
        ease = lambda t: t * t * (3 - 2 * t)
        if mode == "fade":
            # Fondu enchaîné sur les touches seulement : la luminosité (globale) n'est pas touchée,
            # donc la colonne des widgets reste intacte. Un envoi complet prend ~0,4 s : peu d'images.
            def img(b):
                try: return Image.open(io.BytesIO(b)).convert("RGB")
                except Exception: return Image.new("RGB", (KEY_PX, KEY_PX), (0, 0, 0))
            old = {hw: img(self.key_sent.get(hw)) for hw in todo}
            nxt = {hw: img(new[hw]) for hw in todo}
            # Nombre d'images que la durée choisie permet (~28 ms par touche envoyée), fin pile à l'heure.
            start, per = time.time(), 0.028 * len(todo) + 0.01
            n = max(0, min(10, int(dur / per) - 1))
            for i in range(1, n + 1):
                if time.time() - start + 2 * per > dur: break   # en retard : on passe à l'image finale
                t0, a = time.time(), ease(i / (n + 1))
                for hw in todo:
                    buf = io.BytesIO(); Image.blend(old[hw], nxt[hw], a).save(buf, "JPEG", quality=80)
                    self._image(hw, buf.getvalue())
                self._cmd(b"STP")
                time.sleep(max(0, dur / (n + 1) - (time.time() - t0)))
            for hw in todo: self._image(hw, new[hw])
            self._cmd(b"STP")
            if target is None: self._push_side()
            return
        # Effets touche par touche : on regroupe les touches en étapes, envoyées l'une après l'autre.
        pos = {hw_key(r, c): (r, c) for r in range(ROWS) for c in range(COLS)}
        order = {
            "wave": lambda r, c: c if forward else COLS - 1 - c,
            "rows": lambda r, c: r,
            "diagonal": lambda r, c: (r + c) if forward else (r + COLS - 1 - c),
            "center": lambda r, c: abs(c - 2) + abs(r - 1),
            "random": None,
        }[mode]
        if order is None:
            import random
            steps = [[hw] for hw in random.sample(todo, len(todo))]
        else:
            groups = {}
            for hw in todo: groups.setdefault(order(*pos[hw]), []).append(hw)
            steps = [groups[k] for k in sorted(groups)]
        for st in steps:
            t0 = time.time()
            for hw in st: self._image(hw, new[hw])
            self._cmd(b"STP")
            time.sleep(max(0, dur / len(steps) - (time.time() - t0)))
        if target is None: self._push_side()

    def _preview_transition(self):
        """Bouton « Essayer » : la page passe au noir avec l'effet choisi, puis revient."""
        black = to_device_jpeg(Image.new("RGB", (KEY_PX, KEY_PX), (0, 0, 0)))
        self._transition(True, {hw: black for hw in GRID}); time.sleep(0.3)
        self._transition(False)

    def _push_side(self, stp=True):
        changed = False
        for i, im in enumerate(side_images()):
            j = to_device_jpeg(im)
            if j != self.side_sent[i]:
                self._image(SIDE[i], j); self.side_sent[i] = j; changed = True
        if stp and changed: self._cmd(b"STP")

    def _open(self):
        d = hid.device()
        if plat.NAME == "macos":
            d.open(VID, PID)
        else:  # Windows / Linux : plusieurs interfaces possibles, on prend celle du protocole (page 0xFFA0)
            found = hid.enumerate(VID, PID)
            if not found: raise OSError("Stream Dock non branché")
            best = next((x for x in found if x.get("usage_page") == 0xFFA0), found[0])
            d.open_path(best["path"])
        d.set_nonblocking(True)
        self.dev = d
        self._cmd(b"DIS"); self._cmd(b"LIG", b"\x00\x00\x00\x00")
        self._light()
        self._push_all(clear=True)
        self.connected = True
        print("Stream Dock connecté", flush=True)

    def run(self):
        last_ping = last_side = last_check = last_idle = 0
        while True:
            if not self.dev:
                try: self._open()
                except Exception:
                    self.connected = False; self.dev = None; time.sleep(2); continue
            try:
                while not self.cmds.empty():
                    c = self.cmds.get_nowait()
                    if c[0] == "all": self._push_all()
                    elif c[0] == "page": self._transition(c[1])
                    elif c[0] == "preview": self._preview_transition()
                    elif c[0] == "key": self._push(c[1])
                    elif c[0] == "lig": self._light()
                    elif c[0] == "off": self._off(); c[1].set()
                    elif c[0] == "on": self._on()
                if time.time() - last_idle >= 1:
                    last_idle = time.time()
                    self._check_idle(); self._sync_music()
                if not self.dark and has_live_widgets() and time.time() - last_side >= 1:
                    self._push_side(); last_side = time.time()
                if time.time() - last_check > 2:  # débranché ? (macOS ne le signale pas toujours)
                    last_check = time.time()
                    if not hid.enumerate(VID, PID): raise OSError("périphérique débranché")
                if time.time() - last_ping > 10:
                    self._cmd(b"CONNECT"); last_ping = time.time()
                r = self.dev.read(512)
                if r and bytes(r[:3]) == b"ACK" and len(r) > 9 and r[9]:
                    hw = r[9]
                    self.last_press = self.pressed_at[hw] = time.time()
                    if self.asleep:  # réveil manqué : l'appui rallume tout
                        self.dark_manual = False; self._on(); continue
                    if self.dark:  # écran éteint : l'appui le rallume seulement
                        self.dark_manual = self.dark_idle = False; self._light(); continue
                    threading.Thread(target=on_press, args=(hw,), daemon=True).start()
                elif not r:
                    time.sleep(0.01)
            except (OSError, ValueError) as e:
                print("Stream Dock déconnecté :", e, flush=True)
                try: self.dev.close()
                except Exception: pass
                self.dev = None; self.connected = False


def key_cfg(hw):
    with lock:
        if cfg["page"] not in cfg["pages"]: cfg["page"] = next(iter(cfg["pages"]))
        return page_key(cfg["page"], hw)


# ---------------------------------------------------------------- actions
# ---------------------------------------------------------------- glisser une app sur une touche
def key_from_file(path, old=None):
    """Config de touche « ouvrir » pour une app ou un fichier déposé (garde les couleurs existantes)."""
    # Le nom de l'app est gardé (listes, Twitch) mais pas affiché : le texte se coche dans l'éditeur.
    k = {"label": display_name(path)[:20], "hide_label": True, "action": "open", "value": path}
    for f in ("bg", "fg"):
        if old and old.get(f): k[f] = old[f]
    icon = file_icon(os.path.realpath(path))  # realpath : pas de flèche « alias » (ex. Safari)
    if icon:
        icon = icon.crop(icon.getbbox() or (0, 0, icon.width, icon.height))
        name = uuid.uuid4().hex + ".png"
        icon.save(os.path.join(ICONS, name)); k["icon"] = name
    return k


def run_action(k):
    t, v = k.get("action", "none"), (k.get("value") or "").strip()
    if t == "shell" and v: subprocess.Popen(v, shell=True, **({} if plat.NAME == "windows" else {"start_new_session": True}))
    elif t == "open" and v: plat.open_target(v)
    elif t == "hotkey" and v: plat.hotkey(v)
    elif t == "text" and v: plat.type_text(v)
    elif t == "volume_up": plat.volume_up()
    elif t == "volume_down": plat.volume_down()
    elif t == "play_pause": plat.play_pause()
    elif t == "next_track": plat.next_track()
    elif t == "prev_track": plat.prev_track()
    elif t == "mute": plat.toggle_mute()
    elif t in ("page", "folder") and v:
        with lock:
            old = cfg["page"]
            if v in cfg["pages"]:
                cfg["page"] = v; save_config()
        if v != old: dock.change_page(old, True if t == "folder" else None)
    elif t == "mic_mute": plat.audio_toggle(v, plat.INPUT)     # v : nom de l'appareil (vide = fifine)
    elif t == "out_mute": plat.audio_toggle(v, plat.OUTPUT)
    elif t == "sound" and v: sound.toggle(sound_path(v))
    elif t == "key_press" and v: press_key_ref(v)
    elif t == "obs_media" and v: obs.play_media(obs_settings(), v)
    elif t == "obs_scene" and v: obs.set_scene(obs_settings(), v)
    elif t == "obs_toggle" and v: obs.toggle_source(obs_settings(), v)
    elif t == "screen_off":   # un nouvel appui sur n'importe quelle touche rallume
        dock.set_dark(True)
    elif t == "back":
        with lock:
            old = cfg["page"]; parent = cfg["pages"].get(old, {}).get("parent")
            if parent in cfg["pages"]: cfg["page"] = parent; save_config()
        if cfg["page"] != old: dock.change_page(old, False)

def obs_settings():
    """Connexion à OBS (réglée dans l'éditeur d'une touche OBS)."""
    o = cfg.get("obs") or {}
    return {"host": o.get("host") or "127.0.0.1", "port": int(o.get("port") or 4455), "password": o.get("password") or ""}

SYNCS = ("music", "mute", "mic", "spk")

def real_state(k, fresh=True):
    """État réel suivi par une touche à bascule (True = état 2). fresh : relire maintenant."""
    st, s = widgets.stats, k.get("sync")
    if s == "music":
        if fresh: st.music = plat.now_playing(); st.forced = time.time()
        return bool(st.music)
    if s == "mute":
        if fresh: st.muted = plat.is_muted(); st.forced = time.time()
        return st.muted
    if s in ("mic", "spk"):   # CoreAudio : lecture instantanée
        try: return plat.audio_is_muted(key_action(k).get("value") or "", plat.INPUT if s == "mic" else plat.OUTPUT)
        except Exception: return None
    return None

# ---------------------------------------------------------------- Twitch : points de chaîne
TWITCH_ACTIONS = ("key_press", "sound", "obs_media", "obs_scene", "obs_toggle", "next_track", "hotkey", "text", "open")
NOT_PRESSABLE = ("folder", "back", "none", None, "")

def key_refs():
    """Touches de toutes les pages qu'une récompense peut « appuyer » : [réf « page:touche », page, libellé, action]."""
    out = []
    for name, pg in cfg["pages"].items():
        where = " › ".join(t for _, t in folder_path(name))
        for hw in GRID:
            k = pg["keys"].get(str(hw))
            if not k or (pg.get("parent") and hw == BACK) or k.get("action") in NOT_PRESSABLE: continue
            out.append([f"{name}:{hw}", where, (k.get("label") or "").split("\n")[0].strip(), k.get("action")])
    return out

def press_key_ref(ref):
    """Appuie sur une touche (de n'importe quelle page), comme sur le Stream Dock."""
    page, _, hw = str(ref).rpartition(":")
    with lock:
        k = (cfg["pages"].get(page) or {}).get("keys", {}).get(hw)
    if not k or k.get("action") in NOT_PRESSABLE: raise ValueError("Touche introuvable sur le Stream Dock (supprimée ?)")
    run_action(key_action(k))
    if k.get("alt"):   # touche à deux états : passe à l'autre, comme un vrai appui
        with lock:
            k["on"] = not k.get("on"); save_config()
        if page == cfg["page"]: dock.refresh(int(hw))

def on_redeem(event):
    """Un spectateur a échangé une récompense : lance l'action associée (s'il y en a une)."""
    rid = (event.get("reward") or {}).get("id")
    rule = next((r for r in tw.conf.get("rules", []) if r.get("reward_id") == rid), None)
    if not rule: return                       # récompense sans action dans l'app : rien à faire
    try:
        run_action({"action": rule.get("action"), "value": rule.get("value", "")})
        tw.log(event, "✓ " + rule.get("value", "") if rule.get("value") else "✓")
        tw.finish(event, True)
    except Exception as e:
        tw.log(event, f"⚠︎ {e}" + (" — points rendus" if tw.finish(event, False) else ""))

def twitch_rules(rules):
    out = []
    for r in (rules if isinstance(rules, list) else [])[:50]:
        if not isinstance(r, dict) or not r.get("reward_id") or r.get("action") not in TWITCH_ACTIONS: continue
        out.append({"reward_id": str(r["reward_id"])[:64], "reward_title": str(r.get("reward_title", ""))[:60],
                    "action": r["action"], "value": str(r.get("value", ""))[:500]})
    return out

def twitch_op(body):
    """Requêtes de l'éditeur Twitch. Renvoie un dict à ajouter à l'état, ou lève TwitchError."""
    op = body.get("op")
    if op == "client_id":
        cid = "".join(c for c in str(body.get("client_id", "")) if c.isalnum())[:64]
        if cid != tw.conf.get("client_id", ""):
            tw.logout()
            with lock:
                if cid: tw.conf["client_id"] = cid
                else: tw.conf.pop("client_id", None)
                save_config()
    elif op == "login": tw.start_login()
    elif op == "cancel": tw.cancel_login()
    elif op == "open":
        uri = (tw.device or {}).get("uri", "")
        if uri.startswith(("https://www.twitch.tv/", "https://id.twitch.tv/")): plat.open_target(uri)
    elif op == "dashboard":
        login = tw.conf.get("login", "")
        if login and all(c.isalnum() or c == "_" for c in login):
            plat.open_target(f"https://dashboard.twitch.tv/u/{login}/viewer-rewards/channel-points/rewards")
    elif op == "logout": tw.logout()
    elif op == "rules":
        with lock:
            tw.conf["rules"] = twitch_rules(body.get("rules")); save_config()
    elif op == "create":
        title = str(body.get("title", "")).strip()[:45]
        try: cost = max(1, int(body.get("cost") or 0))
        except (TypeError, ValueError): raise twitch.TwitchError("Coût invalide")
        if not title: raise twitch.TwitchError("Donne un nom à la récompense")
        return {"created": tw.create_reward(title, cost), "twitch_rewards": tw.rewards(force=True)}
    elif op == "delete_reward":
        tw.delete_reward(str(body.get("id", "")))
        with lock:
            tw.conf["rules"] = [r for r in tw.conf.get("rules", []) if r.get("reward_id") != body.get("id")]; save_config()
    elif op == "test":
        r = next((r for r in tw.conf.get("rules", []) if r.get("reward_id") == body.get("reward_id")), None)
        if r: run_action({"action": r["action"], "value": r.get("value", "")})
    if op in ("rewards", "create", "delete_reward") or (op == "rules" and body.get("with_rewards")):
        return {"twitch_rewards": tw.rewards(force=op != "rules")} if tw.logged_in else {}
    return {}

def sound_path(v):
    """Son importé (nom de fichier dans le dossier sounds) ou chemin complet tapé à la main."""
    v = os.path.expanduser(v.strip())
    return v if os.path.isabs(v) else os.path.join(SOUNDS, os.path.basename(v))

def sound_list():
    try: return sorted((f for f in os.listdir(SOUNDS) if f.lower().endswith(sound.EXTS)), key=str.lower)
    except OSError: return []

def save_sound(name, data):
    base, ext = os.path.splitext(os.path.basename(name or ""))
    if ext.lower() not in sound.EXTS: raise ValueError("Format non pris en charge (mp3, wav, m4a, ogg, flac…)")
    base = "".join(c for c in base if c.isalnum() or c in " -_.()'").strip(" .")[:60] or "son"
    raw = base64.b64decode(data.split(",", 1)[-1])
    if len(raw) > 25 * 1024 * 1024: raise ValueError("Fichier trop gros (25 Mo maximum)")
    name, i = base + ext.lower(), 2
    while os.path.exists(os.path.join(SOUNDS, name)):
        with open(os.path.join(SOUNDS, name), "rb") as f:
            if f.read() == raw: return name   # même fichier déjà importé
        name, i = f"{base} ({i}){ext.lower()}", i + 1
    with open(os.path.join(SOUNDS, name), "wb") as f: f.write(raw)
    return name

def on_press(hw):
    k = key_cfg(hw)
    if not k: return
    try: run_action(key_action(k))
    except Exception as e: print("Erreur action :", e, flush=True)
    if k.get("alt"):  # touche à bascule : passe à l'autre état
        with lock:
            k["on"] = not k.get("on"); save_config()
        dock.refresh(hw)   # retour immédiat à l'écran…
        if k.get("sync") in SYNCS:
            # …puis on relit l'état réel du lecteur / du son pour que l'icône ne se décale jamais.
            dock.sync_pause = time.time() + 10
            for _ in range(5):
                time.sleep(0.1 if k["sync"] in ("mic", "spk") else 0.25)
                real = real_state(k)
                if real is not None and real == bool(k.get("on")): break
            if real is not None and real != bool(k.get("on")):
                with lock: k["on"] = real; save_config()
                dock.refresh(hw)
            dock.sync_pause = 0


# ---------------------------------------------------------------- serveur web
def state():
    with lock:
        if cfg["page"] not in cfg["pages"]: cfg["page"] = next(iter(cfg["pages"]))
        page = cfg["pages"][cfg["page"]]
        o = obs_settings()
        return {"connected": dock.connected, "web_enabled": web_enabled(), "brightness": cfg.get("brightness", 70),
                "obs": {"host": o["host"], "port": o["port"], "has_password": bool(o["password"])},
                "screen_off": dock.dark, "idle_minutes": cfg.get("idle_minutes", 5),
                "transition": cfg.get("transition", "fade"), "transition_ms": cfg.get("transition_ms", 500),
                "transitions": TRANSITIONS,
                "page": cfg["page"], "pages": [n for n, pg in cfg["pages"].items() if not pg.get("parent")],
                "path": folder_path(cfg["page"]), "back": BACK if page.get("parent") else None,
                "back_face": {"folder": page.get("back_face"), "all": cfg.get("back_face")},
                "grid": GRID, "side": SIDE, "keys": page["keys"],
                "previews": {**{str(hw): to_png_b64(render(key_view(page_key(cfg["page"], hw)), KEY_PX)) for hw in GRID},
                             **{str(hw): to_png_b64(im) for hw, im in zip(SIDE, side_images())}},
                "faces": {hw: [to_png_b64(render(key_view(dict(k, on=False)), KEY_PX)),
                               to_png_b64(render(key_view(dict(k, on=True)), KEY_PX))]
                          for hw, k in page["keys"].items() if k.get("alt")},
                "side_layout": cfg["side"],
                "widget_types": {k: v for k, v in widgets.TYPES.items()},
                "widget_bg": "#%02x%02x%02x" % widgets.BG, "sounds": sound_list(), "twitch": tw.status(), "key_refs": key_refs(),
                "pressed": {str(k): t for k, t in dock.pressed_at.items() if time.time() - t < 1.5}}

def key_fields(body):
    """Champs d'une touche (ou d'un état) envoyés par l'interface ; enregistre l'image importée."""
    k = {f: body.get(f) for f in ("label", "bg", "fg", "emoji", "action", "value", "icon") if body.get(f) not in (None, "")}
    if body.get("hide_label") and k.get("label"): k["hide_label"] = True
    if body.get("icon_data"):
        raw = base64.b64decode(body["icon_data"].split(",", 1)[-1])
        Image.open(io.BytesIO(raw)).verify()
        name = uuid.uuid4().hex + ".png"
        Image.open(io.BytesIO(raw)).convert("RGBA").save(os.path.join(ICONS, name))
        k["icon"] = name
    return k

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def _is_local(self):
        return self.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1")

    def _local_only(self):
        # Protection simple contre les requêtes venant d'autres sites (CSRF / DNS rebinding).
        host = (self.headers.get("Host") or "").split(":")[0]
        origin = self.headers.get("Origin")
        if not self._is_local():   # depuis le réseau local : option activée + code d'accès validé
            if not lan_enabled(): return False
            if origin and origin.split("//")[-1] != (self.headers.get("Host") or ""): return False
            return self._has_lan_cookie()
        ok_hosts = {"127.0.0.1", "localhost"}
        if host not in ok_hosts: return False
        if origin and origin.split("//")[-1].split(":")[0] not in ok_hosts: return False
        if web_enabled(): return True
        # Accès navigateur coupé : seule la fenêtre de l'app (qui a le jeton) passe.
        return self._has_token()

    def _has_lan_cookie(self):
        want = lan_session()
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "sdlan" and want and secrets.compare_digest(v, want): return True
        return False

    def _login(self):
        """Saisie du code d'accès depuis le réseau local (essais limités)."""
        ip = self.client_address[0]
        now = time.time()
        fails = [t for t in _lan_fails.get(ip, []) if now - t < 300]
        if len(fails) >= 8: return self._json({"error": "Trop d'essais : réessaie dans quelques minutes."}, 429)
        n = int(self.headers.get("Content-Length") or 0)
        try: code = str(json.loads(self.rfile.read(n) or b"{}").get("code", ""))
        except ValueError: code = ""
        code = code.upper().replace("-", "").replace(" ", "")
        if lan_enabled() and code and secrets.compare_digest(code, lan_code().replace("-", "")):
            _lan_fails.pop(ip, None)
            b = b'{"ok": true}'
            self.send_response(200); self.send_header("Content-Type", "application/json")
            self.send_header("Set-Cookie", f"sdlan={lan_session()}; Path=/; HttpOnly; SameSite=Strict; Max-Age=31536000")
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b); return
        _lan_fails[ip] = fails + [now]; time.sleep(1)
        self._json({"error": "Code incorrect"}, 403)

    def _settings(self, body):
        """Fenêtre Réglages : démarrage auto et accès (seulement depuis cet ordinateur). Renvoie l'état des accès."""
        local = self._is_local()
        if any(k in body for k in ("autostart", "web", "lan", "new_code", "port")) and not local:
            raise ValueError("Réglage modifiable seulement sur l'ordinateur du Stream Dock")
        if "autostart" in body:
            err = autostart.set_enabled(bool(body["autostart"]))
            if err: raise ValueError(err)
        if "web" in body: set_web_enabled(bool(body["web"]))
        if "port" in body:
            err = set_port(body["port"])
            if err: raise ValueError(err)
        if body.get("new_code"): new_lan_code()
        if "lan" in body and bool(body["lan"]) != lan_enabled():
            on = bool(body["lan"])
            with lock: cfg["lan_enabled"] = on; save_config()
            if on: lan_code()
            # Le port est rouvert (autre adresse d'écoute) juste après la réponse.
            threading.Thread(target=lambda: (time.sleep(0.3), set_lan_enabled(on)), daemon=True).start()
        out = {"local": local, "autostart": autostart.enabled(), "autostart_available": autostart.available(),
               "web": web_enabled(), "lan": lan_enabled(), "port": PORT, "default_port": DEFAULT_PORT}
        if local and lan_enabled(): out.update(lan_url=lan_url(), lan_code=lan_code())
        return out

    def _send_html(self, name):
        b = open(os.path.join(HERE, name), "rb").read()
        self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def _has_token(self):
        q = parse_qs(urlsplit(self.path).query).get("token", [""])[0]
        if q and secrets.compare_digest(q, TOKEN): return True
        h = self.headers.get("X-Token") or ""
        if h and secrets.compare_digest(h, TOKEN): return True
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "sdtoken" and secrets.compare_digest(v, TOKEN): return True
        return False

    def do_GET(self):
        if not self._is_local() and lan_enabled() and not self._has_lan_cookie() \
                and urlsplit(self.path).path in ("/", "/index.html"):
            return self._send_html("login.html")
        if not self._local_only():
            return self._json({"error": "Accès navigateur désactivé dans l'app Stream Dock"}, 403)
        path = urlsplit(self.path).path
        if path in ("/", "/index.html"):
            b = open(os.path.join(HERE, "ui.html"), "rb").read()
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
            if self._has_token():
                self.send_header("Set-Cookie", f"sdtoken={TOKEN}; Path=/; HttpOnly; SameSite=Strict")
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        elif path == "/api/state": self._json(state())
        else: self._json({"error": "not found"}, 404)

    def do_POST(self):
        if self.path == "/api/login" and not self._is_local(): return self._login()
        if not self._local_only(): return self._json({"error": "forbidden"}, 403)
        n = int(self.headers.get("Content-Length") or 0)
        try: body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError: return self._json({"error": "bad json"}, 400)
        p = self.path
        # OBS : appels réseau (jusqu'à 3 s), faits hors du verrou pour ne pas bloquer le Stream Dock
        if p == "/api/obs":
            with lock:
                o = dict(cfg.get("obs") or {})
                if body.get("host") is not None: o["host"] = str(body["host"]).strip()[:200] or "127.0.0.1"
                if body.get("port") is not None:
                    try: o["port"] = max(1, min(65535, int(body["port"])))
                    except (TypeError, ValueError): return self._json({"error": "Port OBS invalide"}, 400)
                if body.get("password") is not None: o["password"] = str(body["password"])
                cfg["obs"] = o; save_config()
        if p in ("/api/obs", "/api/obs_list"):
            try: return self._json({**state(), "obs_lists": obs.lists(obs_settings())})
            except obs.OBSError as e: return self._json({"error": str(e)}, 400)
        if p == "/api/twitch":
            try: extra = twitch_op(body)
            except (twitch.TwitchError, obs.OBSError, sound.SoundError, ValueError) as e: return self._json({"error": str(e)}, 400)
            return self._json({**state(), **extra})
        if p == "/api/settings":
            try: return self._json({**state(), "access": self._settings(body)})
            except ValueError as e: return self._json({"error": str(e)}, 400)
        if p == "/api/sound":
            try: name = save_sound(body.get("name"), body.get("data") or "")
            except (ValueError, OSError) as e: return self._json({"error": str(e)}, 400)
            return self._json({**state(), "sound": name})
        if p == "/api/test":
            k = key_cfg(int(body["hw"])) or {}
            act = str(key_action(k).get("action", ""))
            if act.startswith("obs_") or act == "sound":
                try: run_action(key_action(k))
                except (obs.OBSError, sound.SoundError, twitch.TwitchError) as e: return self._json({"error": str(e)}, 400)
                with lock:
                    if k.get("alt"): k["on"] = not k.get("on")
                    save_config()
                dock.refresh(int(body["hw"]))
                return self._json(state())
        with lock:
            page = cfg["pages"][cfg["page"]]
            if p == "/api/key":
                hw = str(int(body["hw"]))
                if page.get("parent") and int(hw) == BACK:
                    return self._json({"error": "Cette touche sert à revenir en arrière"}, 400)
                old = page["keys"].get(hw) or {}
                k = key_fields(body)
                if k.get("action") == "folder":   # dossier : on garde le même s'il existait déjà
                    k["value"] = old["value"] if is_folder(old) else new_folder(cfg["page"], k.get("label") or "Dossier")
                    cfg["pages"][k["value"]]["title"] = (k.get("label") or "Dossier").split("\n")[0]
                    body.pop("alt", None)
                elif is_folder(old):
                    delete_folder(old["value"])
                if isinstance(body.get("alt"), dict):  # touche à deux états
                    k["alt"] = key_fields(body["alt"])
                    k["on"] = bool((page["keys"].get(hw) or {}).get("on"))
                    if body.get("sync") in SYNCS: k["sync"] = body["sync"]
                if k: page["keys"][hw] = k
                else: page["keys"].pop(hw, None)
                save_config(); dock.refresh(int(hw))
            elif p == "/api/back":
                # Apparence de la touche Retour : pour ce dossier ou pour tous ; reset=True pour revenir au défaut.
                face_ = None if body.get("reset") else (key_fields(body) or None)
                if body.get("scope") == "all":     # tous les dossiers : remplace aussi les choix par dossier
                    if face_: cfg["back_face"] = face_
                    else: cfg.pop("back_face", None)
                    for pg in cfg["pages"].values(): pg.pop("back_face", None)
                elif page.get("parent"):
                    if face_: page["back_face"] = face_
                    else: page.pop("back_face", None)
                save_config(); dock.refresh(BACK)
            elif p == "/api/drop":
                # Apps / fichiers déposés : le 1er sur la touche visée, les suivants sur les touches libres.
                paths = [x for x in body.get("paths", []) if isinstance(x, str) and os.path.exists(x)]
                paths += [x for x in (find_app(n) for n in body.get("names", [])) if x]
                if not paths: return self._json({"error": "Fichier introuvable"}, 400)
                target = page["keys"].get(str(int(body["hw"])))
                if is_folder(target):            # déposé sur un dossier : rangé dedans
                    dest, slots = cfg["pages"][target["value"]], free_slots(target["value"])
                    if not slots: return self._json({"error": "Le dossier est plein"}, 400)
                    for hw, path in zip(slots, paths): dest["keys"][str(hw)] = key_from_file(path)
                    dock.refresh(int(body["hw"]))
                elif page.get("parent") and int(body["hw"]) == BACK:
                    return self._json({"error": "Cette touche sert à revenir en arrière"}, 400)
                else:
                    start = GRID.index(int(body["hw"]))
                    free = [h for h in GRID[start + 1:] + GRID[:start] if h in free_slots(cfg["page"])]
                    for hw, path in zip([GRID[start]] + free, paths[:15]):
                        page["keys"][str(hw)] = key_from_file(path, page["keys"].get(str(hw)))
                        dock.refresh(hw)
                save_config()
            elif p == "/api/swap":
                a, b = str(int(body["a"])), str(int(body["b"]))
                in_folder = bool(page.get("parent"))
                ka, kb = page["keys"].get(a), page["keys"].get(b)
                if in_folder and int(a) == BACK: return self._json(state())
                # Glisser une touche sur un dossier : elle va dedans. Sur « Retour » : elle sort du dossier.
                dest = kb["value"] if (is_folder(kb) and ka and ka is not kb) else \
                       page["parent"] if (in_folder and int(b) == BACK and ka) else None
                if dest:
                    if is_folder(ka) and ka["value"] in [n for n, _ in folder_path(dest)]:
                        return self._json({"error": "Impossible de ranger un dossier dans lui-même"}, 400)
                    slots = free_slots(dest)
                    if not slots: return self._json({"error": "Pas de place libre"}, 400)
                    cfg["pages"][dest]["keys"][str(slots[0])] = page["keys"].pop(a)
                    if is_folder(ka): cfg["pages"][ka["value"]]["parent"] = dest
                else:
                    if in_folder and int(b) == BACK: return self._json(state())
                    page["keys"].pop(a, None); page["keys"].pop(b, None)
                    if kb: page["keys"][a] = kb
                    if ka: page["keys"][b] = ka
                save_config(); dock.refresh_all()
            elif p == "/api/test":
                threading.Thread(target=on_press, args=(int(body["hw"]),), daemon=True).start()
            elif p == "/api/screen":
                dock.set_dark(body.get("off"))
            elif p == "/api/idle":
                cfg["idle_minutes"] = max(0, int(body["minutes"])); save_config()
            elif p == "/api/side":
                cfg["side"] = widgets.normalize(body.get("segments")); save_config()
                dock.cmds.put(("key", SIDE[0]))
            elif p == "/api/brightness":
                cfg["brightness"] = int(body["value"]); save_config(); dock.brightness(cfg["brightness"])
            elif p == "/api/page":
                name, op, old = (body.get("name") or "").strip(), body.get("op"), cfg["page"]
                if op == "add" and name and name not in cfg["pages"]:
                    cfg["pages"][name] = {"keys": {}}; cfg["page"] = name
                elif op == "select" and name in cfg["pages"]: cfg["page"] = name
                elif op == "rename":
                    new = (body.get("new") or "").strip()[:40]
                    if name in cfg["pages"] and not cfg["pages"][name].get("parent") and new and new not in cfg["pages"]:
                        rename_page(name, new)
                        if old == name: old = new
                elif op == "delete" and name in cfg["pages"] and not cfg["pages"][name].get("parent") \
                        and len([n for n, pg in cfg["pages"].items() if not pg.get("parent")]) > 1:
                    for n in [n for n, pg in cfg["pages"].items() if pg.get("parent") == name]: delete_folder(n)
                    del cfg["pages"][name]
                    if cfg["page"] not in cfg["pages"]: cfg["page"] = next(iter(cfg["pages"]))
                save_config()
                if cfg["page"] != old: dock.change_page(old if old in cfg["pages"] else None)
            elif p == "/api/transition":
                if body.get("mode") in TRANSITIONS: cfg["transition"] = body["mode"]
                if body.get("ms") is not None: cfg["transition_ms"] = max(50, min(3000, int(body["ms"])))
                save_config()
                if body.get("preview"): dock.cmds.put(("preview",))
            else: return self._json({"error": "not found"}, 404)
        self._json(state())


dock = None

# Jeton propre à ce lancement : donné à la fenêtre de l'app, jamais au navigateur.
TOKEN = secrets.token_urlsafe(24)
# Port : variable STREAMDOCK_PORT, sinon le réglage choisi dans le menu, sinon 8765.
PORT = int(os.environ.get("STREAMDOCK_PORT") or cfg.get("port") or 8765)
BASE_URL = f"http://127.0.0.1:{PORT}/"
APP_URL = f"{BASE_URL}?token={TOKEN}"
DEFAULT_PORT = 8765
srv = None
_srv_lock = threading.Lock()

def web_enabled():
    """Accès depuis un navigateur autorisé ? (réglage enregistré, activé par défaut)"""
    return cfg.get("web_enabled", True)

def set_web_enabled(v):
    with lock:
        cfg["web_enabled"] = bool(v); save_config()

_lan_fails = {}
_CODE_CHARS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"

def lan_enabled():
    """Accès depuis le réseau local autorisé ? (désactivé par défaut)"""
    return bool(cfg.get("lan_enabled"))

def lan_code():
    """Code d'accès demandé depuis le réseau local (créé au premier besoin), ex. K7QM-2XPA."""
    with lock:
        if not cfg.get("lan_code"):
            c = "".join(secrets.choice(_CODE_CHARS) for _ in range(8))
            cfg["lan_code"] = c[:4] + "-" + c[4:]; save_config()
        return cfg["lan_code"]

def new_lan_code():
    """Nouveau code : les appareils déjà connectés devront le saisir."""
    with lock: cfg.pop("lan_code", None)
    return lan_code()

def lan_session():
    """Valeur du cookie donné après un bon code (change avec le code)."""
    return hmac.new(lan_code().encode(), b"streamdock-lan", hashlib.sha256).hexdigest()

def lan_ip():
    """Adresse IP de la machine sur le réseau local (aucun paquet n'est envoyé)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as u:
            u.connect(("10.255.255.255", 1)); return u.getsockname()[0]
    except OSError:
        return None

def lan_url():
    ip = lan_ip()
    return f"http://{ip}:{PORT}/" if ip else None

def _bind_addr(): return "0.0.0.0" if lan_enabled() else "127.0.0.1"

def set_lan_enabled(v):
    """Active / coupe l'accès réseau. Renvoie un message d'erreur, ou None."""
    with lock:
        cfg["lan_enabled"] = bool(v); save_config()
    if v: lan_code()
    with _srv_lock: running = srv is not None
    if running or v:
        stop_server()
        if not start_server():
            return f"Le port {PORT} est déjà utilisé par un autre programme."
    return None

def server_running(): return srv is not None

def start_server():
    """Ouvre le port local. Renvoie False si le port est déjà pris."""
    global srv
    with _srv_lock:
        if srv: return True
        try: srv = ThreadingHTTPServer((_bind_addr(), PORT), H)
        except OSError as e:
            print(f"Port {PORT} indisponible :", e, flush=True); return False
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return True

def stop_server():
    """Ferme complètement le port local."""
    global srv
    with _srv_lock:
        if not srv: return
        s, srv = srv, None
    s.shutdown(); s.server_close()

def set_port(port):
    """Change le port local (1024 à 65535). Renvoie un message d'erreur, ou None si c'est fait."""
    global PORT, BASE_URL, APP_URL, srv
    try: port = int(port)
    except (TypeError, ValueError): return "Le port doit être un nombre."
    if not 1024 <= port <= 65535: return "Le port doit être compris entre 1024 et 65535."
    if port == PORT: return None
    with _srv_lock:
        try: new = ThreadingHTTPServer((_bind_addr(), port), H)   # ouvert d'abord : l'ancien reste si ça échoue
        except OSError: return f"Le port {port} est déjà utilisé par un autre programme."
        old, was_on = srv, srv is not None
        if was_on:
            srv = new; threading.Thread(target=new.serve_forever, daemon=True).start()
        else:
            new.server_close()
        PORT, BASE_URL = port, f"http://127.0.0.1:{port}/"
        APP_URL = f"{BASE_URL}?token={TOKEN}"
    if old: old.shutdown(); old.server_close()
    with lock:
        if port == DEFAULT_PORT: cfg.pop("port", None)
        else: cfg["port"] = port
        save_config()
    return None

def start(serve=True):
    """Démarre le pilote (et le serveur local si demandé). Renvoie l'URL de la fenêtre de l'app."""
    global dock
    widgets.stats.start()
    dock = Dock(); dock.start()
    tw.restart()
    if serve or lan_enabled(): start_server()
    return APP_URL


if __name__ == "__main__":
    print("Interface :", start(), flush=True)
    while True: time.sleep(3600)
