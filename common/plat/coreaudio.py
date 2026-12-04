"""Couper / rétablir l'entrée (micro) ou la sortie d'un appareil audio via CoreAudio.

Sert aux actions « Couper le micro » / « Couper le son » d'un appareil précis
(ex. la table de mixage fifine SC3), sans dépendance supplémentaire.
"""
import ctypes
import struct

_ca = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
_cf = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")


def _cc(s):  # code à 4 lettres -> entier
    return struct.unpack(">I", s.encode())[0]


SYSTEM = 1
GLOBAL, INPUT, OUTPUT = _cc("glob"), _cc("inpt"), _cc("outp")
DEVICES, NAME, MUTE = _cc("dev#"), _cc("lnam"), _cc("mute")
DEFAULT = {INPUT: _cc("dIn "), OUTPUT: _cc("dOut")}


class _Addr(ctypes.Structure):
    _fields_ = [("sel", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("el", ctypes.c_uint32)]


for fn in ("AudioObjectGetPropertyDataSize", "AudioObjectGetPropertyData", "AudioObjectSetPropertyData"):
    getattr(_ca, fn).restype = ctypes.c_int32
_ca.AudioObjectHasProperty.restype = ctypes.c_bool
_cf.CFStringGetCString.restype = ctypes.c_bool
_cf.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
_cf.CFRelease.argtypes = [ctypes.c_void_p]


def _get(obj, sel, scope, ctype):
    a, v = _Addr(sel, scope, 0), ctype()
    size = ctypes.c_uint32(ctypes.sizeof(v))
    if _ca.AudioObjectGetPropertyData(obj, ctypes.byref(a), 0, None, ctypes.byref(size), ctypes.byref(v)):
        return None
    return v.value


def _name(dev):
    ref = _get(dev, NAME, GLOBAL, ctypes.c_void_p)
    if not ref: return ""
    buf = ctypes.create_string_buffer(256)
    ok = _cf.CFStringGetCString(ref, buf, 256, 0x08000100)  # UTF-8
    _cf.CFRelease(ref)
    return buf.value.decode("utf-8", "replace") if ok else ""


def devices():
    a, size = _Addr(DEVICES, GLOBAL, 0), ctypes.c_uint32(0)
    _ca.AudioObjectGetPropertyDataSize(SYSTEM, ctypes.byref(a), 0, None, ctypes.byref(size))
    ids = (ctypes.c_uint32 * (size.value // 4))()
    _ca.AudioObjectGetPropertyData(SYSTEM, ctypes.byref(a), 0, None, ctypes.byref(size), ids)
    return [(i, _name(i)) for i in ids]


def _has_mute(dev, scope):
    return _ca.AudioObjectHasProperty(dev, ctypes.byref(_Addr(MUTE, scope, 0)))


def find(name, scope):
    """Appareil dont le nom contient `name` (insensible à la casse) et qui a une coupure sur ce côté ;
    sans nom : un appareil fifine, sinon l'appareil par défaut du Mac."""
    want = (name or "").strip().lower()
    cands = [(i, n) for i, n in devices() if _has_mute(i, scope)]
    for key in ([want] if want else ["fifine"]):
        for i, n in cands:
            if key in n.lower(): return i
    if want: return None
    return _get(SYSTEM, DEFAULT[scope], GLOBAL, ctypes.c_uint32)


def is_muted(name, scope):
    dev = find(name, scope)
    if dev is None: return None
    v = _get(dev, MUTE, scope, ctypes.c_uint32)
    return None if v is None else bool(v)


def set_muted(name, scope, muted):
    dev = find(name, scope)
    if dev is None: raise OSError(f"Appareil audio introuvable : {name or 'fifine'}")
    v = ctypes.c_uint32(1 if muted else 0)
    if _ca.AudioObjectSetPropertyData(dev, ctypes.byref(_Addr(MUTE, scope, 0)), 0, None, 4, ctypes.byref(v)):
        raise OSError("Coupure refusée par l'appareil")


def toggle(name, scope):
    cur = is_muted(name, scope)
    set_muted(name, scope, not cur)
    return not cur


if __name__ == "__main__":
    for i, n in devices():
        print(i, n, "| micro coupé :", is_muted(n, INPUT) if _has_mute(i, INPUT) else "-",
              "| sortie coupée :", is_muted(n, OUTPUT) if _has_mute(i, OUTPUT) else "-")
