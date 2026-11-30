from pathlib import Path

import pytest
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign.validation import validate_pdf_signature
from pyhanko_certvalidator import ValidationContext

import assinatura
from assinatura import ErroAssinatura, assinar_pdf, pdf_possui_assinaturas


def _assinaturas(caminho):
    with open(caminho, "rb") as arquivo:
        leitor = PdfFileReader(arquivo)
        resultado = []
        for sig in leitor.embedded_signatures:
            status = validate_pdf_signature(
                sig, ValidationContext(trust_roots=[sig.signer_cert])
            )
            resultado.append({
                "campo": sig.field_name,
                "intacta": status.intact and status.valid,
                "cobre_tudo": status.coverage.name,
                "motivo": sig.sig_object.get("/Reason"),
                "local": sig.sig_object.get("/Location"),
                "subfilter": sig.sig_object.get("/SubFilter"),
            })
        return resultado


def _sem_parciais(pasta):
    return not list(Path(pasta).glob("*.parcial"))


def test_assina_e_usa_motivo_local_e_pades(pdf_simples, signer_rsa, config_base, tmp_path):
    saida = Path(assinar_pdf(pdf_simples, signer_rsa, tmp_path / "out", config_base))

    assert saida.name == "documento_assinado.pdf"
    [sig] = _assinaturas(saida)
    assert sig["intacta"]
    assert sig["campo"] == "Assinatura1"
    assert sig["motivo"] == "Motivo de teste"
    assert sig["local"] == "Cuiaba"
    assert sig["subfilter"] == "/ETSI.CAdES.detached"
    assert _sem_parciais(tmp_path / "out")


def test_assinatura_ecdsa(pdf_simples, signer_ec, config_base, tmp_path):
    saida = assinar_pdf(pdf_simples, signer_ec, tmp_path, config_base)
    [sig] = _assinaturas(saida)
    assert sig["intacta"]


def test_segunda_assinatura_preserva_a_primeira(pdf_simples, signer_rsa, config_base, tmp_path):
    primeira = assinar_pdf(pdf_simples, signer_rsa, tmp_path / "a", config_base)
    assert pdf_possui_assinaturas(primeira)

    segunda = assinar_pdf(primeira, signer_rsa, tmp_path / "b", config_base)
    sigs = _assinaturas(segunda)

    assert [s["campo"] for s in sigs] == ["Assinatura1", "Assinatura2"]
    assert all(s["intacta"] for s in sigs)


def test_nome_de_saida_nao_sobrescreve(pdf_simples, signer_rsa, config_base, tmp_path):
    a = assinar_pdf(pdf_simples, signer_rsa, tmp_path, config_base)
    b = assinar_pdf(pdf_simples, signer_rsa, tmp_path, config_base)
    assert Path(a).name == "documento_assinado.pdf"
    assert Path(b).name == "documento_assinado_1.pdf"


def test_posicao_por_termo(pdf_simples, signer_rsa, config_base, tmp_path):
    config_base["assinatura"].update({"modo": "termo", "termo": "Gestor Tecnico:"})
    saida = assinar_pdf(pdf_simples, signer_rsa, tmp_path, config_base)

    import fitz

    with fitz.open(saida) as doc:
        paginas_com_assinatura = [
            pagina.number for pagina in doc if list(pagina.widgets())
        ]
        [widget] = list(doc[1].widgets())
        termo = doc[1].search_for("Gestor Tecnico:")[0]

    assert paginas_com_assinatura == [1]
    # Carimbo logo abaixo do termo (deslocamento vertical padrao = 8).
    assert abs(widget.rect.y0 - (termo.y1 + 8)) < 1.5
    assert abs(widget.rect.x0 - termo.x0) < 1.5


def test_termo_ausente_falha_sem_deixar_arquivo(pdf_simples, signer_rsa, config_base, tmp_path, monkeypatch):
    config_base["assinatura"].update({"modo": "termo", "termo": "Nao existe"})
    chamadas = []
    monkeypatch.setattr(assinatura, "normalizar_pdf", lambda p: chamadas.append(p))

    with pytest.raises(ErroAssinatura, match="nao encontrado"):
        assinar_pdf(pdf_simples, signer_rsa, tmp_path / "out", config_base)

    assert chamadas == []  # nao tentou "reparar" o PDF
    assert not list((tmp_path / "out").glob("*"))


def test_pagina_inexistente(pdf_simples, signer_rsa, config_base, tmp_path):
    config_base["assinatura"]["pagina"] = 5
    with pytest.raises(ErroAssinatura, match="pagina 5"):
        assinar_pdf(pdf_simples, signer_rsa, tmp_path, config_base)


