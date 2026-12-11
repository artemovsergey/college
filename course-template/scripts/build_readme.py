#!/usr/bin/env python3
"""Собирает README курса из plan.yml и course.yaml.

README — входная точка для студента: тестирование, объём, разделы и прямые
ссылки на материалы. Он не заменяет план, а показывает только то, что уже
написано; заготовки остаются в плане, но не открываются как материал.

Запуск из корня репозитория предмета:
    python3 scripts/build_readme.py
    python3 scripts/build_readme.py --check   # только сверить, не писать
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from urllib.parse import urlencode

import yaml

ROOT = Path(__file__).resolve().parent.parent
KIND_LABELS = {
    "lecture": ("лекция", "лекции", "лекций"),
    "practice": ("практика", "практики", "практик"),
    "selfstudy": ("самостоятельная работа", "самостоятельные работы",
                  "самостоятельных работ"),
    "lab": ("лабораторная работа", "лабораторные работы", "лабораторных работ"),
}


def load(rel: str) -> dict:
    data = yaml.safe_load((ROOT / rel).read_text(encoding="utf-8")) or {}
    return data


def course_meta(data: dict) -> dict:
    meta = dict(data.get("course") or data)
    if "testing" in data:
        meta["testing"] = data["testing"]
    return meta


def plural(count: int, one: str, few: str, many: str) -> str:
    if count % 10 == 1 and count % 100 != 11:
        return one
    if 2 <= count % 10 <= 4 and not 12 <= count % 100 <= 14:
        return few
    return many


def testing_block(meta: dict) -> str:
    testing = meta.get("testing") or {}
    group = str(testing.get("group") or meta.get("group") or "")
    group_label = str(testing.get("label") or group)
    prep = str(testing.get("prep") or "")
    subject = str(testing.get("subject") or "")
    prd = str(testing.get("prd") or "")
    if not (group and prep and prd):
        return ""
    base = "http://prep.scc/cgi-bin/testm"
    common = {"prep": prep, "grp": group, "prd": prd}
    view = f"{base}/view.pl?{urlencode(common)}"
    journal = f"{base}/jrn.pl?{urlencode({**common, 'sp': subject})}"
    rating = f"{base}/jrn_reyting.pl?{urlencode({**common, 'sp': subject})}"
    return (
        "## Тестирование\n\n"
        f"- **{group_label}:** <a href=\"{view}\">тестирование</a> · "
        f"<a href=\"{journal}\">журнал</a> · "
        f"<a href=\"{rating}\">рейтинг</a>\n"
    )


def models_line() -> str:
    """Строка о моделях агентов из реестра, без хардкода в публичном README."""
    path = ROOT / ".opencode" / "agents" / "models.yml"
    if not path.exists():
        return ("- Модели агентов: [`.opencode/agents/models.yml`]"
                "(.opencode/agents/models.yml)")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    agents = data.get("agents") or {}
    parts = []
    for name, entry in agents.items():
        role = entry.get("role") or name
        primary = entry.get("primary")
        if primary:
            parts.append(f"{role} — `{primary}`")
    if not parts:
        return ("- Модели агентов: [`.opencode/agents/models.yml`]"
                "(.opencode/agents/models.yml)")
    return "- Модели агентов: " + "; ".join(parts)


def label_for(lesson: dict, counters: dict[str, int]) -> str:
    kind = str(lesson.get("kind") or "lecture")
    counters[kind] = counters.get(kind, 0) + 1
    one, _, _ = KIND_LABELS.get(kind, ("занятие", "занятия", "занятий"))
    return f"{one.capitalize()} {counters[kind]}"


def readme_text(plan: dict, meta: dict) -> str:
    title = f"{meta.get('code', '')} {meta.get('title', '')}".strip()
    lines = [f"# {title}", ""]
    block = testing_block(meta)
    if block:
        lines.extend(block.splitlines())
        lines.append("")

    counts: dict[str, int] = {}
    for section in plan.get("sections") or []:
        for lesson in section.get("lessons") or []:
            kind = str(lesson.get("kind") or "lecture")
            counts[kind] = counts.get(kind, 0) + 1

    lines.extend(["## Объём", ""])
    for kind in ("lecture", "practice", "selfstudy", "lab"):
        if not counts.get(kind):
            continue
        one, few, many = KIND_LABELS[kind]
        lines.append(f"- {counts[kind]} {plural(counts[kind], one, few, many)}")
    lines.append("")

    counters: dict[str, int] = {}
    presentations: list[dict[str, str]] = []
    for section in plan.get("sections") or []:
        number = section.get("number", "")
        section_title = section.get("title", "")
        lines.extend([f"## Раздел {number}. {section_title}", ""])
        for lesson in section.get("lessons") or []:
            label = label_for(lesson, counters)
            lesson_title = str(lesson.get("title") or "")
            file = str(lesson.get("file") or "")
            planned = bool(lesson.get("planned", True))
            path = ROOT / file
            if not planned and path.exists():
                lines.append(f"- [{label}. {lesson_title}]({file})")
            else:
                lines.append(f"- {label}. {lesson_title} — в подготовке")
            lid = str(lesson.get("id") or "")
            base = ROOT / "presentations" / "built" / lid
            slides = base / "index.html"
            pdf = base / "course.pdf"
            board = base / "board.excalidraw"
            preview = base / "board.png"
            share = base / "board.url"
            if slides.exists() or pdf.exists() or board.exists():
                presentations.append({
                    "label": label,
                    "id": lid,
                    "slides": "1" if slides.exists() else "",
                    "pdf": "1" if pdf.exists() else "",
                    "board": "1" if board.exists() else "",
                    "preview": "1" if preview.exists() else "",
                    "share": share.read_text(encoding="utf-8").strip()
                    if share.exists() else "",
                })
        lines.append("")

    if presentations:
        lines.extend(["## Презентации", ""])
        pages = str(meta.get("pages_base") or "").rstrip("/")
        for deck in presentations:
            label = deck["label"]
            lid = deck["id"]
            if deck["pdf"]:
                target = (f"{pages}/presentations/{lid}/course.pdf"
                          if pages else f"presentations/built/{lid}/course.pdf")
                lines.append(f"- [{label} (PDF)]({target})")
            if deck["share"]:
                lines.append(f"- [{label} (доска Excalidraw)]({deck['share']})")
            elif deck["board"]:
                target = (f"{pages}/presentations/{lid}/board.excalidraw"
                          if pages else f"presentations/built/{lid}/board.excalidraw")
                lines.append(f"- [{label} (доска Excalidraw)]({target})")
            if deck["preview"]:
                target = (f"{pages}/presentations/{lid}/board.png"
                          if pages else f"presentations/built/{lid}/board.png")
                lines.append(f"- [{label} (общий предпросмотр доски, PNG 1600 px)]({target})")
        lines.extend([
            "",
            "Доска Excalidraw — основной формат презентации.",
        ])
        lines.append("")

    lines.extend([
        "## Дополнительно",
        "",
        "- [Рабочая программа](syllabus/rp.md)",
        "- [Календарно-тематический план](syllabus/ktp.md)",
        "- [Как устроен курс и пайплайн](docs/pipeline.md)",
        models_line(),
        "",
    ])
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="не писать, только сверить")
    args = ap.parse_args()

    plan = load("plan.yml")
    meta = course_meta(load("course.yaml"))
    if not plan.get("sections"):
        print("ERROR: plan.yml пуст", file=sys.stderr)
        return 1

    text = readme_text(plan, meta)
    path = ROOT / "README.md"
    if args.check:
        current = path.read_text(encoding="utf-8") if path.exists() else ""
        if current != text:
            print("ERROR: README.md расходится с plan.yml; запустите "
                  "python3 scripts/build_readme.py", file=sys.stderr)
            return 1
        print("README.md совпадает с планом")
        return 0

    path.write_text(text, encoding="utf-8")
    print(f"README.md: {len(text.splitlines())} строк")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
