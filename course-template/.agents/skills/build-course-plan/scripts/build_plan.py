#!/usr/bin/env python3
"""Собирает plan.yml из syllabus/ktp.yml и заготовок занятий.

Запуск из корня репозитория предмета:
    python3 .agents/skills/build-course-plan/scripts/build_plan.py
    python3 .agents/skills/build-course-plan/scripts/build_plan.py --check
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml


def load_yaml(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def read_stub(path: Path) -> tuple[dict, str]:
    if not path.exists():
        return {}, ""
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    front = yaml.safe_load(parts[1]) or {}
    return front, parts[2]


def as_int(value: object) -> int | None:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="только проверить, не писать plan.yml")
    parser.add_argument("--root", default="", help="корень курса (по умолчанию — текущий каталог)")
    args = parser.parse_args()

    root = Path(args.root).resolve() if args.root else Path.cwd()
    cfg_path = root / "course.yaml"
    ktp_path = root / "syllabus" / "ktp.yml"
    outcomes_path = root / "syllabus" / "outcomes.yml"

    for path in (cfg_path, ktp_path, outcomes_path):
        if not path.exists():
            print(f"ERROR: нет файла {path.relative_to(root)}", file=sys.stderr)
            return 1

    cfg = load_yaml(cfg_path)
    ktp = load_yaml(ktp_path)
    outcomes = load_yaml(outcomes_path)

    course = cfg.get("course", {})
    course_hours = cfg.get("hours", {})
    ktp_hours = ktp.get("hours", {})
    scope = ktp.get("scope") or {}

    plan_course = {key: course.get(key) for key in
                   ("code", "title", "specialty", "group", "year", "teacher")}

    errors: list[str] = []
    warnings: list[str] = []

    for key in ("mdk", "semester", "mdk_total", "semester_total"):
        if scope.get(key) in (None, ""):
            errors.append(f"scope: не задано {key} — плану неясен объём семестра")
    mdk_total = as_int(scope.get("mdk_total"))
    semester_total = as_int(scope.get("semester_total"))
    course_total = as_int(course_hours.get("total"))
    ktp_total = as_int(ktp_hours.get("total"))
    if (mdk_total is not None and course_total is not None
            and mdk_total != course_total):
        errors.append(
            f"scope.mdk_total={mdk_total}, а в course.yaml hours.total={course_total}"
        )
    if (semester_total is not None and ktp_total is not None
            and ktp_total != semester_total):
        errors.append(
            f"scope.semester_total={semester_total}, а в КТП hours.total={ktp_total}"
        )

    plan_hours = {
        "total": semester_total if semester_total is not None else ktp_hours.get("total", 0),
        "mdk_total": mdk_total if mdk_total is not None else course_hours.get("total", 0),
        "theory": ktp_hours.get("theory", 0),
        "practice": ktp_hours.get("practice", 0),
        "course_design": ktp_hours.get("course_design", 0),
        "selfstudy": ktp_hours.get("selfstudy", 0),
        "consultation": ktp_hours.get("consultation", 0),
        "exam": ktp_hours.get("exam", 0),
    }
    plan_outcomes = [
        {"code": item.get("code"), "text": item.get("text")}
        for item in outcomes.get("outcomes", [])
    ]

    sections: list[dict] = []
    ktp_sections = ktp.get("sections", [])

    for section in ktp_sections:
        lessons: list[dict] = []
        for lesson in section.get("lessons", []):
            file_name = lesson.get("file", "")
            stub, body = read_stub(root / file_name) if file_name else ({}, "")
            lessons.append({
                "id": lesson.get("id"),
                "kind": lesson.get("kind"),
                "number": lesson.get("number"),
                "title": lesson.get("topic") or lesson.get("title") or "",
                "hours": lesson.get("hours", 0),
                "prerequisites": stub.get("prerequisites", lesson.get("prerequisites", [])),
                "outcomes": lesson.get("outcomes", stub.get("outcomes", [])),
                "sources": stub.get("sources", lesson.get("sources", [])),
                "file": file_name,
                "presentation": stub.get("presentation", lesson.get("presentation", "")),
                "slides": stub.get("slides", lesson.get("slides", "")),
                "planned": stub.get("planned", not bool(body.strip())),
            })
        sections.append({
            "number": section.get("number"),
            "title": section.get("title"),
            "goal": section.get("goal", ""),
            "lessons": lessons,
        })

    for index, section in enumerate(sections):
        section_hours = sum(lesson["hours"] for lesson in section["lessons"])
        expected = ktp_sections[index].get("hours")
        if expected is not None and section_hours != expected:
            errors.append(
                f"Раздел {section['number']}: {section_hours} ч, в КТП {expected} ч"
            )

    total_hours = sum(section["hours"] for section in ktp_sections)
    if semester_total is not None and total_hours != semester_total:
        errors.append(
            f"Сумма занятий {total_hours} ч не совпадает с семестром: "
            f"scope.semester_total={semester_total}"
        )

    lesson_ids = [lesson["id"] for section in sections for lesson in section["lessons"]]
    duplicates = sorted({item for item in lesson_ids if lesson_ids.count(item) > 1})
    if duplicates:
        errors.append(f"Повторяются ID занятий: {', '.join(duplicates)}")

    positions = {item: index for index, item in enumerate(lesson_ids)}
    known_outcomes = {item.get("code") for item in plan_outcomes}
    for section in sections:
        for lesson in section["lessons"]:
            for prerequisite in lesson["prerequisites"]:
                if prerequisite not in positions:
                    errors.append(f"{lesson['id']}: неизвестный пререквизит {prerequisite}")
                elif positions[prerequisite] >= positions[lesson["id"]]:
                    errors.append(f"{lesson['id']}: пререквизит {prerequisite} идёт позже")
            for code in lesson["outcomes"]:
                if code not in known_outcomes:
                    # Привязка занятий к ПК/ОК пока не обязательна: код может
                    # быть ещё не заведён в outcomes.yml. Это повод дописать
                    # реестр, а не блокировка сборки плана.
                    warnings.append(f"{lesson['id']}: результат {code} не найден в outcomes.yml")
            if not lesson["file"]:
                errors.append(f"{lesson['id']}: не указан file")
            elif not (root / lesson["file"]).exists():
                errors.append(f"{lesson['id']}: нет файла {lesson['file']}")

    for warning in warnings:
        print(f"WARNING: {warning}", file=sys.stderr)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1

    plan = {
        "schema": 1,
        "course": plan_course,
        "hours": plan_hours,
        "outcomes": plan_outcomes,
        "sections": sections,
    }

    text = (
        "# Сгенерировано скиллом build-course-plan; руками не править.\n"
        "# Источник: course.yaml, syllabus/ktp.yml, syllabus/outcomes.yml, заготовки занятий.\n"
        + yaml.safe_dump(plan, allow_unicode=True, sort_keys=False)
    )

    lessons_total = sum(len(section["lessons"]) for section in sections)
    planned = sum(
        1 for section in sections for lesson in section["lessons"] if lesson["planned"]
    )
    print(
        f"OK: {len(sections)} разделов, {lessons_total} занятий, "
        f"{plan_hours['total']} ч, заготовок {planned}"
    )

    plan_path = root / "plan.yml"
    if args.check:
        if not plan_path.exists():
            print("ERROR: plan.yml отсутствует — запустите без --check", file=sys.stderr)
            return 1
        if plan_path.read_text(encoding="utf-8") != text:
            print("ERROR: plan.yml устарел — запустите без --check", file=sys.stderr)
            return 1
        print("CHECK: plan.yml совпадает")
        return 0

    plan_path.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
