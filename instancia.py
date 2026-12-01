"""
Recebe no programa aberto os arquivos enviados pelo menu do botao direito.

A primeira copia do programa vira a "principal": cria um mutex do Windows
(que o lancador usa para saber que o programa esta aberto) e confere a
fila de pedidos periodicamente.
"""

from __future__ import annotations

import sys

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

import fila_arquivos

ERROR_ALREADY_EXISTS = 183


def _criar_mutex():
    """Retorna (handle, ja_existia)."""
    if sys.platform != "win32":
        return None, False
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    handle = kernel32.CreateMutexW(None, False, fila_arquivos.MUTEX_PROGRAMA)
    return handle, ctypes.get_last_error() == ERROR_ALREADY_EXISTS


class ReceptorPedidos(QObject):
    """Emite `pedidos` ({acao: [caminhos]}) quando chegam arquivos pelo menu."""

    pedidos = pyqtSignal(dict)

    def __init__(self, pode_receber=None, pasta=None, intervalo_ms=300, parent=None):
        super().__init__(parent)
        self._pode_receber = pode_receber or (lambda: True)
        self._pasta = pasta
        self._mutex, ja_existia = _criar_mutex()
        # Se ja ha outra copia aberta, ela e quem atende o menu.
        self.principal = not ja_existia
        self._timer = QTimer(self)
        self._timer.setInterval(intervalo_ms)
        self._timer.timeout.connect(self.verificar)
        if self.principal:
            fila_arquivos.limpar_fila_antiga(self._pasta)
            self._timer.start()

    def verificar(self):
        if not self.principal or not self._pode_receber():
            return
        if not fila_arquivos.fila_pronta(self._pasta):
            return
        pedidos = fila_arquivos.consumir_fila(self._pasta)
        if pedidos:
            self.pedidos.emit(pedidos)
