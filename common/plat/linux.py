"""Fonctions propres à Linux (bureau X11 ou Wayland, son PulseAudio / PipeWire).

Utilise les outils standard quand ils sont installés :
  pactl (son, micro) · playerctl (musique) · xdotool (clavier, X11) ou ydotool (Wayland) · xdg-open / gtk-launch
"""
import configparser, ctypes, ctypes.util, glob, os, re, shutil, subprocess

NAME = "linux"
DATA = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "streamdock293")


def _fonts(*names):
    """Chemins des polices trouvées parmi les dossiers usuels (Debian, Ubuntu, Fedora, Arch…)."""
    out = []
    for n in names:
        out += glob.glob(f"/usr/share/fonts/**/{n}", recursive=True)
        out += glob.glob(os.path.expanduser(f"~/.local/share/fonts/**/{n}"), recursive=True)
    return out

FONT_PATHS = _fonts("Inter-Regular.ttf", "NotoSans-Regular.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf",
                    "Ubuntu-R.ttf", "Cantarell-Regular.otf")
EMOJI_FONT = (_fonts("NotoColorEmoji.ttf") or [""])[0]
EMOJI_SIZE = 109   # seule taille possible pour Noto Color Emoji
WIDGET_FONTS = _fonts("Inter-SemiBold.ttf", "NotoSans-SemiBold.ttf", "DejaVuSans-Bold.ttf",
                      "LiberationSans-Bold.ttf") + FONT_PATHS
WIDGET_FONTS_BY_WEIGHT = {"Bold": (_fonts("Inter-Bold.ttf", "NotoSans-Bold.ttf", "DejaVuSans-Bold.ttf") or [None])[0]}
INPUT, OUTPUT = "input", "output"


def _run(*cmd, timeout=3):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except Exception:
        return ""

def _has(tool): return shutil.which(tool) is not None


# ---------------------------------------------------------------- inactivité (X11 : extension XScreenSaver)
class _XSSInfo(ctypes.Structure):
    _fields_ = [("window", ctypes.c_ulong), ("state", ctypes.c_int), ("kind", ctypes.c_int),
                ("til_or_since", ctypes.c_ulong), ("idle", ctypes.c_ulong), ("eventMask", ctypes.c_ulong)]

_x = None
def system_idle():
    """Secondes depuis la dernière action clavier / souris (X11). Sous Wayland : 0 (veille auto inactive)."""
    global _x
    try:
        if _x is None:
            xlib = ctypes.cdll.LoadLibrary(ctypes.util.find_library("X11") or "libX11.so.6")
            xss = ctypes.cdll.LoadLibrary(ctypes.util.find_library("Xss") or "libXss.so.1")
            xlib.XOpenDisplay.restype = ctypes.c_void_p
            xlib.XDefaultRootWindow.restype = ctypes.c_ulong
            xlib.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
            xss.XScreenSaverAllocInfo.restype = ctypes.POINTER(_XSSInfo)
            xss.XScreenSaverQueryInfo.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(_XSSInfo)]
            dpy = xlib.XOpenDisplay(None)
            if not dpy: raise OSError("pas d'affichage X11")
            _x = (xss, dpy, xlib.XDefaultRootWindow(dpy), xss.XScreenSaverAllocInfo())
        xss, dpy, root, info = _x
        xss.XScreenSaverQueryInfo(dpy, root, info)
        return info.contents.idle / 1000.0
    except Exception:
        _x = False if _x is None else _x
        if _has("xprintidle"):
            out = _run("xprintidle").strip()
            if out.isdigit(): return int(out) / 1000.0
        return 0


