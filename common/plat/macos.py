"""Fonctions propres à macOS (code d'origine de la version Mac, déplacé tel quel)."""
import io, json, os, subprocess

from PIL import Image

from . import coreaudio as audio

NAME = "macos"
DATA = os.path.expanduser("~/Library/Application Support/StreamDock293")
FONT_PATHS = ["/System/Library/Fonts/SFNS.ttf", "/System/Library/Fonts/Helvetica.ttc",
              "/Library/Fonts/Arial Unicode.ttf"]
EMOJI_FONT, EMOJI_SIZE = "/System/Library/Fonts/Apple Color Emoji.ttc", 160
WIDGET_FONTS = ["/System/Library/Fonts/SFNSRounded.ttf", "/System/Library/Fonts/SFNS.ttf"]
WIDGET_FONTS_BY_WEIGHT = {}
INPUT, OUTPUT = audio.INPUT, audio.OUTPUT


def system_idle():
    """Secondes depuis la dernière action clavier / souris / trackpad sur le Mac."""
    try:
        import Quartz
        return Quartz.CGEventSourceSecondsSinceLastEventType(
            Quartz.kCGEventSourceStateHIDSystemState, Quartz.kCGAnyInputEventType)
    except Exception:
        return 0

KEYCODES = {"return": 36, "enter": 36, "tab": 48, "space": 49, "delete": 51, "backspace": 51,
            "escape": 53, "esc": 53, "left": 123, "right": 124, "down": 125, "up": 126,
            "home": 115, "end": 119, "pageup": 116, "pagedown": 121, "forwarddelete": 117,
            **{f"f{i}": c for i, c in zip(range(1, 13), [122, 120, 99, 118, 96, 97, 98, 100, 101, 109, 103, 111])}}
MODS = {"cmd": "command down", "command": "command down", "shift": "shift down",
        "alt": "option down", "option": "option down", "opt": "option down",
        "ctrl": "control down", "control": "control down"}

def osa(script): subprocess.Popen(["osascript", "-e", script])

def hotkey(spec):
    parts = [p.strip().lower() for p in spec.split("+") if p.strip()]
    if not parts: return
    key, mods = parts[-1], [MODS[p] for p in parts[:-1] if p in MODS]
    using = f" using {{{', '.join(mods)}}}" if mods else ""
    if key in KEYCODES:
        osa(f'tell application "System Events" to key code {KEYCODES[key]}{using}')
    else:
        osa(f'tell application "System Events" to keystroke {json.dumps(key)}{using}')

APP_DIRS = ["/Applications", "/System/Applications", "/System/Applications/Utilities",
            os.path.expanduser("~/Applications"), "/Applications/Utilities"]

def find_app(name):
    """Retrouve le chemin d'une app à partir de son nom (dépôt depuis un navigateur)."""
    name = os.path.basename(name)
    if not name.endswith(".app"): name += ".app"
    for d in APP_DIRS:
        p = os.path.join(d, name)
        if os.path.isdir(p): return p
    return None

def file_icon(path):
    """Icône macOS d'une app / d'un fichier, en image PIL RGBA (la plus grande taille dispo)."""
    try:
        from AppKit import NSWorkspace, NSBitmapImageRep, NSBitmapImageFileTypePNG
        img = NSWorkspace.sharedWorkspace().iconForFile_(path)
        img.setSize_((256, 256))
        reps = NSBitmapImageRep.imageRepsWithData_(img.TIFFRepresentation()) or []
        best = max(reps, key=lambda r: r.pixelsWide(), default=None)
        if best is not None:
            png = best.representationUsingType_properties_(NSBitmapImageFileTypePNG, {})
            return Image.open(io.BytesIO(bytes(png))).convert("RGBA")
    except Exception as e:
        print("icône (AppKit) :", e, flush=True)
    try:  # sans AppKit : fichier .icns déclaré dans l'Info.plist de l'app
        import plistlib
        with open(os.path.join(path, "Contents", "Info.plist"), "rb") as f:
            name = plistlib.load(f).get("CFBundleIconFile", "")
        if name and not name.endswith(".icns"): name += ".icns"
        return Image.open(os.path.join(path, "Contents", "Resources", name)).convert("RGBA")
    except Exception:
        return None

