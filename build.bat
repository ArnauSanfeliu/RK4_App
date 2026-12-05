@echo off
cd /d "%~dp0"

if not exist .venv\Scripts\python.exe (
    python -m venv .venv || goto :error
)
set PY=.venv\Scripts\python.exe

%PY% -m pip install -r requirements.txt pyinstaller || goto :error

%PY% -m PyInstaller --noconfirm --clean --onefile --windowed --name RK4 ^
  --icon assets\rk4.ico ^
  --add-data "assets;assets" ^
  --add-data "fonts;fonts" ^
  --add-data "docs;docs" ^
  main.py || goto :error

echo.
echo Fet! L'exe es a dist\RK4.exe
pause
exit /b 0

:error
echo.
echo ERROR: no s'ha pogut crear l'exe. Mira els missatges de dalt.
pause
exit /b 1