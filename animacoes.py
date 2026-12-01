"""
Animacoes discretas da interface.

- janelas e caixas de dialogo aparecem com um esmaecimento suave;
- botoes ganham um brilho ao passar o mouse;
- a barra de progresso desliza ate o novo valor;
- ao arrastar arquivos sobre a janela, um quadro animado indica onde soltar.

Tudo pode ser desligado com "animacoes": false no config.json.
"""

from __future__ import annotations

import math

from PyQt6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPointF,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
    QVariantAnimation,
)
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QPushButton,
    QWidget,
)

PROPRIEDADE_ANIMADA = "_cbj_ja_animada"


def animacoes_ativas():
    try:
        from config_manager import obter_valor

        return bool(obter_valor("animacoes", True))
    except Exception:
        return True


def aparecer(janela, duracao=220):
    """Mostra a janela com um esmaecimento (de transparente para opaca)."""
    if not animacoes_ativas():
        janela.show()
        return
    janela.setProperty(PROPRIEDADE_ANIMADA, True)
    janela.setWindowOpacity(0.0)
    janela.show()
    _animar_opacidade(janela, 0.0, 1.0, duracao)


def _animar_opacidade(janela, de, para, duracao):
    animacao = QVariantAnimation(janela)
    animacao.setStartValue(float(de))
    animacao.setEndValue(float(para))
    animacao.setDuration(duracao)
    animacao.setEasingCurve(QEasingCurve.Type.OutCubic)
    animacao.valueChanged.connect(janela.setWindowOpacity)
    # Garante a janela totalmente visivel no fim, mesmo se algo interromper.
    animacao.finished.connect(lambda: janela.setWindowOpacity(float(para)))
    animacao.start(QVariantAnimation.DeletionPolicy.DeleteWhenStopped)
    return animacao


def animar_progresso(barra, valor, duracao=320):
    """Faz a barra de progresso deslizar ate `valor`."""
    if not animacoes_ativas() or valor < barra.value():
        anterior = getattr(barra, "_cbj_animacao", None)
        if anterior is not None:
            anterior.stop()
        barra.setValue(valor)
        return
    animacao = getattr(barra, "_cbj_animacao", None)
    if animacao is None:
        animacao = QPropertyAnimation(barra, b"value", barra)
        animacao.setEasingCurve(QEasingCurve.Type.OutCubic)
        barra._cbj_animacao = animacao
    animacao.stop()
    animacao.setDuration(duracao)
    animacao.setStartValue(barra.value())
    animacao.setEndValue(int(valor))
    animacao.start()


class AnimadorGlobal(QObject):
    """
    Filtro de eventos da aplicacao: esmaece a abertura das caixas de dialogo
    e acende um brilho nos botoes sob o mouse.
    """

    COR_BRILHO = QColor(37, 99, 235, 150)
    RAIO_BRILHO = 18

    def __init__(self, parent=None):
        super().__init__(parent)
        self.ativo = animacoes_ativas()

    def instalar(self, app=None):
        (app or QApplication.instance()).installEventFilter(self)
        return self

    def eventFilter(self, objeto, evento):
        if not self.ativo:
            return False
        tipo = evento.type()
        if tipo == QEvent.Type.Show and isinstance(objeto, QDialog):
            self._esmaecer_dialogo(objeto)
        elif isinstance(objeto, QPushButton):
            if tipo == QEvent.Type.Enter and objeto.isEnabled():
                self._brilho(objeto, True)
            elif tipo in (QEvent.Type.Leave, QEvent.Type.Hide, QEvent.Type.EnabledChange):
                self._brilho(objeto, False)
        return False

    def _esmaecer_dialogo(self, dialogo):
        if not dialogo.isWindow() or dialogo.property(PROPRIEDADE_ANIMADA):
            return
        dialogo.setProperty(PROPRIEDADE_ANIMADA, True)
        dialogo.setWindowOpacity(0.0)
        _animar_opacidade(dialogo, 0.0, 1.0, 170)

    def _brilho(self, botao, acender):
        efeito = botao.graphicsEffect()
        if acender:
            if efeito is None:
                efeito = QGraphicsDropShadowEffect(botao)
                efeito.setOffset(0, 2)
                efeito.setColor(self.COR_BRILHO)
                efeito.setBlurRadius(0)
                botao.setGraphicsEffect(efeito)
            elif not isinstance(efeito, QGraphicsDropShadowEffect):
                return  # o botao ja usa outro efeito: nao mexe
            alvo = self.RAIO_BRILHO
        else:
            if not isinstance(efeito, QGraphicsDropShadowEffect):
                return
            alvo = 0

        anterior = getattr(botao, "_cbj_anim_brilho", None)
        if anterior is not None:
            anterior.stop()
        animacao = QVariantAnimation(botao)
        animacao.setStartValue(float(efeito.blurRadius()))
        animacao.setEndValue(float(alvo))
        animacao.setDuration(160)
        animacao.setEasingCurve(QEasingCurve.Type.OutCubic)
        animacao.valueChanged.connect(efeito.setBlurRadius)
        if not acender:
            def remover():
                if botao.graphicsEffect() is efeito and efeito.blurRadius() < 0.5:
                    botao.setGraphicsEffect(None)
            animacao.finished.connect(remover)
        botao._cbj_anim_brilho = animacao
        animacao.start()


