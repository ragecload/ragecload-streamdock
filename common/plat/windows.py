"""Fonctions propres à Windows (10 / 11).

Clavier et touches multimédia : pynput. Son et micro : pycaw (API Windows Core Audio).
Musique en cours : API Windows « contrôles multimédias » (winrt), si installée.
"""
import ctypes, glob, os, shutil, subprocess, time

NAME = "windows"
DATA = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "StreamDock293")
_F = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
FONT_PATHS = [os.path.join(_F, n) for n in ("segoeui.ttf", "arial.ttf", "tahoma.ttf")]
EMOJI_FONT, EMOJI_SIZE = os.path.join(_F, "seguiemj.ttf"), 109
# Widgets : Segoe UI Variable (Windows 11, graisses réglables), sinon Segoe UI classique
WIDGET_FONTS = [os.path.join(_F, n) for n in ("SegUIVar.ttf", "segoeui.ttf", "arial.ttf")]
WIDGET_FONTS_BY_WEIGHT = {"Bold": os.path.join(_F, "segoeuib.ttf"), "Semibold": os.path.join(_F, "seguisb.ttf")}
INPUT, OUTPUT = "input", "output"


# ---------------------------------------------------------------- inactivité
class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

def system_idle():
    """Secondes depuis la dernière action clavier / souris sur le PC."""
    try:
        li = _LASTINPUTINFO(ctypes.sizeof(_LASTINPUTINFO), 0)
        ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li))
        return (ctypes.windll.kernel32.GetTickCount() - li.dwTime) / 1000.0
    except Exception:
        return 0


# ---------------------------------------------------------------- clavier (pynput)
def _kb():
    from pynput.keyboard import Controller
    return Controller()

def _key(name):
    from pynput.keyboard import Key, KeyCode
    aliases = {"cmd": "ctrl", "command": "ctrl", "control": "ctrl", "opt": "alt", "option": "alt",
               "win": "cmd", "super": "cmd", "meta": "cmd", "return": "enter", "escape": "esc",
               "pageup": "page_up", "pagedown": "page_down", "forwarddelete": "delete", "del": "delete"}
    n = aliases.get(name, name)
    if hasattr(Key, n): return getattr(Key, n)
    return KeyCode.from_char(n[0]) if n else None

def hotkey(spec):
    """Ex. : ctrl+shift+esc, win+d, alt+tab, f5. « cmd » = Ctrl (comme sur Mac)."""
    parts = [p.strip().lower() for p in spec.split("+") if p.strip()]
    keys = [_key(p) for p in parts]
    if not keys or None in keys: return
    kb = _kb()
    for k in keys: kb.press(k)
    for k in reversed(keys): kb.release(k)

def type_text(v): _kb().type(v)

def _media(name):
    from pynput.keyboard import Key
    k = getattr(Key, name); kb = _kb(); kb.press(k); kb.release(k)

def volume_up():
    for _ in range(3): _media("media_volume_up")   # 3 crans ≈ 6 %
def volume_down():
    for _ in range(3): _media("media_volume_down")
def toggle_mute(): _media("media_volume_mute")
def play_pause(): _media("media_play_pause")
def next_track(): _media("media_next")
def prev_track(): _media("media_previous")


# ---------------------------------------------------------------- ouvrir
def open_target(v):
    """Chemin, URL, ou nom d'app (notepad, chrome, spotify…)."""
    if "://" in v or os.path.exists(v):
        os.startfile(v); return
    exe = shutil.which(v)
    if exe:
        subprocess.Popen([exe], creationflags=subprocess.DETACHED_PROCESS); return
    lnk = find_app(v)
    if lnk: os.startfile(lnk); return
    # « start » connaît aussi les apps enregistrées (App Paths), ex. chrome, winword
    subprocess.Popen(["cmd", "/c", "start", "", v], creationflags=subprocess.CREATE_NO_WINDOW)


# ---------------------------------------------------------------- glisser une app (depuis l'Explorateur)
def _start_menus():
    return [os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs"),
            os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), r"Microsoft\Windows\Start Menu\Programs"),
            os.path.join(os.path.expanduser("~"), "Desktop"),
            os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "Desktop")]

def find_app(name):
    """Raccourci (.lnk) du menu Démarrer ou du Bureau portant ce nom."""
    base = os.path.splitext(os.path.basename(name))[0].lower()
    for d in _start_menus():
        for p in glob.glob(os.path.join(d, "**", "*.lnk"), recursive=True):
            if os.path.splitext(os.path.basename(p))[0].lower() == base: return p
    return None

