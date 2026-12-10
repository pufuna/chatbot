"""Прогон сценарных тестов из tests/dialogs/*.yaml.

Формат::

    name: описание
    demo: true                    # использовать демо-данные (по умолчанию true)
    engineers_available: true
    turns:
      - bot: ["Здравствуйте"]     # подстроки, которые должны быть в ответе (регистр не важен)
      - user: "ошибка о ц один"
        bot: ["О Цэ один"]
        not_bot: ["инженер"]
        pos: "diag_error:confirm"  # позиция после хода
        actions: [transfer]        # точный список действий хода
        slots: {series: ESQ-DEMO-VFD}
        rate: 0.85
      - silence: true
    outcome: resolved
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from app.bot import build_engine
from app.dialog.engine import EngineConfig
from app.dialog.session import BotTurn, Session

DIALOGS = sorted((Path(__file__).parent / "dialogs").glob("*.yaml"))


def _check(turn: BotTurn, session: Session, spec: dict[str, Any], where: str) -> None:
    text = turn.text.lower()
    for s in spec.get("bot", []):
        assert s.lower() in text, f"{where}: в ответе нет {s!r}\nОтвет: {turn.text}"
    for s in spec.get("not_bot", []):
        assert s.lower() not in text, f"{where}: в ответе не должно быть {s!r}\nОтвет: {turn.text}"
    if "pos" in spec:
        assert session.pos is not None
        assert ":".join(session.pos) == spec["pos"], f"{where}: позиция {session.pos}"
    if "actions" in spec:
        assert [a.kind for a in turn.actions] == spec["actions"], f"{where}: действия {turn.actions}"
    for k, v in spec.get("slots", {}).items():
        actual = session.slots.get(k)
        assert str(actual) == str(v), f"{where}: слот {k}={actual!r}, ожидалось {v!r}"
    if "rate" in spec:
        assert turn.rate == spec["rate"]
    if "wait_timeout" in spec:
        assert turn.wait_timeout == spec["wait_timeout"]
    if "summary" in spec:
        summary = next((a.summary for a in turn.actions if a.summary), "") or ""
        for s in spec["summary"]:
            assert s.lower() in summary.lower(), f"{where}: в резюме нет {s!r}\nРезюме: {summary}"


@pytest.mark.parametrize("path", DIALOGS, ids=[p.stem for p in DIALOGS])
def test_dialog(path: Path) -> None:
    spec = yaml.safe_load(path.read_text(encoding="utf-8"))
    available = spec.get("engineers_available", True)
    engine = build_engine(
        allow_unverified=spec.get("demo", True),
        config=EngineConfig(engineers_available=lambda: available),
    )
    session = Session(caller="test")
    turns = spec["turns"]
    first = turns[0]
    assert "user" not in first and "silence" not in first, "первый ход — приветствие бота"
    _check(engine.start(session), session, first, f"{path.name}#0")
    for i, t in enumerate(turns[1:], start=1):
        assert not session.ended, f"{path.name}#{i}: звонок уже завершён"
        turn = engine.on_silence(session) if t.get("silence") else engine.handle(session, t["user"])
        _check(turn, session, t, f"{path.name}#{i} ({t.get('user', 'молчание')})")
    if "outcome" in spec:
        assert session.outcome == spec["outcome"]
    if spec.get("ended") is not None:
        assert session.ended is spec["ended"]
