"""
Politicas de assinatura ICP-Brasil para PDF (PAdES), conforme DOC-ICP-15.03.

Valores conferidos com a Lista de Politicas de Assinatura (LPA_PAdES.der) do
ITI e com os proprios arquivos de politica:

- OID e URI: entrada da politica na LPA.
- ``hash_arquivo``: SHA-256 do arquivo .der publicado (o valor que aparece
  na LPA). Serve apenas para conferir a integridade do arquivo baixado.
- ``hash_politica``: valor gravado na assinatura (sigPolicyHash). Pela norma
  ETSI, para politicas em ASN.1 e o resumo de signPolicyHashAlg +
  signPolicyInfo, que e o signPolicyHash contido no proprio arquivo da
  politica. Usar o hash da LPA aqui faz o verificador do ITI recusar a
  assinatura ("O resumo criptografico da politica esta incorreto").

Regras das politicas v1.3 que este modulo atende:
- Atributos assinados obrigatorios: contentType, messageDigest,
  signingCertificateV2 e sigPolicyId (sem signing-time: no PAdES a hora vai
  na entrada /M do dicionario de assinatura).
- AD-RB: NAO deve conter carimbo do tempo.
- AD-RT: deve conter o carimbo do tempo da assinatura (atributo nao assinado
  signatureTimeStampToken).
- Algoritmos aceitos: RSA >= 2048 bits ou ECDSA >= 256 bits, com SHA-256 ou
  SHA-512.
- Periodo de uso: 23/07/2025 a 22/10/2037.
"""

import contextlib
import threading
from dataclasses import dataclass
from datetime import date

from asn1crypto import algos

from pyhanko.pdf_utils.generic import pdf_name
from pyhanko.sign.ades import cades_asn1
from pyhanko.sign.ades.api import CAdESSignedAttrSpec
from pyhanko.sign.fields import SigSeedSubFilter
from pyhanko.sign.signers import pdf_signer as _pdf_signer
from pyhanko.sign.signers.pdf_byterange import SignatureObject


@dataclass(frozen=True)
class PoliticaAssinatura:
    nome: str
    oid: str
    uri: str
    hash_politica: str
    hash_arquivo: str
    inicio: date
    fim: date


AD_RB = PoliticaAssinatura(
    nome="PA_PAdES_AD_RB v1.3",
    oid="2.16.76.1.7.1.11.1.3",
    uri="http://politicas.icpbrasil.gov.br/PA_PAdES_AD_RB_v1_3.der",
    hash_politica="23e4be4b9b362172e4ebb0e72b86a133ece5aad843d8651c6e38a0ba3f08fc60",
    hash_arquivo="23da544aef71f7a75dc85fa6e17a83875741e4baef41ec178258a5c86ace54dd",
    inicio=date(2025, 7, 23),
    fim=date(2037, 10, 22),
)

AD_RT = PoliticaAssinatura(
    nome="PA_PAdES_AD_RT v1.3",
    oid="2.16.76.1.7.1.12.1.3",
    uri="http://politicas.icpbrasil.gov.br/PA_PAdES_AD_RT_v1_3.der",
    hash_politica="21d6e8d9f85e5626dc71307337a7cabd6ffef8d085038746775cf0ce6ba4d3b5",
    hash_arquivo="92a972e7c292bb884e98e650773d9e9876994effb43eb36199b06bf2864a677c",
    inicio=date(2025, 7, 23),
    fim=date(2037, 10, 22),
)


# Valores aceitos na configuracao "padrao_assinatura".
PADRAO_ICP_ADOBE = "icp_adobe"
PADRAO_ICP_PBAD = "icp_pbad"
PADRAO_PADES = "pades"

PADROES = {
    PADRAO_ICP_ADOBE: "ICP-Brasil - compativel com Adobe Reader (recomendado)",
    PADRAO_ICP_PBAD: "ICP-Brasil - dicionario PBAD estrito (Adobe exige o plugin do ITI)",
    PADRAO_PADES: "PAdES simples, sem politica ICP-Brasil",
}

