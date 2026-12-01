import shutil

import fitz

import relatorio
from worker import AssinaturaWorker


class _WorkerTeste(AssinaturaWorker):
    def __init__(self, signer, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._signer = signer

    def _criar_signer(self):
        return self._signer


def _executar(worker):
    capturado = {}
    worker.concluido.connect(lambda resultados, info: capturado.update(r=resultados, i=info))
    worker.erro.connect(lambda texto: capturado.update(erro=texto))
    worker.run()  # sincrono, na propria thread do teste
    return capturado


def test_lote_gera_resultados_e_dados_do_relatorio(pdf_simples, signer_rsa, tmp_path):
    outro = tmp_path / "outro.pdf"
    shutil.copy(pdf_simples, outro)
    quebrado = tmp_path / "quebrado.pdf"
    quebrado.write_bytes(b"isto nao e um pdf")

    worker = _WorkerTeste(signer_rsa, [pdf_simples, outro, quebrado], tmp_path / "saida", "X")
    capturado = _executar(worker)

    assert "erro" not in capturado
    resultados, info = capturado["r"], capturado["i"]
    assert [r["status"] for r in resultados] == ["SUCESSO", "SUCESSO", "ERRO"]
    assert all(r["horario"] for r in resultados)
    assert info["certificado"]["titular"] == "FULANO DE TAL"
    assert info["certificado"]["documento"] == "12345678901"
    assert info["fim"] >= info["inicio"]

    caminho = relatorio.gerar_relatorio(tmp_path, resultados, info)
    with fitz.open(caminho) as doc:
        texto = "".join(p.get_text() for p in doc)
    assert "quebrado.pdf" in texto and "FULANO DE TAL" in texto


def test_cancelamento_registra_os_restantes(pdf_simples, signer_rsa, tmp_path):
    worker = _WorkerTeste(signer_rsa, [pdf_simples, pdf_simples], tmp_path / "saida", "X")
    worker.cancelar()
    resultados = _executar(worker)["r"]
    assert [r["status"] for r in resultados] == ["CANCELADO", "CANCELADO"]
