"""Widgets flat design pour la colonne d'écrans de droite (3 zones sans séparation)."""
import collections, datetime, os, subprocess, threading, time

import psutil

import plat
from plat import is_muted, now_playing
from PIL import Image, ImageDraw, ImageFont

SLOT = 80          # pixels d'une zone sur l'appareil
SS = 3             # sur-échantillonnage pour un rendu lisse
BG = (16, 17, 20)
TEXT = (245, 245, 247)
MUTED = (142, 142, 150)

TYPES = {  # type -> (nom, couleur par défaut)
    "static": ("Image / texte (comme une touche)", "#0a84ff"),
    "clock": ("Horloge", "#ff9f0a"),
    "cpu": ("Processeur", "#0a84ff"),
    "ram": ("Mémoire", "#bf5af2"),
    "disk": ("Disque", "#30d158"),
    "net": ("Réseau", "#64d2ff"),
    "battery": ("Batterie", "#30d158"),
    "uptime": ("Allumé depuis", "#ffd60a"),
    "nowplaying": ("Musique en cours", "#ff375f"),
    "text": ("Texte libre", "#ffffff"),
}

DAYS = ["LUN", "MAR", "MER", "JEU", "VEN", "SAM", "DIM"]
MONTHS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]

_fonts = {}
def F(size, weight="Semibold"):
    k = (size, weight)
    if k not in _fonts:
        for p in [plat.WIDGET_FONTS_BY_WEIGHT.get(weight)] + plat.WIDGET_FONTS:
            if not p: continue
            try:
                f = ImageFont.truetype(p, int(size * SS))
                try: f.set_variation_by_name(weight)
                except Exception: pass
                _fonts[k] = f; break
            except OSError: continue
        else:
            _fonts[k] = ImageFont.load_default()
    return _fonts[k]


def rgb(h):
    try: h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except Exception: return (10, 132, 255)

def mix(a, b, t): return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))

def num(x, d=1):  # format français
    return f"{x:.{d}f}".replace(".", ",")

def size_fmt(b, per_s=False):
    u = ["o", "Ko", "Mo", "Go", "To"]; i = 0
    while b >= 1000 and i < len(u) - 1: b /= 1000; i += 1
    s = f"{b:.0f}" if b >= 100 or i == 0 else num(b, 1)
    return f"{s} {u[i]}" + ("/s" if per_s else "")


