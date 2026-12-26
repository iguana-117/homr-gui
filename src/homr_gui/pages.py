import re

from homr_gui import UserError


def parse_pages(text: str, page_count: int) -> list[int]:
    """Converte "1,3-5" in [1, 3, 4, 5]. Testo vuoto = tutte le pagine.

    Le pagine sono in ordine crescente e senza doppioni.
    """
    if not text.strip():
        return list(range(1, page_count + 1))
    pages: set[int] = set()
    for part in text.split(","):
        match = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", part, re.ASCII)
        if not match:
            raise UserError(f"Pagine non valide: «{part.strip()}». Scrivi per esempio 2-7 oppure 1,3-5.")
        first = int(match[1])
        last = int(match[2] or first)
        if first > last:
            raise UserError(f"Intervallo invertito: {first}-{last}.")
        if first < 1 or last > page_count:
            raise UserError(f"Il PDF ha {page_count} pagine: «{part.strip()}» è fuori intervallo.")
        pages.update(range(first, last + 1))
    return sorted(pages)
