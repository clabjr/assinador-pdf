"""
Confere as constantes das politicas ICP-Brasil contra copias dos arquivos
oficiais do ITI (LPA_PAdES.der e PA_PAdES_AD_R*_v1_3.der) e verifica o
conteudo das assinaturas geradas.
"""
import datetime
import hashlib
from pathlib import Path

import pytest
from asn1crypto.core import Sequence
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from pyhanko.keys import load_cert_from_pemder, load_private_key_from_pemder_data
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign.timestamps import DummyTimeStamper

import assinatura
import politica_icp
from assinatura import ErroAssinatura, assinar_pdf

PASTA = Path(__file__).parent / "fixtures" / "icp_brasil"
ARQUIVOS = {
    politica_icp.AD_RB: PASTA / "PA_PAdES_AD_RB_v1_3.der",
    politica_icp.AD_RT: PASTA / "PA_PAdES_AD_RT_v1_3.der",
}


@pytest.mark.parametrize("politica", [politica_icp.AD_RB, politica_icp.AD_RT])
def test_constantes_conferem_com_arquivos_oficiais(politica):
    dados = ARQUIVOS[politica].read_bytes()
    documento = Sequence.load(dados)
    alg, info, hash_embutido = documento[0], documento[1], documento[2]

    assert hashlib.sha256(dados).hexdigest() == politica.hash_arquivo
    assert hash_embutido.native == bytes.fromhex(politica.hash_politica)
    assert hashlib.sha256(alg.dump() + info.dump()).hexdigest() == politica.hash_politica
    assert info[0].dotted == politica.oid


@pytest.mark.parametrize("politica", [politica_icp.AD_RB, politica_icp.AD_RT])
def test_politica_consta_na_lpa(politica):
    from asn1crypto.core import ObjectIdentifier

    lpa = (PASTA / "LPA_PAdES.der").read_bytes()
    oid = ObjectIdentifier(politica.oid).dump()
    uri = politica.uri.encode()

    # Cada entrada da LPA: ... OID, URI, { sha256, hash do arquivo }
    posicao = lpa.index(oid + bytes([0x16, len(uri)]) + uri)
    trecho = lpa[posicao: posicao + len(oid) + len(uri) + 60]
    assert bytes.fromhex(politica.hash_arquivo) in trecho


def _assinatura(caminho):
    return PdfFileReader(open(caminho, "rb")).embedded_signatures[0]


def _atributos(sig):
    return [a["type"].native for a in sig.signer_info["signed_attrs"]]


def _politica(sig):
    for atributo in sig.signer_info["signed_attrs"]:
        if atributo["type"].native == "signature_policy_identifier":
            return atributo["values"][0].chosen
    return None


def test_ad_rb_compativel_com_adobe(pdf_simples, signer_rsa, config_base, tmp_path):
    sig = _assinatura(assinar_pdf(pdf_simples, signer_rsa, tmp_path, config_base))

    assert sig.sig_object["/Filter"] == "/Adobe.PPKLite"
    assert sig.sig_object["/SubFilter"] == "/ETSI.CAdES.detached"
    assert _atributos(sig) == [
        "content_type", "message_digest", "signing_certificate_v2",
        "signature_policy_identifier",
    ]
    politica = _politica(sig)
    assert politica["sig_policy_id"].dotted == politica_icp.AD_RB.oid
    assert politica["sig_policy_hash"]["digest"].native.hex() == politica_icp.AD_RB.hash_politica
    assert politica["sig_policy_hash"]["digest_algorithm"].dump().hex() == "300b0609608648016503040201"
    assert politica["sig_policy_qualifiers"][0]["sig_qualifier"].native == politica_icp.AD_RB.uri
    assert not sig.signer_info["unsigned_attrs"]


def test_ad_rb_dicionario_pbad(pdf_simples, signer_rsa, config_base, tmp_path):
    config_base["padrao_assinatura"] = "icp_pbad"
    sig = _assinatura(assinar_pdf(pdf_simples, signer_rsa, tmp_path, config_base))

    assert sig.sig_object["/Filter"] == "/PBAD_PAdES"
    assert sig.sig_object["/SubFilter"] == "/PBAD.PAdES"
    assert _politica(sig)["sig_policy_id"].dotted == politica_icp.AD_RB.oid

    # A troca do filtro vale apenas durante essa assinatura.
    config_base["padrao_assinatura"] = "icp_adobe"
    sig2 = _assinatura(assinar_pdf(pdf_simples, signer_rsa, tmp_path / "b", config_base))
    assert sig2.sig_object["/Filter"] == "/Adobe.PPKLite"


def test_pades_simples_sem_politica(pdf_simples, signer_rsa, config_base, tmp_path):
    config_base["padrao_assinatura"] = "pades"
    sig = _assinatura(assinar_pdf(pdf_simples, signer_rsa, tmp_path, config_base))
    assert _politica(sig) is None


def _tsa_de_teste(tmp_path):
    chave = rsa.generate_private_key(65537, 2048)
    nome = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "TSA de teste")])
    agora = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(nome).issuer_name(nome).public_key(chave.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(agora - datetime.timedelta(days=1))
        .not_valid_after(agora + datetime.timedelta(days=30))
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.TIME_STAMPING]), critical=True)
        .sign(chave, hashes.SHA256())
    )
    caminho = tmp_path / "tsa.pem"
    caminho.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    chave_pem = chave.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    return DummyTimeStamper(
        tsa_cert=load_cert_from_pemder(str(caminho)),
        tsa_key=load_private_key_from_pemder_data(chave_pem, None),
    )


def test_com_carimbo_do_tempo_usa_ad_rt(pdf_simples, signer_rsa, config_base, tmp_path, monkeypatch):
    tsa = _tsa_de_teste(tmp_path)
    monkeypatch.setattr(assinatura, "_criar_timestamper", lambda config: tsa)
    config_base["url_carimbo_tempo"] = "http://tsa.exemplo"

    sig = _assinatura(assinar_pdf(pdf_simples, signer_rsa, tmp_path, config_base))

    assert _politica(sig)["sig_policy_id"].dotted == politica_icp.AD_RT.oid
    nao_assinados = [a["type"].native for a in sig.signer_info["unsigned_attrs"]]
    assert nao_assinados == ["signature_time_stamp_token"]


def test_chave_rsa_pequena_e_recusada(pdf_simples, config_base, tmp_path):
    from conftest import _criar_signer

    fraco = _criar_signer(tmp_path, rsa.generate_private_key(65537, 1024))
    with pytest.raises(ErroAssinatura, match="2048"):
        assinar_pdf(pdf_simples, fraco, tmp_path / "o", config_base)

    config_base["padrao_assinatura"] = "pades"
    assinar_pdf(pdf_simples, fraco, tmp_path / "o", config_base)


def test_politica_fora_da_vigencia():
    with pytest.raises(ValueError, match="22/10/2037"):
        politica_icp.verificar_politica_vigente(
            politica_icp.AD_RB, datetime.date(2038, 1, 1)
        )
