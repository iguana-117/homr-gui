import pytest

from homr_gui import UserError
from homr_gui.pages import parse_pages


@pytest.mark.parametrize(
    ("text", "expected"),
    [("", [1, 2, 3, 4]), (" ", [1, 2, 3, 4]), ("2-4", [2, 3, 4]), ("1, 3 - 4", [1, 3, 4]), ("3,1,3", [1, 3])],
)
def test_valid(text, expected):
    assert parse_pages(text, 4) == expected


@pytest.mark.parametrize("text", ["0", "5", "2-9", "3-1", "a", "1,,2", "1;2", "-3"])
def test_invalid(text):
    with pytest.raises(UserError):
        parse_pages(text, 4)
