import ctypes
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from versao import NOME_APP, VERSAO

# Nomes usados por versoes anteriores (atalhos a remover na atualizacao).
NOMES_ANTIGOS = ("Assinador PDF",)
PASTA_APP = "AssinadorPDF"
EXE_APP = "Assinador PDF.exe"
EXE_DESINSTALADOR = "Desinstalador Assinador PDF.exe"
EXE_LANCADOR = "CBJ Signer Menu.exe"  # menu do botao direito do Explorador
ICONE_SPLASH = "app_icon.png"
ICONE_ATALHO = "app_icon.ico"
TEMPO_SPLASH_SEGUNDOS = 1  # tempo minimo, evita que a tela "pisque"


def caminho_recurso(nome):
    base = getattr(sys, "_MEIPASS", Path(__file__).parent)
    return Path(base) / nome


def argumentos_linha_comando(argv=None):
    """/atualizar: instalacao disparada pelo proprio programa (atualizacao).
    /pid=N: processo do programa que deve terminar antes da copia."""
    argv = sys.argv[1:] if argv is None else argv
    modo_atualizacao = any(a.lower() == "/atualizar" for a in argv)
    pid = None
    for argumento in argv:
        if argumento.lower().startswith("/pid="):
            try:
                pid = int(argumento.split("=", 1)[1])
            except ValueError:
                pid = None
    return modo_atualizacao, pid


def esperar_processo_terminar(pid, segundos=60):
    """Espera o programa (que pediu a atualizacao) fechar."""
    if not pid or sys.platform != "win32":
        return True
    SYNCHRONIZE = 0x00100000
    WAIT_TIMEOUT = 0x00000102
    processo = ctypes.windll.kernel32.OpenProcess(SYNCHRONIZE, False, int(pid))
    if not processo:
        return True  # ja terminou
    try:
        return ctypes.windll.kernel32.WaitForSingleObject(processo, int(segundos * 1000)) != WAIT_TIMEOUT
    finally:
        ctypes.windll.kernel32.CloseHandle(processo)


def remover_com_espera(caminho, segundos=20):
    """Apaga o arquivo; se estiver em uso (programa fechando), tenta de novo."""
    limite = time.monotonic() + segundos
    while True:
        try:
            caminho.unlink(missing_ok=True)
            return True
        except PermissionError:
            if time.monotonic() >= limite:
                return False
            time.sleep(0.5)


def mostrar_mensagem(texto, titulo=NOME_APP):
    ctypes.windll.user32.MessageBoxW(None, texto, titulo, 0x40)


class Splash:
    """Tela de abertura exibida apenas enquanto a instalacao acontece."""

    def __init__(self):
        self.janela = None
        self.status = None

        try:
            import tkinter as tk
            from tkinter import ttk

            janela = tk.Tk()
            janela.overrideredirect(True)
            janela.attributes("-topmost", True)
            janela.configure(bg="#eef2f7")
            largura, altura = 420, 430
            x = (janela.winfo_screenwidth() - largura) // 2
            y = (janela.winfo_screenheight() - altura) // 2
            janela.geometry(f"{largura}x{altura}+{x}+{y}")

            imagem = tk.PhotoImage(file=str(caminho_recurso(ICONE_SPLASH)))
            fator = max(1, int(max(imagem.width(), imagem.height()) / 260))
            imagem_exibida = imagem.subsample(fator, fator)

            lbl_imagem = tk.Label(janela, image=imagem_exibida, bg="#eef2f7")
            lbl_imagem.image = imagem_exibida
            lbl_imagem.pack(pady=(24, 8))

            tk.Label(
                janela,
                text=f"{NOME_APP}\nVersao {VERSAO}",
                bg="#eef2f7",
                fg="#0f172a",
                font=("Segoe UI", 18, "bold"),
            ).pack()

            self.status = tk.Label(
                janela,
                text="Preparando instalacao...",
                bg="#eef2f7",
                fg="#0f172a",
                font=("Segoe UI", 10),
            )
            self.status.pack(pady=(10, 8))

            self.progresso = ttk.Progressbar(
                janela, orient="horizontal", mode="indeterminate", length=330
            )
            self.progresso.pack()
            self.progresso.start(15)

            self.janela = janela
            self.inicio = time.monotonic()
            self.atualizar("Preparando instalacao...")
        except Exception:
            self.janela = None

    def atualizar(self, texto):
        if not self.janela:
            return
        self.status.configure(text=texto)
        self.janela.update()

    def fechar(self):
        if not self.janela:
            return
        while time.monotonic() - self.inicio < TEMPO_SPLASH_SEGUNDOS:
            self.janela.update()
            time.sleep(0.02)
        self.janela.destroy()
        self.janela = None


def criar_atalho(caminho_atalho, destino, icone):
    import win32com.client

    shell = win32com.client.Dispatch("WScript.Shell")
    atalho = shell.CreateShortcut(str(caminho_atalho))
    atalho.TargetPath = str(destino)
    atalho.WorkingDirectory = str(destino.parent)
    atalho.IconLocation = f"{icone},0"
    atalho.Description = NOME_APP
    atalho.save()


def instalar():
    modo_atualizacao, pid = argumentos_linha_comando()
    splash = Splash()

    try:
        if pid:
            splash.atualizar("Aguardando o programa fechar...")
            esperar_processo_terminar(pid)
        return _instalar(splash, modo_atualizacao)
    finally:
        splash.fechar()


