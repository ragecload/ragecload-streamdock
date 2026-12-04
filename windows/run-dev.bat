@echo off
rem Lance Stream Dock sans compiler (pour tester). Necessite d'avoir lance build.bat une fois.
cd /d "%~dp0"
call .venv-win\Scripts\activate.bat
python stream_dock.py
