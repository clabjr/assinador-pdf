"""
Tela de abertura do Assinador PDF - CBJ Signer.

Cartao escuro com cantos arredondados, sombra suave, um brilho de fundo
que se move devagar, o icone "respirando" com um reflexo que passa por
ele de tempos em tempos e uma barra de progresso com brilho deslizante.

O executavel (PyInstaller) mostra, enquanto descompacta, uma imagem
estatica desta mesma tela (gerada por `gerar_imagem_estatica` durante a
geracao do executavel); quando o Qt assume, a troca e imperceptivel.
"""

from __future__ import annotations

import math
import time
from pathlib import Path

from PyQt6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QTimer, QVariantAnimation
from PyQt6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPixmap,
    QRadialGradient,
)
from PyQt6.QtWidgets import QApplication, QWidget

from versao import DESENVOLVEDOR, NOME_APP, VERSAO

PASTA = Path(__file__).parent
ICONE = PASTA / "assets" / "app_icon.png"

LARGURA_CARTAO = 500
ALTURA_CARTAO = 300
MARGEM_SOMBRA = 26
RAIO = 20
# Tempo minimo na tela, em segundos, para a animacao da logo ser vista
# (um clique na tela de abertura pula a espera).
TEMPO_MINIMO = 6.5
# Parte da barra preenchida pelas etapas de carregamento; o restante enche
# devagar durante o tempo minimo.
FRACAO_ETAPAS = 0.6


def _fonte(tamanho, peso=QFont.Weight.Normal):
    fonte = QFont("Segoe UI")
    fonte.setPixelSize(tamanho)
    fonte.setWeight(peso)
    return fonte


def fechar_splash_do_executavel():
    """Fecha a imagem mostrada pelo executavel enquanto ele descompactava."""
    try:
        import pyi_splash  # existe apenas dentro do executavel

        pyi_splash.close()
    except Exception:
        pass


class TelaAbertura(QWidget):
    def __init__(self, sombra=True, animada=True):
        super().__init__(None)
        self._sombra = sombra
        self._animada = animada
        self._inicio = time.monotonic()
        self._status = "Iniciando..."
        self._progresso = 0.0  # valor mostrado (animado)
        self._pular = False
        self._icone = QPixmap(str(ICONE))

        margem = MARGEM_SOMBRA if sombra else 0
        self._margem = margem
        self.setFixedSize(LARGURA_CARTAO + 2 * margem, ALTURA_CARTAO + 2 * margem)
        self.setWindowTitle(NOME_APP)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.SplashScreen
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self._anim_progresso = QVariantAnimation(self)
        self._anim_progresso.setDuration(450)
        self._anim_progresso.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim_progresso.valueChanged.connect(self._ao_mudar_progresso)

        self._relogio = QTimer(self)
        self._relogio.setInterval(16)  # ~60 quadros por segundo
        self._relogio.timeout.connect(self.update)

    # ---- Uso -------------------------------------------------------------

    def mostrar(self):
        tela = QGuiApplication.primaryScreen().availableGeometry()
        self.move(tela.center() - self.rect().center())
        if self._animada:
            self.setWindowOpacity(0.0)
        self.show()
        self.raise_()
        fechar_splash_do_executavel()
        if self._animada:
            self._relogio.start()
            self._animar_opacidade(0.0, 1.0, 260)
        QApplication.processEvents()

    def definir_status(self, texto, progresso, duracao=450):
        self._status = texto
        progresso = max(0.0, min(1.0, float(progresso)))
        if not self._animada:
            self._progresso = progresso
            self.update()
            return
        self._anim_progresso.stop()
        self._anim_progresso.setDuration(max(1, int(duracao)))
        self._anim_progresso.setStartValue(self._progresso)
        self._anim_progresso.setEndValue(progresso)
        self._anim_progresso.start()
        self._processar(0.08)

    def executar(self, etapas, fechar=True):
        """
        Executa as etapas [(texto, funcao), ...] mostrando o andamento e
        devolve o resultado da ultima. Com fechar=False a tela continua
        aberta, para esmaecer junto com a abertura da janela principal
        (chame `fechar()` depois de mostrar a janela).
        """
        self.mostrar()
        resultado = None
        total = max(1, len(etapas))
        try:
            for indice, (texto, funcao) in enumerate(etapas):
                self.definir_status(texto, FRACAO_ETAPAS * (indice + 0.35) / total)
                resultado = funcao()
                self.definir_status(texto, FRACAO_ETAPAS * (indice + 1) / total)

            restante = TEMPO_MINIMO - (time.monotonic() - self._inicio)
            if restante > 0.6 and self._animada:
                # A barra termina de encher devagar enquanto a logo pulsa.
                espera = restante - 0.35
                self.definir_status("Quase pronto...", 1.0, duracao=espera * 1000)
                self._processar(espera, interrompivel=True)
            self.definir_status("Pronto", 1.0, duracao=250)
            self._processar(0.35)
        except BaseException:
            self.fechar()
            raise
        if fechar:
            self.fechar()
        return resultado

    def fechar(self):
        if self._animada and self.isVisible():
            self._animar_opacidade(self.windowOpacity(), 0.0, 220)
            self._processar(0.24)
        self._relogio.stop()
        self.close()

    # ---- Internos --------------------------------------------------------

    def mousePressEvent(self, _evento):
        # Um clique pula a espera da animacao.
        self._pular = True

    def _processar(self, segundos, interrompivel=False):
        limite = time.monotonic() + segundos
        while time.monotonic() < limite:
            if interrompivel and self._pular:
                break
            QApplication.processEvents()
            time.sleep(0.01)

    def _animar_opacidade(self, de, para, duracao):
        animacao = QVariantAnimation(self)
        animacao.setStartValue(float(de))
        animacao.setEndValue(float(para))
        animacao.setDuration(duracao)
        animacao.setEasingCurve(QEasingCurve.Type.InOutQuad)
        animacao.valueChanged.connect(self.setWindowOpacity)
        animacao.start(QVariantAnimation.DeletionPolicy.DeleteWhenStopped)

    def _ao_mudar_progresso(self, valor):
        self._progresso = float(valor)
        self.update()

    def _tempo(self):
        return time.monotonic() - self._inicio if self._animada else 0.0

    # ---- Desenho ---------------------------------------------------------

    def paintEvent(self, _evento):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        desenhar_tela(painter, self._margem, self._sombra, self._tempo(),
                      self._status, self._progresso, self._icone)
        painter.end()


