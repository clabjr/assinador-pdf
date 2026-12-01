import os
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

import fitz

from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QProgressDialog,
    QPushButton,
    QSpinBox,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QCheckBox,
)
from PyQt6.QtCore import QThread, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPixmap

from config_manager import carregar_config, definir_valor, obter_valor
from editor_assinatura import EditorAssinaturaDialog, PreviaTermoDialog
import fila_arquivos
from instancia import ReceptorPedidos
from janela_verificacao import VerificarAssinaturasDialog
from seletor_carimbo import SelecionarCarimboDialog, nome_carimbo
import politica_icp
from assinatura import DIAS_AVISO_VENCIMENTO, dias_para_vencer, pdf_possui_assinaturas
from worker import AssinaturaWorker
from relatorio import gerar_relatorio
from window_state import (
    configurar_janela_com_estado,
    criar_botao_maximizar,
    salvar_estado_janela,
    atualizar_texto_botao,
)


from versao import DESENVOLVEDOR, NOME_APP as NOME_SOFTWARE, VERSAO as VERSAO_SOFTWARE
import atualizador
TEMPO_SPLASH_SEGUNDOS = 1  # tempo minimo; a tela fecha assim que o app carrega


QSS_DARK = """
QWidget {
    background-color: #eef2f7;
    color: #172033;
    font-family: 'Segoe UI', Arial, sans-serif;
    font-size: 13px;
}

QGroupBox {
    background-color: #f6f8fb;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    margin-top: 16px;
    padding: 16px;
    font-weight: bold;
    color: #0f172a;
}

QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 5px;
}

QLabel {
    color: #334155;
}

QComboBox, QLineEdit, QSpinBox, QTextEdit, QListWidget {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 8px;
    color: #0f172a;
    selection-background-color: #2563eb;
    selection-color: #ffffff;
}

QComboBox:focus, QLineEdit:focus, QSpinBox:focus, QTextEdit:focus, QListWidget:focus {
    border: 1px solid #2563eb;
}

QPushButton {
    background-color: #2563eb;
    color: #ffffff;
    border: none;
    border-radius: 6px;
    padding: 10px 16px;
    font-weight: bold;
}

QPushButton:hover {
    background-color: #1d4ed8;
}

QPushButton:pressed {
    background-color: #1e40af;
}

QPushButton:disabled {
    background-color: #e5e7eb;
    color: #94a3b8;
}

QPushButton#btnCancel {
    background-color: #e5e7eb;
    color: #111827;
}

QPushButton#btnCancel:hover {
    background-color: #d1d5db;
}

QPushButton#btnSecondary {
    background-color: #ffffff;
    color: #172033;
    border: 1px solid #cbd5e1;
}

QPushButton#btnSecondary:hover {
    background-color: #bfdbfe;
    border-color: #2563eb;
}

QToolButton {
    background-color: #ffffff;
    color: #172033;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    font-weight: bold;
}

QToolButton:hover {
    background-color: #bfdbfe;
    border-color: #2563eb;
}

QProgressBar {
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    text-align: center;
    background-color: #ffffff;
    color: #0f172a;
    font-weight: bold;
    min-height: 20px;
}

QProgressBar::chunk {
    background-color: #22c55e;
    border-radius: 5px;
}
"""


def listar_certificados_windows():
    from win_cert_manager import listar_certificados_windows as listar

    return listar()


def _dias_restantes(cert):
    """Dias ate o certificado vencer (negativo: vencido); None se desconhecido."""
    try:
        from asn1crypto import x509 as asn1_x509

        return dias_para_vencer(asn1_x509.Certificate.load(cert["der"]))
    except Exception:
        try:
            fim = datetime.strptime(cert.get("not_after") or "", "%d/%m/%Y").date()
            return (fim - datetime.now().date()).days
        except (TypeError, ValueError):
            return None


def _ainda_nao_valido(cert):
    try:
        inicio = datetime.strptime(cert.get("not_before") or "", "%d/%m/%Y").date()
        return inicio > datetime.now().date()
    except (TypeError, ValueError):
        return False


def _texto_validade(dias):
    if dias is None:
        return ""
    if dias < 0:
        return "  [VENCIDO]"
    if dias == 0:
        return "  [VENCE HOJE]"
    if dias <= DIAS_AVISO_VENCIMENTO:
        return f"  [VENCE EM {dias} DIA{'S' if dias > 1 else ''}]"
    return ""


class SelecionarCertificadoDialog(QDialog):
    def __init__(self, certificados, ultimo_certificado="", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Selecionar Certificado Digital")
        configurar_janela_com_estado(self, "certificados", 760, 360)
        self.certificado_selecionado = None
        self.setStyleSheet(QSS_DARK)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)

        self.lista = QListWidget(self)
        self.lista.setToolTip(
            "Selecione o certificado digital que sera usado para assinar os PDFs."
        )
        layout.addWidget(self.lista)

        self._certificados = {}
        for cert in certificados:
            label = cert.get("label") or "(sem nome)"
            issuer = cert.get("issuer") or ""
            validade = cert.get("not_after") or ""
            thumbprint = cert.get("thumbprint") or ""
            dias = _dias_restantes(cert)
            self._certificados[thumbprint] = (cert, dias)

            item = QListWidgetItem(
                f"{label}{_texto_validade(dias)}\n"
                f"Emitido por: {issuer}\nValidade: {validade}"
            )
            if dias is not None and dias < 0 or _ainda_nao_valido(cert):
                item.setForeground(Qt.GlobalColor.darkRed)
            elif dias is not None and dias <= DIAS_AVISO_VENCIMENTO:
                item.setForeground(QColor("#b45309"))
            item.setData(256, thumbprint)
            self.lista.addItem(item)

            if ultimo_certificado and thumbprint == ultimo_certificado:
                self.lista.setCurrentItem(item)

        if self.lista.count() > 0 and self.lista.currentRow() < 0:
            self.lista.setCurrentRow(0)

        botoes = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        botoes.accepted.connect(self.accept)
        botoes.rejected.connect(self.reject)
        botoes.setToolTip("Confirme ou cancele a selecao do certificado.")
        layout.addWidget(botoes)

        self.lista.itemDoubleClicked.connect(lambda _: self.accept())

    def accept(self):
        item = self.lista.currentItem()
        if not item:
            QMessageBox.warning(self, "Aviso", "Selecione um certificado.")
            return

        thumbprint = item.data(256)
        cert, dias = self._certificados.get(thumbprint, ({}, None))

        if dias is not None and dias < 0:
            QMessageBox.warning(
                self, "Certificado vencido",
                f"O certificado venceu em {cert.get('not_after')}.\n\n"
                "Assinaturas feitas com ele nao sao validas. Escolha outro "
                "certificado ou renove este.",
            )
            return
        if _ainda_nao_valido(cert):
            QMessageBox.warning(
                self, "Certificado ainda nao valido",
                f"Este certificado so passa a valer em {cert.get('not_before')}.",
            )
            return
        if dias is not None and dias <= DIAS_AVISO_VENCIMENTO:
            quando = "hoje" if dias == 0 else f"em {dias} dia{'s' if dias > 1 else ''}"
            QMessageBox.information(
                self, "Certificado perto de vencer",
                f"Atencao: este certificado vence {quando} ({cert.get('not_after')}).\n\n"
                "A assinatura sera feita normalmente, mas providencie a renovacao.",
            )

        self.certificado_selecionado = thumbprint
        salvar_estado_janela(self)
        super().accept()

    def reject(self):
        salvar_estado_janela(self)
        super().reject()


