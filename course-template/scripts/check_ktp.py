#!/usr/bin/env python3
"""Проверяет КТП на соответствие РП: часы, компетенции, порядок занятий.

Запуск из корня репозитория предмета:
    python3 scripts/check_ktp.py

Нужен на этапе 2 и при повторном входе в готовый курс: если РП и КТП уже есть,
их согласованность проверяется этим скриптом, а не переписыванием заново.

Сверка с учебным планом остаётся ручной: план — это docx с объединёнными
ячейками, автоматическому разбору он не поддаётся надёжно. Скрипт проверяет
то, что можно проверить машинно: часы РП ↔ КТП, покрытие компетенций,
уникальность номеров и то, что практика не идёт раньше лекции-опоры.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
ERRORS: list[str] = []
WARNINGS: list[str] = []


def load(rel: str) -> dict:
    path = ROOT / rel
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def error(msg: str) -> None:
    ERRORS.append(msg)


def warn(msg: str) -> None:
    WARNINGS.append(msg)


def norm(code: str) -> str:
    """«МДК. 01.04» и «МДК 01.04» — один и тот же код."""
    return re.sub(r"[\s.]+", "", str(code)).upper()


def course_mdk() -> str:
    data = load("course.yaml")
    meta = data.get("course") or data
    return str(meta.get("code", ""))


def rp_section_for(rp: dict, code: str) -> dict | None:
    target = norm(code)
    for section in rp.get("sections") or []:
        if norm(section.get("mdk", "")) == target:
            return section
    return None


def check_hours(rp_section: dict, ktp: dict) -> None:
    ktp_hours = ktp.get("hours") or {}
    rp_hours = rp_section.get("hours") or {}
    pairs = [
        ("total", rp_hours.get("total"), ktp_hours.get("total")),
        ("theory", rp_hours.get("theory"), ktp_hours.get("theory")),
        ("practice", rp_hours.get("practice"), ktp_hours.get("practice")),
        ("selfstudy", rp_hours.get("selfstudy"), ktp_hours.get("selfstudy")),
    ]
    for name, in_rp, in_ktp in pairs:
        if in_rp is None or in_ktp is None:
            continue
        if int(in_rp) != int(in_ktp):
            error(f"часы {name}: в РП {in_rp}, в КТП {in_ktp}")

    lessons = [lesson for section in ktp.get("sections") or []
               for lesson in section.get("lessons") or []]
    total = sum(int(lesson.get("hours", 0)) for lesson in lessons)
    declared = int(ktp_hours.get("total", 0))
    if declared and total != declared:
        error(f"КТП: сумма часов занятий {total} != hours.total {declared}")
    theory = sum(int(lesson.get("hours", 0)) for lesson in lessons
                 if lesson.get("kind") == "lecture")
    practice = sum(int(lesson.get("hours", 0)) for lesson in lessons
                   if lesson.get("kind") == "practice")
    if int(ktp_hours.get("theory", theory)) != theory:
        error(f"КТП: лекций на {theory} ч, а в hours.theory {ktp_hours.get('theory')}")
    if int(ktp_hours.get("practice", practice)) != practice:
        error(f"КТП: практик на {practice} ч, а в hours.practice {ktp_hours.get('practice')}")


def check_ids(ktp: dict) -> list[dict]:
    lessons = [lesson for section in ktp.get("sections") or []
               for lesson in section.get("lessons") or []]
    seen_ids: set[str] = set()
    seen_numbers: set[tuple[str, int]] = set()
    for lesson in lessons:
        lid = str(lesson.get("id", ""))
        number = int(lesson.get("number", 0))
        if not lid:
            error("КТП: занятие без id")
        elif lid in seen_ids:
            error(f"КТП: повтор id {lid}")
        seen_ids.add(lid)
        key = (str(lesson.get("kind", "")), number)
        if key in seen_numbers:
            error(f"КТП: повтор номера {number} среди занятий вида {key[0]}")
        seen_numbers.add(key)
        if number <= 0:
            error(f"КТП: у занятия {lid} нет номера")
        if not lesson.get("title"):
            error(f"КТП: у занятия {lid} нет темы")
        if int(lesson.get("hours", 0)) <= 0:
            error(f"КТП: у занятия {lid} нет часов")
    return lessons


def check_outcomes(rp: dict, rp_section: dict, lessons: list[dict]) -> None:
    known = {str(item.get("code")) for item in rp.get("outcomes") or []}
    used: set[str] = set()
    for lesson in lessons:
        for code in lesson.get("outcomes") or []:
            used.add(str(code))
            if known and str(code) not in known:
                error(f"КТП: занятие {lesson.get('id')} ссылается на код {code}, которого нет в РП")
    if not known:
        warn("РП: пустой outcomes — покрытие компетенций проверить нечем")
        return
    required = {str(code) for code in rp_section.get("outcomes") or []}
    missing = sorted(required - used)
    if missing:
        warn("КТП не покрывает компетенции МДК: " + ", ".join(missing))


def check_order(ktp: dict) -> None:
    for section in ktp.get("sections") or []:
        lessons = section.get("lessons") or []
        if not lessons:
            error(f"КТП: раздел {section.get('number')} без занятий")
            continue
        kinds = [str(lesson.get("kind")) for lesson in lessons]
        if "practice" not in kinds:
            error(f"КТП: раздел {section.get('number')} без практических занятий")
        if "lecture" not in kinds:
            warn(f"КТП: раздел {section.get('number')} без лекций")
            continue
        first_lecture = kinds.index("lecture")
        first_practice = kinds.index("practice") if "practice" in kinds else None
        if first_practice is not None and first_practice < first_lecture:
            error(f"КТП: раздел {section.get('number')} начинается с практики до лекции-опоры")


def check_files(lessons: list[dict]) -> None:
    missing = [str(lesson.get("id")) for lesson in lessons
               if lesson.get("file") and not (ROOT / str(lesson["file"])).exists()]
    if missing:
        warn("нет файлов занятий (нормально до этапа 4): " + ", ".join(missing))


def main() -> int:
    rp = load("syllabus/rp.yml")
    ktp = load("syllabus/ktp.yml")
    if not rp.get("sections"):
        print("SKIP: РП не собрана — этап 1 не начат")
        return 0
    if not ktp.get("sections"):
        print("SKIP: КТП не собран — этап 2 не начат")
        return 0

    code = course_mdk()
    section = rp_section_for(rp, code)
    if section is None:
        error(f"в РП нет раздела для {code} — КТП не с чем сверять")
    else:
        check_hours(section, ktp)
        if str(section.get("title", "")).strip().lower() != str(
                (ktp.get("sections") or [{}])[0].get("title", "")).strip().lower():
            warn("тема раздела в КТП и в РП различаются")

    lessons = check_ids(ktp)
    if section is not None:
        check_outcomes(rp, section, lessons)
    check_order(ktp)
    check_files(lessons)

    for line in WARNINGS:
        print(f"WARN: {line}")
    for line in ERRORS:
        print(f"ERROR: {line}")
    if ERRORS:
        print(f"КТП ↔ РП: ошибок {len(ERRORS)}, предупреждений {len(WARNINGS)}")
        return 1
    print(f"КТП ↔ РП: ошибок нет, предупреждений {len(WARNINGS)} — КТП соответствует РП")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
