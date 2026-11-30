"""Versao do Assinador PDF - fonte unica usada pelo app, instalador e build."""

VERSAO = "2.0.0"
NOME_APP = "Assinador PDF - CBJ Signer"
DESENVOLVEDOR = "Claudio Bonfim Junior"

# Repositorio do GitHub onde as versoes sao publicadas (Releases), no
# formato "usuario/repositorio". Vazio desativa a atualizacao automatica.
# Pode ser sobrescrito pela chave "repositorio_atualizacao" da configuracao.
REPOSITORIO_ATUALIZACAO = "clabjr/assinador-pdf"


def versao_tupla(texto):
    """'v2.10.1' -> (2, 10, 1). Partes nao numericas sao ignoradas."""
    partes = []
    for parte in str(texto or "").strip().lstrip("vV").split("-")[0].split("."):
        digitos = "".join(c for c in parte if c.isdigit())
        partes.append(int(digitos) if digitos else 0)
    while len(partes) < 3:
        partes.append(0)
    return tuple(partes[:3])
