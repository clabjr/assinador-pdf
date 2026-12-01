"""
Relatorio do lote de assinatura, em PDF.

Registra o certificado usado, a configuracao da assinatura, o resumo do
lote e a situacao de cada arquivo, servindo como comprovante do
processamento.
"""

from __future__ import annotations

import html
from datetime import datetime
from pathlib import Path

import fitz

from versao import NOME_APP, VERSAO

LARGURA_A4, ALTURA_A4 = fitz.paper_size("a4")
MARGEM = 40

CSS = """
* { font-family: sans-serif; }
body { font-size: 9pt; color: #172033; }
h1 { font-size: 16pt; color: #0f172a; margin: 0 0 2pt 0; }
.sub { font-size: 9pt; color: #475569; margin: 0 0 10pt 0; }
h2 { font-size: 11pt; color: #1e3a8a; margin: 12pt 0 4pt 0; }
table { border-collapse: collapse; width: 100%; }
td, th { border: 0.5pt solid #cbd5e1; padding: 3pt 4pt; vertical-align: top; }
th { background-color: #e2e8f0; text-align: left; font-weight: bold; }
td.rotulo { background-color: #f1f5f9; font-weight: bold; }
.ok { color: #15803d; font-weight: bold; }
.erro { color: #b91c1c; font-weight: bold; }
.aviso { color: #b45309; font-weight: bold; }
.pequeno { font-size: 7.5pt; color: #475569; }
"""


def _e(texto):
    return html.escape(str(texto if texto is not None else ""))


def _tabela_rotulos(linhas):
    corpo = "".join(
        f"<tr><td class='rotulo' width='32%'>{_e(rotulo)}</td><td width='68%'>{_e(valor)}</td></tr>"
        for rotulo, valor in linhas
    )
    return f"<table>{corpo}</table>"


def _situacao(item):
    status = item.get("status", "")
    if status == "SUCESSO":
        return "<span class='ok'>Assinado</span>"
    if status == "CANCELADO":
        return "<span class='aviso'>Cancelado</span>"
    return "<span class='erro'>Erro</span>"


def _duracao(inicio, fim):
    if not inicio or not fim:
        return ""
    segundos = int((fim - inicio).total_seconds())
    minutos, segundos = divmod(segundos, 60)
    horas, minutos = divmod(minutos, 60)
    if horas:
        return f"{horas}h {minutos:02d}min {segundos:02d}s"
    if minutos:
        return f"{minutos}min {segundos:02d}s"
    return f"{segundos}s"


def _fmt(data):
    return data.strftime("%d/%m/%Y %H:%M:%S") if data else ""


