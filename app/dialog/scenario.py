"""Сценарии диалога в YAML: модель, загрузка, проверка целостности.

Формат::

    id: diag_error
    start: lookup
    steps:
      lookup:
        call: lookup_error             # вызов обработчика на Python, результат → on
        on: {found: confirm, not_found: unknown}
      confirm:
        say: "Ошибка {error.spoken_code}. Верно?"
        listen: yes_no                 # ждать ответа клиента
        on: {yes: explain, no: ask_code}
      explain:
        say: "..."
        next: main:resolved            # переход в другой сценарий: <сценарий>:<шаг>

Типы шагов (определяются автоматически по полям, либо явно через ``type``):
``say`` — сказать и перейти к ``next``; ``ask`` — сказать и ждать ответа (``listen``);
``call`` — вызвать обработчик; ``iterate_causes`` / ``iterate_procedure`` — пошаговые
диагностика и инструкция по данным из базы знаний; ``action`` — перевод на инженера, заявка, завершение.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

StepType = Literal["say", "ask", "call", "iterate_causes", "iterate_procedure", "action"]
ListenType = Literal["intent", "yes_no", "error_code", "series", "device_type", "parameter", "any"]
ActionType = Literal["transfer", "callback", "hangup"]

LISTEN_RESULTS: dict[str, set[str]] = {
    "intent": {"error_code", "symptom", "setup", "wiring", "parameter_info", "yes", "no", "dont_know"},
    "yes_no": {"yes", "no", "dont_know"},
    "error_code": {"error_code", "dont_know", "no"},
    "series": {"series", "dont_know", "no"},
    "device_type": {"vfd", "soft_starter", "dont_know"},
    "parameter": {"parameter", "dont_know", "no"},
    "any": {"any"},
}
ITERATE_RESULTS: dict[str, set[str]] = {
    "iterate_causes": {"resolved", "exhausted", "escalate"},
    "iterate_procedure": {"completed", "failed"},
}
SPECIAL_KEYS = {"_default"}


class ScenarioError(Exception):
    pass


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    type: StepType | None = None
    say: list[str] = Field(default_factory=list)
    listen: ListenType | None = None
    reprompt: str | None = None
    on: dict[str, str] = Field(default_factory=dict)
    next: str | None = None
    call: str | None = None
    slot: str | None = None  # для iterate_*: слот с записью базы знаний
    action: ActionType | None = None
    clear: list[str] = Field(default_factory=list)  # очистить слоты при входе в шаг
    set: dict[str, Any] = Field(default_factory=dict)  # записать значения в слоты при входе
    no_back: bool = False  # команда «назад» не возвращает на этот шаг

    @model_validator(mode="before")
    @classmethod
    def _coerce(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        data = dict(data)
        if True in data:  # YAML 1.1 читает ключ «on» как True
            data["on"] = data.pop(True)
        if isinstance(data.get("say"), str):
            data["say"] = [data["say"]]
        if isinstance(data.get("on"), dict):
            # ключи yes/no без кавычек YAML тоже превращает в True/False
            data["on"] = {
                ("yes" if k is True else "no" if k is False else str(k)): v for k, v in data["on"].items()
            }
        return data

    @model_validator(mode="after")
    def _infer(self) -> Step:
        kind = self.type
        if kind is None:
            if self.call:
                kind = "call"
            elif self.action:
                kind = "action"
            elif self.listen:
                kind = "ask"
            else:
                kind = "say"
            object.__setattr__(self, "type", kind)
        if kind == "ask" and not self.listen:
            raise ValueError("шаг ask требует поле listen")
        if kind == "call" and not self.call:
            raise ValueError("шаг call требует поле call")
        if kind == "action" and not self.action:
            raise ValueError("шаг action требует поле action")
        if kind in ITERATE_RESULTS and not self.slot:
            raise ValueError(f"шаг {kind} требует поле slot")
        if kind == "say" and not self.next:
            raise ValueError("шаг say требует поле next")
        return self

    @property
    def kind(self) -> StepType:
        assert self.type is not None
        return self.type


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    start: str
    description: str = ""
    steps: dict[str, Step]


class ScenarioSet:
    REQUIRED = ("main", "escalate")

    def __init__(self, scenarios: dict[str, Scenario]) -> None:
        self.scenarios = scenarios

    @classmethod
    def load(cls, root: Path | str, handlers: set[str] | None = None) -> ScenarioSet:
        scenarios: dict[str, Scenario] = {}
        for file in sorted(Path(root).glob("*.yaml")):
            try:
                sc = Scenario.model_validate(yaml.safe_load(file.read_text(encoding="utf-8")))
            except ValidationError as e:
                raise ScenarioError(f"{file}: {e}") from e
            if sc.id in scenarios:
                raise ScenarioError(f"{file}: повторяющийся id сценария {sc.id}")
            scenarios[sc.id] = sc
        out = cls(scenarios)
        out.validate(handlers)
        return out

    def resolve(self, target: str, current: str | None = None) -> tuple[str, str]:
        """``шаг`` (в текущем сценарии), ``сценарий:шаг`` или ``сценарий:`` (стартовый шаг)."""
        if ":" in target:
            sc_id, step_id = target.split(":", 1)
        elif current is not None:
            sc_id, step_id = current, target
        else:
            raise ScenarioError(f"Не указан сценарий для перехода {target!r}")
        sc = self.scenarios.get(sc_id)
        if sc is None:
            raise ScenarioError(f"Неизвестный сценарий {sc_id!r} в переходе {target!r}")
        step_id = step_id or sc.start
        if step_id not in sc.steps:
            raise ScenarioError(f"В сценарии {sc_id!r} нет шага {step_id!r}")
        return sc_id, step_id

    def step(self, pos: tuple[str, str]) -> Step:
        return self.scenarios[pos[0]].steps[pos[1]]

    def validate(self, handlers: set[str] | None = None) -> None:
        for req in self.REQUIRED:
            if req not in self.scenarios:
                raise ScenarioError(f"Нет обязательного сценария {req!r}")
        for sc in self.scenarios.values():
            self.resolve(sc.start, sc.id)
            for sid, st in sc.steps.items():
                where = f"{sc.id}:{sid}"
                targets = list(st.on.values()) + ([st.next] if st.next else [])
                for t in targets:
                    try:
                        self.resolve(t, sc.id)
                    except ScenarioError as e:
                        raise ScenarioError(f"{where}: {e}") from e
                if st.kind == "ask":
                    assert st.listen is not None
                    bad = set(st.on) - LISTEN_RESULTS[st.listen] - SPECIAL_KEYS
                    if bad:
                        raise ScenarioError(f"{where}: для listen={st.listen} недопустимы ключи {sorted(bad)}")
                    if not st.on and not st.next:
                        raise ScenarioError(f"{where}: нет переходов (on/next)")
                if st.kind in ITERATE_RESULTS:
                    missing = ITERATE_RESULTS[st.kind] - set(st.on)
                    if missing:
                        raise ScenarioError(f"{where}: не заданы переходы {sorted(missing)}")
                if st.kind == "call" and handlers is not None and st.call not in handlers:
                    raise ScenarioError(f"{where}: неизвестный обработчик {st.call!r}")
                if st.kind == "call" and not st.on and not st.next:
                    raise ScenarioError(f"{where}: нет переходов (on/next)")
