import tempfile
import pikepdf
from pikepdf import ObjectStreamMode


def normalizar_pdf(caminho_original):

    arquivo_temp = tempfile.NamedTemporaryFile(
        suffix=".pdf",
        delete=False
    )

    arquivo_temp.close()

    with pikepdf.open(caminho_original) as pdf:

        pdf.save(
            arquivo_temp.name,
            object_stream_mode=ObjectStreamMode.disable
        )

    return arquivo_temp.name
