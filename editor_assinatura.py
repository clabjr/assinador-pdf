from pathlib import Path
from PyQt6.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QSpinBox, QPushButton, QFrame, QCheckBox, QToolButton
)
from PyQt6.QtCore import Qt, QPoint, pyqtSignal
from PyQt6.QtGui import QPainter, QColor, QPen, QBrush, QFont, QPixmap
import fitz
import pikepdf

from config_manager import carregar_config, obter_assinatura, definir_assinatura
from window_state import (
    configurar_janela_com_estado,
    criar_botao_maximizar,
    salvar_estado_janela,
    atualizar_texto_botao,
)


def pil_para_qpixmap(imagem):
    """Converte uma imagem PIL em QPixmap."""
    import io

    dados = io.BytesIO()
    imagem.save(dados, format="PNG")
    pixmap = QPixmap()
    pixmap.loadFromData(dados.getvalue(), "PNG")
    return pixmap


def pixmap_do_carimbo_atual():
    """Previa do carimbo selecionado (com dados de exemplo), ou None."""
    try:
        from seletor_carimbo import imagem_previa_carimbo

        config = carregar_config()
        return pil_para_qpixmap(imagem_previa_carimbo(config.get("carimbo_selecionado")))
    except Exception:
        return None


class BoxAssinaturaWidget(QFrame):
    """
    Representacao da assinatura na pagina: mostra o carimbo, pode ser
    arrastada e redimensionada pelo canto inferior direito (mantendo a
    proporcao do carimbo).
    """
    posicao_alterada = pyqtSignal(int, int)
    tamanho_alterado = pyqtSignal(int, int)

    TAMANHO_ALCA = 14
    LARGURA_MINIMA = 30

    def __init__(self, parent=None):
        super().__init__(parent)
        self.drag_start = QPoint()
        self._redimensionando = False
        self.redimensionavel = True
        self.proporcao = 2.5
        self.pixmap = None
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.setStyleSheet("QFrame { background: transparent; border: none; }")

    def definir_imagem(self, pixmap):
        self.pixmap = pixmap if pixmap is not None and not pixmap.isNull() else None
        self.update()

    def _na_alca(self, pos):
        return (
            self.redimensionavel
            and pos.x() >= self.width() - self.TAMANHO_ALCA
            and pos.y() >= self.height() - self.TAMANHO_ALCA
        )

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._redimensionando = self._na_alca(event.pos())
            self.drag_start = event.pos()
            event.accept()

    def mouseReleaseEvent(self, event):
        self._redimensionando = False
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event):
        if not event.buttons() & Qt.MouseButton.LeftButton:
            self.setCursor(
                Qt.CursorShape.SizeFDiagCursor if self._na_alca(event.pos())
                else Qt.CursorShape.SizeAllCursor
            )
            return

        parent_rect = self.parentWidget().rect()
        if self._redimensionando:
            largura_max = min(
                parent_rect.width() - self.x(),
                int((parent_rect.height() - self.y()) * self.proporcao),
            )
            largura = max(self.LARGURA_MINIMA, min(event.pos().x(), largura_max))
            altura = max(1, round(largura / max(self.proporcao, 0.01)))
            self.resize(largura, altura)
            self.tamanho_alterado.emit(largura, altura)
            event.accept()
            return

        nova_pos = self.mapToParent(event.pos() - self.drag_start)
        x = max(0, min(nova_pos.x(), parent_rect.width() - self.width()))
        y = max(0, min(nova_pos.y(), parent_rect.height() - self.height()))
        self.move(x, y)
        self.posicao_alterada.emit(x, y)
        event.accept()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = self.rect().adjusted(0, 0, -1, -1)

        if self.pixmap is not None:
            painter.fillRect(rect, QColor(255, 255, 255, 140))
            painter.drawPixmap(rect, self.pixmap)
        else:
            painter.fillRect(rect, QColor(0, 180, 216, 30))
            painter.setPen(QColor("#0096c7"))
            painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "Area da Assinatura")

        caneta = QPen(QColor("#0284c7"), 1.5, Qt.PenStyle.DashLine)
        painter.setPen(caneta)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(rect)

        if self.redimensionavel:
            alca = self.TAMANHO_ALCA - 4
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#0284c7"))
            painter.drawRect(self.width() - alca - 1, self.height() - alca - 1, alca, alca)


