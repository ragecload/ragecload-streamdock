@echo off
rem Compile Stream Dock pour Windows 10 / 11 (64 bits).
rem A lancer sur un PC Windows avec Python 3.12 installe (https://www.python.org, cocher "Add to PATH").
rem Resultat : windows\release\Stream-Dock-Windows.zip (dossier "Stream Dock" avec "Stream Dock.exe")
setlocal
cd /d "%~dp0"
if not exist .venv-win (py -3.12 -m venv .venv-win || python -m venv .venv-win)
call .venv-win\Scripts\activate.bat
python -m pip install -q --upgrade pip
python -m pip install -q -r requirements.txt || goto :err
rmdir /s /q build dist 2>nul
pyinstaller --noconfirm --windowed --name "Stream Dock" --icon icon.ico ^
  --paths ..\common --add-data "..\common\ui.html;." --add-data "..\common\login.html;." ^
  --hidden-import plat.windows --hidden-import pynput.keyboard._win32 --hidden-import pynput.mouse._win32 ^
  --hidden-import pystray._win32 --collect-submodules pycaw --collect-submodules comtypes ^
  --collect-all winrt --exclude-module plat.macos --exclude-module plat.linux ^
  stream_dock.py || goto :err
if not exist release mkdir release
del /q release\Stream-Dock-Windows.zip 2>nul
powershell -NoProfile -Command "Compress-Archive -Path 'dist\Stream Dock' -DestinationPath 'release\Stream-Dock-Windows.zip'"
echo.
echo OK : dist\Stream Dock\Stream Dock.exe et release\Stream-Dock-Windows.zip
goto :eof
:err
echo ECHEC de la compilation.
exit /b 1
