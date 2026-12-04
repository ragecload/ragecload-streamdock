#!/bin/bash
# Installe Stream Dock pour l'utilisateur courant (sans toucher au système, sauf la règle USB).
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/.local/opt/stream-dock"
ICON="$HOME/.local/share/icons/stream-dock.png"
mkdir -p "$HOME/.local/opt" "$HOME/.local/share/applications" "$HOME/.local/share/icons" "$HOME/.config/autostart"
rm -rf "$DEST"; cp -r "$DIR/stream-dock" "$DEST"
cp "$DIR/stream-dock.png" "$ICON"
sed "s|@BIN@|$DEST/stream-dock|; s|@ICON@|$ICON|" "$DIR/stream-dock.desktop" > "$HOME/.local/share/applications/stream-dock.desktop"
# Démarrage automatique à l'ouverture de session (en arrière-plan, sans ouvrir le navigateur)
sed "s|@BIN@|$DEST/stream-dock --background|; s|@ICON@|$ICON|" "$DIR/stream-dock.desktop" > "$HOME/.config/autostart/stream-dock.desktop"
echo "App installée dans $DEST"
echo
echo "Règle USB pour accéder au Stream Dock sans sudo (mot de passe administrateur demandé) :"
sudo cp "$DIR/99-streamdock.rules" /etc/udev/rules.d/99-streamdock.rules
sudo udevadm control --reload-rules && sudo udevadm trigger
echo
echo "Débranche puis rebranche le Stream Dock, puis lance « Stream Dock » depuis le menu des applications."
echo "Conseillé : sudo apt install playerctl xdotool pulseaudio-utils libxss1 gir1.2-ayatanaappindicator3-0.1   (ou l'équivalent de ta distribution)"
