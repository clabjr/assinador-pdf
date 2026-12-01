# -*- mode: python ; coding: utf-8 -*-
# Lancador do menu do botao direito: pequeno, para abrir rapido mesmo quando
# o Windows o executa uma vez para cada arquivo selecionado.
import sys

sys.path.insert(0, SPECPATH)
from versao_windows import info_versao  # noqa: E402


a = Analysis(
    ['lancador.py'],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'PyQt6', 'fitz', 'pymupdf', 'pyhanko', 'pikepdf', 'PIL', 'cryptography',
        'asn1crypto', 'numpy', 'tkinter', 'pytest', 'win32com', 'pythoncom',
    ],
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
    name='CBJ Signer Menu',
    version=info_versao('CBJ Signer Menu', 'Menu do botao direito do Assinador PDF - CBJ Signer'),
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