class SplashDialog(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(NOME_SOFTWARE)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Dialog
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setModal(True)
        self.setFixedSize(420, 430)
        self.setStyleSheet(
            "QDialog { background-color: #eef2f7; border: 1px solid #cbd5e1; }"
            "QLabel { color: #0f172a; font-family: 'Segoe UI'; }"
            "QProgressBar { border: 1px solid #cbd5e1; border-radius: 6px; "
            "text-align: center; background-color: #ffffff; min-height: 20px; }"
            "QProgressBar::chunk { background-color: #2563eb; border-radius: 5px; }"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(25, 25, 25, 25)
        layout.setSpacing(12)

        self.logo = QLabel(self)
        self.logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pixmap = QPixmap(str(Path(__file__).parent / "assets" / "app_icon.png"))
        self.logo.setPixmap(
            pixmap.scaled(
                260,
                260,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        layout.addWidget(self.logo, 1)

        self.titulo = QLabel(NOME_SOFTWARE, self)
        self.titulo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.titulo.setStyleSheet("font-size: 20px; font-weight: bold;")
        layout.addWidget(self.titulo)

        self.status = QLabel("Iniciando...", self)
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.status)

        self.progresso = QProgressBar(self)
        self.progresso.setRange(0, TEMPO_SPLASH_SEGUNDOS * 10)
        self.progresso.setValue(0)
        layout.addWidget(self.progresso)

    def executar(self, carregar):
        """Mostra a tela de abertura enquanto `carregar()` monta o app."""
        self.progresso.setRange(0, 0)  # indicador de atividade
        self.status.setText("Carregando...")
        self.show()
        QApplication.processEvents()
        inicio = time.monotonic()

        try:
            resultado = carregar()
        finally:
            while time.monotonic() - inicio < TEMPO_SPLASH_SEGUNDOS:
                QApplication.processEvents()
                time.sleep(0.02)
            self.close()

        return resultado


def repositorio_atualizacao():
    from versao import REPOSITORIO_ATUALIZACAO

    return (obter_valor("repositorio_atualizacao") or REPOSITORIO_ATUALIZACAO or "").strip()


class VerificadorAtualizacao(QThread):
    encontrada = pyqtSignal(object)
    sem_atualizacao = pyqtSignal(str)
    falhou = pyqtSignal(str)

    def __init__(self, repositorio):
        super().__init__()
        self.repositorio = repositorio

    def run(self):
        try:
            ultima = atualizador.buscar_ultima_versao(self.repositorio)
        except atualizador.ErroAtualizacao as erro:
            self.falhou.emit(str(erro))
            return
        except Exception as erro:  # nunca derrubar o app por causa disso
            self.falhou.emit(f"Erro inesperado ao verificar atualizacoes: {erro}")
            return
        if atualizador.versao_tupla(ultima.versao) > atualizador.versao_tupla(VERSAO_SOFTWARE):
            self.encontrada.emit(ultima)
        else:
            self.sem_atualizacao.emit(ultima.versao)


class BaixadorAtualizacao(QThread):
    progresso = pyqtSignal(int, int)
    concluido = pyqtSignal(str)
    falhou = pyqtSignal(str)

    def __init__(self, atualizacao, pasta):
        super().__init__()
        self.atualizacao = atualizacao
        self.pasta = pasta
        self.cancelado = False

    def run(self):
        try:
            caminho = atualizador.baixar_instalador(
                self.atualizacao,
                self.pasta,
                progresso=lambda feito, total: self.progresso.emit(feito, total),
                cancelado=lambda: self.cancelado,
            )
            self.concluido.emit(str(caminho))
        except Exception as erro:
            self.falhou.emit(str(erro))


class Janela(QWidget):
    def __init__(self):
        super().__init__()

        self.arquivos_pdf = []
        self.worker = None
        self._verificador = None
        self._baixador = None

        config = carregar_config()
        self.ultima_pasta_saida = config.get("ultima_pasta_saida", "")

        self.setWindowTitle(f"{NOME_SOFTWARE} {VERSAO_SOFTWARE}")
        self.setWindowIcon(QIcon(str(Path(__file__).parent / "assets" / "app_icon.ico")))
        configurar_janela_com_estado(self, "principal", 860, 560)
        self.setStyleSheet(QSS_DARK)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(15, 15, 15, 15)
        main_layout.setSpacing(10)

        topo_layout = QHBoxLayout()

        self.titulo = QLabel(NOME_SOFTWARE)
        self.titulo.setStyleSheet(
            "font-size: 20px; font-weight: bold; color: #0f172a; margin-bottom: 2px;"
        )
        topo_layout.addWidget(self.titulo, 1)

        self.botao_verificar = QPushButton("Verificar Assinaturas")
        self.botao_verificar.setObjectName("btnSecondary")
        self.botao_verificar.setToolTip(
            "Confere as assinaturas digitais de PDFs: quem assinou, quando, se o "
            "documento foi alterado e se o certificado e confiavel."
        )
        self.botao_verificar.clicked.connect(lambda: self.abrir_verificacao())
        topo_layout.addWidget(self.botao_verificar)

        self.botao_sobre = QPushButton("Sobre")
        self.botao_sobre.setObjectName("btnSecondary")
        self.botao_sobre.setToolTip("Mostra o nome do software, desenvolvedor e versao.")
        self.botao_sobre.clicked.connect(self.mostrar_sobre)
        topo_layout.addWidget(self.botao_sobre)

        self.botao_maximizar = criar_botao_maximizar(self)
        topo_layout.addWidget(self.botao_maximizar)

        main_layout.addLayout(topo_layout)

        grupo_carimbo = QGroupBox("Aparencia da Assinatura")
        layout_carimbo = QGridLayout(grupo_carimbo)
        layout_carimbo.setSpacing(12)
        layout_carimbo.setColumnStretch(1, 1)

        layout_carimbo.addWidget(QLabel("Carimbo:"), 0, 0)
        carimbo_atual = config.get("carimbo_selecionado") or {
            "tipo": "interno",
            "modelo": config.get("modelo_carimbo", 1),
            "caminho": ""
        }
        self.lbl_carimbo_selecionado = QLabel(
            nome_carimbo(carimbo_atual)
        )
        self.lbl_carimbo_selecionado.setToolTip("Carimbo visual que sera aplicado nos PDFs assinados.")
        self.lbl_carimbo_selecionado.setStyleSheet(
            "background-color: #ffffff; border: 1px solid #cbd5e1; "
            "border-radius: 6px; padding: 8px; color: #0f172a;"
        )
        layout_carimbo.addWidget(self.lbl_carimbo_selecionado, 0, 1)

        self.btn_selecionar_carimbo = QPushButton("Selecionar Carimbo")
        self.btn_selecionar_carimbo.setObjectName("btnSecondary")
        self.btn_selecionar_carimbo.setToolTip(
            "Abre a janela para escolher, criar, editar, importar ou exportar modelos de carimbo."
        )
        self.btn_selecionar_carimbo.clicked.connect(self.selecionar_carimbo)
        layout_carimbo.addWidget(self.btn_selecionar_carimbo, 0, 2)

        main_layout.addWidget(grupo_carimbo)

        grupo_dados = QGroupBox("Dados da Assinatura")
        layout_dados = QGridLayout(grupo_dados)
        layout_dados.setSpacing(12)
        layout_dados.setColumnStretch(1, 1)
        layout_dados.setColumnStretch(3, 1)

        layout_dados.addWidget(QLabel("Motivo:"), 0, 0)
        self.txt_motivo = QLineEdit(config.get("motivo_assinatura") or "Assinado digitalmente")
        self.txt_motivo.setToolTip("Motivo gravado na assinatura digital (aparece no leitor de PDF).")
        layout_dados.addWidget(self.txt_motivo, 0, 1)

        layout_dados.addWidget(QLabel("Local:"), 0, 2)
        self.txt_local = QLineEdit(config.get("local_assinatura") or "Brasil")
        self.txt_local.setToolTip("Local gravado na assinatura digital.")
        layout_dados.addWidget(self.txt_local, 0, 3)

        layout_dados.addWidget(QLabel("Padrao:"), 1, 0)
        self.cb_padrao = QComboBox()
        for chave, descricao in politica_icp.PADROES.items():
            self.cb_padrao.addItem(descricao, chave)
        indice_padrao = self.cb_padrao.findData(
            politica_icp.normalizar_padrao(config.get("padrao_assinatura"))
        )
        self.cb_padrao.setCurrentIndex(max(0, indice_padrao))
        self.cb_padrao.setToolTip(
            "ICP-Brasil: inclui a politica de assinatura PAdES AD-RB do ITI "
            "(ou AD-RT, quando ha carimbo do tempo).\n"
            "- Compativel com Adobe Reader: dicionario PDF padrao (ETSI.CAdES.detached).\n"
            "- Dicionario PBAD estrito: segue literalmente o dicionario da politica "
            "(PBAD_PAdES); o Adobe Reader so valida com o plugin do ITI.\n"
            "PAdES simples: sem politica ICP-Brasil."
        )
        layout_dados.addWidget(self.cb_padrao, 1, 1, 1, 3)

        layout_dados.addWidget(QLabel("Carimbo de tempo:"), 2, 0)
        self.txt_tsa = QLineEdit(config.get("url_carimbo_tempo") or "")
        self.txt_tsa.setPlaceholderText("Opcional - endereco do servidor de carimbo do tempo (TSA)")
        self.txt_tsa.setToolTip(
            "Endereco de um servidor de carimbo do tempo (RFC 3161). Quando informado, "
            "a data e hora da assinatura passam a ser atestadas por esse servidor, e nao "
            "pelo relogio deste computador e a politica passa a ser a AD-RT. "
            "Deixe em branco para nao usar."
        )
        layout_dados.addWidget(self.txt_tsa, 2, 1, 1, 3)

        self.chk_ltv = QCheckBox(
            "Incluir dados de validacao de longo prazo (LTV) no PDF assinado"
        )
        self.chk_ltv.setChecked(bool(config.get("ltv_ativo")))
        limite_ltv = int(config.get("ltv_limite_kb") or 300)
        self.chk_ltv.setToolTip(
            "Grava no PDF as listas de revogacao (LCR/OCSP) do momento da assinatura, "
            "para que ela continue verificavel depois que o certificado vencer.\n"
            "A assinatura em si nao muda (continua AD-RB/AD-RT). Precisa de internet.\n"
            f"Se esses dados passarem de {limite_ltv} KB em um arquivo, o PDF fica sem "
            "LTV, para nao ficar pesado (o registro informa)."
        )
        layout_dados.addWidget(self.chk_ltv, 3, 1, 1, 3)

        main_layout.addWidget(grupo_dados)

        grupo_posicionamento = QGroupBox("Posicionamento da Assinatura")
        layout_posicionamento = QGridLayout(grupo_posicionamento)
        layout_posicionamento.setSpacing(12)
        layout_posicionamento.setColumnStretch(1, 1)

        assinatura_cfg = config.get("assinatura", {})

        layout_posicionamento.addWidget(QLabel("Modo:"), 0, 0)
        self.cb_modo_posicao = QComboBox()
        self.cb_modo_posicao.addItems([
            "Manual",
            "Por termo no documento",
        ])
        self.cb_modo_posicao.setToolTip(
            "Define se a assinatura sera posicionada manualmente ou localizada por um termo escrito no PDF."
        )
        self.cb_modo_posicao.setCurrentIndex(
            1 if assinatura_cfg.get("modo") == "termo" else 0
        )
        layout_posicionamento.addWidget(self.cb_modo_posicao, 0, 1)

        layout_posicionamento.addWidget(QLabel("Termo:"), 1, 0)
        self.txt_termo_assinatura = QLineEdit()
        self.txt_termo_assinatura.setText(assinatura_cfg.get("termo", ""))
        self.txt_termo_assinatura.setToolTip(
            "Texto que sera procurado no PDF para determinar onde o carimbo deve ficar."
        )
        layout_posicionamento.addWidget(self.txt_termo_assinatura, 1, 1)

        layout_posicionamento.addWidget(QLabel("Posicao:"), 2, 0)
        self.cb_posicao_termo = QComboBox()
        self.cb_posicao_termo.addItems([
            "Abaixo do termo",
            "Acima do termo",
            "A direita do termo",
            "A esquerda do termo",
            "Centralizado abaixo",
        ])
        self.cb_posicao_termo.setToolTip(
            "Escolhe a posicao do carimbo em relacao ao termo encontrado no documento."
        )
        posicoes = {
            "abaixo": 0,
            "acima": 1,
            "direita": 2,
            "esquerda": 3,
            "centralizado": 4,
        }
        self.cb_posicao_termo.setCurrentIndex(
            posicoes.get(assinatura_cfg.get("posicao_termo", "abaixo"), 0)
        )
        layout_posicionamento.addWidget(self.cb_posicao_termo, 2, 1)

        # Deslocamentos horizontal e vertical lado a lado, em uma linha.
        # Faixa limitada a 3 caracteres (-99 a 999 pontos).
        self.sb_desloc_x = self._criar_spin_deslocamento(
            assinatura_cfg.get("deslocamento_x", 0),
            "Ajusta a posicao horizontal do carimbo (em pontos) depois que o termo e encontrado.",
        )
        self.sb_desloc_y = self._criar_spin_deslocamento(
            assinatura_cfg.get("deslocamento_y", 8),
            "Ajusta a posicao vertical do carimbo (em pontos) depois que o termo e encontrado.",
        )
        self._botoes_deslocamento = []

        linha_deslocamento = QWidget(self)
        layout_linha = QHBoxLayout(linha_deslocamento)
        layout_linha.setContentsMargins(0, 0, 0, 0)
        layout_linha.setSpacing(6)
        layout_linha.addWidget(QLabel("Horizontal:"))
        layout_linha.addWidget(self.criar_controle_deslocamento(self.sb_desloc_x))
        layout_linha.addSpacing(24)
        layout_linha.addWidget(QLabel("Vertical:"))
        layout_linha.addWidget(self.criar_controle_deslocamento(self.sb_desloc_y))
        layout_linha.addStretch(1)
        self.botao_previa_termo = QPushButton("Pre-visualizar")
        self.botao_previa_termo.setObjectName("btnSecondary")
        self.botao_previa_termo.setToolTip(
            "Mostra nos PDFs onde o termo foi encontrado e onde o carimbo vai ficar. "
            "Permite arrastar o carimbo para ajustar o deslocamento."
        )
        self.botao_previa_termo.clicked.connect(self.previsualizar_termo)
        layout_linha.addWidget(self.botao_previa_termo)

        layout_posicionamento.addWidget(QLabel("Deslocamento:"), 3, 0)
        layout_posicionamento.addWidget(linha_deslocamento, 3, 1)

        self.cb_modo_posicao.currentIndexChanged.connect(
            self.atualizar_estado_posicionamento
        )
        main_layout.addWidget(grupo_posicionamento)
        self.atualizar_estado_posicionamento()

        grupo_acoes = QGroupBox("Arquivos e Execucao")
        layout_acoes = QVBoxLayout(grupo_acoes)
        layout_acoes.setSpacing(10)

        layout_botoes = QHBoxLayout()
        layout_botoes.setSpacing(10)
        self.botao_pdf = QPushButton("Selecionar Arquivos")
        self.botao_pdf.setObjectName("btnSecondary")
        self.botao_pdf.setToolTip(
            "Seleciona os PDFs que serao assinados. Tambem e possivel arrastar PDFs ou "
            "pastas para esta janela. No modo manual, abre a janela de posicionamento."
        )
        self.botao_pdf.clicked.connect(self.selecionar_pdfs)
        layout_botoes.addWidget(self.botao_pdf)

        self.botao_assinar = QPushButton("Assinar")
        self.botao_assinar.setToolTip(
            "Inicia a assinatura dos PDFs selecionados usando o certificado escolhido."
        )
        self.botao_assinar.clicked.connect(self.assinar_pdfs)
        layout_botoes.addWidget(self.botao_assinar)

        self.botao_cancelar = QPushButton("Cancelar")
        self.botao_cancelar.setObjectName("btnCancel")
        self.botao_cancelar.setEnabled(False)
        self.botao_cancelar.setToolTip(
            "Cancela o processamento apos finalizar o arquivo que estiver em andamento."
        )
        self.botao_cancelar.clicked.connect(self.cancelar_processamento)
        layout_botoes.addWidget(self.botao_cancelar)

        layout_acoes.addLayout(layout_botoes)

        self.progresso = QProgressBar()
        self.progresso.setValue(0)
        self.progresso.setToolTip("Mostra o andamento da assinatura em lote.")
        layout_acoes.addWidget(self.progresso)

        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setAcceptDrops(False)  # o arraste e tratado pela janela
        self.log.setPlaceholderText(
            "Arraste PDFs ou pastas para esta janela, ou use \"Selecionar Arquivos\"."
        )
        self.log.setToolTip("Mostra mensagens, avisos e resultados do processamento.")
        self.log.setStyleSheet(
            "font-family: Consolas, monospace; font-size: 12px; "
            "background-color: #ffffff; color: #0f172a;"
        )
        layout_acoes.addWidget(self.log)

        main_layout.addWidget(grupo_acoes)

        self.setAcceptDrops(True)

    # ---- Arrastar e soltar -------------------------------------------------

    @staticmethod
    def _pdfs_dos_caminhos(caminhos):
        """Expande pastas (somente o primeiro nivel) e mantem apenas PDFs."""
        pdfs = []
        for caminho in caminhos:
            caminho = Path(caminho)
            if caminho.is_dir():
                pdfs.extend(
                    str(item) for item in sorted(caminho.iterdir())
                    if item.is_file() and item.suffix.lower() == ".pdf"
                )
            elif caminho.is_file() and caminho.suffix.lower() == ".pdf":
                pdfs.append(str(caminho))

        vistos = set()
        return [p for p in pdfs if not (p.lower() in vistos or vistos.add(p.lower()))]

    @staticmethod
    def _caminhos_do_evento(evento):
        dados = evento.mimeData()
        if not dados.hasUrls():
            return []
        return [url.toLocalFile() for url in dados.urls() if url.isLocalFile()]

    def _pode_receber_arquivos(self):
        return not (self.worker and self.worker.isRunning())

    def dragEnterEvent(self, evento):
        caminhos = self._caminhos_do_evento(evento)
        if self._pode_receber_arquivos() and any(
            Path(c).is_dir() or c.lower().endswith(".pdf") for c in caminhos
        ):
            evento.acceptProposedAction()
        else:
            evento.ignore()

    def dragMoveEvent(self, evento):
        self.dragEnterEvent(evento)

    def dropEvent(self, evento):
        if not self._pode_receber_arquivos():
            evento.ignore()
            return

        caminhos = self._caminhos_do_evento(evento)
        evento.acceptProposedAction()
        arquivos = self._pdfs_dos_caminhos(caminhos)

        if not arquivos:
            QTimer.singleShot(0, lambda: QMessageBox.warning(
                self, "Aviso", "Nenhum arquivo PDF foi encontrado nos itens arrastados."
            ))
            return

        # Processa depois que o arraste termina, para nao prender o Explorer
        # enquanto as janelas de confirmacao ou de posicionamento estao abertas.
        QTimer.singleShot(0, lambda: self.carregar_arquivos(arquivos))

    # ------------------------------------------------------------------------

    def selecionar_pdfs(self):
        pasta_inicial = obter_valor("ultima_pasta_entrada") or ""
        arquivos, _ = QFileDialog.getOpenFileNames(
            self,
            "Selecionar PDFs",
            pasta_inicial,
            "PDF (*.pdf)",
        )

        if not arquivos:
            return

        self.carregar_arquivos(arquivos)

    def carregar_arquivos(self, arquivos):
        definir_valor("ultima_pasta_entrada", str(Path(arquivos[0]).parent))

        self.log.clear()
        self.arquivos_pdf = []

        ja_assinados = [arquivo for arquivo in arquivos if pdf_possui_assinaturas(arquivo)]
        ignorados = []

        if ja_assinados:
            mensagem = QMessageBox(self)
            mensagem.setWindowTitle("PDFs ja assinados")
            mensagem.setIcon(QMessageBox.Icon.Question)
            mensagem.setText(
                f"{len(ja_assinados)} dos {len(arquivos)} PDF(s) selecionados ja possuem "
                "assinatura digital."
            )
            mensagem.setInformativeText(
                "Deseja incluir esses PDFs? Uma nova assinatura sera adicionada e as "
                "assinaturas existentes serao preservadas."
            )
            mensagem.setDetailedText("\n".join(Path(item).name for item in ja_assinados))
            botao_incluir = mensagem.addButton("Incluir", QMessageBox.ButtonRole.AcceptRole)
            mensagem.addButton("Ignorar ja assinados", QMessageBox.ButtonRole.RejectRole)
            mensagem.exec()

            if mensagem.clickedButton() != botao_incluir:
                ignorados = ja_assinados

        self.arquivos_pdf = [arquivo for arquivo in arquivos if arquivo not in ignorados]

        if not self.arquivos_pdf:
            QMessageBox.warning(self, "Aviso", "Nenhum PDF valido selecionado.")
            return

        self.log.append("PDFs selecionados para assinatura:\n")
        for arquivo in self.arquivos_pdf:
            marcador = "  (ja assinado - recebera nova assinatura)" if arquivo in ja_assinados else ""
            self.log.append(f" - {arquivo}{marcador}")

        if ignorados:
            self.log.append("\nPDFs ignorados porque ja possuem assinatura digital:\n")
            for arquivo in ignorados:
                self.log.append(f" - {arquivo}")

        if self.cb_modo_posicao.currentIndex() == 0:
            self.abrir_editor_visual()

    # ---- Menu do botao direito / linha de comando --------------------------

    def pode_receber_pedidos(self):
        """Pedidos do menu esperam o lote terminar e as janelas modais fecharem."""
        return self._pode_receber_arquivos() and QApplication.activeModalWidget() is None

    def trazer_para_frente(self):
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

    def receber_pedidos(self, pedidos):
        self.trazer_para_frente()
        verificar = pedidos.get("verificar") or []
        assinar = pedidos.get("assinar") or []
        if verificar:
            self.abrir_verificacao(verificar)
        if assinar:
            arquivos = self._pdfs_dos_caminhos(assinar)
            if arquivos:
                QTimer.singleShot(0, lambda: self.carregar_arquivos(arquivos))
            else:
                QMessageBox.warning(self, "Aviso", "Nenhum arquivo PDF foi encontrado nos itens enviados.")

    def abrir_verificacao(self, arquivos=None):
        dialogo = getattr(self, "_dialogo_verificacao", None)
        if dialogo is None or not dialogo.isVisible():
            dialogo = VerificarAssinaturasDialog(arquivos, self)
            dialogo.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            dialogo.destroyed.connect(lambda *_: setattr(self, "_dialogo_verificacao", None))
            self._dialogo_verificacao = dialogo
            dialogo.show()
        elif arquivos:
            dialogo.adicionar(arquivos)
        dialogo.raise_()
        dialogo.activateWindow()

    def previsualizar_termo(self):
        termo = self.txt_termo_assinatura.text().strip()
        if not termo:
            QMessageBox.warning(self, "Aviso", "Informe o termo que determina o local da assinatura.")
            return

        arquivos = list(self.arquivos_pdf)
        if not arquivos:
            arquivos, _ = QFileDialog.getOpenFileNames(
                self, "Escolha um ou mais PDFs para a pre-visualizacao",
                obter_valor("ultima_pasta_entrada") or "", "PDF (*.pdf)",
            )
            if not arquivos:
                return

        self.salvar_configuracao_posicionamento()
        configuracao = dict(obter_valor("assinatura") or {})
        dialogo = PreviaTermoDialog(arquivos, configuracao, self)
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return

        desloc_x, desloc_y, largura, altura = dialogo.resultado()
        self.sb_desloc_x.setValue(desloc_x)
        self.sb_desloc_y.setValue(desloc_y)
        definir_valor("assinatura", {
            **(obter_valor("assinatura") or {}),
            "largura": largura,
            "altura": altura,
        })
        self.salvar_configuracao_posicionamento()
        self.log.append(
            f"\nPosicao por termo ajustada: deslocamento horizontal {desloc_x}, "
            f"vertical {desloc_y}; tamanho {largura} x {altura} pontos."
        )

    def avisar_validade_ultimo_certificado(self):
        """Ao abrir: avisa no registro se o ultimo certificado usado vence logo."""
        ultimo = obter_valor("ultimo_certificado") or ""
        if not ultimo or sys.platform != "win32":
            return
        try:
            certificados = listar_certificados_windows()
        except Exception:
            return
        for cert in certificados:
            if cert.get("thumbprint") != ultimo:
                continue
            dias = _dias_restantes(cert)
            if dias is None or dias > DIAS_AVISO_VENCIMENTO:
                return
            if dias < 0:
                texto = f"o certificado usado por ultimo ({cert.get('label')}) venceu em {cert.get('not_after')}."
            else:
                quando = "hoje" if dias == 0 else f"em {dias} dia(s)"
                texto = (
                    f"o certificado usado por ultimo ({cert.get('label')}) vence {quando} "
                    f"({cert.get('not_after')}). Providencie a renovacao."
                )
            self.log.append(f"Atencao: {texto}")
            return

    def mostrar_sobre(self):
        mensagem = QMessageBox(self)
        mensagem.setWindowTitle("Sobre")
        mensagem.setText(NOME_SOFTWARE)
        repositorio = repositorio_atualizacao()
        mensagem.setInformativeText(
            f"Desenvolvedor: {DESENVOLVEDOR}\n"
            f"Versao: {VERSAO_SOFTWARE}"
            + ("" if repositorio else "\n\nAtualizacao automatica nao configurada.")
        )
        botao_verificar = None
        if repositorio:
            botao_verificar = mensagem.addButton(
                "Verificar atualizacoes", QMessageBox.ButtonRole.ActionRole
            )
        mensagem.addButton("Fechar", QMessageBox.ButtonRole.AcceptRole)
        mensagem.exec()

        if botao_verificar is not None and mensagem.clickedButton() == botao_verificar:
            self.verificar_atualizacoes(manual=True)

    # ---- Atualizacao -----------------------------------------------------

    def verificar_atualizacoes(self, manual=False):
        repositorio = repositorio_atualizacao()
        if not repositorio or (self._verificador and self._verificador.isRunning()):
            return
        if not manual and not obter_valor("verificar_atualizacoes", True):
            return

        self._verificador = VerificadorAtualizacao(repositorio)
        self._verificador.encontrada.connect(
            lambda atualizacao: self.oferecer_atualizacao(atualizacao, manual)
        )
        if manual:
            self.setCursor(Qt.CursorShape.BusyCursor)
            self._verificador.finished.connect(self.unsetCursor)
            self._verificador.sem_atualizacao.connect(
                lambda versao: QMessageBox.information(
                    self, "Atualizacoes",
                    f"Voce ja esta usando a versao mais recente ({VERSAO_SOFTWARE}).",
                )
            )
            self._verificador.falhou.connect(
                lambda erro: QMessageBox.warning(self, "Atualizacoes", erro)
            )
        self._verificador.start()

    def oferecer_atualizacao(self, atualizacao, manual=False):
        if not manual and obter_valor("versao_ignorada", "") == atualizacao.versao:
            return

        mensagem = QMessageBox(self)
        mensagem.setWindowTitle("Atualizacao disponivel")
        mensagem.setIcon(QMessageBox.Icon.Information)
        mensagem.setText(f"A versao {atualizacao.versao} do {NOME_SOFTWARE} esta disponivel.")
        mensagem.setInformativeText(
            f"Versao instalada: {VERSAO_SOFTWARE}\n\n"
            "Ao atualizar, o programa sera fechado, a nova versao sera instalada "
            "e o programa sera aberto novamente. Suas configuracoes e carimbos "
            "sao mantidos."
        )
        if atualizacao.notas:
            mensagem.setDetailedText(atualizacao.notas)
        botao_atualizar = mensagem.addButton("Atualizar agora", QMessageBox.ButtonRole.AcceptRole)
        mensagem.addButton("Lembrar depois", QMessageBox.ButtonRole.RejectRole)
        botao_ignorar = mensagem.addButton("Ignorar esta versao", QMessageBox.ButtonRole.DestructiveRole)
        mensagem.setDefaultButton(botao_atualizar)
        mensagem.exec()

        clicado = mensagem.clickedButton()
        if clicado == botao_ignorar:
            definir_valor("versao_ignorada", atualizacao.versao)
        elif clicado == botao_atualizar:
            self.baixar_atualizacao(atualizacao)

    def baixar_atualizacao(self, atualizacao):
        if self.worker and self.worker.isRunning():
            QMessageBox.information(
                self, "Atualizacao",
                "Ha PDFs sendo assinados. Atualize quando o lote terminar.",
            )
            return

        import tempfile

        pasta = Path(tempfile.gettempdir()) / "AssinadorPDF_atualizacao"
        progresso = QProgressDialog(
            f"Baixando a versao {atualizacao.versao}...", "Cancelar", 0, 100, self
        )
        progresso.setWindowTitle("Atualizacao")
        progresso.setWindowModality(Qt.WindowModality.WindowModal)
        progresso.setMinimumDuration(0)
        progresso.setValue(0)

        self._baixador = BaixadorAtualizacao(atualizacao, pasta)

        def ao_progredir(feito, total):
            if total:
                progresso.setValue(min(99, int(feito * 100 / total)))

        def ao_concluir(caminho):
            progresso.setValue(100)
            progresso.close()
            self.instalar_atualizacao(caminho)

        def ao_falhar(erro):
            progresso.close()
            if not self._baixador.cancelado:
                QMessageBox.warning(self, "Atualizacao", erro)

        self._baixador.progresso.connect(ao_progredir)
        self._baixador.concluido.connect(ao_concluir)
        self._baixador.falhou.connect(ao_falhar)
        progresso.canceled.connect(lambda: setattr(self._baixador, "cancelado", True))
        self._baixador.start()

    def instalar_atualizacao(self, caminho):
        try:
            # No executavel (PyInstaller "onefile") quem mantem o .exe aberto e o
            # processo pai (o carregador); e ele que o instalador deve esperar.
            pid = os.getppid() if getattr(sys, "frozen", False) else os.getpid()
            atualizador.iniciar_instalador(caminho, pid)
        except OSError as erro:
            QMessageBox.warning(
                self, "Atualizacao", f"Nao foi possivel iniciar o instalador: {erro}"
            )
            return
        # O instalador espera este processo terminar para substituir o programa.
        self.close()
        QApplication.quit()

    def selecionar_carimbo(self):
        dialogo = SelecionarCarimboDialog(self)

        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return

        self.lbl_carimbo_selecionado.setText(
            nome_carimbo(dialogo.carimbo_selecionado)
        )
        self.log.append(f"\nCarimbo selecionado: {nome_carimbo(dialogo.carimbo_selecionado)}")

    def abrir_editor_visual(self):
        if not self.arquivos_pdf:
            QMessageBox.warning(self, "Aviso", "Selecione ao menos um PDF primeiro.")
            return

        dialogo = EditorAssinaturaDialog(self.arquivos_pdf[0], self)
        if dialogo.exec() == QMessageBox.DialogCode.Accepted:
            definir_valor("assinatura", {
                **(obter_valor("assinatura") or {}),
                "modo": "manual",
            })
            self.cb_modo_posicao.setCurrentIndex(0)
            self.log.append("\nPosicao da assinatura atualizada nas configuracoes.")

    @staticmethod
    def _criar_spin_deslocamento(valor, dica):
        spinbox = QSpinBox()
        spinbox.setRange(-99, 999)
        spinbox.setValue(max(-99, min(999, int(valor or 0))))
        spinbox.setToolTip(dica)
        spinbox.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # Com folha de estilo (QSS), um QSpinBox com NoButtons fica com o campo
        # de texto interno com 1px de largura: o valor existe, mas nao aparece.
        # Por isso as setas continuam existindo, mas com largura zero (os
        # botoes - e + ao lado fazem esse papel).
        spinbox.setStyleSheet(
            "QSpinBox { padding: 2px 4px; }"
            "QSpinBox::up-button, QSpinBox::down-button { width: 0px; border: none; }"
        )
        largura = spinbox.fontMetrics().horizontalAdvance("-999") + 24
        spinbox.setFixedSize(largura, 34)
        return spinbox

    def criar_controle_deslocamento(self, spinbox):
        container = QWidget(self)
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        btn_menos = QToolButton(container)
        btn_menos.setText("-")
        btn_menos.setToolTip("Diminui este valor.")
        btn_menos.setFixedSize(34, 34)
        btn_menos.setAutoRepeat(True)
        btn_menos.clicked.connect(spinbox.stepDown)

        btn_mais = QToolButton(container)
        btn_mais.setText("+")
        btn_mais.setToolTip("Aumenta este valor.")
        btn_mais.setFixedSize(34, 34)
        btn_mais.setAutoRepeat(True)
        btn_mais.clicked.connect(spinbox.stepUp)

        layout.addWidget(btn_menos)
        layout.addWidget(spinbox)
        layout.addWidget(btn_mais)

        self._botoes_deslocamento.extend([btn_menos, btn_mais])
        return container

    def atualizar_estado_posicionamento(self):
        usar_termo = self.cb_modo_posicao.currentIndex() == 1
        self.txt_termo_assinatura.setEnabled(usar_termo)
        self.cb_posicao_termo.setEnabled(usar_termo)
        self.sb_desloc_x.setEnabled(usar_termo)
        self.sb_desloc_y.setEnabled(usar_termo)
        for botao in self._botoes_deslocamento:
            botao.setEnabled(usar_termo)
        self.botao_previa_termo.setEnabled(usar_termo)

    def salvar_configuracao_posicionamento(self):
        assinatura = obter_valor("assinatura") or {}
        posicoes = [
            "abaixo",
            "acima",
            "direita",
            "esquerda",
            "centralizado",
        ]
        assinatura.update({
            "modo": "termo" if self.cb_modo_posicao.currentIndex() == 1 else "manual",
            "termo": self.txt_termo_assinatura.text().strip(),
            "posicao_termo": posicoes[self.cb_posicao_termo.currentIndex()],
            "deslocamento_x": self.sb_desloc_x.value(),
            "deslocamento_y": self.sb_desloc_y.value(),
        })
        definir_valor("assinatura", assinatura)

    def salvar_dados_assinatura(self):
        definir_valor("motivo_assinatura", self.txt_motivo.text().strip() or "Assinado digitalmente")
        definir_valor("local_assinatura", self.txt_local.text().strip() or "Brasil")
        definir_valor("url_carimbo_tempo", self.txt_tsa.text().strip())
        definir_valor("padrao_assinatura", self.cb_padrao.currentData())
        definir_valor("ltv_ativo", self.chk_ltv.isChecked())

    def validar_termo_antes_do_lote(self):
        if self.cb_modo_posicao.currentIndex() != 1:
            return True

        termo = self.txt_termo_assinatura.text().strip()
        encontrados = []
        nao_encontrados = []
        com_erro = []

        self.log.append("\nValidando termo nos PDFs selecionados...")

        progresso = QProgressDialog(
            "Procurando o termo nos PDFs...", "Cancelar", 0, len(self.arquivos_pdf), self
        )
        progresso.setWindowTitle("Validacao de termo")
        progresso.setWindowModality(Qt.WindowModality.WindowModal)
        progresso.setMinimumDuration(400)

        for indice, arquivo in enumerate(self.arquivos_pdf):
            progresso.setValue(indice)
            QApplication.processEvents()
            if progresso.wasCanceled():
                self.log.append("Validacao cancelada pelo usuario.")
                return False

            try:
                achou = False
                with fitz.open(arquivo) as doc:
                    for pagina in doc:
                        if pagina.search_for(termo):
                            achou = True
                            break

                if achou:
                    encontrados.append(arquivo)
                else:
                    nao_encontrados.append(arquivo)
            except Exception as erro:
                com_erro.append((arquivo, str(erro)))

        progresso.setValue(len(self.arquivos_pdf))

        self.log.append(
            "Validacao concluida: "
            f"{len(encontrados)} encontrado(s), "
            f"{len(nao_encontrados)} nao encontrado(s), "
            f"{len(com_erro)} com erro."
        )

        if not nao_encontrados and not com_erro:
            return True

        detalhes = []
        if nao_encontrados:
            detalhes.append("Termo nao encontrado:")
            detalhes.extend(f"- {Path(item).name}" for item in nao_encontrados[:20])
            if len(nao_encontrados) > 20:
                detalhes.append(f"- ... mais {len(nao_encontrados) - 20} arquivo(s)")

        if com_erro:
            if detalhes:
                detalhes.append("")
            detalhes.append("Arquivos com erro na validacao:")
            detalhes.extend(f"- {Path(item[0]).name}: {item[1]}" for item in com_erro[:10])
            if len(com_erro) > 10:
                detalhes.append(f"- ... mais {len(com_erro) - 10} arquivo(s)")

        mensagem = QMessageBox(self)
        mensagem.setWindowTitle("Validacao de termo")
        mensagem.setIcon(QMessageBox.Icon.Warning)
        mensagem.setText("Alguns PDFs nao passaram na validacao do termo.")
        mensagem.setInformativeText(
            "Se continuar, os PDFs sem o termo informado tendem a falhar durante a assinatura."
        )
        mensagem.setDetailedText("\n".join(detalhes))
        botao_continuar = mensagem.addButton(
            "Continuar mesmo assim",
            QMessageBox.ButtonRole.AcceptRole,
        )
        mensagem.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        mensagem.exec()

        return mensagem.clickedButton() == botao_continuar

    def selecionar_certificado_windows(self):
        self.log.append("\nCarregando certificados do Windows...")

        try:
            certificados = listar_certificados_windows()
        except Exception:
            self.log.append("ERRO AO CARREGAR CERTIFICADOS DO WINDOWS\n")
            self.log.append(traceback.format_exc())
            QMessageBox.critical(self, "Erro", "Erro ao ler certificados do Windows.")
            return None

        if not certificados:
            QMessageBox.information(
                self,
                "Informacao",
                "Nenhum certificado foi encontrado no repositorio Pessoal do Windows.",
            )
            return None

        dialogo = SelecionarCertificadoDialog(
            certificados,
            obter_valor("ultimo_certificado") or "",
            self,
        )

        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return None

        return dialogo.certificado_selecionado

    def confirmar_carimbo_tempo(self):
        """
        O verificador do ITI reprova assinaturas ICP-Brasil (AD-RT) cujo
        carimbo do tempo nao venha de uma ACT credenciada na ICP-Brasil.
        Avisa antes do lote. Retorna False se o usuario cancelar.
        """
        url = self.txt_tsa.text().strip()
        if not url or not politica_icp.usa_politica(self.cb_padrao.currentData()):
            return True

        mensagem = QMessageBox(self)
        mensagem.setWindowTitle("Carimbo do tempo")
        mensagem.setIcon(QMessageBox.Icon.Warning)
        mensagem.setText("O campo \"Carimbo de tempo\" esta preenchido.")
        mensagem.setInformativeText(
            f"Servidor: {url}\n\n"
            "Com carimbo do tempo, a assinatura segue a politica ICP-Brasil AD-RT. "
            "O verificador do ITI (validar.iti.gov.br) so aprova essa assinatura se o "
            "carimbo vier de uma Autoridade de Carimbo do Tempo credenciada na "
            "ICP-Brasil. Servidores como DigiCert ou Sectigo fazem a assinatura ser "
            "REPROVADA no ITI.\n\n"
            "Sem carimbo do tempo, a assinatura segue a politica AD-RB e e aprovada."
        )
        botao_sem = mensagem.addButton(
            "Assinar sem carimbo do tempo", QMessageBox.ButtonRole.AcceptRole
        )
        botao_com = mensagem.addButton(
            "Manter o carimbo do tempo", QMessageBox.ButtonRole.DestructiveRole
        )
        mensagem.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        mensagem.setDefaultButton(botao_sem)
        mensagem.exec()

        clicado = mensagem.clickedButton()
        if clicado == botao_sem:
            self.txt_tsa.clear()
            definir_valor("url_carimbo_tempo", "")
            self.log.append("\nCarimbo do tempo removido: a assinatura seguira a politica AD-RB.")
            return True
        if clicado == botao_com:
            self.log.append(f"\nCarimbo do tempo mantido ({url}): politica AD-RT.")
            return True
        return False

    def assinar_pdfs(self):
        if not self.arquivos_pdf:
            QMessageBox.warning(self, "Aviso", "Nenhum PDF selecionado.")
            return

        if not self.confirmar_carimbo_tempo():
            self.log.append("\nAssinatura cancelada.")
            return

        self.salvar_dados_assinatura()
        self.salvar_configuracao_posicionamento()

        if self.cb_modo_posicao.currentIndex() == 1 and not self.txt_termo_assinatura.text().strip():
            QMessageBox.warning(self, "Aviso", "Informe o termo que determina o local da assinatura.")
            return

        if not self.validar_termo_antes_do_lote():
            self.log.append("\nAssinatura cancelada apos validacao do termo.")
            return

        # Por padrao, salva na mesma pasta dos arquivos originais.
        pasta_inicial = str(Path(self.arquivos_pdf[0]).parent)
        pasta_saida = QFileDialog.getExistingDirectory(
            self,
            "Selecionar pasta de destino",
            pasta_inicial,
        )
        if not pasta_saida:
            return

        self.ultima_pasta_saida = pasta_saida
        definir_valor("ultima_pasta_saida", pasta_saida)

        cert_id = self.selecionar_certificado_windows()
        if not cert_id:
            return

        definir_valor("ultimo_certificado", cert_id)

        self.bloquear_controles()
        self.progresso.setValue(0)

        self.worker = AssinaturaWorker(
            arquivos_pdf=self.arquivos_pdf,
            pasta_saida=pasta_saida,
            cert_thumbprint=cert_id,
        )

        self.worker.log.connect(self.adicionar_log)
        self.worker.progresso.connect(self.atualizar_progresso)
        self.worker.concluido.connect(self.processamento_concluido)
        self.worker.erro.connect(self.processamento_erro)
        self.worker.start()

    def adicionar_log(self, mensagem):
        self.log.append(mensagem)

    def atualizar_progresso(self, atual, total):
        self.progresso.setMaximum(total)
        self.progresso.setValue(atual)

    def processamento_concluido(self, resultados, info=None):
        self.desbloquear_controles()

        sucessos = sum(1 for r in resultados if r.get("status") == "SUCESSO")
        erros = sum(1 for r in resultados if r.get("status") == "ERRO")

        mensagem = QMessageBox(self)
        mensagem.setWindowTitle("Concluido")
        mensagem.setIcon(
            QMessageBox.Icon.Warning if erros else QMessageBox.Icon.Information
        )
        mensagem.setText("O processamento em lote foi finalizado.")
        mensagem.setInformativeText(
            f"Assinados: {sucessos}   Com erro: {erros}\n\nDeseja abrir a pasta de destino?"
        )
        chk_relatorio = QCheckBox("Salvar o relatorio do lote (PDF) na pasta de destino")
        chk_relatorio.setChecked(bool(obter_valor("salvar_relatorio", True)))
        mensagem.setCheckBox(chk_relatorio)
        botao_abrir = mensagem.addButton("Abrir Pasta", QMessageBox.ButtonRole.AcceptRole)
        botao_relatorio = mensagem.addButton("Abrir Relatorio", QMessageBox.ButtonRole.ActionRole)
        mensagem.addButton("Fechar", QMessageBox.ButtonRole.RejectRole)
        mensagem.exec()

        clicado = mensagem.clickedButton()
        definir_valor("salvar_relatorio", chk_relatorio.isChecked())
        arquivo_relatorio = None
        if chk_relatorio.isChecked() or clicado == botao_relatorio:
            try:
                arquivo_relatorio = gerar_relatorio(
                    self.ultima_pasta_saida,
                    resultados,
                    info,
                )
                self.log.append(
                    f"\nRelatorio do lote gerado:\n{arquivo_relatorio}\n"
                )
            except Exception as erro:
                QMessageBox.warning(
                    self,
                    "Relatorio do lote",
                    f"Nao foi possivel salvar o relatorio do lote.\n{erro}",
                )

        alvo = None
        if clicado == botao_abrir:
            alvo = self.ultima_pasta_saida
        elif clicado == botao_relatorio and arquivo_relatorio:
            alvo = arquivo_relatorio
        if alvo:
            try:
                os.startfile(alvo)
            except Exception:
                pass

        # Arquivos que chegaram pelo menu durante o lote ficam na fila e
        # sao abertos agora (o receptor confere a fila periodicamente).

    def processamento_erro(self, erro):
        self.desbloquear_controles()
        self.log.append("\nERRO GERAL DE EXECUCAO:\n")
        self.log.append(erro)
        QMessageBox.critical(self, "Erro Geral", erro)

    def cancelar_processamento(self):
        if not self.worker:
            return

        mensagem = QMessageBox(self)
        mensagem.setWindowTitle("Cancelar Processamento")
        mensagem.setText("O processamento sera interrompido apos concluir o arquivo atual.")
        mensagem.setInformativeText("Deseja continuar?")
        botao_sim = mensagem.addButton("Sim", QMessageBox.ButtonRole.AcceptRole)
        mensagem.addButton("Nao", QMessageBox.ButtonRole.RejectRole)
        mensagem.exec()

        if mensagem.clickedButton() == botao_sim:
            self.worker.cancelar()
            self.botao_cancelar.setEnabled(False)
            self.log.append("\nSolicitacao de cancelamento enviada. Aguardando conclusao do item atual...")

    def bloquear_controles(self):
        self.btn_selecionar_carimbo.setEnabled(False)
        self.botao_pdf.setEnabled(False)
        self.botao_assinar.setEnabled(False)
        self.botao_cancelar.setEnabled(True)
        self._definir_campos_editaveis(False)

    def desbloquear_controles(self):
        self.btn_selecionar_carimbo.setEnabled(True)
        self.botao_pdf.setEnabled(True)
        self.botao_assinar.setEnabled(True)
        self.botao_cancelar.setEnabled(False)
        self._definir_campos_editaveis(True)
        self.atualizar_estado_posicionamento()

    def _definir_campos_editaveis(self, ativo):
        for campo in (
            self.txt_motivo,
            self.txt_local,
            self.txt_tsa,
            self.cb_padrao,
            self.cb_modo_posicao,
            self.txt_termo_assinatura,
            self.cb_posicao_termo,
            self.sb_desloc_x,
            self.sb_desloc_y,
            self.chk_ltv,
            self.botao_previa_termo,
            *self._botoes_deslocamento,
        ):
            campo.setEnabled(ativo)

    def changeEvent(self, evento):
        super().changeEvent(evento)
        atualizar_texto_botao(self)

    def closeEvent(self, evento):
        if self.worker and self.worker.isRunning():
            mensagem = QMessageBox(self)
            mensagem.setWindowTitle("Assinatura em andamento")
            mensagem.setIcon(QMessageBox.Icon.Warning)
            mensagem.setText("Ainda ha PDFs sendo assinados.")
            mensagem.setInformativeText(
                "Deseja interromper e sair? O arquivo que esta sendo assinado agora "
                "sera concluido antes de fechar."
            )
            botao_sair = mensagem.addButton("Interromper e sair", QMessageBox.ButtonRole.AcceptRole)
            mensagem.addButton("Continuar assinando", QMessageBox.ButtonRole.RejectRole)
            mensagem.exec()

            if mensagem.clickedButton() != botao_sair:
                evento.ignore()
                return

            self.worker.cancelar()
            for sinal in (self.worker.concluido, self.worker.erro):
                try:
                    sinal.disconnect()
                except TypeError:
                    pass
            self.setEnabled(False)
            self.setWindowTitle(f"{NOME_SOFTWARE} - finalizando...")
            while not self.worker.wait(100):
                QApplication.processEvents()

        salvar_estado_janela(self)
        super().closeEvent(evento)


def main():
    app = QApplication(sys.argv)
    splash = SplashDialog()
    janela = splash.executar(Janela)
    janela.show()

    # Arquivos recebidos pelo menu do botao direito (fila) ou pela linha de
    # comando ("Abrir com", arrastar sobre o atalho).
    receptor = ReceptorPedidos(pode_receber=janela.pode_receber_pedidos, parent=janela)
    receptor.pedidos.connect(janela.receber_pedidos)
    acao, caminhos = fila_arquivos.interpretar_argumentos(sys.argv[1:])
    if caminhos:
        QTimer.singleShot(300, lambda: janela.receber_pedidos({acao: caminhos}))

    QTimer.singleShot(1500, janela.avisar_validade_ultimo_certificado)
    # Verifica atualizacoes em segundo plano, sem atrasar a abertura.
    QTimer.singleShot(3000, janela.verificar_atualizacoes)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
