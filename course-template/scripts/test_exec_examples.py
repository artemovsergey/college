#!/usr/bin/env python3
"""Тесты ворот исполняемых примеров: практика без эталона не даёт зелёный."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("exec_examples.py")

PRACTICE = """\
---
id: 1-p1
kind: practice
title: Практика
---

# Практика

Шаги практики.
"""


class ExecPracticeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "course" / "chapter-01").mkdir(parents=True)
        (self.root / "course" / "chapter-01" / "practice-01.md").write_text(
            PRACTICE, encoding="utf-8"
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_practice_without_reference_is_error(self) -> None:
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                ".",
                "--only",
                "course/chapter-01/practice-01.md",
            ],
            cwd=self.root,
            text=True,
            capture_output=True,
        )
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("эталон", result.stdout.lower())


if __name__ == "__main__":
    unittest.main()
