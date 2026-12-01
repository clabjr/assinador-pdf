"""
Atualizacao automatica pelo GitHub Releases.

Fluxo: consulta a ultima Release publicada do repositorio, compara a versao
(tag "v2.1.0") com a instalada, baixa o instalador (.exe anexado a Release),
confere o SHA-256 e executa o instalador em modo de atualizacao. O
instalador espera o programa fechar, substitui os arquivos e o abre de novo.

O resumo SHA-256 vem do proprio GitHub (campo "digest" do arquivo anexado)
ou, na falta dele, de um arquivo SHA256SUMS.txt anexado a mesma Release.
Sem resumo para conferir, a atualizacao e recusada.
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from versao import NOME_APP, VERSAO, versao_tupla

API_ULTIMA_VERSAO = "https://api.github.com/repos/{repo}/releases/latest"
TAMANHO_MAXIMO = 500 * 1024 * 1024
_REPOSITORIO_VALIDO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class ErroAtualizacao(Exception):
    pass


@dataclass
class Atualizacao:
    versao: str
    notas: str
    pagina: str
    url_instalador: str
    nome_arquivo: str
    tamanho: int
    sha256: str


def _requisicao(url, accept="application/vnd.github+json"):
    return urllib.request.Request(url, headers={
        "Accept": accept,
        "User-Agent": f"{NOME_APP.replace(' ', '')}/{VERSAO}",
        "X-GitHub-Api-Version": "2022-11-28",
    })


def _ler_json(url, abrir, timeout):
    try:
        with abrir(_requisicao(url), timeout=timeout) as resposta:
            return json.loads(resposta.read().decode("utf-8"))
    except urllib.error.HTTPError as erro:
        if erro.code == 404:
            raise ErroAtualizacao(
                "Nenhuma versao publicada foi encontrada no repositorio de atualizacao."
            ) from erro
        raise ErroAtualizacao(f"O GitHub respondeu com erro {erro.code}.") from erro
    except (urllib.error.URLError, TimeoutError, OSError) as erro:
        raise ErroAtualizacao(
            "Nao foi possivel consultar o servidor de atualizacoes. "
            f"Verifique a conexao com a internet. ({erro})"
        ) from erro
    except ValueError as erro:
        raise ErroAtualizacao("Resposta invalida do servidor de atualizacoes.") from erro


def _escolher_instalador(arquivos):
    candidatos = [
        a for a in arquivos
        if a.get("name", "").lower().endswith(".exe") and "instalador" in a.get("name", "").lower()
    ]
    if not candidatos:
        candidatos = [a for a in arquivos if a.get("name", "").lower().endswith(".exe")]
    return candidatos[0] if candidatos else None


def _sha256_publicado(arquivo, arquivos, abrir, timeout):
    digest = (arquivo.get("digest") or "").strip()
    if digest.lower().startswith("sha256:"):
        return digest.split(":", 1)[1].lower()

    somas = next((a for a in arquivos if a.get("name", "").lower() == "sha256sums.txt"), None)
    if somas is None:
        return ""
    try:
        with abrir(_requisicao(somas["browser_download_url"], "application/octet-stream"),
                   timeout=timeout) as resposta:
            texto = resposta.read(1024 * 1024).decode("utf-8", "replace")
    except Exception:
        return ""

    # O GitHub troca espacos por pontos no nome dos anexos.
    def chave(texto):
        return re.sub(r"[ ._]", "", texto.lower())

    nome = chave(arquivo.get("name", ""))
    for linha in texto.splitlines():
        partes = linha.strip().split(None, 1)
        if len(partes) == 2 and chave(partes[1].lstrip("*").strip()) == nome:
            return partes[0].lower()
    # Arquivo com uma unica linha/resumo.
    unicos = [p.split()[0] for p in texto.splitlines() if p.strip()]
    if len(unicos) == 1 and re.fullmatch(r"[0-9a-fA-F]{64}", unicos[0]):
        return unicos[0].lower()
    return ""


def _texto_simples(markdown):
    """Notas da versao sem a marcacao Markdown (para mostrar na janela)."""
    linhas = []
    for linha in markdown.strip().splitlines():
        linha = re.sub(r"^#+\s*", "", linha)
        linha = re.sub(r"\*\*(.+?)\*\*", r"\1", linha)
        linha = re.sub(r"^\s*[-*]\s+", "- ", linha)
        linhas.append(linha)
    return "\n".join(linhas).strip()


def buscar_ultima_versao(repositorio, timeout=10, abrir=urllib.request.urlopen):
    """Dados da ultima versao publicada (sem comparar com a instalada)."""
    repositorio = (repositorio or "").strip().strip("/")
    if not _REPOSITORIO_VALIDO.match(repositorio):
        raise ErroAtualizacao("O repositorio de atualizacao nao esta configurado.")

    dados = _ler_json(API_ULTIMA_VERSAO.format(repo=repositorio), abrir, timeout)
    versao = (dados.get("tag_name") or "").strip()
    if not versao:
        raise ErroAtualizacao("A versao publicada nao tem numero (tag).")

    arquivos = dados.get("assets") or []
    instalador = _escolher_instalador(arquivos)
    if instalador is None:
        raise ErroAtualizacao(f"A versao {versao} nao tem o instalador (.exe) anexado.")

    url = instalador.get("browser_download_url", "")
    prefixo = f"https://github.com/{repositorio}/releases/download/".lower()
    if not url.lower().startswith(prefixo):
        raise ErroAtualizacao("O endereco do instalador nao pertence ao repositorio configurado.")

    return Atualizacao(
        versao=versao.lstrip("vV"),
        notas=_texto_simples(dados.get("body") or ""),
        pagina=dados.get("html_url") or f"https://github.com/{repositorio}/releases",
        url_instalador=url,
        nome_arquivo=instalador.get("name") or "Instalador.exe",
        tamanho=int(instalador.get("size") or 0),
        sha256=_sha256_publicado(instalador, arquivos, abrir, timeout),
    )


def verificar_atualizacao(repositorio, versao_atual=VERSAO, **kwargs):
    """Retorna a Atualizacao se houver versao mais nova; senao, None."""
    ultima = buscar_ultima_versao(repositorio, **kwargs)
    if versao_tupla(ultima.versao) > versao_tupla(versao_atual):
        return ultima
    return None


def baixar_instalador(atualizacao, pasta, progresso=None, cancelado=None,
                      abrir=urllib.request.urlopen, timeout=30):
    """Baixa o instalador, confere o SHA-256 e retorna o caminho do arquivo."""
    if not re.fullmatch(r"[0-9a-f]{64}", atualizacao.sha256 or ""):
        raise ErroAtualizacao(
            "A versao publicada nao informa o resumo SHA-256 do instalador, entao "
            "nao e possivel confirmar que o arquivo e autentico. Baixe pela pagina "
            f"da versao: {atualizacao.pagina}"
        )
    if atualizacao.tamanho > TAMANHO_MAXIMO:
        raise ErroAtualizacao("O instalador publicado e grande demais.")

    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    nome = re.sub(r"[^A-Za-z0-9._ -]", "_", atualizacao.nome_arquivo) or "Instalador.exe"
    destino = pasta / nome
    parcial = destino.with_name(destino.name + ".parcial")

    resumo = hashlib.sha256()
    recebido = 0
    try:
        with abrir(_requisicao(atualizacao.url_instalador, "application/octet-stream"),
                   timeout=timeout) as resposta, open(parcial, "wb") as saida:
            total = int(resposta.headers.get("Content-Length") or atualizacao.tamanho or 0)
            while True:
                if cancelado and cancelado():
                    raise ErroAtualizacao("Download cancelado.")
                bloco = resposta.read(256 * 1024)
                if not bloco:
                    break
                recebido += len(bloco)
                if recebido > TAMANHO_MAXIMO:
                    raise ErroAtualizacao("O instalador publicado e grande demais.")
                resumo.update(bloco)
                saida.write(bloco)
                if progresso:
                    progresso(recebido, total)

        if resumo.hexdigest() != atualizacao.sha256:
            raise ErroAtualizacao(
                "O arquivo baixado nao confere com o resumo SHA-256 publicado. "
                "A atualizacao foi cancelada por seguranca."
            )
        os.replace(parcial, destino)
        return destino
    except ErroAtualizacao:
        parcial.unlink(missing_ok=True)
        raise
    except (urllib.error.URLError, TimeoutError, OSError) as erro:
        parcial.unlink(missing_ok=True)
        raise ErroAtualizacao(f"Falha ao baixar o instalador: {erro}") from erro


def iniciar_instalador(caminho, pid=None):
    """Executa o instalador em modo de atualizacao, independente deste processo."""
    argumentos = [str(caminho), "/atualizar"]
    if pid:
        argumentos.append(f"/pid={pid}")
    opcoes = {"close_fds": True}
    if sys.platform == "win32":
        opcoes["creationflags"] = (
            subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        )
    return subprocess.Popen(argumentos, **opcoes)
