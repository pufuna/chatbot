"""Проверка базы знаний и сценариев + отчёт о покрытии.

    python -m tools.validate
"""

from __future__ import annotations

import sys
from collections import Counter

from app.bot import ROOT
from app.dialog.handlers import HANDLERS
from app.dialog.scenario import ScenarioError, ScenarioSet
from app.knowledge.base import KnowledgeBase, KnowledgeError


def main() -> int:
    try:
        full = KnowledgeBase.load(ROOT / "knowledge", allow_unverified=True)
        prod = KnowledgeBase.load(ROOT / "knowledge", allow_unverified=False)
        scenarios = ScenarioSet.load(ROOT / "scenarios", set(HANDLERS))
    except (KnowledgeError, ScenarioError) as e:
        print(f"ОШИБКА: {e}")
        return 1
    print("База знаний: OK. Сценарии: OK.\n")
    print(f"{'Серия':<16} {'тип':<13} {'ошибок':>7} {'провер.':>8} {'парам.':>7} {'провер.':>8}")
    errs, errs_ok = Counter(e.series for e in full.errors), Counter(e.series for e in prod.errors)
    pars, pars_ok = Counter(p.series for p in full.parameters), Counter(p.series for p in prod.parameters)
    for d in full.devices:
        s = d.series
        print(f"{s:<16} {d.type.value:<13} {errs[s]:>7} {errs_ok[s]:>8} {pars[s]:>7} {pars_ok[s]:>8}")
    print(f"\nИнструкций: {len(full.procedures)} (проверено {len(prod.procedures)})")
    print(f"Деревьев по симптомам: {len(full.symptoms)} (проверено {len(prod.symptoms)})")
    print(f"Сценариев: {len(scenarios.scenarios)}, шагов: {sum(len(s.steps) for s in scenarios.scenarios.values())}")
    if not prod.errors:
        print("\nВНИМАНИЕ: проверенных записей об ошибках нет — в рабочем режиме бот будет переводить всё на инженера.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
