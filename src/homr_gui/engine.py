"""Installa homr in un ambiente dedicato e lo esegue."""

import ctypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from homr_gui import Cancelled, UserError
from homr_gui.render import render

HOMR_VERSION = "1.0.0"
CUDA = "cuda"
CPU = "cpu"
RETRY_DELAYS = (5, 15)  # secondi di attesa prima di riprovare un download

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FROZEN_DIR: str | None = getattr(sys, "_MEIPASS", None)

GPU_FALLBACK = (
    "Error while trying to load model on the GPU",
    "Going on without GPU support",
    "falling back to CPU",
    "No GPU execution provider available",
    "Failed to create CUDAExecutionProvider",
)


def home() -> Path:
    custom = os.environ.get("HOMR_GUI_HOME")
    return Path(custom) if custom else Path(os.environ["LOCALAPPDATA"]) / "homr-gui"


def has_nvidia_gpu() -> bool:
    try:
        result = subprocess.run(
            ["nvidia-smi", "-L"], capture_output=True, text=True, timeout=10, creationflags=NO_WINDOW
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and "GPU 0" in result.stdout


def _uv() -> str:
    folder = Path(FROZEN_DIR) if FROZEN_DIR else Path(sys.executable).parent
    bundled = folder / "uv.exe"
    found = str(bundled) if bundled.is_file() else shutil.which("uv")
    if not found:
        raise UserError("uv non trovato.")
    return found


def _env_dir(engine: str) -> Path:
    return home() / f"env-{engine}"


def _marker(engine: str) -> Path:
    return _env_dir(engine) / "homr-gui-completo.txt"


def _python(engine: str) -> str:
    return str(_env_dir(engine) / "Scripts" / "python.exe")


def is_installed(engine: str) -> bool:
    """Vero solo se l'installazione, modelli compresi, è arrivata in fondo."""
    try:
        return _marker(engine).read_text(encoding="utf-8") == HOMR_VERSION
    except OSError:
        return False


def homr_command(engine: str, *args: str) -> list[str]:
    # Con "auto" homr usa CUDA e, se non parte, scrive nel log che passa alla CPU.
    gpu = "auto" if engine == CUDA else "no"
    return [_python(engine), "-m", "homr.main", "--gpu", gpu, *args]


def child_env() -> dict[str, str]:
    """Ambiente per uv e homr, senza tracce di altri Python o di PyInstaller."""
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith(("PYTHON", "_PYI", "_MEI"))
        and key.upper() not in {"VIRTUAL_ENV", "CONDA_PREFIX", "TCL_LIBRARY", "TK_LIBRARY", "UV_PYTHON"}
    }
    if FROZEN_DIR:
        parts = env.get("PATH", "").split(os.pathsep)
        env["PATH"] = os.pathsep.join(p for p in parts if not p.startswith(FROZEN_DIR))
    env["PYTHONUTF8"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    env["UV_PYTHON_INSTALL_DIR"] = str(home() / "python")
    # Riusa la cache di uv se c'è già; altrimenti la tiene qui, così remove_all() la elimina.
    default_cache = Path(os.environ.get("LOCALAPPDATA", "")) / "uv" / "cache"
    if "UV_CACHE_DIR" not in env and not default_cache.is_dir():
        env["UV_CACHE_DIR"] = str(home() / "uv-cache")
    return env


@contextmanager
def _system_dll_search():
    # PyInstaller imposta una cartella DLL che i processi figli erediterebbero.
    if not FROZEN_DIR:
        yield
        return
    kernel32 = ctypes.windll.kernel32
    kernel32.SetDllDirectoryW(None)
    try:
        yield
    finally:
        kernel32.SetDllDirectoryW(FROZEN_DIR)


@dataclass
class Event:
    kind: str  # "start", "finish", "empty", "download", "fallback"
    value: str = ""


def parse_line(line: str) -> Event | None:
    if match := re.fullmatch(r"Processing (p\d+\.png)", line):
        return Event("start", match[1])
    if match := re.fullmatch(r"Finished (p\d+\.png)", line):
        return Event("finish", match[1])
    if match := re.match(r"Skipping empty page \((p\d+\.png)\)", line):
        return Event("empty", match[1])
    if match := re.fullmatch(r"Downloaded .*\((\d+)%\)", line):
        return Event("download", match[1])
    if any(text in line for text in GPU_FALLBACK):
        return Event("fallback")
    return None


@dataclass
class Result:
    output: Path
    empty_pages: list[int] = field(default_factory=list)
    used_cpu_fallback: bool = False


def _page_number(name: str) -> int:
    return int(name[1:-4])


class Job:
    """Un'installazione o una conversione annullabile. Va usato da un thread di lavoro.

    on_log(riga) riceve il log; on_progress(testo, frazione) lo stato, con frazione
    None quando la durata non è nota.
    """

    def __init__(
        self, on_log: Callable[[str], None], on_progress: Callable[[str, float | None], None]
    ) -> None:
        self._log = on_log
        self._progress = on_progress
        self._cancelled = threading.Event()
        self._process: subprocess.Popen | None = None
        self._lock = threading.Lock()

    def cancel(self) -> None:
        with self._lock:
            self._cancelled.set()
            process = self._process
            if process and process.poll() is None:
                # /T chiude anche i figli: python.exe di un venv ne avvia un altro.
                subprocess.run(
                    ["taskkill", "/T", "/F", "/PID", str(process.pid)],
                    capture_output=True,
                    creationflags=NO_WINDOW,
                )

    def _check(self) -> None:
        if self._cancelled.is_set():
            raise Cancelled

    def _run(self, command: list[str], cwd: Path, on_event: Callable[[Event], None]) -> int:
        with self._lock:
            self._check()
            with _system_dll_search():
                process = subprocess.Popen(
                    command,
                    cwd=cwd,
                    env=child_env(),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,  # traduce anche \r, usato da homr per i download
                    encoding="utf-8",
                    errors="replace",
                    creationflags=NO_WINDOW,
                )
            self._process = process
        with process:
            for raw in process.stdout:
                line = raw.strip()
                if not line:
                    continue
                event = parse_line(line)
                if event:
                    on_event(event)
                if not event or event.kind != "download":
                    self._log(line)
        self._check()
        return process.returncode

    def install(self, engine: str) -> None:
        """Crea da zero l'ambiente, così un'installazione interrotta non lascia residui."""
        home().mkdir(parents=True, exist_ok=True)
        uv = _uv()
        env_dir = str(_env_dir(engine))
        _marker(engine).unlink(missing_ok=True)
        steps = [
            ("Preparo Python…", [uv, "venv", "--clear", "--managed-python", "--python", "3.12", env_dir]),
            (
                "Scarico homr e le librerie (può richiedere diversi minuti)…",
                [uv, "pip", "install", "--python", _python(engine), f"homr[{engine}]=={HOMR_VERSION}"],
            ),
            ("Scarico i modelli…", homr_command(engine, "--init")),
        ]
        for text, command in steps:
            self._progress(text, None)

            def on_event(event: Event, text: str = text) -> None:
                if event.kind == "download":
                    self._progress(f"{text} {event.value}%", int(event.value) / 100)

            code = self._run(command, home(), on_event)
            # Riprendere conserva pacchetti e modelli già scaricati.
            for delay in RETRY_DELAYS:
                if code == 0:
                    break
                self._progress(f"Non riuscito, riprovo tra {delay} secondi…", None)
                self._cancelled.wait(delay)
                self._progress(text, None)
                code = self._run(command, home(), on_event)
            if code != 0:
                raise UserError(
                    "Installazione non riuscita. Controlla la connessione e che il firewall non "
                    "blocchi i programmi appena installati, poi riprova. Il motivo è nei dettagli."
                )
        _marker(engine).write_text(HOMR_VERSION, encoding="utf-8")

    def convert(self, pdf: Path, pages: list[int], output: Path, engine: str) -> Result:
        jobs = home() / "lavori"
        jobs.mkdir(parents=True, exist_ok=True)
        folder = Path(tempfile.mkdtemp(dir=jobs))
        result = Result(output)
        total = len(pages)
        try:

            def on_render(index: int) -> None:
                self._check()
                self._progress(f"Converto la pagina {index} di {total} in immagine…", None)

            images = render(pdf, pages, folder, on_render)
            self._progress("Avvio homr…", 0)

            def on_event(event: Event) -> None:
                if event.kind == "fallback":
                    result.used_cpu_fallback = True
                elif event.kind == "empty":
                    result.empty_pages.append(_page_number(event.value))
                if event.kind in {"start", "finish", "empty"}:
                    index = images.index(event.value) + 1
                    done = index - 1 if event.kind == "start" else index
                    self._progress(f"Leggo la pagina {index} di {total}…", done / total)

            code = self._run(homr_command(engine, *images), folder, on_event)
            created = (folder / images[0]).with_suffix(".musicxml")
            if code != 0 or not created.is_file():
                if len(result.empty_pages) == total:
                    raise UserError("homr non ha trovato pentagrammi nelle pagine scelte.")
                raise UserError("homr si è fermato con un errore. Il motivo è nei dettagli.")
            _save(created, output)
            return result
        finally:
            shutil.rmtree(folder, ignore_errors=True)


def _save(created: Path, output: Path) -> None:
    # Passa da un file accanto alla destinazione: quella finale non è mai parziale.
    partial = output.with_name(output.name + ".tmp")
    try:
        shutil.copyfile(created, partial)
        os.replace(partial, output)
    except OSError as error:
        partial.unlink(missing_ok=True)
        rescued = home() / "recuperati"
        rescued.mkdir(parents=True, exist_ok=True)
        target = rescued / output.name
        shutil.copyfile(created, target)
        raise UserError(
            f"Non riesco a scrivere {output.name}: forse è aperto in un altro programma.\n"
            f"Il risultato è stato salvato qui:\n{target}"
        ) from error


def remove_all() -> None:
    """Elimina ambienti, modelli e Python scaricati. Conserva i file recuperati."""
    for name in (f"env-{CUDA}", f"env-{CPU}", "python", "uv-cache", "lavori"):
        folder = home() / name
        if folder.exists():
            shutil.rmtree(folder)
