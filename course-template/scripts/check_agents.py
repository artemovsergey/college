#!/usr/bin/env python3
"""Проверяет модели агентов по реестру ролей.

Реестр `.opencode/agents/models.yml` — источник правды: у каждой роли есть
основная и запасная модель. Агент проходит ворота, если его `model` входит
в этот список. Одна общая модель для всех агентов больше не требуется.

    python3 scripts/check_agents.py
    python3 scripts/check_agents.py --global
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
MODEL = re.compile(r"^model:\s*(\S+)\s*$", re.MULTILINE)
REGISTRY = Path(".opencode") / "agents" / "models.yml"
REQUIRED_SKILLS = (
    "init-course-repository",
    "draft-course-plan",
    "create-rp",
    "create-ktp",
    "build-course-plan",
    "write-deep-lecture",
    "write-guided-practice",
    "build-presentation",
    "build-presentation-board",
    "assemble-umk",
)


def agent_files(root: Path) -> list[Path]:
    return sorted((root / ".opencode" / "agents").glob("*.md"))


def load_registry(root: Path) -> dict[str, dict]:
    path = root / REGISTRY
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    agents = data.get("agents", data)
    return agents if isinstance(agents, dict) else {}


def allowed_models(entry: dict) -> list[str]:
    values = [entry.get("primary"), entry.get("fallback")]
    values.extend(entry.get("models") or [])
    return [str(value) for value in values if value]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default="", help="корень курса")
    parser.add_argument("--expect", help="временный пин: ожидаемая модель для всех агентов")
    parser.add_argument("--global", dest="include_global", action="store_true",
                        help="дополнительно проверить ~/.config/opencode/agents")
    args = parser.parse_args()

    root = Path(args.root).resolve() if args.root else ROOT
    files = agent_files(root)
    if args.include_global:
        files += sorted((Path.home() / ".config" / "opencode" / "agents").glob("*.md"))
    if not files:
        print("ERROR: не найдено ни одного агента в .opencode/agents")
        return 2

    registry = load_registry(root)
    errors = 0
    if not registry:
        print("ERROR: нет .opencode/agents/models.yml — реестр моделей не задан")
        errors += 1

    print(f"{'Агент':34} {'Где':10} Модель")
    print("-" * 78)
    seen: dict[str, str] = {}
    project_agents: set[str] = set()
    for path in files:
        text = path.read_text(encoding="utf-8")
        match = MODEL.search(text)
        model = match.group(1) if match else ""
        where = "проект" if path.is_relative_to(root) else "глобальный"
        if not model:
            print(f"{path.stem:34} {where:10} <не указана>")
            errors += 1
            continue
        seen.setdefault(path.stem, model)
        print(f"{path.stem:34} {where:10} {model}")
        if args.expect and model != args.expect:
            errors += 1
        if where == "проект":
            project_agents.add(path.stem)
            entry = registry.get(path.stem)
            if not entry:
                print(f"ERROR: {path.stem}: не описан в models.yml — у роли нет допустимых моделей")
                errors += 1
                continue
            allowed = allowed_models(entry)
            if model not in allowed:
                print(
                    f"ERROR: {path.stem}: модель {model} не входит в допустимые "
                    f"для роли: {', '.join(allowed) or '<пусто>'}"
                )
                errors += 1

    if registry:
        for name in sorted(set(registry) - project_agents):
            print(f"ERROR: {name}: описан в models.yml, но агента нет в .opencode/agents")
            errors += 1

    skills_dir = root / ".agents" / "skills"
    for skill in REQUIRED_SKILLS:
        if not (skills_dir / skill / "SKILL.md").is_file():
            print(f"ERROR: скилл {skill}: нет .agents/skills/{skill}/SKILL.md")
            errors += 1
    if skills_dir.is_dir():
        for path in sorted(skills_dir.iterdir()):
            if path.is_dir() and not path.name.startswith("_") and not (path / "SKILL.md").is_file():
                print(f"ERROR: скилл {path.name}: нет SKILL.md")
                errors += 1

    if args.expect and errors:
        print(f"\nERROR: ожидалась модель {args.expect}")
    print(f"\nАгентов: {len(seen)}; ошибок: {errors}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
