from collections.abc import Callable
from pathlib import Path

import pypdfium2 as pdfium

from homr_gui import UserError

DPI = 300


def _open(pdf: Path) -> pdfium.PdfDocument:
    if not pdf.is_file():
        raise UserError(f"PDF non trovato:\n{pdf}")
    try:
        return pdfium.PdfDocument(pdf)
    except pdfium.PdfiumError as error:
        if "password" in str(error).lower():
            raise UserError("Il PDF è protetto da password.") from error
        raise UserError("Il file non è un PDF leggibile.") from error


def page_count(pdf: Path) -> int:
    with _open(pdf) as document:
        return len(document)


def render(pdf: Path, pages: list[int], folder: Path, on_page: Callable[[int], None]) -> list[str]:
    """Crea un PNG per pagina e restituisce i nomi, relativi a folder.

    I nomi sono solo ASCII perché OpenCV su Windows non apre percorsi accentati.
    on_page riceve il numero d'ordine prima di ogni pagina e può interrompere con un'eccezione.
    """
    names = []
    with _open(pdf) as document:
        for index, number in enumerate(pages, 1):
            on_page(index)
            name = f"p{number:04d}.png"
            page = document[number - 1]
            page.render(scale=DPI / 72).to_pil().convert("RGB").save(folder / name)
            page.close()
            names.append(name)
    return names
