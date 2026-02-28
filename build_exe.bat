@echo off
setlocal

if not exist .venv (
    py -m venv .venv
)

call .venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt pyinstaller

pyinstaller --noconfirm --onefile --windowed --name BookCoverGenerator app.py

echo.
echo Done. EXE file: dist\BookCoverGenerator.exe
pause