# ---------------------------------------------------------------- collecte
class Stats(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.cpu = collections.deque(maxlen=60)
        self.ram = collections.deque(maxlen=60)
        self.down = collections.deque(maxlen=60)
        self.up = collections.deque(maxlen=60)
        self.mem = psutil.virtual_memory()
        self.disk = psutil.disk_usage("/")
        self.batt = None
        self.load = (0, 0, 0)
        self.music = None
        self.want_music = False
        self.want_music_keys = False
        self.want_mute = False
        self.muted = None
        self.forced = 0   # moment où l'état réel a été relu juste après un appui
        self._n = psutil.net_io_counters(); self._t = time.time()
        psutil.cpu_percent(None)

    def run(self):
        i = 0
        while True:
            time.sleep(1); i += 1
            try:
                self.cpu.append(psutil.cpu_percent(None))
                self.mem = psutil.virtual_memory(); self.ram.append(self.mem.percent)
                n, t = psutil.net_io_counters(), time.time(); dt = max(t - self._t, 0.1)
                self.down.append((n.bytes_recv - self._n.bytes_recv) / dt)
                self.up.append((n.bytes_sent - self._n.bytes_sent) / dt)
                self._n, self._t = n, t
                self.load = os.getloadavg()
                if i % 10 == 1:
                    self.disk = psutil.disk_usage("/")
                    self.batt = psutil.sensors_battery()
                if self.want_mute:
                    t0 = time.time(); m = is_muted()
                    if t0 >= self.forced: self.muted = m   # ignore une lecture lancée avant un appui
                if (self.want_music or self.want_music_keys) and i % 2 == 1:
                    t0 = time.time(); m = now_playing()
                    if t0 >= self.forced: self.music = m
            except Exception as e:
                print("stats:", e, flush=True)

stats = Stats()

# ---------------------------------------------------------------- primitives de dessin (coordonnées en px appareil)
class Canvas:
    def __init__(self, h, bg=BG):
        self.bg = bg
        self.im = Image.new("RGB", (SLOT * SS, h * SS), bg)
        self.d = ImageDraw.Draw(self.im)
        self.w, self.h = SLOT, h

    def text(self, x, y, s, size, color=TEXT, weight="Semibold", anchor="mm", maxw=None):
        f = F(size, weight)
        if maxw:  # réduit la taille jusqu'à ce que ça rentre
            while size > 7 and self.d.textlength(s, font=f) > maxw * SS:
                size -= 1; f = F(size, weight)
            if self.d.textlength(s, font=f) > maxw * SS:
                while s and self.d.textlength(s + "…", font=f) > maxw * SS: s = s[:-1]
                s += "…"
        self.d.text((x * SS, y * SS), s, font=f, fill=color, anchor=anchor)

    def ring(self, cx, cy, r, w, pct, color):
        box = [(cx - r) * SS, (cy - r) * SS, (cx + r) * SS, (cy + r) * SS]
        self.d.ellipse(box, outline=mix(self.bg, color, .22), width=int(w * SS))
        pct = max(0, min(100, pct))
        if pct > 0.5:
            end = -90 + 360 * pct / 100
            self.d.arc(box, -90, end, fill=color, width=int(w * SS))
            import math  # bouts arrondis
            for a in (-90, end):
                rr = r - w / 2
                px, py = cx + rr * math.cos(math.radians(a)), cy + rr * math.sin(math.radians(a))
                self.d.ellipse([(px - w / 2) * SS, (py - w / 2) * SS, (px + w / 2) * SS, (py + w / 2) * SS], fill=color)

    def bar(self, x, y, w, h, pct, color):
        self.d.rounded_rectangle([x * SS, y * SS, (x + w) * SS, (y + h) * SS], h * SS / 2, fill=mix(self.bg, color, .22))
        fw = w * max(0, min(100, pct)) / 100
        if fw > h:
            self.d.rounded_rectangle([x * SS, y * SS, (x + fw) * SS, (y + h) * SS], h * SS / 2, fill=color)

    def spark(self, x, y, w, h, vals, color, vmax=None, fill=True):
        vals = list(vals)
        if len(vals) < 2: return
        vmax = vmax or max(max(vals), 1e-9)
        off = 60 - len(vals)  # aligné à droite : l'historique se remplit
        pts = [((x + w * (i + off) / 59) * SS, (y + h - h * min(v, vmax) / vmax) * SS) for i, v in enumerate(vals)]
        if fill:
            self.d.polygon(pts + [(pts[-1][0], (y + h) * SS), (pts[0][0], (y + h) * SS)], fill=mix(self.bg, color, .25))
        self.d.line(pts, fill=color, width=int(1.6 * SS), joint="curve")

    def eq(self, cx, cy, color, h=16, t=0.0):
        import math
        for i in range(4):
            bh = h * (0.35 + 0.65 * abs(math.sin(t * 3 + i * 1.3)))
            x = cx - 9 + i * 5
            self.d.rounded_rectangle([x * SS, (cy + h / 2 - bh) * SS, (x + 3) * SS, (cy + h / 2) * SS], 1.5 * SS, fill=color)

    def card(self, x, y, w, h, color):
        self.d.rounded_rectangle([x * SS, y * SS, (x + w) * SS, (y + h) * SS], 9 * SS, fill=color)

    def done(self):
        return self.im.resize((SLOT, self.h), Image.LANCZOS)


# ---------------------------------------------------------------- widgets
def w_gauge(c, span, acc, label, pct, sub, hist, detail=None):
    c.ring(40, 34, 25, 6, pct, acc)
    c.text(40, 34, f"{pct:.0f}%", 15, weight="Bold")
    c.text(40, 71, label, 10, MUTED, "Semibold")
    if span >= 2:
        y = SLOT
        c.text(8, y + 14, sub, 10, TEXT, "Semibold", anchor="lm", maxw=66)
        c.spark(6, y + 26, 68, 44, hist, acc, vmax=100)
        c.text(74, y + 74, "60 s", 8, MUTED, "Medium", anchor="rm")
    if span >= 3 and detail:
        y = 2 * SLOT
        for i, (k, v) in enumerate(detail[:3]):
            c.text(8, y + 16 + i * 22, k, 9, MUTED, "Medium", anchor="lm")
            c.text(72, y + 16 + i * 22, v, 11, TEXT, "Semibold", anchor="rm", maxw=44)

def w_cpu(c, span, acc, o):
    pct = stats.cpu[-1] if stats.cpu else 0
    l1, l5, l15 = stats.load
    w_gauge(c, span, acc, "CPU", pct, f"{psutil.cpu_count()} cœurs", stats.cpu,
            [("1 min", num(l1, 2)), ("5 min", num(l5, 2)), ("15 min", num(l15, 2))])

def w_ram(c, span, acc, o):
    m = stats.mem
    w_gauge(c, span, acc, "RAM", m.percent, f"{size_fmt(m.used)} / {size_fmt(m.total)}", stats.ram,
            [("Utilisée", size_fmt(m.used)), ("Dispo.", size_fmt(m.available)), ("Totale", size_fmt(m.total))])

def w_disk(c, span, acc, o):
    d = stats.disk
    c.ring(40, 34, 25, 6, d.percent, acc)
    c.text(40, 34, f"{d.percent:.0f}%", 15, weight="Bold")
    c.text(40, 71, "DISQUE", 10, MUTED)
    if span >= 2:
        y = SLOT
        c.text(40, y + 22, size_fmt(d.free), 17, weight="Bold", maxw=70)
        c.text(40, y + 40, "libres", 10, MUTED)
        c.bar(8, y + 58, 64, 7, d.percent, acc)
    if span >= 3:
        y = 2 * SLOT
        c.text(8, y + 22, "Utilisé", 9, MUTED, anchor="lm"); c.text(72, y + 22, size_fmt(d.used), 11, anchor="rm")
        c.text(8, y + 48, "Total", 9, MUTED, anchor="lm"); c.text(72, y + 48, size_fmt(d.total), 11, anchor="rm")

def w_net(c, span, acc, o):
    acc2 = (255, 159, 10) if acc != (255, 159, 10) else (100, 210, 255)
    dn = stats.down[-1] if stats.down else 0; up = stats.up[-1] if stats.up else 0
    c.text(10, 16, "↓", 13, acc, "Bold", anchor="lm")
    c.text(72, 16, size_fmt(dn, True), 12, TEXT, "Bold", anchor="rm", maxw=54)
    c.text(10, 38, "↑", 13, acc2, "Bold", anchor="lm")
    c.text(72, 38, size_fmt(up, True), 12, TEXT, "Bold", anchor="rm", maxw=54)
    if span == 1:
        c.spark(6, 50, 68, 24, stats.down, acc)
    else:
        top = max(max(stats.down, default=1), max(stats.up, default=1), 1)
        h = span * SLOT - 78
        c.spark(6, 54, 68, h, stats.down, acc, vmax=top)
        c.spark(6, 54, 68, h, stats.up, acc2, vmax=top, fill=False)
        c.text(40, span * SLOT - 8, "RÉSEAU · 60 s", 8, MUTED, "Medium", anchor="md")

def w_clock(c, span, acc, o):
    n = datetime.datetime.now()
    if span == 1:
        c.text(40, 32, n.strftime("%H:%M"), 24, weight="Bold")
        c.text(40, 58, f"{DAYS[n.weekday()]} {n.day}", 11, acc, "Bold")
        c.bar(14, 70, 52, 3, n.second / 59 * 100, mix(c.bg, acc, .8))
        return
    # style « flip » flat : une carte par chiffre
    c.card(6, 6, 68, 68, mix(c.bg, acc, .18)); c.text(40, 41, n.strftime("%H"), 40, weight="Bold")
    c.card(6, SLOT + 6, 68, 68, mix(c.bg, acc, .18)); c.text(40, SLOT + 41, n.strftime("%M"), 40, acc, "Bold")
    if span >= 3:
        y = 2 * SLOT
        c.text(40, y + 18, DAYS[n.weekday()], 12, MUTED, "Bold")
        c.text(40, y + 42, str(n.day), 24, weight="Bold")
        c.text(40, y + 66, MONTHS[n.month - 1], 11, acc, "Semibold")

def w_battery(c, span, acc, o):
    b = stats.batt
    if not b:
        c.text(40, 32, "⚡", 26, acc); c.text(40, 64, "SECTEUR", 10, MUTED); return
    col = acc if b.percent > 20 else (255, 69, 58)
    c.ring(40, 34, 25, 6, b.percent, col)
    c.text(40, 34, f"{b.percent:.0f}%", 15, weight="Bold")
    c.text(40, 71, "EN CHARGE" if b.power_plugged else "BATTERIE", 9, MUTED)
    if span >= 2 and b.secsleft not in (psutil.POWER_TIME_UNLIMITED, psutil.POWER_TIME_UNKNOWN) and b.secsleft > 0:
        h, m = divmod(b.secsleft // 60, 60)
        c.text(40, SLOT + 34, f"{h} h {m:02d}", 18, weight="Bold"); c.text(40, SLOT + 56, "restant", 10, MUTED)

def w_uptime(c, span, acc, o):
    s = int(time.time() - psutil.boot_time()); d, s = divmod(s, 86400); h, s = divmod(s, 3600); m = s // 60
    big = f"{d} j" if d else f"{h} h"; small = f"{h} h {m:02d}" if d else f"{m} min"
    c.text(40, 30, big, 22, acc, "Bold"); c.text(40, 52, small, 12, TEXT); c.text(40, 71, "ALLUMÉ", 9, MUTED)

def w_nowplaying(c, span, acc, o):
    mp = stats.music
    H = span * SLOT
    if not mp:
        c.eq(40, H / 2 - 10, mix(c.bg, acc, .5), 20, 0.4); c.text(40, H / 2 + 18, "En pause", 10, MUTED); return
    title, artist = mp
    c.eq(40, 16, acc, 16, time.time())
    words, lines, cur = title.split(), [], ""
    maxlines = 1 + 2 * (span - 1) + 1
    for w in words:  # retour à la ligne simple
        t = (cur + " " + w).strip()
        if c.d.textlength(t, font=F(11, "Bold")) <= 68 * SS: cur = t
        else: lines.append(cur); cur = w
    lines.append(cur)
    lines = lines[:maxlines]
    for i, l in enumerate(lines):
        c.text(40, 38 + i * 15, l, 11, TEXT, "Bold", maxw=70)
    c.text(40, H - 9, artist, 9, MUTED, "Medium", maxw=70)

def w_text(c, span, acc, o):
    lines = (o.get("value") or "").split("\n")[:2 * span]
    H = span * SLOT; n = len(lines)
    for i, l in enumerate(lines):
        c.text(40, H / 2 + (i - (n - 1) / 2) * 22, l, 16, acc, "Bold", maxw=70)

RENDER = {"clock": w_clock, "cpu": w_cpu, "ram": w_ram, "disk": w_disk, "net": w_net,
          "battery": w_battery, "uptime": w_uptime, "nowplaying": w_nowplaying, "text": w_text}


def normalize(segments):
    """Liste valide de segments couvrant exactement 3 zones."""
    out, used = [], 0
    for s in segments or []:
        t = s.get("type") if s.get("type") in TYPES else "static"
        span = 1 if t == "static" else max(1, min(3 - used, int(s.get("span", 1))))
        if used + span > 3: break
        seg = {"type": t, "span": span, "accent": s.get("accent") or TYPES[t][1]}
        if s.get("value"): seg["value"] = str(s["value"])[:200]
        if t != "static" and isinstance(s.get("bg"), str) and len(s["bg"]) == 7 and s["bg"][0] == "#": seg["bg"] = s["bg"]
        out.append(seg); used += span
    while used < 3: out.append({"type": "static", "span": 1, "accent": TYPES["static"][1]}); used += 1
    return out


_rlock = threading.Lock()

def render_column(segments, static_render):
    """Renvoie 3 images 80x80 (haut -> bas). static_render(slot_index) rend une zone « touche »."""
    with _rlock:
        return _render_column(segments, static_render)

def _render_column(segments, static_render):
    stats.want_music = any(s["type"] == "nowplaying" for s in segments)
    out, slot = [], 0
    for s in segments:
        if s["type"] == "static":
            out.append(static_render(slot))
        else:
            c = Canvas(SLOT * s["span"], rgb(s["bg"]) if s.get("bg") else BG)
            try: RENDER[s["type"]](c, s["span"], rgb(s["accent"]), s)
            except Exception as e: c.text(40, 40, "erreur", 10, (255, 69, 58)); print("widget:", e, flush=True)
            im = c.done()
            for i in range(s["span"]):
                out.append(im.crop((0, i * SLOT, SLOT, (i + 1) * SLOT)))
        slot += s["span"]
    return out
