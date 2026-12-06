# -*- mode: python ; coding: utf-8 -*-
# Spesifikasi PyInstaller untuk aplikasi I-ECG (Windows, mode folder / onedir).
# Jalankan dari root repo:  pyinstaller installer/iecg.spec --noconfirm
import os
from PyInstaller.utils.hooks import collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, '..'))

a = Analysis(
    [os.path.join(ROOT, 'src', 'ecg_app.py')],
    pathex=[os.path.join(ROOT, 'src')],
    datas=[(os.path.join(ROOT, 'installer', 'iecg.ico'), '.')],
    hiddenimports=['openpyxl', 'serial.tools.list_ports', 'PIL._tkinter_finder'] + collect_submodules('pywt'),
    excludes=['PyQt5', 'PyQt6', 'PySide2', 'PySide6', 'IPython', 'notebook', 'pytest'],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name='I-ECG',
    icon=os.path.join(ROOT, 'installer', 'iecg.ico'),
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name='I-ECG', upx=False)
