import json

from PIL import Image

import config_manager
import seletor_carimbo


def _preparar(tmp_path, monkeypatch, config):
    arquivo = tmp_path / "cfg" / "config.json"
    arquivo.parent.mkdir()
    arquivo.write_text(json.dumps(config), encoding="utf-8")
    monkeypatch.setattr(config_manager, "ARQUIVO_CONFIG", arquivo)
    return arquivo


def test_preserva_carimbos_do_usuario_e_le_pasta_configurada(tmp_path, monkeypatch):
    pasta = tmp_path / "modelos"
    pasta.mkdir()
    Image.new("RGB", (900, 280)).save(pasta / "Modelo_3.png")
    proprio = tmp_path / "meu.png"
    Image.new("RGB", (900, 280)).save(proprio)

    _preparar(tmp_path, monkeypatch, {
        "pasta_modelos_carimbo": str(pasta),
        "carimbos_personalizados": [
            {"nome": "Meu carimbo", "caminho": str(proprio), "campos": []},
            {"nome": "Sumiu", "caminho": str(tmp_path / "x.png"),
             "origem_modelo_fundo": str(tmp_path / "x.png"), "campos": []},
        ],
        "carimbo_selecionado": {"tipo": "personalizado", "caminho": str(proprio), "nome": "Meu carimbo"},
    })

    seletor_carimbo.sincronizar_modelos_de_fundo()
    config = config_manager.carregar_config()
    nomes = [item["nome"] for item in config["carimbos_personalizados"]]

    assert nomes == ["Modelo 3", "Meu carimbo"]
    assert config["carimbo_selecionado"]["caminho"] == str(proprio)

    # Rodar de novo nao duplica nada.
    seletor_carimbo.sincronizar_modelos_de_fundo()
    assert len(config_manager.carregar_config()["carimbos_personalizados"]) == 2


def test_pasta_inexistente_nao_apaga_carimbos_do_usuario(tmp_path, monkeypatch):
    proprio = tmp_path / "meu.png"
    Image.new("RGB", (900, 280)).save(proprio)
    _preparar(tmp_path, monkeypatch, {
        "pasta_modelos_carimbo": str(tmp_path / "nao_existe"),
        "carimbos_personalizados": [{"nome": "Meu", "caminho": str(proprio), "campos": []}],
    })

    seletor_carimbo.sincronizar_modelos_de_fundo()
    assert [i["nome"] for i in config_manager.carregar_config()["carimbos_personalizados"]] == ["Meu"]


def test_layout_padrao_com_textos_fixos_e_escala(tmp_path, monkeypatch):
    pasta = tmp_path / "modelos"
    pasta.mkdir()
    Image.new("RGB", (1376, 386), (10, 10, 40)).save(pasta / "Modelo_1.png")      # escuro
    Image.new("RGB", (1376, 386), (240, 240, 240)).save(pasta / "Modelo_2.png")   # claro
    _preparar(tmp_path, monkeypatch, {
        "pasta_modelos_carimbo": str(pasta),
        # layout antigo (versao 3) e substituido pelo novo
        "carimbos_personalizados": [{
            "nome": "Modelo 1", "caminho": str(pasta / "Modelo_1.png"),
            "origem_modelo_fundo": str(pasta / "Modelo_1.png"),
            "campos": {"x": 41, "y": 90, "versao_layout_modelo_fundo": 3, "elementos": []},
        }],
    })

    seletor_carimbo.sincronizar_modelos_de_fundo()
    escuro, claro = config_manager.carregar_config()["carimbos_personalizados"]

    for item in (escuro, claro):
        campos = item["campos"]
        assert campos["versao_layout_modelo_fundo"] == seletor_carimbo.VERSAO_LAYOUT_MODELO_FUNDO
        assert campos["largura_base"] == 1376
        assert [t["texto"] for t in campos["textos_fixos"]][0] == "Assinado por:"
        assert campos["textos_fixos"][0]["sublinhado"] is True

    assert escuro["campos"]["cor"] == "#ffffff"
    assert claro["campos"]["cor"] == "#1e293b"
    assert {t["cor"] for t in escuro["campos"]["textos_fixos"]} == {"#ffffff"}

    # Imagem com metade da resolucao: bloco e textos fixos reescalados.
    campos = escuro["campos"]
    bloco = seletor_carimbo._normalizar_bloco(campos, 688, 193)
    escalado = seletor_carimbo.escalar_bloco(bloco, campos, 688)
    assert escalado["x"] == round(campos["x"] / 2)
    assert escalado["textos_fixos"][0]["tamanho"] == round(campos["textos_fixos"][0]["tamanho"] / 2)


def test_personalizacao_salva_nao_e_substituida(tmp_path, monkeypatch):
    pasta = tmp_path / "modelos"
    pasta.mkdir()
    Image.new("RGB", (1376, 386)).save(pasta / "Modelo_1.png")
    _preparar(tmp_path, monkeypatch, {"pasta_modelos_carimbo": str(pasta)})

    seletor_carimbo.sincronizar_modelos_de_fundo()
    config = config_manager.carregar_config()
    config["carimbos_personalizados"][0]["campos"]["x"] = 333
    config["carimbos_personalizados"][0]["campos"]["textos_fixos"].pop()
    config_manager.salvar_config(config)

    seletor_carimbo.sincronizar_modelos_de_fundo()
    campos = config_manager.carregar_config()["carimbos_personalizados"][0]["campos"]
    assert campos["x"] == 333
    assert len(campos["textos_fixos"]) == 2


def test_imagem_alterada_atualiza_cores_se_nao_editado(tmp_path, monkeypatch):
    import os

    pasta = tmp_path / "modelos"
    pasta.mkdir()
    imagem = pasta / "Modelo_1.png"
    Image.new("RGB", (1376, 386), (240, 240, 240)).save(imagem)
    _preparar(tmp_path, monkeypatch, {"pasta_modelos_carimbo": str(pasta)})
    seletor_carimbo.sincronizar_modelos_de_fundo()
    assert config_manager.carregar_config()["carimbos_personalizados"][0]["campos"]["cor"] == "#1e293b"

    # Fundo trocado por um escuro: o layout padrao e recalculado.
    Image.new("RGB", (1376, 386), (10, 10, 30)).save(imagem)
    os.utime(imagem, (1, 2_000_000_000))
    seletor_carimbo.sincronizar_modelos_de_fundo()
    config = config_manager.carregar_config()
    assert config["carimbos_personalizados"][0]["campos"]["cor"] == "#ffffff"

    # Depois de editado pelo usuario, nunca e substituido.
    config["carimbos_personalizados"][0]["campos"].update({"editado_pelo_usuario": True, "x": 7})
    config_manager.salvar_config(config)
    os.utime(imagem, (1, 2_100_000_000))
    seletor_carimbo.sincronizar_modelos_de_fundo()
    assert config_manager.carregar_config()["carimbos_personalizados"][0]["campos"]["x"] == 7
