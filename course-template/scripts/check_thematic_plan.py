#!/usr/bin/env python3
"""Проверяет план курса (тематический план МДК).

    python3 scripts/check_thematic_plan.py
    python3 scripts/check_thematic_plan.py --root ../mdk0902

Ворота пропускают курс, где план ещё не собран, и проверяют схему,
арифметику часов, стек, источники и заглушки, когда файл плана есть.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
ERRORS: list[str] = []

COURSE_FIELDS = ("code", "title", "specialty", "module", "repo_slug")
TOPIC_KINDS = {"lecture", "practice", "lab", "selfwork"}
STACK_SOURCES = {"poop", "poop-modernized", "custom"}
PLACEHOLDERS = ("TODO", "TBD", "FIXME")


def error(message: str) -> None:
    ERRORS.append(message)


def load(rel: str) -> dict:
    path = ROOT / rel
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data or {}


def as_int(value: object) -> int | None:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def check_course(plan: dict, course: dict) -> None:
    plan_course = plan.get("course") or {}
    course_meta = course.get("course") or course
    for field in COURSE_FIELDS:
        expected = str(course_meta.get(field) or "")
        actual = str(plan_course.get(field) or "")
        if actual != expected:
            error(f"course.{field}: в плане «{actual}», в course.yaml «{expected}»")


def check_hours(plan: dict) -> None:
    hours = plan.get("hours") or {}
    total = as_int(hours.get("total"))
    theory = as_int(hours.get("theory"))
    practice = as_int(hours.get("practice"))
    selfstudy = as_int(hours.get("selfstudy"))
    if any(value is None for value in (total, theory, practice, selfstudy)):
        error("hours: total, theory, practice и selfstudy должны быть целыми")
        return
    if total != theory + practice + selfstudy:
        error(
            f"hours.total: {total} != theory {theory} + practice {practice} "
            f"+ selfstudy {selfstudy}"
        )
    sections = plan.get("sections") or []
    sections_total = sum(
        as_int((section.get("hours") or {}).get("total")) or 0 for section in sections
    )
    if sections_total != total:
        error(f"сумма разделов: {sections_total} != hours.total {total}")
    for index, section in enumerate(sections, 1):
        number = section.get("number", index)
        topics_total = sum(
            as_int(topic.get("hours")) or 0 for topic in (section.get("topics") or [])
        )
        section_total = as_int((section.get("hours") or {}).get("total"))
        if section_total is None:
            error(f"раздел {number}: hours.total должен быть целым")
        elif topics_total != section_total:
            error(
                f"раздел {number}: сумма тем {topics_total} "
                f"!= hours раздела {section_total}"
            )


def check_sections(plan: dict) -> None:
    numbers: set[object] = set()
    for index, section in enumerate(plan.get("sections") or [], 1):
        number = section.get("number", index)
        if number in numbers:
            error(f"раздел {number}: номер повторяется")
        numbers.add(number)
        for topic_index, topic in enumerate(section.get("topics") or [], 1):
            kind = topic.get("kind")
            if kind not in TOPIC_KINDS:
                error(
                    f"раздел {number}, тема {topic_index}: kind «{kind}» "
                    f"не из {', '.join(sorted(TOPIC_KINDS))}"
                )
            topic_hours = as_int(topic.get("hours"))
            if topic_hours is None or topic_hours <= 0:
                error(
                    f"раздел {number}, тема {topic_index}: "
                    "hours должно быть положительным целым"
                )


def check_stack(plan: dict, course: dict) -> None:
    stack = plan.get("stack") or {}
    source = stack.get("source")
    if source not in STACK_SOURCES:
        error(
            f"stack.source: «{source}» не из {', '.join(sorted(STACK_SOURCES))}"
        )
        return
    technologies = [
        str(value).strip()
        for value in (stack.get("technologies") or [])
        if str(value).strip()
    ]
    if source in {"poop-modernized", "custom"}:
        if not technologies:
            error("stack.technologies: для изменённого стека нужен список технологий")
        if not str(stack.get("rationale") or "").strip():
            error("stack.rationale: для изменённого стека нужно обоснование")
    course_meta = course.get("course") or course
    course_source = str(course_meta.get("stack_source") or "poop")
    course_stack = [
        str(value).strip()
        for value in (course_meta.get("stack") or [])
        if str(value).strip()
    ]
    expected_source = "poop" if source == "poop" else "custom"
    if course_source != expected_source:
        error(
            f"стек: stack.source «{source}», а course.yaml stack_source "
            f"«{course_source}» (ожидается «{expected_source}»)"
        )
    elif sorted(technologies) != sorted(course_stack):
        error(
            f"стек: технологии плана {technologies} "
            f"!= stack в course.yaml {course_stack}"
        )


def check_sources(plan: dict) -> None:
    for index, source in enumerate(plan.get("sources") or [], 1):
        name = source.get("id") or index
        if not str(source.get("provenance") or "").strip():
            error(f"источник {name}: provenance не заполнен")
        if source.get("checked") in (None, ""):
            error(f"источник {name}: checked не заполнен")
        if (
            "internet" in {source.get("kind"), source.get("provenance")}
            and not str(source.get("url") or "").strip()
        ):
            error(f"источник {name}: для интернет-источника нужен url")


def check_placeholders(plan_text: str, md_text: str | None) -> None:
    if md_text is None:
        error("thematic-plan.md: нет файла плана")
    else:
        headings = [
            line for line in md_text.splitlines() if re.match(r"^# \S", line)
        ]
        if len(headings) != 1:
            error(
                "thematic-plan.md: должен быть ровно один H1, "
                f"найдено {len(headings)}"
            )
    for token in PLACEHOLDERS:
        if token in plan_text or (md_text is not None and token in md_text):
            error(f"{token}: заглушка в плане")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default="", help="корень курса")
    args = parser.parse_args()
    if args.root:
        global ROOT
        ROOT = Path(args.root).resolve()

    plan_path = ROOT / "syllabus" / "thematic-plan.yml"
    if not plan_path.exists():
        print("SKIP: план курса не собран")
        return 0

    plan_text = plan_path.read_text(encoding="utf-8")
    md_path = ROOT / "syllabus" / "thematic-plan.md"
    md_text = md_path.read_text(encoding="utf-8") if md_path.exists() else None

    try:
        plan = yaml.safe_load(plan_text) or {}
    except yaml.YAMLError as exc:
        error(f"thematic-plan.yml: не разбирается YAML: {exc}")
        plan = {}
    if not isinstance(plan, dict):
        error("thematic-plan.yml: ожидается словарь")
        plan = {}

    if plan.get("schema") != 1:
        error(f"schema: ожидается 1, в плане {plan.get('schema')!r}")

    course = load("course.yaml")
    check_course(plan, course)
    check_hours(plan)
    check_sections(plan)
    check_stack(plan, course)
    check_sources(plan)
    check_placeholders(plan_text, md_text)

    for message in ERRORS:
        print(f"ERROR: {message}")
    if ERRORS:
        return 1
    print("OK: план курса валиден, ошибок нет")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
