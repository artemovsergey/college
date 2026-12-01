#!/usr/bin/env python3
"""Учёт стоимости и времени: сколько стоит одно готовое занятие.

Запуск из корня репозитория предмета:

    python3 scripts/cost.py collect            # собрать расход из базы opencode
    python3 scripts/cost.py add --lesson 1-l1 --agent lecturer-agent \
        --model deepseek/deepseek-flash --tokens-in 120000 --tokens-out 18000
    python3 scripts/cost.py report             # сводка: по занятиям и по ролям

Журнал — `docs/costs.csv`, дописывается и не переписывается: это след, а не
отчёт «на память». Стоимость в долларах: если провайдер её не отдаёт, считаем
по `docs/prices.yml` (цена за 1M токенов, поле `prices.<model>.in/out`).

Зачем: решения «какая модель на какой этап» и «где горят деньги» принимаются по
цифрам. Ожидаемо дороже всех не генерация, а переделки — их число берётся из
отчётов проверки (`scripts/pipeline.py status`).
"""

from __future__ import annotations

import argparse
import csv
import os
import sqlite3
import sys
from datetime import datetime, date
from pathlib import Path
from typing import Any

import yaml

ROOT = Path.cwd()
LEDGER = ROOT / "docs" / "costs.csv"
PRICES = ROOT / "docs" / "prices.yml"
DEFAULT_DB = Path(os.path.expanduser("~/.local/share/opencode/opencode.db"))
FIELDS = [
    "date",
    "lesson",
    "agent",
    "model",
    "tokens_in",
    "tokens_out",
    "cost_usd",
    "minutes_human",
    "source",
    "note",
]


def load_prices() -> dict[str, Any]:
    if not PRICES.exists():
        return {}
    return (yaml.safe_load(PRICES.read_text(encoding="utf-8")) or {}).get("prices", {})


def price_for(model: str, tokens_in: int, tokens_out: int) -> float:
    """Стоимость по прайсу репозитория; 0.0, если модели в прайсе нет."""
    prices = load_prices()
    row = prices.get(model) or {}
    if not row:
        return 0.0
    return round(
        tokens_in / 1_000_000 * float(row.get("in", 0))
        + tokens_out / 1_000_000 * float(row.get("out", 0)),
        4,
    )


def append(rows: list[dict[str, Any]]) -> int:
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    fresh = not LEDGER.exists()
    with LEDGER.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        if fresh:
            writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in FIELDS})
    return len(rows)


def read_ledger() -> list[dict[str, Any]]:
    if not LEDGER.exists():
        return []
    with LEDGER.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def cmd_collect(args: argparse.Namespace) -> int:
    db = Path(args.db).expanduser() if args.db else DEFAULT_DB
    if not db.exists():
        print(f"Нет базы opencode: {db}")
        print("Соберите руками: python3 scripts/cost.py add --lesson ... --agent ...")
        return 0
    since = args.since or "1970-01-01"
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        rows = con.execute(
            "select directory, agent, model, cost, tokens_input, tokens_output, "
            "tokens_cache_read, tokens_cache_write, time_created, title "
            "from session where time_created >= ? order by time_created",
            (since,),
        ).fetchall()
    except sqlite3.Error as exc:  # noqa: BLE001
        print(f"ERROR: база не читается: {exc}")
        return 1

    here = str(ROOT.resolve())
    picked: list[dict[str, Any]] = []
    for directory, agent, model, cost, tin, tout, tcr, tcw, created, title in rows:
        if directory and here not in str(directory) and str(directory) not in here:
            continue
        tokens_in = int(tin or 0) + int(tcr or 0) + int(tcw or 0)
        tokens_out = int(tout or 0)
        money = float(cost or 0) or price_for(str(model or ""), tokens_in, tokens_out)
        picked.append(
            {
                "date": date.fromtimestamp(int(created or 0) / 1000).isoformat(),
                "lesson": guess_lesson(title or ""),
                "agent": agent or "",
                "model": model or "",
                "tokens_in": tokens_in,
                "tokens_out": tokens_out,
                "cost_usd": round(money, 4),
                "minutes_human": "",
                "source": "opencode.db",
                "note": (title or "")[:80],
            }
        )

    if not picked:
        print("В базе нет сессий по этому репозиторию — нечего собирать.")
        print("Запишите вручную: python3 scripts/cost.py add --lesson ... --agent ...")
        return 0
    print(f"Добавлено записей: {append(picked)}")
    return 0


