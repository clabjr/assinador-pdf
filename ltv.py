"""
Validacao de longo prazo (LTV) para PDFs assinados.

Depois que o PDF e assinado, grava no proprio arquivo (dicionario /DSS, em
uma atualizacao incremental) as listas de revogacao (LCR) e respostas OCSP
dos certificados envolvidos. Assim a assinatura continua verificavel mesmo
depois que o certificado vencer ou que os servidores da autoridade
certificadora deixarem de responder.

A assinatura em si nao muda (continua AD-RB ou AD-RT): o /DSS fica fora do
trecho assinado. Para o arquivo nao ficar pesado, se os dados de validacao
passarem do limite configurado, o PDF fica como estava (sem LTV).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign.validation import add_validation_info

LIMITE_PADRAO_KB = 300


@dataclass
class ResultadoLTV:
    aplicado: bool
    acrescimo_bytes: int = 0
    motivo: str = ""

    @property
    def descricao(self):
        if self.aplicado:
            return f"LTV incluido (+{formatar_tamanho(self.acrescimo_bytes)})"
        return f"Sem LTV: {self.motivo}"


def formatar_tamanho(numero_bytes):
    if numero_bytes < 1024:
        return f"{numero_bytes} bytes"
    if numero_bytes < 1024 * 1024:
        return f"{numero_bytes / 1024:.0f} KB"
    return f"{numero_bytes / (1024 * 1024):.1f} MB"


def _tem_revogacao(caminho):
    with open(caminho, "rb") as arquivo:
        leitor = PdfFileReader(arquivo, strict=False)
        dss = leitor.root.get("/DSS")
        if dss is None:
            return False
        dss = dss.get_object()
        return bool(dss.get("/CRLs") or dss.get("/OCSPs"))


def adicionar_ltv(caminho_assinado, contexto, limite_kb=LIMITE_PADRAO_KB):
    """
    Acrescenta ao PDF os dados de validacao da ultima assinatura.

    `contexto` e um ValidationContext (ver verificador.contexto_validacao);
    use o mesmo contexto para todo o lote, assim cada LCR e baixada uma vez.
    Nunca levanta excecao: devolve um ResultadoLTV dizendo o que aconteceu.
    """
    caminho = Path(caminho_assinado)
    temporario = caminho.with_name(caminho.name + ".ltv.parcial")
    limite_bytes = max(1, int(limite_kb)) * 1024

    try:
        tamanho_antes = caminho.stat().st_size
        with open(caminho, "rb") as entrada:
            leitor = PdfFileReader(entrada, strict=False)
            assinaturas = leitor.embedded_signatures
            if not assinaturas:
                return ResultadoLTV(False, motivo="o PDF nao tem assinatura")
            with open(temporario, "wb") as saida:
                add_validation_info(assinaturas[-1], contexto, output=saida)

        if not _tem_revogacao(temporario):
            return ResultadoLTV(
                False,
                motivo="a autoridade certificadora nao forneceu LCR nem OCSP "
                       "(verifique a conexao com a internet)",
            )

        acrescimo = temporario.stat().st_size - tamanho_antes
        if acrescimo > limite_bytes:
            return ResultadoLTV(
                False,
                acrescimo,
                f"o arquivo ficaria {formatar_tamanho(acrescimo)} maior "
                f"(limite configurado: {formatar_tamanho(limite_bytes)})",
            )

        os.replace(temporario, caminho)
        return ResultadoLTV(True, acrescimo)
    except Exception as erro:
        texto = str(erro).strip() or erro.__class__.__name__
        return ResultadoLTV(False, motivo=f"nao foi possivel obter os dados de validacao ({texto})")
    finally:
        try:
            temporario.unlink(missing_ok=True)
        except OSError:
            pass