def _instalar(splash, modo_atualizacao=False):
    origem_exe = caminho_recurso(EXE_APP)
    origem_desinstalador = caminho_recurso(EXE_DESINSTALADOR)
    origem_icone = caminho_recurso(ICONE_ATALHO)

    if not origem_exe.exists():
        splash.fechar()
        mostrar_mensagem(
            f"O arquivo {EXE_APP} nao foi encontrado dentro do instalador.",
            "Erro"
        )
        return 1

    if not origem_desinstalador.exists():
        splash.fechar()
        mostrar_mensagem(
            f"O arquivo {EXE_DESINSTALADOR} nao foi encontrado dentro do instalador.",
            "Erro"
        )
        return 1

    if not origem_icone.exists():
        splash.fechar()
        mostrar_mensagem(
            f"O arquivo {ICONE_ATALHO} nao foi encontrado dentro do instalador.",
            "Erro"
        )
        return 1

    localappdata = Path(os.environ.get("LOCALAPPDATA", Path.home()))
    appdata = Path(os.environ.get("APPDATA", Path.home()))
    desktop = Path(os.environ.get("USERPROFILE", Path.home())) / "Desktop"
    start_menu = appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    grupo_start_menu = start_menu / NOME_APP

    pasta_instalacao = localappdata / "Programs" / PASTA_APP
    pasta_carimbos_instalacao = pasta_instalacao / "Carimbos"
    pasta_config = appdata / PASTA_APP
    pasta_carimbos = pasta_config / "carimbos"

    pasta_instalacao.mkdir(parents=True, exist_ok=True)
    pasta_carimbos_instalacao.mkdir(parents=True, exist_ok=True)
    pasta_carimbos.mkdir(parents=True, exist_ok=True)
    grupo_start_menu.mkdir(parents=True, exist_ok=True)

    destino_exe = pasta_instalacao / EXE_APP
    destino_desinstalador = pasta_instalacao / EXE_DESINSTALADOR
    destino_icone = pasta_instalacao / ICONE_ATALHO
    origem_lancador = caminho_recurso(EXE_LANCADOR)
    destino_lancador = pasta_instalacao / EXE_LANCADOR

    if destino_exe.exists():
        if not remover_com_espera(destino_exe, 20 if modo_atualizacao else 0):
            splash.fechar()
            mostrar_mensagem(
                f"Feche o {NOME_APP} antes de instalar esta versao.",
                "Instalacao"
            )
            return 1

    if destino_desinstalador.exists():
        if not remover_com_espera(destino_desinstalador, 5 if modo_atualizacao else 0):
            splash.fechar()
            mostrar_mensagem(
                "Feche o desinstalador antes de instalar esta versao.",
                "Instalacao"
            )
            return 1

    arquivos = [
        (origem_exe, destino_exe),
        (origem_desinstalador, destino_desinstalador),
        (origem_icone, destino_icone),
    ]
    if origem_lancador.exists():
        # O lancador so fica preso por um instante (ao usar o menu).
        remover_com_espera(destino_lancador, 5)
        arquivos.append((origem_lancador, destino_lancador))

    splash.atualizar("Copiando arquivos...")
    for origem, destino in arquivos:
        # Copia para um arquivo temporario e troca de uma vez: uma falha no
        # meio da copia nunca deixa um executavel pela metade.
        temporario = destino.with_name(destino.name + ".novo")
        shutil.copy2(origem, temporario)
        os.replace(temporario, destino)

    remover_atalho_antigo = []
    for nome in (NOME_APP, *NOMES_ANTIGOS):
        grupo = start_menu / nome
        remover_atalho_antigo += [
            desktop / f"{nome}.lnk",
            start_menu / f"{nome}.lnk",
            start_menu / f"Desinstalar {nome}.lnk",
            grupo / f"{nome}.lnk",
            grupo / f"Desinstalar {nome}.lnk",
        ]
    for atalho_antigo in remover_atalho_antigo:
        try:
            atalho_antigo.unlink(missing_ok=True)
        except Exception:
            pass
    for nome in NOMES_ANTIGOS:
        try:
            (start_menu / nome).rmdir()  # so remove se estiver vazia
        except OSError:
            pass

    if origem_lancador.exists():
        splash.atualizar("Configurando o menu do botao direito...")
        try:
            import integracao_windows

            integracao_windows.registrar_menu(pasta_instalacao)
        except Exception:
            pass  # o programa funciona normalmente sem o menu

    splash.atualizar("Criando atalhos...")
    criar_atalho(desktop / f"{NOME_APP}.lnk", destino_exe, destino_icone)
    criar_atalho(grupo_start_menu / f"{NOME_APP}.lnk", destino_exe, destino_icone)
    criar_atalho(
        grupo_start_menu / f"Desinstalar {NOME_APP}.lnk",
        destino_desinstalador,
        destino_icone,
    )

    if modo_atualizacao:
        # Atualizacao pedida pelo programa: abre a nova versao direto.
        splash.atualizar(f"Versao {VERSAO} instalada. Abrindo...")
        try:
            subprocess.Popen([str(destino_exe)], cwd=str(pasta_instalacao), close_fds=True)
        except OSError:
            splash.fechar()
            mostrar_mensagem(
                f"{NOME_APP} atualizado para a versao {VERSAO}.\n\n"
                f"Abra o programa pelo atalho da Area de Trabalho."
            )
        return 0

    splash.fechar()
    mostrar_mensagem(
        f"{NOME_APP} {VERSAO} instalado com sucesso.\n\n"
        f"Programa instalado em:\n{pasta_instalacao}\n\n"
        f"Pasta de carimbos criada em:\n{pasta_carimbos}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(instalar())
