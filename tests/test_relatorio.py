from datetime import datetime, timedelta
from pathlib import Path

import fitz

import relatorio


def test_relatorio_pdf_com_varias_paginas(tmp_path):
    inicio = datetime(2026, 12, 1, 8, 0, 0)
    resultados = [
        {
            "pdf": f"C:/Docs/Relatório {i}.pdf",
            "status": "SUCESSO" if i % 5 else "ERRO",
            "saida": f"C:/Docs/assinados/Relatório {i}_assinado.pdf" if i % 5 else "",
            "erro": "" if i % 5 else "Termo nao encontrado",
            "horario": "08:00:01",
        }
        for i in range(40)
    ]
    info = {
        "inicio": inicio,
        "fim": inicio + timedelta(minutes=2, seconds=5),
        "certificado": {"titular": "FULANO DE TAL", "documento": "12345678901"},
        "configuracao": {"padrao": "ICP-Brasil", "pasta_saida": str(tmp_path)},
    }

    caminho = Path(relatorio.gerar_relatorio(tmp_path, resultados, info))

    assert caminho.suffix == ".pdf" and caminho.exists()
    with fitz.open(caminho) as doc:
        paginas = doc.page_count
        assert paginas >= 2
        texto = "".join(pagina.get_text() for pagina in doc)
    assert "FULANO DE TAL" in texto
    assert "Relatório 39.pdf" in texto
    assert "Termo nao encontrado" in texto
    assert "2min 05s" in texto
    assert f"Página 1 de {paginas}" in texto
    assert not list(tmp_path.glob("*.parcial"))


def test_relatorio_nao_sobrescreve(tmp_path):
    info = {"gerado_em": datetime(2026, 12, 1, 8, 0, 0)}
    primeiro = relatorio.gerar_relatorio(tmp_path, [], info)
    segundo = relatorio.gerar_relatorio(tmp_path, [], info)
    assert primeiro != segundo
