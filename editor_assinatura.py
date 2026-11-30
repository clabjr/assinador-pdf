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


class BoxAssinaturaWidget(QFrame):
    """
    Representação visual da assinatura (retângulo arrastável).
    """
    posicao_alterada = pyqtSignal(int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.drag_start = QPoint()
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.setStyleSheet("""
            QFrame {
                border: 2px dashed #00b4d8;
                background-color: rgba(0, 180, 216, 30);
                border-radius: 4px;
            }
        """)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_start = event.pos()
            event.accept()

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            nova_pos = self.mapToParent(event.pos() - self.drag_start)
            
            # Limitar dentro do widget pai (a página)
            parent_rect = self.parentWidget().rect()
            x = max(0, min(nova_pos.x(), parent_rect.width() - self.width()))
            y = max(0, min(nova_pos.y(), parent_rect.height() - self.height()))
            
            self.move(x, y)
            self.posicao_alterada.emit(x, y)
            event.accept()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        # Desenha texto descritivo no centro da assinatura
        painter.setPen(QColor("#0096c7"))
        painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        text = "Área da Assinatura"
        
        # Desenha as coordenadas
        coords = f"{self.width()}x{self.height()} px"
        
        rect = self.rect()
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, f"{text}\n{coords}")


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
        
        # Conecta eventos de ajuste
        self.virtual_page.box_assinatura.posicao_alterada.connect(self.ao_arrastar_assinatura)
        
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

        spinbox.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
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
