from pathlib import Path

import pytest

from app.bot import ROOT
from app.dialog.handlers import HANDLERS
from app.dialog.scenario import ScenarioError, ScenarioSet


def test_repository_scenarios_valid() -> None:
    ScenarioSet.load(ROOT / "scenarios", set(HANDLERS))


def _write(tmp: Path, name: str, body: str) -> None:
    (tmp / f"{name}.yaml").write_text(body, encoding="utf-8")


ESCALATE = "id: escalate\nstart: t\nsteps:\n  t: {action: transfer}\n"


def test_broken_target_detected(tmp_path: Path) -> None:
    _write(tmp_path, "escalate", ESCALATE)
    _write(tmp_path, "main", 'id: main\nstart: a\nsteps:\n  a: {say: "x", next: "nowhere"}\n')
    with pytest.raises(ScenarioError, match="nowhere"):
        ScenarioSet.load(tmp_path)


def test_bad_listen_key_detected(tmp_path: Path) -> None:
    _write(tmp_path, "escalate", ESCALATE)
    _write(tmp_path, "main", 'id: main\nstart: a\nsteps:\n  a: {say: "x", listen: yes_no, on: {maybe: a}}\n')
    with pytest.raises(ScenarioError, match="maybe"):
        ScenarioSet.load(tmp_path)


def test_unknown_handler_detected(tmp_path: Path) -> None:
    _write(tmp_path, "escalate", ESCALATE)
    _write(tmp_path, "main", "id: main\nstart: a\nsteps:\n  a: {call: nope, next: a}\n")
    with pytest.raises(ScenarioError, match="nope"):
        ScenarioSet.load(tmp_path, set(HANDLERS))


def test_yaml_on_and_yes_keys(tmp_path: Path) -> None:
    _write(tmp_path, "escalate", ESCALATE)
    _write(tmp_path, "main", 'id: main\nstart: a\nsteps:\n  a:\n    say: "x"\n    listen: yes_no\n'
           "    on:\n      yes: a\n      no: escalate:t\n")
    sc = ScenarioSet.load(tmp_path)
    assert sc.step(("main", "a")).on == {"yes": "a", "no": "escalate:t"}
