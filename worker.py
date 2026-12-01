from datetime import datetime

from PyQt6.QtCore import QThread, pyqtSignal

import politica_icp
from assinatura import assinar_pdf, verificar_validade_certificado
from config_manager import carregar_config


def _dados_certificado(cert):
    """Informacoes do certificado para o relatorio do lote."""
    dados = {}
    try:
        subject = cert.subject.native
        nome = subject.get("common_name") or subject.get("organization_name") or ""
        documento = ""
        if ":" in nome:
            nome, documento = nome.split(":", 1)
        dados["titular"] = nome.strip()
        dados["documento"] = documento.strip()
    except Exception:
        pass
    try:
        issuer = cert.issuer.native
        dados["emissor"] = issuer.get("common_name") or issuer.get("organization_name") or ""
    except Exception:
        pass
    try:
        validade = cert["tbs_certificate"]["validity"]
        inicio = validade["not_before"].native.astimezone().strftime("%d/%m/%Y")
        fim = validade["not_after"].native.astimezone().strftime("%d/%m/%Y")
        dados["validade"] = f"{inicio} a {fim}"
    except Exception:
        pass
    try:
        dados["serial"] = f"{cert.serial_number:X}"
        dados["thumbprint"] = cert.sha1.hex().upper()
    except Exception:
        pass
    return dados


def _dados_configuracao(config, pasta_saida, ltv_ativo, limite_kb):
    padrao = politica_icp.normalizar_padrao(config.get("padrao_assinatura"))
    tsa = (config.get("url_carimbo_tempo") or "").strip()
    politica = politica_icp.escolher_politica(padrao, bool(tsa))
    return {
        "padrao": politica_icp.PADROES.get(padrao, padrao),
        "politica": politica.nome if politica else "",
        "carimbo_tempo": tsa,
        "ltv": f"Sim (limite de {limite_kb} KB por arquivo)" if ltv_ativo else "Nao",
        "motivo": config.get("motivo_assinatura") or "",
        "local": config.get("local_assinatura") or "",
        "pasta_saida": str(pasta_saida),
    }


class AssinaturaWorker(QThread):
    log = pyqtSignal(str)
    progresso = pyqtSignal(int, int)
    concluido = pyqtSignal(list, dict)
    erro = pyqtSignal(str)

    def __init__(self, arquivos_pdf, pasta_saida, cert_thumbprint):
        super().__init__()
        self.arquivos_pdf = list(arquivos_pdf)
        self.pasta_saida = pasta_saida
        self.cert_thumbprint = cert_thumbprint
        self.cancelado = False

    def cancelar(self):
        self.cancelado = True

    def _criar_signer(self):
        from win_cert_manager import criar_signer_windows

        return criar_signer_windows(self.cert_thumbprint)

    def _contexto_ltv(self):
        import verificador

        return verificador.contexto_validacao(online=True)

    def run(self):
        sucessos = 0
        erros = 0
        cancelados = 0
        resultados = []
        total = len(self.arquivos_pdf)
        info = {"inicio": datetime.now()}

        try:
            # A configuracao e lida uma unica vez: todos os PDFs do lote
            # usam exatamente os mesmos parametros.
            config = carregar_config()
            ltv_ativo = bool(config.get("ltv_ativo"))
            limite_kb = int(config.get("ltv_limite_kb") or 300)

            self.log.emit("\nAbrindo certificado do Windows...")
            signer = self._criar_signer()
            info["certificado"] = _dados_certificado(signer.signing_cert)
            info["configuracao"] = _dados_configuracao(
                config, self.pasta_saida, ltv_ativo, limite_kb
            )
            # Certificado vencido: interrompe antes de tentar o primeiro arquivo.
            verificar_validade_certificado(signer.signing_cert)

            contexto_ltv = None
            if ltv_ativo:
                # Um unico contexto para o lote: cada LCR e baixada uma vez.
                contexto_ltv = self._contexto_ltv()

            self.log.emit(f"\n{total} PDF(s) para assinar.\n")

            for indice, pdf in enumerate(self.arquivos_pdf, start=1):
                if self.cancelado:
                    cancelados = total - indice + 1
                    for restante in self.arquivos_pdf[indice - 1:]:
                        resultados.append({
                            "pdf": restante,
                            "status": "CANCELADO",
                            "saida": "",
                            "erro": "Cancelado pelo usuario",
                            "horario": "",
                        })
                    self.log.emit("\nProcessamento cancelado pelo usuario.\n")
                    break

                horario = datetime.now().strftime("%H:%M:%S")
                try:
                    self.log.emit(f"[{indice}/{total}] Assinando:\n{pdf}")
                    saida = assinar_pdf(pdf, signer, self.pasta_saida, config)
                    item = {
                        "pdf": pdf,
                        "status": "SUCESSO",
                        "saida": saida,
                        "erro": "",
                        "horario": horario,
                    }
                    self.log.emit(f"OK -> {saida}")

                    if contexto_ltv is not None:
                        from ltv import adicionar_ltv

                        resultado_ltv = adicionar_ltv(saida, contexto_ltv, limite_kb)
                        item["ltv"] = resultado_ltv.descricao
                        self.log.emit(f"   {resultado_ltv.descricao}")

                    self.log.emit("")
                    sucessos += 1
                    resultados.append(item)
                except Exception as erro_pdf:
                    erros += 1
                    resultados.append({
                        "pdf": pdf,
                        "status": "ERRO",
                        "saida": "",
                        "erro": str(erro_pdf),
                        "horario": horario,
                    })
                    self.log.emit(f"ERRO ->\n{pdf}\n{erro_pdf}\n")

                self.progresso.emit(indice, total)

            info["fim"] = datetime.now()
            resumo = (
                "\nPROCESSAMENTO CONCLUIDO\n\n"
                f"Total de PDFs: {total}\n\n"
                f"Assinados com sucesso: {sucessos}\n\n"
                f"Com erro: {erros}\n\n"
                f"Cancelados: {cancelados}\n"
            )
            self.log.emit(resumo)
            self.concluido.emit(resultados, info)
        except Exception as erro_geral:
            self.erro.emit(str(erro_geral))