def montar_html(resultados, info):
    info = info or {}
    certificado = info.get("certificado") or {}
    configuracao = info.get("configuracao") or {}
    inicio, fim = info.get("inicio"), info.get("fim")

    sucessos = sum(1 for r in resultados if r.get("status") == "SUCESSO")
    erros = sum(1 for r in resultados if r.get("status") == "ERRO")
    cancelados = sum(1 for r in resultados if r.get("status") == "CANCELADO")

    partes = [
        "<h1>Relatório de Assinatura em Lote</h1>",
        f"<p class='sub'>{_e(NOME_APP)} {_e(VERSAO)} &mdash; gerado em "
        f"{_e(_fmt(info.get('gerado_em') or datetime.now()))}</p>",
        "<h2>Certificado utilizado</h2>",
        _tabela_rotulos([
            ("Titular", certificado.get("titular", "")),
            ("CPF/CNPJ", certificado.get("documento", "") or "-"),
            ("Emitido por", certificado.get("emissor", "")),
            ("Validade", certificado.get("validade", "")),
            ("Número de série", certificado.get("serial", "")),
            ("Impressão digital (SHA-1)", certificado.get("thumbprint", "")),
        ]),
        "<h2>Configuração da assinatura</h2>",
        _tabela_rotulos([
            ("Padrão", configuracao.get("padrao", "")),
            ("Política", configuracao.get("politica", "") or "Sem política ICP-Brasil"),
            ("Carimbo do tempo", configuracao.get("carimbo_tempo", "") or "Não utilizado"),
            ("Validação de longo prazo (LTV)", configuracao.get("ltv", "Não")),
            ("Motivo", configuracao.get("motivo", "")),
            ("Local", configuracao.get("local", "")),
            ("Pasta de destino", configuracao.get("pasta_saida", "")),
        ]),
        "<h2>Resumo</h2>",
        _tabela_rotulos([
            ("Total de arquivos", len(resultados)),
            ("Assinados com sucesso", sucessos),
            ("Com erro", erros),
            ("Cancelados", cancelados),
            ("Início", _fmt(inicio)),
            ("Término", _fmt(fim)),
            ("Duração", _duracao(inicio, fim)),
        ]),
        "<h2>Arquivos</h2>",
        "<table><tr><th>N&ordm;</th><th>Arquivo original</th><th>Situação</th>"
        "<th>Arquivo assinado</th><th>Horário</th><th>Observação</th></tr>",
    ]

    for indice, item in enumerate(resultados, start=1):
        original = Path(item.get("pdf", ""))
        saida = Path(item["saida"]).name if item.get("saida") else ""
        observacao = item.get("erro") or item.get("ltv") or ""
        partes.append(
            "<tr>"
            f"<td>{indice}</td>"
            f"<td>{_e(original.name)}<br/><span class='pequeno'>{_e(original.parent)}</span></td>"
            f"<td>{_situacao(item)}</td>"
            f"<td>{_e(saida)}</td>"
            f"<td>{_e(item.get('horario', ''))}</td>"
            f"<td class='pequeno'>{_e(observacao)}</td>"
            "</tr>"
        )
    partes.append("</table>")
    return "".join(partes)


def _escrever_pdf(conteudo_html, caminho):
    story = fitz.Story(html=conteudo_html, user_css=CSS)
    pagina = fitz.Rect(0, 0, LARGURA_A4, ALTURA_A4)
    area = pagina + (MARGEM, MARGEM, -MARGEM, -MARGEM - 14)

    escritor = fitz.DocumentWriter(str(caminho))
    mais = True
    while mais:
        dispositivo = escritor.begin_page(pagina)
        mais, _ = story.place(area)
        story.draw(dispositivo)
        escritor.end_page()
    escritor.close()


def _numerar_paginas(caminho):
    temporario = caminho.with_name(caminho.name + ".parcial")
    with fitz.open(caminho) as doc:
        total = doc.page_count
        for numero, pagina in enumerate(doc, start=1):
            pagina.insert_text(
                (MARGEM, ALTURA_A4 - MARGEM + 6),
                f"{NOME_APP} {VERSAO}",
                fontsize=7, color=(0.4, 0.45, 0.55),
            )
            texto = f"Página {numero} de {total}"
            largura = fitz.get_text_length(texto, fontsize=7)
            pagina.insert_text(
                (LARGURA_A4 - MARGEM - largura, ALTURA_A4 - MARGEM + 6),
                texto, fontsize=7, color=(0.4, 0.45, 0.55),
            )
        doc.set_metadata({
            "title": "Relatório de Assinatura em Lote",
            "creator": f"{NOME_APP} {VERSAO}",
            "producer": f"{NOME_APP} {VERSAO}",
        })
        doc.save(temporario, garbage=3, deflate=True)
    temporario.replace(caminho)


def gerar_relatorio(pasta_saida, resultados, info=None):
    """Gera o relatorio do lote em PDF na pasta de saida e retorna o caminho."""
    info = dict(info or {})
    info.setdefault("gerado_em", datetime.now())
    carimbo = info["gerado_em"].strftime("%Y%m%d_%H%M%S")
    caminho = Path(pasta_saida) / f"relatorio_assinatura_{carimbo}.pdf"
    contador = 2
    while caminho.exists():
        caminho = Path(pasta_saida) / f"relatorio_assinatura_{carimbo}_{contador}.pdf"
        contador += 1

    _escrever_pdf(montar_html(resultados, info), caminho)
    _numerar_paginas(caminho)
    return str(caminho)
