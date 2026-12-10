"""Движок диалога: исполняет YAML-сценарии, обрабатывает глобальные команды, молчание и эскалацию.

Использование::

    engine = DialogEngine(kb, scenarios)
    session = Session(caller="+7...")
    turn = engine.start(session)          # приветствие
    turn = engine.handle(session, text)   # реплика клиента (уже распознанная)
    turn = engine.on_silence(session)     # клиент молчит дольше turn.wait_timeout
"""

from __future__ import annotations

import logging
import string
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.dialog import phrases as P
from app.dialog.handlers import HANDLERS
from app.dialog.scenario import ScenarioError, ScenarioSet, Step
from app.dialog.session import Action, BotTurn, IterState, Session
from app.knowledge.base import KnowledgeBase
from app.knowledge.models import Cause, ErrorCode, Procedure, Symptom
from app.nlu.entities import Command, Entities, EntityExtractor, YesNo
from app.nlu.intents import classify

log = logging.getLogger(__name__)

MAX_STEPS_PER_TURN = 50


@dataclass
class EngineConfig:
    nomatch_limit: int = 2  # столько непониманий подряд → инженер
    silence_limit: int = 3  # столько таймаутов молчания подряд → заявка и завершение
    wait_timeout: float = 60.0  # «подождите, сейчас посмотрю»
    answer_timeout: float = 6.0
    slow_rate: float = 0.85
    engineers_available: Callable[[], bool] = lambda: True


class _Formatter(string.Formatter):
    """Подстановка {slot} и {slot.attr}; отсутствующие значения → пустая строка."""

    def get_field(self, field_name: str, args: Any, kwargs: Any) -> Any:
        try:
            return super().get_field(field_name, args, kwargs)
        except (KeyError, AttributeError, IndexError):
            return "", field_name

    def format_field(self, value: Any, format_spec: str) -> str:
        return "" if value is None else super().format_field(value, format_spec)


_fmt = _Formatter()


def _lower_first(text: str) -> str:
    # не трогаем аббревиатуры: «ПИД-регулятор», «RS-485»
    if len(text) > 1 and text[1].isupper():
        return text
    return text[:1].lower() + text[1:]


