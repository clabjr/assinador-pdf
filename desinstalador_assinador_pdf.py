import ctypes
import os
import shutil
import sys
from pathlib import Path


NOME_APP = "Assinador PDF - CBJ Signer"
NOMES_ANTIGOS = ("Assinador PDF",)
PASTA_APP = "AssinadorPDF"
EXE_APP = "Assinador PDF.exe"
EXE_DESINSTALADOR = "Desinstalador Assinador PDF.exe"
EXE_LANCADOR = "CBJ Signer Menu.exe"
ICONE_ATALHO = "app_icon.ico"


def mensagem(texto, titulo=NOME_APP, flags=0x40):
    return ctypes.windll.user32.MessageBoxW(None, texto, titulo, flags)


def remover_arquivo(caminho):
    try:
        caminho = Path(caminho)
        if caminho.exists():
            caminho.unlink()
    except Exception:
        pass


def remover_pasta_vazia(caminho):
    try:
        caminho = Path(caminho)
        if caminho.exists():
            caminho.rmdir()
    except Exception:
        pass


def desinstalar():
    resposta = mensagem(
        f"Deseja desinstalar o {NOME_APP} deste computador?",
        "Desinstalar",
        0x24,
    )

    if resposta != 6:
        return 0

    localappdata = Path(os.environ.get("LOCALAPPDATA", Path.home()))
    appdata = Path(os.environ.get("APPDATA", Path.home()))
    desktop = Path(os.environ.get("USERPROFILE", Path.home())) / "Desktop"
    start_menu = appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs"

    pasta_instalacao = localappdata / "Programs" / PASTA_APP
    pasta_config = appdata / PASTA_APP

    for nome in (NOME_APP, *NOMES_ANTIGOS):
        grupo = start_menu / nome
        remover_arquivo(desktop / f"{nome}.lnk")
        remover_arquivo(start_menu / f"{nome}.lnk")
        remover_arquivo(start_menu / f"Desinstalar {nome}.lnk")
        remover_arquivo(grupo / f"{nome}.lnk")
        remover_arquivo(grupo / f"Desinstalar {nome}.lnk")
        remover_pasta_vazia(grupo)

    try:
        import integracao_windows

        integracao_windows.remover_menu()
    except Exception:
        pass

    remover_arquivo(pasta_instalacao / EXE_APP)
    remover_arquivo(pasta_instalacao / EXE_LANCADOR)
    pasta_local = localappdata / PASTA_APP
    shutil.rmtree(pasta_local / "fila", ignore_errors=True)
    remover_pasta_vazia(pasta_local)

    manter_config = mensagem(
        "Deseja manter os carimbos e configuracoes salvas do usuario?",
        "Desinstalar",
        0x24,
    )

    if manter_config != 6 and pasta_config.exists():
        shutil.rmtree(pasta_config, ignore_errors=True)

    remover_pasta_vazia(pasta_instalacao / "Carimbos")
    remover_arquivo(pasta_instalacao / ICONE_ATALHO)
    remover_arquivo(pasta_instalacao / EXE_DESINSTALADOR)
    remover_pasta_vazia(pasta_instalacao)

    mensagem("Desinstalacao concluida.", "Desinstalar")
    return 0


if __name__ == "__main__":
    sys.exit(desinstalar())