def _desenhar_sombra(painter, cartao):
    painter.setPen(Qt.PenStyle.NoPen)
    camadas = 14
    for i in range(camadas):
        expansao = MARGEM_SOMBRA * (i + 1) / camadas
        alfa = int(34 * (1 - i / camadas) ** 2)
        painter.setBrush(QColor(2, 6, 23, alfa))
        painter.drawRoundedRect(
            cartao.adjusted(-expansao * 0.6, -expansao * 0.4, expansao * 0.6, expansao * 0.9),
            RAIO + expansao * 0.5, RAIO + expansao * 0.5,
        )


def desenhar_tela(painter, margem, sombra, t, status, progresso, icone):
    cartao = QRectF(margem, margem, LARGURA_CARTAO, ALTURA_CARTAO)
    if sombra:
        _desenhar_sombra(painter, cartao)

    caminho = QPainterPath()
    caminho.addRoundedRect(cartao, RAIO, RAIO)
    painter.save()
    painter.setClipPath(caminho)

    # Fundo em degrade azul-marinho.
    fundo = QLinearGradient(cartao.topLeft(), cartao.bottomRight())
    fundo.setColorAt(0.0, QColor("#0b1220"))
    fundo.setColorAt(0.55, QColor("#13235a"))
    fundo.setColorAt(1.0, QColor("#1e3a8a"))
    painter.fillRect(cartao, fundo)

    # Brilho que passeia devagar pelo fundo.
    centro = QPointF(
        cartao.left() + LARGURA_CARTAO * (0.72 + 0.14 * math.sin(t * 0.55)),
        cartao.top() + ALTURA_CARTAO * (0.30 + 0.16 * math.cos(t * 0.42)),
    )
    brilho = QRadialGradient(centro, 230)
    brilho.setColorAt(0.0, QColor(56, 189, 248, 70))
    brilho.setColorAt(1.0, QColor(56, 189, 248, 0))
    painter.fillRect(cartao, brilho)

    # Aneis decorativos no canto.
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for raio, alfa in ((150, 26), (205, 16), (260, 10)):
        painter.setPen(QColor(147, 197, 253, alfa))
        painter.drawEllipse(QPointF(cartao.right() - 40, cartao.top() + 30), raio, raio)

    # Icone "respirando" com um reflexo passando.
    escala = 1.0 + 0.045 * math.sin(t * math.pi)  # uma pulsacao a cada 2 s
    lado = 118 * escala
    area_icone = QRectF(
        cartao.left() + 40 + (118 - lado) / 2,
        cartao.top() + 52 + (118 - lado) / 2,
        lado, lado,
    )
    if not icone.isNull():
        desenhar_icone_com_reflexo(painter, icone, area_icone, t)

    # Textos.
    x_texto = cartao.left() + 186
    painter.setPen(QColor("#f8fafc"))
    painter.setFont(_fonte(27, QFont.Weight.Bold))
    painter.drawText(QRectF(x_texto, cartao.top() + 62, 300, 36),
                     Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "Assinador PDF")
    painter.setPen(QColor("#38bdf8"))
    painter.setFont(_fonte(17, QFont.Weight.DemiBold))
    painter.drawText(QRectF(x_texto, cartao.top() + 98, 300, 26),
                     Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "CBJ Signer")
    painter.setPen(QColor("#94a3b8"))
    painter.setFont(_fonte(12))
    painter.drawText(QRectF(x_texto, cartao.top() + 130, 300, 20),
                     Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                     "Assinatura digital de PDFs • ICP-Brasil")

    # Status e versao.
    y_barra = cartao.bottom() - 62
    painter.setFont(_fonte(12))
    painter.setPen(QColor("#cbd5e1"))
    painter.drawText(QRectF(cartao.left() + 40, y_barra - 26, 300, 20),
                     Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, status)
    painter.setPen(QColor("#64748b"))
    painter.drawText(QRectF(cartao.right() - 240, y_barra - 26, 200, 20),
                     Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"Versão {VERSAO}")

    # Barra de progresso.
    trilho = QRectF(cartao.left() + 40, y_barra, LARGURA_CARTAO - 80, 6)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(255, 255, 255, 28))
    painter.drawRoundedRect(trilho, 3, 3)
    largura = trilho.width() * progresso
    if largura > 0.5:
        cheio = QRectF(trilho.left(), trilho.top(), max(6.0, largura), trilho.height())
        preenchimento = QLinearGradient(cheio.topLeft(), cheio.topRight())
        preenchimento.setColorAt(0.0, QColor("#38bdf8"))
        preenchimento.setColorAt(1.0, QColor("#818cf8"))
        painter.setBrush(preenchimento)
        painter.drawRoundedRect(cheio, 3, 3)

        # Brilho que desliza sobre a parte preenchida.
        posicao = (t * 0.9) % 1.6 - 0.3
        x = cheio.left() + cheio.width() * posicao
        faixa = QLinearGradient(QPointF(x - 40, 0), QPointF(x + 40, 0))
        faixa.setColorAt(0.0, QColor(255, 255, 255, 0))
        faixa.setColorAt(0.5, QColor(255, 255, 255, 120))
        faixa.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.save()
        recorte = QPainterPath()
        recorte.addRoundedRect(cheio, 3, 3)
        painter.setClipPath(recorte, Qt.ClipOperation.IntersectClip)
        painter.fillRect(cheio, faixa)
        painter.restore()

    # Rodape.
    painter.setPen(QColor("#475569"))
    painter.setFont(_fonte(11))
    painter.drawText(QRectF(cartao.left() + 40, cartao.bottom() - 40, LARGURA_CARTAO - 80, 18),
                     Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                     f"Desenvolvido por {DESENVOLVEDOR}")

    painter.restore()

    # Contorno fino.
    painter.setPen(QColor(148, 163, 184, 60))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(cartao.adjusted(0.5, 0.5, -0.5, -0.5), RAIO, RAIO)