# ---------------------------------------------------------------- clavier
_XDO = {"cmd": "ctrl", "command": "ctrl", "control": "ctrl", "opt": "alt", "option": "alt",
        "win": "super", "meta": "super", "enter": "Return", "return": "Return", "esc": "Escape",
        "escape": "Escape", "tab": "Tab", "space": "space", "backspace": "BackSpace", "delete": "Delete",
        "del": "Delete", "forwarddelete": "Delete", "left": "Left", "right": "Right", "up": "Up",
        "down": "Down", "home": "Home", "end": "End", "pageup": "Prior", "pagedown": "Next",
        **{f"f{i}": f"F{i}" for i in range(1, 25)}}

def hotkey(spec):
    """Ex. : ctrl+alt+t, super, alt+tab, f5. « cmd » = Ctrl (comme sur Mac)."""
    parts = [p.strip().lower() for p in spec.split("+") if p.strip()]
    if not parts: return
    combo = "+".join(_XDO.get(p, p) for p in parts)
    if _has("xdotool"): subprocess.Popen(["xdotool", "key", "--clearmodifiers", combo]); return
    print("Raccourci clavier : installe xdotool (X11)", flush=True)

def type_text(v):
    if _has("xdotool"): subprocess.Popen(["xdotool", "type", "--clearmodifiers", "--", v]); return
    if _has("ydotool"): subprocess.Popen(["ydotool", "type", "--", v]); return
    print("Taper un texte : installe xdotool (X11) ou ydotool (Wayland)", flush=True)

def _media_key(xname, pynput_name):
    if _has("xdotool"): subprocess.Popen(["xdotool", "key", xname]); return
    print(f"Touche multimédia {xname} : installe xdotool ou playerctl", flush=True)


# ---------------------------------------------------------------- son (pactl : PulseAudio et PipeWire)
def volume_up():
    if _has("pactl"): _run("pactl", "set-sink-volume", "@DEFAULT_SINK@", "+6%")
    else: _media_key("XF86AudioRaiseVolume", "media_volume_up")

def volume_down():
    if _has("pactl"): _run("pactl", "set-sink-volume", "@DEFAULT_SINK@", "-6%")
    else: _media_key("XF86AudioLowerVolume", "media_volume_down")

def toggle_mute():
    if _has("pactl"): _run("pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle")
    else: _media_key("XF86AudioMute", "media_volume_mute")

def is_muted():
    out = _run("pactl", "get-sink-mute", "@DEFAULT_SINK@")
    return None if not out else "yes" in out.lower() or "oui" in out.lower()

def _devices(scope):
    """[(nom interne, description, coupé ?)] des sorties (sinks) ou entrées (sources, hors « monitor »)."""
    kind = "sources" if scope == INPUT else "sinks"
    out, cur = [], {}
    for line in _run("pactl", "list", kind, timeout=4).splitlines():
        line = line.strip()
        m = re.match(r"^(Name|Nom|Description|Mute|Muet)\s*:\s*(.*)$", line)
        if not m: continue
        k, v = m.groups()
        if k in ("Name", "Nom"):
            if cur: out.append(cur)
            cur = {"name": v}
        elif k == "Description": cur["desc"] = v
        else: cur["mute"] = v.lower() in ("yes", "oui")
    if cur: out.append(cur)
    return [(d["name"], d.get("desc", ""), d.get("mute", False)) for d in out if not d["name"].endswith(".monitor")]

def _find(name, scope):
    want = (name or "").strip().lower()
    devs = _devices(scope)
    for key in ([want] if want else ["fifine"]):
        for n, desc, mute in devs:
            if key in n.lower() or key in desc.lower(): return n, mute
    if want: return None
    default = "@DEFAULT_SOURCE@" if scope == INPUT else "@DEFAULT_SINK@"
    out = _run("pactl", "get-source-mute" if scope == INPUT else "get-sink-mute", default)
    return default, ("yes" in out.lower() or "oui" in out.lower())

def audio_is_muted(name, scope):
    f = _find(name, scope)
    return None if f is None else f[1]

def audio_toggle(name, scope):
    f = _find(name, scope)
    if f is None: raise OSError(f"Appareil audio introuvable : {name or 'fifine'}")
    _run("pactl", "set-source-mute" if scope == INPUT else "set-sink-mute", f[0], "toggle")
    return not f[1]


