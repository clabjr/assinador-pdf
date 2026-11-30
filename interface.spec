# -*- mode: python ; coding: utf-8 -*-
import sys

sys.path.insert(0, SPECPATH)
from versao_windows import info_versao  # noqa: E402



a = Analysis(
    ['interface.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('assets\\app_icon.ico', 'assets'),
        ('assets\\app_icon.png', 'assets'),
    ],
    # Texto vetorial do carimbo (fonte TrueType embutida no PDF).
    hiddenimports=[
        'pyhanko.pdf_utils.font.opentype',
        'uharfbuzz',
        'fontTools.ttLib.scaleUpem',
        'fontTools.subset',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # O PyMuPDF traz um modulo opcional de analise de layout (modelos ONNX,
    # numpy, onnxruntime) que o Assinador nao usa; sem ele o executavel
    # fica bem menor.
    excludes=[
        'pymupdf.layout',
        'pymupdf4llm',
        'pymupdf_layout',
        'onnxruntime',
        'numpy',
        'networkx',
        'pytest',
        'tkinter',
    ],
    noarchive=False,
    optimize=0,
)


def _sem_layout_pymupdf(itens):
    return [
        item for item in itens
        if not item[0].replace('\\', '/').lower().startswith(
            ('pymupdf/layout', 'pymupdf4llm', 'pymupdf_layout', 'onnxruntime', 'numpy')
        )
    ]


a.datas = _sem_layout_pymupdf(a.datas)
a.binaries = _sem_layout_pymupdf(a.binaries)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Assinador PDF',
    version=info_versao('Assinador PDF', 'Assinador PDF - CBJ Signer'),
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
