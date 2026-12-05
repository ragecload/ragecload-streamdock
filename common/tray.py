"""App Windows / Linux : icône dans la zone de notification + configuration dans le navigateur.

Même fonctionnement que le menu de la version Mac :
éteindre l'écran, mise en veille si inactif, configurer, accès navigateur, quitter.
"""
import os, sys, threading, time, webbrowser

from PIL import Image, ImageDraw

import streamdock
import autostart

IDLE_CHOICES = [0, 1, 2, 5, 10, 15, 30, 60]
PORT_CHOICES = [8765, 8766, 8780, 9000, 18765, 28765]


def make_icon(dark=False, size=64):
    """Grille 3 x 3 (ou une lune quand l'écran du Stream Dock est éteint)."""
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if dark:
        d.ellipse((8, 8, size - 8, size - 8), fill=(235, 235, 245, 255))
        d.ellipse((22, 2, size + 4, size - 18), fill=(0, 0, 0, 0))
        return im
    c, g = (size - 12) // 3, 4
    for r in range(3):
        for k in range(3):
            x, y = 4 + k * (c + g) - 2, 4 + r * (c + g) - 2
            d.rounded_rectangle((x, y, x + c - 2, y + c - 2), radius=4, fill=(235, 235, 245, 255))
    return im


def already_running():
    """Une autre instance tient déjà le port de l'interface : on ne lance pas un 2e pilote (il se battrait pour l'USB)."""
    import socket
    try:
        socket.create_connection(("127.0.0.1", streamdock.PORT), timeout=0.5).close()
    except OSError:
        return False
    msg = "Stream Dock est déjà ouvert : utilise son icône dans la zone de notification."
    print(msg, flush=True)
    if sys.platform == "win32" and "--background" not in sys.argv:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, msg, "Stream Dock", 0x40)
    return True


def watch_power(dock):
    """Ordinateur qui s'éteint / se met en veille : écran du Stream Dock noir ; au réveil, il revient."""
    import atexit, signal
    atexit.register(dock.power_off)
    def term(*_):
        dock.power_off(); os._exit(0)
    try: signal.signal(signal.SIGTERM, term)   # Linux : arrêt de la session / de la machine
    except (ValueError, AttributeError): pass
    target = _win_power if sys.platform == "win32" else _linux_sleep
    threading.Thread(target=target, args=(dock,), daemon=True).start()


def _linux_sleep(dock):
    """Veille sous Linux : signal PrepareForSleep de systemd-logind, lu avec gdbus (s'il est installé)."""
    import shutil, subprocess
    if not shutil.which("gdbus"): return
    try:
        p = subprocess.Popen(["gdbus", "monitor", "--system", "--dest", "org.freedesktop.login1",
                              "--object-path", "/org/freedesktop/login1"], stdout=subprocess.PIPE, text=True)
        for line in p.stdout:
            if "PrepareForSleep" in line:
                if "true" in line: dock.power_off()
                elif "false" in line: dock.power_on()
    except Exception as e:
        print("Suivi de la veille indisponible :", e, flush=True)


def _win_power(dock):
    """Windows : fenêtre cachée qui reçoit l'arrêt (WM_QUERYENDSESSION) et la veille (WM_POWERBROADCAST)."""
    try:
        import ctypes
        from ctypes import wintypes
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        LRESULT = ctypes.c_ssize_t
        WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.DefWindowProcW.restype = LRESULT

        def proc(h, m, w, l):
            if m == 0x218:                                   # WM_POWERBROADCAST
                if w == 0x4: dock.power_off()                # PBT_APMSUSPEND : mise en veille
                elif w in (0x7, 0x12): dock.power_on()       # PBT_APMRESUMESUSPEND / PBT_APMRESUMEAUTOMATIC
                return 1
            if m == 0x11: dock.power_off(); return 1         # WM_QUERYENDSESSION : arrêt / déconnexion
            return user32.DefWindowProcW(h, m, w, l)

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                        ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                        ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                        ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]
        cb = WNDPROC(proc)
        wc = WNDCLASSW(lpfnWndProc=cb, lpszClassName="StreamDockPower", hInstance=kernel32.GetModuleHandleW(None))
        user32.RegisterClassW(ctypes.byref(wc))
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                           ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                           wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
        if not user32.CreateWindowExW(0, "StreamDockPower", "Stream Dock", 0, 0, 0, 0, 0, None, None, wc.hInstance, None):
            return
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg)); user32.DispatchMessageW(ctypes.byref(msg))
    except Exception as e:
        print("Suivi de l'arrêt / de la veille indisponible :", e, flush=True)


