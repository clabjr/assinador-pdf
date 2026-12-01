"""
Itens do menu do botao direito do Explorador do Windows.

Registra (somente para o usuario atual, sem precisar de administrador):
- em arquivos PDF: "Assinar com CBJ Signer" e "Verificar assinaturas (CBJ Signer)";
- em pastas: "Assinar PDFs da pasta com CBJ Signer".

Os itens chamam o lancador (EXE_LANCADOR), que entrega os arquivos ao
programa principal.
"""

from __future__ import annotations

import sys
from pathlib import PureWindowsPath

EXE_PROGRAMA = "Assinador PDF.exe"
EXE_LANCADOR = "CBJ Signer Menu.exe"
RAIZ = r"Software\Classes"

# (chave abaixo de HKCU\Software\Classes, texto do menu, acao)
ITENS_MENU = (
    (r"SystemFileAssociations\.pdf\shell\CBJSigner.Assinar",
     "Assinar com CBJ Signer", "assinar"),
    (r"SystemFileAssociations\.pdf\shell\CBJSigner.Verificar",
     "Verificar assinaturas (CBJ Signer)", "verificar"),
    (r"Directory\shell\CBJSigner.Assinar",
     "Assinar PDFs da pasta com CBJ Signer", "assinar"),
)


def entradas_menu(pasta_instalacao):
    """Lista de (chave, valores, comando) que serao gravados no registro."""
    pasta = PureWindowsPath(pasta_instalacao)
    lancador = pasta / EXE_LANCADOR
    programa = pasta / EXE_PROGRAMA
    entradas = []
    for chave, texto, acao in ITENS_MENU:
        valores = {
            "": texto,
            "Icon": f'"{programa}",0',
            # Sem isto o Windows esconde o item quando mais de 15 arquivos
            # estao selecionados.
            "MultiSelectModel": "Player",
        }
        comando = f'"{lancador}" {acao} "%1"'
        entradas.append((chave, valores, comando))
    return entradas


def _avisar_explorer():
    try:
        import ctypes

        SHCNE_ASSOCCHANGED = 0x08000000
        ctypes.windll.shell32.SHChangeNotify(SHCNE_ASSOCCHANGED, 0, None, None)
    except Exception:
        pass


def registrar_menu(pasta_instalacao):
    """Cria (ou atualiza) os itens do menu. Retorna True se deu certo."""
    if sys.platform != "win32":
        return False
    import winreg

    try:
        for chave, valores, comando in entradas_menu(pasta_instalacao):
            caminho = f"{RAIZ}\\{chave}"
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, caminho, 0, winreg.KEY_WRITE) as item:
                for nome, valor in valores.items():
                    winreg.SetValueEx(item, nome, 0, winreg.REG_SZ, valor)
            with winreg.CreateKeyEx(
                winreg.HKEY_CURRENT_USER, f"{caminho}\\command", 0, winreg.KEY_WRITE
            ) as item:
                winreg.SetValueEx(item, "", 0, winreg.REG_SZ, comando)
    except OSError:
        return False
    _avisar_explorer()
    return True


def remover_menu():
    """Remove os itens do menu (usado pelo desinstalador)."""
    if sys.platform != "win32":
        return
    import winreg

    for chave, _texto, _acao in ITENS_MENU:
        caminho = f"{RAIZ}\\{chave}"
        for subchave in (f"{caminho}\\command", caminho):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, subchave)
            except OSError:
                pass
    _avisar_explorer()
