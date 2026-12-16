#!/usr/bin/env python3
"""Оркестратор пайплайна курса: проверка, статус, аудит и следующий шаг.

Запускается из корня репозитория предмета:

    python3 scripts/pipeline.py check     # арифметика плана и связность
    python3 scripts/pipeline.py status    # статус занятий
    python3 scripts/pipeline.py audit     # строгая проверка статусов (для CI)
    python3 scripts/pipeline.py next      # что делать дальше и какой командой
    python3 scripts/pipeline.py next --apply  # то же + прогон ворот этапа
    python3 scripts/pipeline.py run       # показать цикл, не запуская модель
    python3 scripts/pipeline.py run --yes # агент → ворота → отчёт → доработка
    python3 scripts/pipeline.py sha <файл>  # отпечаток для object_sha

Статус занятия считается по файлам, а не по ручным пометкам, и опирается на
машиночитаемый отчёт проверки (см. `docs/pipeline.md`, раздел «Отчёт проверки»):

    ---
    object: course/chapter-01/lecture-01.md
    object_id: 1-l1
    verdict: да | после исправлений | нет
    rubric: material-lecture@1
    object_sha: sha256:...
    reviewed_at: 2026-12-01
    reviewer: methodist-agent
    model: <модель из models.yml>
    rework: 0
    ---

Отчёт без `verdict`/`object_sha` не переводит материал в `reviewed`: статус
`unverified` честнее зелёного, полученного на слово.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import yaml

ROOT = Path.cwd()
ERRORS: list[str] = []
WARNINGS: list[str] = []

# Статусы в порядке жизненного цикла. `draft` — материал есть, проверки нет.
STATES = (
    "planned",
    "draft",
    "unverified",
    "rejected",
    "stale",
    "awaiting-student",
    "reviewed",
    "ready",
)
# Статусы, при которых материал нельзя считать готовым (для `audit`).
BLOCKING_STATES = ("unverified", "rejected", "stale", "awaiting-student")
PRACTICE_KINDS = ("practice", "selfwork", "lab")
OK_VERDICTS = ("да", "ok", "yes", "прошёл", "прошла")
# Проверяющий — независимая роль. Отчёт исполнителя («закрыл свои же находки»)
# не переводит материал в reviewed: это и есть то ложное зелёное, из-за которого
# ревью перестаёт что-либо значить.
TRUSTED_REVIEWER = re.compile(
    r"^(?:methodist(?:-agent)?|методист(?:-агент)?)$", re.I
)
REVIEW_FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)
APPROVALS_FILE = "docs/approvals.yml"
APPROVAL_OBJECTS = {
    "thematic-plan": "syllabus/thematic-plan.yml",
    "rp": "syllabus/rp.md",
    "ktp": "syllabus/ktp.md",
    "plan": "plan.yml",
}

# Этапы пайплайна: номер → название. Порядок важен для возврата назад.
STAGE_TITLES = {
    0: "репозиторий",
    1: "рабочая программа",
    2: "КТП",
    3: "план сборки",
    4: "материалы занятий",
    5: "УМК",
    6: "публикация",
}
STAGE_KEYS = {0: "repo", 1: "rp", 2: "ktp", 3: "plan", 4: "materials", 5: "umk", 6: "publish"}


def stage_no(stage: int | None) -> str:
    """Номер этапа для человека: этапы нумеруются с единицы."""
    return str(stage + 1) if isinstance(stage, int) else "?"
RETURN_KEYWORDS = {"repo", "thematic-plan", "rp", "ktp", "plan", "umk", "publish", "none"}
KIND_RUBRICS = {
    "lecture": "material-lecture@1",
    "practice": "material-practice@1",
    "selfwork": "material-practice@1",
    "selfstudy": "material-practice@1",
    "lab": "material-practice@1",
    "presentation": "material-presentation@1",
}
KIND_AGENTS = {
    "lecture": ("content-agent", "write-deep-lecture"),
    "practice": ("content-agent", "write-guided-practice"),
    "selfwork": ("content-agent", "write-guided-practice"),
    "selfstudy": ("content-agent", "write-guided-practice"),
    "lab": ("content-agent", "write-guided-practice"),
    "presentation": ("content-agent", "build-presentation"),
}
PRESENTATION_BUILDERS = (
    ("content-agent", "build-presentation-board"),
)
# Команда запуска агента. Меняется флагом --agent-cmd, чтобы тесты и
# другие оболочки не зависели от opencode.
AGENT_CMD = "opencode"
RUNS_LOG = "docs/pipeline-runs.jsonl"
RUN_STATE = "docs/pipeline-run.json"
BLOCKED_REPORT = "docs/pipeline-blocked.md"


@dataclass
class Target:
    """Следующий артефакт пайплайна и всё, что нужно для его проверки."""

    stage: int
    key: str
    title: str
    reason: str
    agent: str = ""
    skill: str = ""
    object: str = ""
    report_stem: str = ""
    report_key: str = ""
    rubric: str = ""
    kind: str = ""
    approval_key: str = ""
    awaiting_approval: bool = False
    gates: list[str] = field(default_factory=list)
    review: bool = False
    student: bool = False
    builders: list[tuple[str, str]] = field(default_factory=list)


def load(path: str) -> dict[str, Any]:
    p = ROOT / path
    if not p.exists():
        return {}
    try:
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        ERRORS.append(f"{path}: не парсится ({exc})")
        return {}
    return data or {}


def error(msg: str) -> None:
    ERRORS.append(msg)


def warn(msg: str) -> None:
    WARNINGS.append(msg)


def file_sha(path: Path) -> str:
    """Отпечаток содержания материала: по нему видно, что отчёт устарел."""
    data = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    return "sha256:" + hashlib.sha256(data.encode("utf-8")).hexdigest()


def read_frontmatter(path: Path) -> dict[str, Any]:
    """YAML-frontmatter отчёта проверки; пустой словарь, если его нет."""
    text = path.read_text(encoding="utf-8", errors="replace")
    match = REVIEW_FRONTMATTER.match(text)
    if not match:
        return {}
    try:
        data = yaml.safe_load(match.group(1))
    except Exception:  # noqa: BLE001
        return {"_broken": True}
    return data if isinstance(data, dict) else {"_broken": True}


def legacy_verdict(path: Path) -> str:
    """Вердикт из отчёта старого формата — чтобы миграция не была слепой."""
    text = path.read_text(encoding="utf-8", errors="replace")
    low = text.lower()
    if re.search(r"отдавать преподавателю:\s*нет\b", low):
        return "нет"
    if re.search(r"отдавать преподавателю:\s*после исправлений", low):
        return "после исправлений"
    if re.search(r"отдавать преподавателю:\s*да\b", low):
        return "да"
    if "вердикт «после исправлений»" in low or "вердикт: после исправлений" in low:
        return "после исправлений"
    return ""


def lesson_key(lesson: dict[str, Any]) -> tuple[str, int]:
    return str(lesson.get("id", "")), int(lesson.get("number", 0))


def collect_codes() -> set[str]:
    data = load("syllabus/outcomes.yml")
    return {str(x.get("code")) for x in data.get("outcomes", []) if x.get("code")}


def iter_lessons(plan: dict[str, Any]):
    for section in plan.get("sections") or []:
        for lesson in section.get("lessons") or []:
            yield section, lesson


# --------------------------------------------------------------------------
# Отчёты и статусы
# --------------------------------------------------------------------------


def report_dir(key: str) -> Path:
    """Каталог отчётов по id объекта: docs/reviews/<id>."""
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "-", key).strip("-")
    return ROOT / "docs" / "reviews" / safe


def report_sequence(path: Path) -> int:
    """Порядок отчёта: первичный review, затем recheck-N по номеру."""
    match = re.search(r"recheck-(\d+)", path.stem)
    return int(match.group(1)) if match else 0


def report_order(path: Path) -> tuple[int, str, str]:
    """Сортировка без mtime: номер перепроверки, дата проверки, имя."""
    head = read_frontmatter(path)
    reviewed_at = str(head.get("reviewed_at", "")) if head else ""
    return report_sequence(path), reviewed_at, path.name


def find_reports(stem: str, key: str = "") -> list[Path]:
    """Отчёты по материалу: сначала каталог по id, затем старый общий формат."""
    docs = ROOT / "docs"
    if not docs.is_dir():
        return []
    if key:
        folder = report_dir(key)
        if folder.is_dir():
            found = list(folder.glob("review*.md")) + list(folder.glob("recheck*.md"))
            if found:
                return sorted(set(found), key=report_order)
    found = [p for p in docs.glob(f"{stem}-review*.md")]
    found += [p for p in docs.glob(f"{stem}-recheck*.md")]
    return sorted(set(found), key=report_order)


def student_reports(lesson_id: str) -> list[Path]:
    """Прогоны студента строго по id: 1-p1 не должен цеплять 11-p1 или 1-p10."""
    docs = ROOT / "docs"
    if not docs.is_dir():
        return []
    pattern = re.compile(
        rf"^student-run-{re.escape(lesson_id)}(?:-[A-Za-z0-9_.-]+)?\.md$"
    )
    return sorted(p for p in docs.glob("student-run-*.md") if pattern.match(p.name))


def report_state(report: Path, material: Path) -> tuple[str, str]:
    """Статус по одному отчёту: (state, причина)."""
    head = read_frontmatter(report)
    if not head:
        verdict = legacy_verdict(report)
        if not verdict:
            return "unverified", f"{report.name}: нет машиночитаемого вердикта"
        return "unverified", (
            f"{report.name}: старый формат без object_sha — нужна перепроверка "
            f"(вердикт «{verdict}» не привязан к версии материала)"
        )
    if head.get("_broken"):
        return "unverified", f"{report.name}: frontmatter не парсится"

    return_to = str(head.get("return_to", "")).strip()
    tail = f"; возврат: {return_to}" if return_to and return_to != "none" else ""

    verdict = str(head.get("verdict", "")).strip().lower()
    if verdict == "после исправлений":
        return "unverified", (
            f"{report.name}: методист вернул на исправления — "
            "нужна правка и перепроверка"
        )
    if verdict and verdict not in OK_VERDICTS:
        return "rejected", f"{report.name}: вердикт «{head.get('verdict')}»{tail}"
    if not verdict:
        return "unverified", f"{report.name}: в отчёте нет verdict"

    reviewer = str(head.get("reviewer", "")).strip()
    if not reviewer:
        return "unverified", f"{report.name}: не указан проверяющий"
    if not TRUSTED_REVIEWER.search(reviewer):
        return "unverified", (
            f"{report.name}: проверял «{reviewer}», а не независимый методист — "
            f"нужна перепроверка методистом"
        )

    declared = str(head.get("object_sha", "")).strip()
    if not declared:
        return "unverified", f"{report.name}: нет object_sha — отчёт не привязан к версии"
    actual = file_sha(material)
    if declared != actual:
        return "stale", (
            f"{report.name}: материал изменился после проверки "
            f"({declared[:20]}… ≠ {actual[:20]}…) — нужна перепроверка"
        )
    return "reviewed", f"{report.name}: {head.get('verdict')}{tail}"


def recheck_count(stem: str, key: str = "") -> int:
    """Сколько раз материал возвращался на доработку: число отчётов минус один."""
    return max(0, len(find_reports(stem, key)) - 1)


def id_in_text(object_id: str, text: str) -> bool:
    """Точное вхождение id: 1-p1 не находится внутри 11-p1 или 1-p10."""
    if not object_id:
        return False
    return re.search(
        rf"(?<![\w-]){re.escape(object_id)}(?![\w-])", text
    ) is not None


def lesson_state(
    lid: str,
    file: str,
    kind: str,
    planned: bool,
    exists: bool,
    umk_text: str,
    report_key: str = "",
) -> tuple[str, str]:
    """Статус занятия: planned → draft → reviewed → ready (см. docs/pipeline.md)."""
    if planned or not exists or not file:
        return "planned", "материала нет"
    material = ROOT / file
    stem = Path(file).stem
    reports = find_reports(stem, report_key or lid)
    if not reports:
        return "draft", "нет отчёта проверки"

    state, reason = report_state(reports[-1], material)
    if state != "reviewed":
        return state, reason

    if kind in PRACTICE_KINDS:
        runs = student_reports(lid)
        if not runs:
            return "awaiting-student", "нет прогона методиста в режиме студента"
        run_head = read_frontmatter(runs[-1])
        run_verdict = str(run_head.get("verdict", "")).strip().lower()
        if not run_head:
            return "awaiting-student", (
                f"{runs[-1].name}: прогон без frontmatter — неясно, прошёл ли студент"
            )
        run_reviewer = str(run_head.get("reviewer", "")).strip()
        if not TRUSTED_REVIEWER.search(run_reviewer):
            return "awaiting-student", f"{runs[-1].name}: прогон не от методиста"
        if run_verdict not in OK_VERDICTS:
            return "awaiting-student", f"{runs[-1].name}: студент не прошёл практику"
        run_sha = str(run_head.get("object_sha", "")).strip()
        if not run_sha:
            return "awaiting-student", (
                f"{runs[-1].name}: нет object_sha — прогон не привязан к версии"
            )
        if run_sha != file_sha(material):
            return "awaiting-student", (
                f"{runs[-1].name}: практика изменилась после прогона студента"
            )

    if umk_text and id_in_text(lid, umk_text):
        return "ready", reason
    return "reviewed", reason


# --------------------------------------------------------------------------
# Команды
# --------------------------------------------------------------------------


def check() -> int:
    plan = load("plan.yml")
    course = load("course.yaml")
    ktp = load("syllabus/ktp.yml")

    sections = plan.get("sections") or []
    if not sections:
        print("SKIP: plan.yml без разделов — этап 4 не начат, проверять нечего")
        return 0

    plan_hours = plan.get("hours") or {}
    total = sum(
        int(lesson.get("hours", 0))
        for section in sections
        for lesson in section.get("lessons") or []
    )
    if int(plan_hours.get("total", -1)) != total:
        error(f"plan.yml: hours.total={plan_hours.get('total')} != сумма разделов {total}")

    course_hours = (course.get("hours") or {}).get("total")
    plan_mdk_total = plan_hours.get("mdk_total")
    if plan_mdk_total is None:
        warn("plan.yml: нет hours.mdk_total — пересоберите plan.yml; "
             "сверяю МДК с hours.total")
        plan_mdk_total = plan_hours.get("total")
    if course_hours is not None and plan_mdk_total is not None:
        if int(course_hours) != int(plan_mdk_total):
            error(
                f"course.yaml: hours.total={course_hours} != "
                f"plan.mdk_total={plan_mdk_total}"
            )

    known = collect_codes()
    ids: dict[str, int] = {}
    order: list[str] = []

    for section in sections:
        s_hours = 0
        for lesson in section.get("lessons") or []:
            lid = str(lesson.get("id", ""))
            if not lid:
                error(f"раздел {section.get('number')}: занятие без id")
                continue
            if lid in ids:
                error(f"plan.yml: повтор id {lid}")
            ids[lid] = len(order)
            order.append(lid)

            hours = int(lesson.get("hours", 0))
            s_hours += hours
            if hours <= 0:
                error(f"{lid}: hours={hours}")

            file = lesson.get("file")
            if not file:
                error(f"{lid}: нет file")
            elif not (ROOT / file).exists():
                error(f"{lid}: файл не найден: {file}")

            for code in lesson.get("outcomes") or []:
                if known and str(code) not in known:
                    error(f"{lid}: неизвестный outcome {code}")

            for pre in lesson.get("prerequisites") or []:
                if pre not in ids:
                    error(f"{lid}: пререквизит {pre} не существует или идёт позже")

        if "hours" in section and int(section.get("hours", 0)) != s_hours:
            error(f"раздел {section.get('number')}: hours={section.get('hours')} != {s_hours}")

    if ktp:
        ktp_sections = ktp.get("sections") or []
        ktp_scope = ktp.get("scope") or {}
        ktp_semester = ktp_scope.get("semester_total")
        if ktp_semester is None:
            error("ktp.yml: нет scope.semester_total — неясен объём семестра")
        elif int(ktp_semester) != total:
            error(f"ktp.yml: scope.semester_total={ktp_semester} != plan {total}")
        ktp_total = int((ktp.get("hours") or {}).get("total", -1))
        if ktp_total != total:
            error(f"ktp.yml: hours.total={ktp_total} != plan {total}")
        ktp_ids = {
            str(lesson.get("id"))
            for section in ktp_sections
            for lesson in section.get("lessons") or []
        }
        missing = sorted(set(ids) - ktp_ids)
        extra = sorted(ktp_ids - set(ids))
        if missing:
            error(f"ktp.yml: нет занятий из plan: {', '.join(missing)}")
        if extra:
            error(f"ktp.yml: лишние занятия: {', '.join(extra)}")
    else:
        warn("syllabus/ktp.yml не найден — сверка с КТП пропущена")

    for lid in order:
        lesson = next(
            (l for s in sections for l in (s.get("lessons") or []) if str(l.get("id")) == lid),
            {},
        )
        file = lesson.get("file")
        if file and (ROOT / file).exists():
            text = (ROOT / file).read_text(encoding="utf-8", errors="ignore")
            if "TODO" in text or "{{" in text:
                error(f"{lid}: в файле остались TODO/плейсхолдеры")

    print_report()
    return 1 if ERRORS else 0


def collect_status_rows(plan: dict[str, Any], include_file: bool = False) -> list[dict[str, Any]]:
    """Строки статуса занятий — общий источник для status и state."""
    umk = ROOT / "dist" / "umk" / "umk.md"
    umk_text = umk.read_text(encoding="utf-8", errors="ignore") if umk.exists() else ""
    rows: list[dict[str, Any]] = []
    for _section, lesson in iter_lessons(plan):
        lid = str(lesson.get("id", ""))
        file = str(lesson.get("file", "") or "")
        kind = str(lesson.get("kind", ""))
        exists = bool(file) and (ROOT / file).exists()
        planned = bool(lesson.get("planned", not exists))
        state, reason = lesson_state(lid, file, kind, planned, exists, umk_text)
        row: dict[str, Any] = {
            "id": lid,
            "state": state,
            "kind": kind,
            "title": lesson.get("title", ""),
            "rework": recheck_count(Path(file).stem, lid) if exists else 0,
            "reason": reason,
        }
        if include_file:
            row["file"] = file
        rows.append(row)
    return rows


def status(as_json: bool = False) -> int:
    plan = load("plan.yml")
    sections = plan.get("sections") or []
    if not sections:
        print("STATUS: plan.yml пуст — этап 4 не начат")
        return 0

    rows = collect_status_rows(plan)
    counts = {state: 0 for state in STATES}
    for row in rows:
        counts[row["state"]] += 1

    if as_json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0

    print("ID     STATUS           KIND       REWORK  TITLE")
    for row in rows:
        print(
            f"{row['id']:6} {row['state']:16} {row['kind']:10} "
            f"{row['rework']:>6}  {row['title']}"
        )
    print(
        "STATUS: "
        + ", ".join(f"{k}={v}" for k, v in counts.items() if v)
        + f"; всего={sum(counts.values())}"
    )
    print(f"УМК: {'собран, dist/umk/umk.md' if (ROOT / 'dist' / 'umk' / 'umk.md').exists() else 'не собран'}")
    problems = [r for r in rows if r["state"] in BLOCKING_STATES]
    if problems:
        print("ТРЕБУЕТ ВНИМАНИЯ:")
        for row in problems:
            print(f"  {row['id']}: {row['state']} — {row['reason']}")
    return 0


def audit(strict: bool = True) -> int:
    """Строгий статус: падает, если материал нельзя считать проверенным."""
    plan = load("plan.yml")
    sections = plan.get("sections") or []
    if not sections:
        print("SKIP: plan.yml пуст — аудит нечего проверять")
        return 0

    umk = ROOT / "dist" / "umk" / "umk.md"
    umk_text = umk.read_text(encoding="utf-8", errors="ignore") if umk.exists() else ""
    problems: list[str] = []
    for _section, lesson in iter_lessons(plan):
        lid = str(lesson.get("id", ""))
        file = str(lesson.get("file", "") or "")
        kind = str(lesson.get("kind", ""))
        exists = bool(file) and (ROOT / file).exists()
        planned = bool(lesson.get("planned", not exists))
        state, reason = lesson_state(lid, file, kind, planned, exists, umk_text)
        if state in BLOCKING_STATES:
            problems.append(f"{lid}: {state} — {reason}")

    for item in problems:
        print(f"ERROR: {item}")
    if problems:
        if strict:
            print(f"Аудит: проблем {len(problems)}")
            return 1
        print(
            f"Аудит (мягкий режим): проблем {len(problems)} — CI не блокируется, "
            f"пока материалы не перепроверены"
        )
        return 0
    print("Аудит: все написанные материалы проверены и привязаны к версии")
    return 0


def refresh_plan() -> tuple[bool, str]:
    """Пересобрать plan.yml из КТП и frontmatter перед очередным шагом run."""
    if not (ROOT / "syllabus" / "ktp.yml").exists():
        return True, ""
    if not (ROOT / "plan.yml").exists():
        return True, ""
    script = (
        Path(__file__).resolve().parent.parent
        / ".agents"
        / "skills"
        / "build-course-plan"
        / "scripts"
        / "build_plan.py"
    )
    if not script.exists():
        return True, ""
    result = subprocess.run(
        [sys.executable, str(script), "--root", str(ROOT)],
        cwd=ROOT,
        text=True,
        capture_output=True,
    )
    if result.returncode == 0:
        return True, ""
    errors = [
        line.removeprefix("ERROR: ").strip()
        for line in (result.stdout + result.stderr).splitlines()
        if line.startswith("ERROR: ")
    ]
    detail = "; ".join(errors[:3]) or "build_plan.py завершился с ошибкой"
    return False, f"plan.yml не пересобран: {detail}"


def plan_lessons() -> list[dict[str, Any]]:
    return [lesson for _section, lesson in iter_lessons(load("plan.yml"))]


def lesson_by_id(lid: str) -> dict[str, Any] | None:
    for lesson in plan_lessons():
        if str(lesson.get("id", "")) == lid:
            return lesson
    return None


def lesson_index(lid: str) -> int:
    for index, lesson in enumerate(plan_lessons()):
        if str(lesson.get("id", "")) == lid:
            return index
    return -1


def review_ready(object_rel: str, stem: str, key: str = "") -> tuple[bool, str]:
    """Проверенный методистом артефакт: отчёт есть и привязан к версии."""
    material = ROOT / object_rel
    if not material.exists():
        return False, f"нет файла {object_rel}"
    reports = find_reports(stem, key)
    if not reports:
        expected = next_report_path(stem, key)
        return False, f"нет отчёта методиста: {expected}"
    state, reason = report_state(reports[-1], material)
    return state == "reviewed", reason


def approval_ready(key: str) -> tuple[bool, str]:
    """Утверждение преподавателя привязано к текущей версии артефакта."""
    object_rel = APPROVAL_OBJECTS.get(key)
    if not object_rel:
        return False, f"неизвестный артефакт утверждения: {key}"
    material = ROOT / object_rel
    if not material.exists():
        return False, f"нет файла {object_rel}"
    path = ROOT / APPROVALS_FILE
    if not path.exists():
        return False, "нет утверждения преподавателя"
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception as exc:  # noqa: BLE001
        return False, f"{APPROVALS_FILE}: не парсится ({exc})"
    items = data.get("approvals") if isinstance(data, dict) else {}
    if not isinstance(items, dict):
        items = {}
    entry = items.get(key)
    if not isinstance(entry, dict):
        return False, f"нет утверждения преподавателя для {key}"
    by = str(entry.get("approved_by", "")).strip()
    at = str(entry.get("approved_at", "")).strip()
    declared = str(entry.get("object_sha", "")).strip()
    if not by or not at or not declared:
        return False, f"утверждение для {key} неполное"
    actual = file_sha(material)
    if declared != actual:
        return False, f"утверждение для {key} устарело — объект изменился"
    return True, f"{key} утверждён: {by} ({at})"


def approve_command(key: str, by: str) -> int:
    """Записать утверждение преподавателя для thematic-plan/rp/ktp/plan."""
    if key not in APPROVAL_OBJECTS:
        print(f"ERROR: утверждать можно только {', '.join(APPROVAL_OBJECTS)}")
        return 2
    by = by.strip()
    if not by:
        print("ERROR: укажите преподавателя: --by \"ФИО\"")
        return 2
    if key == "thematic-plan":
        ok, reason = thematic_plan_ready()
    else:
        stage = {"rp": 1, "ktp": 2, "plan": 3}[key]
        ok, reason = {1: stage1_ready, 2: stage2_ready, 3: stage3_ready}[stage]()
    if not ok:
        print(f"ERROR: {reason}")
        return 1
    if key == "rp" and thematic_plan_required() and not approval_ready("thematic-plan")[0]:
        print(
            "ERROR: сначала утвердите план курса: "
            "python3 scripts/pipeline.py approve thematic-plan --by \"ФИО\""
        )
        return 1
    object_rel = APPROVAL_OBJECTS[key]
    material = ROOT / object_rel
    path = ROOT / APPROVALS_FILE
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {APPROVALS_FILE}: не парсится ({exc})")
        return 1
    if not isinstance(data, dict):
        data = {}
    items = data.get("approvals")
    if not isinstance(items, dict):
        items = {}
    items[key] = {
        "approved_by": by,
        "approved_at": dt.date.today().isoformat(),
        "object_sha": file_sha(material),
    }
    data["schema"] = 1
    data["approvals"] = items
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    print(f"OK: {key} утверждён — {by}")
    return 0


def repo_ready() -> tuple[bool, str]:
    """Этап 1 закрыт ровно тогда, когда его ворота check_repo.py зелёные."""
    checker = Path(__file__).resolve().with_name("check_repo.py")
    if not checker.exists():
        return False, f"нет ворот {checker}"
    result = subprocess.run(
        [sys.executable, str(checker), "--root", str(ROOT)],
        cwd=ROOT,
        text=True,
        capture_output=True,
    )
    if result.returncode == 0:
        return True, ""
    errors = [
        line.removeprefix("ERROR: ").strip()
        for line in (result.stdout + result.stderr).splitlines()
        if line.startswith("ERROR: ")
    ]
    detail = "; ".join(errors[:3]) or "check_repo.py завершился с ошибкой"
    return False, detail


def thematic_plan_required() -> bool:
    return (
        (ROOT / "syllabus" / "thematic-plan.yml").exists()
        or not (ROOT / "syllabus" / "rp.md").exists()
    )


def thematic_plan_ready() -> tuple[bool, str]:
    plan = ROOT / APPROVAL_OBJECTS["thematic-plan"]
    md = ROOT / "syllabus" / "thematic-plan.md"
    if not plan.exists():
        return False, "план курса не собран: нет syllabus/thematic-plan.yml"
    if not md.exists():
        return False, "план курса не оформлен: нет syllabus/thematic-plan.md"
    return True, ""


def thematic_plan_target() -> Target:
    return Target(
        1,
        "thematic-plan",
        "План курса",
        "план курса не утверждён",
        agent="course-architect-agent",
        skill="draft-course-plan",
        object="syllabus/thematic-plan.md",
        report_stem="thematic-plan",
        report_key="thematic-plan",
        approval_key="thematic-plan",
        gates=["python3 scripts/check_thematic_plan.py"],
    )


def stage1_ready() -> tuple[bool, str]:
    for rel in ("syllabus/rp.md", "syllabus/rp.yml"):
        if not (ROOT / rel).exists():
            return False, f"нет {rel}"
    return review_ready("syllabus/rp.md", "rp", "rp")


def stage2_ready() -> tuple[bool, str]:
    for rel in ("syllabus/ktp.md", "syllabus/ktp.yml"):
        if not (ROOT / rel).exists():
            return False, f"нет {rel}"
    return review_ready("syllabus/ktp.md", "ktp", "ktp")


def stage3_ready() -> tuple[bool, str]:
    if not plan_lessons():
        return False, "plan.yml без разделов"
    return review_ready("plan.yml", "plan", "plan")


def stage5_ready() -> tuple[bool, str]:
    if not (ROOT / "dist" / "umk" / "umk.md").exists():
        return False, "УМК не собран"
    return review_ready("dist/umk/umk.md", "umk", "umk")


def stage6_ready() -> tuple[bool, str]:
    if not (ROOT / "dist" / "site" / "index.html").exists():
        return False, "сайт не собран"
    return True, ""


def target_for_stage(stage: int) -> Target:
    if stage == 0:
        ok, reason = repo_ready()
        return Target(
            0,
            "repo",
            "Репозиторий и нормативная база",
            reason or "нужно заполнить course.yaml и реестр нормативки",
            agent="course-architect-agent",
            skill="init-course-repository",
            object="course.yaml",
            gates=["python3 scripts/check_repo.py"],
        )
    if stage == 1:
        if (
            thematic_plan_required()
            and not approval_ready("rp")[0]
            and not approval_ready("thematic-plan")[0]
        ):
            return thematic_plan_target()
        ok, reason = stage1_ready()
        approved, approval_reason = (True, "")
        if ok:
            approved, approval_reason = approval_ready("rp")
            if not approved:
                reason = approval_reason
        return Target(
            1,
            "rp",
            "Рабочая программа",
            reason or "РП не проверена",
            agent="course-architect-agent",
            skill="create-rp",
            object="syllabus/rp.md",
            report_stem="rp",
            report_key="rp",
            rubric="rp-ktp@1",
            gates=["python3 scripts/preflight.py"],
            review=True,
            approval_key="rp",
            awaiting_approval=ok and not approved,
        )
    if stage == 2:
        ok, reason = stage2_ready()
        approved, approval_reason = (True, "")
        if ok:
            approved, approval_reason = approval_ready("ktp")
            if not approved:
                reason = approval_reason
        return Target(
            2,
            "ktp",
            "Календарно-тематический план",
            reason or "КТП не проверен",
            agent="course-architect-agent",
            skill="create-ktp",
            object="syllabus/ktp.md",
            report_stem="ktp",
            report_key="ktp",
            rubric="rp-ktp@1",
            gates=["python3 scripts/check_ktp.py"],
            review=True,
            approval_key="ktp",
            awaiting_approval=ok and not approved,
        )
    if stage == 3:
        ok, reason = stage3_ready()
        approved, approval_reason = (True, "")
        if ok:
            approved, approval_reason = approval_ready("plan")
            if not approved:
                reason = approval_reason
        return Target(
            3,
            "plan",
            "План сборки plan.yml",
            reason or "план не проверен",
            agent="course-architect-agent",
            skill="build-course-plan",
            object="plan.yml",
            report_stem="plan",
            report_key="plan",
            rubric="course-plan@1",
            gates=[
                "python3 .agents/skills/build-course-plan/scripts/build_plan.py --check",
                "python3 scripts/pipeline.py check",
            ],
            review=True,
            approval_key="plan",
            awaiting_approval=ok and not approved,
        )
    if stage == 4:
        target = material_target()
        if target is not None:
            return target
        return Target(
            4,
            "materials",
            "Материалы занятий",
            "нет незавершённых материалов",
        )
    if stage == 5:
        ok, reason = stage5_ready()
        return Target(
            5,
            "umk",
            "Учебно-методический комплекс",
            reason or "УМК не собран",
            agent="",
            skill="",
            object="dist/umk/umk.md",
            report_stem="umk",
            report_key="umk",
            rubric="umk-layout@1",
            gates=["python3 scripts/build_umk.py"],
            review=True,
        )
    if stage == 6:
        ok, reason = stage6_ready()
        return Target(
            6,
            "publish",
            "Публикация сайта и PDF",
            reason or "публикация не собрана",
            gates=[
                "python3 scripts/pipeline.py audit",
                "python3 scripts/build_site.py --no-pdf",
                "python3 scripts/check_links.py",
            ],
        )
    raise ValueError(f"неизвестный этап {stage}")


def presentation_built_ok(lid: str) -> bool:
    """Собрана ли доска Excalidraw — обязательный артефакт презентации.

    HTML/PDF больше не собираются: основной формат — PPTX, доска — отдельный
    материал. board.png и board.url опциональны и зависят от локального MCP.
    """
    base = ROOT / "presentations" / "built" / lid
    return (base / "board.excalidraw").exists()


def presentation_state(lid: str, rel: str) -> tuple[str, str]:
    path = ROOT / rel
    exists = path.exists()
    umk = ROOT / "dist" / "umk" / "umk.md"
    umk_text = umk.read_text(encoding="utf-8", errors="ignore") if umk.exists() else ""
    return lesson_state(
        lid, rel, "presentation", not exists, exists, umk_text,
        report_key=f"{lid}-presentation",
    )


def presentation_target_for_lesson(lesson: dict[str, Any]) -> Target | None:
    """Презентация к лекции: сценарий, HTML/PDF, доска и проверка методиста."""
    if str(lesson.get("kind", "")) != "lecture":
        return None
    rel = str(lesson.get("presentation", "") or "")
    if not rel:
        return None
    lid = str(lesson.get("id", ""))
    state, reason = presentation_state(lid, rel)
    if state in {"reviewed", "ready"} and presentation_built_ok(lid):
        return None
    agent, skill = KIND_AGENTS["presentation"]
    if state in {"reviewed", "ready"}:
        agent = ""
        skill = ""
    return Target(
        4,
        f"{lid}-presentation",
        f"{lid} — презентация",
        f"{state} — {reason}",
        agent=agent,
        skill=skill,
        object=rel,
        report_stem=Path(rel).stem,
        report_key=f"{lid}-presentation",
        rubric=KIND_RUBRICS["presentation"],
        kind="presentation",
        gates=[
            "python3 scripts/check_materials.py .",
        ],
        review=True,
        builders=list(PRESENTATION_BUILDERS),
    )


def target_for_lesson(lesson: dict[str, Any], state: str, reason: str) -> Target:
    lid = str(lesson.get("id", ""))
    kind = str(lesson.get("kind", ""))
    file = str(lesson.get("file", "") or "")
    agent, skill = KIND_AGENTS.get(kind, KIND_AGENTS["lecture"])
    rubric = KIND_RUBRICS.get(kind, KIND_RUBRICS["lecture"])
    gates = ["python3 scripts/check_materials.py ."]
    if kind in {"lecture", "practice", "selfwork", "lab"}:
        gates.append(f"python3 scripts/exec_examples.py . --only {file}")
    return Target(
        4,
        lid,
        f"{lid} ({kind}) — {lesson.get('title', '')}",
        f"{state} — {reason}",
        agent=agent,
        skill=skill,
        object=file,
        report_stem=Path(file).stem if file else "",
        report_key=lid,
        rubric=rubric,
        kind=kind,
        gates=gates,
        review=True,
        student=kind in PRACTICE_KINDS,
    )


def target_for_key(key: str) -> Target | None:
    if key == "thematic-plan":
        return thematic_plan_target()
    aliases = {
        "repo": 0,
        "rp": 1,
        "ktp": 2,
        "plan": 3,
        "umk": 5,
        "publish": 6,
    }
    if key in aliases:
        return target_for_stage(aliases[key])
    lesson = lesson_by_id(key)
    if lesson is None:
        return None
    file = str(lesson.get("file", "") or "")
    exists = bool(file) and (ROOT / file).exists()
    planned = bool(lesson.get("planned", not exists))
    umk = ROOT / "dist" / "umk" / "umk.md"
    umk_text = umk.read_text(encoding="utf-8", errors="ignore") if umk.exists() else ""
    state, reason = lesson_state(str(lesson.get("id", "")), file, str(lesson.get("kind", "")), planned, exists, umk_text)
    return target_for_lesson(lesson, state, reason)


def material_target(lesson_filter: str | None = None) -> Target | None:
    umk = ROOT / "dist" / "umk" / "umk.md"
    umk_text = umk.read_text(encoding="utf-8", errors="ignore") if umk.exists() else ""
    for lesson in plan_lessons():
        lid = str(lesson.get("id", ""))
        if lesson_filter and lid != lesson_filter:
            continue
        file = str(lesson.get("file", "") or "")
        exists = bool(file) and (ROOT / file).exists()
        planned = bool(lesson.get("planned", not exists))
        state, reason = lesson_state(lid, file, str(lesson.get("kind", "")), planned, exists, umk_text)
        if state in {"reviewed", "ready"}:
            presentation = presentation_target_for_lesson(lesson)
            if presentation is not None:
                return presentation
        if lesson_filter or state not in {"reviewed", "ready"}:
            return target_for_lesson(lesson, state, reason)
    return None


def locate_target(
    forced_key: str | None = None,
    stage_filter: int | None = None,
    lesson_filter: str | None = None,
) -> Target | None:
    """Найти первый незакрытый артефакт; forced_key — адресат возврата."""
    if forced_key and forced_key != "none":
        return target_for_key(forced_key)
    if lesson_filter:
        return target_for_key(lesson_filter)
    if stage_filter is not None:
        if stage_filter == 4:
            if not stage_done(3):
                return target_for_stage(3)
            return material_target()
        return target_for_stage(stage_filter)

    if not plan_lessons():
        if not repo_ready()[0]:
            return target_for_stage(0)
        if not stage1_ready()[0]:
            return target_for_stage(1)
        if not approval_ready("rp")[0]:
            return target_for_stage(1)
        if not stage2_ready()[0]:
            return target_for_stage(2)
        if not approval_ready("ktp")[0]:
            return target_for_stage(2)
        return target_for_stage(3)

    if not stage3_ready()[0]:
        return target_for_stage(3)
    if not approval_ready("plan")[0]:
        return target_for_stage(3)

    target = material_target()
    if target is not None:
        return target
    if not stage5_ready()[0]:
        return target_for_stage(5)
    if not stage6_ready()[0]:
        return target_for_stage(6)
    return None


def target_done(target: Target) -> tuple[bool, str]:
    if target.stage == 1 and target.key == "thematic-plan":
        return thematic_plan_ready()
    if target.stage == 0:
        return repo_ready()
    if target.stage == 3:
        return stage3_ready()
    if target.stage == 6:
        return stage6_ready()
    if target.stage == 1:
        return stage1_ready()
    if target.stage == 2:
        return stage2_ready()
    if target.stage == 5:
        return stage5_ready()
    if target.stage == 4:
        if target.kind == "presentation":
            lid = target.key.removesuffix("-presentation")
            state, reason = presentation_state(lid, target.object)
            built = presentation_built_ok(lid)
            if state in {"reviewed", "ready"} and built:
                return True, f"{state} — презентация собрана"
            if state in {"reviewed", "ready"}:
                return False, f"{state} — не хватает собранных форматов"
            return False, f"{state} — {reason}"
        lesson = lesson_by_id(target.key)
        if lesson is None:
            return False, "занятие исчезло из plan.yml"
        file = str(lesson.get("file", "") or "")
        exists = bool(file) and (ROOT / file).exists()
        planned = bool(lesson.get("planned", not exists))
        umk = ROOT / "dist" / "umk" / "umk.md"
        umk_text = umk.read_text(encoding="utf-8", errors="ignore") if umk.exists() else ""
        state, reason = lesson_state(target.key, file, target.kind, planned, exists, umk_text)
        return state in {"reviewed", "ready"}, f"{state} — {reason}"
    return False, "неизвестный этап"


def stage_done(stage: int) -> bool:
    """Закрыт ли этап по файлам курса — без учёта текущего прогона."""
    if stage == 0:
        return repo_ready()[0]
    if stage == 1:
        return stage1_ready()[0] and approval_ready("rp")[0]
    if stage == 2:
        return stage2_ready()[0] and approval_ready("ktp")[0]
    if stage == 3:
        return stage3_ready()[0] and approval_ready("plan")[0]
    if stage == 4:
        return bool(plan_lessons()) and stage_done(3) and material_target() is None
    if stage == 5:
        return stage5_ready()[0]
    if stage == 6:
        return stage6_ready()[0]
    return False


def course_payload() -> dict[str, str]:
    """Название курса из course.yaml; битый или пустой файл не роняет state."""
    data = load("course.yaml")
    info = data.get("course")
    if not isinstance(info, dict):
        info = data if isinstance(data, dict) else {}
    return {
        "slug": str(info.get("repo_slug") or info.get("slug") or ROOT.name),
        "code": str(info.get("code") or ""),
        "title": str(info.get("title") or ""),
        "group": str(info.get("group") or ""),
    }


def stage_artifact_paths(stage: int, target: Target | None) -> list[str]:
    static = {
        0: ["course.yaml", "AGENTS.md", "syllabus/normative.yml"],
        1: ["syllabus/rp.md", "syllabus/rp.yml"],
        2: ["ktp.md", "ktp.yml"],
        3: ["plan.yml"],
        5: ["dist/umk/umk.md"],
        6: ["dist/site/index.html"],
    }
    if stage == 4:
        return [target.object] if target is not None and target.object else []
    return list(static.get(stage, []))


def artifact_payloads(paths: list[str]) -> list[dict[str, Any]]:
    payloads: list[dict[str, Any]] = []
    for rel in paths:
        path = ROOT / rel
        exists = False
        sha: str | None = None
        updated: str | None = None
        try:
            if path.is_file():
                exists = True
                sha = file_sha(path)
                updated = dt.datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds")
        except OSError:
            exists, sha, updated = False, None, None
        payloads.append({"path": rel, "exists": exists, "sha": sha, "updated_at": updated})
    return payloads


def report_payload(path: Path | None) -> dict[str, Any] | None:
    if path is None or not path.exists():
        return None
    head = read_frontmatter(path)
    try:
        rel = str(path.relative_to(ROOT))
    except ValueError:
        rel = str(path)
    try:
        rework = int(head.get("rework") or 0)
    except (TypeError, ValueError):
        rework = 0
    return {
        "path": rel,
        "verdict": str(head.get("verdict") or ""),
        "reviewer": str(head.get("reviewer") or ""),
        "object_sha": str(head.get("object_sha") or ""),
        "rework": rework,
        "return_to": str(head.get("return_to") or ""),
    }


def latest_stage_report(stem: str, key: str = "") -> Path | None:
    reports = find_reports(stem, key)
    return reports[-1] if reports else None


def latest_lesson_report() -> Path | None:
    reports: list[Path] = []
    for _section, lesson in iter_lessons(load("plan.yml")):
        file = str(lesson.get("file", "") or "")
        lid = str(lesson.get("id", "") or "")
        if file:
            reports.extend(find_reports(Path(file).stem, lid))
    if not reports:
        return None
    return max(reports, key=report_order)


def stage_report_path(stage: int, target: Target | None) -> Path | None:
    if stage == 1:
        return latest_stage_report("rp", "rp")
    if stage == 2:
        return latest_stage_report("ktp", "ktp")
    if stage == 3:
        return latest_stage_report("plan", "plan")
    if stage == 4:
        if target is not None:
            return latest_report(target)
        return latest_lesson_report()
    if stage == 5:
        return latest_stage_report("umk", "umk")
    return None


def target_payload(target: Target | None, attempts: int = 0) -> dict[str, Any] | None:
    if target is None:
        return None
    rework = 0
    if target.stage == 4 and target.object:
        rework = recheck_count(Path(target.object).stem, target.report_key)
    return {
        "stage": target.stage,
        "number": target.stage + 1,
        "key": target.key,
        "title": target.title,
        "reason": target.reason,
        "agent": target.agent,
        "skill": target.skill,
        "object": target.object,
        "kind": target.kind,
        "rubric": target.rubric,
        "gates": list(target.gates),
        "review": target.review,
        "student": target.student,
        "return_to": report_return_to(target),
        "rework": rework,
        "attempts": attempts,
    }


def lessons_payload(plan: dict[str, Any]) -> list[dict[str, Any]]:
    return collect_status_rows(plan, include_file=True)


def lessons_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_state: dict[str, int] = {}
    for row in rows:
        state = str(row.get("state", ""))
        by_state[state] = by_state.get(state, 0) + 1
    return {
        "total": len(rows),
        "reviewed": sum(1 for row in rows if row.get("state") in {"reviewed", "ready"}),
        "blocking": sum(1 for row in rows if row.get("state") in BLOCKING_STATES),
        "by_state": by_state,
    }


def stage_status(
    stage: int,
    current: Target | None,
    run: dict[str, Any] | None = None,
    blocked: dict[str, Any] | None = None,
    failed: bool = False,
) -> str:
    if blocked and blocked.get("active") and blocked.get("stage") == stage:
        return "blocked"
    running = bool(run and run.get("active") and run.get("stage") == stage)
    done = stage_done(stage)
    if running:
        return "running"
    if done:
        return "done"
    if failed:
        return "failed"
    if current is not None and current.stage == stage:
        return "current"
    return "pending"


def stage_payloads(
    current: Target | None,
    rows: list[dict[str, Any]],
    run: dict[str, Any] | None = None,
    blocked: dict[str, Any] | None = None,
    failed_stages: set[int] | None = None,
) -> list[dict[str, Any]]:
    plan = load("plan.yml")
    failed_stages = failed_stages or set()
    stages: list[dict[str, Any]] = []
    for stage in range(7):
        target: Target | None = None
        if stage == 4 and current is not None and current.stage == 4:
            target = current
        elif stage != 4:
            try:
                target = target_for_stage(stage)
            except ValueError:
                target = None
        status = stage_status(stage, current, run, blocked, stage in failed_stages)
        reason = ""
        if status in {"current", "running", "failed"} and target is not None:
            reason = target.reason
        if status == "blocked" and blocked is not None:
            reason = str(blocked.get("reason") or reason)
        stages.append(
            {
                "stage": stage,
                "number": stage + 1,
                "key": STAGE_KEYS.get(stage, "materials" if stage == 4 else ""),
                "title": STAGE_TITLES[stage],
                "status": status,
                "reason": reason,
                "agent": target.agent if target is not None else "",
                "skill": target.skill if target is not None else "",
                "gates": [
                    {
                        "command": command,
                        "status": "unknown",
                        "code": None,
                        "at": None,
                        "duration_s": None,
                    }
                    for command in (target.gates if target is not None else [])
                ],
                "artifacts": artifact_payloads(stage_artifact_paths(stage, target)),
                "report": report_payload(stage_report_path(stage, target)),
                "lessons": lessons_payload(plan) if stage == 4 else None,
            }
        )
    return stages


def pid_alive(pid: int) -> bool | None:
    """Жив ли процесс. None — проверить не удалось."""
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            result = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                capture_output=True,
                text=True,
                timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        return str(pid) in result.stdout
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return None
    return True


def read_run_state() -> dict[str, Any] | None:
    path = ROOT / RUN_STATE
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    pid = data.get("pid")
    if not isinstance(pid, int):
        return None
    alive = pid_alive(pid)
    active = alive is True
    if alive is None:
        try:
            updated = dt.datetime.fromisoformat(str(data.get("updated_at", "")))
            active = (dt.datetime.now() - updated).total_seconds() <= 2 * 3600
        except (TypeError, ValueError):
            active = False
    return {**data, "active": active, "stale": not active}


def write_run_state(**fields: Any) -> None:
    path = ROOT / RUN_STATE
    path.parent.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now().isoformat(timespec="seconds")
    started = now
    if path.exists():
        try:
            previous = json.loads(path.read_text(encoding="utf-8"))
            if previous.get("pid") == os.getpid():
                started = str(previous.get("started_at") or now)
        except (OSError, ValueError):
            pass
    record = {
        "schema": 1,
        "pid": os.getpid(),
        "started_at": started,
        "updated_at": now,
        **fields,
    }
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)


def clear_run_state() -> None:
    path = ROOT / RUN_STATE
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def journal_tail(max_bytes: int = 262144) -> list[dict[str, Any]]:
    path = ROOT / RUNS_LOG
    if not path.exists():
        return []
    try:
        size = path.stat().st_size
        with path.open("rb") as stream:
            if size > max_bytes:
                stream.seek(-max_bytes, os.SEEK_END)
                chunk = stream.read()
                chunk = chunk.split(b"\n", 1)[-1]
            else:
                chunk = stream.read()
    except OSError:
        return []
    records: list[dict[str, Any]] = []
    for line in chunk.decode("utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict):
            records.append(record)
    return records


def build_history(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, int], dict[str, Any]] = {}
    for record in records:
        event = record.get("event")
        if event not in {"agent", "gate", "gates", "result"}:
            continue
        target = str(record.get("target") or "")
        try:
            attempt = int(record.get("attempt"))
        except (TypeError, ValueError):
            continue
        if not target:
            continue
        item = grouped.setdefault(
            (target, attempt),
            {
                "at": record.get("at", ""),
                "stage": record.get("stage"),
                "target": target,
                "attempt": attempt,
                "agents": [],
                "gates": [],
                "gates_ok": None,
                "result": None,
                "return_to": "",
            },
        )
        if record.get("stage") is not None:
            item["stage"] = record.get("stage")
        if event == "agent":
            item["agents"].append(
                {
                    "agent": record.get("agent", ""),
                    "code": record.get("code"),
                    "duration_s": record.get("duration_s"),
                    "at": record.get("at", ""),
                }
            )
        elif event == "gate":
            item["gates"].append(
                {
                    "command": record.get("command", ""),
                    "code": record.get("code"),
                    "duration_s": record.get("duration_s"),
                    "at": record.get("at", ""),
                }
            )
        elif event == "gates":
            item["gates_ok"] = bool(record.get("ok"))
        elif event == "result":
            item["result"] = {
                "ok": bool(record.get("ok")),
                "reason": record.get("reason", ""),
                "at": record.get("at", ""),
            }
            item["return_to"] = str(record.get("return_to") or "")
    attempts: list[dict[str, Any]] = []
    for item in grouped.values():
        agents = item["agents"]
        item["agent"] = agents[0]["agent"] if agents else ""
        item["agent_code"] = agents[0]["code"] if agents else None
        item["agent_duration_s"] = agents[0]["duration_s"] if agents else None
        if item["gates_ok"] is None and item["gates"]:
            item["gates_ok"] = all(gate.get("code") == 0 for gate in item["gates"])
        if not item["return_to"] and item["result"] is not None:
            item["return_to"] = str(item["result"].get("return_to") or "")
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "-", item["target"])
        rework_path = ROOT / "docs" / "rework" / f"{safe}-attempt-{item['attempt']}.md"
        item["rework"] = rework_path.relative_to(ROOT).as_posix() if rework_path.exists() else None
        attempts.append(item)
    attempts.sort(key=lambda item: str(item.get("at", "")))
    return attempts[-50:]


def read_blocked(records: list[dict[str, Any]]) -> dict[str, Any]:
    empty = {
        "active": False,
        "since": None,
        "stage": None,
        "key": None,
        "object": None,
        "attempts": 0,
        "reason": None,
        "return_to": None,
    }
    path = ROOT / BLOCKED_REPORT
    if not path.exists():
        return empty
    try:
        text = path.read_text(encoding="utf-8")
        section = re.split(r"(?m)^## ", text)[-1]
        lines = section.splitlines()
        heading = re.match(r"(.+?)\s+—\s+(.+)", lines[0]) if lines else None
        stage_match = re.search(r"(?m)^- Этап:\s*(\d+)", section)
        object_match = re.search(r"(?m)^- Артефакт:\s*`?([^`\n]+)`?", section)
        attempts_match = re.search(r"(?m)^- Попыток:\s*(\d+)", section)
        reason_match = re.search(r"(?m)^- Причина:\s*(.*)", section)
    except OSError:
        return empty
    if heading is None:
        return empty
    key = heading.group(2).strip()
    stage = int(stage_match.group(1)) if stage_match else None
    blocked_event = None
    for record in records:
        if record.get("target") == key and record.get("event") in {"blocked", "result"}:
            blocked_event = record
    active = bool(blocked_event and blocked_event.get("event") == "blocked")
    return {
        "active": active,
        "since": (
            str(blocked_event.get("at"))
            if blocked_event and blocked_event.get("event") == "blocked"
            else dt.datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds")
        ),
        "stage": stage,
        "key": key,
        "object": object_match.group(1).strip() if object_match else None,
        "attempts": int(attempts_match.group(1)) if attempts_match else 0,
        "reason": reason_match.group(1).strip() if reason_match else None,
        "return_to": (
            blocked_event.get("return_to")
            if blocked_event and blocked_event.get("event") == "blocked"
            else None
        ),
    }


def target_attempts(key: str, records: list[dict[str, Any]]) -> int:
    return sum(
        1
        for record in records
        if record.get("event") == "agent" and record.get("target") == key
    )


def stage_failed(stage: int, key: str, records: list[dict[str, Any]]) -> bool:
    relevant = [
        record
        for record in records
        if record.get("target") == key
        and record.get("event") in {"agent", "gate", "gates", "result"}
    ]
    for record in reversed(relevant):
        if record.get("event") == "result":
            return not bool(record.get("ok"))
        if record.get("event") in {"agent", "gate"} and record.get("code") not in {None, 0}:
            return True
    return False


def apply_gate_history(
    stages: list[dict[str, Any]],
    current: Target | None,
    records: list[dict[str, Any]],
) -> None:
    for stage in stages:
        number = stage["stage"]
        if number == 4 and current is not None and current.stage == 4:
            key = current.key
        else:
            key = STAGE_KEYS.get(number, "")
        last_gate: dict[str, dict[str, Any]] = {}
        for record in records:
            if record.get("event") == "gate" and record.get("target") == key:
                last_gate[str(record.get("command", ""))] = record
        for gate in stage["gates"]:
            record = last_gate.get(gate["command"])
            if record is None:
                continue
            gate["status"] = "passed" if record.get("code") == 0 else "failed"
            gate["code"] = record.get("code")
            gate["at"] = record.get("at")
            gate["duration_s"] = record.get("duration_s")


def state_snapshot() -> dict[str, Any]:
    """Машиночитаемое состояние пайплайна этапов 1–7."""
    plan = load("plan.yml")
    rows = collect_status_rows(plan)
    current = locate_target()
    records = journal_tail()
    run = read_run_state()
    blocked = read_blocked(records)
    attempts = target_attempts(current.key, records) if current is not None else 0
    failed_stages: set[int] = set()
    if (
        current is not None
        and stage_failed(current.stage, current.key, records)
        and not blocked.get("active")
    ):
        failed_stages.add(current.stage)
    stages = stage_payloads(current, rows, run, blocked, failed_stages)
    apply_gate_history(stages, current, records)
    return {
        "schema": 1,
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "root": str(ROOT),
        "course": course_payload(),
        "stages_total": 7,
        "stages_done": sum(1 for stage in stages if stage["status"] == "done"),
        "current": target_payload(current, attempts),
        "stages": stages,
        "lessons_summary": lessons_summary(rows),
        "run": run,
        "blocked": blocked,
        "history": {"attempts": build_history(records)},
    }


def state_command(as_json: bool = False) -> int:
    snapshot = state_snapshot()
    for message in ERRORS:
        print(f"ERROR: {message}", file=sys.stderr)
    if as_json:
        print(json.dumps(snapshot, ensure_ascii=False, indent=2))
        return 0
    current = snapshot["current"]
    if current is None:
        print("STATE: все этапы пройдены")
    else:
        print(f"STATE: этап {stage_no(current['stage'])} — {STAGE_TITLES[current['stage']]}")
    print(f"Пройдено: {snapshot['stages_done']} из {snapshot['stages_total']}")
    if current is not None:
        print(f"Текущий: {current['key']} — {current['title']}")
    run = snapshot["run"]
    if run and run.get("active"):
        print(
            f"Прогон: этап {stage_no(run.get('stage'))}, попытка {run.get('attempt')}, "
            f"фаза {run.get('phase')}"
        )
    elif run and run.get("stale"):
        print(f"Прогон: прерван (pid {run.get('pid')}, этап {stage_no(run.get('stage'))})")
    else:
        print("Прогон: нет")
    blocked = snapshot["blocked"]
    if blocked.get("active"):
        print(
            f"Блокировка: этап {stage_no(blocked.get('stage'))}, "
            f"{blocked.get('key')} — {blocked.get('reason')}"
        )
    else:
        print("Блокировка: нет")
    return 0


def latest_report(target: Target) -> Path | None:
    if not target.report_stem:
        return None
    reports = find_reports(target.report_stem, target.report_key)
    return reports[-1] if reports else None


def report_return_to(target: Target) -> str:
    report = latest_report(target)
    if report is None:
        return ""
    return str(read_frontmatter(report).get("return_to", "")).strip()


def target_rank(key: str) -> tuple[int, int] | None:
    if key == "thematic-plan":
        return 1, -2
    stage = {"repo": 0, "rp": 1, "ktp": 2, "plan": 3, "umk": 5, "publish": 6}.get(key)
    if stage is not None:
        return stage, -1
    index = lesson_index(key)
    return (4, index) if index >= 0 else None


def is_earlier(key: str, target: Target) -> bool:
    left, right = target_rank(key), target_rank(target.key)
    if left is None or right is None:
        return False
    return left < right


def print_target(target: Target) -> None:
    print(f"Следующий шаг: этап {stage_no(target.stage)} — {STAGE_TITLES[target.stage]}")
    print(f"Артефакт: {target.key} — {target.title}")
    if target.reason:
        print(f"Причина: {target.reason}")
    if target.agent:
        print(f"Агент: {target.agent}, скилл: {target.skill}")
    if target.builders:
        builders = list(dict.fromkeys(
            f"{agent} ({skill})" for agent, skill in target.builders))
        print("Сборщики: " + ", ".join(builders))
    if target.student:
        print("Дополнительно: методист проходит практику по тексту")
    if target.awaiting_approval:
        print("Ожидает: утверждение преподавателя")
        print(
            "  python3 scripts/pipeline.py approve "
            f"{target.approval_key} --by \"ФИО\""
        )
    if target.gates:
        print("Ворота этапа:")
        for gate in target.gates:
            print(f"  {gate}")
    print("Цикл до готовности: python3 scripts/pipeline.py run --yes")


def execute_gates(
    target: Target,
    timeout: int = 3600,
    on_gate: Callable[[int, int, str], None] | None = None,
    attempt: int | None = None,
) -> tuple[bool, str]:
    failed = False
    evidence = ""
    total = len(target.gates)
    for index, gate in enumerate(target.gates, start=1):
        if on_gate is not None:
            on_gate(index, total, gate)
        print(f"$ {gate}")
        started = time.monotonic()
        try:
            result = subprocess.run(
                shlex.split(gate),
                shell=False,
                cwd=ROOT,
                text=True,
                capture_output=True,
                timeout=timeout,
            )
            code = result.returncode
            output = (result.stdout + result.stderr).strip()
        except subprocess.TimeoutExpired:
            code = 124
            output = f"таймаут {timeout} с"
        except OSError as exc:
            code = 127
            output = f"не удалось запустить: {exc}"
        duration = round(time.monotonic() - started, 1)
        print(output[-3000:] if output else "(пусто)")
        journal(
            {
                "event": "gate",
                "target": target.key,
                "stage": target.stage,
                "attempt": attempt,
                "command": gate,
                "code": code,
                "duration_s": duration,
            }
        )
        evidence += f"\n$ {gate}\n{output}"
        if code != 0:
            failed = True
            print(f"  ВОРОТА НЕ ПРОЙДЕНЫ (код {code})")
            break
    return not failed, evidence


def run_agent(agent: str, prompt: str, timeout: int) -> tuple[int, str, float]:
    command = shlex.split(AGENT_CMD) + ["run", "--agent", agent, "--auto", prompt]
    print(f"$ {' '.join(shlex.quote(part) for part in command[:6])} …")
    started = time.monotonic()
    proc: subprocess.Popen[str] | None = None
    try:
        proc = subprocess.Popen(
            command,
            cwd=ROOT,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
        )
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
            code = proc.returncode
            output = (stdout + stderr).strip()
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except ProcessLookupError:
                pass
            stdout, stderr = proc.communicate()
            code = 124
            output = (
                f"таймаут {timeout} с; агент и его дочерние процессы остановлены"
            )
    except OSError as exc:
        code = 127
        output = f"не удалось запустить агента: {exc}"
    duration = round(time.monotonic() - started, 1)
    print(output[-4000:] if output else "(пусто)")
    return code, output, duration


def journal(record: dict[str, Any]) -> None:
    path = ROOT / RUNS_LOG
    path.parent.mkdir(parents=True, exist_ok=True)
    line = {
        "at": dt.datetime.now().isoformat(timespec="seconds"),
        **record,
    }
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(line, ensure_ascii=False) + "\n")


def next_report_path(stem: str, key: str = "") -> str:
    """Следующий отчёт: review.md, затем recheck-N без перезаписи пропусков."""
    if key:
        folder = report_dir(key)
        reports = (
            list(folder.glob("review*.md")) + list(folder.glob("recheck*.md"))
            if folder.is_dir() else []
        )
        if not reports:
            return str((folder / "review.md").relative_to(ROOT))
        number = max(report_sequence(path) for path in reports) + 1
        candidate = folder / f"recheck-{number}.md"
        while candidate.exists():
            number += 1
            candidate = folder / f"recheck-{number}.md"
        return str(candidate.relative_to(ROOT))

    reports = find_reports(stem)
    if not reports:
        return f"docs/{stem}-review.md"
    number = max(report_sequence(path) for path in reports) + 1
    candidate = ROOT / "docs" / f"{stem}-recheck-{number}.md"
    while candidate.exists():
        number += 1
        candidate = ROOT / "docs" / f"{stem}-recheck-{number}.md"
    return str(candidate.relative_to(ROOT))


def write_feedback(target: Target, attempt: int, reason: str, evidence: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "-", target.key)
    path = ROOT / "docs" / "rework" / f"{safe}-attempt-{attempt}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    report = latest_report(target)
    text = f"""# Доработка: {target.key}

