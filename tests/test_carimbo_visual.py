"""Nitidez e proporcao do carimbo visual."""
import fitz
import pikepdf
import pytest
from PIL import Image, ImageChops

import assinatura
from assinatura import assinar_pdf

CAMPOS = {
    "x": 41, "y": 90, "tamanho": 20, "espacamento": 6, "fonte": "Arial",
    "cor": "#000000", "negrito": True,
    "elementos": [{"campo": "nome", "rotulo": "Nome"},
                  {"campo": "data_assinatura", "rotulo": "Data e Hora"}],
}

pytestmark = pytest.mark.skipif(
    assinatura._caminho_fonte("Arial", True) is None,
    reason="sem fonte TrueType compativel com Arial",
)


def _fundo(tmp_path, largura=687, altura=246, nome="fundo.png"):
    caminho = tmp_path / nome
    Image.new("RGBA", (largura, altura), (255, 255, 255, 255)).save(caminho)
    return caminho


def _assinar(pdf, signer, config, fundo, campos, destino):
    config["carimbo_selecionado"] = {"tipo": "personalizado", "caminho": str(fundo), "campos": campos}
    config["assinatura"].update({"x": 50, "y": 500, "largura": 250, "altura": 100})
    return assinar_pdf(pdf, signer, destino, config)


def _render(saida, largura_px=687):
    pagina = fitz.open(saida)[0]
    [widget] = list(pagina.widgets())
    zoom = largura_px / widget.rect.width
    pix = pagina.get_pixmap(clip=widget.rect, matrix=fitz.Matrix(zoom, zoom))
    return widget.rect, Image.frombytes("RGB", (pix.width, pix.height), pix.samples).convert("L")


def _caixa_texto(imagem):
    return ImageChops.invert(imagem).point(lambda v: 255 if v > 100 else 0).getbbox()


def test_campo_segue_a_proporcao_da_imagem(pdf_simples, signer_rsa, config_base, tmp_path):
    saida = _assinar(pdf_simples, signer_rsa, config_base, _fundo(tmp_path), CAMPOS, tmp_path / "o")
    rect, _ = _render(saida)
    assert rect.width == pytest.approx(250, abs=0.5)
    assert rect.width / rect.height == pytest.approx(687 / 246, rel=0.01)
    # modo manual: a borda de cima continua onde estava (y + altura configurada)
    altura_pagina = fitz.open(saida)[0].rect.height
    assert altura_pagina - rect.y0 == pytest.approx(500 + 100, abs=0.6)


def test_dados_do_certificado_sao_texto_vetorial(pdf_simples, signer_rsa, config_base, tmp_path):
    saida = _assinar(pdf_simples, signer_rsa, config_base, _fundo(tmp_path), CAMPOS, tmp_path / "o")

    with pikepdf.open(saida) as pdf:
        aparencia = pdf.pages[0].Annots[0].AP.N
        conteudo = aparencia.read_bytes()
        fundo = next(iter(aparencia.Resources.XObject.values())) if "/XObject" in aparencia.Resources else None
    # O texto esta no fluxo de conteudo (operadores Tf/TJ), nao so na imagem.
    todos = conteudo + (fundo.read_bytes() if fundo is not None and fundo.get("/Subtype") == "/Form" else b"")
    assert b"/FCarimbo" in todos and b"TJ" in todos


def test_texto_na_mesma_posicao_do_editor(pdf_simples, signer_rsa, config_base, tmp_path):
    saida = _assinar(pdf_simples, signer_rsa, config_base, _fundo(tmp_path), CAMPOS, tmp_path / "o")
    _, vetorial = _render(saida)

    referencia = assinatura._aplicar_campos_certificado(
        Image.open(_fundo(tmp_path, nome="ref.png")).convert("RGBA"), CAMPOS, "FULANO DE TAL", {}, None
    ).convert("L").resize(vetorial.size)

    a, b = _caixa_texto(vetorial), _caixa_texto(referencia)
    _mesma_posicao(a, b)


