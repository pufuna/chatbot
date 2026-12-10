from pathlib import Path

import pytest

from app.bot import ROOT
from app.knowledge.base import KnowledgeBase, KnowledgeError
from app.knowledge.models import DeviceType


def test_production_mode_skips_unverified() -> None:
    kb = KnowledgeBase.load(ROOT / "knowledge", allow_unverified=False)
    assert kb.errors == []  # в репозитории пока только демо-данные


def test_demo_records_are_marked(kb: KnowledgeBase) -> None:
    for rec in [*kb.devices, *kb.errors, *kb.parameters, *kb.procedures, *kb.symptoms]:
        assert not rec.verified, "демо-данные не должны быть помечены как проверенные"
        assert "DEMO" in rec.source.manual.upper() or "ДЕМО" in rec.source.manual.upper()


def test_find_error(kb: KnowledgeBase) -> None:
    assert kb.find_error("oc1").status == "found"
    assert kb.find_error("OH").status == "ambiguous"
    assert kb.find_error("OH", device_type=DeviceType.SOFT_STARTER).status == "found"
    assert kb.find_error("OH", series="ESQ-DEMO-VFD").one.series == "ESQ-DEMO-VFD"
    assert kb.find_error("XX9").status == "not_found"


def test_find_procedure(kb: KnowledgeBase) -> None:
    p = kb.find_procedure("как сделать сброс на заводские")
    assert p is not None and p.id == "factory_reset"


def test_unknown_series_rejected(tmp_path: Path) -> None:
    (tmp_path / "devices").mkdir()
    (tmp_path / "errors").mkdir()
    (tmp_path / "errors" / "x.yaml").write_text(
        "items:\n  - series: NOPE\n    code: A1\n    title: t\n    source: {manual: m}\n"
        "    causes: [{id: c, text: t}]\n",
        encoding="utf-8",
    )
    with pytest.raises(KnowledgeError, match="неизвестная серия"):
        KnowledgeBase.load(tmp_path, allow_unverified=True)


def test_invalid_record_reports_file(tmp_path: Path) -> None:
    (tmp_path / "devices").mkdir()
    (tmp_path / "devices" / "bad.yaml").write_text("items:\n  - series: X\n", encoding="utf-8")
    with pytest.raises(KnowledgeError, match="bad.yaml"):
        KnowledgeBase.load(tmp_path, allow_unverified=True)