def guess_lesson(title: str) -> str:
    """Идентификатор занятия из заголовка сессии, если он там есть."""
    import re

    match = re.search(r"\b([0-9]+-[a-z][0-9]+)\b", title)
    return match.group(1) if match else ""


def cmd_add(args: argparse.Namespace) -> int:
    tokens_in, tokens_out = int(args.tokens_in or 0), int(args.tokens_out or 0)
    money = args.cost
    if money is None:
        money = price_for(args.model or "", tokens_in, tokens_out)
    row = {
        "date": args.date or date.today().isoformat(),
        "lesson": args.lesson or "",
        "agent": args.agent or "",
        "model": args.model or "",
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "cost_usd": round(float(money), 4),
        "minutes_human": args.minutes if args.minutes is not None else "",
        "source": "manual",
        "note": args.note or "",
    }
    append([row])
    print(
        f"Записано: {row['lesson'] or '—'} / {row['agent'] or '—'} / "
        f"{row['model'] or '—'}: ${row['cost_usd']}"
    )
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    rows = read_ledger()
    if not rows:
        print("Журнал пуст: docs/costs.csv. Соберите данные: python3 scripts/cost.py collect")
        return 0

    by_lesson: dict[str, dict[str, float]] = {}
    by_agent: dict[str, dict[str, float]] = {}
    for row in rows:
        money = float(row.get("cost_usd") or 0)
        minutes = float(row.get("minutes_human") or 0)
        lesson = row.get("lesson") or "—"
        agent = row.get("agent") or "—"
        for bucket, key in ((by_lesson, lesson), (by_agent, agent)):
            item = bucket.setdefault(key, {"usd": 0.0, "minutes": 0.0, "rows": 0})
            item["usd"] += money
            item["minutes"] += minutes
            item["rows"] += 1

    print("По занятиям:")
    print(f"{'ЗАНЯТИЕ':10} {'ЗАПИСЕЙ':>8} {'$':>8} {'МИН':>6}")
    for lesson, item in sorted(by_lesson.items()):
        print(f"{lesson:10} {int(item['rows']):>8} {item['usd']:>8.2f} {item['minutes']:>6.0f}")

    print("\nПо ролям:")
    print(f"{'АГЕНТ':22} {'ЗАПИСЕЙ':>8} {'$':>8} {'МИН':>6}")
    for agent, item in sorted(by_agent.items(), key=lambda kv: -kv[1]["usd"]):
        print(f"{agent:22} {int(item['rows']):>8} {item['usd']:>8.2f} {item['minutes']:>6.0f}")

    total = sum(float(r.get("cost_usd") or 0) for r in rows)
    lessons = len([k for k in by_lesson if k != "—"])
    print(f"\nВсего: ${total:.2f}" + (f", занятий с расходом: {lessons}" if lessons else ""))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Учёт стоимости пайплайна курса")
    sub = parser.add_subparsers(dest="command", required=True)

    collect = sub.add_parser("collect", help="собрать расход из базы opencode")
    collect.add_argument("--db", help="путь к открытой базе opencode.db")
    collect.add_argument("--since", help="дата начала, YYYY-MM-DD")
    collect.set_defaults(func=cmd_collect)

    add = sub.add_parser("add", help="добавить запись вручную")
    add.add_argument("--lesson")
    add.add_argument("--agent")
    add.add_argument("--model")
    add.add_argument("--tokens-in", default="0")
    add.add_argument("--tokens-out", default="0")
    add.add_argument("--cost", type=float, help="стоимость в долларах; иначе по прайсу")
    add.add_argument("--minutes", type=float, help="минуты человека на ревью")
    add.add_argument("--date")
    add.add_argument("--note")
    add.set_defaults(func=cmd_add)

    report = sub.add_parser("report", help="сводка по занятиям и ролям")
    report.set_defaults(func=cmd_report)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