def main():
    if already_running(): return
    url = streamdock.start(serve=True)
    watch_power(streamdock.dock)
    autostart.refresh()
    background = "--background" in sys.argv
    print("Interface :", url, flush=True)
    try:
        import pystray
        from pystray import Menu, MenuItem as Item
    except Exception as e:  # pas de zone de notification : on garde le pilote et l'interface web
        print("Icône de notification indisponible :", e, flush=True)
        if not background: webbrowser.open(url)
        while True: time.sleep(3600)

    d = streamdock.dock

    def toggle_dark(icon, _): d.set_dark(not d.dark)

    def set_idle(m):
        def f(icon, _):
            with streamdock.lock:
                streamdock.cfg["idle_minutes"] = m; streamdock.save_config()
        return f

    def toggle_web(icon, _): streamdock.set_web_enabled(not streamdock.web_enabled())

    def toggle_auto(icon, _):
        err = autostart.set_enabled(not autostart.enabled())
        if err: print(err, flush=True)
        icon.update_menu()

    def set_port(p):
        def f(icon, _):
            err = streamdock.set_port(p)
            if err:
                print(err, flush=True)
                try: icon.notify(err, "Stream Dock")
                except Exception: pass
            icon.update_menu()
        return f

    def toggle_lan(icon, _):
        err = streamdock.set_lan_enabled(not streamdock.lan_enabled())
        if err:
            try: icon.notify(err, "Stream Dock")
            except Exception: print(err, flush=True)
        icon.update_menu()

    def copy(text):
        try:
            import tkinter
            r = tkinter.Tk(); r.withdraw(); r.clipboard_clear(); r.clipboard_append(text); r.update(); r.destroy()
        except Exception:
            print(text, flush=True)

    def new_code(icon, _):
        streamdock.new_lan_code(); icon.update_menu()

    def quit_(icon, _):
        d.power_off()
        icon.stop()

    menu = Menu(
        Item(lambda _: "Rallumer l'écran du Stream Dock" if d.dark else "Éteindre l'écran du Stream Dock", toggle_dark),
        Menu.SEPARATOR,
        Item(lambda _: "● Appareil USB branché" if d.connected else "○ Appareil USB non détecté", None, enabled=False),
        Menu.SEPARATOR,
        Item("Mise en veille si inactif", Menu(*[
            Item("Jamais" if m == 0 else f"Après {m} min", set_idle(m), radio=True,
                 checked=lambda _, m=m: streamdock.cfg.get("idle_minutes", 5) == m) for m in IDLE_CHOICES])),
        Menu.SEPARATOR,
        Item("Configurer…", lambda icon, _: webbrowser.open(streamdock.APP_URL), default=True),
        Item("Accès depuis le navigateur sans jeton", toggle_web, checked=lambda _: streamdock.web_enabled()),
        Item(lambda _: f"Port de l'interface ({streamdock.PORT})", Menu(*[
            Item(str(p) + (" (par défaut)" if p == streamdock.DEFAULT_PORT else ""), set_port(p), radio=True,
                 checked=lambda _, p=p: streamdock.PORT == p) for p in PORT_CHOICES])),
        Menu.SEPARATOR,
        Item("Accès depuis le réseau local (avec code)", toggle_lan, checked=lambda _: streamdock.lan_enabled()),
        Item(lambda _: f"Copier l'adresse : {streamdock.lan_url() or 'introuvable'}",
             lambda icon, _: copy(streamdock.lan_url() or ""), visible=lambda _: streamdock.lan_enabled()),
        Item(lambda _: f"Copier le code d'accès : {streamdock.lan_code()}",
             lambda icon, _: copy(streamdock.lan_code()), visible=lambda _: streamdock.lan_enabled()),
        Item("Nouveau code d'accès", new_code, visible=lambda _: streamdock.lan_enabled()),
        Menu.SEPARATOR,
        Item("Lancer au démarrage", toggle_auto, checked=lambda _: autostart.enabled(), enabled=autostart.available()),
        Menu.SEPARATOR,
        Item("Quitter Stream Dock", quit_),
    )
    icon = pystray.Icon("streamdock", make_icon(False), "Stream Dock", menu)

    def watch():  # met à jour l'icône et le menu (écran éteint, appareil branché…)
        last = None
        while True:
            cur = (d.dark, d.connected)
            if cur != last:
                last = cur
                try:
                    icon.icon = make_icon(d.dark)
                    icon.update_menu()
                except Exception:
                    pass
            time.sleep(1)

    def setup(icon):
        icon.visible = True
        threading.Thread(target=watch, daemon=True).start()
        if not background: webbrowser.open(streamdock.APP_URL)

    icon.run(setup)


if __name__ == "__main__":
    main()
