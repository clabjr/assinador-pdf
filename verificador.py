"""
Verificacao das assinaturas digitais de um PDF.

Para cada assinatura informa quem assinou, quando, se o documento continua
integro (nao foi alterado depois da assinatura), se o certificado e
confiavel neste computador, a politica ICP-Brasil usada e se ha dados de
validacao de longo prazo (LTV) gravados no arquivo.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from asn1crypto import x509 as asn1_x509
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign.validation.errors import SignatureValidationError
from pyhanko.sign.validation import validate_pdf_signature
from pyhanko_certvalidator import ValidationContext

import politica_icp


# Situacao geral de uma assinatura.
VALIDA = "valida"            # integra e com certificado confiavel
ATENCAO = "atencao"          # integra, mas algo merece atencao (confianca, validade)
INVALIDA = "invalida"        # documento alterado ou assinatura corrompida

POLITICAS_ICP = {
    politica_icp.AD_RB.oid: "ICP-Brasil AD-RB (v1.3)",
    politica_icp.AD_RT.oid: "ICP-Brasil AD-RT (v1.3)",
}
PREFIXO_POLITICAS_ICP = "2.16.76.1.7.1."

FORMATO_DATA = "%d/%m/%Y %H:%M:%S"


@dataclass
class ResultadoAssinatura:
    campo: str
    assinante: str = ""
    documento: str = ""
    emissor: str = ""
    validade_certificado: str = ""
    data_assinatura: str = ""
    carimbo_tempo: bool = False
    integra: bool = False
    cobre_documento: bool = False
    alterado_depois: bool = False
    confiavel: bool = False
    revogado: bool = False
    certificado_vencido_hoje: bool = False
    politica: str = ""
    motivo: str = ""
    local: str = ""
    observacoes: list = field(default_factory=list)

    @property
    def situacao(self):
        if not self.integra:
            return INVALIDA
        if self.revogado:
            return INVALIDA
        if self.confiavel and not self.observacoes:
            return VALIDA
        return ATENCAO

    @property
    def resumo(self):
        situacao = self.situacao
        if situacao == VALIDA:
            return "Assinatura valida"
        if situacao == INVALIDA:
            if self.revogado:
                return "Assinatura invalida: certificado revogado"
            return "Assinatura invalida: o documento foi alterado ou a assinatura esta corrompida"
        if not self.confiavel:
            return "Assinatura integra, mas o certificado nao e confiavel neste computador"
        return "Assinatura integra, com observacoes"


@dataclass
class ResultadoArquivo:
    caminho: str
    assinaturas: list = field(default_factory=list)
    erro: str = ""
    ltv: bool = False

    @property
    def situacao(self):
        if self.erro:
            return INVALIDA
        if not self.assinaturas:
            return ATENCAO
        situacoes = {a.situacao for a in self.assinaturas}
        for s in (INVALIDA, ATENCAO, VALIDA):
            if s in situacoes:
                return s
        return ATENCAO


# ---- Contexto de validacao --------------------------------------------------

def _certificados_windows(nome_repositorio):
    """Certificados de um repositorio do Windows (ROOT, CA...)."""
    if sys.platform != "win32":
        return []
    try:
        import win_cert_manager

        return [
            asn1_x509.Certificate.load(der)
            for der in win_cert_manager.certificados_do_repositorio(nome_repositorio)
        ]
    except Exception:
        return []


def contexto_validacao(online=True, raizes_extras=None, moment=None):
    """
    Monta o contexto de validacao com as autoridades confiaveis do Windows
    (repositorio "Autoridades de Certificacao Raiz Confiaveis") e as
    intermediarias ("Autoridades de Certificacao Intermediarias").

    online=True permite baixar certificados intermediarios (AIA) e consultar
    a revogacao (LCR/OCSP); sem conexao, a verificacao continua sem essas
    informacoes.
    """
    raizes = _certificados_windows("ROOT") + list(raizes_extras or [])
    intermediarias = _certificados_windows("CA")
    parametros = dict(
        trust_roots=raizes or None,
        other_certs=intermediarias,
        allow_fetching=online,
        revocation_mode="soft-fail",
    )
    if moment is not None:
        parametros["moment"] = moment
    return ValidationContext(**parametros)


# ---- Leitura das informacoes da assinatura ------------------------------------

def _nome_e_documento(cert):
    try:
        subject = cert.subject.native
    except Exception:
        return "", ""
    nome = subject.get("common_name") or subject.get("organization_name") or ""
    documento = ""
    if isinstance(nome, list):
        nome = nome[0] if nome else ""
    if ":" in nome:
        nome, documento = nome.split(":", 1)
    return nome.strip(), documento.strip()


def _emissor(cert):
    try:
        issuer = cert.issuer.native
        return issuer.get("common_name") or issuer.get("organization_name") or ""
    except Exception:
        return ""


def _data_local(valor):
    if not valor:
        return ""
    if valor.tzinfo is not None:
        valor = valor.astimezone()
    return valor.strftime(FORMATO_DATA)


def _politica_da_assinatura(embedded):
    try:
        atributos = embedded.signer_info["signed_attrs"]
    except Exception:
        return ""
    for atributo in atributos:
        if atributo["type"].dotted != "1.2.840.113549.1.9.16.2.15":
            continue
        try:
            valor = atributo["values"][0]
            # SignaturePolicyIdentifier ::= CHOICE { signaturePolicyId, signaturePolicyImplied }
            politica = valor.chosen if hasattr(valor, "chosen") else valor
            oid = politica["sig_policy_id"].dotted
        except Exception:
            try:
                oid = atributo["values"][0].native["sig_policy_id"]
            except Exception:
                return "Politica nao identificada"
        if oid in POLITICAS_ICP:
            return POLITICAS_ICP[oid]
        if oid.startswith(PREFIXO_POLITICAS_ICP):
            return f"ICP-Brasil ({oid})"
        return oid
    return ""


def _pdf_tem_ltv(leitor):
    try:
        dss = leitor.root.get("/DSS")
        if dss is None:
            return False
        dss = dss.get_object()
        return bool(dss.get("/CRLs") or dss.get("/OCSPs"))
    except Exception:
        return False


def _analisar(embedded, contexto, agora):
    cert = embedded.signer_cert
    nome, documento = _nome_e_documento(cert)
    resultado = ResultadoAssinatura(
        campo=embedded.field_name or "",
        assinante=nome,
        documento=documento,
        emissor=_emissor(cert),
        motivo=str(embedded.sig_object.get("/Reason", "") or ""),
        local=str(embedded.sig_object.get("/Location", "") or ""),
        politica=_politica_da_assinatura(embedded),
    )

    try:
        validade = cert["tbs_certificate"]["validity"]["not_after"].native
        resultado.validade_certificado = validade.strftime("%d/%m/%Y")
        resultado.certificado_vencido_hoje = validade < agora
    except Exception:
        pass

    status = validate_pdf_signature(embedded, signer_validation_context=contexto)

    resultado.integra = bool(status.intact and status.valid)
    resultado.confiavel = bool(status.trusted)
    resultado.revogado = bool(getattr(status, "revoked", False))

    cobertura = getattr(status.coverage, "name", "")
    resultado.cobre_documento = cobertura in ("ENTIRE_FILE", "ENTIRE_REVISION")
    if cobertura == "ENTIRE_REVISION":
        # Houve alteracoes depois desta assinatura (por exemplo, outras
        # assinaturas). Elas sao aceitaveis se o nivel de modificacao permitir.
        nivel = getattr(getattr(status, "modification_level", None), "name", "")
        resultado.alterado_depois = nivel not in ("NONE", "LTA_UPDATES", "FORM_FILLING")
    elif cobertura and cobertura not in ("ENTIRE_FILE",):
        resultado.integra = False

    data_carimbo = None
    if status.timestamp_validity is not None:
        resultado.carimbo_tempo = True
        data_carimbo = status.timestamp_validity.timestamp
    data = data_carimbo or status.signer_reported_dt
    resultado.data_assinatura = _data_local(data)

    if resultado.alterado_depois:
        resultado.observacoes.append(
            "O documento recebeu alteracoes depois desta assinatura."
        )
    if resultado.certificado_vencido_hoje:
        resultado.observacoes.append(
            f"O certificado venceu em {resultado.validade_certificado} "
            "(a assinatura vale se foi feita antes disso)."
        )
    if not resultado.confiavel and resultado.integra:
        resultado.observacoes.append(
            "A cadeia do certificado nao foi reconhecida como confiavel neste "
            "computador (a autoridade raiz pode nao estar instalada)."
        )
    return resultado


def verificar_pdf(caminho, contexto=None):
    """Verifica todas as assinaturas do PDF e retorna um ResultadoArquivo."""
    resultado = ResultadoArquivo(caminho=str(caminho))
    contexto = contexto if contexto is not None else contexto_validacao()
    agora = datetime.now(timezone.utc)

    try:
        with open(caminho, "rb") as arquivo:
            leitor = PdfFileReader(arquivo, strict=False)
            resultado.ltv = _pdf_tem_ltv(leitor)
            for embedded in leitor.embedded_signatures:
                try:
                    resultado.assinaturas.append(_analisar(embedded, contexto, agora))
                except (SignatureValidationError, ValueError, KeyError) as erro:
                    nome, documento = _nome_e_documento(embedded.signer_cert)
                    falha = ResultadoAssinatura(
                        campo=embedded.field_name or "",
                        assinante=nome,
                        documento=documento,
                    )
                    falha.observacoes.append(f"Nao foi possivel validar: {erro}")
                    resultado.assinaturas.append(falha)
    except Exception as erro:
        resultado.erro = f"Nao foi possivel ler o PDF: {erro}"

    return resultado


def texto_resultado(resultado):
    """Resumo em texto simples (para registro e testes)."""
    nome = Path(resultado.caminho).name
    if resultado.erro:
        return f"{nome}: {resultado.erro}"
    if not resultado.assinaturas:
        return f"{nome}: nenhuma assinatura digital encontrada"
    linhas = [f"{nome}: {len(resultado.assinaturas)} assinatura(s)"]
    for indice, a in enumerate(resultado.assinaturas, start=1):
        linhas.append(f"  {indice}. {a.assinante or '(sem nome)'} - {a.resumo}")
    return "\n".join(linhas)
