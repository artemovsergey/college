#!/usr/bin/env python3
"""Ворота этапа 1: репозиторий предмета готов к работе.

Запуск из корня репозитория предмета:
    python3 scripts/check_repo.py
    python3 scripts/check_repo.py --root PATH

Проверяет то, что обещает скилл `init-course-repository`: структуру, заполненный
`course.yaml`, арифметику часов, чистоту каталога и реестр нормативных
документов. Содержание РП и КТП не проверяется — это следующие этапы.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import yaml

DEFAULT_ROOT = Path(__file__).resolve().parent.parent
ROOT = DEFAULT_ROOT

REQUIRED_DIRS = [
    "syllabus",
    "syllabus/normative",
    "course",
    "solutions",
    "templates",
    ".agents/skills",
    ".opencode/agents",
    ".github/workflows",
]
REQUIRED_FILES = [
    "AGENTS.md",
    "README.md",
    "course.yaml",
    "plan.yml",
    "docs/architecture.md",
    "docs/pipeline.md",
    "templates/titlepage.md",
    "syllabus/normative.yml",
    ".opencode/agents/models.yml",
]
# Что нужно к этапу 1: специальность, модуль, МДК/УД и часы.
# Квалификация, группа, курс, семестр, год и преподаватель появляются позже —
# на старте разработки их может не быть, и это не блокирует работу.
DEFERRED_FIELDS = {
    "group": "этап КТП",
    "study_year": "этап КТП",
    "semester": "этап КТП",
    "year": "этап КТП и этап УМК",
    "teacher": "этап КТП и этап УМК",
}
HOUR_KEYS = ("theory", "practice", "selfstudy", "course_design", "consultation", "exam")
PLACEHOLDERS = {
    "МДК 00.00",
    "Название предмета",
    "Квалификация",
    "ПМ.00 Название модуля",
    "ГРУППА",
    "Фамилия И.О.",
    "mdk0000",
}
SECRETS = re.compile(r"ghp_[A-Za-z0-9]{10,}|github_pat_[A-Za-z0-9_]{10,}|"
                     r"sk-[A-Za-z0-9]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----")
SECRET_SCAN_SKIP = ("node_modules", "dist", ".git", "__pycache__")
NORMATIVE_SKIP = ("scripts", "node_modules", "dist", ".git")

ERRORS: list[str] = []
WARNINGS: list[str] = []


def error(msg: str) -> None:
    ERRORS.append(msg)


def warn(msg: str) -> None:
    WARNINGS.append(msg)


def load_yaml(rel: str) -> dict:
    path = ROOT / rel
    if not path.exists():
        return {}
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        error(f"{rel}: не парсится как YAML ({exc})")
        return {}


def walk_files(skip: tuple[str, ...]):
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in skip for part in path.relative_to(ROOT).parts):
            continue
        yield path


def check_structure() -> None:
    for rel in REQUIRED_DIRS:
        if not (ROOT / rel).is_dir():
            error(f"нет каталога {rel}/")
    for rel in REQUIRED_FILES:
        if not (ROOT / rel).is_file():
            error(f"нет файла {rel}")


def check_clean(fresh: bool) -> None:
    if (ROOT / "dist").exists():
        if fresh:
            error("в новом репозитории не должно быть dist/ — удалить")
        else:
            warn("dist/ есть — для собранного курса это нормально")
    for path in ROOT.rglob("__pycache__"):
        error(f"мусор сборки: {path.relative_to(ROOT)}")
        break
    if (ROOT / ".env").exists():
        error("в репозитории лежит .env — секреты не хранятся в git")
    for path in walk_files(SECRET_SCAN_SKIP):
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if SECRETS.search(text):
            error(f"похоже на секрет: {path.relative_to(ROOT)}")


def as_int(value, field: str) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        error(f"course.yaml: hours.{field} — не число: {value!r}")
        return 0


def check_metadata() -> dict:
    data = load_yaml("course.yaml")
    course = data.get("course") or {}
    hours = data.get("hours") or {}

    for field in ("code", "title", "specialty", "module", "repo_slug"):
        value = str(course.get(field, "")).strip()
        if not value:
            error(f"course.yaml: пустое поле course.{field}")
        elif value in PLACEHOLDERS:
            error(f"course.yaml: course.{field} остался заглушкой «{value}»")

    qualification = str(course.get("qualification", "") or "").strip()
    if not qualification or qualification in PLACEHOLDERS:
        warn("course.yaml: course.qualification не заполнено — понадобится к РП")

    for field, where in DEFERRED_FIELDS.items():
        value = str(course.get(field, "") or "").strip()
        if value and value not in PLACEHOLDERS:
            continue
        warn(f"course.yaml: course.{field} не заполнено — понадобится на {where}")
    slug = str(course.get("repo_slug", ""))
    if slug and not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", slug):
        error(f"course.yaml: repo_slug «{slug}» — только латиница, цифры, точка и дефис")
    stack = course.get("stack") or []
    stack_source = str(course.get("stack_source", "") or "").strip().lower()
    if not stack_source:
        stack_source = "custom" if stack else "poop"
    if stack_source not in {"poop", "custom"}:
        error("course.yaml: stack_source должен быть poop или custom")
    elif stack_source == "custom" and not stack:
        error("course.yaml: stack_source=custom, но stack пуст — задайте стек или верните ПООП")

    total = as_int(hours.get("total"), "total")
    parts = sum(as_int(hours.get(key), key) for key in HOUR_KEYS)
    if total <= 0:
        error("course.yaml: hours.total не заполнен")
    elif parts and total != parts:
        breakdown = " + ".join(str(hours.get(key) or 0) for key in HOUR_KEYS)
        error(f"course.yaml: hours.total={total}, а сумма по видам = {parts} ({breakdown}) — "
              f"часы не сходятся")
    elif not parts:
        warn("course.yaml: hours.total задан без разбивки — уточнить к РП/КТП")
    return course


def check_normative() -> None:
    data = load_yaml("syllabus/normative.yml")
    documents = data.get("documents") or []
    if not documents:
        warn("syllabus/normative.yml: нет документов — к РП понадобятся ФГОС и учебный план")
        warn("нет ФГОС специальности — понадобится к РП")
        warn("нет учебного плана — понадобится к РП")
        return
    kinds: list[str] = []
    for doc in documents:
        rel = str(doc.get("file") or "")
        if not rel:
            error(f"normative.yml: у «{doc.get('id')}» нет file")
            continue
        if not rel.startswith("syllabus/normative/"):
            warn(f"normative.yml: путь «{rel}» указан не от корня репозитория")
        if not (ROOT / rel).exists():
            error(f"normative.yml: файл не найден — {rel}")
        kinds.append(rel.lower())
    joined = " ".join(kinds)
    if "fgos" not in joined:
        warn("нет ФГОС специальности — понадобится к РП")
    titles = " ".join(str(d.get("title", "")).lower() for d in documents)
    if "uchebny-plan" not in joined and not re.search(r"учебн\w*\s+план", titles):
        warn("нет учебного плана — понадобится к РП")
    if not (ROOT / "templates" / "rp-pm.docx").exists() and \
            not (ROOT / "templates" / "rp-ud.docx").exists():
        warn("нет шаблона РП — понадобится к РП")


def main() -> int:
    global ROOT
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default="", help="корень проверяемого репозитория")
    args = ap.parse_args()
    if args.root:
        ROOT = Path(args.root).resolve()

    fresh = not (load_yaml("plan.yml").get("sections") or [])
    check_structure()
    check_clean(fresh)
    check_metadata()
    check_normative()

    for line in WARNINGS:
        print(f"WARN: {line}")
    for line in ERRORS:
        print(f"ERROR: {line}")
    if ERRORS:
        print(f"Репозиторий: ошибок {len(ERRORS)}, предупреждений {len(WARNINGS)}")
        return 1
    print(f"Репозиторий: ошибок нет, предупреждений {len(WARNINGS)} — этап 1 пройден")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
