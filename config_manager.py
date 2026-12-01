import copy
import json
import os
from pathlib import Path


NOME_APP = "AssinadorPDF"
ARQUIVO_CONFIG_LEGADO = Path(__file__).parent / "config.json"


def _diretorio_config():
    base = os.environ.get("APPDATA")

    if base:
        return Path(base) / NOME_APP

    return Path.home() / f".{NOME_APP.lower()}"


ARQUIVO_CONFIG = _diretorio_config() / "config.json"


CONFIG_PADRAO = {
    "ultima_pasta_entrada": "",
    "ultima_pasta_saida": "",
    "assinatura": {
        "pagina": 1,
        "x": 20,
        "y": 20,
        "largura": 250,
        "altura": 100,
        "modo": "manual",
        "termo": "",
        "posicao_termo": "abaixo",
        "deslocamento_x": 0,
        "deslocamento_y": 8
    },
    "modelo_carimbo": 1,
    "carimbo_selecionado": {
        "tipo": "interno",
        "modelo": 1,
        "caminho": ""
    },
    "carimbos_personalizados": [],
    "pasta_modelos_carimbo": r"D:\DOCS\Pictures\Assinatura\Modelos",
    "abrir_pasta_ao_finalizar": True,
    "ultimo_certificado": "",
    "motivo_assinatura": "Assinado digitalmente",
    "local_assinatura": "Brasil",
    "url_carimbo_tempo": "",
    "padrao_assinatura": "icp_adobe",
    # Validacao de longo prazo (LTV): desligada por padrao; o limite evita
    # que o PDF fique pesado quando a LCR da autoridade certificadora e grande.
    "ltv_ativo": False,
    "ltv_limite_kb": 300,
    "salvar_relatorio": True,
    "verificacao_online": True,
    # Animacoes da interface (esmaecimentos, brilho dos botoes etc.).
    "animacoes": True,
    "verificar_atualizacoes": True,
    "versao_ignorada": "",
    "repositorio_atualizacao": "",
    "estado_janelas": {}
}

# Chaves de versoes antigas que nao sao mais usadas.
CHAVES_OBSOLETAS = ("origem_certificado", "dll_pkcs11")


def _mesclar_config(padrao, atual):
    config = copy.deepcopy(padrao)

    for chave, valor in atual.items():
        if chave in CHAVES_OBSOLETAS:
            continue
        if (
            isinstance(valor, dict)
            and isinstance(config.get(chave), dict)
        ):
            config[chave].update(valor)
        else:
            config[chave] = valor

    selecionado = config.get("carimbo_selecionado") or {}
    if selecionado.get("tipo") != "personalizado" and selecionado.get("modelo") not in (1, 2):
        # Modelos internos antigos (3, 4...) foram substituidos por carimbos
        # personalizados; volta para o modelo 1.
        config["carimbo_selecionado"] = {"tipo": "interno", "modelo": 1, "caminho": ""}
        config["modelo_carimbo"] = 1

    if "carimbo_selecionado" not in atual and "modelo_carimbo" in atual:
        modelo = atual.get("modelo_carimbo", 1)
        config["carimbo_selecionado"] = {
            "tipo": "interno",
            "modelo": modelo if modelo in (1, 2) else 1,
            "caminho": ""
        }

    return config


def _carregar_json(caminho):
    with open(caminho, "r", encoding="utf-8") as arquivo:
        return json.load(arquivo)


def carregar_config():
    if not ARQUIVO_CONFIG.exists() and ARQUIVO_CONFIG_LEGADO.exists():
        try:
            config_legado = _carregar_json(ARQUIVO_CONFIG_LEGADO)
            config = _mesclar_config(CONFIG_PADRAO, config_legado)
            salvar_config(config)
            return config
        except Exception:
            pass

    if not ARQUIVO_CONFIG.exists():
        config = copy.deepcopy(CONFIG_PADRAO)
        salvar_config(config)
        return config

    try:
        config = _carregar_json(ARQUIVO_CONFIG)
    except Exception:
        config = copy.deepcopy(CONFIG_PADRAO)
        salvar_config(config)
        return config

    return _mesclar_config(CONFIG_PADRAO, config)


def salvar_config(config):
    ARQUIVO_CONFIG.parent.mkdir(parents=True, exist_ok=True)
    temporario = ARQUIVO_CONFIG.with_name(f"{ARQUIVO_CONFIG.name}.tmp")

    # Grava em arquivo temporario e troca de uma vez, para nao corromper
    # a configuracao se o programa for fechado no meio da gravacao.
    with open(temporario, "w", encoding="utf-8") as arquivo:
        json.dump(
            config,
            arquivo,
            indent=4,
            ensure_ascii=False
        )

    os.replace(temporario, ARQUIVO_CONFIG)


def obter_valor(chave, padrao=None):
    config = carregar_config()

    valor = config.get(chave)
    return padrao if valor is None else valor


def definir_valor(chave, valor):
    config = carregar_config()
    config[chave] = valor

    salvar_config(config)


def normalizar_assinatura(assinatura):
    assinatura = assinatura or {}

    return {
        "pagina": assinatura.get("pagina", 1),
        "x": assinatura.get("x", 20),
        "y": assinatura.get("y", 20),
        "largura": assinatura.get("largura", 250),
        "altura": assinatura.get("altura", 100),
        "modo": assinatura.get("modo", "manual"),
        "termo": assinatura.get("termo", ""),
        "posicao_termo": assinatura.get("posicao_termo", "abaixo"),
        "deslocamento_x": assinatura.get("deslocamento_x", 0),
        "deslocamento_y": assinatura.get("deslocamento_y", 8)
    }


