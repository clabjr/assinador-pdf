"""
Fila de pedidos vindos do menu do botao direito do Explorador.

Quando varios PDFs sao selecionados e o usuario escolhe "Assinar com CBJ
Signer", o Windows abre o lancador uma vez para cada arquivo. Cada lancador
grava aqui um pequeno arquivo com o pedido; o programa principal le a fila,
junta todos os pedidos que chegaram juntos e abre os arquivos de uma vez.

So usa a biblioteca padrao: e importado tambem pelo lancador, que precisa
ser pequeno e abrir rapido.
"""

from __future__ import annotations

import os
import time
import uuid
from pathlib import Path

ACOES = ("assinar", "verificar")

# Nome dos objetos do Windows que indicam que o programa esta aberto
# (mutex do programa) e que alguem ja esta abrindo o programa (mutex do lancador).
MUTEX_PROGRAMA = "Local\\CBJSigner.Programa"
MUTEX_ABRINDO = "Local\\CBJSigner.Abrindo"

# Tempo sem novos pedidos para considerar que todos os arquivos de uma
# selecao ja chegaram.
SILENCIO_SEGUNDOS = 0.7


def pasta_fila():
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "AssinadorPDF" / "fila"


def gravar_pedido(acao, caminhos, pasta=None):
    """Grava um pedido na fila (escrita atomica). Retorna o arquivo criado."""
    if acao not in ACOES:
        raise ValueError(f"Acao desconhecida: {acao}")
    caminhos = [str(c) for c in caminhos if str(c).strip()]
    if not caminhos:
        return None

    pasta = Path(pasta) if pasta else pasta_fila()
    pasta.mkdir(parents=True, exist_ok=True)
    nome = f"{acao}_{time.time_ns()}_{os.getpid()}_{uuid.uuid4().hex[:8]}"
    temporario = pasta / f"{nome}.tmp"
    destino = pasta / f"{nome}.pedido"
    temporario.write_text("\n".join(caminhos), encoding="utf-8")
    os.replace(temporario, destino)
    return destino


def _pedidos(pasta):
    try:
        return sorted(pasta.glob("*.pedido"))
    except OSError:
        return []


def fila_pronta(pasta=None, agora=None):
    """
    True quando ha pedidos e nenhum chegou nos ultimos SILENCIO_SEGUNDOS
    (a selecao inteira ja foi entregue pelo Explorador).
    """
    pasta = Path(pasta) if pasta else pasta_fila()
    pedidos = _pedidos(pasta)
    if not pedidos:
        return False
    agora = time.time() if agora is None else agora
    try:
        mais_recente = max(p.stat().st_mtime for p in pedidos)
    except OSError:
        return False
    return agora - mais_recente >= SILENCIO_SEGUNDOS


def consumir_fila(pasta=None):
    """
    Le e apaga todos os pedidos. Retorna {acao: [caminhos sem repeticao]},
    na ordem em que os pedidos chegaram.
    """
    pasta = Path(pasta) if pasta else pasta_fila()
    resultado = {}
    vistos = {}
    for pedido in _pedidos(pasta):
        acao = pedido.name.split("_", 1)[0]
        try:
            linhas = pedido.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        finally:
            try:
                pedido.unlink()
            except OSError:
                pass
        if acao not in ACOES:
            continue
        lista = resultado.setdefault(acao, [])
        conhecidos = vistos.setdefault(acao, set())
        for linha in linhas:
            caminho = linha.strip()
            if caminho and caminho.lower() not in conhecidos:
                conhecidos.add(caminho.lower())
                lista.append(caminho)
    return resultado


def limpar_fila_antiga(pasta=None, horas=12):
    """Apaga pedidos esquecidos (por exemplo, se o programa foi fechado a forca)."""
    pasta = Path(pasta) if pasta else pasta_fila()
    limite = time.time() - horas * 3600
    for arquivo in list(_pedidos(pasta)) + list(pasta.glob("*.tmp")) if pasta.exists() else []:
        try:
            if arquivo.stat().st_mtime < limite:
                arquivo.unlink()
        except OSError:
            pass


def interpretar_argumentos(argv):
    """
    Argumentos do programa ou do lancador:
      [assinar|verificar|--verificar] arquivo1 arquivo2 ...
    Sem acao, os arquivos sao abertos para assinar. Retorna (acao, caminhos).
    """
    argumentos = [a for a in argv if a and not a.startswith("--fila")]
    acao = "assinar"
    if argumentos and argumentos[0].lower().lstrip("-") in ACOES:
        acao = argumentos.pop(0).lower().lstrip("-")
    return acao, argumentos
