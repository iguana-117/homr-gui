import pytest
from PIL import Image


@pytest.fixture
def home(tmp_path, monkeypatch):
    folder = tmp_path / "casa"
    monkeypatch.setenv("HOMR_GUI_HOME", str(folder))
    return folder


@pytest.fixture
def pdf(tmp_path):
    path = tmp_path / "Città però.pdf"
    pages = [Image.new("RGB", (100, 140), "white") for _ in range(4)]
    pages[0].save(path, save_all=True, append_images=pages[1:])
    return path
