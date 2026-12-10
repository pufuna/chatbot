"""Сборка бота из каталогов базы знаний и сценариев."""

from __future__ import annotations

from pathlib import Path

from app.dialog.engine import DialogEngine, EngineConfig
from app.dialog.handlers import HANDLERS
from app.dialog.scenario import ScenarioSet
from app.knowledge.base import KnowledgeBase

ROOT = Path(__file__).resolve().parent.parent


def build_engine(
    knowledge_dir: Path | str = ROOT / "knowledge",
    scenarios_dir: Path | str = ROOT / "scenarios",
    allow_unverified: bool = False,
    config: EngineConfig | None = None,
) -> DialogEngine:
    kb = KnowledgeBase.load(knowledge_dir, allow_unverified=allow_unverified)
    scenarios = ScenarioSet.load(scenarios_dir, set(HANDLERS))
    return DialogEngine(kb, scenarios, config)
