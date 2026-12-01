"""Nucleo de assinatura de PDFs: carimbo visual, posicionamento e gravacao."""

import os
import re
from datetime import datetime
from pathlib import Path

import fitz
from PIL import Image, ImageDraw, ImageFont

from pyhanko.pdf_utils import layout
from pyhanko.pdf_utils.images import PdfImage
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.sign import fields, signers, timestamps
from pyhanko.sign.general import SigningError
from pyhanko.pdf_utils.content import PdfContent, ResourceType
from pyhanko.pdf_utils.generic import pdf_name
from pyhanko.stamp.static import StaticStampStyle

import politica_icp
from config_manager import carregar_config, normalizar_assinatura
from pdf_utils import normalizar_pdf


PREFIXO_CAMPO_ASSINATURA = "Assinatura"
MODELOS_INTERNOS_VALIDOS = (1, 2)
TAMANHO_MODELO_INTERNO = (900, 280)
# Quando o texto precisa ser desenhado na imagem (sem fonte TrueType
# disponivel ou nos modelos internos), desenha em resolucao 3x maior.
ESCALA_RASTER = 3


class ErroAssinatura(Exception):
    """Erro de regra de negocio: nao adianta reparar o PDF e tentar de novo."""


# Antecedencia do aviso de vencimento do certificado.
DIAS_AVISO_VENCIMENTO = 30


def validade_certificado(cert):
    """(inicio, fim) da validade do certificado (asn1crypto), em UTC."""
    validade = cert["tbs_certificate"]["validity"]
    return validade["not_before"].native, validade["not_after"].native


def dias_para_vencer(cert, agora=None):
    """Dias inteiros que faltam para o certificado vencer (negativo: vencido)."""
    from datetime import timezone

    agora = agora or datetime.now(timezone.utc)
    _inicio, fim = validade_certificado(cert)
    return (fim - agora).days


def verificar_validade_certificado(cert, agora=None):
    """Impede assinar com certificado vencido ou ainda nao valido."""
    from datetime import timezone

    agora = agora or datetime.now(timezone.utc)
    inicio, fim = validade_certificado(cert)
    if agora > fim:
        raise ErroAssinatura(
            f"O certificado venceu em {fim.astimezone().strftime('%d/%m/%Y')}. "
            "Assinaturas feitas com ele nao sao validas. Renove o certificado."
        )
    if agora < inicio:
        raise ErroAssinatura(
            "O certificado so passa a valer em "
            f"{inicio.astimezone().strftime('%d/%m/%Y %H:%M')}."
        )


def _nome_saida_unico(caminho_base):
    caminho_base = Path(caminho_base)

    if not caminho_base.exists():
        return caminho_base

    for indice in range(1, 1000):
        candidato = caminho_base.with_name(
            f"{caminho_base.stem}_{indice}{caminho_base.suffix}"
        )

        if not candidato.exists():
            return candidato

    raise ErroAssinatura(
        f"Nao foi possivel gerar um nome de saida livre para {caminho_base}"
    )


_ARQUIVOS_FONTE = {
    "arial": ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"),
    "segoeui": ("segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf", "segoeuiz.ttf"),
    "calibri": ("calibri.ttf", "calibrib.ttf", "calibrii.ttf", "calibriz.ttf"),
    "timesnewroman": ("times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf"),
    "couriernew": ("cour.ttf", "courbd.ttf", "couri.ttf", "courbi.ttf"),
}

# Equivalentes livres (mesmas medidas), usados fora do Windows.
_ARQUIVOS_FONTE_LIVRE = {
    "arial": ("LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf",
              "LiberationSans-Italic.ttf", "LiberationSans-BoldItalic.ttf"),
    "timesnewroman": ("LiberationSerif-Regular.ttf", "LiberationSerif-Bold.ttf",
                      "LiberationSerif-Italic.ttf", "LiberationSerif-BoldItalic.ttf"),
    "couriernew": ("LiberationMono-Regular.ttf", "LiberationMono-Bold.ttf",
                   "LiberationMono-Italic.ttf", "LiberationMono-BoldItalic.ttf"),
}


def _pastas_fontes():
    pastas = []
    windir = os.environ.get("WINDIR") or os.environ.get("SystemRoot")
    if windir:
        pastas.append(Path(windir) / "Fonts")
    local = os.environ.get("LOCALAPPDATA")
    if local:
        pastas.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
    pastas += [
        Path(r"C:\Windows\Fonts"),
        Path("/usr/share/fonts/truetype/liberation"),
        Path("/usr/share/fonts/truetype/liberation2"),
        Path("/usr/share/fonts/truetype/dejavu"),
    ]
    return pastas


def _indice_estilo(negrito, italico):
    return {(False, False): 0, (True, False): 1, (False, True): 2, (True, True): 3}[
        (bool(negrito), bool(italico))
    ]


_INDICE_FONTES_WINDOWS = None


def _chave_fonte(nome):
    return re.sub(r"[^a-z0-9]", "", (nome or "").lower())


