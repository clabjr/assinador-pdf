from PyQt6.QtCore import QThread, pyqtSignal

from assinatura import assinar_pdf
from config_manager import carregar_config
from win_cert_manager import criar_signer_windows


class AssinaturaWorker(QThread):
    log = pyqtSignal(str)
    progresso = pyqtSignal(int, int)
    concluido = pyqtSignal(list)
    erro = pyqtSignal(str)

    def __init__(self, arquivos_pdf, pasta_saida, cert_thumbprint):
        super().__init__()
        self.arquivos_pdf = list(arquivos_pdf)
        self.pasta_saida = pasta_saida
        self.cert_thumbprint = cert_thumbprint
        self.cancelado = False

    def cancelar(self):
        self.cancelado = True

    def run(self):
        sucessos = 0
        erros = 0
        cancelados = 0
        resultados = []
        total = len(self.arquivos_pdf)

        try:
            # A configuracao e lida uma unica vez: todos os PDFs do lote
            # usam exatamente os mesmos parametros.
            config = carregar_config()

            self.log.emit("\nAbrindo certificado do Windows...")
            signer = criar_signer_windows(self.cert_thumbprint)

            self.log.emit(f"\n{total} PDF(s) para assinar.\n")

            for indice, pdf in enumerate(self.arquivos_pdf, start=1):
                if self.cancelado:
                    cancelados = total - indice + 1
                    self.log.emit("\nProcessamento cancelado pelo usuario.\n")
                    break

                try:
                    self.log.emit(f"[{indice}/{total}] Assinando:\n{pdf}")
                    saida = assinar_pdf(pdf, signer, self.pasta_saida, config)
                    sucessos += 1
                    resultados.append({
                        "pdf": pdf,
                        "status": "SUCESSO",
                        "saida": saida,
                        "erro": "",
                    })
                    self.log.emit(f"OK -> {saida}\n")
                except Exception as erro_pdf:
                    erros += 1
                    resultados.append({
                        "pdf": pdf,
                        "status": "ERRO",
                        "saida": "",
                        "erro": str(erro_pdf),
                    })
                    self.log.emit(f"ERRO ->\n{pdf}\n{erro_pdf}\n")

                self.progresso.emit(indice, total)

            resumo = (
                "\nPROCESSAMENTO CONCLUIDO\n\n"
                f"Total de PDFs: {total}\n\n"
                f"Assinados com sucesso: {sucessos}\n\n"
                f"Com erro: {erros}\n\n"
                f"Cancelados: {cancelados}\n"
            )
            self.log.emit(resumo)
            self.concluido.emit(resultados)
        except Exception as erro_geral:
            self.erro.emit(str(erro_geral))
