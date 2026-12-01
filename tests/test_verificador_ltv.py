import datetime

import fitz
import pytest
from asn1crypto import x509 as asn1_x509
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from pyhanko.keys import load_private_key_from_pemder_data
from pyhanko.sign import signers
from pyhanko_certvalidator import ValidationContext
from pyhanko_certvalidator.registry import SimpleCertificateStore

import ltv
import verificador
from assinatura import assinar_pdf

AGORA = datetime.datetime.now(datetime.timezone.utc)


def _nome(cn):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


@pytest.fixture
def pki(tmp_path):
    """AC de teste, certificado do assinante e LCR da AC."""
    chave_ac = rsa.generate_private_key(65537, 2048)
    ac = (
        x509.CertificateBuilder()
        .subject_name(_nome("AC TESTE"))
        .issuer_name(_nome("AC TESTE"))
        .public_key(chave_ac.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(AGORA - datetime.timedelta(days=10))
        .not_valid_after(AGORA + datetime.timedelta(days=3650))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(False, False, False, False, False, True, True, False, False),
            critical=True,
        )
        .sign(chave_ac, hashes.SHA256())
    )

    chave = rsa.generate_private_key(65537, 2048)
    folha = (
        x509.CertificateBuilder()
        .subject_name(_nome("FULANO DE TAL:12345678901"))
        .issuer_name(ac.subject)
        .public_key(chave.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(AGORA - datetime.timedelta(days=1))
        .not_valid_after(AGORA + datetime.timedelta(days=365))
        .add_extension(
            x509.KeyUsage(True, True, False, False, False, False, False, False, False),
            critical=True,
        )
        .add_extension(
            x509.CRLDistributionPoints([
                x509.DistributionPoint(
                    full_name=[x509.UniformResourceIdentifier("http://lcr.teste.invalid/ac.crl")],
                    relative_name=None, reasons=None, crl_issuer=None,
                )
            ]),
            critical=False,
        )
        .sign(chave_ac, hashes.SHA256())
    )

    lcr = (
        x509.CertificateRevocationListBuilder()
        .issuer_name(ac.subject)
        .last_update(AGORA - datetime.timedelta(hours=1))
        .next_update(AGORA + datetime.timedelta(days=7))
        .sign(chave_ac, hashes.SHA256())
    )

    ac_asn1 = asn1_x509.Certificate.load(ac.public_bytes(serialization.Encoding.DER))
    folha_asn1 = asn1_x509.Certificate.load(folha.public_bytes(serialization.Encoding.DER))
    chave_pem = chave.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    signer = signers.SimpleSigner(
        signing_cert=folha_asn1,
        signing_key=load_private_key_from_pemder_data(chave_pem, None),
        cert_registry=SimpleCertificateStore.from_certs([ac_asn1]),
    )
    return {
        "ac": ac_asn1,
        "signer": signer,
        "lcr": lcr.public_bytes(serialization.Encoding.DER),
    }


def _contexto(pki, com_lcr=True):
    return ValidationContext(
        trust_roots=[pki["ac"]],
        crls=[pki["lcr"]] if com_lcr else [],
        allow_fetching=False,
        revocation_mode="soft-fail",
    )


def test_verifica_assinatura_valida(pdf_simples, pki, config_base, tmp_path):
    saida = assinar_pdf(pdf_simples, pki["signer"], tmp_path, config_base)

    resultado = verificador.verificar_pdf(saida, _contexto(pki))

    assert not resultado.erro
    [assinatura] = resultado.assinaturas
    assert assinatura.assinante == "FULANO DE TAL"
    assert assinatura.documento == "12345678901"
    assert assinatura.emissor == "AC TESTE"
    assert assinatura.integra and assinatura.confiavel
    assert assinatura.politica == "ICP-Brasil AD-RB (v1.3)"
    assert assinatura.situacao == verificador.VALIDA
    assert assinatura.data_assinatura


def test_certificado_nao_confiavel_gera_atencao(pdf_simples, pki, config_base, tmp_path):
    saida = assinar_pdf(pdf_simples, pki["signer"], tmp_path, config_base)

    contexto = ValidationContext(trust_roots=[], allow_fetching=False)
    [assinatura] = verificador.verificar_pdf(saida, contexto).assinaturas

    assert assinatura.integra
    assert not assinatura.confiavel
    assert assinatura.situacao == verificador.ATENCAO


def test_documento_alterado_e_invalido(pdf_simples, pki, config_base, tmp_path):
    saida = assinar_pdf(pdf_simples, pki["signer"], tmp_path, config_base)
    dados = bytearray(open(saida, "rb").read())
    posicao = dados.find(b"Pagina 1")
    if posicao < 0:  # texto comprimido: altera um byte no meio do conteudo
        posicao = len(dados) // 3
    dados[posicao] ^= 0x01
    alterado = tmp_path / "alterado.pdf"
    alterado.write_bytes(bytes(dados))

    resultado = verificador.verificar_pdf(alterado, _contexto(pki))

    assert resultado.situacao == verificador.INVALIDA


def test_pdf_sem_assinatura(pdf_simples, pki):
    resultado = verificador.verificar_pdf(pdf_simples, _contexto(pki))
    assert resultado.assinaturas == []
    assert "nenhuma assinatura" in verificador.texto_resultado(resultado)


def test_ltv_inclui_lcr_sem_alterar_a_assinatura(pdf_simples, pki, config_base, tmp_path):
    saida = assinar_pdf(pdf_simples, pki["signer"], tmp_path, config_base)

    resultado = ltv.adicionar_ltv(saida, _contexto(pki))

    assert resultado.aplicado, resultado.motivo
    assert 0 < resultado.acrescimo_bytes < 300 * 1024
    verificado = verificador.verificar_pdf(saida, _contexto(pki))
    assert verificado.ltv
    [assinatura] = verificado.assinaturas
    assert assinatura.situacao == verificador.VALIDA
    assert assinatura.politica == "ICP-Brasil AD-RB (v1.3)"
    assert not list(tmp_path.glob("*.parcial"))


def test_ltv_respeita_o_limite_de_tamanho(pdf_simples, pki, config_base, tmp_path):
    saida = assinar_pdf(pdf_simples, pki["signer"], tmp_path, config_base)
    original = open(saida, "rb").read()

    resultado = ltv.adicionar_ltv(saida, _contexto(pki), limite_kb=0)

    assert not resultado.aplicado
    assert "limite" in resultado.motivo
    assert open(saida, "rb").read() == original


def test_ltv_sem_lcr_nao_altera_o_arquivo(pdf_simples, pki, config_base, tmp_path):
    saida = assinar_pdf(pdf_simples, pki["signer"], tmp_path, config_base)
    original = open(saida, "rb").read()

    resultado = ltv.adicionar_ltv(saida, _contexto(pki, com_lcr=False))

    assert not resultado.aplicado
    assert open(saida, "rb").read() == original
