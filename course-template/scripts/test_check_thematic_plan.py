#!/usr/bin/env python3
"""Тесты ворот плана курса."""

from __future__ import annotations

import copy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

GATE = Path(__file__).with_name("check_thematic_plan.py")

COURSE = {
    "course": {
        "code": "МДК 09.02",
        "title": "Оптимизация веб-приложений",
        "specialty": "09.02.07",
        "module": "ПМ.09 Проектирование, разработка и оптимизация веб-приложений",
        "repo_slug": "mdk0902",
        "stack_source": "poop",
        "stack": [],
    }
}

PLAN = {
    "schema": 1,
    "course": {
        "code": "МДК 09.02",
        "title": "Оптимизация веб-приложений",
        "specialty": "09.02.07",
        "module": "ПМ.09 Проектирование, разработка и оптимизация веб-приложений",
        "repo_slug": "mdk0902",
    },
    "stack": {"source": "poop", "technologies": [], "support": "", "rationale": ""},
    "sources": [
        {
            "id": "poop",
            "kind": "normative",
            "title": "ПООП",
            "provenance": "repo",
            "url": "",
            "checked": "2026-12-16",
            "note": "",
        },
        {
            "id": "web",
            "kind": "internet",
            "title": "Документация",
            "provenance": "internet",
            "url": "https://example.org",
            "checked": "2026-12-16",
            "note": "",
        },
    ],
    "hours": {"total": 70, "theory": 28, "practice": 38, "selfstudy": 4},
    "sections": [
        {
            "number": 1,
            "title": "Раздел 1",
            "hours": {"total": 40, "theory": 16, "practice": 24},
            "outcomes": ["ПК 9.7"],
            "topics": [
                {"title": "Тема 1", "kind": "lecture", "hours": 20, "content": "", "outcomes": []},
                {"title": "Тема 2", "kind": "practice", "hours": 20, "content": "", "outcomes": []},
            ],
        },
        {
            "number": 2,
            "title": "Раздел 2",
            "hours": {"total": 30, "theory": 12, "practice": 14},
            "outcomes": ["ПК 9.9"],
            "topics": [
                {"title": "Тема 3", "kind": "lecture", "hours": 15, "content": "", "outcomes": []},
                {"title": "Тема 4", "kind": "practice", "hours": 15, "content": "", "outcomes": []},
            ],
        },
    ],
}

MD = "# План курса МДК 09.02\n"


class ThematicPlanTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.write("course.yaml", COURSE)
        self.write("syllabus/thematic-plan.yml", PLAN)
        self.write("syllabus/thematic-plan.md", MD)

    def write(self, rel: str, data: object) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, str):
            path.write_text(data, encoding="utf-8")
        else:
            path.write_text(
                yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
                encoding="utf-8",
            )

    def run_gate(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(GATE), "--root", str(self.root)],
            text=True,
            capture_output=True,
        )

    def plan(self) -> dict:
        return copy.deepcopy(PLAN)

    def replace_plan(self, data: dict) -> None:
        self.write("syllabus/thematic-plan.yml", data)

    def test_valid_plan_passes(self) -> None:
        result = self.run_gate()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn("ошибок нет", result.stdout)

    def test_missing_plan_is_skipped(self) -> None:
        (self.root / "syllabus/thematic-plan.yml").unlink()
        result = self.run_gate()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn("SKIP", result.stdout)

    def test_schema_must_be_one(self) -> None:
        data = self.plan()
        data["schema"] = 2
        self.replace_plan(data)
        result = self.run_gate()
        self.assertEqual(1, result.returncode, result.stdout)
        self.assertIn("schema", result.stdout)

    def test_hours_must_add_up(self) -> None:
        data = self.plan()
        data["hours"]["total"] = 71
        self.replace_plan(data)
        result = self.run_gate()
        self.assertEqual(1, result.returncode, result.stdout)
        self.assertIn("hours.total", result.stdout)

    def test_sections_must_sum_to_total(self) -> None:
        data = self.plan()
        data["sections"][1]["hours"]["total"] = 29
        data["sections"][1]["topics"][1]["hours"] = 14
        self.replace_plan(data)
        result = self.run_gate()
        self.assertEqual(1, result.returncode, result.stdout)
        self.assertIn("сумма разделов", result.stdout)

    def test_topics_must_sum_to_section(self) -> None:
        data = self.plan()
        data["sections"][0]["topics"][0]["hours"] = 19
        self.replace_plan(data)
        result = self.run_gate()
        self.assertEqual(1, result.returncode, result.stdout)
        self.assertIn("сумма тем", result.stdout)

    def test_unknown_topic_kind_fails(self) -> None:
        data = self.plan()
        data["sections"][0]["topics"][0]["kind"] = "exam"
        self.replace_plan(data)
        result = self.run_gate()
        self.assertEqual(1, result.returncode, result.stdout)
        self.assertIn("kind", result.stdout)

    def test_internet_source_requires_url(self) -> None:
        data = self.plan()
        data["sources"][1]["url"] = ""
        self.replace_plan(data)
        result = self.run_gate()
        self.assertEqual(1, result.returncode, result.stdout)
        self.assertIn("url", result.stdout)

    def test_plan_stack_must_match_course_yaml(self) -> None:
        data = self.plan()
        data["stack"] = {
            "source": "custom",
            "technologies": ["Python"],
            "support": "",
            "rationale": "Современный стек",
        }
        self.replace_plan(data)
        result = self.run_gate()
        self.assertEqual(1, result.returncode, result.stdout)
        self.assertIn("стек", result.stdout)

    def test_todo_placeholder_fails(self) -> None:
        self.write("syllabus/thematic-plan.md", MD + "\nTODO: заполнить\n")
        result = self.run_gate()
        self.assertEqual(1, result.returncode, result.stdout)
        self.assertIn("TODO", result.stdout)

    def test_markdown_requires_one_h1(self) -> None:
        self.write("syllabus/thematic-plan.md", "# A\n# B\n")
        result = self.run_gate()
        self.assertEqual(1, result.returncode, result.stdout)
        self.assertIn("H1", result.stdout)

    def test_course_fields_must_match(self) -> None:
        data = self.plan()
        data["course"]["code"] = "МДК 09.03"
        self.replace_plan(data)
        result = self.run_gate()
        self.assertEqual(1, result.returncode, result.stdout)
        self.assertIn("course.code", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
