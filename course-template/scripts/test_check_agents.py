#!/usr/bin/env python3
"""Тесты реестра моделей: роли могут работать на разных моделях.

Реестр `.opencode/agents/models.yml` — источник правды. Агент проходит ворота,
если его модель входит в основную или запасную модель своей роли; одна общая
модель для всех больше не требуется.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

GATE = Path(__file__).with_name("check_agents.py")
SKILLS = (
    "init-course-repository",
    "draft-course-plan",
    "create-rp",
    "create-ktp",
    "build-course-plan",
    "write-deep-lecture",
    "write-guided-practice",
    "build-presentation",
    "build-presentation-board",
    "assemble-umk",
)

REGISTRY = """\
schema: 1
agents:
  architect:
    role: архитектор
    primary: opencode-go/deepseek-v4-pro
    fallback: opencode-go/kimi-k3.1-pro
  writer:
    role: контент
    primary: opencode-go/deepseek-v4.1-flash
    fallback: opencode-go/glm-5.3-flash
  reviewer:
    role: методист
    primary: opencode-go/kimi-k3.1-pro
    fallback: opencode-go/deepseek-v4-pro
"""


def agent(model: str) -> str:
    return f"---\nmodel: {model}\n---\n\n# Агент\n"


class AgentRegistryTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.agents = self.root / ".opencode" / "agents"
        self.agents.mkdir(parents=True)
        (self.agents / "models.yml").write_text(REGISTRY, encoding="utf-8")
        for skill in SKILLS:
            path = self.root / ".agents" / "skills" / skill / "SKILL.md"
            path.parent.mkdir(parents=True)
            path.write_text("# Скилл\n", encoding="utf-8")
        self.write_agent("architect", "opencode-go/deepseek-v4-pro")
        self.write_agent("writer", "opencode-go/deepseek-v4.1-flash")
        self.write_agent("reviewer", "opencode-go/kimi-k3.1-pro")

    def write_agent(self, name: str, model: str) -> None:
        (self.agents / f"{name}.md").write_text(agent(model), encoding="utf-8")

    def run_gate(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(GATE), "--root", str(self.root), *args],
            text=True,
            capture_output=True,
        )

    def test_different_models_per_role_pass(self) -> None:
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("ошибок: 0", result.stdout)

    def test_fallback_model_is_allowed(self) -> None:
        self.write_agent("reviewer", "opencode-go/deepseek-v4-pro")
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_model_outside_role_whitelist_fails(self) -> None:
        self.write_agent("reviewer", "opencode-go/deepseek-v4.1-flash")
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("не входит", result.stdout)

    def test_agent_without_registry_entry_fails(self) -> None:
        self.write_agent("extra", "opencode-go/deepseek-v4.1-flash")
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("не описан", result.stdout)

    def test_expect_still_works_as_temporary_pin(self) -> None:
        result = self.run_gate("--expect", "opencode-go/deepseek-v4.1-flash")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("ожидалась модель", result.stdout)

    def test_missing_skill_file_fails(self) -> None:
        (self.root / ".agents" / "skills" / "create-rp" / "SKILL.md").unlink()
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("create-rp", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
