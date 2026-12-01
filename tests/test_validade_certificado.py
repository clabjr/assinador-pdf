import datetime

import pytest
from asn1crypto import x509 as asn1_x509
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

import assinatura
from assinatura import ErroAssinatura, assinar_pdf

AGORA = datetime.datetime.now(datetime.timezone.utc)


def _cert(inicio, fim):
    chave = rsa.generate_private_key(65537, 2048)
    nome = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "TESTE")])
    cert = (
        x509.CertificateBuilder()
        .subject_name(nome).issuer_name(nome)
        .public_key(chave.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(inicio).not_valid_after(fim)
        .sign(chave, hashes.SHA256())
    )
    return asn1_x509.Certificate.load(cert.public_bytes(serialization.Encoding.DER))


def test_dias_para_vencer():
    cert = _cert(AGORA - datetime.timedelta(days=10), AGORA + datetime.timedelta(days=20, hours=1))
    assert assinatura.dias_para_vencer(cert) == 20


def test_certificado_vencido_e_bloqueado():
    cert = _cert(AGORA - datetime.timedelta(days=400), AGORA - datetime.timedelta(days=1))
    with pytest.raises(ErroAssinatura, match="venceu"):
        assinatura.verificar_validade_certificado(cert)


def test_certificado_ainda_nao_valido_e_bloqueado():
    cert = _cert(AGORA + datetime.timedelta(days=2), AGORA + datetime.timedelta(days=300))
    with pytest.raises(ErroAssinatura, match="passa a valer"):
        assinatura.verificar_validade_certificado(cert)


def test_assinar_com_certificado_vencido_nao_gera_arquivo(
    pdf_simples, signer_rsa, config_base, tmp_path, monkeypatch
):
    vencido = _cert(AGORA - datetime.timedelta(days=400), AGORA - datetime.timedelta(days=1))
    monkeypatch.setattr(type(signer_rsa), "signing_cert", property(lambda self: vencido))

    with pytest.raises(ErroAssinatura, match="venceu"):
        assinar_pdf(pdf_simples, signer_rsa, tmp_path / "saida", config_base)

    assert not list((tmp_path / "saida").glob("*.pdf"))
