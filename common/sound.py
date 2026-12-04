"""Lecture d'un son directement sur l'ordinateur (sans OBS), avec le lecteur fourni par le système.

macOS : afplay. Windows : PowerShell (MediaPlayer de Windows). Linux : mpv, ffplay, pw-play, paplay ou aplay.
Un nouvel appui sur la touche pendant la lecture arrête le son.
"""
import os, shutil, subprocess, sys, threading

EXTS = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".aif", ".aiff", ".opus")

_lock = threading.Lock()
_playing = {}   # chemin -> processus en cours


class SoundError(Exception):
    pass


_WIN_PS = ("Add-Type -AssemblyName PresentationCore; $p = New-Object System.Windows.Media.MediaPlayer; "
           "$p.Volume = [double]$env:SD_VOL; $p.Open([uri]$env:SD_SOUND); $p.Play(); $t = 0; "
           "while (-not $p.NaturalDuration.HasTimeSpan -and $t -lt 100) { Start-Sleep -m 50; $t++ }; "
           "if ($p.NaturalDuration.HasTimeSpan) { Start-Sleep -m ([int]$p.NaturalDuration.TimeSpan.TotalMilliseconds + 200) }")


def _command(path, volume):
    if sys.platform == "darwin":
        return ["afplay", "-v", str(volume), path], {}
    if sys.platform == "win32":
        env = dict(os.environ, SD_SOUND=path, SD_VOL=str(volume))
        return (["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", _WIN_PS],
                {"env": env, "creationflags": 0x08000000})   # CREATE_NO_WINDOW
    pct = str(int(volume * 100))
    for tool, args in (("mpv", ["--no-video", "--really-quiet", f"--volume={pct}"]),
                       ("ffplay", ["-nodisp", "-autoexit", "-loglevel", "quiet", "-volume", pct]),
                       ("pw-play", [f"--volume={volume}"]), ("paplay", []), ("aplay", ["-q"])):
        if shutil.which(tool):
            return [tool, *args, path], {}
    raise SoundError("Aucun lecteur audio trouvé : installe mpv (ou ffmpeg) sur cet ordinateur")


def toggle(path, volume=1.0):
    """Lance le son, ou l'arrête s'il est déjà en cours. Renvoie True s'il joue maintenant."""
    if not path or not os.path.isfile(path):
        raise SoundError(f"Fichier son introuvable : {os.path.basename(path) if path else '(aucun)'}")
    with _lock:
        p = _playing.pop(path, None)
        if p and p.poll() is None:
            p.terminate()
            return False
        cmd, kw = _command(path, max(0.0, min(1.0, volume)))
        try:
            _playing[path] = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                              stderr=subprocess.DEVNULL, **kw)
        except OSError as e:
            raise SoundError(f"Impossible de lancer le lecteur audio : {e}")
        return True


def stop_all():
    with _lock:
        for p in _playing.values():
            if p.poll() is None: p.terminate()
        _playing.clear()
