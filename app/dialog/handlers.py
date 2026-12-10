"""Обработчики шагов ``call`` в сценариях: поиск в базе знаний и служебные действия.

Обработчик получает движок и сессию и возвращает строку-результат, по которой сценарий
выбирает переход в ``on``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from app.knowledge.models import DeviceType

if TYPE_CHECKING:
    from app.dialog.engine import DialogEngine
    from app.dialog.session import Session

Handler = Callable[["DialogEngine", "Session"], str]
HANDLERS: dict[str, Handler] = {}


def handler(name: str) -> Callable[[Handler], Handler]:
    def deco(fn: Handler) -> Handler:
        HANDLERS[name] = fn
        return fn

    return deco


def _dtype(session: Session) -> DeviceType | None:
    v = session.slots.get("device_type")
    return v if isinstance(v, DeviceType) else None


@handler("lookup_error")
def lookup_error(engine: DialogEngine, session: Session) -> str:
    code = session.slots.get("error_code")
    if not code:
        return "no_code"
    res = engine.kb.find_error(code, session.slots.get("series"), _dtype(session))
    if res.status == "not_found" and session.slots.get("series"):
        # клиент мог неверно назвать серию — ищем по типу устройства
        res = engine.kb.find_error(code, None, _dtype(session))
    if res.status == "found":
        err = res.one
        session.slots.update(error=err, issue=err, series=err.series)
        dev = engine.kb.device(err.series)
        if dev:
            session.slots["device_type"] = dev.type
            session.slots["device"] = dev
    return res.status


@handler("lookup_parameter")
def lookup_parameter(engine: DialogEngine, session: Session) -> str:
    number = session.slots.get("parameter")
    if not number:
        return "no_param"
    res = engine.kb.find_parameter(number, session.slots.get("series"), _dtype(session))
    if res.status == "found":
        p = res.one
        session.slots["param"] = p
        session.slots["series"] = p.series
        text = f"Параметр {p.spoken_number}: {p.title}. {p.description}"
        if p.range:
            text += f" Диапазон: {p.range}."
        if p.default:
            text += f" Заводское значение: {p.default}."
        session.slots["param_text"] = text
    return res.status


@handler("code_changed")
def code_changed(engine: DialogEngine, session: Session) -> str:
    """Клиент сказал «нет, ошибка ...» — код в слоте уже новый."""
    return "changed" if session.slots.get("error_code") and "error" not in session.slots else "same"


@handler("find_symptom")
def find_symptom(engine: DialogEngine, session: Session) -> str:
    sym = engine.kb.find_symptom(session.user_texts(2), _dtype(session))
    if sym is None:
        return "not_found"
    session.slots["issue"] = sym
    return "found"


@handler("find_procedure")
def find_procedure(engine: DialogEngine, session: Session) -> str:
    intent = session.slots.get("intent")
    kind = intent if intent in ("setup", "wiring") else None
    proc = engine.kb.find_procedure(
        session.user_texts(2), kind, session.slots.get("series"), _dtype(session)
    )
    if proc is None:
        return "not_found"
    session.slots["procedure"] = proc
    return "found"


@handler("mark_resolved")
def mark_resolved(engine: DialogEngine, session: Session) -> str:
    session.outcome = "resolved"
    return "ok"


@handler("engineers_available")
def engineers_available(engine: DialogEngine, session: Session) -> str:
    return "yes" if engine.config.engineers_available() else "no"


@handler("has_device_type")
def has_device_type(engine: DialogEngine, session: Session) -> str:
    return "yes" if _dtype(session) else "no"


def set_reason(reason: str) -> Handler:
    def fn(engine: DialogEngine, session: Session) -> str:
        session.escalation_reason = session.escalation_reason or reason
        return "ok"

    return fn


for _r in ("not_found", "exhausted", "service", "procedure_failed"):
    HANDLERS[f"reason_{_r}"] = set_reason(_r)
