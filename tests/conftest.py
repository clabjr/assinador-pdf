import datetime
import os
import sys
import tempfile
from pathlib import Path

import pytest

# A configuracao do usuario nunca deve ser tocada pelos testes.
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="assinador_testes_")
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="assinador_testes_local_")
# Janelas de teste sem abrir nada na tela (tambem no servidor do GitHub).
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fitz  # noqa: E402
from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec, rsa  # noqa: E402
from cryptography.x509.oid import NameOID  # noqa: E402
from pyhanko.sign import signers  # noqa: E402
from pyhanko.keys import load_cert_from_pemder, load_private_key_from_pemder_data  # noqa: E402


def _criar_signer(tmp_path, chave):
    nome = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, "FULANO DE TAL:12345678901"),
    ])
    agora = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(nome)
        .issuer_name(nome)
        .public_key(chave.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(agora - datetime.timedelta(days=1))
        .not_valid_after(agora + datetime.timedelta(days=365))
        .add_extension(
            x509.KeyUsage(True, True, False, False, False, False, False, False, False),
            critical=True,
        )
        .sign(chave, hashes.SHA256())
    )
    caminho_cert = tmp_path / "cert.pem"
    caminho_cert.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    chave_pem = chave.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    return signers.SimpleSigner(
        signing_cert=load_cert_from_pemder(str(caminho_cert)),
        signing_key=load_private_key_from_pemder_data(chave_pem, None),
        cert_registry=None,
    )


@pytest.fixture
def signer_rsa(tmp_path):
    return _criar_signer(tmp_path, rsa.generate_private_key(65537, 2048))


@pytest.fixture
def signer_ec(tmp_path):
    return _criar_signer(tmp_path, ec.generate_private_key(ec.SECP256R1()))


@pytest.fixture
def pdf_simples(tmp_path):
    caminho = tmp_path / "documento.pdf"
    doc = fitz.open()
    for numero in range(2):
        pagina = doc.new_page()
        pagina.insert_text((72, 100), f"Pagina {numero + 1}")
    doc[1].insert_text((72, 400), "Gestor Tecnico:")
    doc.save(caminho)
    doc.close()
    return caminho


@pytest.fixture
def config_base():
    from config_manager import CONFIG_PADRAO
    import copy

    config = copy.deepcopy(CONFIG_PADRAO)
    config["motivo_assinatura"] = "Motivo de teste"
    config["local_assinatura"] = "Cuiaba"
    return config
