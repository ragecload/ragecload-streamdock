"""Lanceur Stream Dock (Windows / Linux) : icône de notification + pilote + interface web."""
import os, sys

# En développement, le code commun est dans ../common (dans l'app compilée, il est déjà inclus).
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))

import tray

if __name__ == "__main__":
    tray.main()
