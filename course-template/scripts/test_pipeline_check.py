#!/usr/bin/env python3
"""Тесты `pipeline.py check`: МДК и семестр сверяются раздельно.

`course.yaml` описывает весь МДК, `plan.yml` — один семестр. Проверка не должна
требовать, чтобы часы семестра совпадали с часами МДК, но обязана ловить
рассинхрон `scope.mdk_total`, `scope.semester_total` и `hours.total`.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

PIPELINE = Path(__file__).with_name("pipeline.py")

COURSE = {"hours": {"total": 8, "theory": 4, "practice": 4, "selfstudy": 0}}

PLAN = {
    "schema": 1,
    "hours": {
        "total": 4,
        "mdk_total": 8,
        "theory": 2,
        "practice": 2,
        "selfstudy": 0,
    },
    "sections": [{
        "number": 1,
        "hours": 4,
        "lessons": [
            {"id": "1-l1", "number": 1, "kind": "lecture", "hours": 2,
             "title": "Введение", "file": "course/chapter-01/lecture-01.md"},
            {"id": "1-p1", "number": 2, "kind": "practice", "hours": 2,
             "title": "Практика", "file": "course/chapter-01/practice-01.md",
             "prerequisites": ["1-l1"]},
        ],
    }],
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
        "hours": 4,
        "lessons": [
            {"id": "1-l1", "number": 1, "kind": "lecture", "hours": 2,
             "topic": "Введение"},
            {"id": "1-p1", "number": 2, "kind": "practice", "hours": 2,
             "topic": "Практика"},
        ],
    }],
}


def write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
                    encoding="utf-8")


class PipelineCheckTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        write(self.root / "course.yaml", COURSE)
        write(self.root / "plan.yml", PLAN)
        write(self.root / "syllabus" / "ktp.yml", KTP)
        write(self.root / "syllabus" / "outcomes.yml", {"schema": 1, "outcomes": []})
        (self.root / "course" / "chapter-01").mkdir(parents=True)
        (self.root / "course" / "chapter-01" / "lecture-01.md").write_text(
            "# Лекция\n", encoding="utf-8")
        (self.root / "course" / "chapter-01" / "practice-01.md").write_text(
            "# Практика\n", encoding="utf-8")

    def run_check(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(PIPELINE), "check"],
            cwd=self.root,
            text=True,
            capture_output=True,
        )

    def test_semester_plan_passes(self) -> None:
        result = self.run_check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("проверка пройдена", result.stdout)

    def test_course_total_is_compared_with_mdk_total(self) -> None:
        data = yaml.safe_load((self.root / "plan.yml").read_text(encoding="utf-8"))
        data["hours"]["mdk_total"] = 6
        write(self.root / "plan.yml", data)
        result = self.run_check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("mdk_total", result.stdout)

    def test_ktp_semester_total_must_match_plan(self) -> None:
        data = yaml.safe_load(
            (self.root / "syllabus" / "ktp.yml").read_text(encoding="utf-8"))
        data["scope"]["semester_total"] = 6
        write(self.root / "syllabus" / "ktp.yml", data)
        result = self.run_check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("semester_total", result.stdout)

    def test_ktp_hours_total_must_match_plan(self) -> None:
        data = yaml.safe_load(
            (self.root / "syllabus" / "ktp.yml").read_text(encoding="utf-8"))
        data["hours"]["total"] = 6
        write(self.root / "syllabus" / "ktp.yml", data)
        result = self.run_check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("ktp.yml: hours.total", result.stdout)

    def test_missing_scope_is_reported(self) -> None:
        data = yaml.safe_load(
            (self.root / "syllabus" / "ktp.yml").read_text(encoding="utf-8"))
        del data["scope"]
        write(self.root / "syllabus" / "ktp.yml", data)
        result = self.run_check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("scope", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
