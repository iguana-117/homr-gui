import sys
import threading
import time
from pathlib import Path

import pytest

from homr_gui import Cancelled, UserError, engine
from homr_gui.render import page_count

FAKE = str(Path(__file__).with_name("fake_homr.py"))


@pytest.fixture
def convert(home, pdf, tmp_path, monkeypatch):
    def run(mode="ok", pages=(2, 3), output=None, job=None):
        monkeypatch.setattr(engine, "homr_command", lambda _, *args: [sys.executable, FAKE, mode, *args])
        job = job or engine.Job(lambda _: None, lambda *_: None)
        return job.convert(pdf, list(pages), output or tmp_path / "Uscita è.musicxml", engine.CPU)

    return run


def no_leftovers(home):
    return not list((home / "lavori").iterdir())


def test_output_goes_where_asked(convert, home, pdf):
    result = convert()
    assert result.output.read_text(encoding="utf-8") == "p0002.png p0003.png"
    assert not result.empty_pages and not result.used_cpu_fallback
    assert not list(pdf.parent.glob("*.png"))
    assert no_leftovers(home)


def test_progress(convert):
    seen = []
    convert(job=engine.Job(lambda _: None, lambda _, fraction: seen.append(fraction)))
    assert [f for f in seen if f is not None] == [0, 0, 0.5, 0.5, 1]


def test_warnings(convert):
    assert convert("first-empty").empty_pages == [2]
    assert convert("fallback").used_cpu_fallback


@pytest.mark.parametrize(("mode", "text"), [("crash", "errore"), ("empty", "pentagrammi")])
def test_failure_keeps_existing_output(convert, home, tmp_path, mode, text):
    output = tmp_path / "vecchio.musicxml"
    output.write_text("vecchio")
    with pytest.raises(UserError, match=text):
        convert(mode, output=output)
    assert output.read_text() == "vecchio"
    assert no_leftovers(home)


def test_result_is_rescued_when_output_is_not_writable(convert, home, tmp_path):
    output = tmp_path / "occupato.musicxml"
    output.mkdir()
    with pytest.raises(UserError, match="recuperati"):
        convert(output=output)
    assert (home / "recuperati" / "occupato.musicxml").is_file()
    assert not list(tmp_path.glob("*.tmp"))


def test_cancel(convert, home, tmp_path):
    job = engine.Job(lambda _: None, lambda *_: None)
    threading.Timer(1.5, job.cancel).start()
    start = time.monotonic()
    with pytest.raises(Cancelled):
        convert("slow", output=tmp_path / "x.musicxml", job=job)
    assert time.monotonic() - start < 15
    assert not (tmp_path / "x.musicxml").exists()
    assert no_leftovers(home)


@pytest.mark.parametrize(
    ("line", "kind", "value"),
    [
        ("Processing p0002.png", "start", "p0002.png"),
        ("Finished p0002.png", "finish", "p0002.png"),
        ("Skipping empty page (p0002.png): No staffs", "empty", "p0002.png"),
        ("Downloaded 3 of 100 MB (3%)", "download", "3"),
        ("Onnxruntime is not using GPU and therefore falling back to CPU. This is slow.", "fallback", ""),
    ],
)
def test_parse_line(line, kind, value):
    assert engine.parse_line(line) == engine.Event(kind, value)


def test_other_lines_are_ignored():
    assert engine.parse_line("Finished parsing 12 staves") is None


def test_marker_must_match_version(home):
    assert not engine.is_installed(engine.CPU)
    marker = home / "env-cpu" / "homr-gui-completo.txt"
    marker.parent.mkdir(parents=True)
    marker.write_text("0.0.1")
    assert not engine.is_installed(engine.CPU)
    marker.write_text(engine.HOMR_VERSION)
    assert engine.is_installed(engine.CPU)


def test_unreadable_pdf(tmp_path):
    bad = tmp_path / "x.pdf"
    bad.write_text("non un pdf")
    with pytest.raises(UserError, match="leggibile"):
        page_count(bad)


@pytest.mark.parametrize(("failures", "installed"), [(2, True), (3, False)])
def test_install_retries(home, monkeypatch, failures, installed):
    monkeypatch.setattr(engine, "RETRY_DELAYS", (0, 0))
    job = engine.Job(lambda _: None, lambda *_: None)
    calls = []

    def run(command, *_):
        calls.append(command)
        (home / "env-cpu").mkdir(exist_ok=True)
        attempts = sum("--init" in c for c in calls)
        return int("--init" in command and attempts <= failures)

    monkeypatch.setattr(job, "_run", run)
    if installed:
        job.install(engine.CPU)
    else:
        with pytest.raises(UserError):
            job.install(engine.CPU)
    assert engine.is_installed(engine.CPU) == installed
    assert len(calls) == 5  # venv e pacchetti una volta, modelli tre
