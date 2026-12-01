import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPoint, Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def pdf_com_termo(pdf_simples):
    return pdf_simples  # a pagina 2 tem "Gestor Tecnico:"


def _arrastar(widget, inicio, fim):
    # O QTest envia o movimento com o botao pressionado (registrado no mousePress).
    QTest.mousePress(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, inicio)
    QTest.mouseMove(widget, fim)
    QTest.mouseRelease(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, fim)


def test_redimensionar_pelo_canto_mantem_o_topo(app, pdf_com_termo):
    from editor_assinatura import EditorAssinaturaDialog

    dialogo = EditorAssinaturaDialog(str(pdf_com_termo))
    dialogo.resize(850, 650)
    dialogo.show()
    app.processEvents()

    box = dialogo.virtual_page.box_assinatura
    topo_antes = dialogo.sb_y.value() + dialogo.sb_h.value()
    largura_antes = dialogo.sb_w.value()
    canto = QPoint(box.width() - 3, box.height() - 3)

    _arrastar(box, canto, QPoint(box.width() + 60, box.height() + 20))
    app.processEvents()

    assert dialogo.sb_w.value() > largura_antes
    assert abs(dialogo.sb_y.value() + dialogo.sb_h.value() - topo_antes) <= 1
    proporcao = dialogo.sb_w.value() / dialogo.sb_h.value()
    assert abs(proporcao - box.proporcao) < 0.1
    dialogo.reject()


def test_previa_por_termo_arrastar_muda_o_deslocamento(app, pdf_com_termo):
    from editor_assinatura import PreviaTermoDialog

    configuracao = {
        "termo": "Gestor Tecnico:", "posicao_termo": "abaixo",
        "deslocamento_x": 0, "deslocamento_y": 8, "largura": 250, "altura": 100,
    }
    dialogo = PreviaTermoDialog([str(pdf_com_termo)], configuracao)
    dialogo.resize(900, 680)
    dialogo.show()
    app.processEvents()

    assert "pagina 2" in dialogo.lbl_situacao.text()
    box = dialogo.virtual_page.box_assinatura
    assert box.isVisible()

    meio = QPoint(box.width() // 2, box.height() // 2)
    _arrastar(box, meio, meio + QPoint(40, 30))
    app.processEvents()

    desloc_x, desloc_y, largura, _altura = dialogo.resultado()
    escala = dialogo.virtual_page.scale
    assert abs(desloc_x - round(40 / escala)) <= 2
    assert abs(desloc_y - (8 + round(30 / escala))) <= 2
    assert largura == 250
    dialogo.reject()


def test_previa_por_termo_sem_termo_no_pdf(app, pdf_com_termo):
    from editor_assinatura import PreviaTermoDialog

    dialogo = PreviaTermoDialog([str(pdf_com_termo)], {
        "termo": "Texto que nao existe", "largura": 250, "altura": 100,
    })
    dialogo.show()
    app.processEvents()
    assert "nao encontrado" in dialogo.lbl_situacao.text()
    assert not dialogo.virtual_page.box_assinatura.isVisible()
    dialogo.reject()
