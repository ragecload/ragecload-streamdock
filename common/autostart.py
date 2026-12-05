"""« Lancer au démarrage » : l'app démarre en arrière-plan (sans fenêtre) à l'ouverture de session.

macOS : ~/Library/LaunchAgents/local.streamdock293.plist (ouvre l'app avec « open », donc une seule instance).
Windows : clé HKCU\\...\\Run « Stream Dock ».   Linux : ~/.config/autostart/stream-dock.desktop.
Seulement pour l'app compilée (en développement, available() renvoie False).
"""
import os, sys

LABEL = "local.streamdock293"
MAC_PLIST = os.path.expanduser(f"~/Library/LaunchAgents/{LABEL}.plist")
LINUX_DESKTOP = os.path.expanduser("~/.config/autostart/stream-dock.desktop")
WIN_KEY, WIN_NAME = r"Software\Microsoft\Windows\CurrentVersion\Run", "Stream Dock"


def _mac_app():
    """Chemin du « Stream Dock.app » en cours d'exécution (py2app), sinon None."""
    res = os.environ.get("RESOURCEPATH")
    if not res: return None
    app = os.path.dirname(os.path.dirname(res))
    return app if app.endswith(".app") else None


def _exe():
    """Exécutable de l'app compilée (Windows / Linux), sinon None."""
    return sys.executable if getattr(sys, "frozen", False) else None


def available():
    return bool(_mac_app() if sys.platform == "darwin" else _exe())


def enabled():
    if sys.platform == "darwin": return os.path.exists(MAC_PLIST)
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WIN_KEY) as k:
                winreg.QueryValueEx(k, WIN_NAME); return True
        except OSError:
            return False
    return os.path.exists(LINUX_DESKTOP)


def set_enabled(on):
    """Active / désactive. Renvoie un message d'erreur, ou None."""
    if on and not available(): return "Seulement possible depuis l'app installée"
    try:
        if sys.platform == "darwin": _mac(on)
        elif sys.platform == "win32": _win(on)
        else: _linux(on)
    except OSError as e:
        return f"Impossible de changer le démarrage automatique : {e}"
    return None


def refresh():
    """Au lancement : si l'option est active, met à jour le chemin de l'app (si elle a été déplacée)."""
    if available() and enabled(): set_enabled(True)


def _mac(on):
    if not on:
        if os.path.exists(MAC_PLIST): os.remove(MAC_PLIST)
        return
    import plistlib
    os.makedirs(os.path.dirname(MAC_PLIST), exist_ok=True)
    data = {"Label": LABEL, "RunAtLoad": True, "LimitLoadToSessionType": "Aqua",
            "ProgramArguments": ["/usr/bin/open", "-g", _mac_app(), "--args", "--background"]}
    with open(MAC_PLIST, "wb") as f: plistlib.dump(data, f)


def _win(on):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WIN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on: winreg.SetValueEx(k, WIN_NAME, 0, winreg.REG_SZ, f'"{_exe()}" --background')
        else:
            try: winreg.DeleteValue(k, WIN_NAME)
            except OSError: pass


def _linux(on):
    if not on:
        if os.path.exists(LINUX_DESKTOP): os.remove(LINUX_DESKTOP)
        return
    os.makedirs(os.path.dirname(LINUX_DESKTOP), exist_ok=True)
    icon = os.path.expanduser("~/.local/share/icons/stream-dock.png")
    with open(LINUX_DESKTOP, "w", encoding="utf-8") as f:
        f.write("[Desktop Entry]\nType=Application\nName=Stream Dock\nComment=Pilote et configuration du Stream Dock 293S\n"
                f"Exec=\"{_exe()}\" --background\nIcon={icon}\nTerminal=false\nCategories=Utility;\n")
