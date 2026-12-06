# Stream Dock — macOS, Windows, Linux

<p align="center"><img src="docs/stream-dock-293s.png" width="640" alt="Le Stream Dock 293S de Mirabox, configuré avec cette app"></p>

**L'application pour le Stream Dock 293S de Mirabox.** Le Stream Dock 293S est un petit pavé USB de 15 touches à écran (chaque touche affiche son image) et d'un écran vertical à droite. Cette app permet de le configurer et de le faire marcher sur Mac, Windows et Linux : choisir l'image de chaque touche, ce qu'elle fait quand on appuie (ouvrir une app, contrôler la musique, OBS, Twitch…), et les widgets de l'écran de droite.

C'est une app libre et indépendante, qui remplace le logiciel du fabricant. Elle n'est pas éditée par Mirabox. Elle parle directement à l'appareil en USB (HID, `5548:6670`), et reconnaît aussi le même modèle vendu sous d'autres marques.

L'illustration ci-dessus est dessinée à partir de vraies touches et de vrais widgets de l'app.

- Icône dans la barre des menus (Mac) ou la zone de notification (Windows, Linux), fonctionne en arrière-plan ; les options (veille, transition, démarrage, OBS, Twitch, accès, port) sont réunies dans la fenêtre **⚙︎ Réglages**, avec un bouton « ? » qui explique chaque champ
- « Lancer au démarrage » (⚙︎ Réglages → Général) : l'app démarre en arrière-plan, sans fenêtre, à l'ouverture de session (activé d'office par `install.sh` sous Linux)
- 15 touches : texte, image, couleurs ; actions : ouvrir une app/fichier/URL, commande shell, raccourci clavier, taper un texte, volume, changement de page
- Glisser une app (Finder, Dock, Launchpad) ou un fichier sur une touche : icône et lancement ajoutés automatiquement, puis modifiables ; le nom est gardé mais ne s'affiche que si on coche « Afficher un texte » ; plusieurs apps d'un coup remplissent les touches libres suivantes
- Touches à deux états (va-et-vient) : chaque appui exécute l'action de l'état affiché puis passe à l'autre (ex. ▶︎ lecture / ⏸ pause), avec option « suivre la musique » (Spotify / Musique)
- Actions multimédia : lecture/pause, morceau suivant/précédent (comme les touches du clavier)
- **OBS Studio** (pour animer un stream) : lancer une source média (son, vidéo — affichée puis relancée depuis le début), changer de scène, afficher / masquer une source. Passe par OBS WebSocket 5, intégré à OBS 28+ : dans OBS, Outils → Paramètres du serveur WebSocket → Activer ; puis dans l'app, ⚙︎ Réglages → OBS (adresse, port 4455, mot de passe). Les scènes et sources d'OBS sont proposées dans la liste
- **Points de chaîne Twitch** : quand un spectateur échange une récompense, l'app lance un son, un média OBS, change de scène… (voir [Twitch](#twitch))
- **Jouer un son** directement sur l'ordinateur, sans OBS : importer un fichier audio (mp3, wav, m4a, ogg, flac…) depuis l'éditeur, ou donner son chemin ; un nouvel appui arrête le son. Le son passe dans le stream seulement si OBS capture le son du bureau. Lecteur : afplay (Mac), Windows Media (Windows), mpv / ffplay / paplay (Linux)
- Couper / rétablir le micro ou le son d'un appareil audio (fifine SC3 par défaut, ou un autre par son nom), avec icône qui suit l'état réel. Les autres boutons de la SC3 (RGB, effets de voix, auto-tune, pads, mute par voie) ne sont pas pilotables depuis l'ordinateur : la table n'accepte aucune commande USB
- Mise en veille de l'écran quand le Mac n'est plus utilisé (délai réglable dans ⚙︎ Réglages, 5 min par défaut), et « Éteindre l’écran du Stream Dock » en tête du menu de la barre des menus (icône lune quand il est éteint) ou par une touche (ex. pendant un film) ; un appui sur une touche rallume
- Transitions entre les pages au choix (fondu enchaîné, vague, rideau, diagonale, depuis le centre, dissolution) avec durée réglable et bouton pour essayer ; seules les touches changent, la colonne des widgets n’est jamais touchée
- Dossiers d'icônes : une touche « Dossier » affiche un aperçu de son contenu et ouvre un sous-ensemble de touches (touche Retour en haut à gauche) ; glisser une touche ou une app sur un dossier la range dedans, sur « Retour » la ressort ; icône de « Retour » au choix (par dossier ou pour tous) ; dossiers imbriqués possibles
- Plusieurs pages (renommables, y compris la première), glisser-déposer pour échanger deux touches, luminosité ; **copier-coller d'une touche au clavier** (⌘C / ⌘V sur Mac, Ctrl+C / Ctrl+V ailleurs) vers une autre touche, une autre page ou un autre dossier (les dossiers ne se copient pas)
- Colonne de droite (écran continu de 3 zones) : widgets flat design sur 1 à 3 zones — horloge, CPU, RAM, disque, réseau, batterie, uptime, musique en cours, texte libre ; couleur d’accent et couleur de fond au choix pour chaque widget
- Reconnexion automatique ; serveur local uniquement sur `127.0.0.1`, port 8765 par défaut (modifiable dans ⚙︎ Réglages → Accès). Option **« Accès depuis le réseau local »** (désactivée par défaut) : ouvre l'interface aux autres appareils du réseau (`http://<ip-de-la-machine>:<port>/`), protégée par un code d'accès affiché dans ⚙︎ Réglages → Accès ; « Nouveau code d'accès » déconnecte les appareils déjà connectés
- Option **« Accès depuis le navigateur »** (⚙︎ Réglages → Accès) : une fois décochée, le port est fermé dès que la fenêtre de l'app est fermée, et même quand elle est ouverte seule la fenêtre de l'app (jeton secret) y a accès

## Aperçu

<table>
<tr>
<td width="50%" valign="top"><img src="docs/captures/1-accueil.png" width="100%" alt="Page d'accueil"><br><b>Page d'accueil</b> : apps, multimédia, son, widgets horloge, CPU et RAM</td>
<td width="50%" valign="top"><img src="docs/captures/2-touche-app.png" width="100%" alt="Touche d'une app"><br><b>Touche d'une app</b> (ici le Terminal)</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/captures/3-touche-deux-etats.png" width="100%" alt="Touche à deux états"><br><b>Touche à deux états</b> ▶︎ / ⏸ qui suit la musique</td>
<td width="50%" valign="top"><img src="docs/captures/4-widgets.png" width="100%" alt="Widgets"><br><b>Colonne de droite</b> : widget, hauteur, couleurs d'accent et de fond</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/captures/8-action-obs.png" width="100%" alt="Action OBS"><br><b>Action OBS</b> : lancer une source média</td>
<td width="50%" valign="top"><img src="docs/captures/12-aide.png" width="100%" alt="Bulle d'aide"><br><b>Bouton « ? »</b> : explication affichée à côté du champ</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/captures/9-reglages.png" width="100%" alt="Réglages"><br><b>⚙︎ Réglages</b> : veille, transition, démarrage</td>
<td width="50%" valign="top"><img src="docs/captures/11-reglages-acces.png" width="100%" alt="Réglages, accès"><br><b>⚙︎ Réglages → Accès</b> : navigateur, réseau local, port</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/captures/10-twitch.png" width="100%" alt="Twitch"><br><b>Points de chaîne Twitch</b> : récompense → action</td>
<td width="50%" valign="top"><img src="docs/captures/7-code-acces-reseau.png" width="100%" alt="Code d'accès réseau"><br><b>Accès depuis le réseau local</b> : code demandé aux autres appareils</td>
</tr>
</table>

## Twitch

Bouton **Twitch** en haut de la fenêtre. Il faut une chaîne Affiliée ou Partenaire (points de chaîne), et l'app doit tourner pendant le stream.

1. **Client ID**, une seule fois : sur [dev.twitch.tv/console/apps](https://dev.twitch.tv/console/apps), « Register Your Application » :
   nom au choix, OAuth Redirect URL `http://localhost`, catégorie « Application Integration », type de client **Public**.
   Copier le Client ID dans l'app. (Pour une version distribuée, il peut être intégré dans `common/twitch.py`, `DEFAULT_CLIENT_ID`.)
2. **Se connecter à Twitch** : l'app affiche un code à valider sur twitch.tv/activate. Aucun mot de passe ne passe par l'app.
3. **Récompense → action** : son local, média OBS, scène OBS, afficher / masquer une source, raccourci, texte, ouvrir.

Les récompenses créées depuis l'app sont validées quand l'action réussit, et les points sont rendus au spectateur si
elle échoue (OBS fermé…) ; elles peuvent être supprimées depuis l'app. Réception en direct par EventSub WebSocket : rien à héberger.

## Organisation du dépôt

| Dossier | Contenu |
|---|---|
| [`common/`](common) | Code partagé : pilote USB, rendu des touches et widgets, serveur local, interface (`ui.html`), icône de notification Windows/Linux (`tray.py`) |
| [`common/plat/`](common/plat) | Ce qui dépend du système : `macos.py` (+ `coreaudio.py`), `windows.py`, `linux.py` |
| [`macos/`](macos) | App Mac (`app.py`), compilation (`build.sh`), app prête : [`macos/release/`](macos/release) |
| [`windows/`](windows) | Lanceur, compilation (`build.bat`), app prête : [`windows/release/`](windows/release) |
| [`linux/`](linux) | Lanceur, compilation (`build.sh`), règle USB, installation, app prête : [`linux/release/`](linux/release) |

La configuration est enregistrée dans : Mac `~/Library/Application Support/StreamDock293/` ·
Windows `%APPDATA%\StreamDock293\` · Linux `~/.config/streamdock293/`.

## macOS

App prête : [`macos/release/Stream-Dock-macOS.zip`](macos/release/Stream-Dock-macOS.zip) (Mac Apple Silicon, macOS 12+).
Décompresser, glisser `Stream Dock.app` dans Applications. L'app n'est pas signée : si macOS la bloque après un téléchargement,

```bash
xattr -dr com.apple.quarantine "/Applications/Stream Dock.app"
```

Compiler : `macos/build.sh` (crée `macos/dist/Stream Dock.app` et met à jour le zip).

Autorisations : **Accessibilité** (raccourcis, taper un texte, touches multimédia hors Spotify/Musique) et **Automatisation** (Spotify / Musique).

## Windows 10 / 11

Pas encore d'app prête dans le dépôt : un `.exe` Windows ne peut être compilé que sous Windows.
Sur le PC : installer [Python 3.12](https://www.python.org/downloads/) (cocher « Add python.exe to PATH »), puis double-cliquer
`windows\build.bat`. Résultat : `windows\dist\Stream Dock\Stream Dock.exe` et `windows\release\Stream-Dock-Windows.zip`.
Pour tester sans compiler : `windows\run-dev.bat` (après un premier `build.bat`).

Icône dans la zone de notification (près de l'horloge) ; « Configurer le Stream Dock… » ouvre la configuration dans le navigateur.
Raccourcis : `ctrl+c`, `win+d`, `alt+tab`… (`cmd` = Ctrl). Son, micro (fifine) : API audio de Windows.
Musique en cours : contrôles multimédias de Windows (Spotify, navigateur…).

## Linux

Apps prêtes : [`linux/release/`](linux/release) — `Stream-Dock-Linux-x86_64.tar.gz` (PC) et
`Stream-Dock-Linux-aarch64.tar.gz` (ARM, Raspberry Pi 4/5). Compilées sur Debian 11 : Ubuntu 20.04+, Debian 11+, Fedora, Mint, Arch…

```bash
tar xzf Stream-Dock-Linux-x86_64.tar.gz
cd Stream-Dock-Linux-x86_64 && ./install.sh
```

`install.sh` installe l'app dans `~/.local/opt/stream-dock`, l'ajoute au menu des applications et au démarrage de session,
et pose la règle USB (`/etc/udev/rules.d/99-streamdock.rules`, mot de passe demandé) pour accéder au Stream Dock sans sudo.

Outils conseillés : `playerctl` (musique), `xdotool` (raccourcis, X11) ou `ydotool` (Wayland), `pactl` (son, micro),
`libxss1` (mise en veille auto, X11). Sous GNOME, l'icône de notification demande l'extension « AppIndicator ».
Compiler : `linux/build.sh` (Docker, sur Mac ou PC) ou `linux/build.sh --native` (directement sous Linux).

## Sans compiler (développement)

```bash
python3 -m venv .venv && .venv/bin/pip install -r macos/requirements.txt   # ou windows/ / linux/
.venv/bin/python common/streamdock.py      # pilote + interface sur http://127.0.0.1:8765
```


## Protocole (pour mémoire)

Rapports HID de 512 octets précédés d'un octet d'ID 0. Commandes `CRT\0\0` + `DIS` (réveil), `LIG` (luminosité), `CLE` (effacer), `BAT` (image : taille JPEG sur 2 octets + n° de touche, puis données par blocs de 512), `STP` (rafraîchir), `CONNECT` (keep-alive). Images JPEG 85×85 (touches) / 80×80 (colonne), tournées de 90°. Appui : rapport `ACK\0\0OK\0\0`, octet 9 = n° de touche.

## Licence

Gratuit et libre, sous licence [MIT](LICENSE) : utilise, modifie et partage l'app comme tu veux, en gardant la mention de copyright.
Projet indépendant, sans lien avec Mirabox ni les autres marques citées.