class SobreposicaoSoltar(QWidget):
    """
    Quadro mostrado sobre a janela enquanto arquivos sao arrastados:
    borda tracejada em movimento e o texto "Solte aqui".
    """

    def __init__(self, parent, texto="Solte os PDFs ou pastas aqui",
                 subtitulo="Eles serão adicionados à lista para assinar"):
        super().__init__(parent)
        self.texto = texto
        self.subtitulo = subtitulo
        self._deslocamento = 0.0
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

        self._opacidade = QGraphicsOpacityEffect(self)
        self._opacidade.setOpacity(0.0)
        self.setGraphicsEffect(self._opacidade)
        self._anim = QPropertyAnimation(self._opacidade, b"opacity", self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.finished.connect(self._ao_terminar)

        self._relogio = QTimer(self)
        self._relogio.setInterval(40)
        self._relogio.timeout.connect(self._avancar)

    def mostrar(self):
        if self.isVisible() and self._anim.endValue() == 1.0:
            return
        self.setGeometry(self.parentWidget().rect())
        self.raise_()
        self.show()
        self._relogio.start()
        if not animacoes_ativas():
            self._opacidade.setOpacity(1.0)
            return
        self._anim.stop()
        self._anim.setStartValue(self._opacidade.opacity())
        self._anim.setEndValue(1.0)
        self._anim.start()

    def esconder(self):
        if not self.isVisible():
            return
        if not animacoes_ativas():
            self._opacidade.setOpacity(0.0)
            self._ao_terminar(forcar=True)
            return
        self._anim.stop()
        self._anim.setStartValue(self._opacidade.opacity())
        self._anim.setEndValue(0.0)
        self._anim.start()

    def _ao_terminar(self, forcar=False):
        if forcar or self._anim.endValue() == 0.0:
            self._relogio.stop()
            self.hide()

    def _avancar(self):
        self._deslocamento = (self._deslocamento + 1.2) % 20
        self.update()

    def paintEvent(self, _evento):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect()).adjusted(12, 12, -12, -12)

        painter.fillRect(self.rect(), QColor(238, 242, 247, 215))
        caminho = QPainterPath()
        caminho.addRoundedRect(area, 16, 16)
        painter.fillPath(caminho, QColor(219, 234, 254, 170))

        caneta = QPen(QColor("#2563eb"), 2.5, Qt.PenStyle.CustomDashLine)
        caneta.setDashPattern([6, 4])
        caneta.setDashOffset(-self._deslocamento)
        painter.setPen(caneta)
        painter.drawPath(caminho)

        # Seta para baixo sobre uma bandeja.
        centro_x = area.center().x()
        topo = area.center().y() - 70
        painter.setPen(QPen(QColor("#2563eb"), 4, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        balanco = 4 * math.sin(self._deslocamento / 20 * 6.283)
        painter.drawLine(int(centro_x), int(topo + balanco), int(centro_x), int(topo + 38 + balanco))
        painter.drawLine(int(centro_x - 14), int(topo + 24 + balanco), int(centro_x), int(topo + 38 + balanco))
        painter.drawLine(int(centro_x + 14), int(topo + 24 + balanco), int(centro_x), int(topo + 38 + balanco))
        painter.drawPolyline(*[
            QPointF(x, y) for x, y in (
                (centro_x - 30, topo + 40), (centro_x - 30, topo + 54),
                (centro_x + 30, topo + 54), (centro_x + 30, topo + 40),
            )
        ])

        fonte = QFont("Segoe UI")
        fonte.setPixelSize(20)
        fonte.setBold(True)
        painter.setFont(fonte)
        painter.setPen(QColor("#1e3a8a"))
        painter.drawText(QRectF(area.left(), area.center().y() - 2, area.width(), 30),
                         Qt.AlignmentFlag.AlignCenter, self.texto)
        fonte.setPixelSize(13)
        fonte.setBold(False)
        painter.setFont(fonte)
        painter.setPen(QColor("#475569"))
        painter.drawText(QRectF(area.left(), area.center().y() + 28, area.width(), 22),
                         Qt.AlignmentFlag.AlignCenter, self.subtitulo)
        painter.end()
