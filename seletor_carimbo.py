import base64
import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont, QPixmap
from PyQt6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QFileDialog,
    QFontComboBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from assinatura import (
    COR_TEXTO_ESCURO,
    cor_de_contraste,
    desenhar_textos_fixos,
    normalizar_textos_fixos,
)
from config_manager import (
    ARQUIVO_CONFIG,
    adicionar_carimbo_personalizado,
    atualizar_carimbo_personalizado,
    carregar_config,
    definir_carimbo_selecionado,
    obter_carimbo_selecionado,
    obter_carimbos_personalizados,
    remover_carimbo_personalizado,
    salvar_config,
)
from window_state import (
    configurar_janela_com_estado,
    criar_botao_maximizar,
    salvar_estado_janela,
    atualizar_texto_botao,
)


MODELOS_INTERNOS = [
    (1, "Modelo 1", "Assinado por Nome / Data"),
    (2, "Modelo 2", "Doc Assinado / Assinante / Data"),
]

EXTENSOES_IMAGEM = {".png", ".jpg", ".jpeg", ".bmp"}
VERSAO_LAYOUT_MODELO_FUNDO = 4
# Layout padrao dos modelos da pasta, medido em imagens de 1376 px de
# largura ("largura_base"); em outra resolucao tudo e reescalado.
LARGURA_BASE_MODELO_FUNDO = 1376
LAYOUT_MODELO_FUNDO = {
    "x": 110,
    "y": 100,
    "tamanho": 40,
    "espacamento": 14,
    "fonte": "Arial",
    "negrito": True,
    "italico": False,
    "largura_base": LARGURA_BASE_MODELO_FUNDO,
}
TEXTOS_FIXOS_PADRAO = [
    {"texto": "Assinado por:", "x": 40, "y": 30, "tamanho": 28, "sublinhado": True},
    {"texto": "A conformidade com a assinatura pode ser verificada em:",
     "x": 40, "y": 268, "tamanho": 25},
    {"texto": "https://validar.iti.gov.br/", "x": 40, "y": 300, "tamanho": 25},
]
NOMES_MODELOS_OBSOLETOS = {
    "Modelo 3 - Simples sem borda",
    "Modelo 4 - Certificado sem borda",
    "Modelo 5 - Completo sem borda",
}

EXTENSAO_MODELO = "Modelo de Carimbo (*.carimbo.json)"

CAMPOS_CERTIFICADO = [
    ("nome", "Nome do assinante"),
    ("data_assinatura", "Data e Hora"),
]


def nome_carimbo(carimbo):
    if carimbo.get("tipo") == "personalizado":
        if carimbo.get("nome"):
            return carimbo.get("nome")

        caminho = Path(carimbo.get("caminho", ""))
        return caminho.stem if caminho.name else "Carimbo personalizado"

    modelo = int(carimbo.get("modelo", 1))
    for item_modelo, nome, descricao in MODELOS_INTERNOS:
        if item_modelo == modelo:
            return f"{nome} - {descricao}"

    return "Modelo de carimbo"


def _resource_path(*partes):
    base = getattr(sys, "_MEIPASS", None)

    if base:
        return Path(base).joinpath(*partes)

    return Path(__file__).parent.joinpath(*partes)


def _fonte(tamanho, familia="Arial", negrito=False, italico=False):
    # Mesma fonte que sera usada no PDF, para a previa corresponder ao resultado.
    from assinatura import _fonte as fonte_assinatura

    return fonte_assinatura(tamanho, familia, negrito, italico)


def _imagem_modelo_interno(modelo):
    largura, altura = 900, 280
    imagem = Image.new("RGBA", (largura, altura), (255, 255, 255, 0))
    draw = ImageDraw.Draw(imagem)

    draw.text((42, 42), "ASSINATURA DIGITAL", fill=(15, 23, 42), font=_fonte(30, negrito=True))

    if modelo == 2:
        linhas = [
            "DOCUMENTO ASSINADO DIGITALMENTE",
            "Assinante: NOME DO ASSINANTE",
            "Data: 31/07/2026 10:30:00",
        ]
    else:
        linhas = [
            "Assinado digitalmente por:",
            "NOME DO ASSINANTE",
            "Data: 31/07/2026 10:30:00",
        ]

    y = 94
    for linha in linhas:
        draw.text((42, y), linha, fill=(30, 41, 59), font=_fonte(24))
        y += 44

    return imagem


def _nome_modelo_fundo(caminho):
    return caminho.stem.replace("_", " ")


def _numero_modelo_fundo(caminho):
    match = re.search(r"(\d+)", caminho.stem)
    return int(match.group(1)) if match else None


def _chave_ordem_natural(caminho):
    return [
        int(parte) if parte.isdigit() else parte.lower()
        for parte in re.split(r"(\d+)", caminho.name)
    ]


def _campos_padrao_fundo(caminho):
    """
    Layout padrao de um modelo da pasta: bloco com Nome e Data e Hora e os
    textos fixos. A cor de cada texto e escolhida pelo fundo atras dele
    (branco em fundo escuro, grafite em fundo claro).
    """
    import copy

    campos = copy.deepcopy(LAYOUT_MODELO_FUNDO)
    campos["versao_layout_modelo_fundo"] = VERSAO_LAYOUT_MODELO_FUNDO
    campos["elementos"] = [
        {"campo": "nome", "rotulo": "Nome"},
        {"campo": "data_assinatura", "rotulo": "Data e Hora"},
    ]
    textos = copy.deepcopy(TEXTOS_FIXOS_PADRAO)

    try:
        with Image.open(caminho) as original:
            imagem = original.convert("RGBA")
    except Exception:
        imagem = None

    if imagem is None:
        campos["cor"] = COR_TEXTO_ESCURO
        for item in textos:
            item["cor"] = COR_TEXTO_ESCURO
    else:
        fator = imagem.width / float(LARGURA_BASE_MODELO_FUNDO)
        x, y, tamanho = campos["x"], campos["y"], campos["tamanho"]
        campos["cor"] = cor_de_contraste(imagem, (
            x * fator, y * fator, (x + 700) * fator,
            (y + 2 * tamanho + campos["espacamento"]) * fator,
        ))
        for item in textos:
            largura_texto = 0.55 * item["tamanho"] * len(item["texto"])
            item["cor"] = cor_de_contraste(imagem, (
                item["x"] * fator, item["y"] * fator,
                (item["x"] + largura_texto) * fator,
                (item["y"] + item["tamanho"] * 1.2) * fator,
            ))

    campos["textos_fixos"] = textos
    campos["imagem_alterada_em"] = _data_arquivo(caminho)
    return campos


def _data_arquivo(caminho):
    try:
        return int(Path(caminho).stat().st_mtime)
    except OSError:
        return None


def _largura_imagem(caminho):
    try:
        with Image.open(caminho) as imagem:
            return imagem.size[0]
    except Exception:
        return None


def _com_largura_base(campos, caminho):
    """
    Registra em que largura de imagem o bloco foi configurado. Blocos
    antigos (sem essa informacao) foram feitos na imagem atual.
    """
    if not isinstance(campos, dict) or campos.get("largura_base"):
        return campos
    largura = _largura_imagem(caminho)
    if not largura:
        return campos
    atualizado = dict(campos)
    atualizado["largura_base"] = largura
    return atualizado