def _fontes_instaladas_windows():
    """
    Nome -> arquivo das fontes instaladas no Windows (registro do sistema e
    do usuario), ex.: "arialblack" -> C:\\Windows\\Fonts\\ariblk.ttf.
    Permite usar qualquer fonte escolhida no editor, nao so as conhecidas.
    """
    global _INDICE_FONTES_WINDOWS
    if _INDICE_FONTES_WINDOWS is not None:
        return _INDICE_FONTES_WINDOWS

    indice = {}
    try:
        import winreg
    except ImportError:
        _INDICE_FONTES_WINDOWS = indice
        return indice

    chave_registro = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"
    pastas = [p for p in _pastas_fontes() if p.is_dir()]
    for raiz in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(raiz, chave_registro) as chave:
                quantidade = winreg.QueryInfoKey(chave)[1]
                for posicao in range(quantidade):
                    nome, arquivo, _ = winreg.EnumValue(chave, posicao)
                    if not str(arquivo).lower().endswith((".ttf", ".otf")):
                        continue  # colecoes (.ttc) nao sao suportadas no PDF
                    caminho = Path(arquivo)
                    if not caminho.is_absolute():
                        caminho = next(
                            (pasta / arquivo for pasta in pastas if (pasta / arquivo).is_file()),
                            None,
                        )
                    if caminho is None or not caminho.is_file():
                        continue
                    nome_limpo = re.sub(r"\s*\((TrueType|OpenType)\)\s*$", "", nome, flags=re.I)
                    indice.setdefault(_chave_fonte(nome_limpo), str(caminho))
        except OSError:
            continue

    _INDICE_FONTES_WINDOWS = indice
    return indice


def _fonte_instalada(familia, negrito, italico):
    """Procura a familia/estilo entre as fontes instaladas do Windows."""
    indice = _fontes_instaladas_windows()
    if not indice:
        return None
    base = _chave_fonte(familia)
    if negrito and italico:
        estilos = ["bolditalic", "bold", "italic", ""]
    elif negrito:
        estilos = ["bold", ""]
    elif italico:
        estilos = ["italic", ""]
    else:
        estilos = ["", "regular"]
    for estilo in estilos:
        caminho = indice.get(base + estilo)
        if caminho:
            return caminho
    return None


def _caminho_fonte(familia="Arial", negrito=False, italico=False):
    """Caminho do arquivo TrueType da familia/estilo pedidos, ou None."""
    chave = (familia or "Arial").lower().replace(" ", "")
    indice = _indice_estilo(negrito, italico)
    candidatos = []

    if chave not in _ARQUIVOS_FONTE:
        instalada = _fonte_instalada(familia, negrito, italico)
        if instalada:
            return instalada

    for tabela in (_ARQUIVOS_FONTE, _ARQUIVOS_FONTE_LIVRE):
        arquivos = tabela.get(chave)
        if arquivos:
            candidatos += [arquivos[indice], arquivos[1 if negrito else 0], arquivos[0]]
    if chave not in _ARQUIVOS_FONTE:
        candidatos.append(f"{familia}.ttf")
    # Ultimo recurso: Arial (ou equivalente) no mesmo estilo.
    candidatos += [
        _ARQUIVOS_FONTE["arial"][indice],
        _ARQUIVOS_FONTE_LIVRE["arial"][indice],
        "DejaVuSans-Bold.ttf" if negrito else "DejaVuSans.ttf",
    ]

    for pasta in _pastas_fontes():
        for nome in candidatos:
            caminho = pasta / nome
            if caminho.is_file():
                return str(caminho)
    return None


def _fonte_para_pdf(caminho):
    """
    O pyHanko grava a largura dos caracteres supondo fontes com 1000
    unidades por em; Arial, Calibri etc. usam 2048, o que espalha as letras.
    Gera (uma vez) uma copia da fonte convertida para 1000 unidades.
    """
    from fontTools.ttLib import TTFont

    with TTFont(caminho, lazy=True) as fonte:
        unidades = fonte["head"].unitsPerEm
    if unidades == 1000:
        return caminho

    import tempfile
    from fontTools.ttLib.scaleUpem import scale_upem

    pasta = Path(tempfile.gettempdir()) / "AssinadorPDF_fontes"
    pasta.mkdir(parents=True, exist_ok=True)
    origem = Path(caminho)
    destino = pasta / f"{origem.stem}_{int(origem.stat().st_mtime)}_1000.ttf"

    if not destino.exists():
        fonte = TTFont(caminho)
        scale_upem(fonte, 1000)
        temporario = destino.with_name(destino.name + f".{os.getpid()}.tmp")
        fonte.save(temporario)
        os.replace(temporario, destino)

    return str(destino)


def _fonte(tamanho, familia="Arial", negrito=False, italico=False):
    caminho = _caminho_fonte(familia, negrito, italico)
    if caminho:
        try:
            return ImageFont.truetype(caminho, tamanho)
        except OSError:
            pass
    return ImageFont.load_default(size=tamanho)


