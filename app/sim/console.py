"""Текстовый симулятор звонка: переписка с ботом в консоли.

    python -m app.sim.console --demo

Служебные команды: /silence — клиент молчит, /state — состояние, /summary — резюме для инженера,
/offhours — инженеры недоступны, /quit — выход.
"""

from __future__ import annotations

import argparse
import sys

from app.bot import build_engine
from app.dialog.engine import EngineConfig
from app.dialog.session import BotTurn, Session


def show(turn: BotTurn) -> None:
    for line in turn.say:
        print(f"\033[36mБот:\033[0m {line}")
    for a in turn.actions:
        if a.kind == "transfer":
            print(f"\033[33m[ПЕРЕВОД НА ИНЖЕНЕРА] {a.summary}\033[0m")
        elif a.kind == "callback":
            print(f"\033[33m[ЗАЯВКА НА ОБРАТНЫЙ ЗВОНОК] {a.summary}\033[0m")
        elif a.kind == "send_scheme":
            print(f"\033[33m[СМС СО ССЫЛКОЙ] {a.url}\033[0m")
        elif a.kind == "hangup":
            print("\033[33m[ЗВОНОК ЗАВЕРШЁН]\033[0m")
    if turn.rate != 1.0:
        print(f"\033[90m(скорость речи {turn.rate})\033[0m")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--demo", action="store_true", help="использовать непроверенные (демо) записи базы знаний")
    args = ap.parse_args(argv)

    available = {"value": True}
    engine = build_engine(
        allow_unverified=args.demo,
        config=EngineConfig(engineers_available=lambda: available["value"]),
    )
    if args.demo:
        print("\033[31mДЕМО-РЕЖИМ: используются непроверенные условные данные, не из руководств ESQ.\033[0m")
    if not engine.kb.errors:
        print("\033[31mВ базе знаний нет проверенных записей. Запустите с --demo.\033[0m")

    session = Session(caller="console")
    show(engine.start(session))
    while not session.ended:
        try:
            text = input("\033[32mВы:\033[0m ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if text == "/quit":
            break
        if text == "/state":
            print(f"pos={session.pos} iter={session.iter} slots={list(session.slots)}")
            continue
        if text == "/summary":
            print(engine.summary(session))
            continue
        if text == "/offhours":
            available["value"] = not available["value"]
            print(f"Инженеры {'доступны' if available['value'] else 'недоступны'}")
            continue
        if text == "/silence" or not text:
            show(engine.on_silence(session))
            continue
        show(engine.handle(session, text))
    print(f"Итог звонка: {session.outcome}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