def escalar_bloco(bloco, campos, largura):
    """Reescala x, y, tamanho e espacamento para uma imagem de `largura` px."""
    base = campos.get("largura_base") if isinstance(campos, dict) else None
    try:
        fator = largura / float(base) if base else 1.0
    except (TypeError, ValueError, ZeroDivisionError):
        fator = 1.0
    if abs(fator - 1.0) < 1e-6:
        return bloco
    bloco = dict(bloco)
    for chave in ("x", "y", "tamanho", "espacamento"):
        bloco[chave] = max(1 if chave == "tamanho" else 0, round(bloco.get(chave, 0) * fator))
    bloco["textos_fixos"] = [
        {
            **item,
            "x": round(item.get("x", 0) * fator),
            "y": round(item.get("y", 0) * fator),
            "tamanho": max(1, round(item.get("tamanho", 20) * fator)),
        }
        for item in bloco.get("textos_fixos", [])
    ]
    return bloco


def _aplicar_layout_modelo_fundo(campos, caminho):
    """
    Mantem o layout salvo do modelo; se ele for de uma versao anterior do
    layout padrao (artes antigas), substitui pelo layout padrao atual.
    """
    if isinstance(campos, dict) and campos.get("versao_layout_modelo_fundo") == VERSAO_LAYOUT_MODELO_FUNDO:
        # Imagem trocada e layout nunca editado: recalcula (cores dos textos
        # conforme o novo fundo). Layout editado pelo usuario e mantido.
        registrada = campos.get("imagem_alterada_em")
        if (
            not campos.get("editado_pelo_usuario")
            and registrada is not None
            and registrada != _data_arquivo(caminho)
        ):
            return _campos_padrao_fundo(caminho)
        return campos
    return _campos_padrao_fundo(caminho)


def _pasta_modelos_fundo(config):
    pasta = (config.get("pasta_modelos_carimbo") or "").strip()
    return Path(pasta) if pasta else None


def sincronizar_modelos_de_fundo():
    """
    Atualiza a lista de carimbos com as imagens da pasta de modelos
    (configuracao "pasta_modelos_carimbo"). Carimbos criados ou importados
    pelo usuario sao sempre preservados.
    """
    config = carregar_config()
    pasta_modelos = _pasta_modelos_fundo(config)
    imagens = []
    if pasta_modelos and pasta_modelos.is_dir():
        imagens = sorted(
            [
                item
                for item in pasta_modelos.iterdir()
                if item.is_file() and item.suffix.lower() in EXTENSOES_IMAGEM
            ],
            key=_chave_ordem_natural,
        )

    atuais = config.get("carimbos_personalizados", [])
    por_origem = {
        str(item.get("origem_modelo_fundo", "")).lower(): item
        for item in atuais
        if item.get("origem_modelo_fundo")
    }
    por_caminho = {
        str(item.get("caminho", "")).lower(): item
        for item in atuais
        if item.get("caminho")
    }
    por_nome = {
        (item.get("nome") or "").strip().lower(): item
        for item in atuais
        if item.get("nome")
    }

    novos = []
    aproveitados = set()
    origens_validas = {str(caminho).lower() for caminho in imagens}

    for caminho in imagens:
        chave_origem = str(caminho).lower()
        nome = _nome_modelo_fundo(caminho)
        existente = (
            por_origem.get(chave_origem)
            or por_caminho.get(chave_origem)
            or por_nome.get(nome.lower())
        )
        if existente:
            aproveitados.add(id(existente))
        campos = (
            existente.get("campos")
            if existente and existente.get("campos")
            else _campos_padrao_fundo(caminho)
        )
        campos = _com_largura_base(_aplicar_layout_modelo_fundo(campos, caminho), caminho)
        novos.append({
            "nome": existente.get("nome", nome) if existente else nome,
            "caminho": str(caminho),
            "campos": campos,
            "origem_modelo_fundo": str(caminho),
        })

    for item in atuais:
        nome = (item.get("nome") or "").strip()
        if nome in NOMES_MODELOS_OBSOLETOS:
            continue
        if item.get("origem_modelo_fundo") or id(item) in aproveitados:
            # Modelos da pasta ja foram recriados acima; os que sairam
            # da pasta deixam de existir.
            continue
        # Carimbos adicionados, importados ou editados pelo usuario.
        if item.get("caminho") and isinstance(item.get("campos"), dict):
            item = dict(item)
            item["campos"] = _com_largura_base(item["campos"], item["caminho"])
        novos.append(item)

    selecionado = config.get("carimbo_selecionado") or {}
    if selecionado.get("tipo") == "personalizado":
        origem = str(selecionado.get("origem_modelo_fundo", "")).lower()
        caminho = str(selecionado.get("caminho", "")).lower()
        nome = (selecionado.get("nome") or "").strip()
        if origem:
            invalido = origem not in origens_validas
        else:
            invalido = not caminho or not Path(selecionado.get("caminho", "")).exists()

        if nome in NOMES_MODELOS_OBSOLETOS or invalido:
            config["carimbo_selecionado"] = {
                "tipo": "interno",
                "modelo": config.get("modelo_carimbo", 1),
                "caminho": "",
            }

    config["carimbos_personalizados"] = novos
    salvar_config(config)


def _normalizar_nome_arquivo(nome):
    limpo = re.sub(r"[^A-Za-z0-9_.-]+", "_", nome).strip("._")
    return limpo or "carimbo"


def _pasta_carimbos():
    pasta = ARQUIVO_CONFIG.parent / "carimbos"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def _rotulo_campo(chave):
    for item_chave, texto in CAMPOS_CERTIFICADO:
        if item_chave == chave:
            return texto

    return chave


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
            "textos_fixos": [
                {chave: (round(valor) if chave in ("x", "y", "tamanho") else valor)
                 for chave, valor in item.items()}
                for item in normalizar_textos_fixos(campos)
            ],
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


def _texto_preview(elemento):
    exemplos = {
        "nome": "NOME DO ASSINANTE",
        "documento": "00000000000",
        "emissor": "AUTORIDADE CERTIFICADORA",
        "validade": "31/12/2026",
        "data_assinatura": "31/07/2026 10:30:00",
    }
    rotulo = elemento.get("rotulo") or _rotulo_campo(elemento.get("campo", "nome"))
    valor = exemplos.get(elemento.get("campo"), "")

    return f"{rotulo}: {valor}" if rotulo else valor


def _desenhar_campos_preview(imagem, campos):
    if not campos:
        return imagem

    imagem = imagem.copy()
    draw = ImageDraw.Draw(imagem)
    largura, altura = imagem.size
    bloco = escalar_bloco(_normalizar_bloco(campos, largura, altura), campos, largura)
    cor_texto = _cor_hex_para_rgb(bloco.get("cor"))
    fonte = _fonte(
        bloco.get("tamanho", 20),
        bloco.get("fonte", "Arial"),
        bloco.get("negrito", True),
        bloco.get("italico", False),
    )
    incremento_y = bloco.get("tamanho", 20) + bloco.get("espacamento", 6)

    for indice, elemento in enumerate(bloco.get("elementos", [])):
        draw.text(
            (bloco.get("x", 20), bloco.get("y", 20) + indice * incremento_y),
            _texto_preview(elemento),
            fill=cor_texto,
            font=fonte,
        )

    return desenhar_textos_fixos(imagem, normalizar_textos_fixos(bloco))


def imagem_previa_carimbo(carimbo):
    """
    Imagem (PIL, RGBA) do carimbo com dados de exemplo, usada para mostrar
    na pagina onde a assinatura vai ficar.
    """
    carimbo = carimbo or {}
    if carimbo.get("tipo") == "personalizado":
        with Image.open(carimbo.get("caminho")) as original:
            imagem = original.convert("RGBA")
        return _desenhar_campos_preview(imagem, carimbo.get("campos", []))
    return _imagem_modelo_interno(int(carimbo.get("modelo", 1) or 1)).convert("RGBA")