class PaginaVirtualWidget(QWidget):
    """
    Widget que desenha a folha em branco proporcional ao tamanho real do PDF.
    """
    dimensoes_alteradas = pyqtSignal(int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pdf_width = 595.0
        self.pdf_height = 842.0
        self.scale = 1.0
        self.page_pixmap = None
        # Retangulos (em pontos do PDF, origem no canto superior esquerdo)
        # destacados na pagina: o termo encontrado.
        self.destaques = []
        self.box_assinatura = BoxAssinaturaWidget(self)
        
        # Estilização da página virtual (efeito de folha de papel)
        self.setStyleSheet("""
            QWidget {
                background-color: #ffffff;
            }
        """)
        
    def set_pdf_size(self, width, height):
        self.pdf_width = max(100.0, width)
        self.pdf_height = max(100.0, height)
        self.ajustar_escala()
        self.update()

    def set_page_pixmap(self, pixmap):
        self.page_pixmap = pixmap
        self.update()

    def ajustar_escala(self):
        # Calcula escala para caber no widget pai com margem
        parent = self.parentWidget()
        if not parent:
            return
            
        margem = 40
        max_w = parent.width() - margem
        max_h = parent.height() - margem
        
        if max_w <= 0 or max_h <= 0:
            return
            
        scale_w = max_w / self.pdf_width
        scale_h = max_h / self.pdf_height
        self.scale = min(scale_w, scale_h)
        
        w_widget = int(self.pdf_width * self.scale)
        h_widget = int(self.pdf_height * self.scale)
        
        self.setFixedSize(w_widget, h_widget)
        self.dimensoes_alteradas.emit(w_widget, h_widget)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        # Desenha fundo branco com borda leve
        painter.setPen(QPen(QColor("#cccccc"), 1))
        painter.setBrush(QBrush(QColor("#ffffff")))
        painter.drawRect(0, 0, self.width() - 1, self.height() - 1)

        if self.page_pixmap and not self.page_pixmap.isNull():
            painter.drawPixmap(
                self.rect().adjusted(1, 1, -1, -1),
                self.page_pixmap
            )

        for indice, (x0, y0, x1, y1) in enumerate(self.destaques):
            cor = QColor(250, 204, 21, 140 if indice == 0 else 60)
            painter.setPen(QPen(QColor("#ca8a04"), 1))
            painter.setBrush(QBrush(cor))
            painter.drawRect(
                int(x0 * self.scale), int(y0 * self.scale),
                max(2, int((x1 - x0) * self.scale)), max(2, int((y1 - y0) * self.scale)),
            )


class EditorAssinaturaDialog(QDialog):
    """
    Diálogo para configurar graficamente a posição e tamanho da assinatura.
    """
    def __init__(self, caminho_pdf, parent=None):
        super().__init__(parent)
        self.caminho_pdf = Path(caminho_pdf)
        self.total_paginas = 1
        
        self.pdf_w = 595.0
        self.pdf_h = 842.0
        self.proporcao_assinatura = 2.5
        self.ajustando_proporcao = False
        
        self.setWindowTitle("Configurar Posição da Assinatura")
        configurar_janela_com_estado(self, "editor_assinatura", 850, 650)
        self.setStyleSheet("QDialog { background-color: #eef2f7; }")
        
        # Setup UI
        self.init_ui()
        
        # Carrega dados do PDF
        self.carregar_pdf()
        
        # Carrega configuração existente
        self.carregar_configuracao()
        
        # Mostra o carimbo selecionado dentro da area da assinatura.
        box = self.virtual_page.box_assinatura
        box.definir_imagem(pixmap_do_carimbo_atual())
        box.proporcao = self.proporcao_assinatura

        # Conecta eventos de ajuste
        box.posicao_alterada.connect(self.ao_arrastar_assinatura)
        box.tamanho_alterado.connect(self.ao_redimensionar_assinatura)
        
    def init_ui(self):
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(15, 15, 15, 15)
        main_layout.setSpacing(15)
        
        # Painel Esquerdo: Visualizador de página
        self.visualizador_container = QWidget(self)
        self.visualizador_container.setStyleSheet("background-color: #eef2f7; border-radius: 8px;")
        vis_layout = QVBoxLayout(self.visualizador_container)
        vis_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        self.virtual_page = PaginaVirtualWidget(self.visualizador_container)
        vis_layout.addWidget(self.virtual_page)
        
        main_layout.addWidget(self.visualizador_container, 3)
        
        # Painel Direito: Configurações e controles
        self.painel_controles = QWidget(self)
        self.painel_controles.setFixedWidth(260)
        self.painel_controles.setStyleSheet("""
            QWidget {
                background-color: #f6f8fb;
                color: #172033;
                border-radius: 8px;
            }
            QLabel {
                font-family: 'Segoe UI';
                font-size: 11px;
                color: #334155;
                background-color: transparent;
            }
            QSpinBox {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 5px;
                color: #0f172a;
                padding: 4px 8px;
                font-size: 12px;
                min-height: 28px;
                selection-background-color: #2563eb;
                selection-color: #ffffff;
            }
            QSpinBox:focus {
                border-color: #2563eb;
            }
            QToolButton {
                background-color: #e2e8f0;
                color: #0f172a;
                border: 1px solid #cbd5e1;
                border-radius: 4px;
                font-size: 10px;
                font-weight: bold;
                padding: 0;
            }
            QToolButton:hover {
                background-color: #bfdbfe;
                border-color: #2563eb;
            }
            QCheckBox {
                color: #172033;
                background-color: transparent;
                font-size: 12px;
            }
            QPushButton {
                background-color: #2563eb;
                color: #ffffff;
                border: none;
                border-radius: 5px;
                padding: 8px 16px;
                font-family: 'Segoe UI';
                font-size: 12px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #1d4ed8;
            }
            QPushButton#btnCancel {
                background-color: #e5e7eb;
                color: #111827;
            }
            QPushButton#btnCancel:hover {
                background-color: #d1d5db;
            }
        """)
        
        ctrl_layout = QVBoxLayout(self.painel_controles)
        ctrl_layout.setContentsMargins(15, 15, 15, 15)
        ctrl_layout.setSpacing(12)
        
        # Título
        lbl_titulo = QLabel("Configuração Visual", self)
        lbl_titulo.setStyleSheet("font-size: 14px; font-weight: bold; color: #0f172a;")
        ctrl_layout.addWidget(lbl_titulo)
        
        # Linha Divisória
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        line.setStyleSheet("background-color: #cbd5e1; max-height: 1px;")
        ctrl_layout.addWidget(line)
        
        # Info do arquivo
        self.lbl_pdf_info = QLabel("Arquivo: -", self)
        self.lbl_pdf_info.setWordWrap(True)
        self.lbl_pdf_info.setToolTip("Mostra o PDF usado como referencia para posicionar a assinatura.")
        ctrl_layout.addWidget(self.lbl_pdf_info)
        
        # Seletor de Página
        lbl_pag = QLabel("Página de Assinatura:", self)
        ctrl_layout.addWidget(lbl_pag)
        self.sb_pagina = QSpinBox(self)
        self.sb_pagina.setMinimum(1)
        self.sb_pagina.setToolTip("Escolhe a pagina do PDF onde a assinatura sera inserida.")
        self.sb_pagina.valueChanged.connect(self.ao_alterar_pagina)
        ctrl_layout.addWidget(self.sb_pagina)
        
        # Coordenada X
        lbl_x = QLabel("Posição X (pontos PDF):", self)
        ctrl_layout.addWidget(lbl_x)
        self.sb_x = QSpinBox(self)
        self.sb_x.setRange(0, 2000)
        self.sb_x.setToolTip("Define a posicao horizontal da assinatura na pagina.")
        self.sb_x.valueChanged.connect(self.ao_alterar_spinbox)
        ctrl_layout.addWidget(self.sb_x)
        
        # Coordenada Y
        lbl_y = QLabel("Posição Y (pontos PDF):", self)
        ctrl_layout.addWidget(lbl_y)
        self.sb_y = QSpinBox(self)
        self.sb_y.setRange(0, 2000)
        self.sb_y.setToolTip("Define a posicao vertical da assinatura na pagina.")
        self.sb_y.valueChanged.connect(self.ao_alterar_spinbox)
        ctrl_layout.addWidget(self.sb_y)
        
        # Largura
        lbl_w = QLabel("Largura (pontos PDF):", self)
        ctrl_layout.addWidget(lbl_w)
        self.sb_w = QSpinBox(self)
        self.sb_w.setRange(10, 1000)
        self.sb_w.setSingleStep(5)
        self.sb_w.setToolTip("Define a largura do carimbo da assinatura.")
        self.sb_w.valueChanged.connect(self.ao_alterar_largura)
        ctrl_layout.addWidget(self.criar_campo_com_botoes(self.sb_w))
        
        # Altura
        lbl_h = QLabel("Altura (pontos PDF):", self)
        ctrl_layout.addWidget(lbl_h)
        self.sb_h = QSpinBox(self)
        self.sb_h.setRange(10, 1000)
        self.sb_h.setSingleStep(5)
        self.sb_h.setToolTip("Define a altura do carimbo da assinatura.")
        self.sb_h.valueChanged.connect(self.ao_alterar_altura)
        ctrl_layout.addWidget(self.criar_campo_com_botoes(self.sb_h))

        self.chk_manter_proporcao = QCheckBox("Manter proporcao", self)
        self.chk_manter_proporcao.setChecked(True)
        # O carimbo e sempre gravado na proporcao da imagem (sem distorcer),
        # entao a opcao fica sempre ativa e oculta.
        self.chk_manter_proporcao.setVisible(False)
        self.chk_manter_proporcao.setToolTip(
            "Mantem a proporcao do carimbo ao alterar largura ou altura."
        )
        self.chk_manter_proporcao.toggled.connect(self.ao_alterar_manter_proporcao)
        ctrl_layout.addWidget(self.chk_manter_proporcao)
        
        ctrl_layout.addStretch()
        
        # Botões
        self.btn_maximizar = criar_botao_maximizar(self)
        ctrl_layout.addWidget(self.btn_maximizar)

        self.btn_salvar = QPushButton("Salvar Configuração", self)
        self.btn_salvar.setToolTip("Salva a posicao e o tamanho atuais da assinatura.")
        self.btn_salvar.clicked.connect(self.salvar_configuracao)
        ctrl_layout.addWidget(self.btn_salvar)
        
        self.btn_cancelar = QPushButton("Cancelar", self)
        self.btn_cancelar.setObjectName("btnCancel")
        self.btn_cancelar.setToolTip("Fecha o editor sem salvar as alteracoes.")
        self.btn_cancelar.clicked.connect(self.reject)
        ctrl_layout.addWidget(self.btn_cancelar)
        
        main_layout.addWidget(self.painel_controles, 1)

    def criar_campo_com_botoes(self, spinbox):
        container = QWidget(self)
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        # Com folha de estilo, um QSpinBox com NoButtons fica com o campo de
        # texto com 1px de largura (o valor nao aparece). As setas continuam
        # existindo, com largura zero; os botoes ao lado fazem esse papel.
        spinbox.setStyleSheet(
            "QSpinBox::up-button, QSpinBox::down-button { width: 0px; border: none; }"
        )
        layout.addWidget(spinbox, 1)

        botoes = QVBoxLayout()
        botoes.setContentsMargins(0, 0, 0, 0)
        botoes.setSpacing(2)

        btn_up = QToolButton(container)
        btn_up.setText("▲")
        btn_up.setToolTip("Aumenta este valor.")
        btn_up.setFixedSize(36, 24)
        btn_up.setAutoRepeat(True)
        btn_up.clicked.connect(spinbox.stepUp)

        btn_down = QToolButton(container)
        btn_down.setText("▼")
        btn_down.setToolTip("Diminui este valor.")
        btn_down.setFixedSize(36, 24)
        btn_down.setAutoRepeat(True)
        btn_down.clicked.connect(spinbox.stepDown)

        botoes.addWidget(btn_up)
        botoes.addWidget(btn_down)
        layout.addLayout(botoes)

        return container

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.virtual_page.ajustar_escala()
        self.atualizar_box_na_tela()
        atualizar_texto_botao(self)

    def closeEvent(self, event):
        salvar_estado_janela(self)
        super().closeEvent(event)

    def reject(self):
        salvar_estado_janela(self)
        super().reject()

    def renderizar_pagina(self, pagina):
        try:
            with fitz.open(self.caminho_pdf) as doc:
                page_idx = max(0, min(pagina - 1, len(doc) - 1))
                page = doc[page_idx]
                pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)

                qpixmap = QPixmap()
                qpixmap.loadFromData(pix.tobytes("png"), "PNG")
                self.virtual_page.set_page_pixmap(qpixmap)

        except Exception as e:
            self.virtual_page.set_page_pixmap(None)
            self.lbl_pdf_info.setText(f"Erro ao renderizar PDF: {e}")

    def carregar_pdf(self):
        try:
            with pikepdf.open(self.caminho_pdf) as pdf:
                self.total_paginas = len(pdf.pages)
                self.sb_pagina.setMaximum(self.total_paginas)
                
                # Dimensões da primeira página
                first_page = pdf.pages[0]
                mediabox = first_page.mediabox
                self.pdf_w = float(mediabox[2] - mediabox[0])
                self.pdf_h = float(mediabox[3] - mediabox[1])
                
                self.virtual_page.set_pdf_size(self.pdf_w, self.pdf_h)
                self.renderizar_pagina(1)
                
                nome_formatado = self.caminho_pdf.name
                if len(nome_formatado) > 30:
                    nome_formatado = nome_formatado[:27] + "..."
                    
                self.lbl_pdf_info.setText(
                    f"<b>Arquivo:</b> {nome_formatado}<br>"
                    f"<b>Dimensões:</b> {int(self.pdf_w)} x {int(self.pdf_h)} pt<br>"
                    f"<b>Total Páginas:</b> {self.total_paginas}"
                )
        except Exception as e:
            self.lbl_pdf_info.setText(f"Erro ao abrir PDF: {e}")

    def carregar_configuracao(self):
        config = obter_assinatura()
        pagina = min(config.get("pagina", 1), self.total_paginas)
        
        self.ajustando_proporcao = True
        self.sb_pagina.setValue(pagina)
        
        self.sb_x.setValue(config.get("x", 20))
        self.sb_y.setValue(config.get("y", 20))
        self.sb_w.setValue(config.get("largura", 250))
        self.sb_h.setValue(config.get("altura", 100))

        # A altura acompanha a proporcao da imagem do carimbo selecionado,
        # para a pre-visualizacao corresponder ao que sera gravado no PDF.
        proporcao = self._proporcao_do_carimbo()
        if proporcao:
            topo = self.sb_y.value() + self.sb_h.value()
            nova_altura = max(self.sb_h.minimum(), round(self.sb_w.value() / proporcao))
            self.sb_h.setValue(min(nova_altura, self.sb_h.maximum()))
            self.sb_y.setValue(max(self.sb_y.minimum(), topo - self.sb_h.value()))
        self.ajustando_proporcao = False
        self.atualizar_proporcao_atual()
        if proporcao:
            self.proporcao_assinatura = proporcao
        
        self.atualizar_box_na_tela()

    def atualizar_box_na_tela(self):
        # Desconecta para evitar loop recursivo
        try:
            self.virtual_page.box_assinatura.posicao_alterada.disconnect(self.ao_arrastar_assinatura)
        except (TypeError, RuntimeError):
            pass
        
        scale = self.virtual_page.scale
        
        w_screen = int(self.sb_w.value() * scale)
        h_screen = int(self.sb_h.value() * scale)
        x_screen = int(self.sb_x.value() * scale)
        
        # Converte Y (PDF começa do canto inferior esquerdo, Qt do superior esquerdo)
        y_pdf = self.sb_y.value()
        y_screen = int(self.virtual_page.height() - (y_pdf * scale) - h_screen)
        
        # Mantém dentro das bordas
        x_screen = max(0, min(x_screen, self.virtual_page.width() - w_screen))
        y_screen = max(0, min(y_screen, self.virtual_page.height() - h_screen))
        
        self.virtual_page.box_assinatura.setGeometry(x_screen, y_screen, w_screen, h_screen)
        
        # Reconecta
        self.virtual_page.box_assinatura.posicao_alterada.connect(self.ao_arrastar_assinatura)

    def ao_arrastar_assinatura(self, x_screen, y_screen):
        # Desconecta spinboxes para evitar loop recursivo
        try:
            self.sb_x.valueChanged.disconnect(self.ao_alterar_spinbox)
        except (TypeError, RuntimeError):
            pass
        try:
            self.sb_y.valueChanged.disconnect(self.ao_alterar_spinbox)
        except (TypeError, RuntimeError):
            pass
        
        scale = self.virtual_page.scale
        w_screen = self.virtual_page.box_assinatura.width()
        h_screen = self.virtual_page.box_assinatura.height()
        
        x_pdf = int(x_screen / scale)
        
        # Inverte Y para retornar ao formato PDF (bottom-left origin)
        y_pdf = int((self.virtual_page.height() - y_screen - h_screen) / scale)
        
        self.sb_x.setValue(max(0, x_pdf))
        self.sb_y.setValue(max(0, y_pdf))
        
        # Reconecta
        self.sb_x.valueChanged.connect(self.ao_alterar_spinbox)
        self.sb_y.valueChanged.connect(self.ao_alterar_spinbox)

    def ao_alterar_spinbox(self):
        self.atualizar_box_na_tela()

    def ao_redimensionar_assinatura(self, largura_tela, _altura_tela):
        """Canto da assinatura arrastado: o canto superior esquerdo fica parado."""
        scale = self.virtual_page.scale or 1
        topo = self.sb_y.value() + self.sb_h.value()
        largura = max(self.sb_w.minimum(), min(round(largura_tela / scale), self.sb_w.maximum()))
        self.sb_w.setValue(largura)  # a altura acompanha a proporcao
        self.definir_valor_sem_sinal(self.sb_y, max(0, topo - self.sb_h.value()))
        self.atualizar_box_na_tela()

    @staticmethod
    def _proporcao_do_carimbo():
        try:
            from assinatura import _carimbo_e_modelo, proporcao_carimbo

            carimbo, modelo = _carimbo_e_modelo(carregar_config())
            return proporcao_carimbo(carimbo, modelo)
        except Exception:
            return None

    def atualizar_proporcao_atual(self):
        altura = max(1, self.sb_h.value())
        self.proporcao_assinatura = self.sb_w.value() / altura
        if hasattr(self, "virtual_page"):
            self.virtual_page.box_assinatura.proporcao = self.proporcao_assinatura

    def definir_valor_sem_sinal(self, spinbox, valor):
        bloqueado = spinbox.blockSignals(True)
        spinbox.setValue(valor)
        spinbox.blockSignals(bloqueado)

    def ao_alterar_manter_proporcao(self, ativo):
        if ativo:
            self.atualizar_proporcao_atual()

    def ao_alterar_largura(self, *_):
        if self.ajustando_proporcao:
            return

        largura = self.sb_w.value()

        if self.chk_manter_proporcao.isChecked():
            nova_altura = round(largura / max(self.proporcao_assinatura, 0.01))
            nova_altura = max(self.sb_h.minimum(), min(nova_altura, self.sb_h.maximum()))
            self.definir_valor_sem_sinal(self.sb_h, nova_altura)
        else:
            self.atualizar_proporcao_atual()

        self.atualizar_box_na_tela()

    def ao_alterar_altura(self, *_):
        if self.ajustando_proporcao:
            return

        altura = self.sb_h.value()

        if self.chk_manter_proporcao.isChecked():
            nova_largura = round(altura * self.proporcao_assinatura)
            nova_largura = max(self.sb_w.minimum(), min(nova_largura, self.sb_w.maximum()))
            self.definir_valor_sem_sinal(self.sb_w, nova_largura)
        else:
            self.atualizar_proporcao_atual()

        self.atualizar_box_na_tela()

    def ao_alterar_pagina(self, pagina):
        # Caso mudemos de página, atualiza dimensões de pikepdf se forem diferentes
        try:
            with pikepdf.open(self.caminho_pdf) as pdf:
                page_idx = max(0, min(pagina - 1, len(pdf.pages) - 1))
                page = pdf.pages[page_idx]
                mediabox = page.mediabox
                self.pdf_w = float(mediabox[2] - mediabox[0])
                self.pdf_h = float(mediabox[3] - mediabox[1])
                
                self.virtual_page.set_pdf_size(self.pdf_w, self.pdf_h)
                self.renderizar_pagina(pagina)
                self.atualizar_box_na_tela()
        except Exception:
            pass

    def salvar_configuracao(self):
        definir_assinatura(
            pagina=self.sb_pagina.value(),
            x=self.sb_x.value(),
            y=self.sb_y.value(),
            largura=self.sb_w.value(),
            altura=self.sb_h.value()
        )
        salvar_estado_janela(self)
        self.accept()


