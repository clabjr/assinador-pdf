"""Janela "Verificar Assinaturas": confere as assinaturas de um ou mais PDFs."""

from __future__ import annotations

import html
from pathlib import Path

from PyQt6.QtCore import QThread, Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
)

import verificador
from animacoes import SobreposicaoSoltar
from config_manager import definir_valor, obter_valor
from window_state import (
    atualizar_texto_botao,
    configurar_janela_com_estado,
    criar_botao_maximizar,
    salvar_estado_janela,
)

CORES = {
    verificador.VALIDA: ("#15803d", "#dcfce7", "Valida"),
    verificador.ATENCAO: ("#b45309", "#fef3c7", "Atencao"),
    verificador.INVALIDA: ("#b91c1c", "#fee2e2", "Invalida"),
}
SIMBOLOS = {verificador.VALIDA: "✔", verificador.ATENCAO: "!", verificador.INVALIDA: "✖"}


class VerificacaoThread(QThread):
    resultado = pyqtSignal(object)

    def __init__(self, arquivos, online):
        super().__init__()
        self.arquivos = list(arquivos)
        self.online = online
        self.cancelado = False

    def run(self):
        try:
            contexto = verificador.contexto_validacao(online=self.online)
        except Exception:
            contexto = None
        for arquivo in self.arquivos:
            if self.cancelado:
                return
            try:
                self.resultado.emit(verificador.verificar_pdf(arquivo, contexto))
            except Exception as erro:  # nunca derrubar a janela
                self.resultado.emit(verificador.ResultadoArquivo(caminho=arquivo, erro=str(erro)))


def _linha(rotulo, valor):
    return (
        f"<tr><td style='color:#475569; padding:2px 10px 2px 0; white-space:nowrap'>"
        f"{html.escape(rotulo)}</td><td style='padding:2px 0'>{valor}</td></tr>"
    )


def _sim_nao(condicao, sim, nao, cor_nao="#b91c1c"):
    if condicao:
        return f"<span style='color:#15803d'>{html.escape(sim)}</span>"
    return f"<span style='color:{cor_nao}'>{html.escape(nao)}</span>"


def html_resultado(resultado):
    nome = html.escape(Path(resultado.caminho).name)
    partes = [f"<h3 style='margin:0 0 6px 0'>{nome}</h3>"]
    if resultado.erro:
        partes.append(f"<p style='color:#b91c1c'>{html.escape(resultado.erro)}</p>")
        return "".join(partes)
    if not resultado.assinaturas:
        partes.append("<p style='color:#b45309'>Este PDF nao tem assinatura digital.</p>")
        return "".join(partes)

    partes.append(
        f"<p style='color:#475569; margin:0 0 8px 0'>{len(resultado.assinaturas)} "
        f"assinatura(s). Dados de validacao de longo prazo (LTV): "
        f"{'sim' if resultado.ltv else 'nao'}.</p>"
    )
    for indice, a in enumerate(resultado.assinaturas, start=1):
        cor, fundo, _ = CORES[a.situacao]
        partes.append(
            f"<div style='background:{fundo}; border-left:4px solid {cor}; "
            f"padding:6px 8px; margin:8px 0 4px 0'>"
            f"<b style='color:{cor}'>{indice}. {html.escape(a.resumo)}</b></div>"
        )
        linhas = [
            _linha("Assinante", html.escape(a.assinante or "(sem nome)")),
            _linha("CPF/CNPJ", html.escape(a.documento or "-")),
            _linha("Emitido por", html.escape(a.emissor or "-")),
            _linha("Validade do certificado", html.escape(a.validade_certificado or "-")),
            _linha(
                "Data da assinatura",
                html.escape(a.data_assinatura or "-")
                + (" (carimbo do tempo)" if a.carimbo_tempo else " (relogio do computador do assinante)"),
            ),
            _linha("Politica", html.escape(a.politica or "Sem politica de assinatura")),
            _linha("Integridade", _sim_nao(
                a.integra, "Documento integro desde esta assinatura",
                "Documento alterado ou assinatura corrompida",
            )),
            _linha("Confianca", _sim_nao(
                a.confiavel, "Certificado de autoridade confiavel",
                "Autoridade nao reconhecida neste computador", cor_nao="#b45309",
            )),
        ]
        if a.revogado:
            linhas.append(_linha("Revogacao", "<span style='color:#b91c1c'>Certificado revogado</span>"))
        if a.motivo:
            linhas.append(_linha("Motivo", html.escape(a.motivo)))
        if a.local:
            linhas.append(_linha("Local", html.escape(a.local)))
        for observacao in a.observacoes:
            linhas.append(_linha("Observacao", html.escape(observacao)))
        partes.append(f"<table>{''.join(linhas)}</table>")
    return "".join(partes)