def _compor_previa_em_pagina(imagem):
    base = imagem.convert("RGBA")
    pagina_w, pagina_h = 900, 1260
    pagina = Image.new("RGBA", (pagina_w, pagina_h), (255, 255, 255, 255))
    draw = ImageDraw.Draw(pagina)
    draw.rectangle((0, 0, pagina_w - 1, pagina_h - 1), outline=(203, 213, 225), width=3)

    largura_carimbo = int(pagina_w * 0.62)
    altura_carimbo = int(largura_carimbo * base.height / max(1, base.width))
    carimbo = base.resize((largura_carimbo, altura_carimbo), Image.Resampling.LANCZOS)
    x = int(pagina_w * 0.08)
    y = int(pagina_h * 0.72)
    pagina.alpha_composite(carimbo, (x, y))

    return pagina


class PreviewCarimboLabel(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.on_drag = None
        self.image_width = 1
        self.image_height = 1
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def definir_tamanho_imagem(self, largura, altura):
        self.image_width = max(1, largura)
        self.image_height = max(1, altura)

    def _posicao_imagem(self, pos):
        pixmap = self.pixmap()

        if not pixmap:
            return None

        area_w = self.width()
        area_h = self.height()
        pix_w = pixmap.width()
        pix_h = pixmap.height()
        offset_x = max(0, (area_w - pix_w) // 2)
        offset_y = max(0, (area_h - pix_h) // 2)
        x = pos.x() - offset_x
        y = pos.y() - offset_y

        if x < 0 or y < 0 or x > pix_w or y > pix_h:
            return None

        img_x = int(round(x * self.image_width / max(1, pix_w)))
        img_y = int(round(y * self.image_height / max(1, pix_h)))
        return img_x, img_y

    def mousePressEvent(self, evento):
        if evento.button() == Qt.MouseButton.LeftButton:
            posicao = self._posicao_imagem(evento.position().toPoint())
            if posicao and self.on_drag:
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                self.on_drag(*posicao)

        super().mousePressEvent(evento)

    def mouseMoveEvent(self, evento):
        if evento.buttons() & Qt.MouseButton.LeftButton:
            posicao = self._posicao_imagem(evento.position().toPoint())
            if posicao and self.on_drag:
                self.on_drag(*posicao)

        super().mouseMoveEvent(evento)

    def mouseReleaseEvent(self, evento):
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        super().mouseReleaseEvent(evento)


class PersonalizarCarimboDialog(QDialog):
    def __init__(self, caminho_imagem, nome_sugerido, campos=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Personalizar Modelo")
        configurar_janela_com_estado(self, "personalizar_carimbo", 900, 620)
        self.caminho_imagem = caminho_imagem
        self._pixmap_atual = None
        self._alterando_controles = False

        with Image.open(self.caminho_imagem) as imagem:
            self.largura_imagem, self.altura_imagem = imagem.size

        campos_iniciais = campos if campos is not None else ["nome", "data_assinatura"]
        # Chaves que o editor nao mostra (ex.: versao do layout) sao mantidas.
        self._extras_campos = (
            {
                chave: valor
                for chave, valor in campos_iniciais.items()
                if chave not in ("x", "y", "espacamento", "fonte", "cor", "tamanho",
                                 "negrito", "italico", "elementos", "largura_base",
                                 "textos_fixos", "editado_pelo_usuario")
            }
            if isinstance(campos_iniciais, dict)
            else {}
        )
        self.bloco = escalar_bloco(
            _normalizar_bloco(campos_iniciais, self.largura_imagem, self.altura_imagem),
            campos_iniciais,
            self.largura_imagem,
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)

        layout.addWidget(QLabel("Nome do modelo:"))
        self.txt_nome = QLineEdit(nome_sugerido)
        self.txt_nome.setToolTip("Nome usado para identificar este modelo na lista de carimbos.")
        layout.addWidget(self.txt_nome)

        corpo = QHBoxLayout()
        corpo.setSpacing(12)

        painel_elementos = QVBoxLayout()
        painel_elementos.addWidget(QLabel("Elementos adicionados:"))
        self.lista_elementos = QListWidget()
        self.lista_elementos.setToolTip(
            "Lista os dados do certificado que aparecerao no bloco do carimbo."
        )
        self.lista_elementos.currentRowChanged.connect(self.carregar_elemento_atual)
        painel_elementos.addWidget(self.lista_elementos, 1)

        botoes_elementos = QHBoxLayout()
        self.btn_adicionar_elemento = QPushButton("Adicionar")
        self.btn_adicionar_elemento.setObjectName("btnSecondary")
        self.btn_adicionar_elemento.setToolTip("Adiciona um novo dado do certificado ao bloco.")
        self.btn_adicionar_elemento.clicked.connect(self.adicionar_elemento)
        botoes_elementos.addWidget(self.btn_adicionar_elemento)

        self.btn_excluir_elemento = QPushButton("Excluir")
        self.btn_excluir_elemento.setObjectName("btnCancel")
        self.btn_excluir_elemento.setToolTip("Remove o dado selecionado do bloco.")
        self.btn_excluir_elemento.clicked.connect(self.excluir_elemento)
        botoes_elementos.addWidget(self.btn_excluir_elemento)
        painel_elementos.addLayout(botoes_elementos)

        grupo_edicao = QGroupBox("Editar Elemento")
        grid = QGridLayout(grupo_edicao)

        self.cb_campo = QComboBox()
        for chave, texto in CAMPOS_CERTIFICADO:
            self.cb_campo.addItem(texto, chave)
        self.cb_campo.setToolTip("Escolhe qual informacao do certificado sera exibida.")
        self.cb_campo.currentIndexChanged.connect(self.salvar_elemento_atual)
        grid.addWidget(QLabel("Dado:"), 0, 0)
        grid.addWidget(self.cb_campo, 0, 1)

        self.txt_rotulo = QLineEdit()
        self.txt_rotulo.setToolTip(
            "Texto que aparece antes do valor. Deixe vazio para mostrar somente o valor."
        )
        self.txt_rotulo.textChanged.connect(self.salvar_elemento_atual)
        grid.addWidget(QLabel("Texto:"), 1, 0)
        grid.addWidget(self.txt_rotulo, 1, 1)

        painel_elementos.addWidget(grupo_edicao)

        grupo_bloco = QGroupBox("Posicao e Fonte do Bloco")
        grid_bloco = QGridLayout(grupo_bloco)

        self.sb_bloco_x = QSpinBox()
        self.sb_bloco_x.setRange(0, max(3000, self.largura_imagem))
        self.sb_bloco_x.setValue(self.bloco.get("x", 20))
        self.sb_bloco_x.setToolTip("Move todo o bloco de dados para a direita ou esquerda.")
        self.sb_bloco_x.valueChanged.connect(self.salvar_bloco)
        grid_bloco.addWidget(QLabel("Horizontal:"), 0, 0)
        grid_bloco.addWidget(self.criar_controle_numero(self.sb_bloco_x), 0, 1)

        self.sb_bloco_y = QSpinBox()
        self.sb_bloco_y.setRange(0, max(3000, self.altura_imagem))
        self.sb_bloco_y.setValue(self.bloco.get("y", 20))
        self.sb_bloco_y.setToolTip("Move todo o bloco de dados para cima ou para baixo.")
        self.sb_bloco_y.valueChanged.connect(self.salvar_bloco)
        grid_bloco.addWidget(QLabel("Vertical:"), 1, 0)
        grid_bloco.addWidget(self.criar_controle_numero(self.sb_bloco_y), 1, 1)

        self.sb_espacamento = QSpinBox()
        self.sb_espacamento.setRange(0, 200)
        self.sb_espacamento.setValue(self.bloco.get("espacamento", 6))
        self.sb_espacamento.setToolTip("Controla a distancia entre as linhas do bloco.")
        self.sb_espacamento.valueChanged.connect(self.salvar_bloco)
        grid_bloco.addWidget(QLabel("Espacamento:"), 2, 0)
        grid_bloco.addWidget(self.criar_controle_numero(self.sb_espacamento), 2, 1)

        self.cb_fonte = QFontComboBox()
        self.cb_fonte.setCurrentFont(QFont(self.bloco.get("fonte", "Arial")))
        self.cb_fonte.setToolTip("Escolhe a fonte usada nos dados do certificado.")
        self.cb_fonte.currentFontChanged.connect(self.salvar_bloco)
        grid_bloco.addWidget(QLabel("Tipo de fonte:"), 3, 0)
        grid_bloco.addWidget(self.cb_fonte, 3, 1)

        self.btn_cor = QPushButton(self.bloco.get("cor", "#0f172a"))
        self.btn_cor.setObjectName("btnSecondary")
        self.btn_cor.setToolTip("Escolhe a cor do texto dos dados do certificado.")
        self.btn_cor.clicked.connect(self.selecionar_cor)
        self.aplicar_cor_botao()
        grid_bloco.addWidget(QLabel("Cor:"), 4, 0)
        grid_bloco.addWidget(self.btn_cor, 4, 1)

        self.sb_tamanho_bloco = QSpinBox()
        self.sb_tamanho_bloco.setRange(8, 120)
        self.sb_tamanho_bloco.setValue(self.bloco.get("tamanho", 20))
        self.sb_tamanho_bloco.setToolTip("Define o tamanho da fonte dos dados do certificado.")
        self.sb_tamanho_bloco.valueChanged.connect(self.salvar_bloco)
        grid_bloco.addWidget(QLabel("Tamanho:"), 5, 0)
        grid_bloco.addWidget(self.criar_controle_numero(self.sb_tamanho_bloco), 5, 1)

        linha_estilo = QHBoxLayout()
        self.chk_negrito = QCheckBox("Negrito")
        self.chk_negrito.setChecked(self.bloco.get("negrito", True))
        self.chk_negrito.setToolTip("Aplica ou remove negrito nos dados do certificado.")
        self.chk_negrito.stateChanged.connect(self.salvar_bloco)
        linha_estilo.addWidget(self.chk_negrito)

        self.chk_italico = QCheckBox("Italico")
        self.chk_italico.setChecked(self.bloco.get("italico", False))
        self.chk_italico.setToolTip("Aplica ou remove italico nos dados do certificado.")
        self.chk_italico.stateChanged.connect(self.salvar_bloco)
        linha_estilo.addWidget(self.chk_italico)
        grid_bloco.addWidget(QLabel("Estilo:"), 6, 0)
        grid_bloco.addLayout(linha_estilo, 6, 1)

        painel_elementos.addWidget(grupo_bloco)

        self.abas = QTabWidget()
        aba_dados = QWidget()
        aba_dados.setLayout(painel_elementos)
        self.abas.addTab(aba_dados, "Dados do certificado")
        self.abas.addTab(self._criar_aba_textos(), "Textos fixos")
        self.abas.setToolTip(
            "Dados do certificado: nome, data e outros dados preenchidos na assinatura.\n"
            "Textos fixos: frases que aparecem sempre, como \"Assinado por:\"."
        )
        corpo.addWidget(self.abas, 1)

        self.preview = PreviewCarimboLabel()
        self.preview.definir_tamanho_imagem(self.largura_imagem, self.altura_imagem)
        self.preview.on_drag = self.mover_para
        self.preview.setToolTip(
            "Clique e arraste na imagem para reposicionar o bloco de dados do certificado "
            "ou, na aba Textos fixos, o texto selecionado."
        )
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(520, 250)
        self.preview.setStyleSheet(
            "background-color: #ffffff; border: 1px solid #cbd5e1; border-radius: 8px;"
        )
        corpo.addWidget(self.preview, 2)
        layout.addLayout(corpo, 1)

        botoes = QHBoxLayout()
        botoes.addStretch(1)

        self.btn_maximizar = criar_botao_maximizar(self)
        botoes.addWidget(self.btn_maximizar)

        btn_cancelar = QPushButton("Cancelar")
        btn_cancelar.setObjectName("btnCancel")
        btn_cancelar.setToolTip("Fecha esta janela sem salvar as alteracoes.")
        btn_cancelar.clicked.connect(self.reject)
        botoes.addWidget(btn_cancelar)

        btn_salvar = QPushButton("Adicionar Modelo")
        btn_salvar.setToolTip("Salva o modelo de carimbo com a imagem e a personalizacao atual.")
        btn_salvar.clicked.connect(self.accept)
        botoes.addWidget(btn_salvar)

        layout.addLayout(botoes)
        self.recarregar_lista_elementos()
        self.recarregar_lista_textos()
        self.atualizar_preview()

    # ---- Textos fixos ---------------------------------------------------

    def _criar_aba_textos(self):
        aba = QWidget()
        painel = QVBoxLayout(aba)

        self.lista_textos = QListWidget()
        self.lista_textos.setToolTip("Textos que aparecem sempre no carimbo.")
        self.lista_textos.currentRowChanged.connect(self.carregar_texto_atual)
        painel.addWidget(self.lista_textos, 1)

        botoes = QHBoxLayout()
        btn_adicionar = QPushButton("Adicionar")
        btn_adicionar.setObjectName("btnSecondary")
        btn_adicionar.setToolTip("Adiciona um novo texto fixo ao carimbo.")
        btn_adicionar.clicked.connect(self.adicionar_texto)
        botoes.addWidget(btn_adicionar)
        self.btn_excluir_texto = QPushButton("Excluir")
        self.btn_excluir_texto.setObjectName("btnCancel")
        self.btn_excluir_texto.setToolTip("Remove o texto fixo selecionado.")
        self.btn_excluir_texto.clicked.connect(self.excluir_texto)
        botoes.addWidget(self.btn_excluir_texto)
        painel.addLayout(botoes)

        grupo = QGroupBox("Editar Texto")
        grid = QGridLayout(grupo)

        self.txt_texto_fixo = QLineEdit()
        self.txt_texto_fixo.setToolTip("Texto exibido no carimbo.")
        self.txt_texto_fixo.textChanged.connect(self.salvar_texto_atual)
        grid.addWidget(QLabel("Texto:"), 0, 0)
        grid.addWidget(self.txt_texto_fixo, 0, 1)

        self.sb_texto_x = QSpinBox()
        self.sb_texto_x.setRange(0, max(3000, self.largura_imagem))
        self.sb_texto_x.setToolTip("Posicao horizontal do texto (pixels da imagem).")
        self.sb_texto_x.valueChanged.connect(self.salvar_texto_atual)
        grid.addWidget(QLabel("Horizontal:"), 1, 0)
        grid.addWidget(self.criar_controle_numero(self.sb_texto_x), 1, 1)

        self.sb_texto_y = QSpinBox()
        self.sb_texto_y.setRange(0, max(3000, self.altura_imagem))
        self.sb_texto_y.setToolTip("Posicao vertical do texto (pixels da imagem).")
        self.sb_texto_y.valueChanged.connect(self.salvar_texto_atual)
        grid.addWidget(QLabel("Vertical:"), 2, 0)
        grid.addWidget(self.criar_controle_numero(self.sb_texto_y), 2, 1)

        self.sb_texto_tamanho = QSpinBox()
        self.sb_texto_tamanho.setRange(6, 200)
        self.sb_texto_tamanho.setToolTip("Tamanho da fonte do texto.")
        self.sb_texto_tamanho.valueChanged.connect(self.salvar_texto_atual)
        grid.addWidget(QLabel("Tamanho:"), 3, 0)
        grid.addWidget(self.criar_controle_numero(self.sb_texto_tamanho), 3, 1)

        self.cb_texto_fonte = QFontComboBox()
        self.cb_texto_fonte.setToolTip("Fonte do texto.")
        self.cb_texto_fonte.currentFontChanged.connect(self.salvar_texto_atual)
        grid.addWidget(QLabel("Tipo de fonte:"), 4, 0)
        grid.addWidget(self.cb_texto_fonte, 4, 1)

        self.btn_cor_texto = QPushButton()
        self.btn_cor_texto.setObjectName("btnSecondary")
        self.btn_cor_texto.setToolTip("Escolhe a cor do texto.")
        self.btn_cor_texto.clicked.connect(self.selecionar_cor_texto)
        grid.addWidget(QLabel("Cor:"), 5, 0)
        grid.addWidget(self.btn_cor_texto, 5, 1)

        estilo = QHBoxLayout()
        self.chk_texto_negrito = QCheckBox("Negrito")
        self.chk_texto_italico = QCheckBox("Italico")
        self.chk_texto_sublinhado = QCheckBox("Sublinhado")
        for chk in (self.chk_texto_negrito, self.chk_texto_italico, self.chk_texto_sublinhado):
            chk.stateChanged.connect(self.salvar_texto_atual)
            estilo.addWidget(chk)
        grid.addWidget(QLabel("Estilo:"), 6, 0)
        grid.addLayout(estilo, 6, 1)

        self._controles_texto = [
            self.txt_texto_fixo, self.sb_texto_x, self.sb_texto_y, self.sb_texto_tamanho,
            self.cb_texto_fonte, self.btn_cor_texto, self.chk_texto_negrito,
            self.chk_texto_italico, self.chk_texto_sublinhado, self.btn_excluir_texto,
        ]
        painel.addWidget(grupo)
        return aba

    def _textos(self):
        return self.bloco.setdefault("textos_fixos", [])

    def recarregar_lista_textos(self):
        linha = self.lista_textos.currentRow()
        self.lista_textos.blockSignals(True)
        self.lista_textos.clear()
        for item in self._textos():
            self.lista_textos.addItem(item.get("texto", ""))
        self.lista_textos.blockSignals(False)
        textos = self._textos()
        if textos:
            self.lista_textos.setCurrentRow(max(0, min(linha, len(textos) - 1)))
            self.carregar_texto_atual(self.lista_textos.currentRow())
        else:
            self.carregar_texto_atual(-1)

    def carregar_texto_atual(self, linha):
        self._alterando_controles = True
        textos = self._textos()
        habilitar = 0 <= linha < len(textos)
        for controle in self._controles_texto:
            controle.setEnabled(habilitar)
        if habilitar:
            item = textos[linha]
            self.txt_texto_fixo.setText(item.get("texto", ""))
            self.sb_texto_x.setValue(int(item.get("x", 20)))
            self.sb_texto_y.setValue(int(item.get("y", 20)))
            self.sb_texto_tamanho.setValue(int(item.get("tamanho", 20)))
            self.cb_texto_fonte.setCurrentFont(QFont(item.get("fonte") or "Arial"))
            self.chk_texto_negrito.setChecked(bool(item.get("negrito")))
            self.chk_texto_italico.setChecked(bool(item.get("italico")))
            self.chk_texto_sublinhado.setChecked(bool(item.get("sublinhado")))
            self._pintar_botao_cor_texto(item.get("cor") or "#1e293b")
        else:
            self.txt_texto_fixo.clear()
        self._alterando_controles = False

    def _pintar_botao_cor_texto(self, cor):
        self.btn_cor_texto.setText(cor)
        self.btn_cor_texto.setStyleSheet(
            f"background-color: {cor}; color: {'#000000' if cor.lower() in ('#ffffff', '#fff') else '#ffffff'};"
            " border: 1px solid #cbd5e1;"
        )

    def salvar_texto_atual(self, *args):
        if self._alterando_controles:
            return
        linha = self.lista_textos.currentRow()
        textos = self._textos()
        if not 0 <= linha < len(textos):
            return
        item = textos[linha]
        item.update({
            "texto": self.txt_texto_fixo.text(),
            "x": self.sb_texto_x.value(),
            "y": self.sb_texto_y.value(),
            "tamanho": self.sb_texto_tamanho.value(),
            "fonte": self.cb_texto_fonte.currentFont().family(),
            "negrito": self.chk_texto_negrito.isChecked(),
            "italico": self.chk_texto_italico.isChecked(),
            "sublinhado": self.chk_texto_sublinhado.isChecked(),
        })
        lista_item = self.lista_textos.item(linha)
        if lista_item is not None:
            lista_item.setText(item["texto"])
        self.atualizar_preview()

    def adicionar_texto(self):
        textos = self._textos()
        base = textos[-1] if textos else {}
        textos.append({
            "texto": "Novo texto",
            "x": base.get("x", 20),
            "y": min(self.altura_imagem - 20, base.get("y", 0) + base.get("tamanho", 20) + 10),
            "tamanho": base.get("tamanho", max(12, self.altura_imagem // 15)),
            "fonte": base.get("fonte", "Arial"),
            "cor": base.get("cor", self.bloco.get("cor", "#1e293b")),
            "negrito": False,
            "italico": False,
            "sublinhado": False,
        })
        self.recarregar_lista_textos()
        self.lista_textos.setCurrentRow(len(textos) - 1)
        self.atualizar_preview()

    def excluir_texto(self):
        linha = self.lista_textos.currentRow()
        textos = self._textos()
        if 0 <= linha < len(textos):
            del textos[linha]
            self.recarregar_lista_textos()
            self.atualizar_preview()

    def selecionar_cor_texto(self):
        linha = self.lista_textos.currentRow()
        textos = self._textos()
        if not 0 <= linha < len(textos):
            return
        cor = QColorDialog.getColor(parent=self)
        if not cor.isValid():
            return
        textos[linha]["cor"] = cor.name()
        self._pintar_botao_cor_texto(cor.name())
        self.atualizar_preview()

    def mover_para(self, x, y):
        """Arrastar na pre-visualizacao: move o texto fixo ou o bloco de dados."""
        linha = self.lista_textos.currentRow()
        if self.abas.currentIndex() == 1 and 0 <= linha < len(self._textos()):
            item = self._textos()[linha]
            item["x"] = max(0, min(x, self.largura_imagem))
            item["y"] = max(0, min(y, self.altura_imagem))
            self._alterando_controles = True
            self.sb_texto_x.setValue(int(item["x"]))
            self.sb_texto_y.setValue(int(item["y"]))
            self._alterando_controles = False
            self.atualizar_preview()
            return
        self.mover_bloco_para(x, y)

    def campos_selecionados(self):
        self.salvar_bloco()
        campos = dict(self._extras_campos)
        campos.update(self.bloco)
        # Posicoes em pixels desta imagem; se a imagem for trocada por outra
        # de resolucao diferente, o bloco e reescalado automaticamente.
        campos["largura_base"] = self.largura_imagem
        campos["editado_pelo_usuario"] = True
        return campos

    def criar_controle_numero(self, spinbox):
        container = QWidget(self)
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        btn_menos = QToolButton(container)
        btn_menos.setText("-")
        btn_menos.setToolTip("Diminui este valor.")
        btn_menos.setFixedSize(42, 34)
        btn_menos.setAutoRepeat(True)
        btn_menos.clicked.connect(spinbox.stepDown)

        # Com folha de estilo, NoButtons deixa o campo de texto com 1px de
        # largura (o valor nao aparece); as setas ficam com largura zero.
        spinbox.setStyleSheet(
            "QSpinBox::up-button, QSpinBox::down-button { width: 0px; border: none; }"
        )
        spinbox.setMinimumHeight(34)

        btn_mais = QToolButton(container)
        btn_mais.setText("+")
        btn_mais.setToolTip("Aumenta este valor.")
        btn_mais.setFixedSize(42, 34)
        btn_mais.setAutoRepeat(True)
        btn_mais.clicked.connect(spinbox.stepUp)

        layout.addWidget(btn_menos)
        layout.addWidget(spinbox, 1)
        layout.addWidget(btn_mais)

        return container

    def aplicar_cor_botao(self):
        cor = self.bloco.get("cor", "#0f172a")
        self.btn_cor.setText(cor)
        self.btn_cor.setStyleSheet(
            f"background-color: {cor}; color: #ffffff; border: 1px solid #cbd5e1;"
        )

    def selecionar_cor(self):
        cor = QColorDialog.getColor(parent=self)
        if not cor.isValid():
            return

        self.bloco["cor"] = cor.name()
        self.aplicar_cor_botao()
        self.atualizar_preview()

    def mover_bloco_para(self, x, y):
        self._alterando_controles = True
        self.bloco["x"] = max(0, min(x, self.largura_imagem))
        self.bloco["y"] = max(0, min(y, self.altura_imagem))
        self.sb_bloco_x.setValue(self.bloco["x"])
        self.sb_bloco_y.setValue(self.bloco["y"])
        self._alterando_controles = False
        self.atualizar_preview()

    def salvar_bloco(self, *args):
        if self._alterando_controles:
            return

        if hasattr(self, "sb_bloco_x"):
            self.bloco["x"] = self.sb_bloco_x.value()
            self.bloco["y"] = self.sb_bloco_y.value()
            self.bloco["espacamento"] = self.sb_espacamento.value()
            self.bloco["fonte"] = self.cb_fonte.currentFont().family()
            self.bloco["tamanho"] = self.sb_tamanho_bloco.value()
            self.bloco["negrito"] = self.chk_negrito.isChecked()
            self.bloco["italico"] = self.chk_italico.isChecked()

        self.atualizar_preview()

    def recarregar_lista_elementos(self):
        linha_atual = self.lista_elementos.currentRow()
        self.lista_elementos.clear()

        for elemento in self.bloco.get("elementos", []):
            self.lista_elementos.addItem(
                f"{elemento.get('rotulo') or _rotulo_campo(elemento.get('campo'))}\n"
                f"{_rotulo_campo(elemento.get('campo'))}"
            )

        elementos = self.bloco.get("elementos", [])
        if elementos:
            self.lista_elementos.setCurrentRow(max(0, min(linha_atual, len(elementos) - 1)))
        else:
            self.carregar_elemento_atual(-1)

    def carregar_elemento_atual(self, linha):
        self._alterando_controles = True
        elementos = self.bloco.get("elementos", [])
        habilitar = 0 <= linha < len(elementos)

        for controle in [self.cb_campo, self.txt_rotulo, self.btn_excluir_elemento]:
            controle.setEnabled(habilitar)

        if habilitar:
            elemento = elementos[linha]
            indice = self.cb_campo.findData(elemento.get("campo"))
            self.cb_campo.setCurrentIndex(max(0, indice))
            self.txt_rotulo.setText(elemento.get("rotulo", ""))
        else:
            self.txt_rotulo.clear()

        self._alterando_controles = False

    def salvar_elemento_atual(self, *args):
        if self._alterando_controles:
            return

        linha = self.lista_elementos.currentRow()
        elementos = self.bloco.get("elementos", [])
        if not (0 <= linha < len(elementos)):
            return

        campo = self.cb_campo.currentData()
        elementos[linha] = {
            "campo": campo,
            "rotulo": self.txt_rotulo.text().strip() or _rotulo_campo(campo),
        }
        self.recarregar_lista_elementos()
        self.lista_elementos.setCurrentRow(linha)
        self.atualizar_preview()

    def adicionar_elemento(self):
        self.bloco.setdefault("elementos", []).append({
            "campo": "nome",
            "rotulo": "Nome do assinante",
        })
        self.recarregar_lista_elementos()
        self.lista_elementos.setCurrentRow(len(self.bloco.get("elementos", [])) - 1)
        self.atualizar_preview()

    def excluir_elemento(self):
        linha = self.lista_elementos.currentRow()
        elementos = self.bloco.get("elementos", [])
        if not (0 <= linha < len(elementos)):
            return

        del elementos[linha]
        self.recarregar_lista_elementos()
        self.atualizar_preview()

    def atualizar_preview(self, *args):
        try:
            imagem = Image.open(self.caminho_imagem).convert("RGBA")
            imagem = _desenhar_campos_preview(imagem, self.bloco)
            caminho_preview = ARQUIVO_CONFIG.parent / "preview_personalizacao_carimbo.png"
            imagem.save(caminho_preview)
            self._pixmap_atual = QPixmap(str(caminho_preview))
            self._atualizar_pixmap()
        except Exception as erro:
            self.preview.setText(f"Nao foi possivel carregar a imagem.\n{erro}")

    def _atualizar_pixmap(self):
        if not self._pixmap_atual:
            return

        self.preview.setPixmap(
            self._pixmap_atual.scaled(
                self.preview.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        self._atualizar_pixmap()
        atualizar_texto_botao(self)

    def closeEvent(self, evento):
        salvar_estado_janela(self)
        super().closeEvent(evento)

    def accept(self):
        if not self.txt_nome.text().strip():
            QMessageBox.warning(self, "Aviso", "Informe um nome para o modelo.")
            return

        salvar_estado_janela(self)
        super().accept()

    def reject(self):
        salvar_estado_janela(self)
        super().reject()


class SelecionarCarimboDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Selecionar Carimbo")
        configurar_janela_com_estado(self, "selecionar_carimbo", 880, 540)
        self.carimbo_selecionado = obter_carimbo_selecionado()
        self._pixmap_atual = None
        self._confirmando_uso = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)

        corpo = QHBoxLayout()
        corpo.setSpacing(12)

        painel_lista = QVBoxLayout()
        self.lista = QListWidget(self)
        self.lista.setToolTip("Selecione um modelo de carimbo para visualizar ou usar na assinatura.")
        self.lista.currentItemChanged.connect(self.atualizar_preview)
        painel_lista.addWidget(self.lista)

        self.btn_adicionar = QPushButton("Adicionar Modelo")
        self.btn_adicionar.setObjectName("btnSecondary")
        self.btn_adicionar.setToolTip("Cria um novo modelo personalizado a partir de uma imagem.")
        self.btn_adicionar.clicked.connect(self.adicionar_modelo)
        painel_lista.addWidget(self.btn_adicionar)

        linha_importacao = QHBoxLayout()
        self.btn_importar = QPushButton("Importar")
        self.btn_importar.setObjectName("btnSecondary")
        self.btn_importar.setToolTip("Importa um modelo de carimbo exportado anteriormente.")
        self.btn_importar.clicked.connect(self.importar_modelo)
        linha_importacao.addWidget(self.btn_importar)

        self.btn_exportar = QPushButton("Exportar")
        self.btn_exportar.setObjectName("btnSecondary")
        self.btn_exportar.setToolTip("Exporta o modelo personalizado selecionado com imagem e configuracoes.")
        self.btn_exportar.clicked.connect(self.exportar_modelo)
        linha_importacao.addWidget(self.btn_exportar)
        painel_lista.addLayout(linha_importacao)

        linha_edicao = QHBoxLayout()
        self.btn_editar = QPushButton("Editar")
        self.btn_editar.setObjectName("btnSecondary")
        self.btn_editar.setToolTip("Edita imagem, elementos, posicao e fonte do modelo personalizado selecionado.")
        self.btn_editar.clicked.connect(self.editar_modelo)
        linha_edicao.addWidget(self.btn_editar)

        self.btn_excluir = QPushButton("Excluir")
        self.btn_excluir.setObjectName("btnCancel")
        self.btn_excluir.setToolTip("Remove o modelo personalizado selecionado.")
        self.btn_excluir.clicked.connect(self.excluir_modelo)
        linha_edicao.addWidget(self.btn_excluir)
        painel_lista.addLayout(linha_edicao)

        corpo.addLayout(painel_lista, 1)

        painel_preview = QVBoxLayout()
        self.lbl_nome = QLabel("Carimbo")
        self.lbl_nome.setStyleSheet("font-size: 16px; font-weight: bold;")
        painel_preview.addWidget(self.lbl_nome)

        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setToolTip("Mostra uma previa do carimbo selecionado.")
        self.preview.setMinimumSize(460, 280)
        self.preview.setStyleSheet(
            "background-color: #ffffff; border: 1px solid #cbd5e1; border-radius: 8px;"
        )
        painel_preview.addWidget(self.preview, 1)

        self.chk_previa_pagina = QCheckBox("Visualizar como ficará em uma página PDF")
        self.chk_previa_pagina.setChecked(True)
        self.chk_previa_pagina.setToolTip(
            "Alterna entre ver somente o carimbo ou uma simulacao dele aplicado em uma pagina PDF."
        )
        self.chk_previa_pagina.stateChanged.connect(lambda: self.atualizar_preview(self.lista.currentItem()))
        painel_preview.addWidget(self.chk_previa_pagina)

        corpo.addLayout(painel_preview, 2)
        layout.addLayout(corpo, 1)

        botoes = QHBoxLayout()
        botoes.addStretch(1)

        self.btn_maximizar = criar_botao_maximizar(self)
        botoes.addWidget(self.btn_maximizar)

        self.btn_cancelar = QPushButton("Cancelar")
        self.btn_cancelar.setObjectName("btnCancel")
        self.btn_cancelar.setAutoDefault(False)
        self.btn_cancelar.setDefault(False)
        self.btn_cancelar.setToolTip("Fecha esta janela sem alterar o carimbo selecionado.")
        self.btn_cancelar.clicked.connect(self.reject)
        botoes.addWidget(self.btn_cancelar)

        self.btn_usar = QPushButton("Usar este Carimbo")
        self.btn_usar.setAutoDefault(False)
        self.btn_usar.setDefault(False)
        self.btn_usar.setToolTip("Define o modelo selecionado como carimbo usado nas proximas assinaturas.")
        self.btn_usar.clicked.connect(self.usar_carimbo)
        botoes.addWidget(self.btn_usar)

        layout.addLayout(botoes)
        sincronizar_modelos_de_fundo()
        self.carregar_itens()
        self.lista.currentItemChanged.connect(self.atualizar_botoes_modelo)
        self.atualizar_botoes_modelo()

    def carregar_itens(self):
        self.lista.clear()

        for modelo, nome, descricao in MODELOS_INTERNOS:
            item = QListWidgetItem(f"{nome}\n{descricao}")
            item.setData(256, {"tipo": "interno", "modelo": modelo, "caminho": ""})
            self.lista.addItem(item)
            self._selecionar_item_se_atual(item)

        for carimbo in obter_carimbos_personalizados():
            caminho = carimbo.get("caminho", "")
            item = QListWidgetItem(f"{carimbo.get('nome') or Path(caminho).stem}\nPersonalizado")
            item.setData(256, {
                "tipo": "personalizado",
                "modelo": None,
                "caminho": caminho,
                "nome": carimbo.get("nome", ""),
                "campos": carimbo.get("campos", []),
                "origem_modelo_fundo": carimbo.get("origem_modelo_fundo", ""),
                "origem_modelo_interno": carimbo.get("origem_modelo_interno", ""),
            })
            self.lista.addItem(item)
            self._selecionar_item_se_atual(item)

        if self.lista.count() and self.lista.currentRow() < 0:
            self.lista.setCurrentRow(0)

    def atualizar_botoes_modelo(self, *args):
        item = self.lista.currentItem()
        editavel = bool(item)
        personalizado = bool(item and item.data(256).get("tipo") == "personalizado")
        self.btn_editar.setEnabled(editavel)
        self.btn_excluir.setEnabled(personalizado)
        self.btn_exportar.setEnabled(personalizado)

    def _selecionar_item_se_atual(self, item):
        atual = self.carimbo_selecionado
        dados = item.data(256)

        if atual.get("tipo") != dados.get("tipo"):
            return

        if dados.get("tipo") == "interno" and atual.get("modelo") == dados.get("modelo"):
            self.lista.setCurrentItem(item)

        if dados.get("tipo") == "personalizado" and atual.get("caminho") == dados.get("caminho"):
            self.lista.setCurrentItem(item)

    def atualizar_preview(self, item, *args):
        if not item:
            return

        dados = item.data(256)
        self.lbl_nome.setText(nome_carimbo(dados))

        try:
            if dados.get("tipo") == "personalizado":
                imagem = Image.open(dados.get("caminho")).convert("RGBA")
                imagem = _desenhar_campos_preview(imagem, dados.get("campos", []))
            else:
                imagem = _imagem_modelo_interno(int(dados.get("modelo", 1))).convert("RGBA")

            if self.chk_previa_pagina.isChecked():
                imagem = _compor_previa_em_pagina(imagem)

            caminho_preview = ARQUIVO_CONFIG.parent / "preview_carimbo.png"
            imagem.save(caminho_preview)
            self._pixmap_atual = QPixmap(str(caminho_preview))
            self._atualizar_pixmap()
        except Exception as erro:
            self._pixmap_atual = None
            self.preview.setText(f"Nao foi possivel carregar o carimbo.\n{erro}")

    def _atualizar_pixmap(self):
        if not self._pixmap_atual:
            return

        self.preview.setPixmap(
            self._pixmap_atual.scaled(
                self.preview.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        self._atualizar_pixmap()
        atualizar_texto_botao(self)

    def closeEvent(self, evento):
        salvar_estado_janela(self)
        super().closeEvent(evento)

    def adicionar_modelo(self):
        caminho, _ = QFileDialog.getOpenFileName(
            self,
            "Adicionar modelo de carimbo",
            "",
            "Imagens (*.png *.jpg *.jpeg *.bmp)",
        )

        if not caminho:
            return

        origem = Path(caminho)

        try:
            Image.open(origem).verify()
        except Exception:
            QMessageBox.warning(self, "Aviso", "Selecione um arquivo de imagem valido.")
            return

        destino = _pasta_carimbos() / (
            f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_"
            f"{_normalizar_nome_arquivo(origem.name)}"
        )
        shutil.copy2(origem, destino)

        dialogo = PersonalizarCarimboDialog(str(destino), origem.stem, parent=self)
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            destino.unlink(missing_ok=True)
            return

        item_config = adicionar_carimbo_personalizado(
            dialogo.txt_nome.text().strip(),
            str(destino),
            dialogo.campos_selecionados(),
        )
        item = QListWidgetItem(f"{item_config['nome']}\nPersonalizado")
        item.setData(256, {
            "tipo": "personalizado",
            "modelo": None,
            "caminho": item_config["caminho"],
            "nome": item_config["nome"],
            "campos": item_config["campos"],
        })
        self.lista.addItem(item)
        self.lista.setCurrentItem(item)

    def exportar_modelo(self):
        item = self.lista.currentItem()
        if not item:
            return

        dados = item.data(256)
        if dados.get("tipo") != "personalizado":
            return

        caminho_modelo, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar modelo de carimbo",
            f"{_normalizar_nome_arquivo(dados.get('nome') or 'modelo_carimbo')}.carimbo.json",
            EXTENSAO_MODELO,
        )

        if not caminho_modelo:
            return

        if not caminho_modelo.lower().endswith(".carimbo.json"):
            caminho_modelo = f"{caminho_modelo}.carimbo.json"

        caminho_imagem = Path(dados.get("caminho", ""))
        if not caminho_imagem.exists():
            QMessageBox.warning(self, "Aviso", "A imagem deste modelo nao foi encontrada.")
            return

        pacote = {
            "tipo_arquivo": "assinador_pdf_modelo_carimbo",
            "versao": 1,
            "nome": dados.get("nome") or caminho_imagem.stem,
            "imagem_nome": caminho_imagem.name,
            "imagem_base64": base64.b64encode(caminho_imagem.read_bytes()).decode("ascii"),
            "campos": dados.get("campos", []),
        }

        with open(caminho_modelo, "w", encoding="utf-8") as arquivo:
            json.dump(pacote, arquivo, indent=4, ensure_ascii=False)

        QMessageBox.information(self, "Exportar Modelo", "Modelo exportado com sucesso.")

    def importar_modelo(self):
        caminho_modelo, _ = QFileDialog.getOpenFileName(
            self,
            "Importar modelo de carimbo",
            "",
            EXTENSAO_MODELO,
        )

        if not caminho_modelo:
            return

        try:
            with open(caminho_modelo, "r", encoding="utf-8") as arquivo:
                pacote = json.load(arquivo)

            if pacote.get("tipo_arquivo") != "assinador_pdf_modelo_carimbo":
                raise ValueError("Arquivo de modelo invalido.")

            nome = pacote.get("nome") or "Modelo importado"
            imagem_bytes = base64.b64decode(pacote.get("imagem_base64", ""))
            imagem_nome = _normalizar_nome_arquivo(pacote.get("imagem_nome") or f"{nome}.png")
            destino = _pasta_carimbos() / (
                f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{imagem_nome}"
            )
            destino.write_bytes(imagem_bytes)

            Image.open(destino).verify()

            item_config = adicionar_carimbo_personalizado(
                nome,
                str(destino),
                pacote.get("campos", []),
            )

            item = QListWidgetItem(f"{item_config['nome']}\nPersonalizado")
            item.setData(256, {
                "tipo": "personalizado",
                "modelo": None,
                "caminho": item_config["caminho"],
                "nome": item_config["nome"],
                "campos": item_config["campos"],
            })
            self.lista.addItem(item)
            self.lista.setCurrentItem(item)
            QMessageBox.information(self, "Importar Modelo", "Modelo importado com sucesso.")
        except Exception as erro:
            QMessageBox.critical(self, "Erro", f"Nao foi possivel importar o modelo.\n{erro}")

    def editar_modelo(self):
        item = self.lista.currentItem()
        if not item:
            return

        dados = item.data(256)
        if dados.get("tipo") == "interno":
            modelo = int(dados.get("modelo", 1))
            nome = nome_carimbo(dados).split(" - ")[0]
            destino = _pasta_carimbos() / (
                f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_"
                f"{_normalizar_nome_arquivo(nome)}.png"
            )
            _imagem_modelo_interno(modelo).save(destino)
            dialogo = PersonalizarCarimboDialog(
                str(destino),
                nome,
                ["nome", "data_assinatura"],
                self,
            )
            if dialogo.exec() != QDialog.DialogCode.Accepted:
                destino.unlink(missing_ok=True)
                return

            item_config = adicionar_carimbo_personalizado(
                dialogo.txt_nome.text().strip(),
                str(destino),
                dialogo.campos_selecionados(),
            )
            self.carimbo_selecionado = {
                "tipo": "personalizado",
                "modelo": None,
                "caminho": item_config["caminho"],
                "nome": item_config["nome"],
                "campos": item_config["campos"],
                "origem_modelo_interno": modelo,
            }
            config = carregar_config()
            for carimbo in config.get("carimbos_personalizados", []):
                if carimbo.get("caminho") == item_config["caminho"]:
                    carimbo["origem_modelo_interno"] = modelo
                    break
            config["carimbo_selecionado"] = self.carimbo_selecionado
            salvar_config(config)
            definir_carimbo_selecionado(self.carimbo_selecionado)
            self.carregar_itens()
            return

        dialogo = PersonalizarCarimboDialog(
            dados.get("caminho"),
            dados.get("nome") or Path(dados.get("caminho", "")).stem,
            dados.get("campos", []),
            self,
        )
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return

        atualizar_carimbo_personalizado(
            dados.get("caminho"),
            dialogo.txt_nome.text().strip(),
            dialogo.campos_selecionados(),
        )
        self.carimbo_selecionado = {
            "tipo": "personalizado",
            "modelo": None,
            "caminho": dados.get("caminho"),
            "nome": dialogo.txt_nome.text().strip(),
            "campos": dialogo.campos_selecionados(),
            "origem_modelo_fundo": dados.get("origem_modelo_fundo", ""),
            "origem_modelo_interno": dados.get("origem_modelo_interno", ""),
        }
        definir_carimbo_selecionado(self.carimbo_selecionado)
        self.carregar_itens()

    def excluir_modelo(self):
        item = self.lista.currentItem()
        if not item:
            return

        dados = item.data(256)
        if dados.get("tipo") != "personalizado":
            return

        mensagem = QMessageBox(self)
        mensagem.setWindowTitle("Excluir Modelo")
        mensagem.setText("Deseja excluir este modelo de carimbo?")
        botao_excluir = mensagem.addButton("Excluir", QMessageBox.ButtonRole.AcceptRole)
        mensagem.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        mensagem.exec()

        if mensagem.clickedButton() != botao_excluir:
            return

        caminho = dados.get("caminho", "")
        remover_carimbo_personalizado(caminho)

        if not dados.get("origem_modelo_fundo"):
            try:
                Path(caminho).unlink(missing_ok=True)
            except Exception:
                pass

        self.carimbo_selecionado = obter_carimbo_selecionado()
        self.carregar_itens()

    def usar_carimbo(self):
        self._confirmando_uso = True
        self.accept()

    def accept(self):
        if not self._confirmando_uso:
            return

        item = self.lista.currentItem()

        if not item:
            QMessageBox.warning(self, "Aviso", "Selecione um carimbo.")
            self._confirmando_uso = False
            return

        self.carimbo_selecionado = item.data(256)
        definir_carimbo_selecionado(self.carimbo_selecionado)
        salvar_estado_janela(self)
        super().accept()

    def reject(self):
        salvar_estado_janela(self)
        super().reject()
