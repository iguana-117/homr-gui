__version__ = "0.1.0"


class UserError(Exception):
    """Errore con un messaggio già adatto a essere mostrato nella finestra."""


class Cancelled(Exception):
    """L'utente ha annullato l'operazione."""