PADRAO_PADRAO = PADRAO_ICP_ADOBE

FILTRO_PBAD = "/PBAD_PAdES"


def normalizar_padrao(valor):
    return valor if valor in PADROES else PADRAO_PADRAO


def usa_politica(padrao):
    return normalizar_padrao(padrao) != PADRAO_PADES


def escolher_politica(padrao, usa_carimbo_tempo):
    """AD-RT quando ha carimbo do tempo (a AD-RB proibe carimbo do tempo)."""
    if not usa_politica(padrao):
        return None
    return AD_RT if usa_carimbo_tempo else AD_RB


def subfiltro(padrao):
    if normalizar_padrao(padrao) == PADRAO_ICP_PBAD:
        return SigSeedSubFilter.PBAD_PADES
    return SigSeedSubFilter.PADES


# AlgorithmIdentifier { sha256 } sem o NULL nos parametros, exatamente como
# aparece na LPA e no proprio arquivo da politica (o asn1crypto acrescentaria
# o NULL se o objeto fosse montado a partir de um dicionario).
_SHA256_SEM_PARAMETROS = algos.DigestAlgorithm.load(
    bytes.fromhex("300b0609608648016503040201")
)


def especificacao_atributos(politica):
    """Atributo sigPolicyId (id-aa-ets-sigPolicyId) para a politica."""
    if politica is None:
        return None

    identificador = cades_asn1.SignaturePolicyIdentifier({
        "signature_policy_id": {
            "sig_policy_id": politica.oid,
            "sig_policy_hash": algos.DigestInfo({
                "digest_algorithm": _SHA256_SEM_PARAMETROS,
                "digest": bytes.fromhex(politica.hash_politica),
            }),
            "sig_policy_qualifiers": [
                {
                    "sig_policy_qualifier_id": "sp_uri",
                    "sig_qualifier": politica.uri,
                }
            ],
        }
    })

    return CAdESSignedAttrSpec(signature_policy_identifier=identificador)


def verificar_politica_vigente(politica, hoje=None):
    if politica is None:
        return
    hoje = hoje or date.today()
    if not politica.inicio <= hoje <= politica.fim:
        raise ValueError(
            f"A politica {politica.nome} so pode ser usada entre "
            f"{politica.inicio:%d/%m/%Y} e {politica.fim:%d/%m/%Y}. "
            "Atualize o Assinador PDF - CBJ Signer."
        )


def verificar_chave(signing_cert):
    """Confere o tamanho minimo de chave exigido pelas politicas ICP-Brasil."""
    chave = signing_cert.public_key
    algoritmo = chave.algorithm
    bits = chave.bit_size

    if algoritmo == "rsa" and bits < 2048:
        raise ValueError(
            f"A politica ICP-Brasil exige chave RSA de pelo menos 2048 bits; "
            f"este certificado tem {bits} bits."
        )
    if algoritmo == "ec" and bits < 256:
        raise ValueError(
            f"A politica ICP-Brasil exige chave ECDSA de pelo menos 256 bits; "
            f"este certificado tem {bits} bits."
        )


class _SignatureObjectPBAD(SignatureObject):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self[pdf_name("/Filter")] = pdf_name(FILTRO_PBAD)


_trava_filtro = threading.Lock()


@contextlib.contextmanager
def dicionario_assinatura(padrao):
    """
    O pyHanko sempre grava /Filter /Adobe.PPKLite. A politica PBAD exige
    /Filter /PBAD_PAdES; durante a assinatura, a classe usada pelo pyHanko e
    trocada por uma que grava esse filtro.
    """
    if normalizar_padrao(padrao) != PADRAO_ICP_PBAD:
        yield
        return

    with _trava_filtro:
        original = _pdf_signer.SignatureObject
        _pdf_signer.SignatureObject = _SignatureObjectPBAD
        try:
            yield
        finally:
            _pdf_signer.SignatureObject = original