def _extrair_documento(nome_assinante, subject_native):
    candidatos = [
        nome_assinante,
        str(subject_native.get("serial_number", "")),
        str(subject_native.get("common_name", "")),
    ]

    for texto in candidatos:
        numeros = re.findall(r"\d{11,14}", texto or "")
        if numeros:
            return numeros[-1]

    return ""


def _formatar_data_certificado(signing_cert, campo):
    if not signing_cert:
        return ""

    try:
        valor = signing_cert["tbs_certificate"]["validity"][campo].native
        return valor.strftime("%d/%m/%Y") if valor else ""
    except Exception:
        return ""


def _emitido_por(signing_cert):
    if not signing_cert:
        return ""

    try:
        issuer = signing_cert.issuer.native
        return (
            issuer.get("common_name")
            or issuer.get("organization_name")
            or signing_cert.issuer.human_friendly
            or ""
        )
    except Exception:
        return ""


def _rotulo_campo(chave):
    rotulos = {
        "nome": "Nome do assinante",
        "documento": "CPF/CNPJ",
        "emissor": "Emitido por",
        "validade": "Validade do certificado",
        "data_assinatura": "Data da assinatura",
    }
    return rotulos.get(chave, chave)


def _normalizar_elementos(campos, largura, altura):
    if isinstance(campos, dict):
        campos = campos.get("elementos", [])

    elementos = []

    for indice, campo in enumerate(campos or []):
        if isinstance(campo, dict):
            chave = campo.get("campo", "nome")
            elementos.append({
                "campo": chave,
                "rotulo": campo.get("rotulo") or _rotulo_campo(chave),
                "x": int(campo.get("x", max(18, int(largura * 0.045)))),
                "y": int(campo.get("y", max(18, altura - 95 + indice * 28))),
                "tamanho": int(campo.get("tamanho", max(16, int(altura * 0.075)))),
            })
        else:
            chave = str(campo)
            elementos.append({
                "campo": chave,
                "rotulo": _rotulo_campo(chave),
                "x": max(18, int(largura * 0.045)),
                "y": max(18, altura - 95 + indice * 28),
                "tamanho": max(16, int(altura * 0.075)),
            })

    return elementos


def _normalizar_bloco(campos, largura, altura):
    elementos = _normalizar_elementos(campos, largura, altura)
    tamanho_padrao = max(16, int(altura * 0.075))
    x_padrao = max(18, int(largura * 0.045))
    y_padrao = max(18, altura - 95)

    if isinstance(campos, dict):
        return {
            "x": int(campos.get("x", x_padrao)),
            "y": int(campos.get("y", y_padrao)),
            "espacamento": int(campos.get("espacamento", max(6, int(tamanho_padrao * 0.35)))),
            "fonte": campos.get("fonte", "Arial"),
            "cor": campos.get("cor", "#0f172a"),
            "tamanho": int(campos.get("tamanho", tamanho_padrao)),
            "negrito": bool(campos.get("negrito", True)),
            "italico": bool(campos.get("italico", False)),
            "elementos": elementos,
        }

    if elementos:
        x_padrao = elementos[0].get("x", x_padrao)
        y_padrao = elementos[0].get("y", y_padrao)
        tamanho_padrao = elementos[0].get("tamanho", tamanho_padrao)

    return {
        "x": x_padrao,
        "y": y_padrao,
        "espacamento": max(6, int(tamanho_padrao * 0.35)),
        "fonte": "Arial",
        "cor": "#0f172a",
        "tamanho": tamanho_padrao,
        "negrito": True,
        "italico": False,
        "elementos": [
            {
                "campo": item.get("campo", "nome"),
                "rotulo": item.get("rotulo") or _rotulo_campo(item.get("campo", "nome")),
            }
            for item in elementos
        ],
    }