class DialogEngine:
    def __init__(self, kb: KnowledgeBase, scenarios: ScenarioSet, config: EngineConfig | None = None) -> None:
        self.kb = kb
        self.scenarios = scenarios
        self.config = config or EngineConfig()
        self.extractor = EntityExtractor(kb)
        scenarios.validate(set(HANDLERS))

    # ================= публичный API =================
    def start(self, session: Session) -> BotTurn:
        turn = self._new_turn(session)
        self._goto(session, "main:", turn)
        return self._finish(session, turn)

    def handle(self, session: Session, text: str) -> BotTurn:
        turn = self._new_turn(session)
        if session.ended or session.pos is None:
            return turn
        session.transcript.append(("user", text))
        session.silence = 0
        session.waiting = False
        ent = self.extractor.extract(text)
        session.norm_texts.append(ent.text)
        intent = classify(ent)
        log.debug("call=%s pos=%s ent=%s intent=%s", session.call_id, session.pos, ent, intent)

        step = self.scenarios.step(session.pos)
        self._fill_slots(session, ent, step)

        if self._handle_command(session, ent, step, turn):
            return self._finish(session, turn)

        try:
            if step.kind == "iterate_causes":
                self._causes_input(session, step, ent, turn)
            elif step.kind == "iterate_procedure":
                self._procedure_input(session, step, ent, turn)
            else:
                result = self._listen_result(step, ent, intent)
                target = self._target(step, result)
                if target is None:
                    self._nomatch(session, step, turn)
                else:
                    session.nomatch = 0
                    if result in {"error_code", "symptom", "setup", "wiring", "parameter_info"}:
                        session.slots["intent"] = result
                    if step.listen == "any":
                        session.slots["last_text"] = text
                    self._goto(session, target, turn)
        except ScenarioError:
            log.exception("Ошибка сценария, перевод на инженера")
            self._escalate(session, turn, "scenario_error")
        return self._finish(session, turn)

    def on_silence(self, session: Session) -> BotTurn:
        turn = self._new_turn(session)
        if session.ended or session.pos is None:
            return turn
        if session.waiting:
            session.waiting = False
            turn.say.append(P.WAIT_OVER)
            turn.say.extend(session.last_prompt)
            return self._finish(session, turn)
        session.silence += 1
        if session.silence >= self.config.silence_limit:
            turn.say.append(P.SILENCE_HANGUP)
            session.escalation_reason = "silence"
            turn.actions.append(Action("callback", summary=self.summary(session), reason="silence"))
            self._end(session, turn, "abandoned")
        elif session.silence == self.config.silence_limit - 1:
            turn.say.append(P.SILENCE_LAST)
        else:
            turn.say.append(P.SILENCE_FIRST)
            turn.say.extend(session.last_prompt)
        return self._finish(session, turn)

    def summary(self, session: Session) -> str:
        """Резюме для инженера при переводе звонка."""
        s = session.slots
        parts: list[str] = []
        dev_type = s.get("device_type")
        if dev_type:
            parts.append(f"Тип: {dev_type.spoken}")
        if s.get("series"):
            parts.append(f"Серия: {s['series']}")
        if s.get("power_kw"):
            parts.append(f"Мощность: {s['power_kw']:g} кВт")
        issue = s.get("issue")
        if isinstance(issue, ErrorCode):
            parts.append(f"Ошибка: {issue.code} ({issue.title})")
        elif s.get("error_code"):
            parts.append(f"Ошибка: {s['error_code']} (нет в базе)")
        if isinstance(issue, Symptom):
            parts.append(f"Симптом: {issue.title}")
        if isinstance(s.get("procedure"), Procedure):
            parts.append(f"Инструкция: {s['procedure'].title}")
        if s.get("parameter"):
            parts.append(f"Параметр: {s['parameter']}")
        if session.checked:
            parts.append("Проверено: " + "; ".join(session.checked))
        if session.escalation_reason:
            parts.append(f"Причина перевода: {P.REASONS.get(session.escalation_reason, session.escalation_reason)}")
        said = [t for role, t in session.transcript if role == "user"][-3:]
        if said:
            parts.append("Последние слова клиента: " + " / ".join(said))
        return ". ".join(parts) if parts else "Клиент не успел описать проблему."

    # ================= переходы =================
    def _new_turn(self, session: Session) -> BotTurn:
        return BotTurn(rate=session.rate, wait_timeout=self.config.answer_timeout)

    def _finish(self, session: Session, turn: BotTurn) -> BotTurn:
        turn.say = [s for s in (x.strip() for x in turn.say) if s]
        turn.rate = session.rate
        if turn.say:
            session.transcript.append(("bot", " ".join(turn.say)))
        return turn

    def _render(self, session: Session, lines: list[str]) -> list[str]:
        ctx = dict(session.slots)
        return [" ".join(_fmt.vformat(line, (), ctx).split()) for line in lines]

    def _target(self, step: Step, result: str | None) -> str | None:
        if result is None:
            return None
        if result in step.on:
            return step.on[result]
        if "_default" in step.on:
            return step.on["_default"]
        if step.next and result not in {"dont_know"}:
            return step.next
        return None

    def _goto(self, session: Session, target: str, turn: BotTurn) -> None:
        current = session.pos[0] if session.pos else None
        pos = self.scenarios.resolve(target, current)
        for _ in range(MAX_STEPS_PER_TURN):
            step = self.scenarios.step(pos)
            session.pos = pos
            for name in step.clear:
                session.slots.pop(name, None)
            session.slots.update(step.set)
            lines = self._render(session, step.say)

            if step.kind == "ask":
                turn.say.extend(lines)
                self._await(session, pos, step, lines)
                return
            if step.kind in ("iterate_causes", "iterate_procedure"):
                turn.say.extend(lines)
                session.iter = IterState(kind="causes" if step.kind == "iterate_causes" else "procedure")
                result = self._iter_show(session, step, turn)
                if result is None:
                    self._await(session, pos, step, None)
                    return
                pos = self.scenarios.resolve(step.on[result], pos[0])
                continue
            turn.say.extend(lines)
            if step.kind == "action":
                self._do_action(session, step, turn)
                return
            if step.kind == "call":
                assert step.call is not None
                result = HANDLERS[step.call](self, session)
                tgt = self._target(step, result)
                if tgt is None:
                    raise ScenarioError(f"{pos}: обработчик {step.call} вернул {result!r}, перехода нет")
                pos = self.scenarios.resolve(tgt, pos[0])
                continue
            assert step.next is not None
            pos = self.scenarios.resolve(step.next, pos[0])
        raise ScenarioError(f"Слишком много шагов без ожидания ответа (зацикливание?) около {pos}")

    def _await(self, session: Session, pos: tuple[str, str], step: Step, lines: list[str] | None) -> None:
        if lines is not None:
            session.last_prompt = lines
        if not step.no_back and (not session.back_stack or session.back_stack[-1] != pos):
            session.back_stack.append(pos)

    def _do_action(self, session: Session, step: Step, turn: BotTurn) -> None:
        if step.action == "transfer":
            turn.actions.append(
                Action("transfer", summary=self.summary(session), reason=session.escalation_reason)
            )
            self._end(session, turn, "transferred")
        elif step.action == "callback":
            turn.actions.append(
                Action("callback", summary=self.summary(session), reason=session.escalation_reason)
            )
            self._end(session, turn, "callback")
        else:
            self._end(session, turn, "hangup")

    def _end(self, session: Session, turn: BotTurn, outcome: Any) -> None:
        # «resolved» сохраняется, если после решения клиент просто попрощался
        if outcome != "hangup" or session.outcome is None:
            session.outcome = outcome
        session.ended = True
        turn.end = True
        if outcome != "transferred":
            turn.actions.append(Action("hangup"))

    def _escalate(self, session: Session, turn: BotTurn, reason: str) -> None:
        session.escalation_reason = session.escalation_reason or reason
        session.iter = None
        self._goto(session, "escalate:", turn)

    # ================= понимание ответа =================
    def _fill_slots(self, session: Session, ent: Entities, step: Step) -> None:
        s = session.slots
        if ent.device_type:
            s["device_type"] = ent.device_type
        if ent.series:
            s["series"] = ent.series
        if ent.power_kw:
            s["power_kw"] = ent.power_kw
        if ent.error_code and step.kind == "ask":
            if ent.error_code != s.get("error_code"):
                s.pop("error", None)
            s["error_code"] = ent.error_code
        if ent.parameter and step.kind == "ask":
            s["parameter"] = ent.parameter

    @staticmethod
    def _listen_result(step: Step, ent: Entities, intent: Any) -> str | None:
        yn = ent.yes_no.value if ent.yes_no else None
        match step.listen:
            case "yes_no":
                return yn
            case "intent":
                return intent.value if intent else yn
            case "error_code":
                return "error_code" if ent.error_code else yn
            case "series":
                return "series" if ent.series else yn
            case "device_type":
                return ent.device_type.value if ent.device_type else yn
            case "parameter":
                return "parameter" if ent.parameter else yn
            case "any":
                return "any" if ent.text.strip() else None
        return None

    def _nomatch(self, session: Session, step: Step, turn: BotTurn) -> None:
        session.nomatch += 1
        if session.nomatch >= self.config.nomatch_limit:
            turn.say.append(P.NOMATCH_ESCALATE)
            self._escalate(session, turn, "nomatch")
            return
        if step.reprompt:
            turn.say.append(P.NOMATCH)
            turn.say.extend(self._render(session, [step.reprompt]))
            session.last_prompt = self._render(session, [step.reprompt])
        else:
            turn.say.append(P.NOMATCH)
            turn.say.extend(session.last_prompt)

    # ================= глобальные команды =================
    def _handle_command(self, session: Session, ent: Entities, step: Step, turn: BotTurn) -> bool:
        cmds = set(ent.commands)
        if not cmds:
            return False
        if Command.OPERATOR in cmds:
            turn.say.append(P.TO_ENGINEER_ON_REQUEST)
            self._escalate(session, turn, "client_request")
            return True
        if Command.FRUSTRATION in cmds:
            turn.say.append(P.FRUSTRATION)
            self._escalate(session, turn, "frustration")
            return True
        if step.listen == "any":
            return False
        if Command.GOODBYE in cmds:
            turn.say.append(P.GOODBYE)
            self._end(session, turn, "hangup")
            return True
        if Command.SLOWER in cmds:
            session.rate = self.config.slow_rate
            turn.say.append(P.SLOWER)
            turn.say.extend(session.last_prompt)
            return True
        if Command.REPEAT in cmds:
            turn.say.extend(session.last_prompt)
            return True
        if Command.SEND_SCHEME in cmds:
            url = self._current_scheme(session)
            if url:
                turn.actions.append(Action("send_scheme", url=url))
                turn.say.append(P.SCHEME_SENT)
            else:
                turn.say.append(P.NO_SCHEME)
            turn.say.extend(session.last_prompt)
            return True
        if Command.WAIT in cmds and ent.yes_no is None:
            session.waiting = True
            turn.say.append(P.WAITING)
            turn.wait_timeout = self.config.wait_timeout
            return True
        if Command.RESTART in cmds:
            # оборудование клиента запоминаем, всё остальное сбрасываем
            device_slots = ("device_type", "series", "power_kw")
            session.slots = {k: session.slots[k] for k in device_slots if k in session.slots}
            session.iter = None
            session.back_stack.clear()
            session.nomatch = 0
            turn.say.append(P.RESTART)
            self._goto(session, "main:topic", turn)
            return True
        if Command.BACK in cmds:
            self._back(session, turn)
            return True
        return False

    def _back(self, session: Session, turn: BotTurn) -> None:
        it = session.iter
        if it is not None and it.index > 0 and session.pos is not None:
            step = self.scenarios.step(session.pos)
            it.index -= 1
            it.fails = 0
            turn.say.append(P.BACK)
            self._iter_show(session, step, turn)
            return
        if len(session.back_stack) >= 2:
            session.back_stack.pop()
            prev = session.back_stack[-1]
            session.iter = None
            session.back_stack.pop()
            turn.say.append(P.BACK)
            self._goto(session, f"{prev[0]}:{prev[1]}", turn)
            return
        turn.say.extend(session.last_prompt)

    def _current_scheme(self, session: Session) -> str | None:
        it = session.iter
        if it is not None and it.kind == "causes":
            causes = self._causes(session)
            if causes and it.index < len(causes) and causes[it.index].scheme:
                return causes[it.index].scheme
        proc = session.slots.get("procedure")
        if isinstance(proc, Procedure) and proc.scheme:
            return proc.scheme
        return None

    # ================= итерация по причинам и шагам =================
    def _causes(self, session: Session) -> list[Cause]:
        assert session.pos is not None
        step = self.scenarios.step(session.pos)
        issue = session.slots.get(step.slot or "")
        if isinstance(issue, ErrorCode | Symptom):
            return list(issue.causes)
        raise ScenarioError(f"Слот {step.slot!r} не содержит ошибку или симптом")

    def _iter_show(self, session: Session, step: Step, turn: BotTurn) -> str | None:
        """Произносит текущую причину/шаг; возвращает результат, если итерация завершилась сама."""
        it = session.iter
        assert it is not None
        lines: list[str] = []
        if it.kind == "causes":
            causes = self._causes(session)
            if it.index >= len(causes):
                session.iter = None
                return "exhausted"
            c = causes[it.index]
            prefix = P.CAUSE_FIRST if it.index == 0 else P.CAUSE_NEXT
            lines.append(f"{prefix} {_lower_first(c.text.rstrip('.'))}.")
            if c.safety:
                lines.append(self.kb.safety_warning(session.slots.get("series")))
            if c.check:
                lines.append(c.check.question)
                it.phase = "check"
            else:
                lines.append(c.fix or P.CHECK_IT)
                if c.fix_escalate:
                    session.iter = None
                    turn.say.extend(self._render(session, lines))
                    session.checked.append(f"{c.text}: требуется сервис")
                    return "escalate"
                lines.append(P.HELPED_Q)
                it.phase = "helped"
        else:
            proc = session.slots.get(step.slot or "")
            if not isinstance(proc, Procedure):
                raise ScenarioError(f"Слот {step.slot!r} не содержит инструкцию")
            n = len(proc.steps)
            if it.index >= n:
                lines.append(proc.final_check)
                it.phase = "final"
            else:
                ps = proc.steps[it.index]
                if ps.safety:
                    lines.append(self.kb.safety_warning(session.slots.get("series")))
                lines.append(f"Шаг {it.index + 1} из {n}. {ps.say}")
                if it.index == 0:
                    lines.append(P.SAY_DONE)
                it.phase = "step"
        rendered = self._render(session, lines)
        turn.say.extend(rendered)
        session.last_prompt = rendered
        return None

    def _iter_result(self, session: Session, step: Step, result: str, turn: BotTurn) -> None:
        session.iter = None
        session.nomatch = 0
        assert session.pos is not None
        self._goto(session, step.on[result], turn)

    def _causes_input(self, session: Session, step: Step, ent: Entities, turn: BotTurn) -> None:
        it = session.iter
        assert it is not None
        causes = self._causes(session)
        c = causes[it.index]
        yn = ent.yes_no
        if yn is None:
            self._nomatch(session, step, turn)
            return
        session.nomatch = 0
        if it.phase == "check":
            assert c.check is not None
            confirmed = yn == YesNo.DONT_KNOW or yn.value == c.check.confirm_on
            if not confirmed:
                session.checked.append(f"{c.text}: не подтвердилось")
                it.index += 1
                self._advance_causes(session, step, turn)
                return
            if c.fix_escalate:
                session.checked.append(f"{c.text}: подтвердилось, требуется сервис")
                if c.fix:
                    turn.say.append(c.fix)
                self._iter_result(session, step, "escalate", turn)
                return
            lines = [c.fix or P.CHECK_IT, P.HELPED_Q]
            rendered = self._render(session, lines)
            turn.say.extend(rendered)
            session.last_prompt = rendered
            it.phase = "helped"
            return
        # phase == helped
        if yn == YesNo.YES:
            session.checked.append(f"{c.text}: устранено")
            self._iter_result(session, step, "resolved", turn)
        elif yn == YesNo.NO:
            session.checked.append(f"{c.text}: не помогло")
            it.index += 1
            self._advance_causes(session, step, turn)
        else:
            turn.say.append(P.ANSWER_YES_NO)
            turn.say.extend(session.last_prompt)

    def _advance_causes(self, session: Session, step: Step, turn: BotTurn) -> None:
        result = self._iter_show(session, step, turn)
        if result is not None:
            self._iter_result(session, step, result, turn)

    def _procedure_input(self, session: Session, step: Step, ent: Entities, turn: BotTurn) -> None:
        it = session.iter
        assert it is not None
        proc = session.slots.get(step.slot or "")
        assert isinstance(proc, Procedure)
        yn = ent.yes_no
        if yn is None:
            self._nomatch(session, step, turn)
            return
        session.nomatch = 0
        if it.phase == "final":
            if yn == YesNo.YES:
                session.checked.append(f"{proc.title}: выполнено, работает")
                self._iter_result(session, step, "completed", turn)
            elif yn == YesNo.NO:
                session.checked.append(f"{proc.title}: выполнено, но не работает")
                self._iter_result(session, step, "failed", turn)
            else:
                turn.say.append(P.ANSWER_YES_NO)
                turn.say.extend(session.last_prompt)
            return
        if yn == YesNo.YES:
            it.index += 1
            it.fails = 0
            self._iter_show(session, step, turn)
            return
        it.fails += 1
        ps = proc.steps[it.index]
        if it.fails >= 2:
            session.checked.append(f"{proc.title}: не получилось на шаге {it.index + 1}")
            self._iter_result(session, step, "failed", turn)
            return
        lines = [ps.hint] if ps.hint else [P.REPEAT_STEP, ps.say]
        lines.append(P.SAY_DONE)
        rendered = self._render(session, lines)
        turn.say.extend(rendered)
        session.last_prompt = rendered
