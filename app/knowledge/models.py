"""Схемы базы знаний.

Каждая техническая запись обязана иметь источник (руководство и страница) и флаг ``verified``.
В рабочем режиме бот использует только проверенные инженером записи.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DeviceType(StrEnum):
    VFD = "vfd"  # преобразователь частоты
    SOFT_STARTER = "soft_starter"  # устройство плавного пуска

    @property
    def spoken(self) -> str:
        return "преобразователь частоты" if self is DeviceType.VFD else "устройство плавного пуска"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Source(Strict):
    manual: str
    page: int | None = None
    note: str | None = None


class Record(Strict):
    """Общие поля любой технической записи."""

    source: Source
    verified: bool = False


class Device(Record):
    series: str
    type: DeviceType
    title: str
    aliases: list[str] = Field(default_factory=list, description="Как клиенты называют серию голосом")
    power_kw: tuple[float, float] | None = None
    voltage: str | None = None
    safety_warning: str | None = None


class Check(Strict):
    question: str
    # какой ответ клиента подтверждает, что причина именно в этом
    confirm_on: Literal["yes", "no"] = "yes"


class Cause(Strict):
    id: str
    text: str
    check: Check | None = None
    fix: str | None = None
    fix_escalate: bool = False  # после этого шага нужен инженер/сервис
    safety: bool = False  # перед проверкой проговорить предупреждение по безопасности
    scheme: str | None = None  # ссылка на схему для отправки клиенту


class ErrorCode(Record):
    series: str
    code: str
    say_as: str | None = None  # как произносить код
    spoken: list[str] = Field(default_factory=list, description="Варианты произношения клиентом")
    title: str
    causes: list[Cause] = Field(min_length=1)

    @field_validator("code")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.strip().upper()

    @property
    def spoken_code(self) -> str:
        return self.say_as or self.code


class Symptom(Record):
    id: str
    device_type: DeviceType | None = None
    title: str
    keywords: list[str] = Field(min_length=1)
    causes: list[Cause] = Field(min_length=1)


class Parameter(Record):
    series: str
    number: str
    say_as: str | None = None
    title: str
    description: str = ""
    range: str | None = None
    default: str | None = None

    @field_validator("number")
    @classmethod
    def _norm(cls, v: str) -> str:
        return v.strip().upper()

    @property
    def spoken_number(self) -> str:
        return self.say_as or self.number


class ProcedureStep(Strict):
    say: str
    hint: str | None = None  # подсказка, если у клиента не получается
    safety: bool = False


class Procedure(Record):
    id: str
    kind: Literal["setup", "wiring"]
    device_type: DeviceType | None = None
    series: list[str] = Field(default_factory=list, description="Пусто — для всех серий указанного типа")
    title: str
    keywords: list[str] = Field(min_length=1)
    steps: list[ProcedureStep] = Field(min_length=1)
    final_check: str = "Проверьте работу. Всё работает как нужно?"
    scheme: str | None = None


class Common(Strict):
    safety_warning: str
