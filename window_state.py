from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QPushButton

from config_manager import definir_valor, obter_valor


def configurar_janela_com_estado(janela, chave, largura, altura):
    janela._chave_estado_janela = chave
    janela.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
    janela.setWindowFlag(Qt.WindowType.WindowMinimizeButtonHint, True)

    estado = (obter_valor("estado_janelas") or {}).get(chave, {})
    janela.resize(
        int(estado.get("largura", largura)),
        int(estado.get("altura", altura)),
    )

    if estado.get("maximizada"):
        QTimer.singleShot(0, janela.showMaximized)


def criar_botao_maximizar(janela):
    botao = QPushButton("Maximizar")
    botao.setObjectName("btnSecondary")
    botao.setToolTip("Maximiza a janela ou restaura para o tamanho anterior.")

    def alternar():
        if janela.isMaximized():
            janela.showNormal()
        else:
            janela.showMaximized()
        atualizar_texto_botao(janela, botao)

    botao.clicked.connect(alternar)
    atualizar_texto_botao(janela, botao)
    janela._botao_maximizar = botao
    return botao


def atualizar_texto_botao(janela, botao=None):
    botao = botao or getattr(janela, "_botao_maximizar", None)
    if botao:
        botao.setText("Restaurar" if janela.isMaximized() else "Maximizar")


def salvar_estado_janela(janela):
    chave = getattr(janela, "_chave_estado_janela", None)
    if not chave:
        return

    estados = obter_valor("estado_janelas") or {}
    tamanho = janela.normalGeometry().size() if janela.isMaximized() else janela.size()
    estados[chave] = {
        "largura": max(100, tamanho.width()),
        "altura": max(100, tamanho.height()),
        "maximizada": janela.isMaximized(),
    }
    definir_valor("estado_janelas", estados)
