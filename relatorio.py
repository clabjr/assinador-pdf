import csv

from datetime import (
    datetime
)

from pathlib import (
    Path
)


def gerar_relatorio(
    pasta_saida,
    resultados
):
    """
    Gera um relatório CSV contendo
    o resultado do processamento.

    resultados:
    [
        {
            "pdf": "...",
            "status": "SUCESSO",
            "saida": "...",
            "erro": ""
        }
    ]
    """

    timestamp = (
        datetime.now().strftime(
            "%Y%m%d_%H%M%S"
        )
    )

    caminho = (
        Path(pasta_saida)
        /
        f"relatorio_assinatura_{timestamp}.csv"
    )

    with open(
        caminho,
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as arquivo:

        writer = csv.writer(
            arquivo,
            delimiter=";"
        )

        writer.writerow([

            "PDF",

            "Status",

            "Arquivo Gerado",

            "Erro"
        ])

        for item in resultados:

            writer.writerow([

                item.get(
                    "pdf",
                    ""
                ),

                item.get(
                    "status",
                    ""
                ),

                item.get(
                    "saida",
                    ""
                ),

                item.get(
                    "erro",
                    ""
                )
            ])

    return str(
        caminho
    )