- Этап: {stage_no(target.stage)} — {STAGE_TITLES[target.stage]}
- Артефакт: `{target.object}`
- Попытка: {attempt}
- Отчёт проверки: `{report.relative_to(ROOT) if report else "нет"}`

## Причина возврата

{reason}

## Что показали ворота и проверка

```text
{evidence[-4000:]}
```

## Что сделать

1. Прочитай причину и замечания выше.
2. Исправь артефакт `{target.object}` и связанные с ним файлы.
3. Не правь `plan.yml` руками: он собирается из `ktp.yml` и frontmatter.
4. После правки запусти `python3 scripts/pipeline.py next --apply`.
"""
    path.write_text(text, encoding="utf-8")
    print(f"Замечания записаны: {path.relative_to(ROOT)}")
    return path


def write_blocked(target: Target, attempts: int, reason: str) -> None:
    path = ROOT / BLOCKED_REPORT
    path.parent.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().isoformat(timespec="seconds")
    text = f"""
## {stamp} — {target.key}

- Этап: {target.stage} — {STAGE_TITLES[target.stage]}
- Артефакт: `{target.object}`
- Попыток: {attempts}
- Причина: {reason}

Нужно решение преподавателя: это сигнал о постановке или скилле, а не о модели.
"""
    with path.open("a", encoding="utf-8") as stream:
        stream.write(text)
    journal(
        {
            "event": "blocked",
            "target": target.key,
            "stage": target.stage,
            "attempts": attempts,
            "reason": reason,
            "return_to": report_return_to(target),
        }
    )
    print(f"Пайплайн остановлен. Отчёт: {path.relative_to(ROOT)}")


def agent_prompt(target: Target, attempt: int) -> str:
    feedback = ROOT / "docs" / "rework" / f"{re.sub(r'[^A-Za-z0-9_.-]+', '-', target.key)}-attempt-{attempt - 1}.md"
    lines = [
        f"Работай в корне репозитория `{ROOT}`.",
        f"Этап {stage_no(target.stage)} — {STAGE_TITLES[target.stage]}.",
        f"Артефакт: `{target.object}` ({target.title}).",
        f"Используй скилл `{target.skill}`.",
    ]
    if target.stage == 3:
        lines.append(
            "Проверь plan.yml и создай или обнови `docs/plan-notes.md` "
            "по рубрике `course-plan@1`. plan.yml руками не правь."
        )
    if target.stage == 4:
        lines.append(
            "Занятие задано в plan.yml. Соблюдай пререквизиты: "
            "практика опирается на лекцию, презентация — на лекцию."
        )
        if target.student:
            lines.append(
                "Не запускай методиста: пайплайн запустит его сам после ворот."
            )
    if feedback.exists():
        lines.append(
            f"Перед работой прочитай замечания: `{feedback.relative_to(ROOT)}`."
        )
    lines.append("Не запускай методиста и не подменяй его отчёт своим.")
    return "\n".join(lines)


def builder_prompt(target: Target, agent: str, skill: str) -> str:
    lid = target.key.removesuffix("-presentation")
    kind = "доску Excalidraw"
    return "\n".join(
        [
            f"Работай в корне репозитория `{ROOT}`.",
            f"Собери {kind} по презентации `{target.object}`.",
            f"Используй скилл `{skill}`.",
            f"Результат положи в `presentations/built/{lid}/`.",
            "Не меняй лекцию, presentation-файл и plan.yml.",
            "Не запускай методиста и не подменяй его отчёт своим.",
        ]
    )


def student_prompt(target: Target) -> str:
    return "\n".join(
        [
            f"Пройди практику `{target.object}` буквально по тексту, как студент.",
            "Работай в чистом каталоге, без лекции и эталона.",
            f"Не изменяй материалы курса: `{target.object}`, `course/**`, "
            "`solutions/**` и `plan.yml` только читай. Если шаг не проходит — "
            "это находка в отчёте, а не повод исправить текст.",
            f"После прогона проверь, что `python3 scripts/pipeline.py sha "
            f"{target.object}` совпадает с `object_sha` в отчёте.",
            f"Запиши отчёт в `docs/student-run-{target.key}.md`.",
            "Отчёт начинается с frontmatter:",
            "---",
            f"object: {target.object}",
            "verdict: да | нет",
            "reviewer: methodist-agent",
            f"object_sha: <вывод python3 scripts/pipeline.py sha {target.object}>",
            "reviewed_at: <дата>",
            "---",
            "Если шаг не проходит — verdict: нет и точное место, где застрял.",
        ]
    )


def methodist_prompt(target: Target, report_path: str) -> str:
    report = latest_report(target)
    previous = f"\nПредыдущий отчёт: `{report.relative_to(ROOT)}`." if report else ""
    return "\n".join(
        [
            f"Проверь объект `{target.object}` по рубрике `{target.rubric}`.",
            f"Запиши отчёт строго в `{report_path}`.{previous}",
            "Отчёт начинается с frontmatter:",
            "---",
            f"object: {target.object}",
            f"object_id: {target.key}",
            "verdict: да | после исправлений | нет",
            f"rubric: {target.rubric}",
            f"object_sha: <вывод python3 scripts/pipeline.py sha {target.object}>",
            "reviewed_at: <дата>",
            "reviewer: methodist-agent",
            "model: <модель>",
            f"rework: {max(0, len(find_reports(target.report_stem, target.report_key)) - 1)}",
            "return_to: <адрес возврата или none>",
            "---",
            "return_to выбирай по причине:",
            f"- `{target.key}` — если дефект в самом артефакте;",
            "- `rp`, `ktp`, `plan`, `umk` — если дефект в источнике выше;",
            "- id занятия — если нужна доработка конкретного занятия;",
            "- `none` — если возврат не нужен.",
            "Ничего, кроме отчёта, не меняй.",
        ]
    )


def run_pipeline(
    *,
    yes: bool,
    once: bool,
    dry_run: bool,
    max_attempts: int,
    max_steps: int,
    timeout: int,
    stage: int | None,
    lesson: str | None,
) -> int:
    if stage is not None and not 0 <= stage <= 6:
        print("--stage должен быть от 1 до 7")
        return 2

    target = locate_target(stage_filter=stage, lesson_filter=lesson)
    if target is None:
        if stage is not None:
            print(f"Этап {stage_no(stage)} — {STAGE_TITLES[stage]}: завершён")
        else:
            print("Пайплайн: все этапы пройдены, публикация собрана")
        return 0
    if dry_run or not yes:
        print_target(target)
        if target.agent:
            print(
                "Команда: python3 scripts/pipeline.py run --yes"
                + (f" --stage {stage_no(stage)}" if stage is not None else "")
                + (f" --lesson {lesson}" if lesson else "")
            )
        print("Запуск модели не выполнялся: добавь --yes.")
        return 0

    live = read_run_state()
    if live and live.get("active"):
        print(
            f"ERROR: уже идёт прогон (pid {live.get('pid')}, "
            f"этап {stage_no(live.get('stage'))}, фаза {live.get('phase')})"
        )
        return 2
    write_run_state(
        phase="start",
        stage=target.stage,
        key=target.key,
        attempt=0,
        max_attempts=max_attempts,
    )
    try:
        return _run_loop(
            once=once,
            max_attempts=max_attempts,
            max_steps=max_steps,
            timeout=timeout,
            stage=stage,
            lesson=lesson,
        )
    finally:
        clear_run_state()


def _run_loop(
    *,
    once: bool,
    max_attempts: int,
    max_steps: int,
    timeout: int,
    stage: int | None,
    lesson: str | None,
) -> int:
    attempts: dict[str, int] = {}
    forced = lesson or ""
    last_reason = ""
    steps = 0

    while steps < max_steps:
        ok, reason = refresh_plan()
        if not ok:
            print(f"ERROR: {reason}")
            return 1
        target = locate_target(
            forced_key=forced or None,
            stage_filter=stage,
            lesson_filter=lesson if not forced else None,
        )
        forced = ""
        if target is None:
            if stage is not None:
                print(f"Этап {stage} — {STAGE_TITLES[stage]}: завершён")
            else:
                print("Пайплайн: все этапы пройдены, публикация собрана")
            return 0

        if target.awaiting_approval:
            print_target(target)
            write_run_state(
                phase="waiting",
                stage=target.stage,
                key=target.key,
                attempt=0,
                max_attempts=max_attempts,
            )
            return 0

        key = target.key
        attempts[key] = attempts.get(key, 0) + 1
        attempt = attempts[key]
        if attempt > max_attempts:
            write_blocked(target, max_attempts, last_reason)
            return 1
        write_run_state(
            phase="start",
            stage=target.stage,
            key=key,
            attempt=attempt,
            max_attempts=max_attempts,
        )

        steps += 1
        print()
        print("=" * 70)
        print(f"Этап {stage_no(target.stage)}: {target.key} — {target.title}")
        print(f"Попытка {attempt}/{max_attempts}")
        print("=" * 70)

        if target.agent:
            prompt = agent_prompt(target, attempt)
            write_run_state(
                phase="agent",
                stage=target.stage,
                key=key,
                attempt=attempt,
                max_attempts=max_attempts,
                agent=target.agent,
                skill=target.skill,
            )
            code, output, duration = run_agent(target.agent, prompt, timeout)
            journal(
                {
                    "event": "agent",
                    "target": key,
                    "stage": target.stage,
                    "attempt": attempt,
                    "agent": target.agent,
                    "skill": target.skill,
                    "code": code,
                    "duration_s": duration,
                }
            )
            if code != 0:
                last_reason = f"агент {target.agent} завершился с кодом {code}"
                write_feedback(target, attempt, last_reason, output)
                if once:
                    return 1
                continue

        builder_failed = False
        for builder, builder_skill in target.builders:
            write_run_state(
                phase="agent",
                stage=target.stage,
                key=key,
                attempt=attempt,
                max_attempts=max_attempts,
                agent=builder,
                skill=builder_skill,
            )
            code, output, duration = run_agent(
                builder, builder_prompt(target, builder, builder_skill), timeout
            )
            journal(
                {
                    "event": "agent",
                    "target": key,
                    "stage": target.stage,
                    "attempt": attempt,
                    "agent": builder,
                    "skill": builder_skill,
                    "code": code,
                    "duration_s": duration,
                }
            )
            if code != 0:
                last_reason = f"сборщик {builder} завершился с кодом {code}"
                write_feedback(target, attempt, last_reason, output)
                builder_failed = True
                break
        if builder_failed:
            if once:
                return 1
            continue

        def on_gate(index: int, total: int, gate: str) -> None:
            write_run_state(
                phase="gates",
                stage=target.stage,
                key=key,
                attempt=attempt,
                max_attempts=max_attempts,
                agent=target.agent,
                skill=target.skill,
                gate=gate,
                gate_index=index,
                gates_total=total,
            )

        gates_ok, evidence = execute_gates(
            target, timeout, on_gate=on_gate, attempt=attempt
        )
        journal(
            {
                "event": "gates",
                "target": key,
                "stage": target.stage,
                "attempt": attempt,
                "ok": gates_ok,
            }
        )
        if not gates_ok:
            last_reason = "ворота этапа не пройдены"
            write_feedback(target, attempt, last_reason, evidence)
            if once:
                return 1
            continue

        if target.student:
            run_ok, reason = student_run_ok(target)
            if not run_ok:
                material = ROOT / target.object
                before_sha = file_sha(material)
                write_run_state(
                    phase="student",
                    stage=target.stage,
                    key=key,
                    attempt=attempt,
                    max_attempts=max_attempts,
                    agent="methodist-agent",
                )
                code, output, duration = run_agent("methodist-agent", student_prompt(target), timeout)
                journal(
                    {
                        "event": "agent",
                        "target": key,
                        "stage": target.stage,
                        "attempt": attempt,
                        "agent": "methodist-agent",
                        "skill": "",
                        "code": code,
                        "duration_s": duration,
                    }
                )
                evidence += f"\nmethodist-agent (student): {output[-3000:]}"
                after_sha = file_sha(material)
                if after_sha != before_sha:
                    last_reason = (
                        "методист изменил материал во время прогона — "
                        "прогон недействителен"
                    )
                    evidence += (
                        f"\nsha до прогона: {before_sha}"
                        f"\nsha после прогона: {after_sha}"
                    )
                    journal(
                        {
                            "event": "student-mutation",
                            "target": key,
                            "attempt": attempt,
                            "before": before_sha,
                            "after": after_sha,
                        }
                    )
                    feedback = write_feedback(target, attempt, last_reason, evidence)
                    print(f"НЕ ПРОЙДЕНО: {last_reason}")
                    print(f"Замечания: {feedback.relative_to(ROOT)}")
                    if once:
                        return 1
                    continue

        if target.review:
            report_path = next_report_path(target.report_stem, target.report_key)
            (ROOT / report_path).parent.mkdir(parents=True, exist_ok=True)
            material = ROOT / target.object if target.object else None
            before_sha = file_sha(material) if material and material.is_file() else ""
            write_run_state(
                phase="review",
                stage=target.stage,
                key=key,
                attempt=attempt,
                max_attempts=max_attempts,
                agent="methodist-agent",
            )
            code, output, duration = run_agent(
                "methodist-agent",
                methodist_prompt(target, report_path),
                timeout,
            )
            journal(
                {
                    "event": "agent",
                    "target": key,
                    "stage": target.stage,
                    "attempt": attempt,
                    "agent": "methodist-agent",
                    "skill": "",
                    "code": code,
                    "duration_s": duration,
                }
            )
            evidence += f"\nmethodist-agent: {output[-3000:]}"
            after_sha = file_sha(material) if material and material.is_file() else ""
            if before_sha and after_sha != before_sha:
                last_reason = "методист изменил материал во время проверки — отчёт недействителен"
                evidence += "\n[review-mutation] материал изменён методистом"
                journal(
                    {
                        "event": "review-mutation",
                        "target": key,
                        "stage": target.stage,
                        "attempt": attempt,
                        "before": before_sha,
                        "after": after_sha,
                    }
                )
                feedback = write_feedback(target, attempt, last_reason, evidence)
                print(f"НЕ ПРОЙДЕНО: {last_reason}")
                print(f"Замечания: {feedback.relative_to(ROOT)}")
                if once:
                    return 1
                continue

        done, reason = target_done(target)
        return_to = report_return_to(target)
        write_run_state(
            phase="result",
            stage=target.stage,
            key=key,
            attempt=attempt,
            max_attempts=max_attempts,
        )
        journal(
            {
                "event": "result",
                "target": key,
                "stage": target.stage,
                "attempt": attempt,
                "ok": done,
                "reason": reason,
                "return_to": return_to,
            }
        )
        if done:
            print(f"ЭТАП ПРОЙДЕН: {target.key} — {reason or 'готово'}")
            if target.stage == 0:
                write_run_state(
                    phase="waiting",
                    stage=target.stage,
                    key=key,
                    attempt=attempt,
                    max_attempts=max_attempts,
                )
                print(
                    f"Этап {stage_no(target.stage)} закрыт. По политике пайплайна его "
                    f"утверждает преподаватель; следующий запуск продолжит дальше."
                )
                return 0
            if target.stage in (1, 2, 3):
                approved, approval_reason = approval_ready(target.approval_key)
                if not approved:
                    write_run_state(
                        phase="waiting",
                        stage=target.stage,
                        key=key,
                        attempt=attempt,
                        max_attempts=max_attempts,
                    )
                    print(
                        f"Этап {stage_no(target.stage)} проверен методистом. "
                        f"Утверждает преподаватель: {approval_reason}."
                    )
                    print(
                        "  python3 scripts/pipeline.py approve "
                        f"{target.approval_key} --by \"ФИО\""
                    )
                    return 0
                print(f"Утверждение преподавателя: {approval_reason}")
            if once:
                return 0
            continue

        last_reason = reason
        feedback = write_feedback(target, attempt, reason, evidence)
        print(f"НЕ ПРОЙДЕНО: {reason}")
        print(f"Замечания: {feedback.relative_to(ROOT)}")
        if return_to and return_to != "none" and is_earlier(return_to, target):
            print(f"Возврат на предыдущий этап: {return_to}")
            forced = return_to
        elif return_to and return_to != "none":
            print(f"return_to={return_to} не раньше текущего — повторяю текущий артефакт")
        if once:
            return 1

    write_blocked(target, max_attempts, last_reason)
    return 1


def student_run_ok(target: Target) -> tuple[bool, str]:
    runs = student_reports(target.key)
    if not runs:
        return False, "нет прогона методиста в режиме студента"
    head = read_frontmatter(runs[-1])
    if not head:
        return False, f"{runs[-1].name}: нет frontmatter"
    verdict = str(head.get("verdict", "")).strip().lower()
    if verdict not in OK_VERDICTS:
        return False, f"{runs[-1].name}: студент не прошёл"
    reviewer = str(head.get("reviewer", "")).strip()
    if not TRUSTED_REVIEWER.search(reviewer):
        return False, f"{runs[-1].name}: прогон не от методиста"
    declared = str(head.get("object_sha", "")).strip()
    material = ROOT / target.object
    if not declared:
        return False, f"{runs[-1].name}: нет object_sha — прогон не привязан к версии"
    if not material.exists():
        return False, f"{target.object}: материала нет"
    if declared != file_sha(material):
        return False, f"{runs[-1].name}: практика изменилась после прогона"
    return True, ""


def next_step(run_gates: bool) -> int:
    """Следующий шаг пайплайна: этап, артефакт, агент и ворота."""
    target = locate_target()
    if target is None:
        print("Следующий шаг: все этапы пройдены, публикация собрана")
        return 0
    print_target(target)
    if not run_gates:
        return 0
    ok, _ = execute_gates(target)
    return 0 if ok else 1


def print_report() -> None:
    for w in WARNINGS:
        print(f"WARN: {w}")
    for e in ERRORS:
        print(f"ERROR: {e}")
    if not ERRORS:
        print(f"OK: проверка пройдена, предупреждений {len(WARNINGS)}")


def parse_cli(argv: list[str]) -> tuple[str | None, dict[str, Any], list[str]]:
    value_flags = {
        "--max-attempts",
        "--max-steps",
        "--timeout",
        "--agent-cmd",
        "--stage",
        "--lesson",
        "--by",
    }
    command: str | None = None
    opts: dict[str, Any] = {}
    positionals: list[str] = []
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg.startswith("--"):
            if "=" in arg:
                key, value = arg.split("=", 1)
                opts[key] = value
            elif arg in value_flags:
                if index + 1 >= len(argv):
                    raise ValueError(f"{arg} требует значение")
                opts[arg] = argv[index + 1]
                index += 1
            else:
                opts[arg] = True
        elif command is None:
            command = arg
        else:
            positionals.append(arg)
        index += 1
    return command, opts, positionals


def sha_command(path: str) -> int:
    material = ROOT / path
    if not material.exists():
        print(f"ERROR: нет файла {path}")
        return 1
    print(file_sha(material))
    return 0


def main() -> int:
    try:
        command, opts, positionals = parse_cli(sys.argv[1:])
    except ValueError as exc:
        print(f"ERROR: {exc}")
        return 2

    known = {
        "--apply",
        "--json",
        "--no-strict",
        "--yes",
        "--once",
        "--dry-run",
        "--max-attempts",
        "--max-steps",
        "--timeout",
        "--agent-cmd",
        "--stage",
        "--lesson",
        "--by",
        "--help",
    }
    unknown = set(opts) - known
    usage = (
        "usage: python3 scripts/pipeline.py "
        "check|status|audit|next|run|state|sha|approve [опции]\n"
        "  next [--apply]\n"
        "  status [--json]\n"
        "  audit [--no-strict]\n"
        "  state [--json]\n"
        "  sha <файл>\n"
        "  approve <thematic-plan|rp|ktp|plan> --by \"ФИО\"\n"
        "  run [--yes] [--once] [--dry-run] [--stage 1..7] [--lesson <id>]\n"
        "      [--max-attempts 3] [--max-steps 60] [--timeout 3600]\n"
        "      [--agent-cmd opencode]"
    )
    if opts.get("--help") or command in {None, "help"}:
        print(usage)
        return 0
    if unknown:
        print(f"ERROR: неизвестные опции: {', '.join(sorted(unknown))}")
        print(usage)
        return 2

    if command == "sha":
        if len(positionals) != 1:
            print(usage)
            return 2
        return sha_command(positionals[0])
    if command == "approve":
        if len(positionals) != 1 or "--by" not in opts:
            print(usage)
            return 2
        return approve_command(positionals[0], str(opts["--by"]))
    if positionals:
        print(f"ERROR: лишние аргументы: {' '.join(positionals)}")
        print(usage)
        return 2

    if command == "check":
        return check()
    if command == "status":
        return status(as_json="--json" in opts)
    if command == "state":
        return state_command(as_json="--json" in opts)
    if command == "audit":
        return audit(strict="--no-strict" not in opts)
    if command == "next":
        return next_step(run_gates="--apply" in opts)
    if command == "run":
        global AGENT_CMD
        AGENT_CMD = str(opts.get("--agent-cmd", AGENT_CMD))
        try:
            max_attempts = int(opts.get("--max-attempts", 3))
            max_steps = int(opts.get("--max-steps", 60))
            timeout = int(opts.get("--timeout", 3600))
            stage_input = int(opts["--stage"]) if "--stage" in opts else None
        except (TypeError, ValueError):
            print("ERROR: числовые опции должны быть целыми")
            return 2
        if stage_input is not None and not 1 <= stage_input <= 7:
            print("ERROR: --stage должен быть от 1 до 7")
            return 2
        stage = stage_input - 1 if stage_input is not None else None
        if max_attempts < 1 or max_steps < 1 or timeout < 1:
            print("ERROR: лимиты должны быть положительными")
            return 2
        return run_pipeline(
            yes="--yes" in opts,
            once="--once" in opts,
            dry_run="--dry-run" in opts,
            max_attempts=max_attempts,
            max_steps=max_steps,
            timeout=timeout,
            stage=stage,
            lesson=str(opts["--lesson"]) if "--lesson" in opts else None,
        )
    print(usage)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
