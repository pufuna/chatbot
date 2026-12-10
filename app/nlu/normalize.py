"""Нормализация распознанного текста: регистр, «ё», числительные словами → цифры."""

from __future__ import annotations

import re

UNITS = {
    "ноль": 0, "нуль": 0,
    "один": 1, "одна": 1, "одно": 1, "одну": 1,
    "два": 2, "две": 2, "три": 3, "четыре": 4, "пять": 5,
    "шесть": 6, "семь": 7, "восемь": 8, "девять": 9,
}  # fmt: skip
TEENS = {
    "десять": 10, "одиннадцать": 11, "двенадцать": 12, "тринадцать": 13, "четырнадцать": 14,
    "пятнадцать": 15, "шестнадцать": 16, "семнадцать": 17, "восемнадцать": 18, "девятнадцать": 19,
}  # fmt: skip
TENS = {
    "двадцать": 20, "тридцать": 30, "сорок": 40, "пятьдесят": 50,
    "шестьдесят": 60, "семьдесят": 70, "восемьдесят": 80, "девяносто": 90,
}  # fmt: skip
HUNDREDS = {
    "сто": 100, "двести": 200, "триста": 300, "четыреста": 400, "пятьсот": 500,
    "шестьсот": 600, "семьсот": 700, "восемьсот": 800, "девятьсот": 900,
}  # fmt: skip

SEPARATORS = {"точка": ".", "запятая": ".", "тире": "-", "дефис": "-"}

_TOKEN = re.compile(r"\d+\.\d+|[a-zа-я0-9]+|[.\-]")


def tokenize(text: str) -> list[str]:
    text = text.lower().replace("ё", "е")
    # «0,75» → «0.75»; запятая между словами — просто разделитель
    text = re.sub(r"(\d),(\d)", r"\1.\2", text)
    return _TOKEN.findall(text)


def _compose_numbers(tokens: list[str]) -> list[str]:
    """Склеивает «двадцать два» → «22», «сто десять» → «110». «ноль один» остаётся «0 1»."""
    out: list[str] = []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t in HUNDREDS or t in TENS or t in TEENS or t in UNITS:
            value = 0
            if t in HUNDREDS:
                value += HUNDREDS[t]
                i += 1
                t = tokens[i] if i < len(tokens) else ""
                if t in TEENS:
                    value += TEENS[t]
                    i += 1
                    t = ""
            if t in TENS:
                value += TENS[t]
                i += 1
                t = tokens[i] if i < len(tokens) else ""
            if t in TEENS and value == 0:
                value += TEENS[t]
                i += 1
            elif t in UNITS and (value == 0 or UNITS[t] != 0):
                value += UNITS[t]
                i += 1
            out.append(str(value))
            continue
        if t in SEPARATORS:
            out.append(SEPARATORS[t])
        else:
            out.append(t)
        i += 1
    # «пять с половиной» → «5.5»
    joined: list[str] = []
    j = 0
    while j < len(out):
        if (
            j + 2 < len(out)
            and out[j].isdigit()
            and out[j + 1] == "с"
            and out[j + 2] in {"половиной", "половинкой"}
        ):
            joined.append(f"{out[j]}.5")
            j += 3
            continue
        joined.append(out[j])
        j += 1
    return joined


def normalize_tokens(text: str) -> list[str]:
    return _compose_numbers(tokenize(text))


def normalize(text: str) -> str:
    return " ".join(normalize_tokens(text))
