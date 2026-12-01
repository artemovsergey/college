#!/usr/bin/env python3
"""Замеры качества пайплайна: фиксированные кейсы, рубрика, сравнимые цифры.

Запуск из корня репозитория предмета:

    python3 scripts/eval.py list
    python3 scripts/eval.py show lecture-io
    python3 scripts/eval.py score --case lecture-io --artifact course/chapter-01/lecture-03.md \
        --report docs/lecture-03-review.md --config "deepseek-flash" --minutes 40
    python3 scripts/eval.py report

Зачем: без фиксированных кейсов «стало лучше» — не метрика. Кейс задаёт вход
(что просим), рубрику (по чему судим) и ворота (что запускаем). Оценки берутся
из отчёта проверки, а не вводятся заново: один стандарт, одна цифра.

Модель eval.py не запускает: он готовит постановку, собирает результат и
сравнивает конфигурации. Прогон делает агент командой из `show`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

ROOT = Path.cwd()
CASES = ROOT / "evals" / "cases"
RESULTS = ROOT / "evals" / "results.jsonl"
RUBRICS = ROOT / ".agents" / "skills" / "_shared" / "rubrics"

PRODUCER = {
    "lecture": ("lecturer-agent", "write-deep-lecture"),
    "practice": ("practitioner-agent", "write-guided-practice"),
    "selfwork": ("practitioner-agent", "write-guided-practice"),
    "presentation": ("presenter-agent", "build-presentation"),
    "rp-ktp": ("course-architect-agent", "create-rp"),
}
THRESHOLD_ROW = re.compile(r"^\|\s*`([a-z][a-z0-9_-]*)`\s*\|([^|]+)\|\s*(\d+|n/a)\s*\|", re.M)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def file_sha(path: Path) -> str:
    data = read(path).replace("\r\n", "\n")
    return "sha256:" + hashlib.sha256(data.encode("utf-8")).hexdigest()


def load_cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    if not CASES.is_dir():
        return cases
    broken: list[str] = []
    for path in sorted(CASES.glob("*/case.yml")):
        try:
            data = yaml.safe_load(read(path)) or {}
        except yaml.YAMLError as exc:  # noqa: BLE001
            print(f"ERROR: {path}: не парсится ({exc})")
            broken.append(path.parent.name)
            continue
        data.setdefault("id", path.parent.name)
        data["_path"] = path
        cases.append(data)
    if broken:
        raise SystemExit(f"ERROR: кейсов с ошибкой: {len(broken)} — {', '.join(broken)}")
    return cases


def get_case(case_id: str) -> dict[str, Any] | None:
    for case in load_cases():
        if case["id"] == case_id:
            return case
    return None


def rubric_thresholds(rubric_ref: str) -> dict[str, int]:
    """Пороги критериев из файла рубрики (`name@version`)."""
    name, _, version = rubric_ref.partition("@")
    path = RUBRICS / f"{name}.md"
    if not path.exists():
        return {}
    body = read(path)
    head = re.match(r"\A---\n(.*?)\n---\n", body, re.S)
    if head:
        data = yaml.safe_load(head.group(1)) or {}
        if version and str(data.get("version")) != version:
            print(
                f"WARNING: кейс просит {rubric_ref}, а в файле версия "
                f"{data.get('version')} — сравнение будет по новой рубрике"
            )
    thresholds: dict[str, int] = {}
    for code, _text, threshold in THRESHOLD_ROW.findall(body):
        thresholds[code] = 0 if threshold == "n/a" else int(threshold)
    return thresholds


def report_scores(path: Path) -> tuple[dict[str, int], str]:
    """Оценки и вердикт из отчёта проверки (frontmatter)."""
    if not path.exists():
        return {}, ""
    head = re.match(r"\A---\n(.*?)\n---\n", read(path), re.S)
    if not head:
        return {}, ""
    data = yaml.safe_load(head.group(1)) or {}
    scores = {str(k): int(v) for k, v in (data.get("scores") or {}).items() if v is not None}
    return scores, str(data.get("verdict", ""))


def cmd_list(_args: argparse.Namespace) -> int:
    cases = load_cases()
    if not cases:
        print("Кейсов нет: evals/cases/<id>/case.yml")
        return 0
    print(f"{'ID':22} {'ВИД':13} {'ЗАНЯТИЕ':9} РУБРИКА")
    for case in cases:
        print(
            f"{case['id']:22} {str(case.get('kind','')):13} "
            f"{str(case.get('lesson','—')):9} {case.get('rubric','—')}"
        )
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    case = get_case(args.case)
    if not case:
        print(f"ERROR: кейса «{args.case}» нет")
        return 2
    kind = str(case.get("kind", "lecture"))
    agent, skill = PRODUCER.get(kind, ("lecturer-agent", "write-deep-lecture"))
    print(f"Кейс: {case['id']} ({kind}, занятие {case.get('lesson', '—')})")
    print(f"Рубрика: {case.get('rubric')}")
    print(f"\nПостановка:\n{str(case.get('brief', '')).strip()}\n")
    print("Вход, который читает агент:")
    for item in case.get("inputs") or []:
        print(f"  - {item}")
    print(f"\nПрогон:\n  opencode run --agent {agent} \"занятие {case.get('lesson','')} по plan.yml\"")
    print(f"  (скилл: {skill})")
    print("\nВорота кейса:")
    for gate in case.get("gates") or []:
        print(f"  {gate.replace('{artifact}', '<файл материала>')}")
    print("\nОценка:\n  python3 scripts/eval.py score --case <id> --artifact <файл> "
          "--report <отчёт методиста> --config <имя конфигурации>")
    return 0


def run_gates(case: dict[str, Any], artifact: Path) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for gate in case.get("gates") or []:
        command = str(gate).replace("{artifact}", str(artifact))
        result = subprocess.run(command, shell=True, cwd=ROOT, text=True, capture_output=True)
        tail = (result.stdout + result.stderr).strip().splitlines()
        results.append(
            {
                "command": command,
                "code": result.returncode,
                "tail": tail[-1][:200] if tail else "",
            }
        )
    return results


def cmd_score(args: argparse.Namespace) -> int:
    case = get_case(args.case)
    if not case:
        print(f"ERROR: кейса «{args.case}» нет")
        return 2
    artifact = ROOT / args.artifact
    if not artifact.exists():
        print(f"ERROR: артефакт не найден: {args.artifact}")
        return 2

    thresholds = rubric_thresholds(str(case.get("rubric", "")))
    scores, verdict = report_scores(ROOT / args.report) if args.report else ({}, "")
    if not scores:
        print("ERROR: в отчёте нет оценок (scores) — оценивать нечего")
        return 2

    missing = sorted(set(thresholds) - set(scores))
    below = {
        code: value
        for code, value in scores.items()
        if code in thresholds and thresholds[code] and value < thresholds[code]
    }
    values = [v for v in scores.values() if v > 0]
    mean = round(sum(values) / len(values), 2) if values else 0.0
    gates = run_gates(case, artifact)

    record = {
        "at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "case": case["id"],
        "kind": case.get("kind"),
        "config": args.config,
        "artifact": args.artifact,
        "artifact_sha": file_sha(artifact),
        "rubric": case.get("rubric"),
        "scores": scores,
        "mean": mean,
        "below_threshold": below,
        "missing_criteria": missing,
        "verdict": verdict,
        "gates_ok": all(g["code"] == 0 for g in gates),
        "gates": gates,
        "minutes": args.minutes,
        "cost_usd": args.cost,
        "note": args.note or "",
    }
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    with RESULTS.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    print(f"Кейс {case['id']} / конфигурация «{args.config}»")
    print(f"Средний балл: {mean}; вердикт: {verdict or '—'}")
    print(f"Ворота: {'зелёные' if record['gates_ok'] else 'НЕ пройдены'}")
    if below:
        print("Ниже порога: " + ", ".join(f"{k}={v}" for k, v in below.items()))
    if missing:
        print("Без оценки: " + ", ".join(missing))
    print(f"Записано: {RESULTS.relative_to(ROOT)}")
    return 0


def read_results() -> list[dict[str, Any]]:
    if not RESULTS.exists():
        return []
    out: list[dict[str, Any]] = []
    for line in RESULTS.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def cmd_report(_args: argparse.Namespace) -> int:
    rows = read_results()
    if not rows:
        print("Замеров нет: сначала `python3 scripts/eval.py score ...`")
        return 0

    # Последний замер на пару (кейс, конфигурация) — сравнение по нему.
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        latest[(row.get("case", ""), row.get("config", ""))] = row

    print(f"{'КЕЙС':20} {'КОНФИГУРАЦИЯ':22} {'СРЕДН':>6} {'ВОРОТА':>7} "
          f"{'МИН':>5} {'$':>7}  ВЕРДИКТ")
    for (case, config), row in sorted(latest.items()):
        gates = "ok" if row.get("gates_ok") else "FAIL"
        print(
            f"{case:20} {config:22} {row.get('mean', 0):>6} {gates:>7} "
            f"{str(row.get('minutes') or '—'):>5} {row.get('cost_usd') or 0:>7.2f}  "
            f"{row.get('verdict') or '—'}"
        )

    by_case: dict[str, list[dict[str, Any]]] = {}
    for (case, _config), row in latest.items():
        by_case.setdefault(case, []).append(row)
    print("\nЛучшая конфигурация по кейсу (средний балл, затем ворота, затем цена):")
    for case, group in sorted(by_case.items()):
        best = sorted(
            group,
            key=lambda r: (not r.get("gates_ok"), -float(r.get("mean", 0)), float(r.get("cost_usd") or 0)),
        )[0]
        print(f"  {case}: {best.get('config')} — {best.get('mean')}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Замеры качества пайплайна курса")
    sub = parser.add_subparsers(dest="command", required=True)

    listing = sub.add_parser("list", help="список кейсов")
    listing.set_defaults(func=cmd_list)

    show = sub.add_parser("show", help="постановка и команды кейса")
    show.add_argument("case")
    show.set_defaults(func=cmd_show)

    score = sub.add_parser("score", help="оценить артефакт и записать замер")
    score.add_argument("--case", required=True)
    score.add_argument("--artifact", required=True)
    score.add_argument("--report", help="отчёт проверки с оценками по рубрике")
    score.add_argument("--config", required=True, help="имя конфигурации: модель или профиль")
    score.add_argument("--minutes", type=float)
    score.add_argument("--cost", type=float)
    score.add_argument("--note")
    score.set_defaults(func=cmd_score)

    report = sub.add_parser("report", help="сравнение конфигураций")
    report.set_defaults(func=cmd_report)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