def file_icon(path):
    """Icône d'un .exe / .lnk / fichier via l'API Windows (SHGetFileInfo), en image PIL RGBA."""
    try:
        from PIL import Image
        import ctypes.wintypes as wt
        class SHFILEINFO(ctypes.Structure):
            _fields_ = [("hIcon", wt.HANDLE), ("iIcon", ctypes.c_int), ("dwAttributes", wt.DWORD),
                        ("szDisplayName", wt.WCHAR * 260), ("szTypeName", wt.WCHAR * 80)]
        info = SHFILEINFO()
        SHGFI_ICON, SHGFI_LARGEICON = 0x100, 0x0
        if not ctypes.windll.shell32.SHGetFileInfoW(path, 0, ctypes.byref(info), ctypes.sizeof(info),
                                                    SHGFI_ICON | SHGFI_LARGEICON):
            return None
        size = 32
        user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
        hdc = user32.GetDC(0); mem = gdi32.CreateCompatibleDC(hdc)
        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [("biSize", wt.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                        ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                        ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                        ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]
        bih = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), size, -size, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = ctypes.c_void_p()
        dib = gdi32.CreateDIBSection(mem, ctypes.byref(bih), 0, ctypes.byref(bits), None, 0)
        old = gdi32.SelectObject(mem, dib)
        user32.DrawIconEx(mem, 0, 0, info.hIcon, size, size, 0, None, 3)
        buf = ctypes.string_at(bits, size * size * 4)
        gdi32.SelectObject(mem, old); gdi32.DeleteObject(dib); gdi32.DeleteDC(mem)
        user32.ReleaseDC(0, hdc); user32.DestroyIcon(info.hIcon)
        return Image.frombuffer("RGBA", (size, size), buf, "raw", "BGRA", 0, 1).resize((128, 128), Image.LANCZOS)
    except Exception as e:
        print("icône :", e, flush=True)
        return None

def display_name(path):
    return os.path.splitext(os.path.basename(path.rstrip("\\/")))[0]

def accessibility_ok(): return True


# ---------------------------------------------------------------- son / micro (pycaw)
def _endpoints():
    """(id, nom, côté) de chaque appareil audio actif."""
    import comtypes
    from pycaw.pycaw import AudioUtilities
    comtypes.CoInitialize()
    out = []
    for d in AudioUtilities.GetAllDevices():
        try:
            state = getattr(d.state, "value", d.state)
            if state != 1: continue          # 1 = actif
            side = INPUT if d.id.startswith("{0.0.1.") else OUTPUT
            out.append((d.id, d.FriendlyName or "", side))
        except Exception:
            pass
    return out

def _volume(name, scope):
    import comtypes
    from ctypes import POINTER, cast
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    comtypes.CoInitialize()
    enum = AudioUtilities.GetDeviceEnumerator()
    want = (name or "").strip().lower()
    dev = None
    for key in ([want] if want else ["fifine"]):
        for i, n, side in _endpoints():
            if side == scope and key in n.lower():
                dev = enum.GetDevice(i); break
        if dev: break
    if dev is None:
        if want: return None
        dev = enum.GetDefaultAudioEndpoint(1 if scope == INPUT else 0, 1)   # eCapture/eRender, eMultimedia
    iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return cast(iface, POINTER(IAudioEndpointVolume))

def audio_is_muted(name, scope):
    try:
        v = _volume(name, scope)
        return None if v is None else bool(v.GetMute())
    except Exception:
        return None

def audio_toggle(name, scope):
    v = _volume(name, scope)
    if v is None: raise OSError(f"Appareil audio introuvable : {name or 'fifine'}")
    new = not bool(v.GetMute()); v.SetMute(new, None)
    return new

def is_muted():
    """Son général du PC coupé ?"""
    try:
        import comtypes
        from ctypes import POINTER, cast
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        comtypes.CoInitialize()
        dev = AudioUtilities.GetDeviceEnumerator().GetDefaultAudioEndpoint(0, 1)
        v = cast(dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None), POINTER(IAudioEndpointVolume))
        return bool(v.GetMute())
    except Exception:
        return None


# ---------------------------------------------------------------- musique en cours (Spotify, navigateur…)
def now_playing():
    """(titre, artiste) du lecteur qui joue, via les contrôles multimédias de Windows ; sinon None."""
    try:
        import asyncio
        from winrt.windows.media.control import \
            GlobalSystemMediaTransportControlsSessionManager as Manager
    except Exception:
        return None

    async def get():
        mgr = await Manager.request_async()
        s = mgr.get_current_session()
        if not s: return None
        if s.get_playback_info().playback_status != 4:   # 4 = en lecture
            return None
        p = await s.try_get_media_properties_async()
        return (p.title or "Lecture en cours", p.artist or "")
    try:
        return asyncio.run(get())
    except Exception:
        return None
