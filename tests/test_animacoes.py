import time

import pytest
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QApplication, QDialog, QProgressBar, QPushButton, QWidget

import animacoes
import splash


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _esperar(app, segundos):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        app.processEvents()
        time.sleep(0.01)


def test_tela_de_abertura_executa_as_etapas(app):
    chamadas = []
    tela = splash.TelaAbertura()
    tela_minima = splash.TEMPO_MINIMO
    splash.TEMPO_MINIMO = 0.2
    try:
        resultado = tela.executar([
            ("Etapa 1", lambda: chamadas.append(1)),
            ("Etapa 2", lambda: "janela"),
        ])
    finally:
        splash.TEMPO_MINIMO = tela_minima
    assert resultado == "janela"
    assert chamadas == [1]
    assert not tela.isVisible()


def test_imagem_estatica_sem_semitransparencia_nos_cantos(app, tmp_path):
    caminho = splash.gerar_imagem_estatica(tmp_path / "abertura.png")
    imagem = QImage(caminho)
    assert imagem.width() == splash.LARGURA_CARTAO
    assert imagem.height() == splash.ALTURA_CARTAO
    assert imagem.pixelColor(0, 0).alpha() == 0  # canto arredondado
    assert imagem.pixelColor(imagem.width() // 2, imagem.height() // 2).alpha() == 255
    for x in range(splash.RAIO):
        for y in range(splash.RAIO):
            assert imagem.pixelColor(x, y).alpha() in (0, 255)


def test_progresso_desliza_ate_o_valor(app):
    barra = QProgressBar()
    barra.setMaximum(10)
    animacoes.animar_progresso(barra, 7)
    _esperar(app, 0.5)
    assert barra.value() == 7
    animacoes.animar_progresso(barra, 0)  # voltar e imediato (novo lote)
    assert barra.value() == 0


def test_dialogo_esmaece_e_termina_opaco(app):
    animador = animacoes.AnimadorGlobal().instalar(app)
    try:
        dialogo = QDialog()
        dialogo.show()
        app.processEvents()
        _esperar(app, 0.35)
        assert dialogo.windowOpacity() == pytest.approx(1.0)
        dialogo.close()
    finally:
        app.removeEventFilter(animador)


def test_brilho_do_botao_acende_e_apaga(app):
    from PyQt6.QtCore import QEvent

    animador = animacoes.AnimadorGlobal()
    botao = QPushButton("Assinar")
    animador.eventFilter(botao, QEvent(QEvent.Type.Enter))
    _esperar(app, 0.3)
    assert botao.graphicsEffect() is not None
    assert botao.graphicsEffect().blurRadius() > 10
    animador.eventFilter(botao, QEvent(QEvent.Type.Leave))
    _esperar(app, 0.3)
    assert botao.graphicsEffect() is None


def test_sobreposicao_de_soltar(app):
    janela = QWidget()
    janela.resize(400, 300)
    janela.show()
    quadro = animacoes.SobreposicaoSoltar(janela)
    quadro.mostrar()
    _esperar(app, 0.3)
    assert quadro.isVisible() and quadro.geometry() == janela.rect()
    janela.grab()  # desenha sem erro
    quadro.esconder()
    _esperar(app, 0.3)
    assert not quadro.isVisible()


def test_animacoes_desligadas(app, monkeypatch):
    monkeypatch.setattr(animacoes, "animacoes_ativas", lambda: False)
    barra = QProgressBar()
    barra.setMaximum(10)
    animacoes.animar_progresso(barra, 5)
    assert barra.value() == 5
    janela = QWidget()
    animacoes.aparecer(janela)
    assert janela.isVisible() and janela.windowOpacity() == pytest.approx(1.0)


def test_tela_de_abertura_respeita_o_tempo_minimo_e_pode_ser_pulada(app):
    tela_minima = splash.TEMPO_MINIMO
    splash.TEMPO_MINIMO = 1.5
    try:
        tela = splash.TelaAbertura()
        inicio = time.monotonic()
        tela.executar([("Etapa", lambda: None)])
        assert time.monotonic() - inicio >= 1.4

        tela = splash.TelaAbertura()
        tela._pular = True  # como se o usuario tivesse clicado
        inicio = time.monotonic()
        tela.executar([("Etapa", lambda: None)])
        assert time.monotonic() - inicio < 1.4
    finally:
        splash.TEMPO_MINIMO = tela_minima
