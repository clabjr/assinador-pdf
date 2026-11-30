import hashlib
import io
import json
import urllib.error

import pytest

from atualizador import ErroAtualizacao, baixar_instalador, buscar_ultima_versao, verificar_atualizacao
from versao import VERSAO, versao_tupla

REPO = "cbj/assinador-pdf"
INSTALADOR = b"MZ" + b"\x00" * 5000
SHA = hashlib.sha256(INSTALADOR).hexdigest()
URL_EXE = f"https://github.com/{REPO}/releases/download/v9.0.0/Instalador.Assinador.PDF.exe"
URL_SOMAS = f"https://github.com/{REPO}/releases/download/v9.0.0/SHA256SUMS.txt"


class _Resposta(io.BytesIO):
    def __init__(self, dados):
        super().__init__(dados)
        self.headers = {"Content-Length": str(len(dados))}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def _servidor(release, arquivos=None, erro=None):
    arquivos = arquivos or {}

    def abrir(requisicao, timeout=None):
        if erro:
            raise erro
        url = requisicao.full_url
        if url.endswith("/releases/latest"):
            return _Resposta(json.dumps(release).encode())
        return _Resposta(arquivos[url])

    return abrir


def _release(tag="v9.0.0", digest=True, url=URL_EXE, extras=()):
    exe = {"name": "Instalador.Assinador.PDF.exe", "browser_download_url": url,
           "size": len(INSTALADOR)}
    if digest:
        exe["digest"] = f"sha256:{SHA}"
    return {"tag_name": tag, "body": "Novidades", "html_url": "https://github.com/x",
            "assets": [exe, *extras]}


def test_versao_tupla():
    assert versao_tupla("v2.10.1") == (2, 10, 1)
    assert versao_tupla("2.1") == (2, 1, 0)
    assert versao_tupla("v3.0.0-beta") == (3, 0, 0)
    assert versao_tupla("v2.10.0") > versao_tupla("v2.9.9")


def test_encontra_versao_mais_nova_com_digest():
    atualizacao = verificar_atualizacao(REPO, "2.0.0", abrir=_servidor(_release()))
    assert atualizacao.versao == "9.0.0"
    assert atualizacao.sha256 == SHA
    assert atualizacao.notas == "Novidades"


def test_mesma_versao_nao_oferece_atualizacao():
    assert verificar_atualizacao(REPO, VERSAO, abrir=_servidor(_release(tag=f"v{VERSAO}"))) is None


def test_resumo_pelo_arquivo_sha256sums():
    somas = {"name": "SHA256SUMS.txt", "browser_download_url": URL_SOMAS}
    abrir = _servidor(
        _release(digest=False, extras=[somas]),
        {URL_SOMAS: f"{SHA}  Instalador Assinador PDF.exe\n".encode()},
    )
    assert buscar_ultima_versao(REPO, abrir=abrir).sha256 == SHA


def test_instalador_de_outro_endereco_e_recusado():
    abrir = _servidor(_release(url="https://exemplo.com/Instalador.exe"))
    with pytest.raises(ErroAtualizacao, match="nao pertence"):
        buscar_ultima_versao(REPO, abrir=abrir)


def test_repositorio_nao_configurado():
    with pytest.raises(ErroAtualizacao, match="nao esta configurado"):
        buscar_ultima_versao("")


def test_sem_conexao_gera_mensagem_clara():
    abrir = _servidor(None, erro=urllib.error.URLError("offline"))
    with pytest.raises(ErroAtualizacao, match="conexao"):
        buscar_ultima_versao(REPO, abrir=abrir)


def test_baixa_e_confere_resumo(tmp_path):
    abrir = _servidor(_release(), {URL_EXE: INSTALADOR})
    atualizacao = buscar_ultima_versao(REPO, abrir=abrir)
    progresso = []
    caminho = baixar_instalador(atualizacao, tmp_path, progresso=lambda a, b: progresso.append(a), abrir=abrir)
    assert caminho.read_bytes() == INSTALADOR
    assert progresso[-1] == len(INSTALADOR)


def test_arquivo_adulterado_e_descartado(tmp_path):
    abrir = _servidor(_release(), {URL_EXE: INSTALADOR + b"x"})
    atualizacao = buscar_ultima_versao(REPO, abrir=abrir)
    with pytest.raises(ErroAtualizacao, match="nao confere"):
        baixar_instalador(atualizacao, tmp_path, abrir=abrir)
    assert not list(tmp_path.iterdir())


def test_sem_resumo_nao_baixa(tmp_path):
    abrir = _servidor(_release(digest=False), {URL_EXE: INSTALADOR})
    atualizacao = buscar_ultima_versao(REPO, abrir=abrir)
    with pytest.raises(ErroAtualizacao, match="SHA-256"):
        baixar_instalador(atualizacao, tmp_path, abrir=abrir)


def test_argumentos_do_instalador():
    import instalador_assinador_pdf as instalador

    assert instalador.argumentos_linha_comando([]) == (False, None)
    assert instalador.argumentos_linha_comando(["/atualizar", "/pid=1234"]) == (True, 1234)
