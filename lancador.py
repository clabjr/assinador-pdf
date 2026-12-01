"""
Lancador do menu do botao direito ("Assinar com CBJ Signer").

O Windows executa este programa uma vez para cada arquivo selecionado. Ele
e pequeno de proposito (abre em uma fracao de segundo): grava o pedido na
fila e, se o Assinador ainda nao estiver aberto, abre o Assinador. O
Assinador le a fila e carrega todos os arquivos de uma vez.

Uso: "CBJ Signer Menu.exe" assinar|verificar <arquivo ou pasta>
"""

import ctypes
import subprocess
import sys
import time
from pathlib import Path

import fila_arquivos

EXE_PROGRAMA = "Assinador PDF.exe"
ERROR_ALREADY_EXISTS = 183
SYNCHRONIZE = 0x00100000
ASFW_ANY = -1


def _kernel32():
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    kernel32.OpenMutexW.restype = ctypes.c_void_p
    kernel32.OpenMutexW.argtypes = [ctypes.c_uint32, ctypes.c_bool, ctypes.c_wchar_p]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    return kernel32


def programa_aberto(kernel32):
    handle = kernel32.OpenMutexW(SYNCHRONIZE, False, fila_arquivos.MUTEX_PROGRAMA)
    if handle:
        kernel32.CloseHandle(handle)
        return True
    return False


def caminho_programa():
    base = Path(sys.executable if getattr(sys, "frozen", False) else __file__).parent
    return base / EXE_PROGRAMA


def principal(argv):
    acao, caminhos = fila_arquivos.interpretar_argumentos(argv)
    if not caminhos:
        return 0

    fila_arquivos.gravar_pedido(acao, caminhos)

    if sys.platform != "win32":
        return 0

    kernel32 = _kernel32()
    # Permite que o Assinador venha para a frente ao receber os arquivos.
    try:
        ctypes.windll.user32.AllowSetForegroundWindow(ASFW_ANY)
    except Exception:
        pass

    if programa_aberto(kernel32):
        return 0

    # Varios lancadores rodam ao mesmo tempo (um por arquivo): so o primeiro
    # abre o programa; os demais apenas deixam o pedido na fila.
    abrindo = kernel32.CreateMutexW(None, True, fila_arquivos.MUTEX_ABRINDO)
    if not abrindo or ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        if abrindo:
            kernel32.CloseHandle(abrindo)
        return 0

    try:
        programa = caminho_programa()
        if not programa.exists():
            ctypes.windll.user32.MessageBoxW(
                None, f"Nao foi encontrado:\n{programa}", "CBJ Signer", 0x10
            )
            return 1
        subprocess.Popen([str(programa), "--fila"], cwd=str(programa.parent), close_fds=True)

        # Segura o "abrindo" ate o programa terminar de carregar, para que
        # lancadores que chegarem depois nao abram uma segunda copia.
        limite = time.monotonic() + 60
        while time.monotonic() < limite and not programa_aberto(kernel32):
            time.sleep(0.2)
    finally:
        kernel32.CloseHandle(abrindo)
    return 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
