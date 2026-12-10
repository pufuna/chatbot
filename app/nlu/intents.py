"""Определение намерения клиента на правилах (ключевые слова).

На этапе 5 сюда добавится классификатор на локальных эмбеддингах; интерфейс ``classify`` сохранится.
"""

from __future__ import annotations

import re
from enum import StrEnum

from app.nlu.entities import Entities


class Intent(StrEnum):
    ERROR_CODE = "error_code"
    SYMPTOM = "symptom"
    SETUP = "setup"
    WIRING = "wiring"
    PARAMETER_INFO = "parameter_info"


SYMPTOM = re.compile(
    r"\b(не крутит\w*|не вращает\w*|не запускает\w*|не стартует|не включает\w*|не работает|гуд\w+|"
    r"шум\w*|греет\w*|перегрева\w*|выбива\w+|отключает\w*|вырубает\w*|дым\w*|запах\w*|"
    r"не реагирует|не разгоняет\w*|рывк\w*|дергает\w*|вибрац\w*|не горит|погас\w*|не светит\w*|"
    r"не тормоз\w*|не останавлива\w*|самопроизвольно|сам по себе|пищит)"
)
WIRING = re.compile(
    r"\b(подключ\w*|соедин\w*|схем\w*|клемм\w*|провод\w*|кабел\w*|датчик\w*|резистор\w*|"
    r"байпас\w*|шунтир\w*|rs 485|modbus|модбас\w*|интерфейс\w*|звезд\w*|треугольник\w*)"
)
SETUP = re.compile(
    r"\b(настро\w*|настраива\w*|запрограммир\w*|програм\w*|задать|выставить|установить|поменять|"
    r"изменить|разгон\w*|торможени\w*|пид\w*|потенциометр\w*|кнопк\w*|пульт\w*|скорост\w*|частот[уы]\b|"
    r"сброс\w*|заводск\w*|автонастро\w*|двигател\w* данн\w*|запуск с|пуск с|управлени\w*)"
)
ERROR_WORDS = re.compile(r"\b(ошибк\w*|авари\w*|код\w*|сбо[йя]\w*|неисправност\w*)")


def classify(ent: Entities) -> Intent | None:
    text = ent.text
    if ent.error_code:
        return Intent.ERROR_CODE
    if ent.parameter:
        return Intent.PARAMETER_INFO
    if SYMPTOM.search(text):
        return Intent.SYMPTOM
    if WIRING.search(text) and not re.search(r"\b(как настро|настро\w+ пид)", text):
        return Intent.WIRING
    if SETUP.search(text):
        return Intent.SETUP
    if ERROR_WORDS.search(text):
        return Intent.ERROR_CODE
    return None
