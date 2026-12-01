# Assinador PDF - CBJ Signer

Aplicativo desktop (PyQt6 + pyHanko) para assinar PDFs em lote no Windows. Os certificados vêm do Repositório de Certificados do Windows (pasta *Pessoal*), o que cobre tokens e cartões A3 (SafeSign, GD, Certisign, e-CPF, e-CNPJ, OAB) e certificados A1 instalados. Chaves RSA e ECDSA são suportadas.

## Como executar

```powershell
python -m venv venv
.\venv\Scripts\pip.exe install -r requirements.txt
.\venv\Scripts\python.exe interface.py
```

## Recursos

- Assinatura em lote, com cancelamento seguro e relatório do lote em PDF (certificado usado, configuração, resumo e situação de cada arquivo).
- **Verificar Assinaturas**: confere quem assinou, quando, a política, se o documento foi alterado e se o certificado é confiável neste computador (autoridades do repositório do Windows; consulta de revogação on-line opcional).
- **Menu do botão direito** do Explorador: "Assinar com CBJ Signer" e "Verificar assinaturas (CBJ Signer)" em PDFs, "Assinar PDFs da pasta com CBJ Signer" em pastas.
- **Validação de longo prazo (LTV), opcional**: grava no PDF as LCR/OCSP do momento da assinatura (dicionário `/DSS`, fora do trecho assinado). Se passar do limite `ltv_limite_kb` (padrão 300 KB), o arquivo fica sem LTV.
- **Validade do certificado**: certificados vencidos são bloqueados; aviso quando faltam 30 dias ou menos.
- Arquivos podem ser escolhidos em "Selecionar Arquivos" ou arrastados para a janela (PDFs ou pastas; de uma pasta são usados os PDFs do primeiro nível).
- A pasta de destino sugerida é a mesma dos arquivos originais.
- **Política de assinatura ICP-Brasil** (veja abaixo).
- **Várias assinaturas no mesmo PDF**: cada assinatura recebe um campo próprio (`Assinatura1`, `Assinatura2`...). As assinaturas existentes são preservadas.
- **Motivo e local** da assinatura editáveis na tela.
- **Carimbo do tempo (opcional)**: informe o endereço de um servidor de carimbo do tempo (RFC 3161) para que a data e a hora da assinatura sejam atestadas por ele, e não pelo relógio do computador.
- Posicionamento do carimbo visual manual (editor visual, com o carimbo real na página e redimensionamento pelo canto) ou por termo no documento, como `Gestor Tecnico:` (com pré-visualização em cada PDF e ajuste do deslocamento arrastando o carimbo). O modo por termo exige PDF com texto pesquisável; PDFs escaneados precisam de OCR antes.
- Carimbos visuais internos ou personalizados (imagem + campos do certificado), com importação e exportação.

## Política de assinatura ICP-Brasil

Por padrão, as assinaturas seguem a política **PA_PAdES_AD_RB v1.3** do ITI (OID `2.16.76.1.7.1.11.1.3`, válida de 23/07/2025 a 22/10/2037). Quando um servidor de carimbo do tempo é informado, a política passa a ser a **PA_PAdES_AD_RT v1.3** (OID `2.16.76.1.7.1.12.1.3`), porque a AD-RB proíbe carimbo do tempo.

A assinatura leva exatamente os atributos exigidos pela política: `contentType`, `messageDigest`, `signingCertificateV2` e `sigPolicyId` (mais o `signatureTimeStampToken`, não assinado, na AD-RT). As chaves aceitas são RSA de 2048 bits ou mais e ECDSA de 256 bits ou mais, com SHA-256.

O campo **Padrão** da tela oferece três opções:

| Opção | Dicionário do PDF | Observação |
|---|---|---|
| ICP-Brasil – compatível com Adobe Reader (recomendado) | `Adobe.PPKLite` / `ETSI.CAdES.detached` | O Adobe Reader valida normalmente (desde que a AC Raiz da ICP-Brasil esteja como confiável). |
| ICP-Brasil – dicionário PBAD estrito | `PBAD_PAdES` / `PBAD.PAdES` | É o dicionário descrito literalmente na política. O Adobe Reader só valida com o plugin PBAD PAdES do ITI. |
| PAdES simples | `Adobe.PPKLite` / `ETSI.CAdES.detached` | Sem política ICP-Brasil. |

O OID, o endereço e o resumo de cada política estão em `politica_icp.py`. Os testes (`tests/test_politica_icp.py`) conferem esses valores com cópias dos arquivos oficiais do ITI (`tests/fixtures/icp_brasil`). Para conferir uma assinatura, use o verificador oficial: https://validar.iti.gov.br

