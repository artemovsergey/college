#!/usr/bin/env python3
"""Проверяет, что у каждого агента явно записана модель.

Модель — настройка, но она должна быть видна в файле агента, а не подразумеваться
по умолчанию. Скрипт печатает таблицу и падает, если модель не указана или
отличается от ожидаемой.

    python3 scripts/check_agents.py
    python3 scripts/check_agents.py --expect opencode-go/deepseek-v4.1-flash
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODEL = re.compile(r"^model:\s*(\S+)\s*$", re.MULTILINE)


def agent_files() -> list[Path]:
    return sorted((ROOT / ".opencode" / "agents").glob("*.md"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expect", help="ожидаемая модель для всех агентов")
    parser.add_argument("--global", dest="include_global", action="store_true",
                        help="дополнительно проверить ~/.config/opencode/agents")
    args = parser.parse_args()

    files = agent_files()
    if args.include_global:
        files += sorted((Path.home() / ".config" / "opencode" / "agents").glob("*.md"))
    if not files:
        print("ERROR: не найдено ни одного агента в .opencode/agents")
        return 2

    errors = 0
    print(f"{'Агент':34} {'Где':10} Модель")
    print("-" * 78)
    seen: dict[str, str] = {}
    for path in files:
        text = path.read_text(encoding="utf-8")
        match = MODEL.search(text)
        model = match.group(1) if match else ""
        where = "проект" if path.is_relative_to(ROOT) else "глобальный"
        if not model:
            print(f"{path.stem:34} {where:10} <не указана>")
            errors += 1
            continue
        seen.setdefault(path.stem, model)
        print(f"{path.stem:34} {where:10} {model}")
        if args.expect and model != args.expect:
            errors += 1
    if args.expect and errors:
        print(f"\nERROR: ожидалась модель {args.expect}")
    print(f"\nАгентов: {len(seen)}; ошибок: {errors}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
