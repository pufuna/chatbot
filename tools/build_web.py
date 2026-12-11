"""Сборка веб-симулятора: код бота, база знаний и сценарии встраиваются в одну HTML-страницу.

    python -m tools.build_web          → web/dist/index.html

В браузере код выполняется через Pyodide (Python, скомпилированный в WebAssembly),
то есть это тот же движок, что и в консольном симуляторе, а не его копия.
"""

from __future__ import annotations

import json
import sys

from app.bot import ROOT

PATTERNS = ["app/**/*.py", "knowledge/**/*.yaml", "scenarios/*.yaml"]
SKIP_DIRS = {"__pycache__", "sources"}


def collect() -> dict[str, str]:
    files: dict[str, str] = {}
    for pattern in PATTERNS:
        for path in sorted(ROOT.glob(pattern)):
            rel = path.relative_to(ROOT)
            if SKIP_DIRS & set(rel.parts):
                continue
            files[rel.as_posix()] = path.read_text(encoding="utf-8")
    return files


def main() -> int:
    template = (ROOT / "web" / "template.html").read_text(encoding="utf-8")
    bundle = json.dumps(collect(), ensure_ascii=False).replace("<", "\\u003c")
    if "/*BUNDLE*/" not in template:
        print("В шаблоне нет метки /*BUNDLE*/")
        return 1
    out = ROOT / "web" / "dist" / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(template.replace("/*BUNDLE*/", bundle), encoding="utf-8")
    print(f"{out.relative_to(ROOT)}: {out.stat().st_size // 1024} КБ")
    return 0


if __name__ == "__main__":
    sys.exit(main())
