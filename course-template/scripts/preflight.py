#!/usr/bin/env python3
"""Входной контроль перед рабочей программой (РП): чем мы располагаем и можно ли начинать РП.

Запуск из корня репозитория предмета:
    python3 scripts/preflight.py              # отчёт и вердикт
    python3 scripts/preflight.py --write      # плюс обновить docs/preflight.md

Локальная копия репозитория колледжа по умолчанию — соседний каталог
`college` (для шаблона — его родитель). Путь можно задать `--materials-repo`
или переменной `COLLEGE_REPO`.

Три источника, три пометки в `syllabus/normative.yml`:

- `provenance: repo`     — взято из репозитория колледжа (шаблоны, планы, акты);
- `provenance: user`     — дал преподаватель;
- `provenance: internet` — найдено агентом в интернете: URL и дата сверки
  обязательны, без них документ считается неподтверждённым.

Скрипт не ищет в интернете сам: он показывает, чего не хватает, а поиск и
сверку делает агент. Так у каждого требования остаётся след — откуда взято.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import sys
import zipfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "docs" / "preflight.md"
STALE_DAYS = 180


def default_materials_repo(root: Path) -> Path:
    """Локальная копия репозитория колледжа: env, соседний каталог или шаблон."""
    env = os.environ.get("COLLEGE_REPO")
    if env:
        return Path(env).expanduser().resolve()
    # Сам шаблон лежит внутри репозитория колледжа, поэтому его корень — parent.
    if root.name == "course-template":
        return root.parent
    return root.parent / "college"


MATERIALS_REPO = default_materials_repo(ROOT)

# Что нужно к РП. id — смысл, а не имя файла: подойдёт любой документ с ним.
NEEDED = [
    ("fgos", "ФГОС специальности", True, r"fgos|фгос"),
    ("poop", "Примерная образовательная программа (ПООП)", False,
     r"poop|пооп|примерн\w*\s+образовательн"),
    ("uchebny-plan", "Учебный план группы", True, r"uchebny-plan|учебн\w*\s+план"),
    ("profstandard", "Профессиональный стандарт", False, r"profstandard|профстандарт"),
    ("ktp-method", "Методические рекомендации по КТП", False, r"metodrekomendacii-ktp|ктп"),
    ("rp-template", "Шаблон РП", True, r"^templates/rp-"),
]


def load(rel: str) -> dict:
    path = ROOT / rel
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def course() -> dict:
    data = load("course.yaml")
    return data.get("course") or data


def documents() -> list[dict]:
    return load("syllabus/normative.yml").get("documents") or []


def haystack(doc: dict) -> str:
    return " ".join(str(doc.get(key, "")) for key in ("id", "title", "file")).lower()


def find(kind: str, pattern: str) -> dict | None:
    for doc in documents():
        declared = str(doc.get("kind", "")).strip().lower()
        if declared == kind:
            return doc
    if kind == "rp-template":
        for name in ("templates/rp-pm.docx", "templates/rp-ud.docx"):
            if (ROOT / name).exists():
                return {"file": name, "provenance": "repo", "title": "Шаблон РП колледжа"}
        return None
    regex = re.compile(pattern, re.I)
    for doc in documents():
        declared = str(doc.get("kind", "")).strip().lower()
        if declared and declared != kind:
            continue
        if regex.search(haystack(doc)):
            return doc
    return None


def readability(path: Path) -> tuple[bool, str]:
    if not path.exists():
        return False, "файла нет"
    size = path.stat().st_size
    if size == 0:
        return False, "файл пустой"
    suffix = path.suffix.lower()
    if suffix in {".txt", ".md"}:
        text = path.read_text(encoding="utf-8", errors="ignore")
        return (len(text.strip()) > 500, f"{len(text)} символов текста")
    if suffix == ".html":
        text = path.read_text(encoding="utf-8", errors="ignore")
        return (len(text) > 5000, f"{len(text)} символов HTML")
    if suffix in {".docx", ".xlsx"}:
        required = "word/document.xml" if suffix == ".docx" else "xl/workbook.xml"
        try:
            with zipfile.ZipFile(path) as archive:
                if required not in archive.namelist():
                    return False, f"{suffix[1:].upper()} без {required}"
                payload = archive.read(required)
        except (zipfile.BadZipFile, OSError) as exc:
            return False, f"не {suffix[1:].upper()}: {exc}"
        if not payload.strip():
            return False, f"{suffix[1:].upper()} с пустым {required}"
        return True, f"{suffix[1:].upper()}, {size // 1024} КБ"
    if suffix == ".pdf":
        try:
            with path.open("rb") as stream:
                head = stream.read(5)
        except OSError as exc:
            return False, f"не читается: {exc}"
        if head != b"%PDF-":
            return False, "не PDF: нет заголовка %PDF-"
        return True, f"PDF, {size // 1024} КБ"
    return True, f"{size // 1024} КБ" if size > 1024 else f"{size} байт"


def freshness(doc: dict) -> tuple[str, str]:
    raw = doc.get("checked") or doc.get("accessed") or ""
    if not raw:
        return "warn", "дата сверки не указана — неизвестно, актуален ли документ"
    try:
        checked = dt.date.fromisoformat(str(raw))
    except ValueError:
        return "warn", f"дата сверки «{raw}» не разбирается"
    age = (dt.date.today() - checked).days
    if age > STALE_DAYS:
        return "warn", f"сверялся {age} дней назад"
    return "ok", f"сверен {checked:%d.%m.%Y}"


def provenance(doc: dict) -> tuple[str, str]:
    mark = str(doc.get("provenance") or "").strip()
    if mark in {"repo", "user", "internet"}:
        if mark == "internet" and not str(doc.get("url") or "").strip():
            return "warn", "найден в интернете, но URL не записан"
        return "ok", mark
    return "warn", "источник не помечен: repo / user / internet"


def plan_candidates(limit: int = 5) -> list[str]:
    """Самые свежие учебные планы из репозитория колледжа."""
    base = MATERIALS_REPO / "Учебные планы"
    if not base.exists():
        return []
    plans = [p for p in base.rglob("*.docx")]
    plans.sort(key=lambda p: (p.stat().st_mtime, str(p)), reverse=True)
    return [str(p.relative_to(MATERIALS_REPO)) for p in plans[:limit]]


def in_materials_repo(pattern: str) -> str | None:
    """Ищет подходящий файл в локальной копии репозитория колледжа."""
    if not MATERIALS_REPO.exists():
        return None
    regex = re.compile(pattern, re.I)
    for path in MATERIALS_REPO.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in {".docx", ".pdf", ".md", ".xlsx"}:
            continue
        if regex.search(str(path.relative_to(MATERIALS_REPO))):
            if "course-template" in path.parts:
                continue
            return str(path.relative_to(MATERIALS_REPO))
    return None


def build() -> tuple[list[dict], list[str]]:
    rows: list[dict] = []
    blockers: list[str] = []
    for kind, title, required, pattern in NEEDED:
        doc = find(kind, pattern)
        if not doc:
            row = {"kind": title, "status": "missing", "where": "—", "note": "", "required": required}
            if kind == "uchebny-plan":
                plans = plan_candidates()
                if plans:
                    row["note"] = ("в репозитории колледжа есть планы — выбрать по "
                                   "специальности и году набора: " + "; ".join(plans))
                else:
                    row["note"] = "искать официальный источник и записать URL и дату сверки"
                rows.append(row)
                if required:
                    blockers.append(f"нет документа: {title}")
                continue
            hint = in_materials_repo(pattern)
            if hint:
                row["note"] = f"есть кандидат в репозитории колледжа: {hint}"
            elif required:
                row["note"] = "искать официальный источник и записать URL и дату сверки"
            rows.append(row)
            if required:
                blockers.append(f"нет документа: {title}")
            continue
        rel = str(doc.get("file") or "")
        if kind == "rp-template":
            rel = str(doc.get("file"))
        if not rel:
            rows.append({
                "kind": title,
                "status": "error",
                "where": "—",
                "note": "у документа нет file",
                "required": required,
            })
            blockers.append(f"у документа нет file: {title}")
            continue
        if not (ROOT / rel).is_file():
            rows.append({
                "kind": title,
                "status": "error",
                "where": rel,
                "note": "не читается: файла нет",
                "required": required,
            })
            blockers.append(f"документ не читается: {title} ({rel})")
            continue
        readable, detail = readability(ROOT / rel)
        if kind == "rp-template":
            days = (dt.date.today() - dt.date.fromtimestamp(
                (ROOT / rel).stat().st_mtime)).days
            fresh_status = "warn" if days > STALE_DAYS else "ok"
            fresh_note = f"файл обновлялся {days} дней назад"
        else:
            fresh_status, fresh_note = freshness(doc)
        prov_status, prov_note = provenance(doc)
        hard_source_error = False
        if kind != "rp-template" and required:
            if prov_status != "ok":
                blockers.append(
                    f"документ без подтверждённого источника: {title} ({prov_note})"
                )
                hard_source_error = True
            if not str(doc.get("checked") or "").strip():
                blockers.append(f"документ без даты сверки: {title}")
                hard_source_error = True
        status = "ok"
        notes = []
        if kind != "rp-template" and not rel.startswith("syllabus/normative/"):
            notes.append(f"путь «{rel}» указан не от корня syllabus/normative/")
        if not readable:
            status = "error"
            notes.append(f"не читается: {detail}")
            blockers.append(f"документ не читается: {title} ({rel})")
        else:
            notes.append(detail)
        if hard_source_error:
            status = "error"
        notes.append(fresh_note)
        notes.append(prov_note)
        if status == "ok" and (fresh_status == "warn" or prov_status == "warn"):
            status = "warn"
        rows.append({
            "kind": title,
            "status": status,
            "where": rel or "—",
            "note": "; ".join(notes),
            "required": required,
        })
    return rows, blockers


ICON = {"ok": "✅", "warn": "⚠️", "error": "❌", "missing": "⬜"}


def to_markdown(rows: list[dict], blockers: list[str]) -> str:
    meta = course()
    lines = [
        "# Входной контроль перед рабочей программой (РП)",
        "",
        f"**Курс:** {meta.get('code', '')} {meta.get('title', '')} · "
        f"{meta.get('specialty', '')}",
        f"**Дата проверки:** {dt.date.today():%d.%m.%Y}",
        "",
        "| Документ | Обязателен | Где лежит | Состояние |",
        "|---|---|---|---|",
    ]
    for row in rows:
        lines.append(
            f"| {row['kind']} | {'да' if row['required'] else 'желательно'} | "
            f"`{row['where']}` | {ICON[row['status']]} {row['note']} |"
        )
    lines += ["", "## Вердикт", ""]
    if blockers:
        lines.append("РП **не начинается**. Не хватает:")
        lines += [f"- {item}" for item in blockers]
        lines += ["", "Порядок действий: искать в репозитории колледжа (локальная "
                      "копия или GitHub) → официальный источник в интернете → "
                      "спросить преподавателя; после находки записать URL, дату "
                      "сверки и `provenance: internet`.", ""]
    else:
        lines += ["К РП можно приступать: обязательные документы на месте и читаются.", ""]
    return "\n".join(lines)


def main() -> int:
    global ROOT, MATERIALS_REPO, REPORT
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default="", help="корень репозитория курса")
    ap.add_argument("--materials-repo", default="",
                    help="локальная копия репозитория колледжа (по умолчанию — соседний college или COLLEGE_REPO)")
    ap.add_argument("--write", action="store_true", help="обновить docs/preflight.md")
    args = ap.parse_args()
    if args.root:
        ROOT = Path(args.root).resolve()
    MATERIALS_REPO = (
        Path(args.materials_repo).expanduser().resolve()
        if args.materials_repo else default_materials_repo(ROOT)
    )
    REPORT = ROOT / "docs" / "preflight.md"

    rows, blockers = build()
    for row in rows:
        print(f"{ICON[row['status']]} {row['kind']}: {row['where']} — {row['note']}")
    print()
    if blockers:
        print(f"PREFLIGHT: РП не начинается, не хватает {len(blockers)}: " + "; ".join(blockers))
    else:
        print("PREFLIGHT: к РП можно приступать — обязательные документы на месте")

    if args.write:
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text(to_markdown(rows, blockers), encoding="utf-8")
        print(f"Отчёт: {REPORT.relative_to(ROOT)}")
    return 1 if blockers else 0


if __name__ == "__main__":
    raise SystemExit(main())
