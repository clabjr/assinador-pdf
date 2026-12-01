# -*- mode: python ; coding: utf-8 -*-
import sys

sys.path.insert(0, SPECPATH)
from versao_windows import info_versao  # noqa: E402



a = Analysis(
    ['instalador_assinador_pdf.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('dist\\Assinador PDF.exe', '.'),
        ('dist\\Desinstalador Assinador PDF.exe', '.'),
        ('dist\\CBJ Signer Menu.exe', '.'),
        ('assets\\app_icon.png', '.'),
        ('assets\\app_icon.ico', '.'),
    ],
    hiddenimports=[
        'win32com.client',
        'pythoncom',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Instalador Assinador PDF',
    version=info_versao('Instalador Assinador PDF', 'Instalador do Assinador PDF - CBJ Signer'),
    icon='assets\\app_icon.ico',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
