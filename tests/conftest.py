from pathlib import Path

import pytest

from app.bot import ROOT, build_engine
from app.dialog.engine import DialogEngine, EngineConfig
from app.knowledge.base import KnowledgeBase
from app.nlu.entities import EntityExtractor


@pytest.fixture(scope="session")
def kb() -> KnowledgeBase:
    return KnowledgeBase.load(ROOT / "knowledge", allow_unverified=True)


@pytest.fixture(scope="session")
def extractor(kb: KnowledgeBase) -> EntityExtractor:
    return EntityExtractor(kb)


@pytest.fixture
def engine() -> DialogEngine:
    return build_engine(allow_unverified=True, config=EngineConfig())


TESTS_DIR = Path(__file__).parent
