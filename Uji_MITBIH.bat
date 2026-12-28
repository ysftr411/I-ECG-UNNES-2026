@echo off
rem Klik dua kali berkas ini untuk membuka jendela pengujian MIT-BIH.
cd /d "%~dp0"
set PY=py -3
%PY% --version >nul 2>&1 || set PY=python
%PY% --version >nul 2>&1 || (
  echo Python belum terpasang. Unduh dari https://www.python.org/downloads/
  echo lalu centang "Add python.exe to PATH" saat memasang.
  pause & exit /b 1
)
%PY% -c "import numpy, scipy, pandas, matplotlib, pywt, serial, openpyxl, PIL" >nul 2>&1 || (
  echo Memasang pustaka yang dibutuhkan. Hanya sekali, perlu internet...
  %PY% -m pip install -r requirements.txt || (pause & exit /b 1)
)
%PY% src\uji_mitbih.py || pause
