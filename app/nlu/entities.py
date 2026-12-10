"""Извлечение сущностей из реплики клиента на правилах.

Коды ошибок и номера параметров клиент обычно произносит по буквам: «о ц один», «пэ ноль точка ноль один».
Такие фрагменты собираются в «сегменты» (последовательности букв, цифр, точек и дефисов) и
сравниваются с кодами из базы знаний.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum

from app.knowledge.base import KnowledgeBase
from app.knowledge.models import DeviceType
from app.nlu.normalize import normalize_tokens

# Русские названия латинских букв (как их произносят по телефону)
LETTER_NAMES: dict[str, str] = {
    "а": "A", "эй": "A",
    "б": "B", "бэ": "B", "би": "B",
    "ц": "C", "це": "C", "цэ": "C", "си": "C",
    "д": "D", "дэ": "D", "ди": "D",
    "е": "E", "э": "E", "и": "I", "ай": "I",
    "ф": "F", "эф": "F",
    "г": "G", "гэ": "G", "джи": "G",
    "аш": "H", "ха": "H", "эйч": "H",
    "к": "K", "ка": "K", "кей": "K",
    "л": "L", "эл": "L", "эль": "L",
    "м": "M", "эм": "M",
    "н": "N", "эн": "N",
    "о": "O",
    "п": "P", "пэ": "P", "пи": "P",
    "кью": "Q",
    "р": "R", "эр": "R",
    "с": "S", "эс": "S",
    "т": "T", "тэ": "T", "ти": "T",
    "у": "U", "ю": "U",
    "в": "V", "вэ": "V", "ви": "V",
    "икс": "X",
    "з": "Z", "зэд": "Z", "зет": "Z",
    # частые слитные произношения
    "оц": "OC", "оу": "OU", "ол": "OL", "ош": "OH", "ул": "UL",
    "ерр": "ERR", "эрр": "ERR", "еррор": "ERR", "эррор": "ERR", "ер": "ER", "ош1": "OH1",
}  # fmt: skip

# Кириллические буквы, похожие на латинские (ASR иногда пишет «ос1» вместо «OC1»)
LOOKALIKE = str.maketrans("авекмнорстух", "ABEKMHOPCTYX")

ERROR_TRIGGERS = ("ошибк", "код", "авари", "пишет", "горит", "показывает", "высвечивает", "выдает", "мигает")
PARAM_TRIGGERS = ("параметр", "пункт", "настройк")


class Command(StrEnum):
    REPEAT = "repeat"
    SLOWER = "slower"
    BACK = "back"
    RESTART = "restart"
    OPERATOR = "operator"
    SEND_SCHEME = "send_scheme"
    WAIT = "wait"
    FRUSTRATION = "frustration"
    GOODBYE = "goodbye"


COMMAND_PATTERNS: list[tuple[Command, re.Pattern[str]]] = [
    (Command.OPERATOR, re.compile(
        r"\b(оператор\w*|инженер\w*|специалист\w*|человек\w*|живо\w+ (?:человек|голос)|сотрудник\w*|менеджер\w*)"
    )),
    (Command.FRUSTRATION, re.compile(
        r"\b(бесполезн\w*|достал\w*|надоел\w*|издевательств\w*|тупой|тупая|ничего не понимаешь|бред)"
    )),
    (Command.SLOWER, re.compile(r"\b(помедленнее|медленнее|не так быстро|слишком быстро)")),
    (Command.REPEAT, re.compile(
        r"\b(повтори\w*|еще раз|не расслышал\w*|не понял\w* что|что вы сказали|не услышал\w*)"
    )),
    (Command.RESTART, re.compile(r"\b(сначала|заново|с начала|другой вопрос)\b")),
    (Command.BACK, re.compile(r"^(назад|вернись\w*|вернит\w* назад|предыдущ\w+ шаг)\b")),
    (Command.SEND_SCHEME, re.compile(
        r"\b(пришли\w*|отправ\w*|скин\w*|вышли\w*)\b.*\b(схем\w*|инструкци\w*|руководств\w*|ссылк\w*)"
    )),
    (Command.WAIT, re.compile(
        r"\b(подожди\w*|минуточку|минутку|секунду|секундочку|сейчас посмотрю|сейчас гляну|одну минуту)"
    )),
    (Command.GOODBYE, re.compile(r"^(до свидания|всего доброго|спасибо до свидания|пока)\b")),
]  # fmt: skip

YES = re.compile(
    r"^(да|ага|угу|верно|так точно|правильно|конечно|точно|получилось|помогло|готово|сделал\w*|"
    r"есть|ок|окей|хорошо|давай\w*|подтверждаю|все верно|да да)\b"
)
NO = re.compile(
    r"^(нет|неа|не верно|неверно|не правильно|неправильно|никак|не так|не то|не\b)"
    r"|\bне (?:получа|получил|получит|помог|работа|вышл|выход|сбрасыва|исчез|пропа)\w*"
    r"|\b(?:нету|отсутству\w*)\b"
)
DONT_KNOW = re.compile(r"\b(не знаю|без понятия|не помню|не могу сказать|не уверен\w*|понятия не имею)\b")

DEVICE_PATTERNS: list[tuple[DeviceType, re.Pattern[str]]] = [
    (DeviceType.SOFT_STARTER, re.compile(r"\b(упп|плавн\w* пуск\w*|софт ?стартер\w*|пускател\w* плавн\w*)")),
    (DeviceType.VFD, re.compile(r"\b(пч|частотн\w*|частотник\w*|преобразовател\w* частот\w*|инвертор\w*)")),
]

POWER = re.compile(r"(\d+(?:\.\d+)?)\s*(?:квт|киловатт\w*|кв)\b")


class YesNo(StrEnum):
    YES = "yes"
    NO = "no"
    DONT_KNOW = "dont_know"


@dataclass
class Entities:
    text: str  # нормализованный текст
    commands: list[Command] = field(default_factory=list)
    yes_no: YesNo | None = None
    device_type: DeviceType | None = None
    series: str | None = None
    power_kw: float | None = None
    error_code: str | None = None
    error_code_known: bool = False
    parameter: str | None = None
    parameter_known: bool = False


COMMON_WORD_LETTERS = {"и", "а", "в", "с", "у", "к", "о", "э"}

Piece = tuple[str, str]  # (исходный токен, латинский фрагмент)


def _piece(t: str) -> str | None:
    if t in LETTER_NAMES:
        return LETTER_NAMES[t]
    if t.isdigit() or t in {".", "-"} or re.fullmatch(r"\d+\.\d+", t):
        return t
    if re.fullmatch(r"[a-z]+\d*|[a-z]*\d+[a-z]*\d*", t):
        return t.upper()
    if re.fullmatch(r"[а-я]{1,3}\d+[а-я]?\d*", t) and set(re.sub(r"\d", "", t)) <= set("авекмнорстух"):
        return t.translate(LOOKALIKE)
    return None


def _segments(tokens: list[str]) -> list[tuple[int, list[Piece]]]:
    """Последовательности токенов, которые могут быть частью кода: буквы по-русски, цифры, «.», «-»."""
    segs: list[tuple[int, list[Piece]]] = []
    cur: list[Piece] = []
    start = 0
    for i, t in enumerate(tokens):
        piece = _piece(t)
        if piece is None:
            if cur:
                segs.append((start, cur))
            cur = []
            continue
        if not cur:
            start = i
        cur.append((t, piece))
    if cur:
        segs.append((start, cur))
    return segs


def _join(pieces: list[Piece]) -> str:
    return "".join(p for _, p in pieces)


def _subsequences(start: int, pieces: list[Piece]) -> list[tuple[int, str]]:
    """Все непрерывные подпоследовательности, от длинных к коротким."""
    n = len(pieces)
    out = []
    for length in range(n, 0, -1):
        for i in range(0, n - length + 1):
            out.append((start + i, _join(pieces[i : i + length])))
    return out


def _trim_common(pieces: list[Piece]) -> list[Piece]:
    """Убирает по краям однобуквенные союзы и предлоги («и», «в», «с»...)."""
    i, j = 0, len(pieces)
    while i < j and pieces[j - 1][0] in COMMON_WORD_LETTERS:
        j -= 1
    while i < j and pieces[i][0] in COMMON_WORD_LETTERS - {"о", "э"}:
        i += 1
    return pieces[i:j]


def canonical(code: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", code.upper().translate(LOOKALIKE))


def _after_trigger(tokens: list[str], start: int, triggers: tuple[str, ...], window: int = 3) -> bool:
    return any(tokens[j].startswith(triggers) for j in range(max(0, start - window), start))


class EntityExtractor:
    def __init__(self, kb: KnowledgeBase) -> None:
        self.kb = kb
        self._codes = {canonical(e.code): e.code for e in kb.errors}
        self._code_spoken = sorted(
            ((s.lower().replace("ё", "е"), e.code) for e in kb.errors for s in e.spoken),
            key=lambda x: -len(x[0]),
        )
        self._params = {canonical(p.number): p.number for p in kb.parameters}
        self._series_aliases = sorted(
            ((a.lower(), d.series) for d in kb.devices for a in [*d.aliases, d.series]),
            key=lambda x: -len(x[0]),
        )
        self._series_canon = {canonical(d.series): d.series for d in kb.devices}

    def extract(self, raw: str) -> Entities:
        tokens = normalize_tokens(raw)
        text = " ".join(tokens)
        ent = Entities(text=text)

        for cmd, pat in COMMAND_PATTERNS:
            if pat.search(text):
                ent.commands.append(cmd)

        if DONT_KNOW.search(text):
            ent.yes_no = YesNo.DONT_KNOW
        elif NO.search(text):
            ent.yes_no = YesNo.NO
        elif YES.search(text):
            ent.yes_no = YesNo.YES

        for dtype, pat in DEVICE_PATTERNS:
            if pat.search(text):
                ent.device_type = dtype
                break

        if m := POWER.search(text):
            ent.power_kw = float(m.group(1))

        self._extract_series(text, tokens, ent)
        self._extract_error(text, tokens, ent)
        self._extract_parameter(tokens, ent)
        return ent

    def _extract_series(self, text: str, tokens: list[str], ent: Entities) -> None:
        padded = f" {text} "
        for alias, series in self._series_aliases:
            if f" {alias} " in padded:
                ent.series = series
                break
        else:
            for _start, pieces in _segments(tokens):
                c = canonical(_join(pieces))
                if c in self._series_canon:
                    ent.series = self._series_canon[c]
                    break
        if ent.series and not ent.device_type:
            dev = self.kb.device(ent.series)
            ent.device_type = dev.type if dev else None

    def _extract_error(self, text: str, tokens: list[str], ent: Entities) -> None:
        padded = f" {text} "
        for spoken, code in self._code_spoken:
            if f" {spoken} " in padded:
                ent.error_code, ent.error_code_known = code, True
                return
        segs = _segments(tokens)
        for start, pieces in segs:
            for _, sub in _subsequences(start, pieces):
                c = canonical(sub)
                if c in self._codes and len(c) >= 2:
                    ent.error_code, ent.error_code_known = self._codes[c], True
                    return
        # код не из базы, но явно назван после слова «ошибка»
        for start, pieces in segs:
            seg = _join(_trim_common(pieces))
            c = canonical(seg)
            if (
                re.search(r"[A-Z]", c)
                and 2 <= len(c) <= 7
                and _after_trigger(tokens, start, ERROR_TRIGGERS)
                and canonical(seg) not in self._series_canon
            ):
                ent.error_code = c
                return

    def _extract_parameter(self, tokens: list[str], ent: Entities) -> None:
        for start, pieces in _segments(tokens):
            seg = _join(_trim_common(pieces))
            c = canonical(seg)
            if not re.search(r"\d", c):
                continue
            known = next(
                (self._params[canonical(sub)] for _, sub in _subsequences(start, pieces)
                 if canonical(sub) in self._params and re.search(r"\d", sub)),
                None,
            )
            if known:
                c = canonical(known)
                if c in self._codes and not _after_trigger(tokens, start, PARAM_TRIGGERS):
                    continue
                ent.parameter, ent.parameter_known = self._params[c], True
                return
            if _after_trigger(tokens, start, PARAM_TRIGGERS) and c != canonical(ent.error_code or ""):
                # без буквы: «параметр ноль ноль один» → ищем по цифрам
                if c.isdigit():
                    hits = [num for can, num in self._params.items() if re.sub(r"\D", "", can) == c]
                    if len(set(hits)) == 1:
                        ent.parameter, ent.parameter_known = hits[0], True
                        return
                ent.parameter = seg.upper()
                return
