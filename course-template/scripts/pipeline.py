#!/usr/bin/env python3
"""Оркестратор пайплайна курса: проверка, статус, аудит и следующий шаг.

Запускается из корня репозитория предмета:

    python3 scripts/pipeline.py check     # арифметика плана и связность
    python3 scripts/pipeline.py status    # статус занятий
    python3 scripts/pipeline.py audit     # строгая проверка статусов (для CI)
    python3 scripts/pipeline.py next      # что делать дальше и какой командой
    python3 scripts/pipeline.py next --apply  # то же + прогон ворот этапа

Статус занятия считается по файлам, а не по ручным пометкам, и опирается на
машиночитаемый отчёт проверки (см. `docs/pipeline.md`, раздел «Отчёт проверки»):

    ---
    object: course/chapter-01/lecture-01.md
    verdict: да | после исправлений | нет
    rubric: material-lecture@1
    object_sha: sha256:...
    reviewed_at: 2026-12-01
    reviewer: methodist-agent
    model: opencode-go/kimi-k3.1-pro
    rework: 0
    ---

Отчёт без `verdict`/`object_sha` не переводит материал в `reviewed`: статус
`unverified` честнее зелёного, полученного на слово.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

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
OK_VERDICTS = ("да", "после исправлений", "ok", "yes")
# Проверяющий — независимая роль. Отчёт исполнителя («закрыл свои же находки»)
# не переводит материал в reviewed: это и есть то ложное зелёное, из-за которого
# ревью перестаёт что-либо значить.
TRUSTED_REVIEWER = re.compile(r"methodist|методист", re.I)
REVIEW_FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)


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


def find_reports(stem: str) -> list[Path]:
    """Отчёты по материалу: первичный, перепроверки и старые общие отчёты."""
    docs = ROOT / "docs"
    if not docs.is_dir():
        return []
    found = [p for p in docs.glob(f"{stem}-review*.md")]
    found += [p for p in docs.glob(f"{stem}-recheck*.md")]
    return sorted(set(found), key=lambda p: (p.stat().st_mtime, p.name))


def student_reports(lesson_id: str) -> list[Path]:
    docs = ROOT / "docs"
    if not docs.is_dir():
        return []
    return sorted(docs.glob(f"student-run-*{lesson_id}*.md"))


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

    verdict = str(head.get("verdict", "")).strip().lower()
    if verdict and verdict not in OK_VERDICTS:
        return "rejected", f"{report.name}: вердикт «{head.get('verdict')}»"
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
    return "reviewed", f"{report.name}: {head.get('verdict')}"


def recheck_count(stem: str) -> int:
    """Сколько раз материал возвращался на доработку: число отчётов минус один."""
    return max(0, len(find_reports(stem)) - 1)


def lesson_state(
    lid: str,
    file: str,
    kind: str,
    planned: bool,
    exists: bool,
    umk_text: str,
) -> tuple[str, str]:
    """Статус занятия: planned → draft → reviewed → ready (см. docs/pipeline.md)."""
    if planned or not exists or not file:
        return "planned", "материала нет"
    material = ROOT / file
    stem = Path(file).stem
    reports = find_reports(stem)
    if not reports:
        return "draft", "нет отчёта проверки"

    state, reason = report_state(reports[-1], material)
    if state != "reviewed":
        return state, reason

    if kind in PRACTICE_KINDS:
        runs = student_reports(lid)
        if not runs:
            return "awaiting-student", "нет прогона student-agent по практике"
        run_head = read_frontmatter(runs[-1])
        run_verdict = str(run_head.get("verdict", "")).strip().lower()
        if not run_head:
            return "awaiting-student", (
                f"{runs[-1].name}: прогон без frontmatter — неясно, прошёл ли студент"
            )
        if run_verdict not in OK_VERDICTS:
            return "awaiting-student", f"{runs[-1].name}: студент не прошёл практику"
        run_sha = str(run_head.get("object_sha", "")).strip()
        if run_sha and run_sha != file_sha(material):
            return "awaiting-student", (
                f"{runs[-1].name}: практика изменилась после прогона студента"
            )

    if umk_text and lid in umk_text:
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
        print("SKIP: plan.yml без разделов — этап 3 не начат, проверять нечего")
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
    if course_hours is not None and int(course_hours) != total:
        error(f"course.yaml: hours.total={course_hours} != plan {total}")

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


def status(as_json: bool = False) -> int:
    plan = load("plan.yml")
    sections = plan.get("sections") or []
    if not sections:
        print("STATUS: plan.yml пуст — этап 3 не начат")
        return 0

    umk = ROOT / "dist" / "umk" / "umk.md"
    umk_text = umk.read_text(encoding="utf-8", errors="ignore") if umk.exists() else ""
    counts = {state: 0 for state in STATES}
    rows: list[dict[str, Any]] = []
    for _section, lesson in iter_lessons(plan):
        lid = str(lesson.get("id", ""))
        file = str(lesson.get("file", "") or "")
        kind = str(lesson.get("kind", ""))
        exists = bool(file) and (ROOT / file).exists()
        planned = bool(lesson.get("planned", not exists))
        state, reason = lesson_state(lid, file, kind, planned, exists, umk_text)
        counts[state] += 1
        rows.append(
            {
                "id": lid,
                "state": state,
                "kind": kind,
                "title": lesson.get("title", ""),
                "rework": recheck_count(Path(file).stem) if exists else 0,
                "reason": reason,
            }
        )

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
    print(f"УМК: {'собран, dist/umk/umk.md' if umk_text else 'не собран'}")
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


def next_step(run_gates: bool) -> int:
    """Следующий шаг пайплайна: что делать и какой командой.

    Сам содержание не пишет и модель не запускает: координатор только находит
    шаг, прогоняет механические ворота и останавливается на них.
    """
    plan = load("plan.yml")
    sections = plan.get("sections") or []
    if not sections:
        print("Следующий шаг: этап 3 — собрать plan.yml")
        print("  агент: course-planner-agent, скилл: build-course-plan")
        print("  ворота: python3 .agents/skills/build-course-plan/scripts/build_plan.py --check")
        return 0

    umk = ROOT / "dist" / "umk" / "umk.md"
    umk_text = umk.read_text(encoding="utf-8", errors="ignore") if umk.exists() else ""
    target: dict[str, Any] | None = None
    for _section, lesson in iter_lessons(plan):
        lid = str(lesson.get("id", ""))
        file = str(lesson.get("file", "") or "")
        kind = str(lesson.get("kind", ""))
        exists = bool(file) and (ROOT / file).exists()
        planned = bool(lesson.get("planned", not exists))
        state, reason = lesson_state(lid, file, kind, planned, exists, umk_text)
        if state != "ready":
            target = {"lesson": lesson, "state": state, "reason": reason, "id": lid}
            break

    if target is None:
        print("Следующий шаг: все занятия в статусе ready — этап 6, публикация")
        print("  ворота: python3 scripts/build_site.py --no-pdf && python3 scripts/check_links.py")
        return 0

    lesson = target["lesson"]
    lid, kind = target["id"], str(lesson.get("kind", ""))
    file = str(lesson.get("file", "") or "")
    state = target["state"]
    print(f"Следующее занятие: {lid} ({kind}) — {lesson.get('title', '')}")
    print(f"Статус: {state} — {target['reason']}")

    skill = {
        "lecture": "write-deep-lecture",
        "practice": "write-guided-practice",
        "selfwork": "write-guided-practice",
        "presentation": "build-presentation",
    }.get(kind, "write-deep-lecture")
    agent = {
        "lecture": "lecturer-agent",
        "practice": "practitioner-agent",
        "selfwork": "practitioner-agent",
        "presentation": "presenter-agent",
    }.get(kind, "lecturer-agent")

    if state in {"planned", "draft"}:
        print(f"Действие: {agent} + скилл {skill}")
        print(f"  opencode run --agent {agent} \"занятие {lid} по plan.yml\"")
    elif state == "awaiting-student":
        print("Действие: student-agent проходит практику по тексту")
        print(f"  открыть {file} и пройти шаги буквально, отчёт — docs/student-run-{lid}.md")
    else:
        print("Действие: перепроверка методистом и новый отчёт")
        print("  агент: methodist-agent, отчёт с frontmatter (verdict, object_sha)")

    # Ворота принимают корень репозитория и сами находят материалы:
    # check_materials.py ждёт корень, exec_examples.py — корень плюс --only.
    gates = {
        "lecture": [
            "python3 scripts/check_materials.py .",
            f"python3 scripts/exec_examples.py . --only {file}",
        ],
    }.get(kind, ["python3 scripts/check_materials.py ."])
    print("Ворота этапа:")
    for gate in gates:
        print(f"  {gate}")

    if run_gates:
        print("Прогон ворот:")
        failed = False
        for gate in gates:
            print(f"$ {gate}")
            result = subprocess.run(gate, shell=True, cwd=ROOT, text=True, capture_output=True)
            output = (result.stdout + result.stderr).strip()
            print(output[-2000:] if output else "(пусто)")
            if result.returncode != 0:
                failed = True
                print(f"  ВОРОТА НЕ ПРОЙДЕНЫ (код {result.returncode})")
        return 1 if failed else 0
    return 0


def print_report() -> None:
    for w in WARNINGS:
        print(f"WARN: {w}")
    for e in ERRORS:
        print(f"ERROR: {e}")
    if not ERRORS:
        print(f"OK: проверка пройдена, предупреждений {len(WARNINGS)}")


def main() -> int:
    args = [a for a in sys.argv[1:]]
    flags = {a for a in args if a.startswith("--")}
    rest = [a for a in args if not a.startswith("--")]
    known_flags = {"--apply", "--json", "--no-strict"}
    unknown = flags - known_flags
    if unknown or len(rest) != 1 or rest[0] not in {"check", "status", "audit", "next"}:
        print(
            "usage: python3 scripts/pipeline.py check|status|audit|next "
            "[--json] [--apply] [--no-strict]"
        )
        return 2
    command = rest[0]
    if command == "check":
        return check()
    if command == "status":
        return status(as_json="--json" in flags)
    if command == "audit":
        return audit(strict="--no-strict" not in flags)
    return next_step(run_gates="--apply" in flags)


if __name__ == "__main__":
    raise SystemExit(main())