def test_falha_estrutural_repara_pdf_sem_assinatura(pdf_simples, signer_rsa, config_base, tmp_path, monkeypatch):
    original = assinatura._gravar_assinatura
    chamadas = []

    def falha_na_primeira(caminho, *args):
        chamadas.append(Path(caminho))
        if len(chamadas) == 1:
            raise ValueError("xref quebrada")
        return original(caminho, *args)

    monkeypatch.setattr(assinatura, "_gravar_assinatura", falha_na_primeira)
    saida = assinar_pdf(pdf_simples, signer_rsa, tmp_path / "out", config_base)

    assert len(chamadas) == 2
    assert chamadas[1] != pdf_simples
    assert not chamadas[1].exists()  # temporario removido
    assert _assinaturas(saida)[0]["intacta"]


def test_falha_estrutural_nao_repara_pdf_ja_assinado(pdf_simples, signer_rsa, config_base, tmp_path, monkeypatch):
    assinado = assinar_pdf(pdf_simples, signer_rsa, tmp_path / "a", config_base)
    reparos = []
    monkeypatch.setattr(assinatura, "normalizar_pdf", lambda p: reparos.append(p))

    def sempre_falha(*args):
        raise ValueError("estrutura estranha")

    monkeypatch.setattr(assinatura, "_gravar_assinatura", sempre_falha)

    with pytest.raises(ErroAssinatura, match="ja possui assinatura"):
        assinar_pdf(assinado, signer_rsa, tmp_path / "b", config_base)

    assert reparos == []


def test_erro_de_certificado_nao_tenta_reparar(pdf_simples, signer_rsa, config_base, tmp_path, monkeypatch):
    from pyhanko.sign.general import SigningError

    reparos = []
    monkeypatch.setattr(assinatura, "normalizar_pdf", lambda p: reparos.append(p))

    def falha_certificado(*args):
        raise SigningError("token removido")

    monkeypatch.setattr(assinatura, "_gravar_assinatura", falha_certificado)

    with pytest.raises(SigningError):
        assinar_pdf(pdf_simples, signer_rsa, tmp_path, config_base)
    assert reparos == []


def test_falha_na_gravacao_nao_deixa_parcial(pdf_simples, signer_rsa, config_base, tmp_path, monkeypatch):
    from pyhanko.sign import signers

    def explode(self, *args, **kwargs):
        raise RuntimeError("falha no meio")

    monkeypatch.setattr(signers.PdfSigner, "sign_pdf", explode)
    monkeypatch.setattr(assinatura, "normalizar_pdf", lambda p: (_ for _ in ()).throw(RuntimeError("x")))

    with pytest.raises(RuntimeError):
        assinar_pdf(pdf_simples, signer_rsa, tmp_path / "out", config_base)

    assert not list((tmp_path / "out").glob("*"))


def test_carimbo_personalizado_inexistente(pdf_simples, signer_rsa, config_base, tmp_path):
    config_base["carimbo_selecionado"] = {"tipo": "personalizado", "caminho": str(tmp_path / "x.png")}
    with pytest.raises(ErroAssinatura, match="carimbo personalizado"):
        assinar_pdf(pdf_simples, signer_rsa, tmp_path, config_base)


def test_carimbo_personalizado(pdf_simples, signer_rsa, config_base, tmp_path):
    from PIL import Image

    imagem = tmp_path / "fundo.png"
    Image.new("RGBA", (600, 200), (200, 220, 255, 255)).save(imagem)
    config_base["carimbo_selecionado"] = {
        "tipo": "personalizado",
        "caminho": str(imagem),
        "campos": {"elementos": [{"campo": "nome", "rotulo": "Nome"}, {"campo": "documento"}]},
    }
    saida = assinar_pdf(pdf_simples, signer_rsa, tmp_path / "o", config_base)
    assert _assinaturas(saida)[0]["intacta"]


def test_carimbo_de_tempo_opcional(config_base):
    from pyhanko.sign.timestamps import HTTPTimeStamper

    assert assinatura._criar_timestamper(config_base) is None
    config_base["url_carimbo_tempo"] = "  http://tsa.exemplo/tsr  "
    assert isinstance(assinatura._criar_timestamper(config_base), HTTPTimeStamper)


def test_tsa_inacessivel_gera_mensagem_clara(pdf_simples, signer_rsa, config_base, tmp_path, monkeypatch):
    from pyhanko.sign.timestamps import TimestampRequestError

    def falha(*args):
        raise TimestampRequestError("sem rede")

    monkeypatch.setattr(assinatura, "_gravar_assinatura", falha)
    config_base["url_carimbo_tempo"] = "http://tsa.exemplo"
    with pytest.raises(ErroAssinatura, match="carimbo do tempo"):
        assinar_pdf(pdf_simples, signer_rsa, tmp_path, config_base)
