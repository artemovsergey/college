#!/usr/bin/env python3
"""Ворота «нет дрейфа правил»: один стандарт живёт в одном месте.

Запуск из корня репозитория предмета:

    python3 scripts/check_docs_drift.py
    python3 scripts/check_docs_drift.py --global   # сверить с глобальными скиллами

Что проверяется:

1. Внутри одного файла нет повторяющихся блоков: скопированный чек-лист —
   это уже два стандарта, которые разойдутся.
2. Текст рубрики не продублирован в агентах, скиллах и документах: рубрики
   живут в `_shared/rubrics/`, остальные ссылаются.
3. Конфиги, которые должны существовать в одном экземпляре, не разошлись:
   `docs/model-profiles.yml` против `.agents/model-profiles.yml`.
4. Отчёты проверки ссылаются на существующую рубрику и на её актуальную версию.
   Корень курса задаётся `--root PATH` (по умолчанию — репозиторий скрипта).
5. `--global`: локальные копии скиллов и агентов совпадают с глобальными
   (`~/.config/opencode/`), иначе правка дойдёт только до одной машины.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Iterator

import yaml

def _root() -> Path:
    """Корень курса: `--root PATH`, иначе каталог репозитория скрипта."""
    argv = sys.argv[1:]
    for index, arg in enumerate(argv):
        if arg == "--root" and index + 1 < len(argv):
            return Path(argv[index + 1]).resolve()
        if arg.startswith("--root="):
            return Path(arg.split("=", 1)[1]).resolve()
    return Path(__file__).resolve().parent.parent


ROOT = _root()
GLOBAL = Path.home() / ".config" / "opencode"

ERRORS: list[str] = []
WARNINGS: list[str] = []

RUBRIC_DIR = ROOT / ".agents" / "skills" / "_shared" / "rubrics"
RUBRIC_PATTERN = re.compile(r"^\{2,}")
DUPLICATE_PAIRS = [
    ("docs/model-profiles.yml", ".agents/model-profiles.yml"),
]
DOC_FILES = ["AGENTS.md", "docs/pipeline.md", "docs/writing-style.md", "docs/visual-style.md"]
FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def error(msg: str) -> None:
    ERRORS.append(msg)


def warn(msg: str) -> None:
    WARNINGS.append(msg)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def documents() -> list[Path]:
    """Файлы, в которых не должно быть копий рубрик и дублей блоков."""
    files: list[Path] = []
    for rel in DOC_FILES:
        path = ROOT / rel
        if path.exists():
            files.append(path)
    for pattern in (".opencode/agents/*.md", ".agents/skills/*/SKILL.md"):
        files.extend(sorted(ROOT.glob(pattern)))
    return files


def check_duplicate_blocks(path: Path, window: int = 3) -> None:
    """Один и тот же абзац дважды в одном файле — признак копипасты."""
    lines = [line.rstrip() for line in read(path).splitlines()]
    seen: dict[tuple[str, ...], int] = {}
    reported: set[tuple[str, ...]] = set()
    for index in range(len(lines) - window + 1):
        block = tuple(lines[index : index + window])
        if any(not line.strip() for line in block):
            continue
        if sum(len(line.strip()) for line in block) < 80:
            continue
        if all(line.lstrip().startswith("|") for line in block):
            continue  # одинаковые строки таблиц — норма для шаблонов
        key = tuple(line.strip() for line in block)
        if key in seen and key not in reported and index - seen[key] >= window:
            reported.add(key)
            first = seen[key] + 1
            snippet = key[0][:60]
            error(f"{path.relative_to(ROOT)}:{first} и {index + 1}: блок повторяется — «{snippet}…»")
        else:
            seen.setdefault(key, index)


def rubric_criteria() -> Iterator[tuple[Path, str, str]]:
    """Строки критериев из рубрик: (файл, код критерия, текст)."""
    if not RUBRIC_DIR.is_dir():
        return
    for path in sorted(RUBRIC_DIR.glob("*.md")):
        for line in read(path).splitlines():
            match = re.match(r"^\|\s*`([a-z][a-z0-9_-]*)`\s*\|\s*([^|]{20,})\|", line)
            if match:
                yield path, match.group(1), match.group(2).strip()


def check_rubric_copies() -> None:
    """Рубрика не должна быть переписана в другом файле целиком.

    Одна и та же формулировка правила встречается в материалах законно
    («один слайд — один тезис»). Признак копии — несколько критериев одной
    рубрики в одном файле: значит таблицу перенесли, а не сослались.
    """
    criteria = list(rubric_criteria())
    if not criteria:
        warn("нет рубрик в _shared/rubrics — проверка копий пропущена")
        return
    for path in documents():
        text = read(path)
        hits_per_rubric: dict[Path, list[str]] = {}
        for rubric_path, code, criterion in criteria:
            head = criterion[:40]
            if head and head in text:
                hits_per_rubric.setdefault(rubric_path, []).append(code)
        for rubric_path, codes in hits_per_rubric.items():
            if len(codes) >= 3:
                error(
                    f"{path.relative_to(ROOT)}: критерии {', '.join(codes)} из "
                    f"{rubric_path.name} перенесены в файл — нужна ссылка, не копия"
                )


def check_duplicate_configs() -> None:
    """Два файла с одним смыслом не должны расходиться.

    Файл-указатель (ссылается на канон и не содержит самих данных) — не копия,
    а ссылка: такой случай пропускаем.
    """
    for first, second in DUPLICATE_PAIRS:
        a, b = ROOT / first, ROOT / second
        if not (a.exists() and b.exists()):
            continue
        first_text, second_text = read(a), read(b)
        first_key = Path(second).name
        if first_key in first_text and "profiles:" not in first_text:
            continue  # указатель на канон, дублирования нет
        if first_text != second_text:
            error(
                f"{first} и {second} расходятся: один факт в двух местах. "
                f"Канон — {second}, {first} должен ссылаться на него"
            )


def check_report_rubrics() -> None:
    if not RUBRIC_DIR.is_dir():
        return
    versions: dict[str, str] = {}
    for path in RUBRIC_DIR.glob("*.md"):
        match = FRONTMATTER.match(read(path))
        if not match:
            error(f"{path.name}: нет frontmatter с полем rubric/version")
            continue
        data = yaml.safe_load(match.group(1)) or {}
        name, version = data.get("rubric"), data.get("version")
        if not name or not version:
            error(f"{path.name}: в frontmatter нет rubric/version")
            continue
        versions[str(name)] = str(version)

    for report in sorted((ROOT / "docs").glob("*-review*.md")) + sorted(
        (ROOT / "docs").glob("*-recheck*.md")
    ):
        match = FRONTMATTER.match(read(report))
        if not match:
            warn(f"{report.name}: отчёт старого формата без frontmatter")
            continue
        data = yaml.safe_load(match.group(1)) or {}
        if str(data.get("kind", "")) == "stage-report":
            continue  # отчёт этапа, а не вердикт по рубрике
        ref = str(data.get("rubric", "")).strip()
        if not ref:
            error(f"{report.name}: не указана рубрика (rubric: name@version)")
            continue
        name, _, version = ref.partition("@")
        if name not in versions:
            error(f"{report.name}: рубрики «{name}» нет в _shared/rubrics")
        elif version and version != versions[name]:
            error(
                f"{report.name}: рубрика {name}@{version}, а в файле версия "
                f"{versions[name]} — отчёт по устаревшему стандарту"
            )


def tree_files(root: Path) -> set[Path]:
    """Файлы дерева с обходом симлинков: скиллы на этой машине — ссылки."""
    files: set[Path] = set()
    for path in root.rglob("*"):
        if ".bak-" in path.name or path.name.endswith(".orig"):
            continue
        if path.is_file() or (path.is_symlink() and path.resolve().is_file()):
            files.add(path.relative_to(root))
    for link in root.glob("*"):
        if link.is_symlink() and link.resolve().is_dir():
            for path in link.resolve().rglob("*"):
                if path.is_file() and ".bak-" not in path.name:
                    files.add(Path(link.name) / path.relative_to(link.resolve()))
    return files


def compare_trees(local: Path, remote: Path, label: str) -> None:
    if not (local.is_dir() and remote.is_dir()):
        return
    local_files = tree_files(local)
    remote_files = tree_files(remote)
    for rel in sorted(local_files - remote_files):
        error(f"{label}: {rel} есть локально, но нет в {remote}")
    for rel in sorted(remote_files - local_files):
        warn(f"{label}: {rel} есть в {remote}, но не скопирован в репозиторий")
    for rel in sorted(local_files & remote_files):
        if read(local / rel) != read(remote / rel):
            error(f"{label}: {rel} расходится с {remote}")


def check_global_copies() -> None:
    compare_trees(ROOT / ".agents" / "skills", GLOBAL / "skills", "скиллы")
    compare_trees(ROOT / ".opencode" / "agents", GLOBAL / "agents", "агенты")


def main() -> int:
    for path in documents():
        check_duplicate_blocks(path)
    check_rubric_copies()
    check_duplicate_configs()
    check_report_rubrics()
    if "--global" in sys.argv[1:]:
        check_global_copies()

    for line in WARNINGS:
        print(f"WARN: {line}")
    for line in ERRORS:
        print(f"ERROR: {line}")
    if ERRORS:
        print(f"Дрейф правил: проблем {len(ERRORS)}, предупреждений {len(WARNINGS)}")
        return 1
    print(f"Дрейф правил: проблем нет, предупреждений {len(WARNINGS)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
