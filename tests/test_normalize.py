import pytest

from app.nlu.normalize import normalize


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Двадцать два", "22"),
        ("сто десять киловатт", "110 киловатт"),
        ("ноль один", "0 1"),
        ("пэ ноль точка ноль один", "пэ 0 . 0 1"),
        ("семь с половиной кВт", "7.5 квт"),
        ("0,75 кВт", "0.75 квт"),
        ("Ошибка ЁЖ", "ошибка еж"),
        ("триста восемьдесят вольт", "380 вольт"),
        ("двести двадцать", "220"),
        ("двадцать ноль", "20 0"),
    ],
)
def test_normalize(raw: str, expected: str) -> None:
    assert normalize(raw) == expected