## Configuração

As preferências ficam em `%APPDATA%\AssinadorPDF\config.json`. O arquivo `config.example.json` documenta o formato.

Chaves que só podem ser alteradas no arquivo:

| Chave | Uso |
|---|---|
| `pasta_modelos_carimbo` | Pasta cujas imagens aparecem automaticamente como modelos de carimbo. Vazio desativa. |

## Comportamento em caso de erro

- Se a gravação falhar por um problema estrutural do PDF, o arquivo é reparado (pikepdf) e a assinatura é tentada de novo. Isso **não** acontece com PDFs que já têm assinatura, porque a reparação reescreve o arquivo e invalidaria as assinaturas existentes.
- Erros de certificado, de disco, de carimbo do tempo ou de termo não encontrado não disparam a reparação.
- O PDF assinado é gravado primeiro como `*.parcial` e só recebe o nome final quando a assinatura termina, então nunca fica um arquivo incompleto com nome de assinado.

## Testes

```powershell
.\venv\Scripts\pip.exe install -r requirements-dev.txt
.\venv\Scripts\python.exe -m pytest tests
```

Os testes assinam PDFs de verdade com um certificado de teste gerado na hora e validam o resultado. Eles não usam a configuração do usuário nem o Repositório do Windows.

## Versão e atualização automática

A versão fica em um só lugar: `VERSAO` em `versao.py`. Ela aparece no título da janela, na tela "Sobre", no instalador e nas propriedades dos arquivos `.exe` (Propriedades → Detalhes).

As novas versões são publicadas no **GitHub Releases** de um repositório **público**, informado em `REPOSITORIO_ATUALIZACAO` (`versao.py`) ou na chave `repositorio_atualizacao` da configuração. Ao abrir, o programa consulta a última Release em segundo plano. Se houver versão mais nova, oferece **Atualizar agora**, **Lembrar depois** ou **Ignorar esta versão**. A tela "Sobre" tem o botão **Verificar atualizações**.

Ao atualizar, o programa:

1. baixa o instalador anexado à Release;
2. confere o SHA-256 com o resumo publicado pelo GitHub ou com o `SHA256SUMS.txt` da Release (sem resumo, ou com resumo diferente, a atualização é recusada);
3. fecha e executa o instalador em modo de atualização (`/atualizar /pid=N`), que espera o programa terminar, substitui os arquivos e abre a nova versão.

Configurações e carimbos são mantidos. A verificação automática pode ser desligada com `"verificar_atualizacoes": false` na configuração.

### Publicar uma nova versão

1. Altere `VERSAO` em `versao.py` (ex.: `2.2.0`).
2. Escreva as novidades em `NOVIDADES.md`; o texto aparece para o usuário no aviso de atualização.
3. Envie as alterações para o GitHub (GitHub Desktop: *Commit* e *Push*).
4. No site do repositório, aba **Actions** > **Publicar versao** > **Run workflow**.

O servidor do GitHub roda os testes, gera os executáveis a partir do código do repositório e cria a Release `v2.2.0` com o instalador e o `SHA256SUMS.txt`. Se algum teste falhar, nada é publicado. A cada envio para o GitHub, o fluxo **Testes** também roda sozinho.

Alternativa manual: gerar os executáveis com `gerar_executaveis.bat` e rodar `publicar_versao.ps1`.

## Empacotamento

Dê dois cliques em `gerar_executaveis.bat`. O script:

1. usa o ambiente `venv` se ele estiver íntegro; se o Python que o criou não existir mais, usa (ou cria) o ambiente `venv313` com `C:\Program Files\Python313\python.exe`;
2. instala as dependências (`requirements-dev.txt`);
3. roda os testes e para se algum falhar;
4. gera, nesta ordem, `Assinador PDF.exe`, `CBJ Signer Menu.exe` (lançador do menu do botão direito), `Desinstalador Assinador PDF.exe` e `Instalador Assinador PDF.exe` na pasta `dist`.

O registro completo fica em `build_log.txt`. O instalador inclui os outros executáveis, por isso é gerado por último. Ele instala em `%LOCALAPPDATA%\Programs\AssinadorPDF`, cria atalhos na Área de Trabalho e no Menu Iniciar e registra o menu do botão direito do Explorador (somente para o usuário atual; o desinstalador remove).

O `interface.spec` deixa de fora o módulo opcional de análise de layout do PyMuPDF (modelos ONNX, numpy, onnxruntime), que o Assinador não usa.