class VerificarAssinaturasDialog(QDialog):
    def __init__(self, arquivos=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Verificar Assinaturas")
        configurar_janela_com_estado(self, "verificacao", 900, 560)
        self.setAcceptDrops(True)
        self.resultados = {}
        self._threads = []

        if parent is not None and parent.styleSheet():
            self.setStyleSheet(parent.styleSheet())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)

        topo = QHBoxLayout()
        explicacao = QLabel(
            "Arraste PDFs para esta janela ou clique em \"Adicionar PDFs\"."
        )
        topo.addWidget(explicacao, 1)
        self.chk_online = QCheckBox("Consultar revogacao on-line (LCR/OCSP)")
        self.chk_online.setChecked(bool(obter_valor("verificacao_online", True)))
        self.chk_online.setToolTip(
            "Consulta na internet se os certificados foram revogados e baixa "
            "certificados intermediarios que faltarem. Sem conexao, a verificacao "
            "continua sem essa consulta."
        )
        self.chk_online.toggled.connect(lambda ativo: definir_valor("verificacao_online", ativo))
        topo.addWidget(self.chk_online)
        btn_adicionar = QPushButton("Adicionar PDFs")
        btn_adicionar.clicked.connect(self.adicionar_pdfs)
        topo.addWidget(btn_adicionar)
        btn_limpar = QPushButton("Limpar")
        btn_limpar.setObjectName("btnSecondary")
        btn_limpar.clicked.connect(self.limpar)
        topo.addWidget(btn_limpar)
        layout.addLayout(topo)

        divisor = QSplitter(Qt.Orientation.Horizontal, self)
        self.lista = QListWidget(divisor)
        self.lista.setMinimumWidth(220)
        self.lista.currentItemChanged.connect(self._mostrar_atual)
        self.detalhes = QTextBrowser(divisor)
        self.detalhes.setOpenExternalLinks(False)
        self.detalhes.setStyleSheet("background-color: #ffffff;")
        divisor.setStretchFactor(0, 1)
        divisor.setStretchFactor(1, 2)
        layout.addWidget(divisor, 1)

        rodape = QHBoxLayout()
        self.lbl_status = QLabel("")
        rodape.addWidget(self.lbl_status, 1)
        self.btn_maximizar = criar_botao_maximizar(self)
        rodape.addWidget(self.btn_maximizar)
        btn_fechar = QPushButton("Fechar")
        btn_fechar.setObjectName("btnCancel")
        btn_fechar.clicked.connect(self.close)
        rodape.addWidget(btn_fechar)
        layout.addLayout(rodape)

        if arquivos:
            self.adicionar(arquivos)

    # ---- Arquivos ----------------------------------------------------------

    @staticmethod
    def _pdfs(caminhos):
        pdfs = []
        for caminho in caminhos:
            caminho = Path(caminho)
            if caminho.is_dir():
                pdfs.extend(
                    str(item) for item in sorted(caminho.iterdir())
                    if item.is_file() and item.suffix.lower() == ".pdf"
                )
            elif caminho.suffix.lower() == ".pdf":
                pdfs.append(str(caminho))
        return pdfs

    def adicionar_pdfs(self):
        arquivos, _ = QFileDialog.getOpenFileNames(
            self, "Selecionar PDFs para verificar",
            obter_valor("ultima_pasta_saida") or obter_valor("ultima_pasta_entrada") or "",
            "PDF (*.pdf)",
        )
        if arquivos:
            self.adicionar(arquivos)

    def adicionar(self, caminhos):
        novos = [p for p in self._pdfs(caminhos) if p not in self.resultados]
        if not novos:
            return
        for caminho in novos:
            self.resultados[caminho] = None
            item = QListWidgetItem(f"...  {Path(caminho).name}")
            item.setData(Qt.ItemDataRole.UserRole, caminho)
            item.setToolTip(caminho)
            self.lista.addItem(item)
        if self.lista.currentRow() < 0:
            self.lista.setCurrentRow(0)
        self._atualizar_status()

        thread = VerificacaoThread(novos, self.chk_online.isChecked())
        thread.resultado.connect(self._receber)
        thread.finished.connect(self._atualizar_status)
        self._threads.append(thread)
        thread.start()

    def limpar(self):
        for thread in self._threads:
            thread.cancelado = True
        self.resultados.clear()
        self.lista.clear()
        self.detalhes.clear()
        self._atualizar_status()

    def _item(self, caminho):
        for linha in range(self.lista.count()):
            item = self.lista.item(linha)
            if item.data(Qt.ItemDataRole.UserRole) == caminho:
                return item
        return None

    def _receber(self, resultado):
        if resultado.caminho not in self.resultados:
            return  # lista limpa enquanto verificava
        self.resultados[resultado.caminho] = resultado
        item = self._item(resultado.caminho)
        if item is not None:
            cor, _fundo, _rotulo = CORES[resultado.situacao]
            item.setText(f"{SIMBOLOS[resultado.situacao]}  {Path(resultado.caminho).name}")
            item.setForeground(QColor(cor))
            if item is self.lista.currentItem():
                self._mostrar_atual(item)
        self._atualizar_status()

    def _mostrar_atual(self, item, *_):
        if item is None:
            self.detalhes.clear()
            return
        resultado = self.resultados.get(item.data(Qt.ItemDataRole.UserRole))
        if resultado is None:
            self.detalhes.setHtml("<p style='color:#475569'>Verificando...</p>")
        else:
            self.detalhes.setHtml(html_resultado(resultado))

    def _atualizar_status(self, *_):
        total = len(self.resultados)
        prontos = [r for r in self.resultados.values() if r is not None]
        if not total:
            self.lbl_status.setText("")
            return
        contagem = {s: 0 for s in CORES}
        for resultado in prontos:
            contagem[resultado.situacao] += 1
        texto = (
            f"{len(prontos)} de {total} verificado(s): "
            f"{contagem[verificador.VALIDA]} valido(s), "
            f"{contagem[verificador.ATENCAO]} com atencao, "
            f"{contagem[verificador.INVALIDA]} invalido(s)"
        )
        self.lbl_status.setText(texto)

    # ---- Arrastar e soltar -------------------------------------------------

    @property
    def sobreposicao_soltar(self):
        if getattr(self, "_sobreposicao_soltar", None) is None:
            self._sobreposicao_soltar = SobreposicaoSoltar(
                self, "Solte os PDFs aqui", "As assinaturas serão verificadas em seguida"
            )
        return self._sobreposicao_soltar

    def dragEnterEvent(self, evento):
        if evento.mimeData().hasUrls():
            evento.acceptProposedAction()
            self.sobreposicao_soltar.mostrar()

    def dragMoveEvent(self, evento):
        if evento.mimeData().hasUrls():
            evento.acceptProposedAction()

    def dragLeaveEvent(self, evento):
        self.sobreposicao_soltar.esconder()
        super().dragLeaveEvent(evento)

    def dropEvent(self, evento):
        self.sobreposicao_soltar.esconder()
        caminhos = [u.toLocalFile() for u in evento.mimeData().urls() if u.isLocalFile()]
        evento.acceptProposedAction()
        self.adicionar(caminhos)

    # ---- Janela ------------------------------------------------------------

    def changeEvent(self, evento):
        super().changeEvent(evento)
        atualizar_texto_botao(self)

    def closeEvent(self, evento):
        for thread in self._threads:
            thread.cancelado = True
        for thread in self._threads:
            thread.wait(5000)
        salvar_estado_janela(self)
        super().closeEvent(evento)
