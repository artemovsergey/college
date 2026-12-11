#!/usr/bin/env python3
"""Тесты ворот check_repo.py: минимальный репозиторий этапа 1."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

GATE = Path(__file__).with_name("check_repo.py")

DIRS = [
    "syllabus", "syllabus/normative", "course", "solutions", "templates",
    ".agents/skills", ".opencode/agents", ".github/workflows",
]
FILES = [
    "AGENTS.md", "README.md", "course.yaml", "plan.yml",
    "docs/architecture.md", "docs/pipeline.md", "templates/titlepage.md",
    "syllabus/normative.yml", ".opencode/agents/models.yml",
]


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class RepoGateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for rel in DIRS:
            (self.root / rel).mkdir(parents=True, exist_ok=True)
        for rel in FILES:
            write(self.root / rel, "")
        write(self.root / "AGENTS.md", "# Правила\n")
        write(self.root / "README.md", "# Курс\n")
        write(self.root / "docs" / "architecture.md", "# Архитектура\n")
        write(self.root / "docs" / "pipeline.md", "# Пайплайн\n")
        write(self.root / "templates" / "titlepage.md", "# Титул\n")
        write(self.root / "plan.yml", "schema: 1\nsections: []\n")
        write(self.root / "syllabus" / "normative.yml", "documents: []\n")
        self.write_course()

    def write_course(self, **overrides) -> None:
        course = {
            "code": "МДК 01.03",
            "title": "Разработка мобильных приложений",
            "specialty": "09.02.07",
            "module": "ПМ.01 Разработка модулей ПО",
            "repo_slug": "mdk0103",
            "qualification": "",
            "stack": [],
        }
        course.update(overrides)
        data = {
            "course": course,
            "hours": {"total": 61, "theory": 25, "practice": 36},
        }
        write(self.root / "course.yaml", yaml.safe_dump(data, allow_unicode=True))

    def run_gate(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(GATE), "--root", str(self.root)],
            text=True,
            capture_output=True,
        )

    def test_minimal_repo_passes_with_warnings(self) -> None:
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("этап 1 пройден", result.stdout)
        self.assertIn("qualification", result.stdout)
        self.assertIn("нет ФГОС", result.stdout)

    def test_stage_names_in_deferred_warnings(self) -> None:
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("этап КТП", result.stdout)
        self.assertNotIn("этап 2", result.stdout)

    def test_missing_normative_file_fails(self) -> None:
        write(self.root / "syllabus" / "normative.yml", """\
documents:
  - id: fgos
    title: ФГОС
    file: syllabus/normative/fgos.txt
    provenance: repo
    checked: "2026-11-30"
""")
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("файл не найден", result.stdout)

    def test_empty_normative_is_warning(self) -> None:
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("нет документов", result.stdout)

    def test_total_without_breakdown_passes(self) -> None:
        data = yaml.safe_load((self.root / "course.yaml").read_text(encoding="utf-8"))
        data["hours"] = {"total": 61}
        write(self.root / "course.yaml", yaml.safe_dump(data, allow_unicode=True))
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("без разбивки", result.stdout)

    def test_total_zero_fails(self) -> None:
        data = yaml.safe_load((self.root / "course.yaml").read_text(encoding="utf-8"))
        data["hours"]["total"] = 0
        write(self.root / "course.yaml", yaml.safe_dump(data, allow_unicode=True))
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("hours.total", result.stdout)

    def test_breakdown_mismatch_fails(self) -> None:
        data = yaml.safe_load((self.root / "course.yaml").read_text(encoding="utf-8"))
        data["hours"]["practice"] = 30
        write(self.root / "course.yaml", yaml.safe_dump(data, allow_unicode=True))
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("часы не сходятся", result.stdout)

    def test_git_is_allowed(self) -> None:
        (self.root / ".git").mkdir()
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_dist_is_error_when_fresh(self) -> None:
        (self.root / "dist").mkdir()
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("dist", result.stdout)

    def test_dist_is_warning_after_plan(self) -> None:
        write(self.root / "plan.yml", "schema: 1\nsections:\n  - id: chapter-01\n")
        (self.root / "dist").mkdir()
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("dist/ есть", result.stdout)

    def test_placeholder_code_fails(self) -> None:
        self.write_course(code="МДК 00.00")
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("заглушкой", result.stdout)

    def test_empty_required_field_fails(self) -> None:
        self.write_course(module="")
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("пустое поле course.module", result.stdout)

    def test_invalid_slug_fails(self) -> None:
        self.write_course(repo_slug="МДК 01.03")
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)

    def test_empty_stack_defaults_to_poop_without_warning(self) -> None:
        self.write_course(stack_source="poop", stack=[])
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertNotIn("пустой stack", result.stdout)

    def test_custom_stack_without_values_fails(self) -> None:
        self.write_course(stack_source="custom", stack=[])
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("stack_source=custom", result.stdout)

    def test_unknown_stack_source_fails(self) -> None:
        self.write_course(stack_source="что-то", stack=[])
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("stack_source", result.stdout)

    def test_missing_model_registry_fails(self) -> None:
        (self.root / ".opencode" / "agents" / "models.yml").unlink()
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("models.yml", result.stdout)

    def test_missing_normative_yml_fails(self) -> None:
        (self.root / "syllabus" / "normative.yml").unlink()
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("syllabus/normative.yml", result.stdout)

    def test_pycache_and_env_fail(self) -> None:
        (self.root / "__pycache__").mkdir()
        write(self.root / ".env", "TOKEN=1\n")
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("__pycache__", result.stdout)
        self.assertIn(".env", result.stdout)

    def test_secret_in_agent_directory_fails(self) -> None:
        write(self.root / ".agents" / "note.md", "token: ghp_" + "a" * 20 + "\n")
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn(".agents/note.md", result.stdout)

    def test_pycache_is_not_scanned_for_secrets(self) -> None:
        write(
            self.root / "scripts" / "__pycache__" / "cached.pyc",
            "token: ghp_" + "a" * 20 + "\n",
        )
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("мусор сборки", result.stdout)
        self.assertNotIn("похоже на секрет", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
