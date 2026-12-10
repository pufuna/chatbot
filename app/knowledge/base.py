"""Загрузка базы знаний из YAML и поиск по ней.

Формат файла в каталогах ``devices/``, ``errors/``, ``parameters/``, ``procedures/``, ``symptoms/``::

    defaults:            # необязательно: поля, общие для всех записей файла
      series: ESQ-XXXX
      source: {manual: "..."}
    items:
      - code: OC1
        ...

Поля записи имеют приоритет над ``defaults`` (словари сливаются на один уровень).
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ValidationError

from app.knowledge.models import (
    Common,
    Device,
    DeviceType,
    ErrorCode,
    Parameter,
    Procedure,
    Record,
    Symptom,
)

log = logging.getLogger(__name__)

class KnowledgeError(Exception):
    pass


def _merge(defaults: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
    out = dict(defaults)
    for k, v in item.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = {**out[k], **v}
        else:
            out[k] = v
    return out


def _load_dir[M: BaseModel](path: Path, model: type[M]) -> list[M]:
    items: list[M] = []
    if not path.is_dir():
        return items
    for file in sorted(path.glob("*.yaml")):
        data = yaml.safe_load(file.read_text(encoding="utf-8")) or {}
        if not isinstance(data, dict) or not isinstance(data.get("items", []), list):
            raise KnowledgeError(f"{file}: ожидается словарь с ключом items (список)")
        defaults = data.get("defaults") or {}
        for i, raw in enumerate(data.get("items") or []):
            try:
                items.append(model.model_validate(_merge(defaults, raw)))
            except ValidationError as e:
                raise KnowledgeError(f"{file}, запись #{i + 1}: {e}") from e
    return items


@dataclass(frozen=True)
class Lookup[T]:
    """Результат поиска: найдено одно, несколько (нужно уточнить серию) или ничего."""

    matches: tuple[T, ...] = ()

    @property
    def status(self) -> str:
        if not self.matches:
            return "not_found"
        return "found" if len(self.matches) == 1 else "ambiguous"

    @property
    def one(self) -> T:
        assert len(self.matches) == 1
        return self.matches[0]


@dataclass
class KnowledgeBase:
    devices: list[Device] = field(default_factory=list)
    errors: list[ErrorCode] = field(default_factory=list)
    parameters: list[Parameter] = field(default_factory=list)
    procedures: list[Procedure] = field(default_factory=list)
    symptoms: list[Symptom] = field(default_factory=list)
    common: Common = field(
        default_factory=lambda: Common(
            safety_warning=(
                "Внимание! Перед любыми работами отключите питание и подождите время разряда "
                "конденсаторов, указанное на корпусе устройства. Проверьте отсутствие напряжения."
            )
        )
    )
    unverified_allowed: bool = False

    # ---------- загрузка ----------
    @classmethod
    def load(cls, root: Path | str, allow_unverified: bool = False) -> KnowledgeBase:
        root = Path(root)

        def keep[T](records: Iterable[T]) -> list[T]:
            out = []
            for r in records:
                if isinstance(r, Record) and not r.verified and not allow_unverified:
                    continue
                out.append(r)
            return out

        kb = cls(
            devices=keep(_load_dir(root / "devices", Device)),
            errors=keep(_load_dir(root / "errors", ErrorCode)),
            parameters=keep(_load_dir(root / "parameters", Parameter)),
            procedures=keep(_load_dir(root / "procedures", Procedure)),
            symptoms=keep(_load_dir(root / "symptoms", Symptom)),
            unverified_allowed=allow_unverified,
        )
        common_file = root / "common.yaml"
        if common_file.exists():
            kb.common = Common.model_validate(yaml.safe_load(common_file.read_text(encoding="utf-8")))
        kb._check_integrity()
        return kb

    def _check_integrity(self) -> None:
        series = {d.series for d in self.devices}
        for e in self.errors:
            if e.series not in series:
                raise KnowledgeError(f"Ошибка {e.code}: неизвестная серия {e.series}")
        for p in self.parameters:
            if p.series not in series:
                raise KnowledgeError(f"Параметр {p.number}: неизвестная серия {p.series}")
        seen: set[tuple[str, str]] = set()
        for e in self.errors:
            key = (e.series, e.code)
            if key in seen:
                raise KnowledgeError(f"Дубликат ошибки {e.code} в серии {e.series}")
            seen.add(key)

    # ---------- поиск ----------
    def device(self, series: str) -> Device | None:
        return next((d for d in self.devices if d.series == series), None)

    def series_of_type(self, device_type: DeviceType | None) -> set[str]:
        return {d.series for d in self.devices if device_type is None or d.type == device_type}

    def _series_filter(self, series: str | None, device_type: DeviceType | None) -> set[str]:
        if series:
            return {series}
        return self.series_of_type(device_type)

    def find_error(
        self, code: str, series: str | None = None, device_type: DeviceType | None = None
    ) -> Lookup[ErrorCode]:
        allowed = self._series_filter(series, device_type)
        code = code.upper()
        return Lookup(tuple(e for e in self.errors if e.code == code and e.series in allowed))

    def find_parameter(
        self, number: str, series: str | None = None, device_type: DeviceType | None = None
    ) -> Lookup[Parameter]:
        allowed = self._series_filter(series, device_type)
        number = number.upper()
        return Lookup(tuple(p for p in self.parameters if p.number == number and p.series in allowed))

    def known_error_codes(self) -> set[str]:
        return {e.code for e in self.errors}

    def find_procedure(
        self,
        text: str,
        kind: str | None = None,
        series: str | None = None,
        device_type: DeviceType | None = None,
    ) -> Procedure | None:
        best: tuple[int, Procedure] | None = None
        for p in self.procedures:
            if device_type and p.device_type and p.device_type != device_type:
                continue
            if series and p.series and series not in p.series:
                continue
            score = sum(len(k) for k in p.keywords if k.lower() in text)
            if score == 0:
                continue
            if kind and p.kind == kind:
                score += 1
            if best is None or score > best[0]:
                best = (score, p)
        return best[1] if best else None

    def find_symptom(self, text: str, device_type: DeviceType | None = None) -> Symptom | None:
        best: tuple[int, Symptom] | None = None
        for s in self.symptoms:
            if device_type and s.device_type and s.device_type != device_type:
                continue
            score = sum(len(k) for k in s.keywords if k.lower() in text)
            if score and (best is None or score > best[0]):
                best = (score, s)
        return best[1] if best else None

    def safety_warning(self, series: str | None) -> str:
        dev = self.device(series) if series else None
        if dev and dev.safety_warning:
            return dev.safety_warning
        return self.common.safety_warning
