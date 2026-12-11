#!/usr/bin/env python3
"""Тесты сборки plan.yml: план описывает семестр, а не весь МДК.

КТП закрывает один семестр, поэтому `plan.yml hours.total` — часы семестра,
а `hours.mdk_total` — объём МДК из `course.yaml`. Смешивать эти величины
нельзя: иначе план на 36 часов не сходится с МДК на 72 часа.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

BUILD = (
    Path(__file__).resolve().parent.parent
    / ".agents"
    / "skills"
    / "build-course-plan"
    / "scripts"
    / "build_plan.py"
)

COURSE = {
    "course": {
        "code": "МДК 01.03",
        "title": "Разработка мобильных приложений",
        "specialty": "09.02.07",
        "group": "ИБ-243",
        "year": "2026/2027",
        "teacher": "Иванов И.И.",
    },
    "hours": {"total": 8, "theory": 4, "practice": 4, "selfstudy": 0},
}

KTP = {
    "schema": 1,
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
                "file": "course/chapter-01/lecture-01.md",
                "outcomes": [],
            },
            {
                "number": 2,
                "id": "1-p1",
                "topic": "Практика",
                "hours": 2,
                "kind": "practice",
                "file": "course/chapter-01/practice-01.md",
                "outcomes": [],
            },
        ],
    }],
}


def write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
                    encoding="utf-8")


class BuildPlanTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        write(self.root / "course.yaml", COURSE)
        write(self.root / "syllabus" / "ktp.yml", KTP)
        write(self.root / "syllabus" / "outcomes.yml", {"schema": 1, "outcomes": []})
        (self.root / "course" / "chapter-01").mkdir(parents=True)
        (self.root / "course" / "chapter-01" / "lecture-01.md").write_text(
            "# Лекция\n", encoding="utf-8")
        (self.root / "course" / "chapter-01" / "practice-01.md").write_text(
            "# Практика\n", encoding="utf-8")

    def run_build(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(BUILD), "--root", str(self.root), *args],
            text=True,
            capture_output=True,
        )

    def plan(self) -> dict:
        return yaml.safe_load((self.root / "plan.yml").read_text(encoding="utf-8"))

    def test_semester_plan_records_mdk_total(self) -> None:
        result = self.run_build()
        self.assertEqual(result.returncode, 0, result.stderr)
        hours = self.plan()["hours"]
        self.assertEqual(hours["total"], 4)
        self.assertEqual(hours["mdk_total"], 8)
        self.assertEqual(hours["theory"], 2)
        self.assertEqual(hours["practice"], 2)

    def test_mdk_total_must_match_course_yaml(self) -> None:
        data = yaml.safe_load(
            (self.root / "syllabus" / "ktp.yml").read_text(encoding="utf-8"))
        data["scope"]["mdk_total"] = 10
        write(self.root / "syllabus" / "ktp.yml", data)
        result = self.run_build()
        self.assertEqual(result.returncode, 1)
        self.assertIn("mdk_total", result.stderr)

    def test_semester_total_must_match_lessons(self) -> None:
        data = yaml.safe_load(
            (self.root / "syllabus" / "ktp.yml").read_text(encoding="utf-8"))
        data["scope"]["semester_total"] = 6
        data["hours"]["total"] = 6
        write(self.root / "syllabus" / "ktp.yml", data)
        result = self.run_build()
        self.assertEqual(result.returncode, 1)
        self.assertIn("семестр", result.stderr)

    def test_missing_scope_is_an_error(self) -> None:
        data = yaml.safe_load(
            (self.root / "syllabus" / "ktp.yml").read_text(encoding="utf-8"))
        del data["scope"]
        write(self.root / "syllabus" / "ktp.yml", data)
        result = self.run_build()
        self.assertEqual(result.returncode, 1)
        self.assertIn("scope", result.stderr)

    def test_check_reports_stale_plan_without_rewriting(self) -> None:
        self.assertEqual(self.run_build().returncode, 0)
        path = self.root / "plan.yml"
        path.write_text(path.read_text(encoding="utf-8") + "\n# правка руками\n",
                        encoding="utf-8")
        before = path.read_text(encoding="utf-8")
        result = self.run_build("--check")
        self.assertEqual(result.returncode, 1)
        self.assertIn("устарел", result.stderr)
        self.assertEqual(path.read_text(encoding="utf-8"), before)

    def test_check_accepts_fresh_plan(self) -> None:
        self.assertEqual(self.run_build().returncode, 0)
        result = self.run_build("--check")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("совпадает", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
