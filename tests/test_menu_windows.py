import os
import time

import fila_arquivos
import integracao_windows
import lancador


def test_pedidos_de_uma_selecao_sao_juntados(tmp_path):
    fila_arquivos.gravar_pedido("assinar", [r"C:\a.pdf"], tmp_path)
    fila_arquivos.gravar_pedido("assinar", [r"C:\b.pdf"], tmp_path)
    fila_arquivos.gravar_pedido("assinar", [r"C:\A.PDF"], tmp_path)  # repetido
    fila_arquivos.gravar_pedido("verificar", [r"C:\c.pdf"], tmp_path)

    assert not fila_arquivos.fila_pronta(tmp_path)  # acabaram de chegar
    assert fila_arquivos.fila_pronta(tmp_path, agora=time.time() + 5)

    pedidos = fila_arquivos.consumir_fila(tmp_path)
    assert pedidos == {"assinar": [r"C:\a.pdf", r"C:\b.pdf"], "verificar": [r"C:\c.pdf"]}
    assert fila_arquivos.consumir_fila(tmp_path) == {}
    assert not list(tmp_path.iterdir())


def test_interpretar_argumentos():
    assert fila_arquivos.interpretar_argumentos(["verificar", "x.pdf"]) == ("verificar", ["x.pdf"])
    assert fila_arquivos.interpretar_argumentos(["--verificar", "x.pdf"]) == ("verificar", ["x.pdf"])
    assert fila_arquivos.interpretar_argumentos(["x.pdf", "y.pdf"]) == ("assinar", ["x.pdf", "y.pdf"])
    assert fila_arquivos.interpretar_argumentos(["--fila"]) == ("assinar", [])


def test_limpar_fila_antiga(tmp_path):
    antigo = fila_arquivos.gravar_pedido("assinar", ["a.pdf"], tmp_path)
    passado = time.time() - 24 * 3600
    os.utime(antigo, (passado, passado))
    novo = fila_arquivos.gravar_pedido("assinar", ["b.pdf"], tmp_path)

    fila_arquivos.limpar_fila_antiga(tmp_path)

    assert not antigo.exists() and novo.exists()


def test_lancador_grava_pedido(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    # So a fila e testada aqui: no Windows o lancador tambem abriria o programa.
    monkeypatch.setattr(lancador.sys, "platform", "teste")
    assert lancador.principal(["assinar", r"C:\pasta\doc.pdf"]) == 0
    pedidos = fila_arquivos.consumir_fila()
    assert pedidos == {"assinar": [r"C:\pasta\doc.pdf"]}


def test_receptor_entrega_os_pedidos(tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QApplication

    from instancia import ReceptorPedidos

    QApplication.instance() or QApplication([])
    # Sem o mutex real do Windows (o programa pode estar aberto durante os testes).
    import instancia

    monkeypatch.setattr(instancia, "_criar_mutex", lambda: (None, False))
    recebidos = []
    receptor = ReceptorPedidos(pasta=tmp_path)
    receptor.pedidos.connect(recebidos.append)

    pedido = fila_arquivos.gravar_pedido("assinar", ["x.pdf"], tmp_path)
    receptor.verificar()
    assert recebidos == []  # ainda dentro do intervalo de silencio

    passado = time.time() - 5
    os.utime(pedido, (passado, passado))
    receptor.verificar()
    assert recebidos == [{"assinar": ["x.pdf"]}]


def test_entradas_do_registro():
    entradas = integracao_windows.entradas_menu(r"C:\Users\u\AppData\Local\Programs\AssinadorPDF")
    chaves = [chave for chave, _valores, _comando in entradas]
    assert r"SystemFileAssociations\.pdf\shell\CBJSigner.Assinar" in chaves
    assert r"Directory\shell\CBJSigner.Assinar" in chaves
    for _chave, valores, comando in entradas:
        assert valores["MultiSelectModel"] == "Player"
        assert comando.startswith('"C:\\Users\\u\\AppData\\Local\\Programs\\AssinadorPDF\\CBJ Signer Menu.exe" ')
        assert comando.endswith('"%1"')
