"""Informacoes de versao gravadas nos .exe (Propriedades > Detalhes).

Usado apenas pelos arquivos .spec do PyInstaller.
"""
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)

from versao import DESENVOLVEDOR, NOME_APP, VERSAO, versao_tupla


def info_versao(nome_arquivo, descricao):
    numeros = versao_tupla(VERSAO) + (0,)
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=numeros, prodvers=numeros),
        kids=[
            StringFileInfo([
                StringTable("041604B0", [
                    StringStruct("CompanyName", DESENVOLVEDOR),
                    StringStruct("FileDescription", descricao),
                    StringStruct("FileVersion", VERSAO),
                    StringStruct("InternalName", nome_arquivo),
                    StringStruct("OriginalFilename", f"{nome_arquivo}.exe"),
                    StringStruct("ProductName", NOME_APP),
                    StringStruct("ProductVersion", VERSAO),
                ])
            ]),
            VarFileInfo([VarStruct("Translation", [0x0416, 1200])]),
        ],
    )