def obter_assinatura():
    return normalizar_assinatura(carregar_config().get("assinatura"))


def definir_assinatura(
    pagina,
    x,
    y,
    largura,
    altura,
    modo=None,
    termo=None,
    posicao_termo=None,
    deslocamento_x=None,
    deslocamento_y=None
):
    config = carregar_config()
    assinatura_atual = config.get("assinatura", {})
    config["assinatura"] = {
        "pagina": pagina,
        "x": x,
        "y": y,
        "largura": largura,
        "altura": altura,
        "modo": modo if modo is not None else assinatura_atual.get("modo", "manual"),
        "termo": termo if termo is not None else assinatura_atual.get("termo", ""),
        "posicao_termo": posicao_termo if posicao_termo is not None else assinatura_atual.get("posicao_termo", "abaixo"),
        "deslocamento_x": deslocamento_x if deslocamento_x is not None else assinatura_atual.get("deslocamento_x", 0),
        "deslocamento_y": deslocamento_y if deslocamento_y is not None else assinatura_atual.get("deslocamento_y", 8)
    }

    salvar_config(config)


def obter_modelo_carimbo():
    config = carregar_config()

    carimbo = config.get("carimbo_selecionado", {})

    if carimbo.get("tipo") == "interno":
        modelo = int(carimbo.get("modelo", config.get("modelo_carimbo", 1)))
        return modelo if modelo in (1, 2) else 1

    modelo = int(config.get("modelo_carimbo", 1))
    return modelo if modelo in (1, 2) else 1


def definir_modelo_carimbo(modelo):
    config = carregar_config()
    modelo = int(modelo)
    if modelo not in (1, 2):
        modelo = 1
    config["modelo_carimbo"] = modelo
    config["carimbo_selecionado"] = {
        "tipo": "interno",
        "modelo": modelo,
        "caminho": ""
    }

    salvar_config(config)


def obter_carimbo_selecionado():
    config = carregar_config()
    carimbo = config.get("carimbo_selecionado") or {}

    if carimbo.get("tipo") == "personalizado":
        return {
            "tipo": "personalizado",
            "modelo": None,
            "caminho": carimbo.get("caminho", ""),
            "nome": carimbo.get("nome", ""),
            "campos": carimbo.get("campos", []),
            "origem_modelo_fundo": carimbo.get("origem_modelo_fundo", ""),
            "origem_modelo_interno": carimbo.get("origem_modelo_interno", "")
        }

    modelo = carimbo.get("modelo", config.get("modelo_carimbo", 1))

    return {
        "tipo": "interno",
        "modelo": modelo,
        "caminho": ""
    }


def definir_carimbo_selecionado(carimbo):
    config = carregar_config()

    if carimbo.get("tipo") == "personalizado":
        config["carimbo_selecionado"] = {
            "tipo": "personalizado",
            "modelo": None,
            "caminho": carimbo.get("caminho", ""),
            "nome": carimbo.get("nome", ""),
            "campos": carimbo.get("campos", []),
            "origem_modelo_fundo": carimbo.get("origem_modelo_fundo", ""),
            "origem_modelo_interno": carimbo.get("origem_modelo_interno", "")
        }
    else:
        modelo = int(carimbo.get("modelo", 1))
        if modelo not in (1, 2):
            modelo = 1
        config["modelo_carimbo"] = modelo
        config["carimbo_selecionado"] = {
            "tipo": "interno",
            "modelo": modelo,
            "caminho": ""
        }

    salvar_config(config)


def obter_carimbos_personalizados():
    config = carregar_config()

    return config.get("carimbos_personalizados", [])


def adicionar_carimbo_personalizado(nome, caminho, campos=None):
    config = carregar_config()
    carimbos = config.get("carimbos_personalizados", [])

    item = {
        "nome": nome,
        "caminho": caminho,
        "campos": campos or []
    }

    carimbos.append(item)
    config["carimbos_personalizados"] = carimbos
    salvar_config(config)

    return item


def atualizar_carimbo_personalizado(caminho, nome, campos=None):
    config = carregar_config()
    carimbos = config.get("carimbos_personalizados", [])

    for item in carimbos:
        if item.get("caminho") == caminho:
            item["nome"] = nome
            item["campos"] = campos or []
            break

    selecionado = config.get("carimbo_selecionado") or {}
    if selecionado.get("tipo") == "personalizado" and selecionado.get("caminho") == caminho:
        selecionado["nome"] = nome
        selecionado["campos"] = campos or []
        config["carimbo_selecionado"] = selecionado

    config["carimbos_personalizados"] = carimbos
    salvar_config(config)


def remover_carimbo_personalizado(caminho):
    config = carregar_config()
    carimbos = config.get("carimbos_personalizados", [])
    config["carimbos_personalizados"] = [
        item for item in carimbos if item.get("caminho") != caminho
    ]

    selecionado = config.get("carimbo_selecionado") or {}
    if selecionado.get("tipo") == "personalizado" and selecionado.get("caminho") == caminho:
        config["carimbo_selecionado"] = {
            "tipo": "interno",
            "modelo": config.get("modelo_carimbo", 1),
            "caminho": ""
        }

    salvar_config(config)