LIMITES_DESLOCAMENTO = (-99, 999)


class PreviaTermoDialog(QDialog):
    """
    Pre-visualizacao do modo "Por termo no documento": mostra, em cada PDF,
    onde o termo foi encontrado (destacado em amarelo) e onde o carimbo vai
    ficar. O carimbo pode ser arrastado (ajusta o deslocamento) e
    redimensionado (ajusta a largura).
    """

    def __init__(self, arquivos, configuracao, parent=None):
        super().__init__(parent)
        from assinatura import ajustar_caixa_a_proporcao, _carimbo_e_modelo, proporcao_carimbo

        self.arquivos = [str(a) for a in arquivos]
        self.indice = 0
        self.configuracao = dict(configuracao, modo="termo")
        try:
            carimbo, modelo = _carimbo_e_modelo(carregar_config())
            self.proporcao = proporcao_carimbo(carimbo, modelo)
        except Exception:
            self.proporcao = 2.5
        self.configuracao = ajustar_caixa_a_proporcao(self.configuracao, self.proporcao)
        self.deslocamento_x = int(self.configuracao.get("deslocamento_x", 0) or 0)
        self.deslocamento_y = int(self.configuracao.get("deslocamento_y", 8) or 0)
        self.largura = float(self.configuracao["largura"])
        self._base = None  # posicao do carimbo sem deslocamento (pontos, topo-esquerda)
        self._pagina_h = 842.0

        self.setWindowTitle("Pre-visualizar posicao por termo")
        configurar_janela_com_estado(self, "previa_termo", 900, 680)
        self.setStyleSheet("QDialog { background-color: #eef2f7; }")
        self._montar_tela()

        box = self.virtual_page.box_assinatura
        box.proporcao = self.proporcao
        box.definir_imagem(pixmap_do_carimbo_atual())
        box.posicao_alterada.connect(self._ao_arrastar)
        box.tamanho_alterado.connect(self._ao_redimensionar)
        self._carregar_arquivo()

    # ---- Tela -------------------------------------------------------------

    def _montar_tela(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(15)

        self.visualizador = QWidget(self)
        vis = QVBoxLayout(self.visualizador)
        vis.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.virtual_page = PaginaVirtualWidget(self.visualizador)
        vis.addWidget(self.virtual_page)
        layout.addWidget(self.visualizador, 3)

        painel = QWidget(self)
        painel.setFixedWidth(270)
        painel.setStyleSheet(
            "QWidget { background-color: #f6f8fb; color: #172033; border-radius: 8px; }"
            "QLabel { background: transparent; font-family: 'Segoe UI'; font-size: 12px; }"
            "QPushButton { background-color: #2563eb; color: #ffffff; border: none; "
            "border-radius: 5px; padding: 8px 12px; font-weight: bold; }"
            "QPushButton:hover { background-color: #1d4ed8; }"
            "QPushButton:disabled { background-color: #e5e7eb; color: #94a3b8; }"
            "QPushButton#btnCancel, QPushButton#btnSecondary { background-color: #e5e7eb; color: #111827; }"
        )
        controles = QVBoxLayout(painel)
        controles.setContentsMargins(15, 15, 15, 15)
        controles.setSpacing(10)

        titulo = QLabel("Posicao por termo", painel)
        titulo.setStyleSheet("font-size: 14px; font-weight: bold; color: #0f172a;")
        controles.addWidget(titulo)

        termo = (self.configuracao.get("termo") or "").strip()
        lbl_termo = QLabel(f"<b>Termo:</b> {termo}", painel)
        lbl_termo.setWordWrap(True)
        controles.addWidget(lbl_termo)

        navegacao = QHBoxLayout()
        self.btn_anterior = QPushButton("<", painel)
        self.btn_anterior.setObjectName("btnSecondary")
        self.btn_anterior.setFixedWidth(40)
        self.btn_anterior.setToolTip("PDF anterior")
        self.btn_anterior.clicked.connect(lambda: self._ir_para(self.indice - 1))
        self.lbl_contador = QLabel("", painel)
        self.lbl_contador.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.btn_proximo = QPushButton(">", painel)
        self.btn_proximo.setObjectName("btnSecondary")
        self.btn_proximo.setFixedWidth(40)
        self.btn_proximo.setToolTip("Proximo PDF")
        self.btn_proximo.clicked.connect(lambda: self._ir_para(self.indice + 1))
        navegacao.addWidget(self.btn_anterior)
        navegacao.addWidget(self.lbl_contador, 1)
        navegacao.addWidget(self.btn_proximo)
        controles.addLayout(navegacao)

        self.lbl_arquivo = QLabel("", painel)
        self.lbl_arquivo.setWordWrap(True)
        controles.addWidget(self.lbl_arquivo)

        self.lbl_situacao = QLabel("", painel)
        self.lbl_situacao.setWordWrap(True)
        controles.addWidget(self.lbl_situacao)

        self.lbl_valores = QLabel("", painel)
        self.lbl_valores.setWordWrap(True)
        controles.addWidget(self.lbl_valores)

        dica = QLabel(
            "Arraste o carimbo para ajustar o deslocamento em relacao ao termo. "
            "Arraste o canto inferior direito para mudar o tamanho.\n\n"
            "O mesmo ajuste vale para todos os PDFs do lote.",
            painel,
        )
        dica.setWordWrap(True)
        dica.setStyleSheet("color: #475569;")
        controles.addWidget(dica)
        controles.addStretch()

        btn_zerar = QPushButton("Voltar a posicao padrao", painel)
        btn_zerar.setObjectName("btnSecondary")
        btn_zerar.setToolTip("Coloca o carimbo logo junto ao termo (deslocamento 0 e 8).")
        btn_zerar.clicked.connect(self._zerar)
        controles.addWidget(btn_zerar)

        self.btn_maximizar = criar_botao_maximizar(self)
        controles.addWidget(self.btn_maximizar)

        btn_usar = QPushButton("Usar esta posicao", painel)
        btn_usar.clicked.connect(self.accept)
        controles.addWidget(btn_usar)

        btn_cancelar = QPushButton("Cancelar", painel)
        btn_cancelar.setObjectName("btnCancel")
        btn_cancelar.clicked.connect(self.reject)
        controles.addWidget(btn_cancelar)

        layout.addWidget(painel, 1)

    # ---- Dados ------------------------------------------------------------

    @property
    def altura(self):
        return self.largura / max(self.proporcao, 0.01)

    def _ir_para(self, indice):
        if 0 <= indice < len(self.arquivos):
            self.indice = indice
            self._carregar_arquivo()

    def _carregar_arquivo(self):
        from assinatura import ErroAssinatura, localizar_posicao_por_termo

        caminho = self.arquivos[self.indice]
        self.lbl_contador.setText(f"{self.indice + 1} de {len(self.arquivos)}")
        self.btn_anterior.setEnabled(self.indice > 0)
        self.btn_proximo.setEnabled(self.indice < len(self.arquivos) - 1)
        self.lbl_arquivo.setText(f"<b>Arquivo:</b> {Path(caminho).name}")

        config = dict(self.configuracao, largura=self.largura, altura=self.altura,
                      deslocamento_x=0, deslocamento_y=0)
        self._base = None
        pagina = 1
        posicao = None
        try:
            posicao = localizar_posicao_por_termo(caminho, config)
            pagina = posicao["pagina"]
        except ErroAssinatura as erro:
            self.lbl_situacao.setText(f"<span style='color:#b91c1c'><b>{erro}</b></span>")
        except Exception as erro:
            self.lbl_situacao.setText(f"<span style='color:#b91c1c'>Erro ao abrir o PDF: {erro}</span>")
        else:
            self.lbl_situacao.setText(
                f"<span style='color:#15803d'><b>Termo encontrado na pagina {pagina}.</b></span>"
            )

        try:
            with fitz.open(caminho) as doc:
                page = doc[max(0, min(pagina - 1, len(doc) - 1))]
                self._pagina_h = page.rect.height
                self.virtual_page.set_pdf_size(page.rect.width, page.rect.height)
                pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
                qpixmap = QPixmap()
                qpixmap.loadFromData(pix.tobytes("png"), "PNG")
                self.virtual_page.set_page_pixmap(qpixmap)
                termo = (self.configuracao.get("termo") or "").strip()
                self.virtual_page.destaques = [
                    (r.x0, r.y0, r.x1, r.y1) for r in page.search_for(termo)
                ] if termo else []
                if posicao is not None:
                    # Base = canto superior esquerdo do carimbo sem deslocamento.
                    y_topo = page.rect.height - posicao["y"] - self.altura
                    self._base = (posicao["x"], y_topo)
        except Exception:
            self.virtual_page.set_page_pixmap(None)

        self.virtual_page.box_assinatura.setVisible(self._base is not None)
        self._posicionar_box()

    def _posicionar_box(self):
        self._atualizar_valores()
        if self._base is None:
            return
        scale = self.virtual_page.scale
        box = self.virtual_page.box_assinatura
        largura = max(1, int(self.largura * scale))
        altura = max(1, int(self.altura * scale))
        x = int((self._base[0] + self.deslocamento_x) * scale)
        y = int((self._base[1] + self.deslocamento_y) * scale)
        x = max(0, min(x, self.virtual_page.width() - largura))
        y = max(0, min(y, self.virtual_page.height() - altura))
        bloqueado = box.blockSignals(True)
        box.setGeometry(x, y, largura, altura)
        box.blockSignals(bloqueado)

    def _atualizar_valores(self):
        self.lbl_valores.setText(
            f"<b>Deslocamento:</b> horizontal {self.deslocamento_x}, "
            f"vertical {self.deslocamento_y}<br>"
            f"<b>Tamanho:</b> {round(self.largura)} x {round(self.altura)} pontos"
        )

    @staticmethod
    def _limitar(valor):
        minimo, maximo = LIMITES_DESLOCAMENTO
        return max(minimo, min(maximo, int(round(valor))))

    def _ao_arrastar(self, x_tela, y_tela):
        if self._base is None:
            return
        scale = self.virtual_page.scale or 1
        self.deslocamento_x = self._limitar(x_tela / scale - self._base[0])
        self.deslocamento_y = self._limitar(y_tela / scale - self._base[1])
        self._atualizar_valores()

    def _ao_redimensionar(self, largura_tela, _altura_tela):
        scale = self.virtual_page.scale or 1
        self.largura = max(10.0, min(1000.0, largura_tela / scale))
        self._atualizar_valores()

    def _zerar(self):
        self.deslocamento_x, self.deslocamento_y = 0, 8
        self._posicionar_box()

    def resultado(self):
        """(deslocamento_x, deslocamento_y, largura, altura) escolhidos."""
        return (
            self.deslocamento_x,
            self.deslocamento_y,
            int(round(self.largura)),
            int(round(self.altura)),
        )

    # ---- Janela -----------------------------------------------------------

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.virtual_page.ajustar_escala()
        self._posicionar_box()
        atualizar_texto_botao(self)

    def accept(self):
        salvar_estado_janela(self)
        super().accept()

    def reject(self):
        salvar_estado_janela(self)
        super().reject()