def _cor_hex_para_rgb(cor):
    texto = (cor or "#0f172a").strip().lstrip("#")

    if len(texto) != 6:
        texto = "0f172a"

    try:
        return tuple(int(texto[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return (15, 23, 42)


# ---------------------------------------------------------------------------
# Textos fixos do carimbo ("Assinado por:", aviso do validar.iti etc.)
# ---------------------------------------------------------------------------

COR_TEXTO_CLARO = "#ffffff"
COR_TEXTO_ESCURO = "#1e293b"


def normalizar_textos_fixos(campos):
    """Lista de textos fixos do modelo, com todos os atributos preenchidos."""
    if not isinstance(campos, dict):
        return []
    textos = []
    for item in campos.get("textos_fixos") or []:
        if not isinstance(item, dict) or not str(item.get("texto", "")).strip():
            continue
        textos.append({
            "texto": str(item.get("texto")),
            "x": float(item.get("x", 20)),
            "y": float(item.get("y", 20)),
            "tamanho": max(1.0, float(item.get("tamanho", 20))),
            "fonte": item.get("fonte") or campos.get("fonte") or "Arial",
            "cor": item.get("cor") or campos.get("cor") or COR_TEXTO_ESCURO,
            "negrito": bool(item.get("negrito", False)),
            "italico": bool(item.get("italico", False)),
            "sublinhado": bool(item.get("sublinhado", False)),
        })
    return textos


def _metricas_fonte(caminho_fonte, tamanho):
    """Ascendente, posicao e espessura do sublinhado (em px) para `tamanho`."""
    ascendente = tamanho * 0.9
    posicao, espessura = tamanho * 0.1, max(1.0, tamanho * 0.07)
    if not caminho_fonte:
        return ascendente, posicao, espessura
    try:
        ascendente = ImageFont.truetype(caminho_fonte, 1000).getmetrics()[0] * tamanho / 1000.0
    except OSError:
        pass
    try:
        from fontTools.ttLib import TTFont

        with TTFont(caminho_fonte, lazy=True) as fonte:
            unidades = float(fonte["head"].unitsPerEm)
            post = fonte["post"]
            posicao = -post.underlinePosition * tamanho / unidades
            espessura = max(0.5, post.underlineThickness * tamanho / unidades)
    except Exception:
        pass
    return ascendente, posicao, espessura


def desenhar_textos_fixos(imagem, textos, escala=1):
    """Desenha os textos fixos numa imagem (pre-visualizacao e modo raster)."""
    if not textos:
        return imagem
    draw = ImageDraw.Draw(imagem)
    for item in textos:
        tamanho = item["tamanho"] * escala
        caminho = _caminho_fonte(item["fonte"], item["negrito"], item["italico"])
        fonte = _fonte(max(1, round(tamanho)), item["fonte"], item["negrito"], item["italico"])
        x, y = item["x"] * escala, item["y"] * escala
        cor = _cor_hex_para_rgb(item["cor"])
        draw.text((x, y), item["texto"], fill=cor, font=fonte)
        if item["sublinhado"]:
            ascendente, posicao, espessura = _metricas_fonte(caminho, tamanho)
            largura = draw.textlength(item["texto"], font=fonte)
            topo = y + ascendente + posicao - espessura / 2
            draw.rectangle((x, topo, x + largura, topo + espessura), fill=cor)
    return imagem


def cor_de_contraste(imagem, caixa):
    """Branco sobre fundo escuro, grafite sobre fundo claro."""
    largura, altura = imagem.size
    x0, y0, x1, y1 = caixa
    caixa = (
        max(0, int(x0)), max(0, int(y0)),
        min(largura, int(x1)), min(altura, int(y1)),
    )
    if caixa[2] <= caixa[0] or caixa[3] <= caixa[1]:
        return COR_TEXTO_ESCURO
    regiao = imagem.convert("RGBA").crop(caixa)
    fundo = Image.new("RGBA", regiao.size, (255, 255, 255, 255))  # pagina branca
    cinza = Image.alpha_composite(fundo, regiao).convert("L")
    histograma = cinza.histogram()
    media = sum(i * n for i, n in enumerate(histograma)) / max(1, sum(histograma))
    return COR_TEXTO_CLARO if media < 150 else COR_TEXTO_ESCURO


def _bloco_na_escala(campos, largura, altura):
    """
    Normaliza o bloco de campos para uma imagem de `largura` pixels.

    As posicoes e tamanhos do bloco sao medidos em pixels da imagem em que
    o modelo foi configurado ("largura_base"). Se a imagem for trocada por
    outra de resolucao maior, tudo e reescalado na mesma proporcao.
    """
    bloco = _normalizar_bloco(campos, largura, altura)
    base = campos.get("largura_base") if isinstance(campos, dict) else None

    try:
        fator = largura / float(base) if base else 1.0
    except (TypeError, ValueError, ZeroDivisionError):
        fator = 1.0

    textos = normalizar_textos_fixos(campos)

    if abs(fator - 1.0) > 1e-6:
        for chave in ("x", "y", "tamanho", "espacamento"):
            bloco[chave] = bloco.get(chave, 0) * fator
        for item in textos:
            for chave in ("x", "y", "tamanho"):
                item[chave] *= fator

    bloco["textos_fixos"] = textos
    return bloco


def _valores_certificado(nome_assinante, subject_native, signing_cert):
    return {
        "nome": nome_assinante,
        "documento": _extrair_documento(nome_assinante, subject_native),
        "emissor": _emitido_por(signing_cert),
        "validade": _formatar_data_certificado(signing_cert, "not_after"),
        "data_assinatura": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
    }


def _linhas_campos(bloco, valores):
    """Uma linha por elemento; elemento sem valor vira linha vazia."""
    linhas = []
    for elemento in bloco.get("elementos", []):
        valor = valores.get(elemento.get("campo"), "")
        rotulo = elemento.get("rotulo", "")
        if not valor:
            linhas.append("")
        else:
            linhas.append(f"{rotulo}: {valor}" if rotulo else valor)
    while linhas and not linhas[-1]:
        linhas.pop()
    return linhas


def _desenhar_linhas(imagem, bloco, linhas, escala=1):
    """Desenha as linhas na imagem (usado quando nao ha texto vetorial)."""
    draw = ImageDraw.Draw(imagem)
    tamanho = bloco.get("tamanho", 20) * escala
    fonte = _fonte(
        max(1, round(tamanho)),
        bloco.get("fonte", "Arial"),
        bloco.get("negrito", True),
        bloco.get("italico", False),
    )
    passo = (bloco.get("tamanho", 20) + bloco.get("espacamento", 6)) * escala
    x = bloco.get("x", 20) * escala
    y = bloco.get("y", 20) * escala
    cor = _cor_hex_para_rgb(bloco.get("cor"))

    for indice, linha in enumerate(linhas):
        if linha:
            draw.text((x, y + indice * passo), linha, fill=cor, font=fonte)
    return imagem


def _aplicar_campos_certificado(imagem, campos, nome_assinante, subject_native, signing_cert, escala=1):
    """Versao em imagem (raster) do carimbo personalizado."""
    if not campos:
        return imagem

    largura, altura = imagem.size
    bloco = _bloco_na_escala(campos, largura, altura)
    linhas = _linhas_campos(
        bloco, _valores_certificado(nome_assinante, subject_native, signing_cert)
    )

    if escala != 1:
        imagem = imagem.resize(
            (largura * escala, altura * escala), Image.Resampling.LANCZOS
        )
    else:
        imagem = imagem.copy()

    imagem = _desenhar_linhas(imagem, bloco, linhas, escala)
    return desenhar_textos_fixos(imagem, bloco.get("textos_fixos"), escala)


class _FundoComTexto(PdfContent):
    """
    Conteudo do carimbo: a imagem de fundo e, por cima, as linhas com os
    dados do certificado como TEXTO do PDF (fonte TrueType embutida).

    Tudo e desenhado no sistema de coordenadas da imagem (1 unidade =
    1 pixel do modelo), exatamente como no editor de carimbos; depois o
    carimbo inteiro e escalado de forma uniforme para o tamanho do campo.
    Assim o texto fica nitido em qualquer zoom e nunca e esticado.
    """

    def __init__(self, imagem, linhas, caminho_fonte, bloco):
        largura, altura = imagem.size
        super().__init__(box=layout.BoxConstraints(largura, altura))
        self._imagem = PdfImage(imagem, writer=None)
        self._linhas = linhas
        self._caminho_fonte = caminho_fonte
        self._bloco = bloco
        self._altura = altura

    def set_writer(self, writer):
        super().set_writer(writer)
        self._imagem.set_writer(writer)

    def _motor(self, caminho, motores):
        """Um recurso de fonte por arquivo TrueType usado no carimbo."""
        from pyhanko.pdf_utils.font.opentype import GlyphAccumulatorFactory

        if caminho not in motores:
            nome = f"/FCarimbo{len(motores)}"
            motor = GlyphAccumulatorFactory(caminho).create_font_engine(self.writer)
            self.set_resource(ResourceType.FONT, pdf_name(nome), motor.as_resource())
            motores[caminho] = (nome, motor)
        return motores[caminho]

    def _texto(self, motores, caminho, texto, x, topo, tamanho, cor, sublinhado=False):
        nome, motor = self._motor(caminho, motores)
        motor.font_size = tamanho
        # O editor (Pillow) posiciona o texto pelo topo (ascendente da
        # fonte); no PDF a posicao e a linha de base.
        ascendente, posicao, espessura = _metricas_fonte(caminho, tamanho)
        base = self._altura - (topo + ascendente)
        forma = motor.shape(texto)
        r, g, b = (c / 255.0 for c in _cor_hex_para_rgb(cor))
        partes = [
            b"q %g %g %g rg BT %s %g Tf 1 0 0 1 %g %g Tm %s ET"
            % (r, g, b, nome.encode(), tamanho, x, base, forma.graphics_ops)
        ]
        if sublinhado:
            largura = forma.x_advance * tamanho
            y = base - posicao - espessura / 2
            partes.append(b"%g %g %g %g re f" % (x, y, largura, espessura))
        partes.append(b"Q")
        return b" ".join(partes)

    def render(self):
        operacoes = [self._imagem.render()]
        self.import_resources(self._imagem.resources)
        motores = {}

        bloco = self._bloco
        tamanho = float(bloco.get("tamanho", 20))
        passo = tamanho + float(bloco.get("espacamento", 6))
        x = float(bloco.get("x", 20))
        topo = float(bloco.get("y", 20))

        for indice, linha in enumerate(self._linhas):
            if linha:
                operacoes.append(self._texto(
                    motores, self._caminho_fonte, linha, x, topo + indice * passo,
                    tamanho, bloco.get("cor"),
                ))

        for item in bloco.get("textos_fixos", []):
            caminho = _caminho_fonte(item["fonte"], item["negrito"], item["italico"])
            if not caminho:
                continue
            operacoes.append(self._texto(
                motores, _fonte_para_pdf(caminho), item["texto"], item["x"], item["y"],
                item["tamanho"], item["cor"], item["sublinhado"],
            ))

        return b" ".join(operacoes)


def _estilo_texto_vetorial(imagem, campos, nome_assinante, subject_native, signing_cert):
    """
    Carimbo com os dados do certificado em texto vetorial. Retorna None se
    a fonte TrueType nao estiver disponivel (o chamador usa a versao raster).
    """
    largura_px, altura_px = imagem.size
    bloco = _bloco_na_escala(campos, largura_px, altura_px)
    linhas = _linhas_campos(
        bloco, _valores_certificado(nome_assinante, subject_native, signing_cert)
    )
    if not linhas and not bloco.get("textos_fixos"):
        return _estilo_imagem_sem_borda(imagem)

    caminho_fonte = _caminho_fonte(
        bloco.get("fonte", "Arial"), bloco.get("negrito", True), bloco.get("italico", False)
    )
    if not caminho_fonte:
        return None

    try:
        import importlib

        importlib.import_module("pyhanko.pdf_utils.font.opentype")  # requer uharfbuzz
        caminho_fonte = _fonte_para_pdf(caminho_fonte)
    except Exception:
        return None

    return StaticStampStyle(
        background=_FundoComTexto(imagem, linhas, caminho_fonte, bloco),
        background_opacity=1.0,
        border_width=0,
        background_layout=layout.SimpleBoxLayoutRule(
            x_align=layout.AxisAlignment.ALIGN_MID,
            y_align=layout.AxisAlignment.ALIGN_MID,
            margins=layout.Margins.uniform(0),
            inner_content_scaling=layout.InnerScaling.STRETCH_FILL,
        ),
    )


def _criar_carimbo_interno_sem_borda(modelo, nome_assinante, escala=1):
    largura, altura = TAMANHO_MODELO_INTERNO
    e = escala
    imagem = Image.new("RGBA", (largura * e, altura * e), (255, 255, 255, 0))
    draw = ImageDraw.Draw(imagem)
    data = datetime.now().strftime("%d/%m/%Y %H:%M:%S")

    draw.text((42 * e, 42 * e), "ASSINATURA DIGITAL", fill=(15, 23, 42), font=_fonte(30 * e, negrito=True))

    if modelo == 2:
        linhas = [
            "DOCUMENTO ASSINADO DIGITALMENTE",
            f"Assinante: {nome_assinante}",
            f"Data: {data}",
        ]
    else:
        linhas = [
            "Assinado digitalmente por:",
            nome_assinante,
            f"Data: {data}",
        ]

    y = 94 * e
    for linha in linhas:
        draw.text((42 * e, y), linha, fill=(30, 41, 59), font=_fonte(24 * e))
        y += 44 * e

    return imagem


def _estilo_imagem_sem_borda(imagem):
    return StaticStampStyle(
        background=PdfImage(imagem, writer=None),
        background_opacity=1.0,
        border_width=0,
        background_layout=layout.SimpleBoxLayoutRule(
            x_align=layout.AxisAlignment.ALIGN_MID,
            y_align=layout.AxisAlignment.ALIGN_MID,
            margins=layout.Margins.uniform(0),
            inner_content_scaling=layout.InnerScaling.STRETCH_FILL,
        ),
    )


def proporcao_carimbo(carimbo, modelo_interno=1):
    """Largura / altura da imagem do carimbo (para o campo nao distorcer)."""
    if (carimbo or {}).get("tipo") == "personalizado":
        try:
            with Image.open(carimbo.get("caminho")) as imagem:
                largura, altura = imagem.size
            if largura > 0 and altura > 0:
                return largura / float(altura)
        except Exception:
            pass
    largura, altura = TAMANHO_MODELO_INTERNO
    return largura / float(altura)


def obter_estilo_carimbo(carimbo, modelo_interno, nome_assinante, subject_native,
                         signing_cert=None, largura_pt=250):
    if carimbo.get("tipo") == "personalizado":
        caminho = carimbo.get("caminho")
        if not caminho or not Path(caminho).exists():
            raise ErroAssinatura(
                "O arquivo do carimbo personalizado nao foi encontrado: "
                f"{caminho or '(vazio)'}"
            )

        with Image.open(caminho) as original:
            imagem = original.convert("RGBA")

        campos = carimbo.get("campos", [])
        if not campos:
            return _estilo_imagem_sem_borda(imagem)

        estilo = _estilo_texto_vetorial(
            imagem, campos, nome_assinante, subject_native, signing_cert
        )
        if estilo is not None:
            return estilo

        # Sem fonte TrueType: desenha o texto na imagem, em resolucao maior.
        return _estilo_imagem_sem_borda(
            _aplicar_campos_certificado(
                imagem, campos, nome_assinante, subject_native, signing_cert,
                escala=ESCALA_RASTER,
            )
        )

    if modelo_interno not in MODELOS_INTERNOS_VALIDOS:
        modelo_interno = 1

    return _estilo_imagem_sem_borda(
        _criar_carimbo_interno_sem_borda(modelo_interno, nome_assinante, ESCALA_RASTER)
    )


def ajustar_caixa_a_proporcao(configuracao, proporcao):
    """
    Mantem a largura e calcula a altura pela proporcao da imagem do
    carimbo, para que ele nunca seja esticado. No modo manual, a borda de
    cima continua no mesmo lugar.
    """
    configuracao = dict(configuracao)
    largura = float(configuracao["largura"])
    altura_antiga = float(configuracao["altura"])
    altura_nova = largura / proporcao

    configuracao["altura"] = altura_nova
    if configuracao.get("modo") != "termo":
        configuracao["y"] = float(configuracao["y"]) + altura_antiga - altura_nova
    return configuracao


def _carimbo_e_modelo(config):
    carimbo = config.get("carimbo_selecionado") or {}
    modelo = carimbo.get("modelo", config.get("modelo_carimbo", 1))

    try:
        modelo = int(modelo)
    except (TypeError, ValueError):
        modelo = 1

    return carimbo, modelo


def localizar_posicao_por_termo(caminho_pdf, configuracao):
    termo = (configuracao.get("termo") or "").strip()

    if not termo:
        raise ErroAssinatura("Modo por termo selecionado, mas nenhum termo foi informado.")

    largura = configuracao["largura"]
    altura = configuracao["altura"]
    posicao = configuracao.get("posicao_termo", "abaixo")
    desloc_x = configuracao.get("deslocamento_x", 0)
    desloc_y = configuracao.get("deslocamento_y", 8)

    with fitz.open(caminho_pdf) as doc:
        for page_index, page in enumerate(doc):
            ocorrencias = page.search_for(termo)

            if not ocorrencias:
                continue

            rect = ocorrencias[0]
            page_rect = page.rect

            if posicao == "acima":
                x = rect.x0
                y_top = rect.y0 - altura
            elif posicao == "direita":
                x = rect.x1
                y_top = rect.y0
            elif posicao == "esquerda":
                x = rect.x0 - largura
                y_top = rect.y0
            elif posicao == "centralizado":
                x = rect.x0 + (rect.width - largura) / 2
                y_top = rect.y1
            else:
                x = rect.x0
                y_top = rect.y1

            x += desloc_x
            y_top += desloc_y

            x = max(0, min(x, page_rect.width - largura))
            y_top = max(0, min(y_top, page_rect.height - altura))
            y_pdf = page_rect.height - y_top - altura

            return {
                "pagina": page_index + 1,
                "x": int(round(x)),
                "y": int(round(y_pdf)),
            }

    raise ErroAssinatura(f"Termo de assinatura nao encontrado no PDF: {termo}")


def _resolver_posicao(caminho_pdf, configuracao):
    if configuracao.get("modo") == "termo":
        return localizar_posicao_por_termo(caminho_pdf, configuracao)

    pagina = int(configuracao.get("pagina", 1) or 1)

    try:
        with fitz.open(caminho_pdf) as doc:
            total_paginas = doc.page_count
    except Exception:
        total_paginas = None

    if total_paginas is not None and not 1 <= pagina <= total_paginas:
        raise ErroAssinatura(
            f"A assinatura esta configurada para a pagina {pagina}, "
            f"mas o PDF tem {total_paginas} pagina(s)."
        )

    return {
        "pagina": pagina,
        "x": configuracao["x"],
        "y": configuracao["y"],
    }


def pdf_possui_assinaturas(caminho_pdf):
    """Indica se o PDF ja contem assinaturas digitais (campos assinados)."""
    try:
        with fitz.open(caminho_pdf) as doc:
            # Bit 1 de /SigFlags = SignaturesExist
            return bool(doc.get_sigflags() > 0 and doc.get_sigflags() & 1)
    except Exception:
        return False


def _nome_campo_livre(writer):
    existentes = {
        nome for nome, _valor, _ref in fields.enumerate_sig_fields(writer)
    }

    indice = 1
    while f"{PREFIXO_CAMPO_ASSINATURA}{indice}" in existentes:
        indice += 1

    return f"{PREFIXO_CAMPO_ASSINATURA}{indice}"


def _dados_assinante(signer):
    try:
        subject_native = signer.signing_cert.subject.native
        nome = subject_native.get("common_name") or "Assinante"
        if ":" in nome:
            nome = nome.split(":")[0]
        return nome, subject_native
    except Exception:
        return "Assinante", {}


def _criar_timestamper(config):
    url = (config.get("url_carimbo_tempo") or "").strip()

    if not url:
        return None

    return timestamps.HTTPTimeStamper(url, timeout=15)


def _preparar_politica(config, signer):
    """Escolhe a politica ICP-Brasil e confere se o certificado a atende."""
    padrao = politica_icp.normalizar_padrao(config.get("padrao_assinatura"))
    usa_tsa = bool((config.get("url_carimbo_tempo") or "").strip())
    politica = politica_icp.escolher_politica(padrao, usa_tsa)

    try:
        politica_icp.verificar_politica_vigente(politica)
        if politica is not None:
            politica_icp.verificar_chave(signer.signing_cert)
    except ValueError as erro:
        raise ErroAssinatura(str(erro)) from erro

    return padrao, politica


def _gravar_assinatura(caminho_pdf, signer, destino, posicao, configuracao, estilo, config):
    nome_assinante, _subject = _dados_assinante(signer)
    padrao, politica = _preparar_politica(config, signer)
    largura = configuracao["largura"]
    altura = configuracao["altura"]
    x, y = posicao["x"], posicao["y"]
    temporario = destino.with_name(f"{destino.name}.parcial")

    try:
        with open(caminho_pdf, "rb") as entrada:
            writer = IncrementalPdfFileWriter(entrada, strict=False)
            nome_campo = _nome_campo_livre(writer)

            metadata = signers.PdfSignatureMetadata(
                field_name=nome_campo,
                reason=config.get("motivo_assinatura") or "Assinado digitalmente",
                location=config.get("local_assinatura") or "Brasil",
                name=nome_assinante,
                subfilter=politica_icp.subfiltro(padrao),
                md_algorithm="sha256",
                cades_signed_attr_spec=politica_icp.especificacao_atributos(politica),
            )

            pdf_signer = signers.PdfSigner(
                signature_meta=metadata,
                signer=signer,
                timestamper=_criar_timestamper(config),
                stamp_style=estilo,
                new_field_spec=fields.SigFieldSpec(
                    sig_field_name=nome_campo,
                    on_page=max(0, posicao["pagina"] - 1),
                    box=(x, y, x + largura, y + altura),
                ),
            )

            with open(temporario, "wb") as saida, \
                    politica_icp.dicionario_assinatura(padrao):
                pdf_signer.sign_pdf(writer, output=saida)

        os.replace(temporario, destino)
    except BaseException:
        try:
            temporario.unlink(missing_ok=True)
        except OSError:
            pass
        raise

    return str(destino)


def _erro_nao_estrutural(erro):
    """Erros em que reparar o PDF nao resolve (certificado, disco, regra)."""
    return isinstance(erro, (ErroAssinatura, SigningError, OSError))


def assinar_pdf(caminho_pdf, signer, pasta_saida=None, config=None):
    """
    Assina um PDF e retorna o caminho do arquivo assinado.

    Se a gravacao falhar por um problema estrutural do PDF, o documento e
    reparado (pikepdf) e a assinatura e tentada novamente -- exceto quando
    o PDF ja possui assinaturas, pois a reparacao reescreve o arquivo e
    invalidaria as assinaturas existentes.
    """
    config = config if config is not None else carregar_config()
    configuracao = normalizar_assinatura(config.get("assinatura"))
    caminho_original = Path(caminho_pdf)

    pasta = Path(pasta_saida) if pasta_saida else caminho_original.parent
    pasta.mkdir(parents=True, exist_ok=True)
    destino = _nome_saida_unico(pasta / f"{caminho_original.stem}_assinado.pdf")

    verificar_validade_certificado(signer.signing_cert)
    _preparar_politica(config, signer)
    nome_assinante, subject_native = _dados_assinante(signer)
    carimbo, modelo = _carimbo_e_modelo(config)
    configuracao = ajustar_caixa_a_proporcao(
        configuracao, proporcao_carimbo(carimbo, modelo)
    )
    posicao = _resolver_posicao(caminho_original, configuracao)
    estilo = obter_estilo_carimbo(
        carimbo, modelo, nome_assinante, subject_native, signer.signing_cert,
        largura_pt=configuracao["largura"],
    )

    try:
        return _gravar_assinatura(
            caminho_original, signer, destino, posicao, configuracao, estilo, config
        )
    except timestamps.TimestampRequestError as erro:
        raise ErroAssinatura(
            "Nao foi possivel obter o carimbo do tempo em "
            f"{config.get('url_carimbo_tempo')}. Verifique o endereco e a conexao, "
            f"ou deixe o campo em branco. Detalhe: {erro}"
        ) from erro
    except Exception as erro_original:
        if _erro_nao_estrutural(erro_original):
            raise

        if pdf_possui_assinaturas(caminho_original):
            raise ErroAssinatura(
                "O PDF ja possui assinatura digital e nao pode ser assinado como "
                "esta. Ele nao foi reparado automaticamente para nao invalidar "
                f"as assinaturas existentes. Detalhe: {erro_original}"
            ) from erro_original

        try:
            pdf_corrigido = normalizar_pdf(caminho_original)
        except Exception:
            raise erro_original

        try:
            return _gravar_assinatura(
                pdf_corrigido, signer, destino, posicao, configuracao, estilo, config
            )
        finally:
            try:
                os.remove(pdf_corrigido)
            except OSError:
                pass