def _mesma_posicao(a, b):
    """Topo, esquerda e base iguais (3 px); largura com folga de 2%, pois o
    PDF aplica o kerning da fonte (pares como "11") e o Pillow nao."""
    assert abs(a[0] - b[0]) <= 3 and abs(a[1] - b[1]) <= 3 and abs(a[3] - b[3]) <= 3, (a, b)
    assert abs((a[2] - a[0]) - (b[2] - b[0])) <= max(3, 0.02 * (b[2] - b[0])), (a, b)


def test_imagem_em_resolucao_maior_mantem_o_layout(pdf_simples, signer_rsa, config_base, tmp_path):
    campos = dict(CAMPOS, largura_base=687)
    normal = _assinar(pdf_simples, signer_rsa, config_base, _fundo(tmp_path), campos, tmp_path / "a")
    alta = _assinar(pdf_simples, signer_rsa, config_base,
                    _fundo(tmp_path, 687 * 3, 246 * 3, "fundo3x.png"), campos, tmp_path / "b")

    a, b = _caixa_texto(_render(normal)[1]), _caixa_texto(_render(alta)[1])
    assert all(abs(x - y) <= 3 for x, y in zip(a, b)), (a, b)


def test_sem_fonte_usa_imagem_em_alta_resolucao(pdf_simples, signer_rsa, config_base, tmp_path, monkeypatch):
    monkeypatch.setattr(assinatura, "_estilo_texto_vetorial", lambda *a, **k: None)
    saida = _assinar(pdf_simples, signer_rsa, config_base, _fundo(tmp_path), CAMPOS, tmp_path / "o")
    with pikepdf.open(saida) as pdf:
        imagens = [
            obj for obj in pdf.objects
            if isinstance(obj, pikepdf.Stream) and obj.get("/Subtype") == "/Image"
        ]
        larguras = [int(img.Width) for img in imagens]
    assert max(larguras) == 687 * assinatura.ESCALA_RASTER


def test_fonte_convertida_para_1000_unidades():
    from fontTools.ttLib import TTFont

    original = assinatura._caminho_fonte("Arial", True)
    convertida = assinatura._fonte_para_pdf(original)
    with TTFont(convertida) as fonte:
        assert fonte["head"].unitsPerEm == 1000


def test_textos_fixos_vetoriais_com_sublinhado(pdf_simples, signer_rsa, config_base, tmp_path):
    campos = dict(CAMPOS, textos_fixos=[
        {"texto": "Assinado por:", "x": 20, "y": 10, "tamanho": 16, "sublinhado": True, "cor": "#000000"},
        {"texto": "https://validar.iti.gov.br/", "x": 20, "y": 210, "tamanho": 14, "cor": "#000000"},
    ])
    saida = _assinar(pdf_simples, signer_rsa, config_base, _fundo(tmp_path), campos, tmp_path / "o")

    with pikepdf.open(saida) as pdf:
        conteudo = pdf.pages[0].Annots[0].AP.N.read_bytes()
    assert conteudo.count(b"TJ") == 4          # 2 linhas de dados + 2 textos fixos
    assert b" re f" in conteudo                 # sublinhado desenhado como retangulo

    _, vetorial = _render(saida)
    referencia = assinatura._aplicar_campos_certificado(
        Image.open(_fundo(tmp_path, nome="ref.png")).convert("RGBA"), campos, "FULANO DE TAL", {}, None
    ).convert("L").resize(vetorial.size)
    a, b = _caixa_texto(vetorial), _caixa_texto(referencia)
    _mesma_posicao(a, b)


def test_fonte_instalada_qualquer_familia(monkeypatch, tmp_path):
    arquivo = tmp_path / "ariblk.ttf"
    arquivo.write_bytes(b"")
    monkeypatch.setattr(assinatura, "_INDICE_FONTES_WINDOWS", {"arialblack": str(arquivo)})
    # Arial Black nao tem variacao negrito: usa o arquivo da familia.
    assert assinatura._caminho_fonte("Arial Black", True) == str(arquivo)
    assert assinatura._caminho_fonte("Arial Black", False) == str(arquivo)
