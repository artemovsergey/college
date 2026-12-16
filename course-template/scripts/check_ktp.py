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

import argparse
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
    sections = [
        section
        for section in rp.get("sections") or []
        if norm(section.get("mdk", "")) == target
    ]
    if not sections:
        return None
    hours = {
        key: sum(as_int((section.get("hours") or {}).get(key)) or 0
                 for section in sections)
        for key in ("total", "theory", "practice", "selfstudy")
    }
    course_hours = rp.get("hours") or {}
    if as_int(course_hours.get("mdk_total")) is not None:
        hours = {
            "total": as_int(course_hours.get("mdk_total")),
            "theory": as_int(course_hours.get("theory")) or 0,
            "practice": as_int(course_hours.get("practice")) or 0,
            "selfstudy": as_int(course_hours.get("selfstudy")) or 0,
        }
    merged = dict(sections[0])
    merged["hours"] = hours
    return merged


def as_int(value: object) -> int | None:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def check_scope(rp_section: dict, ktp: dict) -> tuple[int | None, int | None]:
    """Проверяет, какой объём закрывает КТП: весь МДК или один семестр.

    РП описывает весь МДК, КТП — один семестр. Без явной границы нельзя
    отличить «план меньше РП» от ошибки в часах, поэтому scope обязателен.
    """
    scope = ktp.get("scope") or {}
    rp_hours = rp_section.get("hours") or {}
    for key in ("mdk", "semester", "mdk_total", "semester_total"):
        if scope.get(key) in (None, ""):
            error(f"КТП: в scope нет {key} — неясно, какой объём закрывает план")

    mdk_total = as_int(scope.get("mdk_total"))
    semester_total = as_int(scope.get("semester_total"))
    rp_total = as_int(rp_hours.get("total"))
    if mdk_total is not None and rp_total is not None and mdk_total != rp_total:
        error(f"КТП: scope.mdk_total={mdk_total}, а в РП total={rp_total}")
    if (mdk_total is not None and semester_total is not None
            and semester_total > mdk_total):
        error(
            f"КТП: scope.semester_total={semester_total} больше "
            f"scope.mdk_total={mdk_total}"
        )
    declared = as_int((ktp.get("hours") or {}).get("total"))
    if semester_total is not None and declared is not None and declared != semester_total:
        error(f"КТП: hours.total={declared}, а scope.semester_total={semester_total}")
    return mdk_total, semester_total


def check_hours(rp_section: dict, ktp: dict) -> None:
    ktp_hours = ktp.get("hours") or {}
    rp_hours = rp_section.get("hours") or {}
    mdk_total, semester_total = check_scope(rp_section, ktp)

    lessons = [lesson for section in ktp.get("sections") or []
               for lesson in section.get("lessons") or []]
    total = sum(int(lesson.get("hours", 0)) for lesson in lessons)
    target = semester_total if semester_total is not None else as_int(
        ktp_hours.get("total"))
    if target and total != target:
        error(f"КТП: сумма часов занятий {total} != scope.semester_total {target}")

    theory = sum(int(lesson.get("hours", 0)) for lesson in lessons
                 if lesson.get("kind") == "lecture")
    practice = sum(int(lesson.get("hours", 0)) for lesson in lessons
                   if lesson.get("kind") == "practice")
    declared_theory = as_int(ktp_hours.get("theory"))
    declared_practice = as_int(ktp_hours.get("practice"))
    if declared_theory is not None and declared_theory != theory:
        error(f"КТП: лекций на {theory} ч, а в hours.theory {declared_theory}")
    if declared_practice is not None and declared_practice != practice:
        error(f"КТП: практик на {practice} ч, а в hours.practice {declared_practice}")

    # Если КТП закрывает весь МДК, разбивка по видам тоже должна совпасть с РП.
    # Для части семестра сравнивать её с РП нельзя: суммы относятся к разным объёмам.
    if mdk_total is not None and semester_total == mdk_total:
        for name, actual in (("theory", theory), ("practice", practice)):
            in_rp = as_int(rp_hours.get(name))
            if in_rp is not None and in_rp != actual:
                error(f"часы {name}: в РП {in_rp}, в КТП {actual}")
        rp_selfstudy = as_int(rp_hours.get("selfstudy"))
        ktp_selfstudy = as_int(ktp_hours.get("selfstudy"))
        if (rp_selfstudy is not None and ktp_selfstudy is not None
                and rp_selfstudy != ktp_selfstudy):
            error(f"часы selfstudy: в РП {rp_selfstudy}, в КТП {ktp_selfstudy}")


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
        if not (lesson.get("title") or lesson.get("topic")):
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default="", help="корень курса (по умолчанию — репозиторий скрипта)")
    args = parser.parse_args()
    if args.root:
        global ROOT
        ROOT = Path(args.root).resolve()

    rp = load("syllabus/rp.yml")
    ktp = load("syllabus/ktp.yml")
    if not rp.get("sections"):
        print("SKIP: РП не собрана — этап 2 не начат")
        return 0
    if not ktp.get("sections"):
        print("SKIP: КТП не собран — этап 3 не начат")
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
