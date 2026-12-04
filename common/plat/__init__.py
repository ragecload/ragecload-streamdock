"""Choix des fonctions propres au système : macOS, Windows ou Linux."""
import sys

if sys.platform == "darwin":
    from .macos import *          # noqa: F401,F403
elif sys.platform.startswith("win"):
    from .windows import *        # noqa: F401,F403
else:
    from .linux import *          # noqa: F401,F403
