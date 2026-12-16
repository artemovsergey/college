#!/usr/bin/env python3
"""Тесты границы КТП: план закрывает семестр, а РП — весь МДК.

Главный случай — семестр меньше МДК: сверка не должна требовать равенства
часов РП и КТП, но обязана сходиться внутри семестра и по объёму МДК.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

GATE = Path(__file__).with_name("check_ktp.py")

COURSE = {
    "course": {"code": "МДК 01.03", "title": "Разработка мобильных приложений"},
    "hours": {"total": 8, "theory": 4, "practice": 4, "selfstudy": 0},
}

RP = {
    "course": {"code": "МДК 01.03"},
    "outcomes": [{"code": "ПК 1.1", "text": "Результат"}],
    "sections": [{
        "mdk": "МДК 01.03",
        "title": "Основы",
        "hours": {"total": 8, "theory": 4, "practice": 4, "selfstudy": 0},
        "outcomes": ["ПК 1.1"],
    }],
}

KTP = {
    "schema": 1,
    "course": {"code": "МДК 01.03"},
    "scope": {
        "mdk": "МДК 01.03",
        "semester": 5,
        "mdk_total": 8,
        "semester_total": 4,
    },
    "hours": {"total": 4, "theory": 2, "practice": 2, "selfstudy": 0},
    "sections": [{
        "number": 1,
        "title": "Основы",
        "hours": 4,
        "lessons": [
            {
                "number": 1,
                "id": "1-l1",
                "topic": "Введение",
                "hours": 2,
                "kind": "lecture",
                "outcomes": ["ПК 1.1"],
            },
            {
                "number": 2,
                "id": "1-p1",
                "topic": "Практика",
                "hours": 2,
                "kind": "practice",
                "outcomes": ["ПК 1.1"],
            },
        ],
    }],
}


def write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
                    encoding="utf-8")


class KtpScopeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        write(self.root / "course.yaml", COURSE)
        write(self.root / "syllabus" / "rp.yml", RP)
        write(self.root / "syllabus" / "ktp.yml", KTP)

    def run_gate(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(GATE), "--root", str(self.root)],
            text=True,
            capture_output=True,
        )

    def test_semester_smaller_than_mdk_passes(self) -> None:
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("ошибок нет", result.stdout)

    def test_missing_scope_fails_with_clear_message(self) -> None:
        data = yaml.safe_load((self.root / "syllabus" / "ktp.yml").read_text(encoding="utf-8"))
        del data["scope"]
        write(self.root / "syllabus" / "ktp.yml", data)
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("scope", result.stdout)

    def test_mdk_total_sums_all_rp_sections(self) -> None:
        data = yaml.safe_load((self.root / "syllabus" / "rp.yml").read_text(encoding="utf-8"))
        data["sections"] = [
            {
                "mdk": "МДК 01.03",
                "title": "Основы",
                "hours": {"total": 4, "theory": 2, "practice": 2, "selfstudy": 0},
                "outcomes": ["ПК 1.1"],
            },
            {
                "mdk": "МДК 01.03",
                "title": "Продолжение",
                "hours": {"total": 4, "theory": 2, "practice": 2, "selfstudy": 0},
                "outcomes": ["ПК 1.1"],
            },
        ]
        write(self.root / "syllabus" / "rp.yml", data)
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("ошибок нет", result.stdout)

    def test_mdk_total_prefers_rp_hours(self) -> None:
        data = yaml.safe_load((self.root / "syllabus" / "rp.yml").read_text(encoding="utf-8"))
        data["hours"] = {"mdk_total": 8, "theory": 4, "practice": 4, "selfstudy": 0}
        data["sections"][0]["hours"]["total"] = 6
        write(self.root / "syllabus" / "rp.yml", data)
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("ошибок нет", result.stdout)

    def test_mdk_total_must_match_rp(self) -> None:
        data = yaml.safe_load((self.root / "syllabus" / "ktp.yml").read_text(encoding="utf-8"))
        data["scope"]["mdk_total"] = 10
        write(self.root / "syllabus" / "ktp.yml", data)
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("mdk_total", result.stdout)

    def test_semester_total_must_match_lesson_sum(self) -> None:
        data = yaml.safe_load((self.root / "syllabus" / "ktp.yml").read_text(encoding="utf-8"))
        data["scope"]["semester_total"] = 6
        data["hours"]["total"] = 6
        write(self.root / "syllabus" / "ktp.yml", data)
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("сумма часов занятий", result.stdout)

    def test_full_mdk_still_checks_theory_and_practice(self) -> None:
        data = yaml.safe_load((self.root / "syllabus" / "ktp.yml").read_text(encoding="utf-8"))
        data["scope"]["semester_total"] = 8
        data["hours"]["total"] = 8
        data["hours"]["theory"] = 3
        write(self.root / "syllabus" / "ktp.yml", data)
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("theory", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