def display_name(path):
    try:
        from AppKit import NSFileManager
        n = str(NSFileManager.defaultManager().displayNameAtPath_(path))
    except Exception:
        n = os.path.basename(path.rstrip("/"))
    return n[:-4] if n.endswith(".app") else n

NX_PLAY, NX_NEXT, NX_PREV = 16, 19, 20  # touches multimédia (comme le clavier Apple)

def media_key(code):
    """Simule une touche multimédia : marche avec Musique, Spotify, YouTube dans le navigateur…"""
    from AppKit import NSEvent
    import Quartz
    for down in (True, False):
        st = 0xa if down else 0xb
        ev = NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
            14, (0, 0), st << 8, 0, 0, None, 8, (code << 16) | (st << 8), -1)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev.CGEvent())

PLAYER_SCRIPT = '''
if application "Spotify" is running then
  tell application "Spotify" to if player state is playing then
    %(cmd)s
    return "Spotify"
  end if
end if
if application "Music" is running then
  tell application "Music" to if player state is playing then
    %(cmd)s
    return "Music"
  end if
end if
if application "Spotify" is running then
  tell application "Spotify" to %(cmd)s
  return "Spotify"
end if
if application "Music" is running then
  tell application "Music" to %(cmd)s
  return "Music"
end if
return "none"
'''

def player(cmd, code):
    """Pilote directement Spotify / Musique (sans l'autorisation Accessibilité) ;
    sinon (YouTube dans le navigateur…) simule la touche multimédia du clavier."""
    try:
        out = subprocess.run(["osascript", "-e", PLAYER_SCRIPT % {"cmd": cmd}],
                             capture_output=True, text=True, timeout=6)
        if out.stdout.strip() not in ("", "none"): return
        if out.stderr.strip(): print("lecteur :", out.stderr.strip(), flush=True)
    except Exception as e:
        print("lecteur :", e, flush=True)
    media_key(code)

def accessibility_ok():
    """L'app a-t-elle l'autorisation Accessibilité (raccourcis, texte, touches multimédia) ?"""
    try:
        import ctypes
        ax = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
        return bool(ax.AXIsProcessTrusted())
    except Exception:
        return True

NP_SCRIPT = '''
if application "Spotify" is running then
  tell application "Spotify"
    if player state is playing then return (name of current track) & linefeed & (artist of current track)
  end tell
end if
if application "Music" is running then
  tell application "Music"
    if player state is playing then return (name of current track) & linefeed & (artist of current track)
  end tell
end if
return ""
'''

def is_muted():
    try:
        out = subprocess.run(["osascript", "-e", "output muted of (get volume settings)"],
                             capture_output=True, text=True, timeout=3).stdout.strip()
        return {"true": True, "false": False}.get(out)
    except Exception:
        return None

def now_playing():
    try:
        out = subprocess.run(["osascript", "-e", NP_SCRIPT], capture_output=True, text=True, timeout=4).stdout.strip()
        if out:
            t, _, a = out.partition("\n"); return (t or "Lecture en cours", a)
    except Exception:
        pass
    return None




# ---------------------------------------------------------------- interface commune avec Windows / Linux
def open_target(v):
    if v.endswith(".app") or "/" in v or "://" in v: subprocess.Popen(["open", v])
    else: subprocess.Popen(["open", "-a", v])

def type_text(v): osa(f'tell application "System Events" to keystroke {json.dumps(v)}')
def volume_up(): osa("set volume output volume ((output volume of (get volume settings)) + 6)")
def volume_down(): osa("set volume output volume ((output volume of (get volume settings)) - 6)")
def toggle_mute(): osa("set volume output muted (not (output muted of (get volume settings)))")
def play_pause(): player("playpause", NX_PLAY)
def next_track(): player("next track", NX_NEXT)
def prev_track(): player("previous track", NX_PREV)
def audio_toggle(name, scope): return audio.toggle(name, scope)
def audio_is_muted(name, scope): return audio.is_muted(name, scope)
