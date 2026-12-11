#!/usr/bin/env python3
"""Тесты ворот check_docs_drift.py: копия правила ловится, ссылка — нет."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

GATE = Path(__file__).with_name("check_docs_drift.py")

BLOCK = """\
Это правило про объём лекции: конспект занимает от восьми до четырнадцати тысяч
знаков на два часа занятия, а подробная лекция лучше короткой, потому что
студент читает её один раз и без преподавателя рядом.
"""


class DriftTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "docs").mkdir()
        (self.root / ".opencode" / "agents").mkdir(parents=True)
        (self.root / ".agents" / "skills").mkdir(parents=True)
        (self.root / "AGENTS.md").write_text("# Правила\n", encoding="utf-8")
        (self.root / "docs" / "pipeline.md").write_text("# Пайплайн\n", encoding="utf-8")

    def run_gate(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(GATE), "--root", ".", *args], cwd=self.root, text=True, capture_output=True
        )

    def test_duplicate_block_in_one_file_fails(self) -> None:
        agent = self.root / ".opencode" / "agents" / "lecturer-agent.md"
        agent.write_text("# Лектор\n\n" + BLOCK + "\n" + BLOCK, encoding="utf-8")
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("блок повторяется", result.stdout)

    def test_reference_file_passes(self) -> None:
        agent = self.root / ".opencode" / "agents" / "lecturer-agent.md"
        agent.write_text("# Лектор\n\n" + BLOCK, encoding="utf-8")
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_report_in_id_directory_checks_rubric_version(self) -> None:
        rubric = self.root / ".agents" / "skills" / "_shared" / "rubrics" / "material-lecture.md"
        rubric.parent.mkdir(parents=True)
        rubric.write_text(
            "---\nrubric: material-lecture\nversion: 1\n---\n\n# Рубрика\n",
            encoding="utf-8",
        )
        report = self.root / "docs" / "reviews" / "1-l1" / "review.md"
        report.parent.mkdir(parents=True)
        report.write_text(
            "---\nobject: course/chapter-01/lecture-01.md\n"
            "rubric: material-lecture@0\n---\n\nРубрика: material-lecture@0\n",
            encoding="utf-8",
        )
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("устаревшему стандарту", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
