# Publica a versao atual no GitHub Releases, para a atualizacao automatica.
#
# Antes: ajuste VERSAO em versao.py, gere os executaveis (gerar_executaveis.bat)
# e escreva as novidades em NOVIDADES.md.
#
# Uso (na pasta do projeto):
#   powershell -ExecutionPolicy Bypass -File .\publicar_versao.ps1

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

$versaoPy = Get-Content -LiteralPath "versao.py" -Raw
$versao = [regex]::Match($versaoPy, 'VERSAO\s*=\s*"([^"]+)"').Groups[1].Value
$repo = [regex]::Match($versaoPy, 'REPOSITORIO_ATUALIZACAO\s*=\s*"([^"]*)"').Groups[1].Value
if (-not $versao) { throw "Nao encontrei VERSAO em versao.py." }
if (-not $repo) { throw "Preencha REPOSITORIO_ATUALIZACAO em versao.py (usuario/repositorio)." }

$instalador = Join-Path $PSScriptRoot "dist\Instalador Assinador PDF.exe"
if (-not (Test-Path -LiteralPath $instalador)) {
    throw "Instalador nao encontrado. Rode gerar_executaveis.bat antes."
}

# Confere se o instalador foi gerado com esta versao.
$versaoExe = (Get-Item -LiteralPath $instalador).VersionInfo.ProductVersion
if ($versaoExe -ne $versao) {
    throw "O instalador em dist e da versao '$versaoExe', mas versao.py diz '$versao'. Gere os executaveis de novo."
}

# Resumo SHA-256 (o programa confere o download com ele).
$hash = (Get-FileHash -LiteralPath $instalador -Algorithm SHA256).Hash.ToLower()
$somas = Join-Path $PSScriptRoot "dist\SHA256SUMS.txt"
Set-Content -LiteralPath $somas -Value "$hash  Instalador Assinador PDF.exe" -Encoding ascii

$notas = Join-Path $PSScriptRoot "NOVIDADES.md"
if (-not (Test-Path -LiteralPath $notas)) {
    Set-Content -LiteralPath $notas -Value "Versao $versao" -Encoding utf8
}

$tag = "v$versao"
$gh = Get-Command gh -ErrorAction SilentlyContinue
if ($gh) {
    & gh release create $tag $instalador $somas --repo $repo --title "Assinador PDF - CBJ Signer $versao" --notes-file $notas
    if ($LASTEXITCODE -ne 0) { throw "O gh nao conseguiu publicar a versao." }
    Write-Host ""
    Write-Host "Versao $versao publicada em https://github.com/$repo/releases/tag/$tag"
} else {
    Write-Host ""
    Write-Host "GitHub CLI (gh) nao instalado. Publique manualmente:"
    Write-Host "  1. Abra https://github.com/$repo/releases/new"
    Write-Host "  2. Tag: $tag   Titulo: Assinador PDF - CBJ Signer $versao"
    Write-Host "  3. Descricao: o conteudo de NOVIDADES.md"
    Write-Host "  4. Anexe: dist\Instalador Assinador PDF.exe e dist\SHA256SUMS.txt"
    Write-Host "  5. Clique em 'Publish release'"
}
