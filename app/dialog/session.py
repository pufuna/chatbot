"""Состояние одного звонка и ответ бота на один ход."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

ActionKind = Literal["transfer", "callback", "hangup", "send_scheme"]
Outcome = Literal["resolved", "transferred", "callback", "hangup", "abandoned"]


@dataclass(frozen=True)
class Action:
    kind: ActionKind
    summary: str | None = None  # резюме для инженера (transfer / callback)
    url: str | None = None  # ссылка для send_scheme
    reason: str | None = None  # причина эскалации


@dataclass
class BotTurn:
    say: list[str] = field(default_factory=list)
    actions: list[Action] = field(default_factory=list)
    end: bool = False  # звонок завершается после воспроизведения
    rate: float = 1.0  # скорость речи для TTS
    wait_timeout: float = 6.0  # сколько ждать ответа до on_silence

    @property
    def text(self) -> str:
        return " ".join(self.say)


@dataclass
class IterState:
    kind: Literal["causes", "procedure"]
    index: int = 0
    phase: str = "start"
    fails: int = 0


@dataclass
class Session:
    caller: str | None = None
    call_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    pos: tuple[str, str] | None = None
    slots: dict[str, Any] = field(default_factory=dict)
    transcript: list[tuple[str, str]] = field(default_factory=list)
    norm_texts: list[str] = field(default_factory=list)  # нормализованные реплики клиента
    back_stack: list[tuple[str, str]] = field(default_factory=list)
    iter: IterState | None = None
    checked: list[str] = field(default_factory=list)
    last_prompt: list[str] = field(default_factory=list)

    nomatch: int = 0
    silence: int = 0
    rate: float = 1.0
    waiting: bool = False

    ended: bool = False
    outcome: Outcome | None = None
    escalation_reason: str | None = None

    def user_texts(self, last: int = 2) -> str:
        return " ".join(self.norm_texts[-last:])
