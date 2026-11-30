import json

import config_manager


def test_remove_chaves_obsoletas_e_completa_padrao():
    config = config_manager._mesclar_config(
        config_manager.CONFIG_PADRAO,
        {"dll_pkcs11": "x.dll", "origem_certificado": "pkcs11", "assinatura": {"x": 99}},
    )
    assert "dll_pkcs11" not in config
    assert "origem_certificado" not in config
    assert config["assinatura"]["x"] == 99
    assert config["assinatura"]["largura"] == 250
    assert config["url_carimbo_tempo"] == ""


def test_salvar_e_carregar(tmp_path, monkeypatch):
    arquivo = tmp_path / "AssinadorPDF" / "config.json"
    monkeypatch.setattr(config_manager, "ARQUIVO_CONFIG", arquivo)
    monkeypatch.setattr(config_manager, "ARQUIVO_CONFIG_LEGADO", tmp_path / "nao_existe.json")

    config_manager.definir_valor("motivo_assinatura", "Aprovado")

    assert json.loads(arquivo.read_text(encoding="utf-8"))["motivo_assinatura"] == "Aprovado"
    assert config_manager.obter_valor("motivo_assinatura") == "Aprovado"
    assert not list(arquivo.parent.glob("*.tmp"))
