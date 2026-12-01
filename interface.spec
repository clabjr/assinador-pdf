# -*- mode: python ; coding: utf-8 -*-
import os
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


def _tela_de_abertura():
    """
    Imagem mostrada pelo proprio executavel enquanto ele descompacta (antes
    de o Python iniciar). E a mesma tela de abertura do programa, gerada
    agora para sempre mostrar a versao atual. Sem Tcl/Tk, segue sem ela.
    """
    try:
        from PyInstaller.utils.hooks.tcl_tk import tcltk_info

        if not tcltk_info.available:
            print('Tela de abertura do executavel desativada: Tcl/Tk indisponivel')
            return None
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        import splash as tela

        imagem = os.path.join(SPECPATH, 'build', 'tela_abertura.png')
        os.makedirs(os.path.dirname(imagem), exist_ok=True)
        tela.gerar_imagem_estatica(imagem)
        return Splash(
            imagem,
            binaries=a.binaries,
            datas=a.datas,
            text_pos=None,
            minify_script=True,
            always_on_top=True,
        )
    except Exception as erro:  # nunca impedir a geracao do executavel
        print('Tela de abertura do executavel desativada:', erro)
        return None


abertura = _tela_de_abertura()
extras = [abertura, abertura.binaries] if abertura is not None else []

exe = EXE(
    pyz,
    a.scripts,
    *extras,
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
