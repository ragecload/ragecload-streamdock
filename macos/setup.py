import os, sys
from setuptools import setup

# Le code commun (pilote, rendu, interface) est dans ../common
COMMON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common")
sys.path.insert(0, COMMON)

setup(
    app=["app.py"],
    data_files=[os.path.join(COMMON, "ui.html"), os.path.join(COMMON, "login.html")],
    options={"py2app": {
        "iconfile": "AppIcon.icns",
        "packages": ["PIL", "psutil", "certifi"], "includes": ["streamdock", "widgets", "obs", "sound", "twitch", "ws", "autostart", "plat", "plat.macos", "plat.coreaudio", "hid", "Quartz"],
        "excludes": ["plat.windows", "plat.linux", "pystray", "pynput"],
        "plist": {
            "CFBundleName": "Stream Dock",
            "CFBundleDisplayName": "Stream Dock",
            "CFBundleIdentifier": "local.streamdock293",
            "CFBundleShortVersionString": "1.0",
            "LSMinimumSystemVersion": "12.0",
            "NSAppleEventsUsageDescription": "Stream Dock envoie des raccourcis clavier et règle le volume.",
        },
    }},
)