# ---------------------------------------------------------------- musique (playerctl : Spotify, navigateurs, VLC…)
def _player(cmd, xname, pynput_name):
    if _has("playerctl") and _run("playerctl", "-l").strip():
        _run("playerctl", cmd); return
    _media_key(xname, pynput_name)

def play_pause(): _player("play-pause", "XF86AudioPlay", "media_play_pause")
def next_track(): _player("next", "XF86AudioNext", "media_next")
def prev_track(): _player("previous", "XF86AudioPrev", "media_previous")

def now_playing():
    if not _has("playerctl") or _run("playerctl", "status").strip() != "Playing": return None
    out = _run("playerctl", "metadata", "--format", "{{title}}\n{{artist}}").strip()
    t, _, a = out.partition("\n")
    return (t or "Lecture en cours", a)


# ---------------------------------------------------------------- ouvrir / glisser une app
APP_DIRS = ["/usr/share/applications", "/usr/local/share/applications", "/var/lib/flatpak/exports/share/applications",
            os.path.expanduser("~/.local/share/applications"),
            os.path.expanduser("~/.local/share/flatpak/exports/share/applications"), "/var/lib/snapd/desktop/applications"]

def _desktop(path):
    c = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        c.read(path, encoding="utf-8")
        return c["Desktop Entry"]
    except Exception:
        return {}

def find_app(name):
    """Fichier .desktop d'une app à partir de son nom de fichier ou de son nom affiché."""
    base = os.path.basename(name).lower()
    stem = base[:-8] if base.endswith(".desktop") else base
    for d in APP_DIRS:
        p = os.path.join(d, stem + ".desktop")
        if os.path.exists(p): return p
    for d in APP_DIRS:
        for p in glob.glob(os.path.join(d, "*.desktop")):
            if _desktop(p).get("Name", "").lower() == stem: return p
    return None

def open_target(v):
    """Chemin, URL, fichier .desktop, ou nom d'app (firefox, spotify…)."""
    if v.endswith(".desktop") and os.path.exists(v):
        app = os.path.basename(v)[:-8]
        if _has("gtk-launch"): subprocess.Popen(["gtk-launch", app], start_new_session=True); return
        if _has("gio"): subprocess.Popen(["gio", "launch", v], start_new_session=True); return
    if "://" in v or os.path.exists(v):
        subprocess.Popen(["xdg-open", v], start_new_session=True); return
    if shutil.which(v): subprocess.Popen([v], start_new_session=True); return
    d = find_app(v)
    if d: return open_target(d)
    subprocess.Popen(["xdg-open", v], start_new_session=True)

def _icon_path(icon):
    if not icon: return None
    if os.path.isabs(icon): return icon if os.path.exists(icon) else None
    for size in ("512x512", "256x256", "128x128", "scalable", "96x96", "64x64", "48x48"):
        for base in ("/usr/share/icons/hicolor", os.path.expanduser("~/.local/share/icons/hicolor"),
                     "/var/lib/flatpak/exports/share/icons/hicolor"):
            for ext in ("png", "svg"):
                p = os.path.join(base, size, "apps", f"{icon}.{ext}")
                if os.path.exists(p) and ext == "png": return p
    for ext in ("png", "xpm"):
        p = f"/usr/share/pixmaps/{icon}.{ext}"
        if os.path.exists(p): return p
    return None

def file_icon(path):
    try:
        from PIL import Image
        p = _icon_path(_desktop(path).get("Icon")) if path.endswith(".desktop") else None
        return Image.open(p).convert("RGBA") if p else None
    except Exception:
        return None

def display_name(path):
    if path.endswith(".desktop"):
        n = _desktop(path).get("Name")
        if n: return n
    return os.path.splitext(os.path.basename(path.rstrip("/")))[0]

def accessibility_ok(): return True