def desenhar_icone_com_reflexo(painter, icone, area, t):
    lado = max(1, int(math.ceil(area.width())))
    escala_tela = 2  # desenha em resolucao maior para ficar nitido
    camada = QPixmap(lado * escala_tela, lado * escala_tela)
    camada.fill(Qt.GlobalColor.transparent)
    p = QPainter(camada)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.drawPixmap(camada.rect(), icone)

    # O reflexo cruza o icone a cada 3,2 s (e so aparece sobre o desenho).
    fase = (t % 3.2) / 1.1
    if 0.0 <= fase <= 1.0:
        tamanho = camada.width()
        x = -tamanho * 0.6 + fase * tamanho * 2.2
        reflexo = QLinearGradient(QPointF(x, 0), QPointF(x + tamanho * 0.45, tamanho))
        reflexo.setColorAt(0.0, QColor(255, 255, 255, 0))
        reflexo.setColorAt(0.5, QColor(255, 255, 255, 110))
        reflexo.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
        p.fillRect(camada.rect(), reflexo)
    p.end()
    painter.drawPixmap(area, camada, QRectF(camada.rect()))


def _carregar_fontes_do_windows():
    """
    Sem tela (modo "offscreen", usado na geracao do executavel), o Qt nao
    enxerga as fontes do Windows e o texto sairia como quadradinhos.
    """
    import os
    import sys

    if sys.platform != "win32":
        return
    from PyQt6.QtGui import QFontDatabase

    pasta = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    for nome in ("segoeui.ttf", "segoeuib.ttf", "seguisb.ttf", "segoeuil.ttf"):
        arquivo = pasta / nome
        if arquivo.exists():
            QFontDatabase.addApplicationFont(str(arquivo))


def gerar_imagem_estatica(caminho):
    """
    Imagem da tela de abertura para o executavel mostrar enquanto
    descompacta (sem sombra: a janela do executavel so aceita pixels
    totalmente transparentes ou totalmente opacos).
    """
    app = QApplication.instance() or QApplication([])
    _carregar_fontes_do_windows()
    tela = TelaAbertura(sombra=False, animada=False)
    tela._status = "Iniciando..."
    imagem = QPixmap(tela.size())
    imagem.fill(Qt.GlobalColor.transparent)
    painter = QPainter(imagem)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    desenhar_tela(painter, 0, False, 0.0, "Iniciando...", 0.0, tela._icone)
    painter.end()

    # Cantos: cada pixel fica totalmente opaco ou totalmente transparente.
    quadro = imagem.toImage()
    for y in range(quadro.height()):
        for x in list(range(0, RAIO + 2)) + list(range(quadro.width() - RAIO - 2, quadro.width())):
            cor = quadro.pixelColor(x, y)
            if 0 < cor.alpha() < 255:
                cor.setAlpha(255 if cor.alpha() >= 128 else 0)
                quadro.setPixelColor(x, y, cor)
    quadro.save(str(caminho), "PNG")
    del app
    return str(caminho)
